"""Magnus - Flask backend. SQLite by default; PostgreSQL via PLANNER_DB_BACKEND."""
import json
import os
import db as dbmod
import re
import uuid
from contextlib import closing
from threading import Lock
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from scheduling import plan_study_sessions
from voice import parse_plan
from reminders import reminder_state
from auth import browser_cookie_flags, install_auth

from flask import Flask, g, jsonify, redirect, render_template, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CATEGORIES = ("Work", "College", "Personal")
EVENT_KINDS = ("shift", "study")
MAX_TITLE = 200
MAX_ESTIMATE_MINUTES = 100 * 60
MAX_EVENT_MINUTES = 16 * 60

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('Work', 'College', 'Personal')),
    due_at TEXT NOT NULL,
    reminder_at TEXT,
    completed INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
    reminder_acknowledged_at TEXT,
    estimate_minutes INTEGER,
    due_timezone TEXT NOT NULL DEFAULT 'UTC',
    reminder_repeat TEXT NOT NULL DEFAULT 'none',
    reminder_interval_minutes INTEGER,
    reminder_weekdays TEXT NOT NULL DEFAULT '[]',
    creation_request_id TEXT UNIQUE,
    creation_payload TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('shift', 'study')),
    title TEXT NOT NULL,
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL,
    task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_events_start ON events(start_at);
CREATE TABLE IF NOT EXISTS availability (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    start_minute INTEGER NOT NULL CHECK (start_minute BETWEEN 0 AND 1439),
    end_minute INTEGER NOT NULL CHECK (end_minute BETWEEN 1 AND 1440),
    CHECK (end_minute > start_minute)
);
CREATE TABLE IF NOT EXISTS workspace (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    week_start TEXT NOT NULL,
    timezone TEXT NOT NULL,
    fixed_now TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_confirmations (
    request_id TEXT PRIMARY KEY,
    task_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    response TEXT NOT NULL
);
"""

# A study session "conflicts" when any work shift overlaps it (half-open intervals; all
# timestamps share one normalized UTC text format, so string comparison is chronological).
CONFLICT_SQL = ("EXISTS (SELECT 1 FROM events w WHERE w.kind = 'shift' "
                "AND w.start_at < {e}.end_at AND {e}.start_at < w.end_at)")
# Session lengths come from the UTC text timestamps. SQLite uses julianday;
# PostgreSQL extracts epoch seconds. Both round to whole minutes identically.
MINUTES_SQL = ("CAST(ROUND(SUM(EXTRACT(EPOCH FROM e.end_at::timestamptz)"
               " - EXTRACT(EPOCH FROM e.start_at::timestamptz)) / 60) AS INTEGER)"
               if dbmod.is_postgres() else
               "CAST(ROUND(SUM((julianday(e.end_at) - julianday(e.start_at)) * 1440)) AS INTEGER)")

# scheduled_minutes counts only usable study time: linked sessions that end by the deadline
# and are not in conflict with a shift. Scheduled time never marks a task complete.
TASK_SELECT = f"""
SELECT t.*,
       COALESCE((SELECT {MINUTES_SQL} FROM events e
                 WHERE e.task_id = t.id AND e.kind = 'study' AND e.end_at <= t.due_at
                   AND NOT {CONFLICT_SQL.format(e="e")}), 0) AS scheduled_minutes,
       COALESCE((SELECT {MINUTES_SQL} FROM events e
                 WHERE e.task_id = t.id AND e.kind = 'study' AND {CONFLICT_SQL.format(e="e")}), 0) AS conflict_minutes,
       (SELECT COUNT(*) FROM events e
        WHERE e.task_id = t.id AND e.kind = 'study' AND {CONFLICT_SQL.format(e="e")}) AS conflict_count
FROM tasks t
"""
EVENT_SELECT = "SELECT e.*, (e.kind = 'study' AND " + CONFLICT_SQL.format(e="e") + ") AS conflict FROM events e"


class ValidationError(Exception):
    pass


# Updated by create_app so module-level helpers resolve paths against the right root.
_ACTIVE_DB = os.environ.get("PLANNER_DB_PATH", os.path.join(BASE_DIR, "planner.db"))


def connect(path):
    return dbmod.connect(path, _ACTIVE_DB)


def seed_practice_planner(path):
    """Give an empty classroom practice planner fictional sample items (never real accounts)."""
    init_db(path)
    with closing(connect(path)) as db:
        if db.execute("SELECT (SELECT COUNT(*) FROM tasks) + (SELECT COUNT(*) FROM events)").fetchone()[0]:
            return
        now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        fmt = lambda dt: dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        tasks = [
            ("Project submission: cloud computing", "College", now - timedelta(days=1, hours=3), 120),
            ("Statistics problem set", "College", now + timedelta(days=2), 90),
            ("Database design assignment", "College", now + timedelta(days=4), 120),
        ]
        db.executemany("INSERT INTO tasks (title, category, due_at, estimate_minutes) VALUES (?, ?, ?, ?)",
                       [(t, c, fmt(d), m) for t, c, d, m in tasks])
        start = now + timedelta(days=1)
        db.execute("INSERT INTO events (kind, title, start_at, end_at) VALUES ('shift', ?, ?, ?)",
                   ("Meeting with clients", fmt(start), fmt(start + timedelta(hours=2))))
        db.commit()


# PostgreSQL identity columns replace AUTOINCREMENT; GENERATED BY DEFAULT keeps
# explicit ids possible for the SQLite -> PostgreSQL data migration.
PG_SCHEMA = SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT",
                           "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY")


def init_db(path):
    """Create tables on first run and upgrade older databases without losing tasks."""
    with closing(connect(path)) as conn:
        conn.executescript(PG_SCHEMA if dbmod.is_postgres() else SCHEMA)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)")}
        if "estimate_minutes" not in columns:
            conn.execute("ALTER TABLE tasks ADD COLUMN estimate_minutes INTEGER")
        for name, declaration in {
            "due_timezone": "TEXT NOT NULL DEFAULT 'UTC'",
            "reminder_repeat": "TEXT NOT NULL DEFAULT 'none'",
            "reminder_interval_minutes": "INTEGER",
            "reminder_weekdays": "TEXT NOT NULL DEFAULT '[]'",
            "creation_request_id": "TEXT", "creation_payload": "TEXT",
        }.items():
            if name not in columns:
                conn.execute(f"ALTER TABLE tasks ADD COLUMN {name} {declaration}")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_task_creation ON tasks(creation_request_id)")
        conn.commit()


def create_app(db_path=None, *, auth_test_bypass=False):
    app = Flask(__name__)
    app.config['AUTH_TEST_BYPASS'] = auth_test_bypass
    app.config['TESTING'] = auth_test_bypass
    app.config['AUTH_COOKIE_SECURE'] = os.environ.get('PLANNER_COOKIE_SECURE') == '1'
    app.config["DATABASE"] = db_path or os.environ.get(
        "PLANNER_DB_PATH", os.path.join(BASE_DIR, "planner.db")
    )
    global _ACTIVE_DB
    _ACTIVE_DB = app.config["DATABASE"]

    # A browser's opaque cookie selects only a server-created demo file, never a path.
    app.config["DEMO_DIRECTORY"] = os.path.abspath(app.config["DATABASE"]) + ".demos"
    upgraded_demos = set()
    migration_lock = Lock()

    def demo_id():
        value = request.cookies.get("ws-demo", "")
        return value if re.fullmatch(r"[0-9a-f]{32}", value) else None

    def demo_path(value):
        return os.path.join(account_path() + '.demos', value + ".db")

    def get_db():
        if "db" not in g:
            value = demo_id()
            if request.cookies.get("ws-demo") and (not value or not dbmod.target_exists(demo_path(value), app.config["DATABASE"])):
                raise ValidationError("Demo workspace is unavailable. Load a demo week again or return to real mode.")
            path = demo_path(value) if value else account_path()
            with migration_lock:
                if path not in upgraded_demos:
                    init_db(path)
                    upgraded_demos.add(path)
            g.db = connect(path)
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    os.makedirs(os.path.dirname(os.path.abspath(app.config["DATABASE"])), exist_ok=True)
    init_db(app.config["DATABASE"])
    account_path = install_auth(app, connect, seed_practice_planner)

    @app.after_request
    def private_response(response):
        if request.path.startswith('/api/') or request.path in ('/', '/magnus', '/planner'):
            response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        return response

    # ---------- validation helpers ----------
    def parse_utc(value, field):
        """Accept an ISO 8601 string with a timezone; return normalized UTC string."""
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(f"{field} must be a date and time string.")
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            raise ValidationError(f"{field} is not a valid date and time.")
        if dt.tzinfo is None:
            raise ValidationError(f"{field} must include a timezone (send UTC).")
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def to_dt(utc_text):
        return datetime.strptime(utc_text, "%Y-%m-%dT%H:%M:%SZ")

    def clean_title(value):
        if not isinstance(value, str) or not value.strip():
            raise ValidationError("Title is required.")
        value = value.strip()
        if len(value) > MAX_TITLE:
            raise ValidationError(f"Title must be {MAX_TITLE} characters or fewer.")
        return value

    def clean_category(value):
        if value not in CATEGORIES:
            raise ValidationError("Category must be Work, College, or Personal.")
        return value

    def clean_optional_time(value, field):
        if value is None or value == "":
            return None
        return parse_utc(value, field)

    def clean_estimate(value):
        if value is None or value == "":
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError("Estimated effort must be a whole number of minutes.")
        if value < 15 or value > MAX_ESTIMATE_MINUTES:
            raise ValidationError("Estimated effort must be between 15 minutes and 100 hours.")
        return value

    def clean_deadline(value):
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            try:
                return date.fromisoformat(value).isoformat()
            except ValueError:
                raise ValidationError("Due date is not valid.")
        return parse_utc(value, "Due date and time")

    def check_reminder(reminder, due, tz_name="UTC"):
        if reminder is None:
            return
        if len(due) == 10:
            reminder_day = to_dt(reminder).replace(tzinfo=timezone.utc).astimezone(parse_tz(tz_name)).date().isoformat()
            late = reminder_day > due
        else:
            late = reminder > due
        if late:
            raise ValidationError("Reminder must be at or before the due time.")

    def validate_repetition(task):
        repeat = task.get("reminder_repeat", "none")
        if repeat not in ("none", "daily", "weekly", "interval"):
            raise ValidationError("Repeat must be none, daily, weekly, or interval.")
        days = task.get("reminder_weekdays", [])
        if not isinstance(days, list) or any(isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 6 for d in days):
            raise ValidationError("Select weekdays from Monday to Sunday.")
        task["reminder_weekdays"] = sorted(set(days)) if repeat == "weekly" else []
        if repeat == "weekly" and not task["reminder_weekdays"]:
            raise ValidationError("Choose at least one weekday for weekly reminders.")
        interval = task.get("reminder_interval_minutes")
        if repeat == "interval":
            if isinstance(interval, bool) or not isinstance(interval, int) or not 60 <= interval <= 10080 or interval % 60:
                raise ValidationError("Reminder interval must be 1 to 168 whole hours (send minutes).")
        else:
            task["reminder_interval_minutes"] = None
        if repeat != "none" and not task.get("reminder_at"):
            raise ValidationError("Choose the first reminder time before setting a repeat.")

    def get_json_body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValidationError("Request body must be a JSON object.")
        return data

    def reject_unknown(data, allowed):
        unknown = set(data) - allowed
        if unknown:
            raise ValidationError("Unknown field(s): " + ", ".join(sorted(unknown)))

    # Test-only clock offset so browser tests can simulate dates. Disabled unless PLANNER_TESTING=1.
    clock = {"offset": timedelta(0)}

    def current_now():
        row = get_db().execute("SELECT fixed_now FROM workspace WHERE id = 1").fetchone()
        if row:
            return to_dt(row["fixed_now"]).replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) + clock["offset"]

    def now_utc():
        return current_now().strftime("%Y-%m-%dT%H:%M:%SZ")

    if os.environ.get("PLANNER_TESTING") == "1":
        @app.put("/api/_test/clock")
        def set_test_clock():
            data = get_json_body()
            target = to_dt(parse_utc(data.get("now"), "now")).replace(tzinfo=timezone.utc)
            demo = get_db().execute("SELECT 1 FROM workspace WHERE id=1").fetchone()
            if demo:
                get_db().execute("UPDATE workspace SET fixed_now=? WHERE id=1", (utc_text(target),))
                get_db().commit()
            clock["offset"] = target - datetime.now(timezone.utc)
            return jsonify(now=now_utc())

    # ---------- row helpers ----------
    def task_dict(row):
        task = {
            "id": row["id"],
            "title": row["title"],
            "category": row["category"],
            "due_at": row["due_at"],
            "reminder_at": row["reminder_at"],
            "completed": bool(row["completed"]),
            "reminder_acknowledged_at": row["reminder_acknowledged_at"],
            "estimate_minutes": row["estimate_minutes"],
            "scheduled_minutes": row["scheduled_minutes"],
            "conflict_minutes": row["conflict_minutes"],
            "conflict_count": row["conflict_count"],
            "due_timezone": row["due_timezone"],
            "reminder_repeat": row["reminder_repeat"],
            "reminder_interval_minutes": row["reminder_interval_minutes"],
            "reminder_weekdays": json.loads(row["reminder_weekdays"]),
        }
        task.update(reminder_state(task, current_now()))
        return task

    def event_dict(row):
        return {
            "id": row["id"],
            "kind": row["kind"],
            "title": row["title"],
            "start_at": row["start_at"],
            "end_at": row["end_at"],
            "task_id": row["task_id"],
            "conflict": bool(row["conflict"]),
        }

    def find_task(task_id):
        return get_db().execute(TASK_SELECT + " WHERE t.id = ?", (task_id,)).fetchone()

    def find_event(event_id):
        return get_db().execute(EVENT_SELECT + " WHERE e.id = ?", (event_id,)).fetchone()

    def not_found(kind, item_id):
        return jsonify(error=f"{kind} {item_id} was not found."), 404

    @app.errorhandler(ValidationError)
    def handle_validation(err):
        return jsonify(error=str(err)), 400

    # ---------- page ----------
    @app.get("/")
    def index():
        if app.config['AUTH_TEST_BYPASS']:
            return render_template('index.html')
        if g.account_id:
            return redirect('/magnus')
        return render_template("login.html")

    @app.get('/magnus')
    def magnus():
        return render_template("index.html")

    @app.get('/planner')
    def planner_redirect():
        target = '/magnus'
        if request.query_string:
            target += '?' + request.query_string.decode('utf-8', 'replace')
        return redirect(target, 301)

    # ---------- isolated classroom demo ----------
    def workspace_info():
        row = get_db().execute("SELECT * FROM workspace WHERE id = 1").fetchone()
        return {"demo": bool(row), "now": now_utc(),
                "week_start": row["week_start"] if row else None,
                "timezone": row["timezone"] if row else None}

    @app.get("/api/workspace")
    def get_workspace():
        return jsonify(workspace_info())

    @app.post("/api/demo")
    def load_demo():
        data = get_json_body()
        reject_unknown(data, {"week_start", "timezone"})
        tz = parse_tz(data.get("timezone"))
        try:
            chosen = date.fromisoformat(data.get("week_start", ""))
        except (ValueError, TypeError):
            raise ValidationError("Choose a valid demo week date.")
        monday = chosen - timedelta(days=chosen.weekday())
        try:
            def at(day, hour):
                return utc_text(datetime.combine(monday + timedelta(days=day), time(hour), tzinfo=tz))
            fixed, due, shift_start, shift_end = at(0, 9), at(3, 20), at(0, 18), at(0, 20)
        except (OverflowError, ValueError):
            raise ValidationError("Choose a week within the supported calendar range.")
        value = demo_id() or uuid.uuid4().hex
        path = demo_path(value)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        init_db(path)
        with closing(connect(path)) as db:
            db.execute("BEGIN IMMEDIATE")
            # Reset ONLY this browser's demo workspace. Student data is never opened here.
            for table in ("plan_confirmations", "events", "tasks", "availability", "workspace"):
                db.execute("DELETE FROM " + table)
            db.execute("DELETE FROM sqlite_sequence WHERE name IN ('tasks', 'events', 'availability')")
            db.execute("INSERT INTO workspace VALUES (1, ?, ?, ?)", (monday.isoformat(), str(tz), fixed))
            db.execute("INSERT INTO tasks (title, category, due_at, estimate_minutes) VALUES (?, ?, ?, ?)",
                       ("Database design assignment", "College", due, 120))
            db.execute("INSERT INTO events (kind, title, start_at, end_at) VALUES ('shift', ?, ?, ?)",
                       ("Meeting with clients", shift_start, shift_end))
            db.executemany("INSERT INTO availability (weekday, start_minute, end_minute) VALUES (?, 1080, 1200)",
                           [(0,), (1,), (2,)])
            db.commit()
        response = jsonify(demo=True, now=fixed, week_start=monday.isoformat(), timezone=str(tz))
        response.set_cookie("ws-demo", value, max_age=60 * 60 * 24 * 30, httponly=True,
                            **browser_cookie_flags(request.is_secure))
        return response

    @app.post("/api/demo/exit")
    def exit_demo():
        response = jsonify(demo=False)
        response.delete_cookie("ws-demo", **browser_cookie_flags(request.is_secure))
        return response

    # ---------- tasks ----------
    @app.get("/api/tasks")
    def list_tasks():
        rows = get_db().execute(TASK_SELECT + " ORDER BY t.due_at ASC, t.id ASC").fetchall()
        return jsonify([task_dict(r) for r in rows])

    @app.post("/api/voice/draft")
    def voice_draft():
        data = get_json_body()
        reject_unknown(data, {"transcript", "timezone", "reference_date", "draft"})
        text = data.get("transcript")
        if not isinstance(text, str) or not text.strip() or len(text) > 4000:
            raise ValidationError("Enter a transcript of 1 to 4000 characters.")
        tz = parse_tz(data.get("timezone"))
        reference = parse_utc(data.get("reference_date"), "Reference date")
        # Demo clock wins even if the browser submits its real presentation date.
        demo = get_db().execute("SELECT 1 FROM workspace WHERE id = 1").fetchone()
        now = current_now() if demo else to_dt(reference).replace(tzinfo=timezone.utc)
        previous = data.get("draft")
        if previous is not None and not isinstance(previous, dict):
            raise ValidationError("draft must be an object.")
        try:
            draft = parse_plan(text, tz, now, previous)
        except (ValueError, TypeError, OverflowError):
            raise ValidationError("That date or time could not be read. Enter a valid date and time in the review.")
        return jsonify(draft)

    TASK_FIELDS = {"title", "category", "due_at", "due_timezone", "reminder_at",
                   "reminder_repeat", "reminder_interval_minutes", "reminder_weekdays", "completed", "estimate_minutes"}

    @app.post("/api/reminders/preview")
    def preview_reminders():
        data = get_json_body()
        reject_unknown(data, {"due_at", "due_timezone", "reminder_at", "reminder_repeat",
                              "reminder_interval_minutes", "reminder_weekdays", "task_id"})
        task = {"due_at": clean_deadline(data.get("due_at")),
                "due_timezone": str(parse_tz(data.get("due_timezone", "UTC"))),
                "reminder_at": clean_optional_time(data.get("reminder_at"), "Reminder"),
                "reminder_repeat": data.get("reminder_repeat", "none"),
                "reminder_interval_minutes": data.get("reminder_interval_minutes"),
                "reminder_weekdays": data.get("reminder_weekdays", []), "completed": False}
        validate_repetition(task)
        check_reminder(task["reminder_at"], task["due_at"], task["due_timezone"])
        if data.get("task_id") is not None:
            row = find_task(data["task_id"])
            if row is None:
                return not_found("Task", data["task_id"])
            task["completed"] = bool(row["completed"])
            if all(task[k] == row[k] for k in ("reminder_at", "reminder_repeat", "reminder_interval_minutes", "due_timezone")) and task["reminder_weekdays"] == json.loads(row["reminder_weekdays"]):
                task["reminder_acknowledged_at"] = row["reminder_acknowledged_at"]
        return jsonify(reminder_state(task, current_now()))

    @app.post("/api/tasks")
    def create_task():
        data = get_json_body()
        reject_unknown(data, TASK_FIELDS | {"request_id"})
        task = {
            "title": clean_title(data.get("title")), "category": clean_category(data.get("category")),
            "due_at": clean_deadline(data.get("due_at")),
            "due_timezone": str(parse_tz(data.get("due_timezone", "UTC"))),
            "reminder_at": clean_optional_time(data.get("reminder_at"), "Reminder"),
            "reminder_repeat": data.get("reminder_repeat", "none"),
            "reminder_interval_minutes": data.get("reminder_interval_minutes"),
            "reminder_weekdays": data.get("reminder_weekdays", []),
            "estimate_minutes": clean_estimate(data.get("estimate_minutes")),
            "completed": data.get("completed", False),
        }
        if not isinstance(task["completed"], bool):
            raise ValidationError("Completed must be true or false.")
        validate_repetition(task)
        check_reminder(task["reminder_at"], task["due_at"], task["due_timezone"])
        key = data.get("request_id")
        if key is not None and (not isinstance(key, str) or not 8 <= len(key) <= 100):
            raise ValidationError("request_id must be 8 to 100 characters.")
        fingerprint = json.dumps(task, sort_keys=True)
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        try:
            if key:
                old = db.execute("SELECT id, creation_payload FROM tasks WHERE creation_request_id = ?", (key,)).fetchone()
                if old:
                    db.rollback()
                    if old["creation_payload"] != fingerprint:
                        return jsonify(error="This save was already used for a different plan."), 409
                    return jsonify(task_dict(find_task(old["id"]))), 200
            cur = db.execute(
                "INSERT INTO tasks (title, category, due_at, due_timezone, reminder_at, reminder_repeat, "
                "reminder_interval_minutes, reminder_weekdays, completed, estimate_minutes, creation_request_id, creation_payload) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                (task["title"], task["category"], task["due_at"], task["due_timezone"], task["reminder_at"],
                 task["reminder_repeat"], task["reminder_interval_minutes"], json.dumps(task["reminder_weekdays"]), int(task["completed"]),
                 task["estimate_minutes"], key, fingerprint))
            new_id = cur.fetchone()[0]
            db.commit()
            return jsonify(task_dict(find_task(new_id))), 201
        except Exception:
            db.rollback()
            raise

    @app.patch("/api/tasks/<int:task_id>")
    def update_task(task_id):
        data = get_json_body()
        reject_unknown(data, TASK_FIELDS | {"acknowledge_reminder"})
        if not data:
            raise ValidationError("No fields to update.")
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        row = find_task(task_id)
        if row is None:
            db.rollback()
            return not_found("Task", task_id)
        task = task_dict(row)
        cleaners = {"title": clean_title, "category": clean_category, "due_at": clean_deadline,
                    "estimate_minutes": clean_estimate, "due_timezone": lambda v: str(parse_tz(v)),
                    "reminder_at": lambda v: clean_optional_time(v, "Reminder")}
        for field, cleaner in cleaners.items():
            if field in data:
                task[field] = cleaner(data[field])
        for field in ("completed", "reminder_repeat", "reminder_interval_minutes", "reminder_weekdays"):
            if field in data:
                task[field] = data[field]
        if not isinstance(task["completed"], bool):
            raise ValidationError("Completed must be true or false.")
        validate_repetition(task)
        if any(task[k] != row[k] for k in ("reminder_at", "reminder_repeat", "reminder_interval_minutes")) or task["reminder_weekdays"] != json.loads(row["reminder_weekdays"]) or task["due_timezone"] != row["due_timezone"]:
            task["reminder_acknowledged_at"] = None
        if "acknowledge_reminder" in data:
            if data["acknowledge_reminder"] is not True:
                raise ValidationError("acknowledge_reminder must be true.")
            if task["reminder_at"] is None:
                raise ValidationError("This task has no reminder to acknowledge.")
            task["reminder_acknowledged_at"] = max(task["reminder_acknowledged_at"] or "", now_utc())
        check_reminder(task["reminder_at"], task["due_at"], task["due_timezone"])
        db.execute(
            "UPDATE tasks SET title=?, category=?, due_at=?, due_timezone=?, reminder_at=?, reminder_repeat=?, "
            "reminder_interval_minutes=?, reminder_weekdays=?, completed=?, reminder_acknowledged_at=?, estimate_minutes=? WHERE id=?",
            (task["title"], task["category"], task["due_at"], task["due_timezone"], task["reminder_at"],
             task["reminder_repeat"], task["reminder_interval_minutes"], json.dumps(task["reminder_weekdays"]), int(task["completed"]),
             task["reminder_acknowledged_at"], task["estimate_minutes"], task_id))
        db.commit()
        return jsonify(task_dict(find_task(task_id)))

    @app.delete("/api/tasks/<int:task_id>")
    def delete_task(task_id):
        db = get_db()
        cur = db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        db.commit()
        if cur.rowcount == 0:
            return not_found("Task", task_id)
        return jsonify(deleted=task_id)

    # ---------- events (work shifts and study sessions) ----------
    def validate_event(ev):
        if ev["kind"] not in EVENT_KINDS:
            raise ValidationError("Type must be shift or study.")
        if to_dt(ev["end_at"]) <= to_dt(ev["start_at"]):
            raise ValidationError("End time must be after the start time.")
        minutes = (to_dt(ev["end_at"]) - to_dt(ev["start_at"])).total_seconds() / 60
        if minutes > MAX_EVENT_MINUTES:
            raise ValidationError("An event can last at most 16 hours.")
        if ev["task_id"] is not None:
            if ev["kind"] != "study":
                raise ValidationError("Only study sessions can be linked to a task.")
            if isinstance(ev["task_id"], bool) or not isinstance(ev["task_id"], int):
                raise ValidationError("task_id must be a task number.")
            if get_db().execute("SELECT 1 FROM tasks WHERE id = ?", (ev["task_id"],)).fetchone() is None:
                raise ValidationError(f"Task {ev['task_id']} does not exist.")

    def overlapping_study(shift_row):
        rows = get_db().execute(
            EVENT_SELECT + " WHERE e.kind = 'study' AND e.start_at < ? AND ? < e.end_at ORDER BY e.start_at",
            (shift_row["end_at"], shift_row["start_at"])).fetchall()
        return [event_dict(r) for r in rows]

    def with_conflicts(row):
        """The real shift is always saved; report study sessions it now overlaps."""
        out = event_dict(row)
        out["conflicts"] = overlapping_study(row) if row["kind"] == "shift" else []
        return out

    @app.get("/api/events")
    def list_events():
        sql, params = EVENT_SELECT, []
        start, end = request.args.get("from"), request.args.get("to")
        if start or end:
            if not (start and end):
                raise ValidationError("Use both from and to, or neither.")
            sql += " WHERE e.end_at > ? AND e.start_at < ?"
            params = [parse_utc(start, "from"), parse_utc(end, "to")]
        rows = get_db().execute(sql + " ORDER BY e.start_at ASC, e.id ASC", params).fetchall()
        return jsonify([event_dict(r) for r in rows])

    @app.post("/api/events")
    def create_event():
        data = get_json_body()
        reject_unknown(data, {"kind", "title", "start_at", "end_at", "task_id"})
        ev = {
            "kind": data.get("kind"),
            "title": clean_title(data.get("title")),
            "start_at": parse_utc(data.get("start_at"), "Start time"),
            "end_at": parse_utc(data.get("end_at"), "End time"),
            "task_id": data.get("task_id"),
        }
        validate_event(ev)
        db = get_db()
        cur = db.execute(
            "INSERT INTO events (kind, title, start_at, end_at, task_id) VALUES (?, ?, ?, ?, ?) RETURNING id",
            (ev["kind"], ev["title"], ev["start_at"], ev["end_at"], ev["task_id"]),
        )
        new_id = cur.fetchone()[0]
        db.commit()
        return jsonify(with_conflicts(find_event(new_id))), 201

    @app.patch("/api/events/<int:event_id>")
    def update_event(event_id):
        row = find_event(event_id)
        if row is None:
            return not_found("Event", event_id)
        data = get_json_body()
        reject_unknown(data, {"kind", "title", "start_at", "end_at", "task_id"})
        if not data:
            raise ValidationError("No fields to update.")
        ev = event_dict(row)
        if "kind" in data:
            ev["kind"] = data["kind"]
        if "title" in data:
            ev["title"] = clean_title(data["title"])
        if "start_at" in data:
            ev["start_at"] = parse_utc(data["start_at"], "Start time")
        if "end_at" in data:
            ev["end_at"] = parse_utc(data["end_at"], "End time")
        if "task_id" in data:
            ev["task_id"] = data["task_id"]
        validate_event(ev)
        db = get_db()
        db.execute(
            "UPDATE events SET kind = ?, title = ?, start_at = ?, end_at = ?, task_id = ? WHERE id = ?",
            (ev["kind"], ev["title"], ev["start_at"], ev["end_at"], ev["task_id"], event_id),
        )
        db.commit()
        return jsonify(with_conflicts(find_event(event_id)))

    @app.delete("/api/events/<int:event_id>")
    def delete_event(event_id):
        db = get_db()
        cur = db.execute("DELETE FROM events WHERE id = ?", (event_id,))
        db.commit()
        if cur.rowcount == 0:
            return not_found("Event", event_id)
        return jsonify(deleted=event_id)

    # ---------- weekly study availability (local weekday + clock time) ----------
    def availability_rows():
        rows = get_db().execute(
            "SELECT weekday, start_minute, end_minute FROM availability ORDER BY weekday, start_minute").fetchall()
        return [dict(r) for r in rows]

    @app.get("/api/availability")
    def get_availability():
        return jsonify(availability_rows())

    @app.put("/api/availability")
    def put_availability():
        data = get_json_body()
        reject_unknown(data, {"ranges"})
        ranges = data.get("ranges")
        if not isinstance(ranges, list) or len(ranges) > 50:
            raise ValidationError("ranges must be a list of up to 50 time ranges.")
        clean = []
        for r in ranges:
            if not isinstance(r, dict) or set(r) - {"weekday", "start_minute", "end_minute"}:
                raise ValidationError("Each range needs weekday, start_minute, and end_minute.")
            vals = [r.get("weekday"), r.get("start_minute"), r.get("end_minute")]
            if any(isinstance(v, bool) or not isinstance(v, int) for v in vals):
                raise ValidationError("Availability values must be whole numbers.")
            wd, sm, em = vals
            if not 0 <= wd <= 6:
                raise ValidationError("weekday must be 0 (Monday) to 6 (Sunday).")
            if not (0 <= sm < em <= 1440):
                raise ValidationError("Each study window must end after it starts, within one day.")
            clean.append((wd, sm, em))
        clean.sort()
        for a, b in zip(clean, clean[1:]):
            if a[0] == b[0] and b[1] < a[2]:
                raise ValidationError("Study windows on the same day must not overlap.")
        db = get_db()
        db.execute("DELETE FROM availability")
        db.executemany("INSERT INTO availability (weekday, start_minute, end_minute) VALUES (?, ?, ?)", clean)
        db.commit()
        return jsonify(availability_rows())

    # ---------- Find study time ----------
    def parse_tz(name):
        if not isinstance(name, str) or not name or len(name) > 64:
            raise ValidationError("timezone is required (for example America/Chicago).")
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValidationError(f"Unknown timezone: {name}")

    def utc_text(dt):
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def calendar_events(exclude_id=None):
        return [{
            "kind": r["kind"], "task_id": r["task_id"],
            "start": to_dt(r["start_at"]).replace(tzinfo=timezone.utc),
            "end": to_dt(r["end_at"]).replace(tzinfo=timezone.utc),
        } for r in get_db().execute("SELECT * FROM events").fetchall() if r["id"] != exclude_id]

    def compute_plan(task_row, tz, now=None):
        """Return (status, payload) for a task using current calendar data."""
        task = task_dict(task_row)
        base = {"task_id": task["id"], "title": task["title"], "deadline": task["due_at"]}
        if len(task["due_at"]) == 10:
            return "needs_deadline", base
        due = to_dt(task["due_at"]).replace(tzinfo=timezone.utc)
        now = now or current_now()
        if task["completed"]:
            return "completed", base
        if due <= now:
            return "past_due", base
        if not task["estimate_minutes"]:
            return "needs_estimate", base
        availability = availability_rows()
        if not availability:
            return "needs_availability", base
        plan = plan_study_sessions(task["id"], task["estimate_minutes"], due, calendar_events(), availability, tz, now)
        base.update({k: v for k, v in plan.items() if k != "sessions"})
        base["sessions"] = [{"start_at": utc_text(s), "end_at": utc_text(e),
                             "minutes": int((e - s).total_seconds() // 60)} for s, e in plan["sessions"]]
        return "ok", base

    @app.post("/api/tasks/<int:task_id>/study-plan")
    def study_plan(task_id):
        row = find_task(task_id)
        if row is None:
            return not_found("Task", task_id)
        data = get_json_body()
        reject_unknown(data, {"timezone"})
        status, payload = compute_plan(row, parse_tz(data.get("timezone")))
        payload["status"] = status
        return jsonify(payload)

    @app.post("/api/tasks/<int:task_id>/study-plan/confirm")
    def confirm_study_plan(task_id):
        data = get_json_body()
        reject_unknown(data, {"timezone", "request_id", "sessions"})
        tz = parse_tz(data.get("timezone"))
        request_id = data.get("request_id")
        if not isinstance(request_id, str) or not 8 <= len(request_id) <= 100:
            raise ValidationError("request_id is required.")
        sessions = data.get("sessions")
        if not isinstance(sessions, list) or not sessions:
            raise ValidationError("There are no sessions to add.")
        submitted = []
        for s in sessions:
            if not isinstance(s, dict):
                raise ValidationError("Each session needs start_at and end_at.")
            submitted.append((parse_utc(s.get("start_at"), "Session start"), parse_utc(s.get("end_at"), "Session end")))

        db = get_db()
        db.commit()
        db.execute("BEGIN IMMEDIATE")  # one confirmation at a time; protects against double clicks
        try:
            done = db.execute("SELECT task_id, response FROM plan_confirmations WHERE request_id = ?",
                              (request_id,)).fetchone()
            if done is not None:
                db.rollback()
                if done["task_id"] != task_id:
                    raise ValidationError("This request id was already used for another task.")
                result = json.loads(done["response"])
                result["duplicate"] = True
                return jsonify(result), 200
            row = find_task(task_id)
            if row is None:
                db.rollback()
                return not_found("Task", task_id)
            status, plan = compute_plan(row, tz)
            current = [(p["start_at"], p["end_at"]) for p in plan.get("sessions", [])]
            if status != "ok" or current != submitted:
                db.rollback()
                return jsonify(error="Your calendar changed since this suggestion. Refresh the suggestion and try again.",
                               code="stale"), 409
            title = "Study: " + row["title"]
            created = []
            for start_at, end_at in submitted:
                cur = db.execute(
                    "INSERT INTO events (kind, title, start_at, end_at, task_id) VALUES ('study', ?, ?, ?, ?) RETURNING id",
                    (title[:MAX_TITLE], start_at, end_at, task_id))
                created.append(event_dict(find_event(cur.fetchone()[0])))
            result = {"created": created, "task": task_dict(find_task(task_id))}
            db.execute("INSERT INTO plan_confirmations (request_id, task_id, created_at, response) VALUES (?, ?, ?, ?)",
                       (request_id, task_id, now_utc(), json.dumps(result)))
            db.commit()
            return jsonify(result), 201
        except Exception:
            if db.in_transaction:
                db.rollback()
            raise

    # ---------- Resolve a schedule conflict ----------
    def compute_replacement(ev_row, tz):
        """Replacement slots for a conflicted study session.

        Reuses plan_study_sessions: the session's own old slot is released for this
        calculation (it is excluded from busy events), while every shift - including the
        new one - and every other session stays busy. Searches until the linked
        assignment's deadline, or for the next 7 days when the session has no assignment.
        """
        ev = event_dict(ev_row)
        minutes = int((to_dt(ev["end_at"]) - to_dt(ev["start_at"])).total_seconds() // 60)
        base = {"event": ev, "minutes": minutes, "sessions": [], "deadline": None}
        if ev["kind"] != "study":
            return "not_study", base
        if not ev["conflict"]:
            return "no_conflict", base
        now = current_now()
        if ev["task_id"] is not None:
            task = task_dict(find_task(ev["task_id"]))
            base["task"] = task
            if task["completed"]:
                return "task_completed", base
            if len(task["due_at"]) == 10:
                return "needs_deadline", base
            due = to_dt(task["due_at"]).replace(tzinfo=timezone.utc)
            if due <= now:
                return "past_due", base
        else:
            due = now + timedelta(days=7)
        base["deadline"] = utc_text(due)
        availability = availability_rows()
        if not availability:
            return "needs_availability", base
        # task_id=-1 matches no session, so nothing already "counts", so we look for the session's full length.
        plan = plan_study_sessions(-1, minutes, due, calendar_events(exclude_id=ev["id"]), availability, tz, now)
        base["planned_minutes"] = plan["planned_minutes"]
        base["shortfall_minutes"] = plan["shortfall_minutes"]
        base["sessions"] = [{"start_at": utc_text(s), "end_at": utc_text(e),
                             "minutes": int((e - s).total_seconds() // 60)} for s, e in plan["sessions"]]
        return "ok", base

    @app.post("/api/events/<int:event_id>/resolve/preview")
    def resolve_preview(event_id):
        row = find_event(event_id)
        if row is None:
            return not_found("Event", event_id)
        data = get_json_body()
        reject_unknown(data, {"timezone"})
        status, payload = compute_replacement(row, parse_tz(data.get("timezone")))
        payload["status"] = status
        return jsonify(payload)

    @app.post("/api/events/<int:event_id>/resolve")
    def resolve_confirm(event_id):
        data = get_json_body()
        reject_unknown(data, {"timezone", "sessions"})
        tz = parse_tz(data.get("timezone"))
        sessions = data.get("sessions")
        if not isinstance(sessions, list) or not sessions:
            raise ValidationError("There are no replacement times to save.")
        submitted = []
        for s in sessions:
            if not isinstance(s, dict):
                raise ValidationError("Each replacement needs start_at and end_at.")
            submitted.append((parse_utc(s.get("start_at"), "Replacement start"),
                              parse_utc(s.get("end_at"), "Replacement end")))
        db = get_db()
        db.commit()
        db.execute("BEGIN IMMEDIATE")  # move the session atomically; a second click waits, then sees it is gone
        try:
            row = find_event(event_id)
            if row is None:
                db.rollback()
                return jsonify(error="This study session was already moved or deleted. Refresh to see your schedule.",
                               code="gone"), 409
            status, plan = compute_replacement(row, tz)
            current = [(p["start_at"], p["end_at"]) for p in plan["sessions"]]
            if status != "ok" or current != submitted:
                db.rollback()
                return jsonify(error="Your calendar changed since these times were suggested. Refresh and try again.",
                               code="stale"), 409
            db.execute("DELETE FROM events WHERE id = ?", (event_id,))
            created = []
            for start_at, end_at in submitted:
                cur = db.execute(
                    "INSERT INTO events (kind, title, start_at, end_at, task_id) VALUES ('study', ?, ?, ?, ?) RETURNING id",
                    (row["title"], start_at, end_at, row["task_id"]))
                created.append(event_dict(find_event(cur.fetchone()[0])))
            db.commit()
            return jsonify(removed=event_id, created=created,
                           shortfall_minutes=plan["shortfall_minutes"]), 200
        except Exception:
            if db.in_transaction:
                db.rollback()
            raise

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=int(os.environ.get("PORT", "5000")))
