"""Real Flask login + sample scene checks. Uses temporary SQLite; no student data."""
import asyncio
import os
import sys
import tempfile
import threading
from pathlib import Path
from playwright.async_api import async_playwright
from werkzeug.serving import make_server
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app

OUTPUT = Path(os.environ.get('PLANNER_SCREENSHOTS', '/tmp/browser/login-final'))
OUTPUT.mkdir(parents=True, exist_ok=True)
checks=[]
def check(name, value):
    if not value: raise AssertionError(name)
    checks.append(name)

def start(path, port=0):
    server=make_server('127.0.0.1',port,create_app(path),threaded=True)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    return server,thread

async def main():
  with tempfile.TemporaryDirectory() as tmp:
    db=str(Path(tmp)/'classroom.db'); server,thread=start(db)
    port=server.server_port; url=f'http://127.0.0.1:{port}'
    try:
      async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True)
        context=await browser.new_context(viewport={'width':1366,'height':768},record_video_dir=str(OUTPUT/'video'),record_video_size={'width':1366,'height':768})
        page=await context.new_page(); errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        await page.goto(url,wait_until='networkidle')
        await page.evaluate('window.originalStudy = document.getElementById("sample-study")')
        for selector in ('#stage','#login-id','#password','#signin-submit'):
            box=await page.locator(selector).bounding_box(); check('1366x768 visible '+selector,bool(box) and box['y']+box['height']<=768)
        check('Opening frame is the photo, sheet hidden',await page.locator('#sheet').evaluate('(e)=>getComputedStyle(e).visibility')=='hidden')
        check('Scroll invitation shown','Scroll to reveal your week' in await page.locator('#invitation').inner_text())
        await page.screenshot(path=str(OUTPUT/'desktop.png'))
        async def scroll_to(progress):
            await page.evaluate('(p)=>{const s=document.getElementById("scroll-story");window.scrollTo(0,s.offsetTop+p*(s.offsetHeight-innerHeight))}',progress)
            await page.wait_for_timeout(120)
        await scroll_to(.08)
        corners=await page.evaluate("""()=>{const S=WorkStudyScene,cam=document.getElementById('camera').getBoundingClientRect(),sc=cam.width/1536,r=document.getElementById('sheet').getBoundingClientRect();return {sheet:[r.left,r.top,r.right,r.bottom],cover:[cam.left+155*sc,cam.top+334*sc,cam.left+1045*sc,cam.top+773*sc]}}""")
        check('Sheet starts on the notebook cover',all(abs(x-y)<6 for x,y in zip(corners['sheet'],corners['cover'])))
        await scroll_to(.83)
        check('Meeting extended to 7 overlaps study','5–7 PM' in await page.locator('#shift-hours').inner_text() and '6–7 PM' in await page.locator('#study-hours').inner_text())
        check('Overlap outlined',await page.locator('#overlap').evaluate('(e)=>e.style.opacity')=='1')
        await page.screenshot(path=str(OUTPUT/'overlap.png'))
        login=page.get_by_label('Login ID',exact=True)
        await scroll_to(.5)
        await login.fill('typing-test')
        before=await login.bounding_box()
        await scroll_to(.75)
        check('Focus retained in transit',await login.evaluate('(e)=>document.activeElement===e'))
        await scroll_to(1)
        check('Typing retained after scroll',await login.input_value()=='typing-test')
        check('Form stays fixed',before==await login.bounding_box())
        await login.fill(''); await login.blur()
        check('Study moves to 7–8','7–8 PM' in await page.locator('#study-hours').inner_text())
        check('Final caption',await page.locator('#sheet-caption').inner_text()=='Meeting extended. Study moved to 7–8 PM.')
        check('Paper due Wednesday 9 PM','9 PM' in await page.locator('.deadline').inner_text())
        check('Same study DOM element',await page.evaluate('window.originalStudy===document.getElementById("sample-study")'))
        await page.screenshot(path=str(OUTPUT/'final.png'))
        check('Fictional scene never saves data',(await page.request.get(url+'/api/tasks')).status==401)
        await scroll_to(0)
        check('Reverse returns to six','6–7 PM' in await page.locator('#study-hours').text_content() and '5–6 PM' in await page.locator('#shift-hours').text_content())
        video=page.video
        await context.close()
        if video: await video.save_as(str(OUTPUT/'motion.webm'))
        # Never record screenshots/video of credential entry.
        context=await browser.new_context(viewport={'width':1280,'height':1800})
        page=await context.new_page(); page.on('pageerror',lambda error:errors.append(str(error)))
        await page.goto(url,wait_until='networkidle')
        await page.locator('#login-id').focus(); await page.keyboard.press('Tab')
        check('Keyboard goes from Login ID to Password',await page.locator('#password').evaluate('(e)=>document.activeElement===e'))
        await page.keyboard.press('Tab'); await page.keyboard.press('Enter')
        check('Keyboard show password',await page.locator('#password').get_attribute('type')=='text')
        await page.keyboard.press('Enter')
        check('Password manager support',await page.locator('#password').get_attribute('autocomplete')=='current-password')
        await page.locator('#register-toggle').click()
        await page.locator('#login-id').fill('classroom-student')
        await page.locator('#password').fill('test-only-password-43829')
        await page.locator('#password').press('Enter')
        await page.wait_for_url('**/magnus')
        check('Registration opens real planner',await page.locator('#add-btn').is_visible())
        await page.locator('#add-btn').click()
        await page.locator('[data-add="task"]').click()
        await page.locator('#f-title').fill('Authenticated cloud computing paper')
        await page.locator('#f-category').select_option('College')
        await page.locator('#f-due').fill('2032-11-25T21:00')
        await page.locator('#save-btn').click()
        await page.locator('#task-dialog').wait_for(state='hidden')
        tasks=await (await page.request.get(url+'/api/tasks')).json()
        check('Task saves in signed-in SQLite workspace',len(tasks)==1 and tasks[0]['title']=='Authenticated cloud computing paper')
        await page.reload(wait_until='networkidle')
        check('Task remains after refresh',len(await (await page.request.get(url+'/api/tasks')).json())==1)
        await page.locator('#profile-btn').click(); await page.locator('#logout-btn').click(); await page.wait_for_url(url+'/')
        check('Logout blocks private API',(await page.request.get(url+'/api/tasks')).status==401)
        await page.locator('#login-id').fill('classroom-student'); await page.locator('#password').fill('wrong-password-000')
        await page.locator('#password').press('Enter')
        await page.get_by_text('Login ID or password is incorrect.',exact=True).wait_for()
        check('Incorrect login shows inline error',await page.locator('#form-message').is_visible())
        check('Incorrect login retains entries',await page.locator('#login-id').input_value()=='classroom-student')
        await page.locator('#password').fill('test-only-password-43829'); await page.locator('#password').press('Enter')
        await page.wait_for_url('**/magnus')
        check('Correct login restores saved task',len(await (await page.request.get(url+'/api/tasks')).json())==1)
        server.shutdown(); thread.join(); server.server_close(); server,thread=start(db,port)
        await page.reload(wait_until='networkidle')
        check('Flask restart preserves session and saved task',len(await (await page.request.get(url+'/api/tasks')).json())==1)
        await page.locator('#profile-btn').click(); await page.locator('#logout-btn').click(); await page.wait_for_url(url+'/')
        for width in (390,320):
            await page.set_viewport_size({'width':width,'height':844})
            await page.reload(wait_until='networkidle')
            check('No horizontal overflow '+str(width),await page.locator('body').evaluate('(e)=>e.scrollWidth<=innerWidth'))
            check('Photo then form on mobile '+str(width),await page.locator('.signin').evaluate('(e)=>e.getBoundingClientRect().top >= document.getElementById("stage").getBoundingClientRect().bottom - 1'))
            box=await page.locator('#signin-submit').bounding_box(); check('Mobile submit visible '+str(width),box['y']+box['height']<=844)
            await page.screenshot(path=str(OUTPUT/f'mobile-{width}.png'))
            await page.locator('#reveal').click(); await page.wait_for_timeout(2700)
            await page.screenshot(path=str(OUTPUT/f'mobile-model-{width}.png'))
            check('Mobile study placement '+str(width),'7–8 PM' in await page.locator('#study-hours').inner_text())
            check('Mobile reveal pressed '+str(width),await page.locator('#reveal').get_attribute('aria-pressed')=='true')
        await context.close()
        reduced=await browser.new_context(viewport={'width':1280,'height':1800},reduced_motion='reduce')
        page=await reduced.new_page(); await page.goto(url,wait_until='networkidle')
        check('Reduced motion shows finished scene immediately','7–8 PM' in await page.locator('#study-hours').inner_text() and await page.locator('#sheet-caption').evaluate('(e)=>e.style.opacity')=='1')
        await reduced.close()
        check('No browser runtime errors',not errors)
        await browser.close()
        print(f'{len(checks)} browser checks passed. Screenshots and silent motion recording: {OUTPUT}')
        (OUTPUT/'checks.txt').write_text('\n'.join(checks)+'\n')
    finally:
      server.shutdown(); thread.join(); server.server_close()

asyncio.run(main())
