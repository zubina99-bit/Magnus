# Magnus

HTML, CSS and browser JavaScript, served by Python Flask, with SQLite storage.
The public `/` page is the new sign-in page; successful sign-in opens `/magnus` (the old `/planner` URL redirects there).
The same login design is visible in the Lovable preview. Running this folder does
**not** require a separate frontend server.

## Start locally

Windows PowerShell, from the repository folder:

```powershell
cd planner
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open **http://127.0.0.1:5000**. Stop with `Ctrl+C`; restart with the last command.
On Linux/macOS, use `python3 -m venv .venv`, `.venv/bin/pip install -r requirements.txt`,
then `.venv/bin/python app.py` from `planner/`.

## Sign in and demonstrate

**Quick classroom login:** Login ID **admin**, Password **admin**. This opens a
clearly labeled, browser-isolated practice workspace, not an administrator account.
Each browser gets different demo data; personal accounts are not accessible.
Sign-out/relogin in the same browser retains the practice data for seven days while
its opaque classroom cookie remains. Do not enter personal data in the demo.
Normal personal accounts still require strong passwords.
Verified: 120 Python tests passed, including three classroom-login isolation tests;
the visible admin login, task save and sign-out were also checked in Chromium.

1. The page opens on the desk photograph. Scroll: a calendar sheet traces the notebook
   cover, lifts off it and straightens into a fictional **Sample week** (nothing is saved).
2. Keep scrolling: **Meeting with clients** extends from **6 PM** to **7 PM**, the overlap is
   outlined, and the same violet study card moves from Tuesday **6–7 PM** to **7–8 PM**.
   Wednesday's **9 PM** deadline stays. Caption: "Meeting extended. Study moved to 7–8 PM."
3. Scroll up to put the sheet back on the notebook. On phones, sign-in sits under the photo
   and **Reveal sample week** plays the same scene. Reduced motion shows the finished week.
4. Choose **Create account**. Select a Login ID (3–40 letters, numbers, `.`, `-`, `_`)
   and a password (10–128 characters). IDs are case-insensitive. Passwords are hashed.
   There are no email addresses, extra profiles or password-recovery emails.
5. Add a fictional task, refresh, sign out and back in. Your task remains.
   Stop and restart Flask: the saved session and tasks remain. Sign out revokes that session.

After signing in, the existing **Load demo week** action opens the separate,
fixed-clock classroom scenario: Monday 9 AM, Tuesday 6–8 PM study booking,
an extra Tuesday 6–7 PM shift, and Wednesday 6–7 PM conflict replacement.
The final assignment has exactly 120 scheduled minutes and stays pending.
See [PLANNER_GUIDE.md](PLANNER_GUIDE.md) for the complete task, voice and reminder walkthroughs.

## How it works and where data lives

- **Browser:** displays the page and sends changes to relative `/api/...` URLs.
  Local entered times convert to UTC; saved times display locally.
- **Flask:** checks sign-in, task details, reminders and study-time requests.
- **SQLite:** saves accounts, hashed passwords and hashed session tokens in `planner/planner.db`.
  Each account's complete planner is in `planner/planner.db.accounts/<account UUID>.db`.
  Its isolated demos are beside that account file in `<account file>.demos/`.

`PLANNER_DB_PATH` changes the root database location and adjacent account/demo locations:

```powershell
$env:PLANNER_DB_PATH = "C:\planner-data\planner.db"
.\.venv\Scripts\python.exe app.py
```

Old pre-account tasks are preserved in the root database, but **not handed to the first
visitor who registers**. They need an explicit owner-migration decision before being
shown in an account. Back up the root file **and** adjacent account/demo directories;
do not submit them with source code or place them in a publicly served directory.

Sessions use HttpOnly, SameSite=Strict cookies and expire after seven days. Cross-origin
mutations are rejected. Five incorrect logins trigger a ten-minute pause for that ID/source.
The public sample never changes saved tasks. Reduced motion displays the finished scene
and changes its state instantly.

## Verification

### Current scroll-driven login (November 20, 2026)

Verified on Linux/Chromium: all **120 Python tests**, **8 preview/sample-rule tests**,
and **40 standalone login browser checks** passed. Checked the opening frame at
1366×768, overlap, final placement, reverse scrolling, the same persistent study card,
6/7/8 PM selectors, keyboard skip, focus and text retention, reduced motion, and
390px/320px phone layouts. Real registration, sign-in, task save, refresh, logout and
Flask-restart persistence passed using temporary SQLite databases.

The actual visible preview was also checked: **admin/admin** sign-in opened the planner,
a fictional task saved and survived refresh, and logout returned to the public page.
The temporary verification task was removed. No browser runtime errors occurred.
Screenshots and a short silent recording were captured during the standalone check;
credential entry was not recorded. Windows, Safari/Firefox, real touch scrolling,
projector readability and public deployment remain manual checks.

The standalone desk image is locally bundled in `static/desk-dusk.png`; the visible
preview uses the matching hosted asset. The sample is never written to account storage.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
# Optional browser tests:
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe tests\browser_login.py
```

**Verified in this environment (Linux + Chromium, temporary SQLite databases):**
117 Python tests (105 existing planner rules + 12 real authentication tests),
38 new browser checks for registration, incorrect/correct login, Enter submission,
password visibility, keyboard access, typing while animation plays, shift extension,
Replay, Skip, architecture view, reduced motion, phone layouts, and session/task
persistence through an actual Flask restart. The form and scene were inspected at
1366×768, 390px and 320px. The visible preview's Python connection is checked separately.
Those earlier checks covered the previous timed sample; the current scroll scene is checked separately below.

All 180 existing browser checks also passed: 65 task/agenda, 30 classroom demo,
26 conflict/Overview, 33 voice draft, and 26 reminder checks. Five preview routing/AI
schema tests passed. The visible preview was separately verified through real
registration, task creation, refresh and sign-out, with no browser runtime errors.

The legacy feature browser tests use `tests/serve_legacy.py` with an explicit test-only
account bypass; normal `app.py` never enables it. `browser_login.py` exercises the real
account flow without that bypass. Never deploy `tests/serve_legacy.py` or enable
`PLANNER_TESTING` in production.

**Still manual:** Windows startup, Safari/Firefox, actual phone password managers,
classroom projector readability, real microphone recognition in the signed-in planner,
and HTTPS deployment. The sample animation does not demonstrate real speech recognition.

## Deployment is a separate step

Use a Python host with persistent disk and HTTPS, working directory `planner/`:

```bash
pip install -r requirements.txt
# Set PLANNER_DB_PATH=/var/data/planner.db on the persistent volume.
# Set PLANNER_COOKIE_SECURE=1 behind HTTPS.
gunicorn --workers 1 --threads 4 --bind 0.0.0.0:$PORT app:app
```

The proxy must preserve the public Host header (and Origin) for request checks.
Keep the account files and their demo directories on the same persistent volume.
Do not enable `FLASK_DEBUG` or `PLANNER_TESTING`. No host/provider is claimed or deployed.
Final hosted check: create a fictional task, restart the service, sign in and verify
it remains, then remove it. Add further hardening/monitoring before broad public use.

The editor's preview bridge forwards requests to a local Python process on port 5010;
it is **development-only**, not a deployable Python service. Publishing the TanStack
preview alone cannot host Flask/SQLite. Deploy the standalone Python folder to make
real sign-in available at a public URL. If the sandbox is restarted, restart its Flask
preview process with `PORT=5010 python3 planner/app.py` (and the desired database path).
