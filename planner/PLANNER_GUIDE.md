> Detailed pre-login feature guide. The current [README](README.md) governs startup, account storage, authentication and deployment. Its current checks supersede older totals below.

# Work and Study Planner — classroom demo

A self-contained HTML, CSS, browser JavaScript, Python Flask and SQLite app.
**Run this folder locally** for the complete standalone Python application; the visible preview now shares its login page. No separate frontend server is needed.

## Local startup

Windows PowerShell, from the repository folder:

```powershell
cd planner
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open **http://127.0.0.1:5000**. Stop with `Ctrl+C`. Next time, use the last command.
Using the environment's Python directly avoids PowerShell activation-policy changes.

On Linux/macOS:

```bash
cd planner
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Real data is in `planner/planner.db`, created empty on first run. To choose a different
persistent location, set `PLANNER_DB_PATH` before starting (PowerShell example):

```powershell
$env:PLANNER_DB_PATH = "C:\planner-data\planner.db"
.\.venv\Scripts\python.exe app.py
```

## Three-minute demonstration

1. **Load (0:00–0:30).** Click **Load demo week**, choose any day of the week to present,
   and confirm. The containing Monday starts at **9 AM**, frozen for the entire demo.
   The **Demo mode active** banner shows that clock and your local timezone.
2. **Explain (0:30–1:00).** Open **Study hours**: Monday, Tuesday and Wednesday are
   **6–8 PM**, Thursday is off. The **Database design assignment** needs **120 minutes**
   and is due **Thursday at 8 PM**. A **Meeting with clients** fills Monday **6–8 PM**.
3. **Plan (1:00–1:30).** In **Needs planning**, click **Find time**. The preview offers
   **Tuesday 6–7 PM and 7–8 PM**. Click **Add sessions to calendar**. This schedules
   120 minutes; the assignment remains pending.
4. **Change work (1:30–2:00).** Use **Add → Work shift**. Title: **Extra Tuesday shift**.
   Date: that Tuesday. Start **18:00**, end **19:00**. Save. Only the Tuesday **6–7 PM**
   study session gets **Schedule conflict**; the **7–8 PM** session remains valid.
5. **Resolve (2:00–2:30).** Click **Resolve conflict**. The original remains visible
   until you accept. The earliest replacement is **Wednesday 6–7 PM**. Click
   **Accept replacement**. Tuesday **7–8 PM** is unchanged and the assignment again
   has exactly **120 minutes scheduled**, still pending. **Overview** shows **3 h work**,
   **2 h study**, and **0 minutes** needing a slot.
6. **Persistence (2:30–3:00).** Refresh, then stop and restart Python: the events, totals,
   status and fixed demo clock stay the same. **Load demo week** resets the scenario
   without duplicates. **Return to real mode** restores your own unchanged tasks and
   study hours, on the actual clock.

Demo data is saved separately under `<real database path>.demos/`, with one workspace
per browser cookie. Different browsers do not reset each other's demo. Keep the cookie
when restarting to reopen the same workspace; loading again starts fresh. Demo files
are not automatically deleted: remove that directory only with Flask stopped when no
presenter needs its saved demo. Never delete the real database to prepare a presentation.
Desktop calendar columns scroll sideways within the calendar so overlapping event titles
stay readable; phones show a single-day agenda. Click any event for its full details.

## How the pieces work together

- **Browser:** HTML makes the page, CSS makes it readable, and JavaScript handles forms,
  filters and the calendar. It sends changes to Flask using `fetch()` and relative
  `/api/...` addresses. Entered times are local; saved times are UTC and read back locally.
- **Flask:** Python serves the page and checks requests before saving them. It also finds
  free study slots and replacement times, avoiding shifts and other sessions.
- **SQLite:** a file holds tasks, work shifts, study sessions and study hours. Refreshing
  or restarting Python reads the same saved data. Demo requests use a separate file.

Reminders stay in the page. In **real mode**, they are checked on load, every 10 seconds
while visible and on tab return, independently of filters. Dismissal is saved; completion
stops a reminder; changing the reminder time clears the old dismissal. Demo time never
advances, so use real mode for a live reminder demonstration.

## Speak to plan

Next to **Add**, click **Speak to plan**. **Start listening** requests microphone access;
**Stop** ends listening, and closing or cancelling stops capture. You can always type in
the same box. The browser's speech recognition may require an internet connection and
may send speech to its browser vendor; the planner does not record or store audio.
Microphone access needs localhost or HTTPS and a supporting browser (try Chrome/Edge).
Permission denial, unsupported recognition or speech errors leave typing available.

Try this short demonstration:

1. Speak or type **Cloud computing assignment due 11/25/2026, set a reminder for that**.
   Click **Review plan**. The title, College category and date appear; the deadline says
   **Time unspecified**, not midnight. It asks **When should I remind you, and should it repeat?**
2. Speak or type **Every day at 7 PM. I need two hours to finish it**, then click
   **Apply follow-up**. The same draft now shows daily reminders and a 120-minute estimate.
3. Check the editable fields and full deadline/next-reminder preview, then click
   **Create task and reminder**. Both save together; repeated clicks cannot create duplicates.
   Cancel before saving discards the draft. Failed saves keep your entries.
4. Click **Find study time**. If the deadline has no time, choose one explicitly. If effort
   is missing, enter it. The existing scheduler previews real free slots around shifts;
   nothing is booked until you accept. Scheduling never completes the assignment.

The English parser also supports **next Wednesday**, **November twenty-fifth**,
**remind me the day before**, and **every two hours**. A conflicting weekday and explicit
date offers a date choice rather than guessing. For "day before" with no time, supply a
time in the follow-up or edit the review. Unrecognized or incomplete phrasing is handled
by editing the fields; this is a focused classroom parser, not unrestricted AI conversation.
Use your chosen presentation week for dates in demo mode: it uses the fixed Monday clock,
not the real presentation date. The November example above assumes the 2026 week.

Date-only deadlines stay as calendar dates in SQLite with their timezone. They become
overdue only after that local date ends; study planning requires an exact deadline time.
Daily and weekly reminders retain local clock time through daylight-saving changes. Hourly reminders
repeat every N hours from an explicitly selected first reminder; voice asks for that time if missing. Dismiss acknowledges occurrences up to now;
the next occurrence can fire while the task stays pending. Missed reminders are shown on
return, without duplicate panels. Repeats end at the deadline or on completion. Changing
the reminder time or repeat resets its acknowledgment. Edit these settings in **Tasks → Edit**.

## In-app reminder schedules

Voice entry, the regular task form and **Edit reminder** use the same settings:
**Once**, **Daily** at the selected local time, **Weekly** on checked weekdays at that time,
or **Every N hours** from the selected start. For a relative one-time reminder, choose
**Once → Day before deadline** and its time, or say **the day before at 6 PM**.
SQLite upgrades preserve existing one-time reminders and dismissals; no audio is stored.

Each review/settings view shows **Repeats**, **Next reminder**, and the next three upcoming
occurrences (fewer when the deadline leaves fewer). Task details show the same information;
rows show a compact schedule and next-time line. **Edit reminder** changes only reminder
settings. **Turn off reminders** disables them without completing or deleting the task.

Reminders are checked every 10 seconds while visible and immediately on tab return. If
several occurrences were missed, one notice per pending task reports the number and the
next scheduled time. Dismiss acknowledges missed occurrences through the current clock,
leaving future reminders scheduled. Polling, previews, refreshes and multiple tabs do not
insert reminder records; simultaneous dismissals update the same SQLite task. Each open
tab can display its own copy of the same notice until it refreshes, not a separate saved
notification. Reminders stop when completed or after the deadline; overdue pending tasks
remain visible. Date-only deadlines allow reminders until their local calendar day ends.

The automated Friday demonstration uses the isolated demo workspace, with its clock set
to **November 20, 2026, 6 PM, America/Chicago**. It enters **Cloud computing assignment due
November 25, remind me every day at 7 PM**, previews **Nov 20, 21 and 22 at 7 PM**, advances
to 7 PM, dismisses the first occurrence, checks **Nov 21 at 7 PM**, then completes the task
and verifies reminders stop. The clock-adjustment endpoint exists only with
`PLANNER_TESTING=1`; normal demo mode stays frozen and normal real mode uses actual time.

## Checks and remaining manual steps

Run Python tests from `planner/`:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Optional browser checks (install separately):

```powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe tests\browser_demo.py
.\.venv\Scripts\python.exe tests\browser_check.py
.\.venv\Scripts\python.exe tests\browser_conflicts.py
.\.venv\Scripts\python.exe tests\browser_voice.py
.\.venv\Scripts\python.exe tests\browser_reminders.py
```

Browser screenshots default to `/tmp/browser/demo`; on Windows set
`$env:PLANNER_SCREENSHOTS = "$env:TEMP\planner-demo"` first. All automated tests use
**temporary databases**, not student data. Browser regression clocks require
`PLANNER_TESTING=1`, set only by the test server. Do not enable that setting in normal use.

**Earlier verified here (Linux, Chromium):** 66 Python tests; 65 original browser checks;
26 conflict/Overview browser checks; 30 classroom browser checks. Coverage includes the
exact Tuesday booking and Wednesday replacement, unchanged Tuesday 7–8 PM session,
final 120-minute total, reset isolation, chosen weeks, fixed clock, all three categories,
add/edit/delete with confirmation, combined completion filters, open-page and missed
reminders, dismissal, completion, refresh and Python restart persistence. Desktop
1280px/1110px and phone 390px/320px layouts were exercised and screenshots inspected.
Reproduced narrow Overview overflow and cramped calendar titles were repaired.

**Current verification (Linux, Chromium):** all **105 Python tests**, **26 unified-reminder
browser checks**, **33 Speak-to-plan browser checks**, **65 original browser checks**, **30 classroom demo checks**, and
**26 conflict/Overview checks** passed. JavaScript syntax checks also passed. Python tests use
temporary SQLite databases; browser checks cover typed input and simulated speech
recognition events, not a physical microphone. Review screenshots were inspected at
1280px, 390px and 320px. Run Flask locally to see this feature in the standalone application.

The unified-reminder checks actually exercised the Friday scenario, spoken-text follow-up,
simulated denied microphone permission, daily/weekly/hourly edits, relative reminders,
two missed occurrences, tab-return checking, two-tab dismissal, turning off, cutoff,
date-only handling, legacy migration, and Python restart persistence. Desktop 1280px and
phone 390px/320px screenshots were inspected. Microphone events were simulated; real
microphone recognition, Windows, other browsers, projector use and deployment remain manual.

**Additional manual check:** test your real microphone in your chosen browser, grant and
deny permission, speak the example and follow-up, stop/cancel and confirm the microphone
indicator turns off. Check recognition quality, internet/provider availability, local
timezone and Windows startup. No actual microphone or speech service was tested here.

**Manual on your laptop:** run the Windows commands; rehearse with your classroom
projector/zoom level; check your actual phone and browser; verify real tab switching and
an actual-clock reminder. Windows, Safari/Firefox, the projector and deployment have not
been tested here. Actual deployment remains separate; accounts are now implemented as described in the current README.

## Deployment (separate step)

Use a Linux Python host with persistent disk, working directory `planner/`:

```bash
pip install -r requirements.txt
# Set PLANNER_DB_PATH=/var/data/planner.db on the host's persistent volume.
gunicorn --workers 1 --threads 4 --bind 0.0.0.0:$PORT app:app
```

Keep one instance and store the adjacent demo directory on the same persistent disk.
Do not enable `FLASK_DEBUG` or `PLANNER_TESTING`. Use the current README for account-scoped storage and authenticated deployment requirements. Final deployment check: **in real mode**, create a fictional task, restart
the service, refresh and confirm the task and completion status remain, then delete it.
See [REFERENCE.md](REFERENCE.md) for the full API, data model and host-specific notes;
its older presentation walkthrough is superseded by this README.
