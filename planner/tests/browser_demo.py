"""Classroom walkthrough through the real Flask HTML UI, with a temporary database.

Run from planner/: python tests/browser_demo.py (requires Playwright + Chromium).
"""
import asyncio
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from browser_check import URL, check, results, start_server
from playwright.async_api import async_playwright

SHOTS = Path(os.environ.get("PLANNER_SCREENSHOTS", "/tmp/browser/demo"))


async def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        server = start_server(os.path.join(tmp, "student.db"))
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                ctx = await browser.new_context(viewport={"width": 1280, "height": 1800}, timezone_id="America/Chicago")
                page = await ctx.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))

                async def api(path):
                    response = await ctx.request.get(URL + path)
                    return await response.json()

                async def idle():
                    await page.wait_for_timeout(350)

                async def load_demo(week="2032-03-08"):
                    await page.get_by_role("button", name="Load demo week", exact=True).first.click()
                    await page.get_by_label("Demo week (choose any day)").fill(week)
                    await page.locator("#demo-load").click()
                    await page.locator("#demo-dialog").wait_for(state="hidden")
                    await idle()

                await page.goto(URL)
                await idle()
                # Real task is created via HTML before demo loading, and must survive resets.
                await page.locator("#add-btn").click()
                await page.locator('[data-add="task"]').click()
                await page.locator("#task-dialog").get_by_label("Title", exact=True).fill("Student's own personal task")
                await page.locator("#f-category").select_option("Personal")
                await page.get_by_label("Due date and time", exact=True).fill("2032-03-12T12:00")
                await page.locator("#save-btn").click()
                await page.locator("#task-dialog").wait_for(state="hidden")
                own = await api("api/tasks")
                await load_demo()
                check("demo banner and fixed Monday 9 AM clock", await page.locator("#demo-banner").is_visible()
                      and "9:00 AM" in await page.locator("#demo-clock").inner_text())
                info = await api("api/workspace")
                check("chosen demo week and fixed clock", info["week_start"] == "2032-03-08"
                      and info["now"] == "2032-03-08T15:00:00Z")
                await page.screenshot(path=str(SHOTS / "01-loaded-desktop.png"))
                await page.locator("#needs-list").get_by_role("button", name="Find time", exact=True).click()
                await page.locator("#plan-confirm").wait_for()
                rows = await page.locator("#plan-body tbody tr").all_inner_texts()
                check("Find time shows Tuesday 6–7 and 7–8 PM", len(rows) == 2 and
                      "Mar 9" in rows[0] and "6:00 PM" in rows[0] and "7:00 PM" in rows[0]
                      and "Mar 9" in rows[1] and "7:00 PM" in rows[1] and "8:00 PM" in rows[1])
                await page.screenshot(path=str(SHOTS / "02-find-time.png"))
                await page.locator("#plan-confirm").click()
                await page.locator("#plan-dialog").wait_for(state="hidden")
                await idle()
                study = [e for e in await api("api/events") if e["kind"] == "study"]
                unchanged = study[1]
                check("accept books 120 minutes without completing", (await api("api/tasks"))[0]["scheduled_minutes"] == 120
                      and not (await api("api/tasks"))[0]["completed"])
                await page.locator("#add-btn").click()
                await page.get_by_role("menuitem", name="Work shift", exact=True).click()
                await page.locator("#e-title").fill("Extra Tuesday shift")
                await page.locator("#e-date").fill("2032-03-09")
                await page.locator("#e-start").fill("18:00")
                await page.locator("#e-end").fill("19:00")
                await page.locator("#event-save").click()
                await page.locator("#event-dialog").wait_for(state="hidden")
                await idle()
                check("only first study hour flagged", [e["id"] for e in await api("api/events") if e["conflict"]] == [study[0]["id"]])
                check("original session still visible on calendar", await page.locator(".event.has-conflict").count() == 1)
                check("assignment and Resolve conflict shown in Needs planning", "Database design assignment" in await page.locator("#needs-list").inner_text()
                      and await page.locator("#needs-list").get_by_role("button", name="Resolve conflict", exact=True).is_visible())
                # Make evening events visible in the scrollable calendar before capturing.
                await page.locator(".event.has-conflict").scroll_into_view_if_needed()
                await page.screenshot(path=str(SHOTS / "03-conflict-desktop.png"))
                await page.locator("#needs-list").get_by_role("button", name="Resolve conflict", exact=True).click()
                await page.locator("#resolve-accept").wait_for()
                row = await page.locator("#plan-body tbody tr").inner_text()
                check("earliest replacement is Wednesday 6–7 PM", "Mar 10" in row and "6:00 PM" in row and "7:00 PM" in row)
                await page.screenshot(path=str(SHOTS / "04-replacement.png"))
                await page.get_by_role("button", name="Keep original for now", exact=True).click()
                check("cancel preserves conflicted session", study[0]["id"] in [e["id"] for e in await api("api/events")])
                await page.locator("#needs-list").get_by_role("button", name="Resolve conflict", exact=True).click()
                await page.locator("#resolve-accept").click()
                await page.locator("#plan-dialog").wait_for(state="hidden")
                await idle()
                final_events = await api("api/events")
                final_tasks = await api("api/tasks")
                check("Tuesday 7–8 PM row and ID unchanged", unchanged in final_events)
                check("Wednesday replacement saved", any(e["kind"] == "study" and e["start_at"] == "2032-03-11T00:00:00Z"
                      and e["end_at"] == "2032-03-11T01:00:00Z" for e in final_events))
                check("final total exactly 120 and no conflicts", final_tasks[0]["scheduled_minutes"] == 120
                      and final_tasks[0]["conflict_count"] == 0 and not final_tasks[0]["completed"])
                await page.locator('.nav-link[data-view="overview"]').click()
                await idle()
                stats = await page.locator("#ov-stats").inner_text()
                check("Overview reads 3 work hours, 2 study hours, zero unslotted", "3 h" in stats and "2 h" in stats and "0 minutes" in stats)
                await page.reload()
                await idle()
                check("refresh preserves events totals and demo clock", await api("api/events") == final_events
                      and await page.locator("#ov-stats").inner_text() == stats and (await api("api/workspace"))["now"] == info["now"])
                server.terminate(); server.wait(timeout=5)
                server = start_server(os.path.join(tmp, "student.db"))
                await page.reload()
                await idle()
                check("Python restart preserves demo data totals and fixed clock", await api("api/events") == final_events
                      and await api("api/tasks") == final_tasks and await page.locator("#ov-stats").inner_text() == stats
                      and (await api("api/workspace"))["now"] == info["now"])
                for width, height in [(1110, 919), (390, 844), (320, 740)]:
                    await page.set_viewport_size({"width": width, "height": height})
                    await page.locator('.nav-link[data-view="week"]').click()
                    await idle()
                    check(f"{width}px layout has no horizontal overflow", await page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                    await page.screenshot(path=str(SHOTS / f"05-week-{width}.png"))
                    await page.locator('.nav-link[data-view="overview"]').click()
                    await idle()
                    check(f"{width}px Overview has no horizontal overflow", await page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                    await page.screenshot(path=str(SHOTS / f"06-overview-{width}.png"))
                    if width < 760:
                        await page.locator("#mobile-add").click()
                        check(f"{width}px phone Add works", await page.locator("#add-menu-list").is_visible())
                        await page.get_by_role("menuitem", name="Study session", exact=True).click()
                        check(f"{width}px phone study form opens", await page.locator("#event-dialog").is_visible())
                        await page.screenshot(path=str(SHOTS / f"07-form-{width}.png"))
                        await page.locator("#event-cancel").click()
                await page.set_viewport_size({"width": 1280, "height": 1800})
                await load_demo()
                check("reload demo resets to one task and one shift", len(await api("api/tasks")) == 1 and len(await api("api/events")) == 1)
                await load_demo("2032-03-15")
                check("presenter can choose a different week", (await api("api/workspace"))["week_start"] == "2032-03-15")
                await page.get_by_role("button", name="Return to real mode").click()
                await idle()
                check("student task unchanged after all demo actions", await api("api/tasks") == own)
                check("real mode hides demo banner and uses actual clock", await page.locator("#demo-banner").is_hidden()
                      and not (await api("api/workspace"))["demo"])
                check("no browser JavaScript errors", not errors, errors)
                await browser.close()
        finally:
            server.terminate(); server.wait(timeout=5)
    failed = [name for name, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    asyncio.run(main())