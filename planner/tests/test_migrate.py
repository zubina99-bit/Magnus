"""End-to-end SQLite -> PostgreSQL migration check (postgres backend only)."""
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db as dbmod  # noqa: E402

ROOT_DDL = """
CREATE TABLE accounts (id TEXT PRIMARY KEY, login_id TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL);
CREATE TABLE login_sessions (token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), expires INTEGER NOT NULL);
CREATE TABLE login_attempts (key TEXT PRIMARY KEY, failures INTEGER NOT NULL, until INTEGER NOT NULL);
CREATE TABLE classroom_workspaces (selector_hash TEXT PRIMARY KEY, account_id TEXT UNIQUE NOT NULL REFERENCES accounts(id));
"""
ACCOUNT_DDL = """
CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
  category TEXT NOT NULL CHECK (category IN ('Work', 'College', 'Personal')),
  due_at TEXT NOT NULL, reminder_at TEXT, completed INTEGER NOT NULL DEFAULT 0,
  reminder_acknowledged_at TEXT, estimate_minutes INTEGER,
  due_timezone TEXT NOT NULL DEFAULT 'UTC', reminder_repeat TEXT NOT NULL DEFAULT 'none',
  reminder_interval_minutes INTEGER, reminder_weekdays TEXT NOT NULL DEFAULT '[]',
  creation_request_id TEXT UNIQUE, creation_payload TEXT);
CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
  title TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL,
  task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL);
CREATE INDEX idx_events_start ON events(start_at);
CREATE TABLE availability (id INTEGER PRIMARY KEY AUTOINCREMENT, weekday INTEGER NOT NULL,
  start_minute INTEGER NOT NULL, end_minute INTEGER NOT NULL);
CREATE TABLE workspace (id INTEGER PRIMARY KEY CHECK (id = 1), week_start TEXT NOT NULL,
  timezone TEXT NOT NULL, fixed_now TEXT NOT NULL);
CREATE TABLE plan_confirmations (request_id TEXT PRIMARY KEY, task_id INTEGER NOT NULL,
  created_at TEXT NOT NULL, response TEXT NOT NULL);
"""


@unittest.skipUnless(dbmod.is_postgres(), "requires PLANNER_DB_BACKEND=postgres")
class MigrateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, 'planner.db')
        account_id = 'a' * 32
        os.makedirs(self.db + '.accounts')
        with sqlite3.connect(self.db) as conn:
            conn.executescript(ROOT_DDL)
            conn.execute("INSERT INTO accounts VALUES (?, ?, ?)",
                         (account_id, 'migrated-student', 'hash-not-checked'))
            conn.commit()
        with sqlite3.connect(os.path.join(self.db + '.accounts', account_id + '.db')) as conn:
            conn.executescript(ACCOUNT_DDL)
            conn.execute("INSERT INTO tasks (title, category, due_at, completed) "
                         "VALUES ('Migrated task', 'College', '2032-11-25T21:00:00Z', 1)")
            conn.execute("INSERT INTO events (kind, title, start_at, end_at, task_id) "
                         "VALUES ('shift', 'Old shift', '2032-11-20T14:00:00Z', '2032-11-20T16:00:00Z', NULL)")
            conn.commit()
        self.account_id = account_id

    def tearDown(self):
        self.tmp.cleanup()

    def migrate(self, *extra):
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              'migrate_sqlite_to_postgres.py')
        return subprocess.run([sys.executable, script, '--db-path', self.db, *extra],
                              capture_output=True, text=True)

    def test_dry_run_counts_only(self):
        result = self.migrate('--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('tasks=1', result.stdout)
        self.assertIn('accounts=1', result.stdout)

    def test_migrate_and_api_output(self):
        result = self.migrate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('row counts match', result.stdout)
        # The migrated root db serves the account through the real API.
        from app import create_app
        app = create_app(self.db)
        client = app.test_client()
        login = client.post('/api/auth/login', json={'login_id': 'migrated-student',
                                                     'password': 'wrong-password12'})
        self.assertEqual(login.status_code, 401)  # account row exists, hash rejects
        schema = dbmod.pg_schema(
            os.path.join(self.db + '.accounts', self.account_id + '.db'), self.db)
        with dbmod.pg_public_conn() as pg:
            rows = pg.execute(
                'SELECT title, completed FROM "{}"."tasks"'.format(schema)).fetchall()
        self.assertEqual(rows[0][0], 'Migrated task')
        self.assertEqual(rows[0][1], 1)
        # Second run must refuse without --replace.
        again = self.migrate()
        self.assertNotEqual(again.returncode, 0)
        self.assertIn('already has rows', again.stderr)


if __name__ == '__main__':
    unittest.main()
