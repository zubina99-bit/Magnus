"""Browser check for the schedule-change workflow (needs Playwright).

Temporary database, Chicago timezone, simulated clock (Mon Nov 16 2026, 9 AM).
Run from planner/:  py tests/browser_conflicts.py
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import urllib.request
from zoneinfo import ZoneInfo

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import browser_check as bc  # noqa: E402
from browser_check import URL, at, check, get, results, start_server  # noqa: E402

UTC = ZoneInfo("UTC")


def post(path, body, method="POST"):
    req = urllib.request.Request(URL + path, method=method, headers={"Content-Type": "application/json"},
                                 data=json.dumps(body).encode())
    return json.load(urllib.request.urlopen(req))


def iso(dt):
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


async def main():
    tmp = tempfile.mkdtemp()
    db = os.path.join(tmp, "conflicts.db")
    server = start_server(db)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            errors = []

            async def open_at(when, hash_="#week", width=1440):
                ctx = await browser.new_context(viewport={"width": width, "height": 1000}, timezone_id="America/Chicago")
                page = await ctx.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                await page.clock.install(time=when)
                post("api/_test/clock", {"now": iso(when)}, "PUT")
                await page.goto(URL + hash_)
                await page.wait_for_timeout(700)
                return ctx, page

            # Seed through the API: an assignment, study hours, a linked study session, a reminder.
            task = post("api/tasks", {"title": "Submit cloud computing assignment", "category": "College",
                                      "due_at": iso(at(19, 20)), "estimate_minutes": 90, "reminder_at": iso(at(16, 8))})
            post("api/tasks", {"title": "Send weekly shift availability", "category": "Work", "due_at": iso(at(17, 12))})
            post("api/availability", {"ranges": [{"weekday": d, "start_minute": 1080, "end_minute": 1260} for d in range(4)]}, "PUT")
            study = post("api/events", {"kind": "study", "title": "Study: cloud assignment", "task_id": task["id"],
                                        "start_at": iso(at(16, 18)), "end_at": iso(at(16, 19, 30))})
            post("api/events", {"kind": "shift", "title": "Morning client meeting", "start_at": iso(at(16, 10)), "end_at": iso(at(16, 14))})

            ctx, page = await open_at(at(16, 9))
            # Add a work shift through the form that overlaps the study session.
            await page.click("#add-btn")
            await page.locator('.menu-item[data-add="shift"]').click()
            await page.fill("#e-title", "Extra evening shift")
            await page.fill("#e-date", "2026-11-16")
            await page.fill("#e-start", "17:00")
            await page.fill("#e-end", "19:00")
            await page.click("#event-save")
            await page.wait_for_timeout(700)
            check("overlapping shift saved", any(e["title"] == "Extra evening shift" for e in get("api/events")))
            check("notice explains the conflict", "Schedule conflict" in await page.inner_text("#page-notice"))
            card = page.locator(".event.has-conflict")
            check("study session flagged on calendar", await card.count() == 1 and "Schedule conflict" in await card.inner_text())
            check("original session still visible", await page.locator(".event.kind-study").count() == 1)
            needs = await page.inner_text("#needs-list")
            check("Needs planning lists the affected assignment", "Submit cloud computing assignment" in needs and "Schedule conflict" in needs)
            await page.screenshot(path="/tmp/browser/conflict-week.png")

            # Resolve -> cancel keeps original.
            await page.locator("#needs-list").get_by_role("button", name="Resolve conflict").click()
            await page.wait_for_timeout(600)
            body = await page.inner_text("#plan-body")
            check("dialog shows original and replacements", "Original" in body and "7:00" in body)
            await page.screenshot(path="/tmp/browser/conflict-resolve.png")
            await page.click('[data-focus-key="resolve-cancel"]')
            await page.wait_for_timeout(300)
            check("cancel preserves original", any(e["id"] == study["id"] for e in get("api/events")))

            # Resolve -> accept moves the session.
            await page.locator("#needs-list").get_by_role("button", name="Resolve conflict").click()
            await page.wait_for_timeout(600)
            await page.click("#resolve-accept")
            await page.wait_for_timeout(800)
            evs = get("api/events")
            check("old session replaced", not any(e["id"] == study["id"] for e in evs))
            check("no conflicts remain", not any(e.get("conflict") for e in evs))
            t = [x for x in get("api/tasks") if x["id"] == task["id"]][0]
            check("90 minutes scheduled but not complete", t["scheduled_minutes"] == 90 and not t["completed"])
            check("calendar no longer shows conflict", await page.locator(".event.has-conflict").count() == 0)
            await ctx.close()

            # Create a second conflict to check it persists across restart.
            post("api/events", {"kind": "shift", "title": "Tuesday cover shift", "start_at": iso(at(17, 17)), "end_at": iso(at(17, 22))})
            post("api/events", {"kind": "study", "title": "Study: extra review", "task_id": task["id"],
                                "start_at": iso(at(17, 18)), "end_at": iso(at(17, 19))})

            # Overview with real values.
            ctx, page = await open_at(at(16, 9), "#overview")
            stats = await page.inner_text("#ov-stats")
            check("overview work hours", "11 h" in stats, stats.replace("\n", " | "))
            check("overview study hours + conflict", "1.5 h" in stats and "1 h more in conflict" in stats)
            check("overview minutes needing a slot", "0 minutes" in stats)
            today = await page.locator("#ov-today .agenda-time").all_inner_texts()
            check("today's agenda in time order", today == ["10:00 AM", "5:00 PM", "7:00 PM", "8:00 PM"], today)
            check("next deadlines listed (max 3)", await page.locator("#ov-deadlines li").count() == 2)
            await page.locator("#ov-conflicts .mini-link").first.click()
            check("clicking a conflict opens it", await page.locator("#details-dialog").is_visible()
                  and "Resolve conflict" in await page.inner_text("#details-actions"))
            await page.click("#details-close")
            await page.locator("#ov-deadlines .mini-link").first.click()
            check("clicking a deadline opens it", "Send weekly shift availability" in await page.inner_text("#details-title"))
            await page.click("#details-close")
            check("reminder still shows", "Submit cloud computing assignment" in await page.inner_text("#reminder-panel"))
            await page.screenshot(path="/tmp/browser/conflict-overview.png")
            before = (get("api/events"), get("api/tasks"), stats)
            await page.reload()
            await page.wait_for_timeout(700)
            check("refresh keeps totals", await page.inner_text("#ov-stats") == stats)
            await ctx.close()

            # Restart Flask.
            server.terminate(); server.wait(timeout=5)
            server = start_server(db)
            ctx, page = await open_at(at(16, 9), "#overview")
            check("restart keeps events/tasks/conflicts", (get("api/events"), get("api/tasks")) == before[:2])
            check("restart keeps totals", await page.inner_text("#ov-stats") == stats)
            check("restart keeps reminder", "Submit cloud computing assignment" in await page.inner_text("#reminder-panel"))
            t = [x for x in get("api/tasks") if x["id"] == task["id"]][0]
            check("restart keeps pending status", not t["completed"] and t["conflict_count"] == 1)
            await ctx.close()

            ctx, page = await open_at(at(16, 9), "#overview", width=390)
            check("phone: no horizontal scroll", await page.evaluate("document.documentElement.scrollWidth") <= 390)
            await page.screenshot(path="/tmp/browser/conflict-phone.png")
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
