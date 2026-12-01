"""Tests for work shifts, study sessions, effort estimates, and upgrading old databases."""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app  # noqa: E402


class EventApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "test.db")
        self.client = create_app(self.db, auth_test_bypass=True).test_client()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def task(self, **over):
        body = {"title": "Database design assignment", "category": "College",
                "due_at": "2026-11-20T05:59:00Z", "estimate_minutes": 360}
        body.update(over)
        return self.client.post("/api/tasks", json=body)

    def event(self, **over):
        body = {"kind": "shift", "title": "Meeting with clients",
                "start_at": "2026-11-16T22:00:00Z", "end_at": "2026-11-17T03:00:00Z"}
        body.update(over)
        return self.client.post("/api/events", json=body)

    def test_create_and_list_shift(self):
        r = self.event()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["kind"], "shift")
        self.assertEqual(len(self.client.get("/api/events").get_json()), 1)

    def test_event_end_must_be_after_start(self):
        r = self.event(end_at="2026-11-16T22:00:00Z")
        self.assertEqual(r.status_code, 400)
        self.assertIn("after the start", r.get_json()["error"])

    def test_event_max_16_hours(self):
        self.assertEqual(self.event(end_at="2026-11-17T14:00:01Z").status_code, 400)
        self.assertEqual(self.event(end_at="2026-11-17T14:00:00Z").status_code, 201)

    def test_event_kind_and_title_required(self):
        self.assertEqual(self.event(kind="meeting").status_code, 400)
        self.assertEqual(self.event(title=" ").status_code, 400)

    def test_shift_cannot_link_task(self):
        tid = self.task().get_json()["id"]
        self.assertEqual(self.event(task_id=tid).status_code, 400)

    def test_study_link_must_exist(self):
        self.assertEqual(self.event(kind="study", task_id=999).status_code, 400)

    def test_scheduled_minutes_from_linked_study_sessions(self):
        tid = self.task().get_json()["id"]
        self.event(kind="study", title="Review SQL joins", task_id=tid,
                   start_at="2026-11-18T01:00:00Z", end_at="2026-11-18T02:30:00Z")
        self.event(kind="study", title="Draft ER diagram", task_id=tid,
                   start_at="2026-11-19T03:30:00Z", end_at="2026-11-19T05:00:00Z")
        self.event()  # a shift never counts
        t = self.client.get("/api/tasks").get_json()[0]
        self.assertEqual(t["scheduled_minutes"], 180)
        self.assertEqual(t["estimate_minutes"], 360)

    def test_estimate_validation(self):
        self.assertEqual(self.task(estimate_minutes=10).status_code, 400)
        self.assertEqual(self.task(estimate_minutes=6001).status_code, 400)
        self.assertEqual(self.task(estimate_minutes="4h").status_code, 400)
        self.assertEqual(self.task(estimate_minutes=None).status_code, 201)

    def test_patch_and_delete_event(self):
        eid = self.event().get_json()["id"]
        r = self.client.patch(f"/api/events/{eid}", json={"end_at": "2026-11-17T04:00:00Z"})
        self.assertEqual(r.get_json()["end_at"], "2026-11-17T04:00:00Z")
        self.assertEqual(self.client.patch(f"/api/events/{eid}", json={"start_at": "2026-11-17T05:00:00Z"}).status_code, 400)
        self.assertEqual(self.client.delete(f"/api/events/{eid}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/events/{eid}").status_code, 404)
        self.assertEqual(self.client.patch("/api/events/999", json={"title": "x"}).status_code, 404)

    def test_deleting_task_keeps_study_session_unlinked(self):
        tid = self.task().get_json()["id"]
        eid = self.event(kind="study", task_id=tid).get_json()["id"]
        self.client.delete(f"/api/tasks/{tid}")
        ev = [e for e in self.client.get("/api/events").get_json() if e["id"] == eid][0]
        self.assertIsNone(ev["task_id"])

    def test_list_events_in_range(self):
        self.event()
        self.event(start_at="2026-11-30T22:00:00Z", end_at="2026-12-01T02:00:00Z")
        r = self.client.get("/api/events?from=2026-11-16T06:00:00Z&to=2026-11-23T06:00:00Z")
        self.assertEqual(len(r.get_json()), 1)


class UpgradeTests(unittest.TestCase):
    def test_old_database_keeps_tasks(self):
        tmp = tempfile.mkdtemp()
        try:
            db = os.path.join(tmp, "old.db")
            with closing(sqlite3.connect(db)) as conn:
                conn.executescript("""
                    CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                      category TEXT NOT NULL, due_at TEXT NOT NULL, reminder_at TEXT,
                      completed INTEGER NOT NULL DEFAULT 0, reminder_acknowledged_at TEXT);
                    INSERT INTO tasks (title, category, due_at, completed)
                      VALUES ('Send weekly shift availability', 'Work', '2026-11-20T23:00:00Z', 1);
                """)
                conn.commit()
            tasks = create_app(db, auth_test_bypass=True).test_client().get("/api/tasks").get_json()
            self.assertEqual(len(tasks), 1)
            self.assertTrue(tasks[0]["completed"])
            self.assertIsNone(tasks[0]["estimate_minutes"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
