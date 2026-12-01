"""Exact classroom scenario, isolation, reset and persistent demo clock."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app

TZ = {"timezone": "America/Chicago"}


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "student.db")
        self.app = create_app(self.db, auth_test_bypass=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def at(self, day, hour):
        local = datetime(2032, 3, 8, hour, tzinfo=ZoneInfo("America/Chicago")) + timedelta(days=day)
        return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def load(self):
        response = self.client.post("/api/demo", json=dict(TZ, week_start="2032-03-08"))
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def tasks(self):
        return self.client.get("/api/tasks").get_json()

    def events(self):
        return self.client.get("/api/events").get_json()

    def book(self):
        task = self.tasks()[0]
        preview = self.client.post(f"/api/tasks/{task['id']}/study-plan", json=TZ).get_json()
        result = self.client.post(f"/api/tasks/{task['id']}/study-plan/confirm",
                                  json=dict(TZ, request_id="demo-booking", sessions=preview["sessions"]))
        self.assertEqual(result.status_code, 201)
        return preview, result.get_json()["created"]

    def conflict(self):
        _, sessions = self.book()
        result = self.client.post("/api/events", json={"kind": "shift", "title": "Extra Tuesday shift",
                                  "start_at": self.at(1, 18), "end_at": self.at(1, 19)})
        self.assertEqual(result.status_code, 201)
        return sessions, result.get_json()

    def test_exact_seed_and_monday_clock(self):
        info = self.load()
        self.assertEqual(info["now"], self.at(0, 9))
        task = self.tasks()[0]
        self.assertEqual((task["title"], task["estimate_minutes"], task["due_at"]),
                         ("Database design assignment", 120, self.at(3, 20)))
        self.assertEqual(self.client.get("/api/availability").get_json(),
                         [{"weekday": d, "start_minute": 1080, "end_minute": 1200} for d in (0, 1, 2)])
        self.assertEqual([e["title"] for e in self.events()], ["Meeting with clients"])
        self.assertEqual([(e["start_at"], e["end_at"]) for e in self.events()],
                         [(self.at(0, 18), self.at(0, 20))])

    def test_find_time_proposes_two_tuesday_hours(self):
        self.load()
        preview, _ = self.book()
        self.assertEqual([(s["start_at"], s["end_at"]) for s in preview["sessions"]],
                         [(self.at(1, 18), self.at(1, 19)), (self.at(1, 19), self.at(1, 20))])
        self.assertEqual(self.tasks()[0]["scheduled_minutes"], 120)

    def test_only_tuesday_six_to_seven_is_flagged(self):
        self.load()
        sessions, shift = self.conflict()
        self.assertEqual([e["id"] for e in shift["conflicts"]], [sessions[0]["id"]])
        self.assertEqual([e["id"] for e in self.events() if e["conflict"]], [sessions[0]["id"]])
        self.assertIn(sessions[1], self.events())

    def test_wednesday_replacement_preserves_tuesday_and_final_120(self):
        self.load()
        sessions, _ = self.conflict()
        old = sessions[0]["id"]
        preview = self.client.post(f"/api/events/{old}/resolve/preview", json=TZ).get_json()
        self.assertEqual([(s["start_at"], s["end_at"]) for s in preview["sessions"]],
                         [(self.at(2, 18), self.at(2, 19))])
        result = self.client.post(f"/api/events/{old}/resolve", json=dict(TZ, sessions=preview["sessions"]))
        self.assertEqual(result.status_code, 200)
        self.assertIn(sessions[1], self.events())  # Full row including ID is unchanged.
        self.assertNotIn(old, [e["id"] for e in self.events()])
        task = self.tasks()[0]
        self.assertEqual((task["scheduled_minutes"], task["conflict_count"], task["completed"]), (120, 0, False))
        study = [e for e in self.events() if e["kind"] == "study"]
        self.assertEqual(len(study), 2)
        self.assertEqual(sum((datetime.fromisoformat(e["end_at"]) - datetime.fromisoformat(e["start_at"]))
                             .total_seconds() / 60 for e in study), 120)

    def test_repeat_load_does_not_duplicate_or_change_student_data(self):
        own = self.client.post("/api/tasks", json={"title": "My own task", "category": "Personal",
                               "due_at": self.at(4, 12)}).get_json()
        self.client.put("/api/availability", json={"ranges": [{"weekday": 3, "start_minute": 900, "end_minute": 1000}]})
        before = self.client.get("/api/availability").get_json()
        self.load()
        self.conflict()
        self.load()
        self.assertEqual(len(self.tasks()), 1)
        self.assertEqual(len(self.events()), 1)
        self.load()
        self.assertEqual(len(self.tasks()), 1)
        self.client.post("/api/demo/exit")
        self.assertEqual(self.tasks(), [own])
        self.assertEqual(self.client.get("/api/availability").get_json(), before)
        self.assertEqual(self.events(), [])

    def test_other_browser_is_isolated(self):
        self.load()
        other = self.app.test_client()
        self.assertEqual(other.get("/api/tasks").get_json(), [])
        other.post("/api/demo", json=dict(TZ, week_start="2032-03-15"))
        self.assertEqual(self.client.get("/api/workspace").get_json()["week_start"], "2032-03-08")

    def test_chosen_day_selects_containing_monday(self):
        info = self.client.post("/api/demo", json=dict(TZ, week_start="2032-03-11")).get_json()
        self.assertEqual(info["week_start"], "2032-03-08")
        self.assertEqual(info["now"], self.at(0, 9))

    def test_fixed_clock_and_conflicts_survive_restart(self):
        self.load()
        self.conflict()
        before = (self.tasks(), self.events(), self.client.get("/api/workspace").get_json())
        fresh = create_app(self.db, auth_test_bypass=True).test_client()
        fresh.set_cookie("ws-demo", self.client.get_cookie("ws-demo").value)
        self.assertEqual((fresh.get("/api/tasks").get_json(), fresh.get("/api/events").get_json(),
                          fresh.get("/api/workspace").get_json()), before)

    def test_real_clock_is_actual_after_exit(self):
        self.load()
        self.client.post("/api/demo/exit")
        info = self.client.get("/api/workspace").get_json()
        self.assertFalse(info["demo"])
        self.assertLess(abs((datetime.fromisoformat(info["now"]) - datetime.now(timezone.utc)).total_seconds()), 2)

    def test_invalid_demo_week_rejected_without_changes(self):
        self.assertEqual(self.client.post("/api/demo", json=dict(TZ, week_start="not-a-date")).status_code, 400)
        self.assertEqual(self.tasks(), [])

    def test_missing_demo_never_silently_writes_student_database(self):
        self.client.set_cookie("ws-demo", "a" * 32)
        self.assertEqual(self.client.post("/api/tasks", json={"title": "Unsafe", "category": "Work",
                         "due_at": self.at(4, 12)}).status_code, 400)
        self.client.post("/api/demo/exit")
        self.assertEqual(self.tasks(), [])


if __name__ == "__main__":
    unittest.main()