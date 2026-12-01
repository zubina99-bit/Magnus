"""API tests. Run from planner/:  py -m unittest discover -s tests -v"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db as dbmod
from app import create_app  # noqa: E402


class PlannerApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "nested", "test.db")
        self.client = create_app(self.db, auth_test_bypass=True).test_client()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def create(self, **over):
        body = {"title": "Submit cloud computing assignment", "category": "College",
                "due_at": "2026-11-22T03:00:00Z"}
        body.update(over)
        return self.client.post("/api/tasks", json=body)

    def test_db_created_empty(self):
        if dbmod.is_postgres():
            self.assertTrue(dbmod.target_exists(self.db, self.db))
        else:
            self.assertTrue(os.path.exists(self.db))
        self.assertEqual(self.client.get("/api/tasks").get_json(), [])

    def test_create_each_category(self):
        for cat in ("Work", "College", "Personal"):
            r = self.create(title=f"{cat} task", category=cat)
            self.assertEqual(r.status_code, 201)
            self.assertEqual(r.get_json()["category"], cat)
        self.assertEqual(len(self.client.get("/api/tasks").get_json()), 3)

    def test_rejects_blank_title(self):
        r = self.create(title="   ")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "Title is required.")

    def test_rejects_unknown_category(self):
        self.assertEqual(self.create(category="Gym").status_code, 400)

    def test_rejects_invalid_due(self):
        self.assertEqual(self.create(due_at="next friday").status_code, 400)
        self.assertEqual(self.create(due_at="2026-11-22T03:00").status_code, 400)  # no timezone

    def test_rejects_reminder_after_due(self):
        r = self.create(reminder_at="2026-11-22T03:00:01Z")
        self.assertEqual(r.status_code, 400)
        self.assertIn("at or before", r.get_json()["error"])

    def test_allows_reminder_equal_to_due(self):
        self.assertEqual(self.create(reminder_at="2026-11-22T03:00:00Z").status_code, 201)

    def test_converts_offset_to_utc(self):
        r = self.create(due_at="2026-11-21T21:00:00-06:00")
        self.assertEqual(r.get_json()["due_at"], "2026-11-22T03:00:00Z")

    def test_edit_due_time(self):
        tid = self.create().get_json()["id"]
        r = self.client.patch(f"/api/tasks/{tid}", json={"due_at": "2026-11-23T03:00:00Z"})
        self.assertEqual(r.get_json()["due_at"], "2026-11-23T03:00:00Z")

    def test_edit_cannot_move_due_before_reminder(self):
        tid = self.create(reminder_at="2026-11-21T23:00:00Z").get_json()["id"]
        r = self.client.patch(f"/api/tasks/{tid}", json={"due_at": "2026-11-21T22:00:00Z"})
        self.assertEqual(r.status_code, 400)

    def test_complete_and_reopen(self):
        tid = self.create().get_json()["id"]
        self.assertTrue(self.client.patch(f"/api/tasks/{tid}", json={"completed": True}).get_json()["completed"])
        self.assertFalse(self.client.patch(f"/api/tasks/{tid}", json={"completed": False}).get_json()["completed"])

    def test_acknowledge_keeps_pending_and_reminder_change_clears_it(self):
        tid = self.create(reminder_at="2026-11-21T23:00:00Z").get_json()["id"]
        t = self.client.patch(f"/api/tasks/{tid}", json={"acknowledge_reminder": True}).get_json()
        self.assertIsNotNone(t["reminder_acknowledged_at"])
        self.assertFalse(t["completed"])
        t = self.client.patch(f"/api/tasks/{tid}", json={"reminder_at": "2026-11-22T00:00:00Z"}).get_json()
        self.assertIsNone(t["reminder_acknowledged_at"])

    def test_acknowledge_without_reminder_rejected(self):
        tid = self.create().get_json()["id"]
        self.assertEqual(self.client.patch(f"/api/tasks/{tid}", json={"acknowledge_reminder": True}).status_code, 400)

    def test_missing_task_returns_404(self):
        self.assertEqual(self.client.patch("/api/tasks/999", json={"completed": True}).status_code, 404)
        self.assertEqual(self.client.delete("/api/tasks/999").status_code, 404)

    def test_delete(self):
        tid = self.create().get_json()["id"]
        self.assertEqual(self.client.delete(f"/api/tasks/{tid}").status_code, 200)
        self.assertEqual(self.client.get("/api/tasks").get_json(), [])

    def test_sql_injection_title_stored_literally(self):
        title = "x'); DROP TABLE tasks; --"
        self.assertEqual(self.create(title=title).get_json()["title"], title)
        self.assertEqual(len(self.client.get("/api/tasks").get_json()), 1)

    def test_completed_task_survives_new_app_instance(self):
        tid = self.create().get_json()["id"]
        self.client.patch(f"/api/tasks/{tid}", json={"completed": True})
        restarted = create_app(self.db, auth_test_bypass=True).test_client()
        tasks = restarted.get("/api/tasks").get_json()
        self.assertEqual(len(tasks), 1)
        self.assertTrue(tasks[0]["completed"])

    def test_db_path_from_environment(self):
        path = os.path.join(self.tmp, "env.db")
        os.environ["PLANNER_DB_PATH"] = path
        try:
            app = create_app(auth_test_bypass=True)
            self.assertEqual(app.config["DATABASE"], path)
            if dbmod.is_postgres():
                self.assertTrue(dbmod.target_exists(path, path))
            else:
                self.assertTrue(os.path.exists(path))
        finally:
            del os.environ["PLANNER_DB_PATH"]


if __name__ == "__main__":
    unittest.main()
