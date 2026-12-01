"""Unified reminder walkthrough with isolated, persistent Friday demo clock."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from browser_check import start_server, URL, check, results
from playwright.async_api import async_playwright

SHOTS = Path('/tmp/browser/reminders')


async def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        server = start_server(os.path.join(tmp, 'student.db'))
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                ctx = await browser.new_context(viewport={'width': 1280, 'height': 1800}, timezone_id='America/Chicago')
                await ctx.add_init_script('''window.SpeechRecognition = class {
                    start() { this.onerror({error:'not-allowed'}); }
                    stop() {} abort() {}
                };''')
                page = await ctx.new_page()
                errors = []
                page.on('pageerror', lambda err: errors.append(str(err)))
                await page.goto(URL)
                await page.wait_for_timeout(250)
                await ctx.request.post(URL + 'api/demo', data={'week_start': '2026-11-20', 'timezone': 'America/Chicago'})

                async def clock(value):
                    await ctx.request.put(URL + 'api/_test/clock', data={'now': value})
                    await page.reload()
                    await page.wait_for_timeout(300)

                async def tasks():
                    return await (await ctx.request.get(URL + 'api/tasks')).json()

                async def review(text):
                    await page.locator('#speak-btn').click()
                    await page.locator('#voice-transcript').fill(text)
                    await page.locator('#voice-parse').click()
                    await page.locator('#voice-review').wait_for()
                    await page.wait_for_timeout(300)

                await clock('2026-11-21T00:00:00Z')
                check('Friday demo clock shows 6 PM America/Chicago', '6:00 PM' in await page.locator('#demo-clock').inner_text())
                await review('Cloud computing assignment due November 25, remind me every day at 7 PM')
                preview = await page.locator('#v-occurrences').inner_text()
                check('exact voice preview Nov20 Nov21 Nov22 at7pm', all(x in preview for x in ('Nov 20', 'Nov 21', 'Nov 22')) and preview.count('7:00 PM') == 3)
                check('review labels Repeats and Next reminder', await page.locator('#v-repeats').inner_text() == 'Daily at 7:00 PM'
                      and 'Nov 20' in await page.locator('#v-next').inner_text())
                await page.screenshot(path=str(SHOTS / '01-friday-review.png'))
                await page.locator('#voice-save').click()
                await page.locator('#voice-saved').wait_for()
                tid = (await tasks())[-1]['id']
                await page.locator('#voice-done').click()
                await page.locator('[data-view="tasks"]').click()
                row = page.locator('#task-list .task').filter(has_text='Cloud computing assignment')
                await row.wait_for()
                check('task row compact daily next line', 'Daily at 7:00 PM' in await row.inner_text() and 'Next:' in await row.inner_text())
                await row.get_by_role('button', name='Edit reminder', exact=True).click()
                await page.locator('#r-occurrences li').first.wait_for()
                check('reminder settings match voice preview', await page.locator('#r-occurrences').inner_text() == preview)
                await page.locator('#reminder-edit-cancel').click()
                await clock('2026-11-21T01:00:00Z')
                await page.locator('#reminder-panel').wait_for()
                check('7pm occurrence fires', await page.locator('#reminder-list .reminder-item').count() == 1)
                await page.locator('#reminder-list').get_by_role('button', name='Dismiss', exact=True).click()
                await page.locator('#reminder-panel').wait_for(state='hidden')
                target = next(t for t in await tasks() if t['id'] == tid)
                check('dismiss leaves Nov21 7pm scheduled and pending', target['next_reminder_at'] == '2026-11-22T01:00:00Z' and not target['completed'])
                await row.get_by_role('checkbox').check()
                await page.wait_for_timeout(300)
                target = next(t for t in await tasks() if t['id'] == tid)
                check('completion stops all future occurrences', target['reminder_occurrences'] == [] and target['next_reminder_at'] is None)
                await clock('2026-11-21T00:00:00Z')
                await review('Cloud computing assignment follow-up due November 25, set a reminder for that')
                await page.locator('#voice-start').click()
                check('denied microphone keeps typed followup', 'permission denied' in await page.locator('#voice-state').inner_text()
                      and await page.locator('#voice-transcript').is_enabled())
                await page.locator('#voice-transcript').fill('Every day at 7 PM')
                await page.locator('#voice-parse').click()
                await page.wait_for_function("document.getElementById('v-reminder').value !== ''")
                await page.locator('#v-occurrences li').first.wait_for()
                check('followup merges daily same exact preview', await page.locator('#v-occurrences').inner_text() == preview)
                await page.locator('#voice-save').click()
                await page.locator('#voice-saved').wait_for()
                follow_id = (await tasks())[-1]['id']
                await page.locator('#voice-done').click()
                await clock('2026-11-23T00:00:00Z')  # Sunday 6 PM; Friday and Saturday missed.
                item = page.locator('#reminder-list .reminder-item')
                await item.wait_for()
                check('one catch-up notice for two missed daily reminders', await item.count() == 1
                      and 'You missed 2 reminders for Cloud computing assignment follow-up' in await item.inner_text()
                      and 'Nov 22' in await item.inner_text())
                await page.screenshot(path=str(SHOTS / '02-catch-up-desktop.png'))
                tab = await ctx.new_page()
                await tab.goto(URL + '#tasks')
                await tab.locator('#reminder-panel').wait_for()
                await page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                await page.wait_for_timeout(300)
                check('tab return and second tab do not duplicate notices', await item.count() == 1 and await tab.locator('#reminder-list .reminder-item').count() == 1)
                await asyncio.gather(page.locator('#reminder-list').get_by_role('button', name='Dismiss', exact=True).click(),
                                     tab.locator('#reminder-list').get_by_role('button', name='Dismiss', exact=True).click())
                await page.locator('#reminder-panel').wait_for(state='hidden')
                await tab.reload()
                await tab.wait_for_timeout(300)
                target = next(t for t in await tasks() if t['id'] == follow_id)
                check('two-tab dismissal preserves next daily and no records duplicated', target['next_reminder_at'] == '2026-11-23T01:00:00Z'
                      and not await tab.locator('#reminder-panel').is_visible() and len(await tasks()) == 3)
                await tab.close()
                await clock('2026-11-21T00:00:00Z')
                row = page.locator('#task-list .task').filter(has_text='Cloud computing assignment follow-up')
                await row.get_by_role('button', name='Edit', exact=True).click()
                await page.locator('#f-repeat').select_option('weekly')
                await page.locator('#f-day-0').check(); await page.locator('#f-day-2').check()
                await page.locator('#f-occurrences li').first.wait_for()
                weekly = await page.locator('#f-occurrences').inner_text()
                check('regular form weekly Mon/Wed preview fewer than three', 'Nov 23' in weekly and 'Nov 25' in weekly
                      and await page.locator('#f-occurrences li').count() == 2)
                await page.locator('#save-btn').click()
                await page.locator('#task-dialog').wait_for(state='hidden')
                await row.get_by_role('button', name='Edit reminder', exact=True).click()
                await page.locator('#r-occurrences li').first.wait_for()
                check('editing frequency saved weekly weekdays and matches preview', await page.locator('#r-day-0').is_checked()
                      and await page.locator('#r-day-2').is_checked() and await page.locator('#r-occurrences').inner_text() == weekly)
                await page.set_viewport_size({'width': 390, 'height': 844})
                await page.screenshot(path=str(SHOTS / '03-weekly-mobile.png'))
                check('phone reminder settings fit width', await page.locator('#reminder-dialog').evaluate('(d) => d.scrollWidth <= d.clientWidth'))
                await page.set_viewport_size({'width': 320, 'height': 740})
                await page.locator('#reminder-edit-save').scroll_into_view_if_needed()
                await page.screenshot(path=str(SHOTS / '04-weekly-small-phone.png'))
                check('small phone settings and save fit', await page.locator('#reminder-dialog').evaluate('(d) => d.scrollWidth <= d.clientWidth')
                      and await page.locator('#reminder-edit-save').is_visible())
                await page.locator('#r-repeat').select_option('interval')
                await page.locator('#r-interval').fill('2')
                await page.wait_for_timeout(300)
                check('hourly selected start preview 7pm9pm11pm', (await page.locator('#r-occurrences').inner_text()).count('PM') == 3
                      and '9:00 PM' in await page.locator('#r-occurrences').inner_text())
                await page.locator('#reminder-edit-save').click()
                await page.locator('#reminder-dialog').wait_for(state='hidden')
                before = await tasks()
                server.terminate(); server.wait(timeout=5)
                server = start_server(os.path.join(tmp, 'student.db'))
                await page.reload(); await page.wait_for_timeout(300)
                check('Friday demo clock and schedules persist through Flask restart', before == await tasks()
                      and (await (await ctx.request.get(URL + 'api/workspace')).json())['now'] == '2026-11-21T00:00:00Z')
                row = page.locator('#task-list .task').filter(has_text='Cloud computing assignment follow-up')
                await row.get_by_role('button', name='Edit reminder', exact=True).click()
                await page.locator('#reminder-off').click()
                await page.locator('#reminder-dialog').wait_for(state='hidden')
                target = next(t for t in await tasks() if t['id'] == follow_id)
                check('turn off reminders separate from completion', target['reminder_at'] is None and not target['completed'])
                await page.set_viewport_size({'width': 1280, 'height': 1800})
                await review('Hourly assignment due November 25, remind me every two hours')
                check('hourly voice missing first time asks not invents', await page.locator('#v-reminder').input_value() == ''
                      and 'When should the first reminder be?' in await page.locator('#voice-question').inner_text()
                      and await page.locator('#voice-save').is_disabled())
                await page.locator('#voice-transcript').fill('Start today at 7 PM')
                await page.locator('#voice-parse').click()
                await page.wait_for_function("document.getElementById('v-reminder').value !== ''")
                check('hourly spoken followup selects start time', await page.locator('#v-reminder').input_value() == '2026-11-20T19:00')
                await page.locator('#voice-cancel').click()
                await review('Relative assignment due November 25, remind me the day before at 6 PM')
                check('spoken relative one-time reminder uses Nov24 6pm', await page.locator('#v-reminder').input_value() == '2026-11-24T18:00'
                      and await page.locator('#v-repeat').input_value() == 'none')
                await page.locator('#voice-cancel').click()
                await row.get_by_role('button', name='Edit', exact=True).click()
                await page.locator('#f-repeat').select_option('none')
                await page.locator('#f-relative').check()
                await page.locator('#f-relative-time').fill('18:00')
                await page.locator('#f-occurrences li').first.wait_for()
                check('regular form supports day-before6pm once', await page.locator('#f-reminder').input_value() == '2026-11-24T18:00'
                      and await page.locator('#f-occurrences li').count() == 1)
                await page.locator('#save-btn').click()
                await page.locator('#task-dialog').wait_for(state='hidden')
                await clock('2026-11-26T06:01:00Z')
                await row.wait_for()
                check('deadline stops notices but overdue pending assignment remains', not await page.locator('#reminder-panel').is_visible()
                      and await row.locator('.overdue-tag').count() == 1)
                check('no browser errors', not errors, str(errors))
                await browser.close()
        finally:
            server.terminate(); server.wait(timeout=5)
    failed = [name for name, ok in results if not ok]
    print(f'\n{len(results) - len(failed)}/{len(results)} checks passed')
    if failed:
        raise SystemExit(1)


if __name__ == '__main__':
    asyncio.run(main())