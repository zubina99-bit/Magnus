"""Schedule-change workflow: shifts over study sessions, Resolve conflict, scheduled vs completed.
Run from planner/:  py -m unittest tests.test_conflicts -v
"""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as app_module  # noqa: E402
from tests.test_scheduling import NOW, avail, local  # noqa: E402

TZ = {"timezone": "America/Chicago"}


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class ConflictTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "t.db")
        self.client = app_module.create_app(self.db, auth_test_bypass=True).test_client()
        self.clock = mock.patch.object(app_module, "datetime", wraps=datetime)
        self.clock.start().now.side_effect = lambda tz=None: NOW  # Mon Nov 16, 9 AM Chicago
        c = self.client
        # Assignment due Thu 8 PM, 90 minutes estimated. Study hours Mon-Thu 6-9 PM.
        self.task = c.post("/api/tasks", json={"title": "Cloud assignment", "category": "College",
                                               "due_at": iso(local(2026, 11, 19, 20)), "estimate_minutes": 90}).get_json()["id"]
        c.put("/api/availability", json={"ranges": avail(0, 1, 2, 3)})
        # Study Mon 6-7:30 PM, linked.
        self.study = c.post("/api/events", json={"kind": "study", "title": "Study: Cloud assignment", "task_id": self.task,
                                                 "start_at": iso(local(2026, 11, 16, 18)), "end_at": iso(local(2026, 11, 16, 19, 30))}).get_json()["id"]

    def tearDown(self):
        self.clock.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add_shift(self, s, e):
        return self.client.post("/api/events", json={"kind": "shift", "title": "Extra client meeting",
                                                     "start_at": iso(s), "end_at": iso(e)})

    def get_task(self):
        return [t for t in self.client.get("/api/tasks").get_json() if t["id"] == self.task][0]

    def get_event(self, eid):
        return [e for e in self.client.get("/api/events").get_json() if e["id"] == eid]

    def test_shift_over_study_is_saved_and_flags_conflict(self):
        r = self.add_shift(local(2026, 11, 16, 17), local(2026, 11, 16, 19))
        self.assertEqual(r.status_code, 201)
        self.assertEqual([c["id"] for c in r.get_json()["conflicts"]], [self.study])
        self.assertTrue(self.get_event(self.study)[0]["conflict"])  # original stays visible
        t = self.get_task()
        self.assertEqual(t["scheduled_minutes"], 0)
        self.assertEqual(t["conflict_minutes"], 90)
        self.assertEqual(t["conflict_count"], 1)

    def test_extending_a_shift_creates_conflict(self):
        sid = self.add_shift(local(2026, 11, 16, 14), local(2026, 11, 16, 18)).get_json()
        self.assertEqual(sid["conflicts"], [])  # ends exactly when study starts
        r = self.client.patch(f"/api/events/{sid['id']}", json={"end_at": iso(local(2026, 11, 16, 18, 30))})
        self.assertEqual(len(r.get_json()["conflicts"]), 1)
        self.assertEqual(self.get_task()["conflict_count"], 1)

    def test_preview_releases_old_slot_and_respects_new_shift(self):
        self.add_shift(local(2026, 11, 16, 17), local(2026, 11, 16, 19))
        p = self.client.post(f"/api/events/{self.study}/resolve/preview", json=TZ).get_json()
        self.assertEqual(p["status"], "ok")
        # Old slot 6-7:30 released; new shift until 7 PM still blocks -> 7-8 PM, 8-8:30 PM Monday.
        self.assertEqual([(s["start_at"], s["end_at"]) for s in p["sessions"]],
                         [(iso(local(2026, 11, 16, 19)), iso(local(2026, 11, 16, 20))),
                          (iso(local(2026, 11, 16, 20)), iso(local(2026, 11, 16, 20, 30)))])
        self.assertEqual(p["shortfall_minutes"], 0)
        self.assertTrue(self.get_event(self.study))  # preview changes nothing

    def test_accept_moves_session_in_one_step(self):
        self.add_shift(local(2026, 11, 16, 17), local(2026, 11, 16, 19))
        p = self.client.post(f"/api/events/{self.study}/resolve/preview", json=TZ).get_json()
        r = self.client.post(f"/api/events/{self.study}/resolve", json=dict(TZ, sessions=p["sessions"]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.get_event(self.study), [])
        t = self.get_task()
        self.assertEqual((t["scheduled_minutes"], t["conflict_count"]), (90, 0))
        self.assertFalse(t["completed"])  # fully scheduled is not completed
        again = self.client.post(f"/api/events/{self.study}/resolve", json=dict(TZ, sessions=p["sessions"]))
        self.assertEqual(again.status_code, 409)  # double click does not duplicate
        self.assertEqual(len([e for e in self.client.get("/api/events").get_json() if e["kind"] == "study"]), 2)

    def test_stale_preview_rolls_back(self):
        self.add_shift(local(2026, 11, 16, 17), local(2026, 11, 16, 19))
        p = self.client.post(f"/api/events/{self.study}/resolve/preview", json=TZ).get_json()
        self.add_shift(local(2026, 11, 16, 19), local(2026, 11, 16, 21))  # calendar changed
        r = self.client.post(f"/api/events/{self.study}/resolve", json=dict(TZ, sessions=p["sessions"]))
        self.assertEqual(r.get_json()["code"], "stale")
        self.assertTrue(self.get_event(self.study))  # original preserved

    def test_no_replacement_reports_minutes(self):
        self.client.put("/api/availability", json={"ranges": avail(0)})  # Monday only
        self.add_shift(local(2026, 11, 16, 17), local(2026, 11, 16, 21))
        p = self.client.post(f"/api/events/{self.study}/resolve/preview", json=TZ).get_json()
        self.assertEqual((p["status"], p["sessions"], p["shortfall_minutes"]), ("ok", [], 90))

    def test_partial_replacement_reports_shortfall(self):
        self.client.put("/api/availability", json={"ranges": avail(0)})
        self.add_shift(local(2026, 11, 16, 17), local(2026, 11, 16, 20))
        p = self.client.post(f"/api/events/{self.study}/resolve/preview", json=TZ).get_json()
        self.assertEqual((p["planned_minutes"], p["shortfall_minutes"]), (60, 30))

    def test_non_conflicted_session_cannot_be_resolved(self):
        p = self.client.post(f"/api/events/{self.study}/resolve/preview", json=TZ).get_json()
        self.assertEqual(p["status"], "no_conflict")
        r = self.client.post(f"/api/events/{self.study}/resolve", json=dict(TZ, sessions=[
            {"start_at": iso(local(2026, 11, 17, 18)), "end_at": iso(local(2026, 11, 17, 19))}]))
        self.assertEqual(r.status_code, 409)

    def test_missing_event_404(self):
        self.assertEqual(self.client.post("/api/events/999/resolve/preview", json=TZ).status_code, 404)

    def test_conflict_survives_restart(self):
        self.add_shift(local(2026, 11, 16, 17), local(2026, 11, 16, 19))
        fresh = app_module.create_app(self.db, auth_test_bypass=True).test_client()
        ev = [e for e in fresh.get("/api/events").get_json() if e["id"] == self.study][0]
        self.assertTrue(ev["conflict"])


if __name__ == "__main__":
    unittest.main()
