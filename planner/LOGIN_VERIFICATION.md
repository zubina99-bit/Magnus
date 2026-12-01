# Public login verification

## Delivered
- One shared public login design in the visible entry and standalone Flask application.
- Midnight drafting-table composition, ivory sign-in sheet and lilac calendar sample.
- Five-second opening, Skip intro, keyboard-accessible shift extension, stable study event ID, Replay, and expandable architecture view.
- Real registration and sign-in with Login ID/password only, hashed passwords, server-side sessions, logout and account-isolated SQLite planners.
- Existing planner and scheduling features retained; new registrations start empty.
- A short README with startup, architecture, storage, demo and deployment instructions.

## Actually checked here
Environment: Linux, Python, Chromium and temporary SQLite databases.

- **117 Python tests passed:** 105 existing planner tests and 12 authentication tests.
- **218 browser checks passed:** 38 new login/sample checks and all 180 existing task, scheduling/demo, conflict, voice-draft and reminder checks.
- **5 preview tests passed:** route matching and existing AI draft validation.
- Visible preview registration → real Python planner → task creation → refresh → logout completed successfully, with no browser runtime errors.
- Correct and incorrect login, inline error retention, Enter submission, password visibility, keyboard tab order, and password-manager autocomplete.
- Typed text and focus remained unchanged during the five-second animation; form coordinates did not move.
- Study session moves from Tuesday 6–7 PM to 7–8 PM using the same DOM node/event ID; Wednesday 9 PM deadline remains unchanged.
- Replay, Skip, architecture expansion/collapse and reduced-motion instant states.
- Login and sample layouts at 1366×768, 390px and 320px; screenshots visually inspected. Calendar label readability improved and expanded planes no longer cross the controls.
- Actual Flask stop/restart preserved the authenticated session and saved task. Python tests also cover completion persistence, account separation, expired/revoked sessions, cross-origin request rejection, login throttling and demo-cookie isolation.
- Latest automatic preview check: build OK. JavaScript syntax check passed.

The feature regression tests explicitly bypass sign-in inside their temporary test server; real auth tests and the new login browser test do not.

## Not checked or deployed
- Windows/PowerShell execution, Safari/Firefox and real phone password managers.
- Classroom projector readability, zoom settings and physical devices.
- Physical microphone/speech service recognition. The public sample requests no microphone access; older speech events are simulated in feature tests.
- Public HTTPS hosting, production cookies/proxy settings, persistent hosted volume and post-deployment restart. Publishing the preview alone does not host Python.

## Storage caveat
Existing pre-account data remains in its original SQLite file and is not exposed to new registrants. Assigning that legacy data to a specific account requires a separate explicit ownership decision. New account data and demos are stored separately; the README documents backup locations.

## Screenshots and recording
Desktop, mobile sign-in, mobile calendar, expanded architecture, and a silent motion preview are supplied in Files. The recording contains only the public sample, not typed passwords or account data.