# Work & Study – Weekly Planner

A weekly planning app for students who work while attending college. Work shifts, study
sessions, and assignment deadlines share one week calendar, and a **Needs planning** panel
shows which assignments still need study time scheduled.

Built with HTML, CSS, plain browser JavaScript, Python Flask, and SQLite (Python's
built-in `sqlite3` module). Flask serves everything; no frontend build step or
separate frontend server is needed.

## Folder contents

```
planner/
  app.py                 Flask app, JSON API, SQLite setup, validation
  scheduling.py          Find study time: deterministic planning function
  templates/index.html   Page markup
  static/styles.css      Styles
  static/app.js          Browser logic (fetch, filters, forms, reminders)
  requirements.txt       Python packages
  tests/test_api.py      API tests for tasks (temporary database)
  tests/test_events.py   API tests for shifts, study sessions, estimates, upgrades
  tests/test_scheduling.py Find study time tests (planner function + preview/confirm API)
  tests/test_conflicts.py Schedule-change tests (shift over study, Resolve conflict)
  tests/browser_check.py Optional end-to-end browser test (needs Playwright)
  tests/browser_conflicts.py Optional browser test for conflicts, Overview, refresh and restart
```

## Run locally on Windows (PowerShell)

Requires Python 3.9 or newer (`py --version`).

```powershell
cd planner
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py app.py
```

Open **http://127.0.0.1:5000** in your browser. Stop the server with `Ctrl+C`.

If PowerShell refuses to run `Activate.ps1`, run this once, then activate again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Next time, start with:

```powershell
cd planner
.\.venv\Scripts\Activate.ps1
py app.py
```

### Where the data is stored

- Default SQLite file: `planner\planner.db` (next to `app.py`).
- It is created automatically, with an empty `tasks` table, on the first run.
- To reset the planner, stop the server and delete `planner.db`.
- To use another file, set `PLANNER_DB_PATH` before starting:

```powershell
$env:PLANNER_DB_PATH = "C:\Users\<you>\planner-data\planner.db"
py app.py
```

## Run the tests

API tests (no extra packages; each test uses a temporary database):

```powershell
py -m unittest discover -s tests -v
```

Optional browser test (starts the real server on a temporary database, uses a simulated
clock in the America/Chicago timezone, checks the calendar, study hours, the Find time preview
and confirmation, reminders, filters,
phone layout, restarts Python, and checks the data survived):

```powershell
py -m pip install playwright
py -m playwright install chromium
py tests\browser_check.py
py tests\browser_conflicts.py
```

The browser test sets `PLANNER_TESTING=1` for its own server, which enables a test-only
`/api/_test/clock` endpoint to simulate dates. Never set it in normal use or production.

## Screens

- **Week Planner** (main view, `#week`): seven day columns, a time gutter, and cards placed
  by their real start and end times. Deadlines sit in a separate **Due** row above the
  grid so a due time never looks like a scheduled session. Today is highlighted and a red
  line marks the current time. Use the arrows or **Today** to change weeks.
  - Muted blue = **Work shift**, violet = **Study session**, amber = **Deadline**. Every
    card also shows its type as text.
  - Click (or press Enter on) any card to see details, edit, delete, mark complete, or
    find time.
  - Keyboard: Tab to a card, then use the arrow keys (up/down within a day,
    left/right across days).
- **Needs planning** panel: upcoming pending assignments with effort still to schedule
  (estimate minus linked study sessions), due time, and **Find time**.
- **Study hours** (sidebar): choose which hours you can study on each weekday. They are
  stored as local weekday + clock time, so "Monday 6–9 PM" stays 6–9 PM after
  daylight-saving changes. If none are set, Find time asks you to set them first.
- **Find time** (planned in Python, `scheduling.py`):
  1. Remaining minutes = estimate − linked study sessions that end by the deadline and
     don't overlap a work shift.
  2. Searches your study hours from now (next quarter hour) until the deadline, minus every
     shift and session. Touching events are fine: a shift ending at 6 PM allows study at 6 PM.
  3. Takes the earliest free time in blocks of up to 60 minutes (at least 15), with a
     shorter last block so the total never exceeds what's needed.
  4. Shows a preview: date, start, end, and length of each session, plus a sentence such as
     "90 of 120 minutes fit before Thursday, Nov 19 at 8 PM. You still need 30 minutes."
     If nothing fits it shows the deadline and an **Edit study hours** button. If an older
     task has no estimate, the preview asks for one first.
  5. Nothing is saved until you click **Add sessions to calendar**. The server recomputes
     the plan; if your calendar changed it asks you to refresh the suggestion. Accepted
     sessions are saved together in one transaction, and a repeated click (same request
     id) never creates duplicates.
- **Add** menu: Task or deadline, Work shift, Study session. Overnight shifts are
  supported (an end time earlier than the start ends the next day).
- **Overview** (`#overview`): today's agenda, this week's hours of shifts and study, and
  upcoming deadlines.
- **Tasks** (`#tasks`): the full task list with category (All / Work / College /
  Personal) and status (All / Pending / Completed) filters, complete/reopen, edit, and
  delete with confirmation.
- **Phone**: a day selector and a single-day agenda, with **Find time** and **Add** pinned
  to the bottom of the screen.
- **Example week**: the sidebar switch shows realistic sample items ("Database design
  assignment", "Meeting with clients", "Review SQL joins"). They are generated in the
  browser, marked "Example", can't be edited, and are never sent to the server.
- A task is labeled **Overdue** only when its due time has passed and it is still pending.
- Times are typed in local time, converted to UTC by `app.js` before saving, and shown
  in local time again.

### In-page reminders

A task appears in the **Reminders** panel when it is pending, its reminder time has
arrived, and the reminder has not been dismissed. List filters never hide this panel.

- Checked on page load, every 10 seconds while the tab is visible, and right away when
  you return to the tab. Each check reloads tasks from SQLite.
- **Dismiss** saves `reminder_acknowledged_at`; the task stays pending.
- **Mark complete** saves completion and removes the reminder.
- Changing a reminder time clears the old acknowledgment so the new reminder can fire.
- Missed reminders appear the next time the page is opened. Example: reminder 5 PM,
  due 9 PM, page reopened at 6 PM: the reminder shows, the task is pending and on time
  until 9 PM.
- Reminders stay inside the page: no email, browser notifications, or background service.

## Data model

### `tasks`

| Column | Type | Notes |
| --- | --- | --- |
| id | INTEGER | Primary key |
| title | TEXT | Required, not blank, max 200 characters |
| category | TEXT | `Work`, `College`, or `Personal` |
| due_at | TEXT | UTC, ISO 8601, e.g. `2026-11-20T05:59:00Z` |
| reminder_at | TEXT | Optional, UTC, must be at or before `due_at` |
| completed | INTEGER | 0 or 1 |
| reminder_acknowledged_at | TEXT | Optional, UTC, set when a reminder is dismissed |
| estimate_minutes | INTEGER | Optional estimated effort in minutes, 15 to 6000 |

### `events` (work shifts and study sessions)

| Column | Type | Notes |
| --- | --- | --- |
| id | INTEGER | Primary key |
| kind | TEXT | `shift` or `study` |
| title | TEXT | Required, not blank, max 200 characters |
| start_at | TEXT | UTC |
| end_at | TEXT | UTC, after `start_at`, at most 16 hours later |
| task_id | INTEGER | Optional, study sessions only; set to empty if the task is deleted |

### `availability` (weekly study hours, local time)

| Column | Type | Notes |
| --- | --- | --- |
| id | INTEGER | Primary key |
| weekday | INTEGER | 0 = Monday … 6 = Sunday |
| start_minute | INTEGER | Minutes after local midnight, 0–1439 |
| end_minute | INTEGER | After `start_minute`, up to 1440 (midnight) |

### `plan_confirmations`

Stores each confirmed `request_id` and its result so a repeated confirmation returns the
same answer instead of adding sessions twice.

Older `planner.db` files are upgraded automatically on start: the `events` table and the
`estimate_minutes` column are added and existing tasks are kept.

All SQL uses parameter placeholders (`?`).

## JSON API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/tasks` | List tasks (includes `scheduled_minutes` from linked study sessions) |
| POST | `/api/tasks` | Create a task |
| PATCH | `/api/tasks/<id>` | Edit fields, change completion, or acknowledge a reminder |
| DELETE | `/api/tasks/<id>` | Delete a task |
| GET | `/api/events` | List shifts and sessions (optional `?from=…&to=…` in UTC) |
| POST | `/api/events` | Create a shift or study session |
| PATCH | `/api/events/<id>` | Edit a shift or session |
| DELETE | `/api/events/<id>` | Delete a shift or session |
| GET | `/api/availability` | Weekly study hours |
| PUT | `/api/availability` | Replace study hours: `{"ranges": [{"weekday": 0, "start_minute": 1080, "end_minute": 1260}]}` |
| POST | `/api/tasks/<id>/study-plan` | Preview: `{"timezone": "America/Chicago"}` → `status` (`ok`, `needs_estimate`, `needs_availability`, `past_due`, `completed`) and proposed `sessions` |
| POST | `/api/tasks/<id>/study-plan/confirm` | Save: `{"timezone", "request_id", "sessions"}` → `201`; repeat → `200` with `"duplicate": true`; changed calendar → `409` |

Task body:

```json
{ "title": "Database design assignment", "category": "College",
  "due_at": "2026-11-20T05:59:00Z", "reminder_at": "2026-11-19T23:00:00Z",
  "estimate_minutes": 360 }
```

Event body:

```json
{ "kind": "study", "title": "Review SQL joins",
  "start_at": "2026-11-18T01:00:00Z", "end_at": "2026-11-18T02:30:00Z", "task_id": 1 }
```

Task PATCH accepts any of `title`, `category`, `due_at`, `reminder_at` (`null` clears it),
`estimate_minutes`, `completed` (true/false), and `acknowledge_reminder: true`.

Errors return JSON such as `{"error": "Title is required."}` with status `400`
(invalid input), `404` (not found), or `409` (calendar changed since the preview).

Timestamps are stored in UTC (`…Z`) and shown in the browser's local time. The browser
sends its IANA timezone so the server can apply weekly study hours in local time
(`tzdata` supplies timezone data on Windows).

## When the work schedule changes

- Saving a work shift is never blocked. If a new or extended shift overlaps a study
  session, the session is flagged **Schedule conflict** (striped red on the calendar), the
  assignment appears in **Needs planning**, and the original session stays on the calendar.
- Conflicts are calculated from the saved shifts and sessions each time, so they stay
  correct after a refresh or a Flask restart. Conflicted study time does not count as
  scheduled for its assignment.
- **Resolve conflict** shows the original session and replacement times before the
  deadline (or the next 7 days if the session has no assignment). It reuses
  `plan_study_sessions`: the session's old slot is released for the calculation, while all
  shifts, including the new one, stay busy. **Accept replacement** deletes the old session
  and adds the new ones in one SQLite transaction; **Keep original for now** changes
  nothing. If nothing fits, it shows exactly how many minutes still need a slot.
- Scheduling study time never completes an assignment. Mark it complete yourself.

API: `POST /api/events/<id>/resolve/preview` with `{"timezone": "America/Chicago"}`, then
`POST /api/events/<id>/resolve` with the same timezone and the previewed `sessions`.
Returns `409` if the calendar changed or the session was already moved. Shift create/edit
responses include `conflicts`, the study sessions the shift now overlaps; events include
`conflict`, and tasks include `conflict_minutes` and `conflict_count`.

## Three-minute presentation walkthrough

Before presenting: delete `planner.db` (or point `PLANNER_DB_PATH` at a fresh file),
start the app, and open http://127.0.0.1:5000.

1. **Problem (0:00–0:20).** "A student who works needs shifts, study time, and deadlines
   in one week." Point out the week range, the highlighted day, and the current-time line.
2. **Example week (0:20–0:40).** Turn on **Show example week** to show the full design:
   blue shifts, violet study sessions, amber deadlines in the Due row. Note examples are
   never saved. Turn it off.
3. **Add real items (0:40–1:30).** Use **Add**:
   - Task: *Database design assignment*, College, due tomorrow 11:59 PM, effort 240 minutes,
     reminder 1–2 minutes from now.
   - Work shift: *Meeting with clients*, today 4–9 PM.
   Show the shift placed at its real times and the deadline in the Due row.
4. **Plan the work (1:30–2:00).** In **Needs planning**, click **Find time**. If asked,
   set study hours (e.g. weekdays 6–10 PM). The preview lists 60-minute sessions that skip
   the shift (one can start the minute it ends) and explains how many minutes fit. Click
   **Add sessions to calendar**; the panel now shows less time left.
5. **Validation and reminder (2:00–2:30).** Try a reminder later than the due time to show
   the error. When the reminder appears (within 10 seconds of its time), click
   **Dismiss**, refresh, and show it stays dismissed.
6. **Tasks, phone, persistence (2:30–3:00).** Open **Tasks**, filter College + Pending.
   Narrow the window to show the phone day agenda. Stop the server (`Ctrl+C`), run
   `py app.py` again, refresh: everything is still there.

## Deploying to a Python host with persistent disk

Use any Linux Python host that offers a **persistent disk or volume** (for example
Render with a Disk, Railway with a Volume, Fly.io with a Volume, or PythonAnywhere,
whose home directory is persistent). SQLite needs a disk that survives restarts and
redeploys; hosts with only temporary file systems will lose the data.

1. **Code:** push this repository (or just the `planner/` folder) to the host. Set the
   service's root/working directory to `planner`.
2. **Build command:**

   ```bash
   pip install -r requirements.txt
   ```

3. **Persistent disk:** attach a disk/volume and note its mount path, e.g. `/var/data`.
4. **Environment variable:**

   ```
   PLANNER_DB_PATH=/var/data/planner.db
   ```

   The file and table are created automatically on first start.
5. **Production start command** (Gunicorn; the host supplies `$PORT`):

   ```bash
   gunicorn --workers 1 --threads 4 --bind 0.0.0.0:$PORT app:app
   ```

   One worker keeps SQLite writes simple; threads handle concurrent requests. If the host
   does not set `$PORT`, replace it with the port it expects (often `8000` or `10000`).
   Do not use `py app.py` or `FLASK_DEBUG=1` in production.

   On PythonAnywhere, instead of a start command, point the WSGI file at
   `from app import app as application` and set `PLANNER_DB_PATH` at the top of that file
   to a path in your home directory.
6. **Single instance:** run one instance only. SQLite on one disk is not shared between
   multiple machines.

### Final deployment check

After the first deploy:

1. Open the public URL. The planner loads and shows **Add your first task**.
2. Create a fictional task, e.g. *Deployment check – Send weekly shift availability*,
   Work, due tomorrow at 5:00 PM, and mark it complete. Add a fictional work shift for
   tomorrow too.
3. Restart the service from the host's dashboard (or trigger a redeploy).
4. Reload the public URL. The task must still be there, still completed, with the same
   local due time, and the shift must still be on the calendar.
5. If it is missing, `PLANNER_DB_PATH` is not on the persistent disk: check the mount
   path and the variable, then repeat.
6. Delete the check task and shift.

Deployment itself is a separate step; nothing in this folder deploys automatically.
