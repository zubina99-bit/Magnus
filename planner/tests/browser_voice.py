"""Typed and simulated speech UI checks; actual microphone/provider needs laptop testing."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from browser_check import start_server, URL, check, results
from playwright.async_api import async_playwright

SHOTS = Path('/tmp/browser/voice')


async def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        db = os.path.join(tmp, 'voice.db')
        server = start_server(db)
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                ctx = await browser.new_context(viewport={'width': 1280, 'height': 1800}, timezone_id='America/Chicago')
                page = await ctx.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                await page.clock.install(time=datetime(2026, 11, 20, 9, tzinfo=ZoneInfo('America/Chicago')))
                await ctx.request.put(URL + 'api/_test/clock', data={'now': '2026-11-20T15:00:00Z'})
                await page.add_init_script('''
                  window.__speech = {starts: 0, aborts: 0};
                  window.SpeechRecognition = class {
                    start() { window.__speech.starts++; window.__speech.rec = this; this.onstart(); }
                    stop() { this.onend(); }
                    abort() { window.__speech.aborts++; this.onend(); }
                  };
                ''')
                await page.goto(URL)
                await page.locator('#speak-btn').click()
                check('opening panel does not request microphone', await page.evaluate('window.__speech.starts') == 0)
                await page.locator('#voice-start').click()
                check('start listening state', 'Listening' in await page.locator('#voice-state').inner_text())
                await page.evaluate('''window.__speech.rec.onresult({results: [[{transcript: 'Cloud computing assignment due 11/25/2026, set a reminder for that'}]]})''')
                check('simulated live transcript appears', 'Cloud computing' in await page.locator('#voice-transcript').input_value())
                await page.locator('#voice-stop').click()
                await page.locator('#voice-parse').click()
                await page.locator('#voice-review').wait_for()
                check('title category and date extracted', await page.locator('#v-title').input_value() == 'Cloud computing assignment'
                      and await page.locator('#v-category').input_value() == 'College'
                      and await page.locator('#v-date').input_value() == '2026-11-25')
                check('date-only deadline and required reminder question', await page.locator('#v-time').input_value() == ''
                      and 'When should I remind you, and should it repeat?' in await page.locator('#voice-question').inner_text()
                      and await page.locator('#voice-save').is_disabled())
                await page.locator('#voice-transcript').fill('Every day at 7 PM. I need two hours to finish it')
                await page.locator('#voice-parse').click()
                await page.wait_for_function("document.getElementById('v-reminder').value !== ''")
                check('follow-up merges daily 7pm and 120 minutes', await page.locator('#v-repeat').input_value() == 'daily'
                      and await page.locator('#v-reminder').input_value() == '2026-11-20T19:00'
                      and await page.locator('#v-estimate').input_value() == '120')
                await page.screenshot(path=str(SHOTS / '01-review-desktop.png'))
                await page.locator('#v-reminder').fill('2026-11-26T19:00')
                await page.locator('#voice-save').click()
                await page.locator('#voice-error').wait_for()
                check('invalid save keeps editable entries', await page.locator('#v-title').input_value() == 'Cloud computing assignment'
                      and await page.locator('#v-reminder').input_value() == '2026-11-26T19:00')
                await page.locator('#v-reminder').fill('2026-11-20T19:00')
                await page.locator('#voice-save').evaluate('(b) => { b.click(); b.click(); }')
                await page.locator('#voice-saved').wait_for()
                tasks = await (await ctx.request.get(URL + 'api/tasks')).json()
                task = tasks[0]
                check('double-click saves one date-only task and reminder', len(tasks) == 1 and task['due_at'] == '2026-11-25'
                      and task['reminder_repeat'] == 'daily' and task['estimate_minutes'] == 120)
                check('date-only deadline appears on calendar', await page.locator('.deadline-chip').count() == 1
                      and 'Time unspecified' in await page.locator('.deadline-chip').inner_text())
                await page.locator('#voice-find').click()
                await page.get_by_role('button', name='Save deadline and find time', exact=True).wait_for()
                check('scheduler asks for exact deadline', 'What time is this assignment due?' in await page.locator('#plan-body').inner_text())
                await page.locator('#plan-deadline').fill('2026-11-25T20:00')
                await page.get_by_role('button', name='Save deadline and find time', exact=True).click()
                await page.locator('#plan-set-hours').wait_for()
                await page.locator('#plan-close').click()
                await ctx.request.put(URL + 'api/availability', data={'ranges': [
                    {'weekday': d, 'start_minute': 1080, 'end_minute': 1200} for d in (0, 1, 2)]})
                await ctx.request.post(URL + 'api/events', data={'kind': 'shift', 'title': 'Meeting with clients',
                    'start_at': '2026-11-24T00:00:00Z', 'end_at': '2026-11-24T02:00:00Z'})
                await page.reload()
                await page.locator('#needs-list').get_by_role('button', name='Find time', exact=True).click()
                await page.locator('#plan-confirm').wait_for()
                rows = await page.locator('#plan-body tbody tr').all_inner_texts()
                check('real scheduler avoids shift with two Tuesday slots', len(rows) == 2 and 'Nov 24' in rows[0]
                      and '6:00 PM' in rows[0] and '7:00 PM' in rows[1])
                check('no sessions booked before acceptance', len(await (await ctx.request.get(URL + 'api/events')).json()) == 1)
                await page.locator('#plan-confirm').click()
                await page.locator('#plan-dialog').wait_for(state='hidden')
                t = (await (await ctx.request.get(URL + 'api/tasks')).json())[0]
                check('accepted sessions total 120 and task stays pending', t['scheduled_minutes'] == 120 and not t['completed'])
                await page.locator('[data-view="tasks"]').click()
                await page.locator('#task-list .task-title').wait_for()
                check('saved task appears in Tasks', 'Cloud computing assignment' in await page.locator('#task-list').inner_text())
                await page.locator('#speak-btn').click()
                await page.locator('#voice-start').click()
                await page.evaluate("window.__speech.rec.onerror({error:'not-allowed'})")
                check('permission denied retains typing alternative', 'permission denied' in await page.locator('#voice-state').inner_text()
                      and await page.locator('#voice-transcript').is_enabled())
                await page.locator('#voice-transcript').fill('Car service due Thursday November twenty-fifth')
                await page.locator('#voice-parse').click()
                await page.locator('#voice-date-choices button').first.wait_for()
                check('weekday/date mismatch asks before save', await page.locator('#voice-date-choices button').count() == 2
                      and await page.locator('#voice-save').is_disabled())
                await page.locator('#voice-date-choices button').first.click()
                check('date choice resolves ambiguity', await page.locator('#v-date').input_value() == '2026-11-25'
                      and await page.locator('#voice-save').is_enabled())
                await page.set_viewport_size({'width': 390, 'height': 844})
                await page.screenshot(path=str(SHOTS / '02-review-mobile.png'))
                check('phone dialog fits width', await page.locator('#voice-dialog').evaluate('(d) => d.scrollWidth <= d.clientWidth'))
                await page.set_viewport_size({'width': 320, 'height': 740})
                await page.screenshot(path=str(SHOTS / '03-review-small-phone.png'))
                check('small phone review fits width', await page.locator('#voice-dialog').evaluate('(d) => d.scrollWidth <= d.clientWidth'))
                await page.locator('#voice-save').scroll_into_view_if_needed()
                await page.screenshot(path=str(SHOTS / '04-review-small-phone-save.png'))
                check('small phone save action remains reachable', await page.locator('#voice-save').is_visible())
                await page.locator('#voice-cancel').click()
                check('cancel discards unsaved draft', len(await (await ctx.request.get(URL + 'api/tasks')).json()) == 1)
                await page.locator('#speak-btn').click()
                await page.locator('#voice-start').click()
                await page.keyboard.press('Escape')
                await page.locator('#voice-dialog').wait_for(state='hidden')
                check('closing panel aborts capture', await page.evaluate('window.__speech.aborts') > 0)
                await page.locator('#speak-btn').click()
                await page.locator('#voice-transcript').fill('Keep my typed draft')
                await page.locator('#voice-start').click()
                await page.evaluate("window.__speech.rec.onerror({error:'network'})")
                check('recognition failure retains transcript and typing', await page.locator('#voice-transcript').input_value() == 'Keep my typed draft'
                      and 'continue by typing' in await page.locator('#voice-state').inner_text())
                await page.locator('#voice-cancel').click()
                await page.set_viewport_size({'width': 1280, 'height': 1800})
                await page.reload()
                before = await (await ctx.request.get(URL + 'api/tasks')).json()
                server.terminate(); server.wait(timeout=5); server = start_server(db)
                await page.reload()
                after = await (await ctx.request.get(URL + 'api/tasks')).json()
                check('task reminder repeat effort and sessions persist after restart', before == after)
                await page.clock.set_system_time(datetime(2026, 11, 20, 19, 1, tzinfo=ZoneInfo('America/Chicago')))
                await ctx.request.put(URL + 'api/_test/clock', data={'now': '2026-11-21T01:01:00Z'})
                await page.reload()
                await page.locator('#reminder-panel').wait_for()
                check('daily reminder arrives independently of Tasks view', 'Cloud computing assignment' in await page.locator('#reminder-list').inner_text())
                await page.locator('#reminder-list').get_by_role('button', name='Dismiss').click()
                await page.locator('#reminder-panel').wait_for(state='hidden')
                await page.reload()
                await page.wait_for_timeout(300)
                check('dismissal refresh preserves pending task', not await page.locator('#reminder-panel').is_visible()
                      and not (await (await ctx.request.get(URL + 'api/tasks')).json())[0]['completed'])
                await page.clock.set_system_time(datetime(2026, 11, 21, 19, 1, tzinfo=ZoneInfo('America/Chicago')))
                await ctx.request.put(URL + 'api/_test/clock', data={'now': '2026-11-22T01:01:00Z'})
                await page.reload()
                await page.locator('#reminder-panel').wait_for()
                check('next daily occurrence fires after dismissal', await page.locator('#reminder-list .reminder-item').count() == 1)
                await page.locator('#reminder-list').get_by_role('button', name='Mark complete').click()
                await page.locator('#reminder-panel').wait_for(state='hidden')
                await page.reload()
                check('completion stops recurring reminder', (await (await ctx.request.get(URL + 'api/tasks')).json())[0]['next_reminder_at'] is None)
                date_only = await (await ctx.request.post(URL + 'api/tasks', data={'title': 'Date-only assignment',
                    'category': 'College', 'due_at': '2026-11-21', 'due_timezone': 'America/Chicago'})).json()
                await page.reload()
                row = page.locator('#task-list .task').filter(has_text='Date-only assignment')
                await row.wait_for()
                check('date-only remains on time during due date evening', 'Time unspecified' in await row.inner_text()
                      and not await row.locator('.overdue-tag').count())
                await row.get_by_role('button', name='Edit', exact=True).click()
                check('editing date-only never fills midnight', await page.locator('#f-date-only').is_checked()
                      and await page.locator('#f-due').input_value() == '2026-11-21')
                await page.locator('#cancel-btn').click()
                await page.clock.set_system_time(datetime(2026, 11, 22, 0, 1, tzinfo=ZoneInfo('America/Chicago')))
                await ctx.request.put(URL + 'api/_test/clock', data={'now': '2026-11-22T06:01:00Z'})
                await page.reload()
                await row.locator('.overdue-tag').wait_for()
                check('date-only overdue only after local date ends', await row.locator('.overdue-tag').count() == 1)
                await ctx.request.delete(URL + 'api/tasks/' + str(date_only['id']))
                check('no browser JavaScript errors', not errors, str(errors))
                fallback = await browser.new_context(viewport={'width': 1280, 'height': 1800})
                fallback_page = await fallback.new_page()
                await fallback_page.add_init_script('window.SpeechRecognition = undefined; window.webkitSpeechRecognition = undefined;')
                await fallback_page.goto(URL)
                await fallback_page.locator('#speak-btn').click()
                check('unsupported browser provides typing', 'unavailable' in await fallback_page.locator('#voice-state').inner_text()
                      and await fallback_page.locator('#voice-transcript').is_enabled())
                await browser.close()
        finally:
            server.terminate(); server.wait(timeout=5)
    failed = [name for name, ok in results if not ok]
    print(f'\n{len(results) - len(failed)}/{len(results)} checks passed')
    if failed:
        raise SystemExit(1)


if __name__ == '__main__':
    asyncio.run(main())