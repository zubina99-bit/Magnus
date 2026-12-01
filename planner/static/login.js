(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var S = window.WorkStudyScene;
  var registration = false;
  var busy = false;
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  var queued = false;
  var manual = reduced.matches ? 1 : 0;   // progress used on phones and with reduced motion
  var revealed = reduced.matches;
  var animation = null;
  var lastStatus = '';
  function navigateToPlanner(session) {
    if (window.parent !== window) {
      // Only request a known destination; the owning page performs navigation. The session
      // travels with the request because embedded previews may block the sign-in cookie.
      window.parent.postMessage({ type: 'work-study:signed-in', session: session || null }, new URL(document.baseURI).origin);
    } else window.location.assign('/planner');
  }
  function isPhone() { return window.innerWidth <= 760; }
  function usesButton() { return isPhone() || reduced.matches; }
  function progress() {
    if (usesButton()) return manual;
    var story = $('scroll-story');
    var travel = story.offsetHeight - window.innerHeight;
    return Math.max(0, Math.min(1, (window.scrollY - story.offsetTop) / Math.max(1, travel)));
  }
  function matrix(w, h, quad) { return 'matrix3d(' + S.homography(w, h, quad).join(',') + ')'; }
  function render() {
    queued = false;
    var p = progress();
    var pose = S.pose(p);
    var stage = $('stage'), sheet = $('sheet');
    var bw = stage.clientWidth, bh = stage.clientHeight, phone = isPhone();
    var cam = S.camera(bw, bh, phone ? .1 : .4, phone ? .5 : .56, pose.zoom);
    $('camera').style.transform = 'translate(' + cam.x + 'px,' + cam.y + 'px) scale(' + cam.scale + ')';
    // Raised sheet target in screen pixels, kept left of the form, then converted into image pixels.
    var sw = sheet.offsetWidth, sh = sheet.offsetHeight, ratio = sh / sw, tw, tx, ty;
    if (phone) {
      tw = Math.min(bw - 24, (bh - 84) / ratio); tx = (bw - tw) / 2; ty = 12 + (bh - 84 - tw * ratio) / 2;
    } else {
      var m = Math.max(24, bw * .045);
      var formLeft = document.querySelector('.signin').getBoundingClientRect().left;
      var avail = Math.max(280, formLeft - 2 * m);
      tw = Math.min(620, avail, (bh - 2 * m) / ratio);
      tx = m + Math.max(0, avail - tw) * .35; ty = (bh - tw * ratio) / 2;
    }
    var th = tw * ratio;
    var toImage = function (x, y) { return [(x - cam.x) / cam.scale, (y - cam.y) / cam.scale]; };
    var target = [toImage(tx, ty), toImage(tx + tw, ty), toImage(tx + tw, ty + th), toImage(tx, ty + th)];
    var arc = Math.sin(Math.PI * pose.lift) * 36 / cam.scale;
    var quad = S.lerpQuad(S.COVER, target, pose.lift).map(function (pt) { return [pt[0], pt[1] - arc]; });
    sheet.style.transform = matrix(sw, sh, quad);
    sheet.style.setProperty('--paper', pose.paper.toFixed(3));
    sheet.style.setProperty('--rules', pose.rules.toFixed(3));
    sheet.style.setProperty('--content', pose.content.toFixed(3));
    sheet.style.visibility = pose.rules > 0 || pose.paper > 0 ? 'visible' : 'hidden';
    sheet.dataset.progress = p.toFixed(3);
    // Shadow stays on the cover, softening and drifting right as the gap grows.
    var shadow = $('sheet-shadow');
    var dx = 26 * pose.lift, dy = 8 * pose.lift;
    shadow.style.transform = matrix(sw, sh, S.COVER.map(function (pt) { return [pt[0] + dx, pt[1] + dy]; }));
    shadow.style.opacity = String(.62 * Math.min(1, pose.paper * 1.6) * (1 - .55 * pose.lift));
    shadow.style.filter = 'blur(' + (3 + 22 * pose.lift).toFixed(1) + 'px)';
    var trace = $('cover-trace');
    trace.style.strokeDashoffset = String(1 - pose.trace);
    trace.style.opacity = String(Math.max(0, 1 - pose.lift * 2.2));
    $('invitation').style.opacity = String(Math.max(0, 1 - p / .07));
    var row = parseFloat(getComputedStyle(sheet).getPropertyValue('--row')) || 58;
    $('sample-shift').style.height = ((pose.shiftEnd - 5) * row) + 'px';
    $('sample-study').style.top = ((pose.studyStart - 5) * row) + 'px';
    var over = Math.max(0, pose.shiftEnd - pose.studyStart);
    $('overlap').style.top = ((pose.studyStart - 5) * row) + 'px';
    $('overlap').style.height = (Math.min(1, over) * row) + 'px';
    $('overlap').style.opacity = pose.overlap ? '1' : '0';
    var end = Math.round(pose.shiftEnd), start = Math.round(pose.studyStart);
    $('shift-hours').textContent = '5–' + end + ' PM · Work';
    $('study-hours').textContent = start + '–' + (start + 1) + ' PM · Study';
    $('sheet-caption').style.opacity = String(pose.caption);
    var status = pose.finished ? 'Meeting extended. Study moved to 7–8 PM. Paper still due Wednesday at 9 PM.' : '';
    if (status !== lastStatus) { $('scene-status').textContent = status; lastStatus = status; }
    $('reveal').textContent = revealed ? 'Show the desk' : 'Reveal sample week';
    $('reveal').setAttribute('aria-pressed', String(revealed));
  }
  function requestRender() { if (!queued) { queued = true; requestAnimationFrame(render); } }
  $('reveal').addEventListener('click', function () {
    revealed = !revealed;
    if (!usesButton()) { // desktop keyboard path: drive the same native scroll
      var story = $('scroll-story');
      window.scrollTo({ top: revealed ? story.offsetTop + story.offsetHeight - window.innerHeight : 0, behavior: 'smooth' });
      return;
    }
    if (animation) cancelAnimationFrame(animation);
    var from = manual, to = revealed ? 1 : 0;
    if (reduced.matches) { manual = to; render(); return; }
    var startTime = null, duration = 2400;
    var step = function (now) {
      if (startTime == null) startTime = now;
      var t = Math.min(1, (now - startTime) / duration);
      manual = from + (to - from) * t; render();
      animation = t < 1 ? requestAnimationFrame(step) : null;
    };
    animation = requestAnimationFrame(step);
  });
  window.addEventListener('scroll', function () {
    if (!usesButton()) revealed = progress() > .5;
    requestRender();
  }, { passive: true });
  window.addEventListener('resize', requestRender);
  reduced.addEventListener('change', requestRender);
  $('stage').querySelector('img').addEventListener('load', requestRender);
  render();
  $('show-password').addEventListener('click', function () {
    var show = $('password').type === 'password'; $('password').type = show ? 'text' : 'password';
    $('show-password').setAttribute('aria-label', show ? 'Hide password' : 'Show password'); $('show-password').setAttribute('aria-pressed', String(show));
  });
  $('register-toggle').addEventListener('click', function () {
    if (busy) return;
    registration = !registration;
    $('signin-subtitle').textContent = registration ? 'Create your own planner account' : 'Sign in to your planner';
    $('submit-label').textContent = registration ? 'Create account' : 'Sign in';
    $('account-prompt').textContent = registration ? 'Already have an account?' : 'New here?';
    $('register-toggle').textContent = registration ? 'Sign in' : 'Create account';
    $('password').autocomplete = registration ? 'new-password' : 'current-password';
    $('account-detail').textContent = registration ? 'Choose a Login ID (3–40 characters) and a password (10–128 characters). No email recovery is available.' : 'Classroom demo · Login ID: admin · Password: admin';
    $('form-message').textContent = ''; $('login-id').focus();
  });
  $('signin-form').addEventListener('submit', async function (event) {
    event.preventDefault(); if (busy) return;
    busy = true; $('signin-submit').disabled = true; $('register-toggle').disabled = true;
    $('submit-label').textContent = registration ? 'Creating account…' : 'Signing in…'; $('signin-form').setAttribute('aria-busy', 'true'); $('form-message').textContent = '';
    try {
      var response = await fetch(registration ? '/api/auth/register' : '/api/auth/login', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ login_id: $('login-id').value.trim(), password: $('password').value }) });
      var contentType = response.headers.get('Content-Type') || '';
      if (!contentType.includes('application/json')) throw new Error('The Python planner is unavailable. Start Flask and try again.');
      var result = await response.json(); if (!response.ok) throw new Error(result.error || 'Sign-in failed. Try again.');
      navigateToPlanner(result.session);
    } catch (error) { $('form-message').textContent = error.message === 'Failed to fetch' ? 'Could not reach the planner. Check your connection and try again.' : error.message; }
    finally { busy = false; $('signin-submit').disabled = false; $('register-toggle').disabled = false; $('submit-label').textContent = registration ? 'Create account' : 'Sign in'; $('signin-form').removeAttribute('aria-busy'); }
  });
  fetch('/api/auth/me', { credentials: 'same-origin' }).then(function (response) {
    return response.ok ? response.json() : null;
  }).then(function (account) {
    if (account && account.authenticated) navigateToPlanner();
  }).catch(function () { /* The form reports connectivity errors on submission. */ });
})();
