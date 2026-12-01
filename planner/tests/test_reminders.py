"""Unified reminder rules with exact Friday demo clock and legacy SQLite migration."""
import os
import sys
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db as dbmod
from app import create_app
from reminders import reminder_state
from voice import parse_plan


class ReminderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, 'test.db')
        self.old_testing = os.environ.get('PLANNER_TESTING')
        os.environ['PLANNER_TESTING'] = '1'
        self.client = create_app(self.db, auth_test_bypass=True).test_client()
        self.client.post('/api/demo', json={'week_start': '2026-11-20', 'timezone': 'America/Chicago'})
        self.clock('2026-11-21T00:00:00Z')

    def tearDown(self):
        if self.old_testing is None:
            os.environ.pop('PLANNER_TESTING', None)
        else:
            os.environ['PLANNER_TESTING'] = self.old_testing
        self.tmp.cleanup()

    def clock(self, now):
        self.assertEqual(self.client.put('/api/_test/clock', json={'now': now}).status_code, 200)

    def create(self, **changes):
        body = dict(title='Cloud computing assignment', category='College', due_at='2026-11-25',
                    due_timezone='America/Chicago', reminder_at='2026-11-21T01:00:00Z', reminder_repeat='daily')
        body.update(changes)
        return self.client.post('/api/tasks', json=body)

    def test_exact_friday_voice_preview_dismiss_complete(self):
        draft = self.client.post('/api/voice/draft', json={
            'transcript': 'Cloud computing assignment due November 25, remind me every day at 7 PM',
            'timezone': 'America/Chicago', 'reference_date': '2099-01-01T00:00:00Z'}).get_json()
        self.assertEqual(draft['due_date'], '2026-11-25')
        self.assertEqual(draft['reminder_at'], '2026-11-21T01:00:00Z')
        task = self.create().get_json()
        self.assertEqual(task['reminder_occurrences'], ['2026-11-21T01:00:00Z', '2026-11-22T01:00:00Z', '2026-11-23T01:00:00Z'])
        self.clock('2026-11-21T01:00:00Z')
        tid = task['id']
        due = self.client.get('/api/tasks').get_json()[-1]
        self.assertEqual(due['due_reminder_count'], 1)
        self.assertEqual(due['missed_reminder_count'], 0)
        dismissed = self.client.patch(f'/api/tasks/{tid}', json={'acknowledge_reminder': True}).get_json()
        self.assertEqual(dismissed['next_reminder_at'], '2026-11-22T01:00:00Z')
        self.assertEqual(dismissed['due_reminder_count'], 0)
        complete = self.client.patch(f'/api/tasks/{tid}', json={'completed': True}).get_json()
        self.assertIsNone(complete['next_reminder_at'])
        self.assertEqual(complete['reminder_occurrences'], [])

    def test_weekly_selected_weekdays(self):
        t = self.create(reminder_repeat='weekly', reminder_weekdays=[0, 2]).get_json()
        self.assertEqual(t['reminder_occurrences'], ['2026-11-24T01:00:00Z', '2026-11-26T01:00:00Z'])

    def test_hourly_selected_start(self):
        t = self.create(reminder_repeat='interval', reminder_interval_minutes=120).get_json()
        self.assertEqual(t['reminder_occurrences'], ['2026-11-21T01:00:00Z', '2026-11-21T03:00:00Z', '2026-11-21T05:00:00Z'])

    def test_hourly_missing_start_requires_answer(self):
        d = parse_plan('Cloud computing assignment due November 25, remind me every two hours',
                       ZoneInfo('America/Chicago'), datetime(2026, 11, 21, tzinfo=timezone.utc))
        self.assertFalse(d.get('reminder_at'))
        self.assertEqual(d['questions'], ['When should the first reminder be?'])
        d = parse_plan('Start today at 7 PM', ZoneInfo('America/Chicago'), datetime(2026, 11, 21, tzinfo=timezone.utc), d)
        self.assertEqual(d['reminder_at'], '2026-11-21T01:00:00Z')
        self.assertEqual(d['reminder_interval_minutes'], 120)

    def test_spoken_weekly(self):
        d = parse_plan('Cloud computing assignment due November 25, remind me every Monday and Wednesday at 7 PM',
                       ZoneInfo('America/Chicago'), datetime(2026, 11, 21, tzinfo=timezone.utc))
        self.assertEqual(d['reminder_repeat'], 'weekly')
        self.assertEqual(d['reminder_weekdays'], [0, 2])
        self.assertEqual(d['reminder_at'], '2026-11-24T01:00:00Z')

    def test_relative_once_day_before_6pm(self):
        d = parse_plan('Cloud computing assignment due November 25, remind me the day before at 6 PM',
                       ZoneInfo('America/Chicago'), datetime(2026, 11, 21, tzinfo=timezone.utc))
        self.assertEqual(d['reminder_at'], '2026-11-25T00:00:00Z')
        self.assertEqual(d['reminder_repeat'], 'none')

    def test_weekly_missing_weekdays_spoken_followup(self):
        now = datetime(2026, 11, 21, tzinfo=timezone.utc)
        d = parse_plan('Essay due November 25, remind me weekly at 7 PM', ZoneInfo('America/Chicago'), now)
        self.assertIn('Which weekdays should I remind you?', d['questions'])
        d = parse_plan('Monday and Wednesday at 7 PM', ZoneInfo('America/Chicago'), now, d)
        self.assertEqual(d['reminder_weekdays'], [0, 2])
        self.assertEqual(d['reminder_at'], '2026-11-24T01:00:00Z')

    def test_catchup_two_occurrences_one_task_no_insertions(self):
        t = self.create().get_json()
        self.clock('2026-11-22T02:00:00Z')
        for _ in range(5):
            tasks = self.client.get('/api/tasks').get_json()
            target = next(x for x in tasks if x['id'] == t['id'])
            self.assertEqual(target['missed_reminder_count'], 2)
            self.assertEqual(target['future_reminder_at'], '2026-11-23T01:00:00Z')
            self.assertEqual(len(tasks), 2)  # original isolated demo seed plus this task
        first = self.client.patch(f"/api/tasks/{t['id']}", json={'acknowledge_reminder': True}).get_json()
        second = self.client.patch(f"/api/tasks/{t['id']}", json={'acknowledge_reminder': True}).get_json()
        self.assertEqual(first['next_reminder_at'], second['next_reminder_at'])
        self.assertEqual(second['due_reminder_count'], 0)

    def test_deadline_ends_schedule_keeps_pending_task(self):
        t = self.create().get_json()
        self.clock('2026-11-26T06:00:00Z')
        target = next(x for x in self.client.get('/api/tasks').get_json() if x['id'] == t['id'])
        self.assertIsNone(target['next_reminder_at'])
        self.assertEqual(target['due_reminder_count'], 0)
        self.assertFalse(target['completed'])

    def test_date_only_end_of_local_day(self):
        self.clock('2026-11-26T05:59:00Z')
        t = self.create(reminder_at='2026-11-26T05:58:00Z', reminder_repeat='none').get_json()
        self.assertEqual(t['due_reminder_count'], 1)
        self.clock('2026-11-26T06:00:00Z')
        target = self.client.get('/api/tasks').get_json()[-1]
        self.assertIsNone(target['next_reminder_at'])

    def test_turn_off_keeps_pending_assignment(self):
        t = self.create().get_json()
        off = self.client.patch(f"/api/tasks/{t['id']}", json={'reminder_at': None, 'reminder_repeat': 'none'}).get_json()
        self.assertFalse(off['completed'])
        self.assertIsNone(off['next_reminder_at'])

    def test_preview_fewer_than_three_before_deadline(self):
        t = self.create(due_at='2026-11-22T01:00:00Z').get_json()
        self.assertEqual(t['reminder_occurrences'], ['2026-11-21T01:00:00Z', '2026-11-22T01:00:00Z'])

    def test_frequency_edit_clears_dismissal(self):
        t = self.create().get_json()
        self.clock('2026-11-21T01:00:00Z')
        self.client.patch(f"/api/tasks/{t['id']}", json={'acknowledge_reminder': True})
        edited = self.client.patch(f"/api/tasks/{t['id']}", json={'reminder_repeat': 'weekly', 'reminder_weekdays': [0, 2]}).get_json()
        self.assertIsNone(edited['reminder_acknowledged_at'])
        self.assertEqual(edited['reminder_weekdays'], [0, 2])

    def test_persist_demo_clock_and_schedule_on_restart(self):
        t = self.create(reminder_repeat='weekly', reminder_weekdays=[0, 2]).get_json()
        restarted = create_app(self.db, auth_test_bypass=True).test_client()
        cookie = self.client.get_cookie('ws-demo')
        restarted.set_cookie('ws-demo', cookie.value)
        self.assertEqual(restarted.get('/api/workspace').get_json()['now'], '2026-11-21T00:00:00Z')
        target = next(x for x in restarted.get('/api/tasks').get_json() if x['id'] == t['id'])
        self.assertEqual(target['reminder_occurrences'], t['reminder_occurrences'])

    def test_migrate_legacy_once_preserves_time_and_ack(self):
        legacy = os.path.join(self.tmp.name, 'legacy.db')
        if dbmod.is_postgres():
            with closing(dbmod.connect(legacy, legacy)) as db:
                db.execute('CREATE TABLE tasks (id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, title TEXT, category TEXT, due_at TEXT, reminder_at TEXT, completed INTEGER, reminder_acknowledged_at TEXT)')
                db.execute("INSERT INTO tasks VALUES (1, 'Legacy', 'College', '2099-11-25T03:00:00Z', '2099-11-24T23:00:00Z', 0, '2099-11-24T23:10:00Z')")
                db.commit()
        else:
            with closing(sqlite3.connect(legacy)) as db:
                db.execute('CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT, category TEXT, due_at TEXT, reminder_at TEXT, completed INTEGER, reminder_acknowledged_at TEXT)')
                db.execute("INSERT INTO tasks VALUES (1, 'Legacy', 'College', '2099-11-25T03:00:00Z', '2099-11-24T23:00:00Z', 0, '2099-11-24T23:10:00Z')")
                db.commit()
        task = create_app(legacy, auth_test_bypass=True).test_client().get('/api/tasks').get_json()[0]
        self.assertEqual(task['reminder_at'], '2099-11-24T23:00:00Z')
        self.assertEqual(task['reminder_acknowledged_at'], '2099-11-24T23:10:00Z')
        self.assertEqual(task['reminder_repeat'], 'none')
        self.assertIsNone(task['next_reminder_at'])

    def test_invalid_weekdays_and_fractional_hour_rejected(self):
        self.assertEqual(self.create(reminder_repeat='weekly', reminder_weekdays=[]).status_code, 400)
        self.assertEqual(self.create(reminder_repeat='weekly', reminder_weekdays=[7]).status_code, 400)
        self.assertEqual(self.create(reminder_repeat='interval', reminder_interval_minutes=90).status_code, 400)

    def test_daily_weekly_wall_time_across_dst(self):
        task = dict(due_at='2026-11-06', due_timezone='America/Chicago',
                    reminder_at='2026-10-31T00:00:00Z', reminder_repeat='weekly', reminder_weekdays=[4, 6])
        state = reminder_state(task, datetime(2026, 10, 30, 22, tzinfo=timezone.utc))
        self.assertEqual(state['reminder_occurrences'], ['2026-10-31T00:00:00Z', '2026-11-02T01:00:00Z', '2026-11-07T01:00:00Z'])


if __name__ == '__main__':
    unittest.main()