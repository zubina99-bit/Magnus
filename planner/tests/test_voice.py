"""Speak-to-plan rules, isolated SQLite persistence and recurrence."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app
from voice import next_reminder, parse_plan


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'voice.db')
        self.client = create_app(self.path, auth_test_bypass=True).test_client()
        self.now = datetime(2026, 11, 20, 15, tzinfo=timezone.utc)
        self.tz = ZoneInfo('America/Chicago')

    def tearDown(self):
        self.tmp.cleanup()

    def parse(self, text, previous=None):
        return parse_plan(text, self.tz, self.now, previous)

    def create(self, **extra):
        body = dict(title='Cloud computing assignment', category='College', due_at='2026-11-25',
                    due_timezone='America/Chicago', request_id='voice-save-123')
        body.update(extra)
        return self.client.post('/api/tasks', json=body)

    def test_exact_assignment_prompt_asks_only_reminder_details(self):
        d = self.parse('Cloud computing assignment due 11/25/2026, set a reminder for that')
        self.assertEqual(d['title'], 'Cloud computing assignment')
        self.assertEqual(d['category'], 'College')
        self.assertEqual(d['due_date'], '2026-11-25')
        self.assertIsNone(d['due_time'])
        self.assertEqual(d['questions'], ['When should I remind you, and should it repeat?'])

    def test_spoken_client_meeting_is_work(self):
        d = self.parse('Meeting with clients due next Wednesday')
        self.assertEqual(d['title'], 'Meeting with clients')
        self.assertEqual(d['category'], 'Work')

    def test_daily_followup_merges_same_draft(self):
        d = self.parse('Cloud computing assignment due 11/25/2026, set a reminder for that')
        d = self.parse('Every day at 7 PM', d)
        self.assertEqual(d['title'], 'Cloud computing assignment')
        self.assertEqual(d['due_date'], '2026-11-25')
        self.assertEqual(d['reminder_at'], '2026-11-21T01:00:00Z')
        self.assertEqual(d['reminder_repeat'], 'daily')
        self.assertEqual(d['questions'], [])

    def test_next_wednesday(self):
        self.assertEqual(self.parse('Essay due next Wednesday')['due_date'], '2026-11-25')

    def test_month_ordinal(self):
        self.assertEqual(self.parse('Essay due November twenty-fifth')['due_date'], '2026-11-25')

    def test_weekday_explicit_conflict_requires_choice(self):
        d = self.parse('Essay due Thursday November twenty-fifth')
        self.assertEqual(d['date_choices'], ['2026-11-25', '2026-11-26'])
        self.assertIn('Which date', d['questions'][0])

    def test_day_before_uses_spoken_due_time(self):
        d = self.parse('Essay due November twenty-fifth at 9 PM, remind me the day before')
        self.assertEqual(d['reminder_at'], '2026-11-25T03:00:00Z')

    def test_day_before_without_any_time_asks(self):
        d = self.parse('Essay due November twenty-fifth, remind me the day before')
        self.assertFalse(d.get('reminder_at'))
        self.assertEqual(d['questions'], ['When should I remind you, and should it repeat?'])

    def test_every_two_hours(self):
        d = self.parse('Essay due November twenty-fifth, remind me every two hours')
        self.assertEqual(d['reminder_interval_minutes'], 120)
        self.assertFalse(d.get('reminder_at'))
        self.assertEqual(d['questions'], ['When should the first reminder be?'])

    def test_day_before_followup_keeps_requested_day(self):
        d = self.parse('Essay due November twenty-fifth, remind me the day before')
        d = self.parse('At 7 PM, once', d)
        self.assertEqual(d['reminder_at'], '2026-11-25T01:00:00Z')

    def test_missing_date_can_be_answered_without_repeating_due(self):
        d = self.parse('Cloud computing assignment')
        self.assertEqual(self.parse('November twenty-fifth', d)['due_date'], '2026-11-25')

    def test_two_hours_effort_followup(self):
        d = self.parse('Cloud computing assignment due 11/25/2026')
        self.assertEqual(self.parse('I need two hours to finish it', d)['estimate_minutes'], 120)

    def test_demo_clock_overrides_reference(self):
        self.client.post('/api/demo', json={'week_start': '2032-03-08', 'timezone': 'America/Chicago'})
        d = self.client.post('/api/voice/draft', json={'transcript': 'Essay due next Wednesday',
            'timezone': 'America/Chicago', 'reference_date': '2026-11-20T15:00:00Z'}).get_json()
        self.assertEqual(d['due_date'], '2032-03-10')

    def test_date_only_persists_without_midnight(self):
        r = self.create()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()['due_at'], '2026-11-25')
        restart = create_app(self.path, auth_test_bypass=True).test_client()
        self.assertEqual(restart.get('/api/tasks').get_json()[0]['due_at'], '2026-11-25')

    def test_scheduler_requires_precise_deadline(self):
        tid = self.create(estimate_minutes=120).get_json()['id']
        r = self.client.post(f'/api/tasks/{tid}/study-plan', json={'timezone': 'America/Chicago'}).get_json()
        self.assertEqual(r['status'], 'needs_deadline')
        self.assertNotIn('sessions', r)

    def test_double_save_creates_one_task_and_reminder(self):
        fields = dict(reminder_at='2026-11-21T01:00:00Z', reminder_repeat='daily')
        a, b = self.create(**fields), self.create(**fields)
        self.assertEqual(a.status_code, 201)
        self.assertEqual(b.status_code, 200)
        self.assertEqual(a.get_json()['id'], b.get_json()['id'])
        self.assertEqual(len(self.client.get('/api/tasks').get_json()), 1)

    def test_invalid_reminder_saves_nothing(self):
        self.assertEqual(self.create(reminder_at='2026-11-26T15:00:00Z').status_code, 400)
        self.assertEqual(self.client.get('/api/tasks').get_json(), [])

    def test_date_only_allows_reminder_on_due_day_local_even_after_utc_date_changes(self):
        self.assertEqual(self.create(reminder_at='2026-11-26T01:00:00Z').status_code, 201)

    def test_recurring_acknowledgment_survives_restart(self):
        t = self.create(due_at='2099-11-25', reminder_at='2026-11-21T01:00:00Z',
                        reminder_repeat='daily').get_json()
        self.client.patch('/api/tasks/' + str(t['id']), json={'acknowledge_reminder': True})
        before = self.client.get('/api/tasks').get_json()[0]
        after = create_app(self.path, auth_test_bypass=True).test_client().get('/api/tasks').get_json()[0]
        self.assertEqual(before['next_reminder_at'], after['next_reminder_at'])
        self.assertEqual(after['reminder_repeat'], 'daily')

    def test_daily_reminder_keeps_7pm_across_dst(self):
        t = dict(due_at='2026-11-05', due_timezone='America/Chicago', reminder_at='2026-10-31T00:00:00Z',
                 reminder_repeat='daily', reminder_acknowledged_at='2026-11-01T01:00:00Z', completed=False)
        self.assertEqual(next_reminder(t, datetime(2026, 11, 1, 2, tzinfo=timezone.utc)), '2026-11-02T01:00:00Z')

    def test_two_hour_reminder_ack_and_completion(self):
        t = dict(due_at='2026-11-25', due_timezone='America/Chicago', reminder_at='2026-11-20T17:00:00Z',
                 reminder_repeat='interval', reminder_interval_minutes=120,
                 reminder_acknowledged_at='2026-11-20T17:30:00Z', completed=False)
        self.assertEqual(next_reminder(t, self.now), '2026-11-20T19:00:00Z')
        t['completed'] = True
        self.assertIsNone(next_reminder(t, self.now))

    def test_repeating_reminders_stop_after_deadline(self):
        t = dict(due_at='2026-11-25', due_timezone='America/Chicago', reminder_at='2026-11-25T01:00:00Z',
                 reminder_repeat='daily', reminder_acknowledged_at='2026-11-26T02:00:00Z', completed=False)
        self.assertIsNone(next_reminder(t, self.now))

    def test_changed_reminder_clears_old_acknowledgment(self):
        t = self.create(reminder_at='2026-11-21T01:00:00Z', reminder_repeat='daily').get_json()
        self.client.patch('/api/tasks/' + str(t['id']), json={'acknowledge_reminder': True})
        changed = self.client.patch('/api/tasks/' + str(t['id']), json={'reminder_at': '2026-11-21T02:00:00Z'}).get_json()
        self.assertIsNone(changed['reminder_acknowledged_at'])


if __name__ == '__main__':
    unittest.main()