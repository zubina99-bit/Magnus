"""End-to-end browser check (optional, needs Playwright).

Starts the real Flask server on a temporary database, drives Chromium in the
America/Chicago timezone with a controllable clock, restarts Python, and verifies data.
Run from planner/:  py tests/browser_check.py
"""
import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TZ = ZoneInfo("America/Chicago")
PORT = 5077
URL = f"http://127.0.0.1:{PORT}/"
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail != "" else ""))


def at(day, h, m=0):
    return datetime(2026, 11, day, h, m, tzinfo=TZ)


def start_server(db):
    env = dict(os.environ, PLANNER_DB_PATH=db, PORT=str(PORT), PLANNER_TESTING="1")
    proc = subprocess.Popen([sys.executable, os.path.join(HERE, "tests", "serve_legacy.py")], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=0.2).close()
            return proc
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("server did not start")


def get(path):
    return json.load(urllib.request.urlopen(URL + path))


async def main():
    tmp = tempfile.mkdtemp()
    db = os.path.join(tmp, "planner-test.db")
    server = start_server(db)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            errors = []

            async def open_at(when, width=1440, height=900, hash_=""):
                ctx = await browser.new_context(viewport={"width": width, "height": height}, timezone_id="America/Chicago")
                page = await ctx.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                await page.clock.install(time=when)
                urllib.request.urlopen(urllib.request.Request(URL + "api/_test/clock", method="PUT",
                    headers={"Content-Type": "application/json"},
                    data=json.dumps({"now": when.astimezone(ZoneInfo("UTC")).isoformat()}).encode()))
                await page.goto(URL + hash_)
                await page.wait_for_timeout(600)
                return ctx, page

            async def wait_idle(page):
                await page.wait_for_timeout(450)

            async def add_via_menu(page, kind):
                await page.click("#add-btn")
                await page.click(f'.menu-item[data-add="{kind}"]')

            async def add_task(page, title, cat, due, rem="", est=""):
                await add_via_menu(page, "task")
                await page.fill("#f-title", title)
                await page.select_option("#f-category", cat)
                await page.fill("#f-estimate", est)
                await page.fill("#f-due", due)
                await page.fill("#f-reminder", rem)
                await page.click("#save-btn")
                await wait_idle(page)

            panel = lambda page: page.locator("#reminder-list .task-title").all_inner_texts()
            titles = lambda page: page.locator("#task-list .task-title").all_inner_texts()

            # ======== Session 1: Wed Nov 18, 4:00 PM ========
            ctx, page = await open_at(at(18, 16))
            check("Week Planner is the main view", await page.locator("#view-week").is_visible())
            check("header shows actual week range", await page.inner_text("#view-title") == "Nov 16 – 22, 2026",
                  await page.inner_text("#view-title"))
            check("today highlighted", await page.inner_text(".cal-dayhead.is-today .cal-date") == "18")
            check("current-time line shown this week", await page.locator(".now-line").count() == 1)
            await page.click("#next-week")
            check("next week arrow", await page.inner_text("#view-title") == "Nov 23 – 29, 2026")
            check("no time line on other weeks", await page.locator(".now-line").count() == 0)
            await page.click("#today-btn")
            check("Today button returns", await page.inner_text("#view-title") == "Nov 16 – 22, 2026")

            # examples are shown but never saved
            await page.check("#examples-toggle")
            await wait_idle(page)
            check("example week appears on calendar",
                  await page.locator(".event", has_text="Meeting with clients").count() == 3
                  and await page.locator(".event", has_text="Review SQL joins").count() == 1)
            check("example in Needs planning", "Database design assignment" in await page.inner_text("#needs-list"))
            await page.locator(".event", has_text="Review SQL joins").click()
            check("example details: delete disabled", await page.locator("#details-actions .btn-danger").is_disabled())
            await page.keyboard.press("Escape")
            check("examples not saved to SQLite", get("api/tasks") == [] and get("api/events") == [])
            await page.uncheck("#examples-toggle")
            await wait_idle(page)
            check("examples hidden again", await page.locator(".event").count() == 0)

            # keyboard: Add menu
            await page.focus("#add-btn")
            await page.keyboard.press("Enter")
            check("Add menu opens with keyboard, focus on first option",
                  await page.locator("#add-menu-list").is_visible()
                  and await page.evaluate("document.activeElement.dataset.add") == "task")
            await page.keyboard.press("ArrowDown")
            check("arrow keys move in menu", await page.evaluate("document.activeElement.dataset.add") == "shift")
            await page.keyboard.press("Escape")
            check("Escape closes menu and returns focus",
                  await page.locator("#add-menu-list").is_hidden() and await page.evaluate("document.activeElement.id") == "add-btn")

            # Tasks view empty state
            await page.click('.nav-link[data-view="tasks"]')
            await wait_idle(page)
            check("empty planner offers 'Add your first task'", await page.locator("#add-first-btn").is_visible())

            # validation
            await add_via_menu(page, "task")
            await page.fill("#f-title", "   ")
            await page.click("#save-btn")
            check("blank title shows error", "title" in (await page.inner_text("#form-error")).lower())
            await page.fill("#f-title", "Late reminder")
            await page.fill("#f-due", "2026-11-18T21:00")
            await page.fill("#f-reminder", "2026-11-18T22:00")
            await page.click("#save-btn")
            check("reminder after deadline rejected, entries kept",
                  "before the due" in await page.inner_text("#form-error") and await page.input_value("#f-title") == "Late reminder")
            await page.click("#cancel-btn")

            await add_task(page, "Database design assignment", "College", "2026-11-19T23:59", "2026-11-18T17:00", "360")
            await add_task(page, "Send weekly shift availability", "Work", "2026-11-20T17:00", "2026-11-18T16:00:30")
            await add_task(page, "Schedule car service", "Personal", "2026-11-23T10:00", "2026-11-22T09:00")
            tasks = get("api/tasks")
            check("one task per category", sorted(t["category"] for t in tasks) == ["College", "Personal", "Work"])
            dbt = [t for t in tasks if "Database" in t["title"]][0]
            check("estimate saved in minutes (360)", dbt["estimate_minutes"] == 360)
            check("local 11:59 PM stored as UTC", dbt["due_at"] == "2026-11-20T05:59:00Z", dbt["due_at"])

            # work shift via Add menu, positioned by time
            await page.click('.nav-link[data-view="week"]')
            await add_via_menu(page, "shift")
            await page.fill("#e-title", "Meeting with clients")
            await page.fill("#e-date", "2026-11-18")
            await page.fill("#e-start", "17:00")
            await page.fill("#e-end", "21:00")
            await page.click("#event-save")
            await wait_idle(page)
            card = page.locator(".event", has_text="Meeting with clients")
            label = page.locator(".cal-hour", has_text="5 PM")
            cb, lb = await card.bounding_box(), await label.bounding_box()
            check("shift card starts at the 5 PM line", abs(cb["y"] - (lb["y"] + lb["height"] / 2)) <= 3,
                  f"card y={cb['y']:.0f} label y={lb['y'] + lb['height'] / 2:.0f}")
            hour_height = await page.locator("#calendar").evaluate("e => parseFloat(getComputedStyle(e).getPropertyValue('--hour-h'))")
            check("shift card is 4 hours tall", abs(cb["height"] - 4 * hour_height) <= 4, round(cb["height"]))
            col_index = await card.evaluate("e => [...e.parentElement.parentElement.children].indexOf(e.parentElement)")
            check("shift card in Wednesday column", col_index == 3, col_index)  # gutter is child 0
            check("deadline shown in separate Due row",
                  await page.locator(".cal-due .deadline-chip", has_text="Database design assignment").count() == 1)

            # Find time: guided to set study hours first
            await page.locator("#needs-list .need", has_text="Database").get_by_role("button", name="Find time").click()
            await page.wait_for_selector("#plan-set-hours")
            check("missing study hours: guided to set them", "study hours" in (await page.inner_text("#plan-body")).lower())
            await page.click("#plan-set-hours")
            await page.check("#hours-on-2"); await page.fill("#hours-from-2", "18:00"); await page.fill("#hours-to-2", "22:00")
            await page.check("#hours-on-3"); await page.fill("#hours-from-3", "08:00"); await page.fill("#hours-to-3", "12:00")
            await page.click("#hours-save")
            await page.wait_for_selector("#plan-confirm")
            rows = await page.locator(".plan-table tbody tr").all_inner_texts()
            summary = await page.inner_text(".plan-summary")
            check("preview: 21:00 slot right after the 5–9 PM shift, then Thursday morning",
                  rows[0].split("\t")[1:3] == ["9:00 PM", "10:00 PM"] and len(rows) == 5, rows)
            check("preview explains shortfall in plain language",
                  summary == "300 of 360 minutes fit before Thursday, Nov 19 at 11:59 PM. You still need 60 minutes.", summary)
            check("nothing saved before confirming", [e["kind"] for e in get("api/events")] == ["shift"])

            # calendar changes after preview -> asked to refresh
            req = urllib.request.Request(URL + "api/events", method="POST", headers={"Content-Type": "application/json"},
                data=json.dumps({"kind": "shift", "title": "Extra shift", "start_at": "2026-11-19T14:00:00Z",
                                 "end_at": "2026-11-19T15:00:00Z"}).encode())  # Thu 8–9 AM Chicago
            urllib.request.urlopen(req)
            await page.click("#plan-confirm")
            await page.wait_for_selector("#plan-refresh")
            check("stale preview asks to refresh", "refresh" in (await page.inner_text("#plan-error")).lower())
            check("stale confirm saved nothing", not [e for e in get("api/events") if e["kind"] == "study"])
            await page.click("#plan-refresh")
            await page.wait_for_selector("#plan-confirm")
            rows = await page.locator(".plan-table tbody tr").all_inner_texts()
            check("refreshed preview avoids the new shift", len(rows) == 4 and not any("8:00 AM" in r for r in rows), rows)
            await page.dblclick("#plan-confirm")  # double click
            await page.wait_for_selector("#plan-dialog", state="hidden")
            await wait_idle(page)
            study = [e for e in get("api/events") if e["kind"] == "study"]
            check("double click saves sessions once", len(study) == 4, len(study))
            check("Needs planning updates to 2h left", "2h left to schedule" in await page.inner_text("#needs-list"))
            check("study sessions on calendar", await page.locator(".event.kind-study").count() == 4)

            # older task without estimate: asked when clicking Find time
            await page.locator(".deadline-chip", has_text="shift availability").click()
            await page.locator("#details-actions").get_by_role("button", name="Find time").click()
            await page.wait_for_selector("#plan-estimate")
            await page.fill("#plan-estimate", "30")
            await page.click("#plan-estimate-save")
            await page.wait_for_selector(".plan-summary.is-short")
            check("missing estimate entered from Find time",
                  [t for t in get("api/tasks") if "shift availability" in t["title"]][0]["estimate_minutes"] == 30)
            check("no time fits: shows deadline and Edit study hours",
                  (await page.inner_text(".plan-summary")).startswith("No study time fits before Friday, Nov 20 at 5 PM")
                  and await page.locator("#plan-actions").get_by_role("button", name="Edit study hours").is_visible(),
                  await page.inner_text(".plan-summary"))
            await page.keyboard.press("Escape")

            # details + focus return
            await page.locator(".event.kind-study").first.focus()
            await page.keyboard.press("Enter")
            check("details open on activation", await page.locator("#details-dialog").is_visible()
                  and "study session" in (await page.inner_text("#details-type")).lower()
                  and "Database design assignment" in await page.inner_text("#details-list"))
            await page.keyboard.press("Escape")
            await page.wait_for_timeout(100)
            check("focus returns to the card", await page.evaluate("document.activeElement.classList.contains('kind-study')"))
            await page.locator(".event.kind-shift", has_text="Meeting with clients").focus()
            await page.keyboard.press("ArrowRight")
            check("ArrowRight moves to Thursday", await page.evaluate("document.activeElement.dataset.day") == "3")

            # reminder while page open, despite filters
            await page.click('.nav-link[data-view="tasks"]')
            await page.select_option("#filter-category", "College")
            await page.clock.run_for(40_000)
            await page.wait_for_timeout(500)
            check("reminder appears while open, College filter active",
                  await panel(page) == ["Send weekly shift availability"], await panel(page))
            await page.clock.run_for(30_000)
            await page.wait_for_timeout(400)
            check("no duplicate reminder", await page.locator(".reminder-item").count() == 1)
            await page.select_option("#filter-category", "All")
            await page.locator(".task", has_text="car service").locator("input[type=checkbox]").check()
            await wait_idle(page)
            await ctx.close()

            # ======== Session 2: reopened at 6 PM ========
            ctx, page = await open_at(at(18, 18), hash_="#tasks")
            check("missed 5 PM reminder shown at 6 PM", "Database design assignment" in await panel(page))
            dbrow = page.locator(".task", has_text="Database")
            check("assignment pending and on time", await dbrow.locator(".overdue-tag").count() == 0
                  and not await dbrow.locator("input[type=checkbox]").is_checked())
            await page.locator(".reminder-item", has_text="Database").get_by_role("button", name="Dismiss").click()
            await wait_idle(page)
            await page.reload()
            await page.wait_for_timeout(600)
            check("dismissed reminder stays gone after refresh", "Database design assignment" not in await panel(page))
            check("dismissed task still pending", not [t for t in get("api/tasks") if "Database" in t["title"]][0]["completed"])

            # edit: prefill, failed save keeps entries, then save
            await page.locator(".task", has_text="Database").get_by_role("button", name="Edit", exact=True).click()
            check("edit prefills local due time and estimate",
                  await page.input_value("#f-due") == "2026-11-19T23:59" and await page.input_value("#f-estimate") == "360")
            await page.fill("#f-due", "2026-11-20T10:30")
            await page.route("**/api/tasks/*", lambda r: r.fulfill(status=500, content_type="application/json",
                             body='{"error":"Database is busy, try again."}') if r.request.method == "PATCH" else r.continue_())
            await page.click("#save-btn")
            await wait_idle(page)
            check("failed save keeps form and shows error", await page.locator("#task-dialog").is_visible()
                  and "busy" in await page.inner_text("#form-error") and await page.input_value("#f-due") == "2026-11-20T10:30")
            await page.unroute("**/api/tasks/*")
            await page.click("#save-btn")
            await wait_idle(page)
            check("edited due time shown", "10:30 AM" in await page.locator(".task", has_text="Database").locator(".task-due").inner_text())

            # filters
            await page.select_option("#filter-category", "Personal")
            await page.select_option("#filter-status", "Completed")
            check("Personal + Completed", await titles(page) == ["Schedule car service"])
            await page.select_option("#filter-status", "Pending")
            check("Personal + Pending shows Clear filters", await titles(page) == [] and await page.locator("#clear-filters-btn").is_visible())
            await page.click("#clear-filters-btn")
            check("Clear filters restores all", len(await titles(page)) == 3)

            # delete cancel / confirm
            page.once("dialog", lambda d: asyncio.ensure_future(d.dismiss()))
            await page.locator(".task", has_text="shift availability").get_by_role("button", name="Delete").click()
            await wait_idle(page)
            check("cancel delete keeps task", len(get("api/tasks")) == 3)
            page.once("dialog", lambda d: asyncio.ensure_future(d.accept()))
            await page.locator(".task", has_text="shift availability").get_by_role("button", name="Delete").click()
            await wait_idle(page)
            check("confirm delete removes task", len(get("api/tasks")) == 2)
            await ctx.close()

            # ======== Restart Python ========
            server.terminate()
            server.wait(timeout=5)
            server = start_server(db)
            ctx, page = await open_at(at(23, 10))
            car = [t for t in get("api/tasks") if "car" in t["title"]][0]
            check("completed task kept after restart", car["completed"])
            check("completed task's reminder never fires", await panel(page) == [])
            await page.click("#prev-week")
            await wait_idle(page)
            check("shifts and study sessions still on last week", await page.locator(".event").count() == 6, await page.locator(".event").count())
            check("assignment overdue after due time",
                  await page.locator(".deadline-chip.is-overdue", has_text="Database").count() == 1)
            await ctx.close()

            # ======== Phone ========
            ctx, page = await open_at(at(18, 12), width=390, height=844)
            check("phone: no horizontal scroll", await page.evaluate("document.documentElement.scrollWidth") <= 390)
            check("phone: day selector shown, calendar grid hidden",
                  await page.locator("#day-picker").is_visible() and await page.locator("#calendar").is_hidden())
            await page.locator(".day-chip").nth(2).click()
            check("phone: Wednesday agenda lists the shift", "Meeting with clients" in await page.inner_text("#agenda"))
            await page.locator(".day-chip").nth(3).click()
            check("phone: Thursday agenda lists the study sessions", await page.locator("#agenda .agenda-item.kind-study").count() == 3)
            vh = 844
            fb, ab = await page.locator("#mobile-find").bounding_box(), await page.locator("#mobile-add").bounding_box()
            check("phone: Find time and Add pinned on screen", fb["y"] + fb["height"] <= vh and ab["y"] + ab["height"] <= vh
                  and ab["height"] >= 44)
            await page.click("#mobile-add")
            check("phone: Add menu opens", await page.locator("#add-menu-list").is_visible())
            await ctx.close()

            check("no JavaScript errors", not errors, errors)
            await browser.close()
    finally:
        server.terminate()
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    asyncio.run(main())
