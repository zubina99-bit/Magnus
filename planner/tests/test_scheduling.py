"""Focused tests for Find study time. Run from planner/:  py -m unittest tests.test_scheduling -v"""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as app_module  # noqa: E402
from scheduling import plan_study_sessions  # noqa: E402

CHI = ZoneInfo("America/Chicago")


def local(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=CHI).astimezone(timezone.utc)


def avail(*days, start=18, end=21):
    return [{"weekday": d, "start_minute": start * 60, "end_minute": end * 60} for d in days]


def shift(s, e):
    return {"kind": "shift", "start": s, "end": e, "task_id": None}


def study(s, e, task_id=1):
    return {"kind": "study", "start": s, "end": e, "task_id": task_id}


def fmt(sessions):
    return [(s.astimezone(CHI).strftime("%a %H:%M"), e.astimezone(CHI).strftime("%H:%M")) for s, e in sessions]


# Mon Nov 16 2026, 9:00 AM Chicago
NOW = local(2026, 11, 16, 9)


class PlannerFunctionTests(unittest.TestCase):
    def test_shift_conflict_is_skipped(self):
        # Study hours Mon 6–9 PM; shift Mon 5–8 PM leaves only 8–9 PM.
        plan = plan_study_sessions(1, 120, local(2026, 11, 17, 21), [shift(local(2026, 11, 16, 17), local(2026, 11, 16, 20))],
                                   avail(0, 1), CHI, NOW)
        self.assertEqual(fmt(plan["sessions"]), [("Mon 20:00", "21:00"), ("Tue 18:00", "19:00")])
        self.assertEqual(plan["planned_minutes"], 120)

    def test_adjacent_events_are_valid(self):
        # Shift ends 6 PM -> study can start at 6 PM; next event starts 7 PM -> study can end at 7 PM.
        events = [shift(local(2026, 11, 16, 15), local(2026, 11, 16, 18)),
                  study(local(2026, 11, 16, 19), local(2026, 11, 16, 21), task_id=99)]
        plan = plan_study_sessions(1, 60, local(2026, 11, 18, 12), events, avail(0), CHI, NOW)
        self.assertEqual(fmt(plan["sessions"]), [("Mon 18:00", "19:00")])

    def test_partly_scheduled_assignment(self):
        # Estimate 150; 60 already linked (Mon 6–7 PM). Linked session clashing with a shift doesn't count.
        events = [study(local(2026, 11, 16, 18), local(2026, 11, 16, 19)),
                  shift(local(2026, 11, 16, 12), local(2026, 11, 16, 14)),
                  study(local(2026, 11, 16, 13), local(2026, 11, 16, 14))]
        plan = plan_study_sessions(1, 150, local(2026, 11, 19, 20), events, avail(0, 1), CHI, NOW)
        self.assertEqual(plan["counted_minutes"], 60)
        self.assertEqual(plan["needed_minutes"], 90)
        # 60-minute blocks, leftover 30 minutes, never above the estimate.
        self.assertEqual(fmt(plan["sessions"]), [("Mon 19:00", "20:00"), ("Mon 20:00", "20:30")])
        self.assertEqual(plan["planned_minutes"], 90)

    def test_linked_session_after_deadline_not_counted(self):
        events = [study(local(2026, 11, 20, 18), local(2026, 11, 20, 19))]
        plan = plan_study_sessions(1, 60, local(2026, 11, 17, 20), events, avail(0), CHI, NOW)
        self.assertEqual(plan["counted_minutes"], 0)
        self.assertEqual(plan["needed_minutes"], 60)

    def test_insufficient_time_before_deadline(self):
        # Deadline Thu 8 PM; only Mon 6–7:30 PM available -> 90 of 120 fit.
        plan = plan_study_sessions(1, 120, local(2026, 11, 19, 20), [], avail(0, start=18, end=19) +
                                   [{"weekday": 0, "start_minute": 19 * 60, "end_minute": 19 * 60 + 30}], CHI, NOW)
        self.assertEqual(plan["planned_minutes"], 90)
        self.assertEqual(plan["shortfall_minutes"], 30)
        self.assertEqual(fmt(plan["sessions"]), [("Mon 18:00", "19:00"), ("Mon 19:00", "19:30")])

    def test_window_cut_by_deadline_and_now(self):
        now = local(2026, 11, 16, 18, 10)  # search starts 6:15 PM
        plan = plan_study_sessions(1, 300, local(2026, 11, 16, 20), [], avail(0), CHI, now)
        self.assertEqual(fmt(plan["sessions"]), [("Mon 18:15", "19:15"), ("Mon 19:15", "20:00")])

    def test_no_slivers_under_15_minutes(self):
        events = [shift(local(2026, 11, 16, 18, 10), local(2026, 11, 16, 21))]
        plan = plan_study_sessions(1, 60, local(2026, 11, 17, 0), events, avail(0), CHI, NOW)
        self.assertEqual(plan["sessions"], [])

    def test_local_clock_kept_across_dst(self):
        # US DST ends Sun Nov 1 2026; Monday 6 PM stays 6 PM local on both sides.
        now = local(2026, 10, 26, 9)
        plan = plan_study_sessions(1, 120, local(2026, 11, 3, 0), [], avail(0, start=18, end=19), CHI, now)
        self.assertEqual(fmt(plan["sessions"]), [("Mon 18:00", "19:00"), ("Mon 18:00", "19:00")])
        self.assertNotEqual(plan["sessions"][0][0].hour, plan["sessions"][1][0].hour)  # different UTC hours

    def test_deterministic(self):
        args = (1, 180, local(2026, 11, 20, 23), [shift(local(2026, 11, 17, 18), local(2026, 11, 17, 19))], avail(0, 1, 2), CHI, NOW)
        self.assertEqual(plan_study_sessions(*args), plan_study_sessions(*args))


class StudyPlanApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.client = app_module.create_app(os.path.join(self.tmp, "t.db"), auth_test_bypass=True).test_client()
        self.clock = mock.patch.object(app_module, "datetime", wraps=datetime)
        fake = self.clock.start()
        fake.now.side_effect = lambda tz=None: NOW
        self.task_id = self.client.post("/api/tasks", json={
            "title": "Database design assignment", "category": "College",
            "due_at": "2026-11-20T02:00:00Z", "estimate_minutes": 120}).get_json()["id"]  # Thu 8 PM Chicago

    def tearDown(self):
        self.clock.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def plan(self):
        return self.client.post(f"/api/tasks/{self.task_id}/study-plan", json={"timezone": "America/Chicago"}).get_json()

    def confirm(self, sessions, rid="request-0001"):
        return self.client.post(f"/api/tasks/{self.task_id}/study-plan/confirm",
                                json={"timezone": "America/Chicago", "request_id": rid, "sessions": sessions})

    def set_hours(self, ranges):
        return self.client.put("/api/availability", json={"ranges": ranges})

    def test_needs_availability_then_ok(self):
        self.assertEqual(self.plan()["status"], "needs_availability")
        self.set_hours(avail(0))
        p = self.plan()
        self.assertEqual(p["status"], "ok")
        self.assertEqual([s["minutes"] for s in p["sessions"]], [60, 60])

    def test_needs_estimate_for_older_task(self):
        self.client.patch(f"/api/tasks/{self.task_id}", json={"estimate_minutes": None})
        self.assertEqual(self.plan()["status"], "needs_estimate")

    def test_repeat_confirmation_saves_once(self):
        self.set_hours(avail(0))
        sessions = [{"start_at": s["start_at"], "end_at": s["end_at"]} for s in self.plan()["sessions"]]
        first = self.confirm(sessions)
        second = self.confirm(sessions)  # double click: same request id
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.get_json()["duplicate"])
        study = [e for e in self.client.get("/api/events").get_json() if e["kind"] == "study"]
        self.assertEqual(len(study), 2)
        self.assertEqual(self.client.get("/api/tasks").get_json()[0]["scheduled_minutes"], 120)
        # A new request with the old preview is stale now that the calendar changed.
        self.assertEqual(self.confirm(sessions, rid="request-0002").status_code, 409)

    def test_calendar_changed_after_preview(self):
        self.set_hours(avail(0))
        sessions = [{"start_at": s["start_at"], "end_at": s["end_at"]} for s in self.plan()["sessions"]]
        self.client.post("/api/events", json={"kind": "shift", "title": "Meeting with clients",
                                              "start_at": "2026-11-17T00:00:00Z", "end_at": "2026-11-17T01:00:00Z"})
        r = self.confirm(sessions)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()["code"], "stale")
        self.assertEqual([e["kind"] for e in self.client.get("/api/events").get_json()], ["shift"])

    def test_availability_validation(self):
        self.assertEqual(self.set_hours([{"weekday": 7, "start_minute": 0, "end_minute": 60}]).status_code, 400)
        self.assertEqual(self.set_hours([{"weekday": 0, "start_minute": 600, "end_minute": 600}]).status_code, 400)
        self.assertEqual(self.set_hours(avail(0) + [{"weekday": 0, "start_minute": 19 * 60, "end_minute": 22 * 60}]).status_code, 400)
        self.assertEqual(self.set_hours([{"weekday": 6, "start_minute": 1380, "end_minute": 1440}]).status_code, 200)

    def test_unknown_timezone_rejected(self):
        r = self.client.post(f"/api/tasks/{self.task_id}/study-plan", json={"timezone": "Mars/Base"})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
