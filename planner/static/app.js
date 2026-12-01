// Work & Study – weekly planner. Plain browser JavaScript, no build step.
// Times are typed in local time, sent to Flask as UTC ISO strings, and shown in local time.
// Example items live only in this file (never sent to the server) and are clearly marked.
(function () {
  "use strict";

  // ---------- constants ----------
  var HOUR_PX = 96;
  var PX_PER_MIN = HOUR_PX / 60;
  var DAY_MS = 86400000;
  var KIND_LABEL = { shift: "Work shift", study: "Study session", deadline: "Deadline" };
  var SHORT_LABEL = { shift: "Shift", study: "Study", deadline: "Due" };

  // ---------- state ----------
  var tasks = [];
  var events = [];
  var availability = [];
  var TIMEZONE = (Intl.DateTimeFormat().resolvedOptions().timeZone) || "UTC";
  var examplesOn = localStorage.getItem("ws-examples") === "1";
  var fixedClock = null;
  var workspaceReady = false;
  function currentDate() { return fixedClock ? new Date(fixedClock) : new Date(); }
  function nowMs() { return currentDate().getTime(); }
  var view = "week";
  var weekStart = startOfWeek(currentDate());
  var selectedDay = startOfDay(currentDate());
  var lastRenderKey = "";
  var editingTaskId = null;
  var editingEventId = null;
  var returnFocusKey = null;

  var $ = function (id) { return document.getElementById(id); };

  // ---------- date helpers ----------
  function startOfDay(d) { var x = new Date(d); x.setHours(0, 0, 0, 0); return x; }
  function addDays(d, n) { var x = new Date(d); x.setDate(x.getDate() + n); return x; }
  function startOfWeek(d) { var x = startOfDay(d); var dow = (x.getDay() + 6) % 7; return addDays(x, -dow); } // Monday
  function sameDay(a, b) { return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate(); }
  function pad(n) { return String(n).padStart(2, "0"); }
  function dateInput(d) { return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
  function timeInput(d) { return pad(d.getHours()) + ":" + pad(d.getMinutes()); }
  function dtInput(iso) { if (!iso) return ""; var d = new Date(iso); return dateInput(d) + "T" + timeInput(d); }
  function localToUtc(value) {
    if (!value) return null;
    var d = new Date(value);
    return isNaN(d.getTime()) ? "invalid" : d.toISOString();
  }
  function fmtTime(d) { return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }); }
  function fmtRange(a, b) { return fmtTime(a) + " – " + fmtTime(b); }
  function fmtDay(d) { return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" }); }
  function taskDate(iso) { return /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(iso + "T12:00") : new Date(iso); }
  function fmtDue(iso) { var d = taskDate(iso); return fmtDay(d) + " · " + (iso.length === 10 ? "Time unspecified" : fmtTime(d)); }
  function fmtDuration(min) {
    min = Math.round(min);
    var h = Math.floor(min / 60), m = min % 60;
    if (!h) return m + "m";
    return m ? h + "h " + m + "m" : h + "h";
  }
  function weekLabel(ws) {
    var we = addDays(ws, 6);
    var mon = function (d) { return d.toLocaleDateString(undefined, { month: "short" }); };
    if (ws.getFullYear() !== we.getFullYear())
      return mon(ws) + " " + ws.getDate() + ", " + ws.getFullYear() + " – " + mon(we) + " " + we.getDate() + ", " + we.getFullYear();
    if (ws.getMonth() !== we.getMonth())
      return mon(ws) + " " + ws.getDate() + " – " + mon(we) + " " + we.getDate() + ", " + we.getFullYear();
    return mon(ws) + " " + ws.getDate() + " – " + we.getDate() + ", " + we.getFullYear();
  }

  // ---------- examples (never saved) ----------
  function exampleData() {
    var ws = startOfWeek(currentDate());
    function at(day, h, m) { var d = addDays(ws, day); d.setHours(h, m || 0, 0, 0); return d.toISOString(); }
    var exTasks = [
      { id: "ex-t1", title: "Database design assignment", category: "College", due_at: at(3, 23, 59), estimate_minutes: 360 },
      { id: "ex-t2", title: "Statistics problem set 5", category: "College", due_at: at(5, 12, 0), estimate_minutes: 180 },
      { id: "ex-t3", title: "Send weekly shift availability", category: "Work", due_at: at(4, 17, 0), estimate_minutes: null }
    ];
    var exEvents = [
      { id: "ex-e1", kind: "shift", title: "Meeting with clients", start_at: at(0, 16), end_at: at(0, 21), task_id: null },
      { id: "ex-e2", kind: "study", title: "Review SQL joins", start_at: at(1, 19), end_at: at(1, 20, 30), task_id: "ex-t1" },
      { id: "ex-e3", kind: "shift", title: "Meeting with clients", start_at: at(2, 16), end_at: at(2, 21), task_id: null },
      { id: "ex-e4", kind: "study", title: "Draft ER diagram", start_at: at(2, 21, 30), end_at: at(2, 23), task_id: "ex-t1" },
      { id: "ex-e5", kind: "study", title: "Stats lecture review", start_at: at(3, 10), end_at: at(3, 11), task_id: "ex-t2" },
      { id: "ex-e6", kind: "shift", title: "Meeting with clients", start_at: at(5, 9), end_at: at(5, 15), task_id: null }
    ];
    exTasks.forEach(function (t) {
      t.example = true; t.completed = false; t.reminder_at = null; t.reminder_acknowledged_at = null;
      t.scheduled_minutes = exEvents.filter(function (e) { return e.task_id === t.id; })
        .reduce(function (sum, e) { return sum + (new Date(e.end_at) - new Date(e.start_at)) / 60000; }, 0);
    });
    exEvents.forEach(function (e) { e.example = true; });
    return { tasks: exTasks, events: exEvents };
  }
  var examples = exampleData();
  function allTasks() { return examplesOn ? tasks.concat(examples.tasks) : tasks; }
  function allEvents() { return examplesOn ? events.concat(examples.events) : events; }
  function taskById(id) { return allTasks().filter(function (t) { return t.id === id; })[0] || null; }

  // ---------- task rules ----------
  function isOverdue(t) {
    if (t.completed) return false;
    if (t.due_at.length === 10) return t.due_at < currentDate().toLocaleDateString("en-CA", { timeZone: t.due_timezone || TIMEZONE });
    return taskDate(t.due_at).getTime() < nowMs();
  }
  function reminderIsDue(t) {
    return !t.example && !t.completed && !isOverdue(t) && t.next_reminder_at &&
      new Date(t.next_reminder_at).getTime() <= nowMs();
  }
  function remainingMinutes(t) {
    return t.estimate_minutes ? Math.max(t.estimate_minutes - (t.scheduled_minutes || 0), 0) : null;
  }
  function needsPlanning() {
    var now = nowMs();
    return allTasks().filter(function (t) {
      if (t.completed || isOverdue(t)) return false;
      if (t.conflict_count) return true; // a shift now overlaps one of its study sessions
      if (t.estimate_minutes) return remainingMinutes(t) > 0;
      return t.category === "College";
    }).sort(function (a, b) { return taskDate(a.due_at) - taskDate(b.due_at); });
  }

  function conflictedSessions(taskId) {
    return allEvents().filter(function (e) { return e.conflict && (taskId === undefined || e.task_id === taskId); })
      .sort(function (a, b) { return new Date(a.start_at) - new Date(b.start_at); });
  }
  function overlappingShifts(ev) {
    var s = new Date(ev.start_at), e = new Date(ev.end_at);
    return allEvents().filter(function (x) { return x.kind === "shift" && new Date(x.start_at) < e && s < new Date(x.end_at); });
  }
  function showNotice(msg) { var n = $("page-notice"); n.textContent = msg || ""; n.hidden = !msg; }

  // ---------- API ----------
  // Embedded previews hand over the session through the frame name because browsers
  // may block the sign-in cookie inside another site's frame.
  var embeddedSession = /^ws-session:([A-Za-z0-9_-]{20,64})$/.exec(window.name || "");
  function api(method, url, body) {
    var opts = { method: method, headers: {} };
    if (embeddedSession) opts.headers["X-Planner-Session"] = embeddedSession[1];
    if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    return fetch(url, opts).then(function (res) {
      if (res.status === 401) { goToLogin(); }
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) {
          var err = new Error(data.error || ("Request failed (" + res.status + ")"));
          err.status = res.status; err.code = data.code;
          throw err;
        }
        return data;
      });
    });
  }
  function showPageError(msg) { var e = $("page-error"); e.textContent = msg || ""; e.hidden = !msg; }
  // Leaving the planner: inside the preview ask the owning page to navigate; top-frame access is blocked cross-origin.
  function goToLogin() {
    if (window.parent !== window) window.parent.postMessage({ type: 'work-study:signed-out' }, new URL(document.baseURI).origin);
    else window.location.assign('/');
  }
  (function profileMenu() {
    var btn = $('profile-btn'), menu = $('profile-menu');
    if (!btn) return;
    function mark() {
      var cur = document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
      menu.querySelectorAll('[data-theme-choice]').forEach(function (b) { b.setAttribute('aria-checked', String(b.dataset.themeChoice === cur)); });
    }
    function close() { menu.hidden = true; btn.setAttribute('aria-expanded', 'false'); }
    btn.addEventListener('click', function (e) { e.stopPropagation(); menu.hidden = !menu.hidden; btn.setAttribute('aria-expanded', String(!menu.hidden)); mark(); });
    menu.addEventListener('click', function (e) {
      var t = e.target.closest('[data-theme-choice]');
      if (!t) return;
      if (t.dataset.themeChoice === 'dark') document.documentElement.dataset.theme = 'dark'; else delete document.documentElement.dataset.theme;
      try { localStorage.setItem('planner-theme', t.dataset.themeChoice); } catch (err) {}
      mark(); close();
    });
    document.addEventListener('click', function (e) { if (!menu.hidden && !menu.contains(e.target) && e.target !== btn) close(); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !menu.hidden) { close(); btn.focus(); } });
  })();
  if ($('logout-btn')) $('logout-btn').addEventListener('click', function () {
    api('POST', '/api/auth/logout', {}).then(function () { goToLogin(); }).catch(function (err) { showPageError(err.message); });
  });

  function loadAll(force) {
    return api("GET", "/api/workspace").then(function (workspace) {
      syncWorkspace(workspace);
      return Promise.all([api("GET", "/api/tasks"), api("GET", "/api/events"), api("GET", "/api/availability")]);
    }).then(function (r) {
      tasks = r[0]; events = r[1]; availability = r[2];
      showPageError("");
      render(force);
    }).catch(function (err) { showPageError("Could not load your planner: " + err.message); });
  }
  function refreshAfter(promise, onError) {
    return promise.then(function () { return loadAll(true); })
      .catch(function (err) { (onError || showPageError)(err.message); return loadAll(true); });
  }

  // ---------- DOM helpers ----------
  function el(tag, className, text) {
    var e = document.createElement(tag);
    if (className) e.className = className;
    if (text !== undefined && text !== null) e.textContent = text; // textContent: no HTML injection
    return e;
  }
  function button(className, text, onClick, key) {
    var b = el("button", className, text);
    b.type = "button";
    if (onClick) b.addEventListener("click", onClick);
    if (key) b.setAttribute("data-focus-key", key);
    return b;
  }
  function exampleTag(item) { return item.example ? el("span", "example-tag", "Example") : null; }
  function append(parent) { for (var i = 1; i < arguments.length; i++) if (arguments[i]) parent.appendChild(arguments[i]); return parent; }

  // ---------- render orchestration ----------
  function render(force) {
    // Redraw when data, view, the minute, or any time-based state (due reminders, overdue) changes.
    var timeState = allTasks().map(function (t) { return (reminderIsDue(t) ? "r" : "") + (isOverdue(t) ? "o" : ""); }).join(",");
    var key = JSON.stringify([tasks, events, availability, examplesOn, view, +weekStart, +selectedDay, Math.floor(nowMs() / 60000), timeState]);
    if (!force && key === lastRenderKey) return;
    lastRenderKey = key;
    var active = document.activeElement;
    var focusKey = active && active.getAttribute && active.getAttribute("data-focus-key");

    renderChrome();
    renderReminders();
    if (view === "week") { renderCalendar(); renderDayPicker(); renderAgenda($("agenda"), selectedDay); renderNeeds($("needs-list")); }
    if (view === "overview") renderOverview();
    if (view === "tasks") renderTaskList();

    if (focusKey && document.activeElement === document.body) {
      var again = document.querySelector('[data-focus-key="' + focusKey + '"]');
      if (again) again.focus({ preventScroll: true });
    }
  }

  function renderChrome() {
    document.querySelectorAll(".nav-link").forEach(function (a) {
      if (a.getAttribute("data-view") === view) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    ["week", "overview", "tasks"].forEach(function (v) { $("view-" + v).hidden = v !== view; });
    $("week-nav").hidden = view !== "week";
    $("mobile-find").hidden = view === "tasks";
    $("example-banner").hidden = !examplesOn;
    $("examples-toggle").checked = examplesOn;
    $("examples-toggle").disabled = !!fixedClock;
    $("demo-banner").hidden = !fixedClock;
    $("demo-clock").textContent = fixedClock ? "Clock fixed at " + fmtDue(fixedClock) + " · " + TIMEZONE : "";
    if (view === "week") {
      $("view-title").textContent = weekLabel(weekStart);
      $("view-sub").textContent = "Week Planner";
      document.title = "Week of " + weekLabel(weekStart) + " – Work & Study";
    } else if (view === "overview") {
      $("view-title").textContent = "Overview";
      $("view-sub").textContent = currentDate().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric" });
      document.title = "Overview – Work & Study";
    } else {
      $("view-title").textContent = "Tasks";
      $("view-sub").textContent = "Deadlines and to-dos across work, college, and personal life";
      document.title = "Tasks – Work & Study";
    }
  }

  // ---------- reminders ----------
  function renderReminders() {
    var due = tasks.filter(reminderIsDue).sort(function (a, b) {
      return new Date(a.next_reminder_at) - new Date(b.next_reminder_at) || a.id - b.id;
    });
    var list = $("reminder-list");
    list.innerHTML = "";
    $("reminder-panel").hidden = due.length === 0;
    due.forEach(function (t) {
      var li = el("li", "reminder-item");
      li.setAttribute("data-task-id", String(t.id));
      var text = append(el("div", "reminder-text"), el("p", "task-title", t.title),
        el("p", "reminder-when", t.missed_reminder_count > 1 ? "You missed " + t.missed_reminder_count + " reminders for " + t.title : "Reminder " + fmtDue(t.next_reminder_at) + " · Due " + fmtDue(t.due_at)),
        el("p", "reminder-when", "Next reminder: " + PlannerReminders.fmt(t.future_reminder_at, t.due_timezone)));
      var dismiss = button("btn btn-ghost btn-small", "Dismiss", function () {
        dismiss.disabled = true; refreshAfter(api("PATCH", "/api/tasks/" + t.id, { acknowledge_reminder: true }));
      });
      var done = button("btn btn-primary btn-small", "Mark complete", function () {
        done.disabled = true; refreshAfter(api("PATCH", "/api/tasks/" + t.id, { completed: true }));
      });
      append(li, text, append(el("div", "task-actions"), dismiss, done, button("btn btn-ghost btn-small", "Edit reminder", function () { openReminder(t); }), button("btn btn-ghost btn-small", "Turn off reminders", function () { turnOffReminder(t); })));
      list.appendChild(li);
    });
  }

  // ---------- calendar ----------
  function weekItems(ws) {
    var days = [];
    for (var i = 0; i < 7; i++) {
      var ds = addDays(ws, i), de = addDays(ws, i + 1);
      var segs = allEvents().map(function (ev) {
        var s = new Date(ev.start_at), e = new Date(ev.end_at);
        if (e <= ds || s >= de) return null;
        return { ev: ev, s: s < ds ? ds : s, e: e > de ? de : e, realS: s, realE: e };
      }).filter(Boolean).sort(function (a, b) { return a.s - b.s || b.e - a.e; });
      var due = allTasks().filter(function (t) { var d = taskDate(t.due_at); return d >= ds && d < de; })
        .sort(function (a, b) { return taskDate(a.due_at) - taskDate(b.due_at); });
      days.push({ date: ds, segs: segs, due: due });
    }
    return days;
  }

  function layoutColumns(segs) {
    // Assign side-by-side columns to overlapping events within a day.
    var cluster = [], clusterEnd = 0, colsEnd = [];
    function flush() {
      cluster.forEach(function (s) { s.cols = colsEnd.length; });
      cluster = []; colsEnd = [];
    }
    segs.forEach(function (seg) {
      if (cluster.length && seg.s >= clusterEnd) flush();
      var col = colsEnd.findIndex(function (end) { return end <= seg.s; });
      if (col === -1) { col = colsEnd.length; colsEnd.push(seg.e); } else colsEnd[col] = seg.e;
      seg.col = col;
      cluster.push(seg);
      clusterEnd = cluster.length === 1 ? seg.e : (seg.e > clusterEnd ? seg.e : clusterEnd);
    });
    flush();
  }

  function renderCalendar() {
    var cal = $("calendar");
    var oldBody = cal.querySelector(".cal-body");
    var prevScroll = oldBody ? oldBody.scrollTop : null;
    var prevWeek = cal.getAttribute("data-week");
    var days = weekItems(weekStart);
    var today = currentDate();

    var startHour = 7, endHour = 23;
    days.forEach(function (d) {
      d.segs.forEach(function (s) {
        var sh = (s.s - d.date) / 3600000, eh = (s.e - d.date) / 3600000;
        startHour = Math.min(startHour, Math.floor(sh));
        endHour = Math.max(endHour, Math.ceil(eh));
      });
    });
    startHour = Math.max(0, startHour); endHour = Math.min(24, endHour);

    cal.innerHTML = "";
    cal.setAttribute("data-week", String(+weekStart));

    var head = el("div", "cal-head");
    head.appendChild(el("div", "cal-gutter-label", ""));
    days.forEach(function (d) {
      var h = el("div", "cal-dayhead" + (sameDay(d.date, today) ? " is-today" : ""));
      append(h, el("div", "cal-dow", d.date.toLocaleDateString(undefined, { weekday: "short" })),
        el("div", "cal-date", String(d.date.getDate())));
      if (sameDay(d.date, today)) h.setAttribute("aria-current", "date");
      head.appendChild(h);
    });

    var dueRow = el("div", "cal-due");
    dueRow.appendChild(el("div", "cal-due-label", "Due"));
    days.forEach(function (d, i) {
      var cell = el("div", "cal-due-cell" + (sameDay(d.date, today) ? " is-today" : ""));
      d.due.forEach(function (t) { cell.appendChild(deadlineChip(t, i)); });
      dueRow.appendChild(cell);
    });

    var body = el("div", "cal-body");
    var height = (endHour - startHour) * HOUR_PX;
    var gutter = el("div", "cal-gutter");
    gutter.style.height = height + "px";
    for (var hr = startHour + 1; hr < endHour; hr++) {
      var lab = el("span", "cal-hour", fmtHour(hr));
      lab.style.top = ((hr - startHour) * HOUR_PX) + "px";
      gutter.appendChild(lab);
    }
    body.appendChild(gutter);

    days.forEach(function (d, i) {
      var col = el("div", "cal-col" + (sameDay(d.date, today) ? " is-today" : ""));
      col.style.height = height + "px";
      col.setAttribute("aria-label", d.date.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }));
      col.setAttribute("role", "group");
      layoutColumns(d.segs);
      d.segs.forEach(function (seg) { col.appendChild(eventCard(seg, d.date, startHour, i)); });
      if (sameDay(d.date, today)) {
        var mins = (today - d.date) / 60000 - startHour * 60;
        if (mins >= 0 && mins <= height / PX_PER_MIN) {
          var line = el("div", "now-line");
          line.style.top = (mins * PX_PER_MIN) + "px";
          line.setAttribute("aria-hidden", "true");
          col.appendChild(line);
        }
      }
      body.appendChild(col);
    });

    append(cal, head, dueRow, body);

    if (prevScroll !== null && prevWeek === String(+weekStart)) body.scrollTop = prevScroll;
    else {
      var first = Infinity;
      days.forEach(function (d) { d.segs.forEach(function (s) { first = Math.min(first, (s.s - d.date) / 60000); }); });
      var target = isFinite(first) ? Math.min(first, 8 * 60) : 8 * 60;
      body.scrollTop = Math.max(0, (target - startHour * 60) * PX_PER_MIN - 12);
    }
  }

  function fmtHour(h) {
    var d = new Date(2000, 0, 1, h);
    return d.toLocaleTimeString(undefined, { hour: "numeric" });
  }

  function eventCard(seg, dayDate, startHour, dayIndex) {
    var ev = seg.ev;
    var minutes = (seg.e - seg.s) / 60000;
    var top = ((seg.s - dayDate) / 60000 - startHour * 60) * PX_PER_MIN;
    var size = minutes < 50 ? " is-short" : minutes < 100 ? " is-medium" : "";
    var b = button("event kind-" + ev.kind + size + (ev.conflict ? " has-conflict" : "") + (ev.example ? " is-example" : ""), null,
      function () { openDetails({ type: "event", item: ev }, b); }, "ev-" + ev.id + "-" + dayIndex);
    b.style.top = Math.max(0, top) + "px";
    b.style.height = Math.max(minutes * PX_PER_MIN - 2, 18) + "px";
    var w = 100 / (seg.cols || 1);
    b.style.left = "calc(" + (seg.col * w) + "% + 2px)";
    b.style.width = "calc(" + w + "% - 4px)";
    b.setAttribute("data-day", String(dayIndex));
    var range = fmtRange(seg.realS, seg.realE);
    var label = ev.conflict ? "Schedule conflict" : SHORT_LABEL[ev.kind];
    append(b, el("span", "event-type", label), el("span", "event-title", ev.title),
      el("span", "event-time", size ? (ev.conflict ? "Schedule conflict" : SHORT_LABEL[ev.kind]) + " · " + range : range)); // smaller cards keep the label beside the time
    b.setAttribute("aria-label", KIND_LABEL[ev.kind] + ": " + ev.title + ", " + fmtDay(seg.realS) + ", " + range +
      (ev.conflict ? ", schedule conflict with a work shift" : "") + (ev.example ? ", example" : ""));
    b.title = ev.title + " · " + range + (ev.conflict ? " · Schedule conflict" : "");
    return b;
  }

  function deadlineChip(t, dayIndex) {
    var overdue = isOverdue(t);
    var b = button("deadline-chip kind-deadline" + (t.completed ? " is-done" : "") + (overdue ? " is-overdue" : "") + (t.example ? " is-example" : ""), null,
      function () { openDetails({ type: "task", item: t }, b); }, "due-" + t.id);
    b.setAttribute("data-day", String(dayIndex));
    var when = taskDate(t.due_at);
    append(b, el("span", "event-time", (overdue ? "Overdue · " : "Due ") + (t.due_at.length === 10 ? "Time unspecified" : fmtTime(when))), el("span", "event-title", t.title));
    b.setAttribute("aria-label", "Deadline: " + t.title + ", " + t.category + ", due " + fmtDue(t.due_at) +
      (t.completed ? ", completed" : overdue ? ", overdue" : "") + (t.example ? ", example" : ""));
    return b;
  }

  // Arrow keys move between items: up/down within a day, left/right across days.
  $("calendar").addEventListener("keydown", function (e) {
    var t = e.target;
    if (!t.hasAttribute || !t.hasAttribute("data-day")) return;
    var day = +t.getAttribute("data-day");
    var inDay = function (d) { return Array.prototype.slice.call($("calendar").querySelectorAll('[data-day="' + d + '"]')); };
    var list = inDay(day), idx = list.indexOf(t), next = null;
    if (e.key === "ArrowDown") next = list[idx + 1];
    else if (e.key === "ArrowUp") next = list[idx - 1];
    else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      var step = e.key === "ArrowRight" ? 1 : -1;
      for (var d = day + step; d >= 0 && d < 7 && !next; d += step) next = inDay(d)[0];
    } else return;
    e.preventDefault();
    if (next) next.focus();
  });

  // ---------- phone day picker + agenda ----------
  function renderDayPicker() {
    var picker = $("day-picker");
    picker.innerHTML = "";
    var today = currentDate();
    var days = weekItems(weekStart);
    days.forEach(function (d) {
      var count = d.segs.length + d.due.length;
      var b = button("day-chip" + (sameDay(d.date, today) ? " is-today" : ""), null, function () {
        selectedDay = d.date; render(true);
      }, "day-" + dateInput(d.date));
      b.setAttribute("aria-pressed", String(sameDay(d.date, selectedDay)));
      b.setAttribute("aria-label", d.date.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }) +
        (count ? ", " + count + " item" + (count > 1 ? "s" : "") : ", nothing planned") + (sameDay(d.date, today) ? ", today" : ""));
      append(b, el("span", "cal-dow", d.date.toLocaleDateString(undefined, { weekday: "narrow" })),
        el("span", "cal-date", String(d.date.getDate())), count ? el("span", "dot") : null);
      picker.appendChild(b);
    });
  }

  function renderAgenda(container, day) {
    container.innerHTML = "";
    var ds = startOfDay(day), d = weekItems(startOfWeek(ds))[(ds.getDay() + 6) % 7];
    container.appendChild(el("h2", "agenda-section", day.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })));
    if (!d.due.length && !d.segs.length) {
      container.appendChild(el("p", "agenda-empty", "Nothing planned for this day."));
      return;
    }
    var items = d.due.map(function (t) { return { at: taskDate(t.due_at), t: t }; })
      .concat(d.segs.map(function (seg) { return { at: seg.realS, seg: seg }; }))
      .sort(function (a, b) { return a.at - b.at; });
    items.forEach(function (it) { if (it.t) agendaDeadline(container, it.t); else agendaEvent(container, it.seg); });
  }
  function agendaDeadline(container, t) {
      var overdue = isOverdue(t);
      var b = button("agenda-item kind-deadline" + (t.example ? " is-example" : ""), null, function () { openDetails({ type: "task", item: t }, b); }, container.id + "-due-" + t.id);
      append(b, el("span", "agenda-time", (t.due_at.length === 10 ? "Time unspecified" : fmtTime(taskDate(t.due_at)))),
        append(el("span", "agenda-main"), el("span", "event-type", overdue ? "Overdue" : t.completed ? "Done" : "Deadline · " + t.category),
          el("span", "event-title", t.title), exampleTag(t)));
      container.appendChild(b);
  }
  function agendaEvent(container, seg) {
      var ev = seg.ev;
      var b = button("agenda-item kind-" + ev.kind + (ev.conflict ? " has-conflict" : "") + (ev.example ? " is-example" : ""), null,
        function () { openDetails({ type: "event", item: ev }, b); }, container.id + "-ev-" + ev.id);
      append(b, el("span", "agenda-time", fmtTime(seg.realS)),
        append(el("span", "agenda-main"), el("span", "event-type", (ev.conflict ? "Schedule conflict" : KIND_LABEL[ev.kind]) + " · until " + fmtTime(seg.realE)),
          el("span", "event-title", ev.title), exampleTag(ev)));
      container.appendChild(b);
  }

  // ---------- needs planning ----------
  function renderNeeds(list) {
    list.innerHTML = "";
    var needs = needsPlanning();
    if (!availability.length && needs.some(function (t) { return !t.example; })) {
      var hint = el("li", "needs-hint");
      append(hint, el("span", "", "Set the hours you can study each week so Find time can suggest sessions."),
        button("btn btn-primary btn-small", "Set study hours", function () { openHours(null); }, list.id + "-hours"));
      list.appendChild(hint);
    }
    conflictedSessions().filter(function (ev) { return !ev.task_id || !taskById(ev.task_id); }).forEach(function (ev) {
      var li = el("li", "need has-conflict");
      append(li, el("span", "conflict-tag", "Schedule conflict"),
        el("p", "need-title-text", ev.title),
        el("p", "need-due", fmtDay(new Date(ev.start_at)) + " · " + fmtRange(new Date(ev.start_at), new Date(ev.end_at))),
        append(el("div", "task-actions"), button("btn btn-primary btn-small", "Resolve conflict", function () { resolveConflict(ev); }, list.id + "-resolve-" + ev.id)));
      list.appendChild(li);
    });
    if (!needs.length && !list.querySelector(".has-conflict")) {
      list.appendChild(el("li", "need-empty", allTasks().length
        ? "Everything with an estimate is scheduled. Add an estimate to a task to plan study time."
        : "Add an assignment with estimated effort to start planning."));
      return;
    }
    needs.forEach(function (t) {
      var li = el("li", "need");
      var title = button("need-title", t.title, function () { openDetails({ type: "task", item: t }, title); }, list.id + "-title-" + t.id);
      append(title, exampleTag(t));
      var soon = taskDate(t.due_at) - nowMs() < 2 * DAY_MS;
      var due = el("p", "need-due" + (soon ? " is-soon" : ""), "Due " + fmtDue(t.due_at));
      var clashes = conflictedSessions(t.id);
      if (clashes.length) { li.classList.add("has-conflict"); li.appendChild(el("span", "conflict-tag", "Schedule conflict")); }
      li.appendChild(title); li.appendChild(due);
      clashes.forEach(function (ev) {
        var s = new Date(ev.start_at), e = new Date(ev.end_at);
        li.appendChild(el("p", "need-conflict", "A shift overlaps study on " + fmtDay(s) + ", " + fmtRange(s, e) + "."));
      });
      if (t.estimate_minutes) {
        var left = remainingMinutes(t), done = t.estimate_minutes - left;
        var effort = el("p", "need-effort");
        var strong = el("strong", "", fmtDuration(left) + " left to schedule");
        append(effort, strong, el("span", "", fmtDuration(done) + " of " + fmtDuration(t.estimate_minutes)));
        var bar = el("div", "progress"); bar.setAttribute("aria-hidden", "true");
        var fill = el("span"); fill.style.width = Math.min(100, done / t.estimate_minutes * 100) + "%";
        bar.appendChild(fill);
        append(li, effort, bar);
      } else {
        li.appendChild(el("p", "need-effort", "Effort not estimated yet"));
      }
      var actions = el("div", "task-actions");
      clashes.forEach(function (ev, i) {
        actions.appendChild(button("btn btn-primary btn-small", clashes.length > 1 ? "Resolve conflict " + (i + 1) : "Resolve conflict",
          function () { resolveConflict(ev); }, list.id + "-resolve-" + ev.id));
      });
      if (!clashes.length) actions.appendChild(button("btn btn-primary btn-small find-btn", "Find time", function () { findTime(t); }, list.id + "-find-" + t.id));
      if (!t.estimate_minutes && !t.example) actions.appendChild(button("btn btn-ghost btn-small", "Add estimate", function () { openTaskForm(t); }));
      li.appendChild(actions);
      list.appendChild(li);
    });
  }

  // ---------- Find study time (planned by the Flask server) ----------
  var plan = { task: null, data: null, requestId: null, saving: false };
  function newRequestId() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "req-" + Date.now() + "-" + Math.random().toString(36).slice(2, 10);
  }
  function fmtClock(d) {
    return d.getMinutes() ? fmtTime(d) : d.toLocaleTimeString(undefined, { hour: "numeric" });
  }
  function duePhrase(iso) {
    if (iso.length === 10) return fmtDue(iso);
    var d = new Date(iso);
    return d.toLocaleDateString(undefined, { weekday: "long" }) + ", " +
      d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + " at " + fmtClock(d);
  }
  function mins(n) { return n + " minute" + (n === 1 ? "" : "s"); }

  function findTime(task) {
    if (!task) return openEventForm({ kind: "study" }); // nothing to plan: add a session by hand
    if (!$("details-dialog").open) rememberFocus();
    $("details-dialog").close();
    plan.task = task; plan.data = null;
    $("plan-pill").textContent = "Find study time";
    $("plan-title").textContent = task.title;
    $("plan-due").textContent = "Due " + duePhrase(task.due_at);
    showFormError("plan-error", "");
    if (!$("plan-dialog").open) $("plan-dialog").showModal();
    if (task.example) {
      setPlanBody([el("p", "plan-summary", "Examples can’t be planned or saved."),
        el("p", "plan-sub", "Turn off the example week and add your own assignment to find study time.")]);
      setPlanActions([button("btn btn-primary", "Close", closePlan)]);
      return;
    }
    requestPlan();
  }

  function requestPlan() {
    setPlanBody([el("p", "plan-sub", "Looking for free study time…")]);
    setPlanActions([]);
    showFormError("plan-error", "");
    return api("POST", "/api/tasks/" + plan.task.id + "/study-plan", { timezone: TIMEZONE })
      .then(function (data) { plan.data = data; plan.requestId = newRequestId(); renderPlan(data); })
      .catch(function (err) {
        showFormError("plan-error", err.message);
        setPlanActions([button("btn btn-ghost", "Close", closePlan), button("btn btn-primary", "Try again", requestPlan)]);
      });
  }

  function setPlanBody(nodes) { var b = $("plan-body"); b.innerHTML = ""; nodes.forEach(function (n) { if (n) b.appendChild(n); }); }
  function setPlanActions(nodes) { var b = $("plan-actions"); b.innerHTML = ""; nodes.forEach(function (n) { if (n) b.appendChild(n); }); }
  function closePlan() { $("plan-dialog").close(); }
  function editHoursButton(label) {
    return button("btn btn-outline", label || "Edit study hours", function () { openHours(requestPlan); }, "plan-hours");
  }

  function renderPlan(d) {
    if (d.status === "needs_deadline") {
      setPlanBody([el("p", "plan-summary", "What time is this assignment due?"), el("p", "plan-sub", "The date is saved with time unspecified. Choose an exact time before finding study slots.")]);
      var lab = el("label", "", "Exact deadline");
      var input = el("input"); input.type = "datetime-local"; input.id = "plan-deadline";
      input.value = plan.task.due_at + "T"; lab.appendChild(input); $("plan-body").appendChild(lab);
      var save = button("btn btn-primary", "Save deadline and find time", function () {
        var due = localToUtc(input.value);
        if (!due || due === "invalid") return showFormError("plan-error", "Choose a date and time.");
        save.disabled = true;
        api("PATCH", "/api/tasks/" + plan.task.id, { due_at: due }).then(function (t) {
          plan.task = t; return loadAll(true);
        }).then(requestPlan).catch(function (err) { save.disabled = false; showFormError("plan-error", err.message); });
      });
      setPlanActions([button("btn btn-ghost", "Cancel", closePlan), save]); return;
    }
    if (d.status === "needs_estimate") {
      var wrap = el("div", "plan-estimate");
      var lab = el("label", "", "Estimated effort (minutes)");
      var input = document.createElement("input");
      input.type = "number"; input.id = "plan-estimate"; input.min = "15"; input.max = "6000"; input.step = "15";
      input.placeholder = "e.g. 120";
      lab.appendChild(input); wrap.appendChild(lab);
      setPlanBody([el("p", "plan-summary", "How long will this take?"),
        el("p", "plan-sub", "This assignment has no estimate yet. Enter one so Find time knows how much study time to plan."), wrap]);
      var save = button("btn btn-primary", "Save estimate and find time", function () {
        var v = parseInt(input.value, 10);
        if (!(v >= 15 && v <= 6000)) return showFormError("plan-error", "Enter an estimate between 15 and 6000 minutes.");
        save.disabled = true;
        api("PATCH", "/api/tasks/" + plan.task.id, { estimate_minutes: v })
          .then(function (t) { plan.task = t; return loadAll(true); })
          .then(requestPlan)
          .catch(function (err) { save.disabled = false; showFormError("plan-error", err.message); });
      });
      save.id = "plan-estimate-save";
      setPlanActions([button("btn btn-ghost", "Cancel", closePlan), save]);
      input.focus();
      return;
    }
    if (d.status === "needs_availability") {
      setPlanBody([el("p", "plan-summary", "Set your study hours first."),
        el("p", "plan-sub", "Find time only suggests sessions during the hours you say you can study each week. Choose them once and you can change them any time.")]);
      var set = button("btn btn-primary", "Set study hours", function () { openHours(requestPlan); }, "plan-hours");
      set.id = "plan-set-hours";
      setPlanActions([button("btn btn-ghost", "Cancel", closePlan), set]);
      return;
    }
    if (d.status === "completed" || d.status === "past_due") {
      setPlanBody([el("p", "plan-summary", d.status === "completed" ? "This assignment is already complete." : "The deadline has passed."),
        el("p", "plan-sub", d.status === "completed" ? "Reopen it to plan more study time." : "Change the due date to plan study time.")]);
      setPlanActions([button("btn btn-primary", "Close", closePlan)]);
      return;
    }
    var due = duePhrase(d.deadline);
    var already = d.counted_minutes ? mins(d.counted_minutes) + " already scheduled of your " + mins(d.estimate_minutes) + " estimate." : "Estimate: " + mins(d.estimate_minutes) + ".";
    if (d.needed_minutes === 0) {
      setPlanBody([el("p", "plan-summary", "This assignment is fully scheduled."), el("p", "plan-sub", already)]);
      setPlanActions([button("btn btn-primary", "Close", closePlan)]);
      return;
    }
    if (!d.sessions.length) {
      setPlanBody([el("p", "plan-summary is-short", "No study time fits before " + due + "."),
        el("p", "plan-sub", "You need " + mins(d.needed_minutes) + ". " + already + " Add more study hours, or move a shift or session, then try again.")]);
      setPlanActions([button("btn btn-ghost", "Close", closePlan), editHoursButton()]);
      return;
    }
    var summary = d.shortfall_minutes
      ? d.planned_minutes + " of " + d.needed_minutes + " minutes fit before " + due + ". You still need " + mins(d.shortfall_minutes) + "."
      : "All " + d.needed_minutes + " minutes fit before " + due + ".";
    var table = el("table", "plan-table");
    var head = el("tr");
    ["Date", "Start", "End", "Length"].forEach(function (h) { var th = el("th", "", h); th.scope = "col"; head.appendChild(th); });
    append(table, append(el("thead"), head));
    var tbody = el("tbody");
    d.sessions.forEach(function (sess) {
      var s = new Date(sess.start_at), e = new Date(sess.end_at);
      append(tbody, append(el("tr"), el("td", "", fmtDay(s)), el("td", "", fmtTime(s)), el("td", "", fmtTime(e)), el("td", "", mins(sess.minutes))));
    });
    table.appendChild(tbody);
    setPlanBody([el("p", "plan-summary" + (d.shortfall_minutes ? " is-short" : ""), summary),
      el("p", "plan-sub", already + " Sessions are up to 60 minutes, in your study hours, around shifts and other sessions."), table]);
    var confirmBtn = button("btn btn-primary", "Add sessions to calendar", confirmPlan, "plan-confirm");
    confirmBtn.id = "plan-confirm";
    setPlanActions([button("btn btn-ghost", "Cancel", closePlan), editHoursButton(), confirmBtn]);
  }

  function confirmPlan() {
    if (plan.saving || !plan.data) return; // ignore double clicks
    plan.saving = true;
    var btn = $("plan-confirm");
    if (btn) { btn.disabled = true; btn.textContent = "Adding…"; }
    showFormError("plan-error", "");
    var sessions = plan.data.sessions.map(function (s) { return { start_at: s.start_at, end_at: s.end_at }; });
    api("POST", "/api/tasks/" + plan.task.id + "/study-plan/confirm",
      { timezone: TIMEZONE, request_id: plan.requestId, sessions: sessions })
      .then(function (res) {
        closePlan();
        var first = new Date(res.created[0].start_at);
        weekStart = startOfWeek(first); selectedDay = startOfDay(first);
        if (view !== "week") setView("week");
        return loadAll(true);
      })
      .catch(function (err) {
        showFormError("plan-error", err.message);
        if (err.status === 409) {
          var refresh = button("btn btn-primary", "Refresh suggestion", function () { loadAll(true).then(requestPlan); });
          refresh.id = "plan-refresh";
          setPlanActions([button("btn btn-ghost", "Cancel", closePlan), refresh]);
        } else if (btn) { btn.disabled = false; btn.textContent = "Add sessions to calendar"; }
      })
      .finally(function () { plan.saving = false; });
  }
  $("plan-close").addEventListener("click", closePlan);

  // ---------- weekly study hours ----------
  var DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  var hoursAfterSave = null;
  function minToTime(m) { m = m % 1440; return pad(Math.floor(m / 60)) + ":" + pad(m % 60); }
  function timeToMin(v, isEnd) {
    if (!v) return null;
    var parts = v.split(":"), m = (+parts[0]) * 60 + (+parts[1]);
    return isEnd && m === 0 ? 1440 : m; // an end of 00:00 means midnight
  }
  function openHours(after) {
    hoursAfterSave = after || null;
    if (!$("plan-dialog").open && !$("details-dialog").open) rememberFocus();
    var grid = $("hours-grid");
    grid.innerHTML = "";
    append(grid, el("span", "hours-head", "Day"), el("span", "hours-head", "From"), el("span", "hours-head", "To"));
    DAY_NAMES.forEach(function (name, wd) {
      var slot = availability.filter(function (a) { return a.weekday === wd; })[0];
      var lab = el("label", "hours-day");
      var on = document.createElement("input"); on.type = "checkbox"; on.id = "hours-on-" + wd; on.checked = !!slot;
      lab.appendChild(on); lab.appendChild(document.createTextNode(name));
      var from = document.createElement("input"); from.type = "time"; from.step = "900"; from.id = "hours-from-" + wd;
      var to = document.createElement("input"); to.type = "time"; to.step = "900"; to.id = "hours-to-" + wd;
      from.value = slot ? minToTime(slot.start_minute) : "18:00";
      to.value = slot ? minToTime(slot.end_minute) : "21:00";
      from.setAttribute("aria-label", name + " from"); to.setAttribute("aria-label", name + " to");
      function sync() { from.disabled = to.disabled = !on.checked; }
      on.addEventListener("change", sync); sync();
      append(grid, lab, from, to);
    });
    if (availability.length > DAY_NAMES.length || availability.some(function (a, i, all) {
      return all.some(function (b, j) { return j < i && b.weekday === a.weekday; });
    })) {
      grid.appendChild(el("p", "field-hint", "Saving replaces extra windows with one window per day."));
    }
    showFormError("hours-error", "");
    $("hours-dialog").showModal();
    $("hours-on-0").focus();
  }
  $("hours-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var ranges = [];
    for (var wd = 0; wd < 7; wd++) {
      if (!$("hours-on-" + wd).checked) continue;
      var sm = timeToMin($("hours-from-" + wd).value, false), em = timeToMin($("hours-to-" + wd).value, true);
      if (sm === null || em === null) return showFormError("hours-error", "Enter both times for " + DAY_NAMES[wd] + ".");
      if (em <= sm) return showFormError("hours-error", DAY_NAMES[wd] + ": the end time must be after the start time.");
      ranges.push({ weekday: wd, start_minute: sm, end_minute: em });
    }
    $("hours-save").disabled = true;
    api("PUT", "/api/availability", { ranges: ranges })
      .then(function (rows) {
        availability = rows;
        $("hours-dialog").close();
        render(true);
        var after = hoursAfterSave; hoursAfterSave = null;
        if (after && $("plan-dialog").open) after();
      })
      .catch(function (err) { showFormError("hours-error", err.message); })
      .finally(function () { $("hours-save").disabled = false; });
  });
  $("hours-cancel").addEventListener("click", function () { $("hours-dialog").close(); });
  $("hours-btn").addEventListener("click", function () { openHours(null); });

  // ---------- overview (all values from SQLite via the API) ----------
  function renderOverview() {
    renderAgenda($("ov-today"), currentDate());
    var ws = startOfWeek(currentDate()), we = addDays(ws, 7), now = nowMs();
    var shiftMin = 0, studyMin = 0, clashMin = 0;
    allEvents().forEach(function (e) {
      var s = new Date(e.start_at), en = new Date(e.end_at);
      if (en <= ws || s >= we) return;
      var m = (Math.min(en, we) - Math.max(s, ws)) / 60000;
      if (e.kind === "shift") shiftMin += m; else if (e.conflict) clashMin += m; else studyMin += m;
    });
    var pending = allTasks().filter(function (t) { return !t.completed && !isOverdue(t); });
    var unslotted = pending.reduce(function (sum, t) { return sum + (remainingMinutes(t) || 0); }, 0);
    var unestimated = pending.filter(function (t) { return !t.estimate_minutes && t.category === "College"; }).length;
    function hours(m) { return (Math.round(m / 6) / 10).toLocaleString() + " h"; }
    var stats = $("ov-stats"); stats.innerHTML = "";
    [["Work this week", hours(shiftMin), "Shifts, Mon–Sun"],
     ["Study scheduled", hours(studyMin), clashMin ? hours(clashMin) + " more in conflict" : "This week, conflict-free"],
     ["Still needs a slot", mins(unslotted), unestimated ? unestimated + " assignment" + (unestimated > 1 ? "s" : "") + " without an estimate" : "Across pending estimates"]
    ].forEach(function (x) {
      stats.appendChild(append(el("div", "stat"), el("span", "stat-label", x[0]), el("strong", "stat-value", x[1]), el("span", "stat-note", x[2])));
    });

    var cl = $("ov-conflicts"); cl.innerHTML = "";
    var clashes = conflictedSessions();
    $("ov-conflicts-block").hidden = !clashes.length;
    clashes.forEach(function (ev) {
      var s = new Date(ev.start_at), e = new Date(ev.end_at);
      var b = button("mini-link", null, function () { openDetails({ type: "event", item: ev }, b); }, "ov-conflict-" + ev.id);
      append(b, el("span", "", ev.title), el("span", "", fmtDay(s) + " · " + fmtRange(s, e)));
      cl.appendChild(append(el("li"), b));
    });

    var list = $("ov-deadlines"); list.innerHTML = "";
    var upcoming = pending.sort(function (a, b) { return taskDate(a.due_at) - taskDate(b.due_at); }).slice(0, 3);
    if (!upcoming.length) list.appendChild(el("li", "need-empty", allTasks().length
      ? "No upcoming deadlines. Everything is complete or past due." : "No deadlines yet. Add an assignment or job task to see it here."));
    upcoming.forEach(function (t) {
      var b = button("mini-link", null, function () { openDetails({ type: "task", item: t }, b); }, "ov-due-" + t.id);
      append(b, append(el("span", ""), document.createTextNode(t.title), el("span", "mini-cat cat-" + t.category.toLowerCase(), t.category), exampleTag(t)),
        el("span", "", fmtDue(t.due_at)));
      list.appendChild(append(el("li"), b));
    });
    renderNeeds($("ov-needs"));
  }

  // ---------- Resolve a schedule conflict (replacement times computed by Flask) ----------
  var resolving = { ev: null, data: null, saving: false };
  function resolveConflict(ev) {
    if (!$("details-dialog").open) rememberFocus();
    $("details-dialog").close();
    resolving = { ev: ev, data: null, saving: false };
    $("plan-pill").textContent = "Resolve conflict";
    $("plan-title").textContent = ev.title;
    var linked = ev.task_id ? taskById(ev.task_id) : null;
    $("plan-due").textContent = linked ? "For " + linked.title + " · due " + duePhrase(linked.due_at) : "Not linked to an assignment";
    showFormError("plan-error", "");
    if (!$("plan-dialog").open) $("plan-dialog").showModal();
    requestReplacement();
  }
  function requestReplacement() {
    setPlanBody([el("p", "plan-sub", "Looking for replacement times…")]);
    setPlanActions([]);
    showFormError("plan-error", "");
    return api("POST", "/api/events/" + resolving.ev.id + "/resolve/preview", { timezone: TIMEZONE })
      .then(function (d) { resolving.data = d; renderReplacement(d); })
      .catch(function (err) {
        showFormError("plan-error", err.message);
        setPlanActions([button("btn btn-ghost", "Close", closePlan), button("btn btn-primary", "Try again", requestReplacement)]);
      });
  }
  function renderReplacement(d) {
    var ev = d.event, s = new Date(ev.start_at), e = new Date(ev.end_at);
    var original = append(el("div", "original-session"), el("span", "conflict-tag", "Original · Schedule conflict"),
      el("p", "", fmtDay(s) + " · " + fmtRange(s, e) + " (" + mins(d.minutes) + ")"),
      el("p", "plan-sub", "Overlaps " + overlappingShifts(ev).map(function (x) { return x.title; }).join(", ") + ". It stays on your calendar until you accept a replacement."));
    var close = button("btn btn-ghost", "Keep original for now", closePlan, "resolve-cancel");
    if (d.status === "no_conflict" || d.status === "not_study") {
      setPlanBody([el("p", "plan-summary", "This session no longer overlaps a shift.")]);
      setPlanActions([button("btn btn-primary", "Close", function () { closePlan(); loadAll(true); })]); return;
    }
    if (d.status === "task_completed" || d.status === "past_due") {
      setPlanBody([original, el("p", "plan-summary", d.status === "task_completed"
        ? "The assignment is already complete, so no replacement is needed. You can delete this session."
        : "The deadline has passed, so there is no time left to reschedule before it.")]);
      setPlanActions([close]); return;
    }
    if (d.status === "needs_deadline") {
      setPlanBody([original, el("p", "plan-summary", "Choose a precise deadline before finding a replacement.")]);
      setPlanActions([close, button("btn btn-primary", "Edit assignment", function () { closePlan(); openTaskForm(taskById(ev.task_id)); })]); return;
    }
    if (d.status === "needs_availability") {
      setPlanBody([original, el("p", "plan-summary", "Set your weekly study hours so replacement times can be found.")]);
      setPlanActions([close, button("btn btn-primary", "Set study hours", function () { openHours(requestReplacement); })]); return;
    }
    var until = d.task ? "before the deadline (" + duePhrase(d.deadline) + ")" : "in the next 7 days";
    if (!d.sessions.length) {
      setPlanBody([original, el("p", "plan-summary is-short", "No replacement time fits " + until + "."),
        el("p", "plan-sub", mins(d.minutes) + " still need a slot. Add study hours or move a shift, then try again.")]);
      setPlanActions([close, button("btn btn-outline", "Edit study hours", function () { openHours(requestReplacement); })]); return;
    }
    var table = el("table", "plan-table"), head = el("tr"), tbody = el("tbody");
    ["Date", "Start", "End", "Length"].forEach(function (h) { var th = el("th", "", h); th.scope = "col"; head.appendChild(th); });
    append(table, append(el("thead"), head));
    d.sessions.forEach(function (x) {
      var a = new Date(x.start_at), b = new Date(x.end_at);
      append(tbody, append(el("tr"), el("td", "", fmtDay(a)), el("td", "", fmtTime(a)), el("td", "", fmtTime(b)), el("td", "", mins(x.minutes))));
    });
    table.appendChild(tbody);
    var summary = d.shortfall_minutes
      ? d.planned_minutes + " of " + d.minutes + " minutes fit " + until + ". " + mins(d.shortfall_minutes) + " still need a slot."
      : "All " + d.minutes + " minutes fit " + until + ".";
    setPlanBody([original, el("p", "plan-summary" + (d.shortfall_minutes ? " is-short" : ""), summary),
      el("p", "plan-sub", "Replacement times avoid every shift, including the new one, and your other sessions."), table]);
    var accept = button("btn btn-primary", "Accept replacement", acceptReplacement, "resolve-accept");
    accept.id = "resolve-accept";
    setPlanActions([close, accept]);
  }
  function acceptReplacement() {
    if (resolving.saving) return;
    resolving.saving = true;
    $("resolve-accept").disabled = true;
    var sessions = resolving.data.sessions.map(function (x) { return { start_at: x.start_at, end_at: x.end_at }; });
    api("POST", "/api/events/" + resolving.ev.id + "/resolve", { timezone: TIMEZONE, sessions: sessions })
      .then(function (res) {
        closePlan();
        showNotice("Study session moved." + (res.shortfall_minutes ? " " + mins(res.shortfall_minutes) + " still need a slot." : ""));
        return loadAll(true);
      })
      .catch(function (err) {
        showFormError("plan-error", err.message);
        if (err.code === "stale" || err.code === "gone") {
          setPlanActions([button("btn btn-ghost", "Close", function () { closePlan(); loadAll(true); }),
            button("btn btn-primary", "Refresh", function () { loadAll(true).then(requestReplacement); })]);
        } else { $("resolve-accept").disabled = false; }
      })
      .finally(function () { resolving.saving = false; });
  }

  // ---------- tasks list ----------
  function renderTaskList() {
    var listEl = $("task-list");
    var cat = $("filter-category").value, status = $("filter-status").value;
    var all = allTasks();
    var visible = all.filter(function (t) {
      if (cat !== "All" && t.category !== cat) return false;
      if (status === "Pending") return !t.completed;
      if (status === "Completed") return t.completed;
      return true;
    }).sort(function (a, b) { return taskDate(a.due_at) - taskDate(b.due_at) || String(a.id).localeCompare(String(b.id)); });

    listEl.innerHTML = "";
    if (!visible.length) {
      var first = all.length === 0;
      var empty = el("li", "empty");
      empty.appendChild(el("p", "", first ? "Your planner is empty." : "No tasks match these filters."));
      var action = button("btn btn-primary", first ? "Add your first task" : "Clear filters", function () {
        if (first) return openTaskForm(null);
        $("filter-category").value = "All"; $("filter-status").value = "All"; render(true);
      });
      action.id = first ? "add-first-btn" : "clear-filters-btn";
      empty.appendChild(action);
      listEl.appendChild(empty);
      return;
    }
    visible.forEach(function (t) {
      var overdue = isOverdue(t);
      var li = el("li", "task cat-" + t.category.toLowerCase() + (overdue ? " overdue" : "") + (t.completed ? " done" : ""));
      var box = document.createElement("input");
      box.type = "checkbox"; box.checked = t.completed; box.disabled = !!t.example;
      box.setAttribute("data-focus-key", "chk-" + t.id);
      box.setAttribute("aria-label", (t.completed ? "Reopen " : "Mark complete: ") + t.title);
      box.addEventListener("change", function () { refreshAfter(api("PATCH", "/api/tasks/" + t.id, { completed: box.checked })); });

      var body = el("div", "task-body");
      body.appendChild(append(el("p", "task-title", t.title), exampleTag(t)));
      var due = el("p", "task-due", "Due " + fmtDue(t.due_at));
      if (overdue) due.appendChild(el("span", "overdue-tag", "Overdue"));
      body.appendChild(due);
      var meta = el("div", "task-meta");
      meta.appendChild(el("span", "tag", t.category));
      if (t.estimate_minutes) meta.appendChild(el("span", "", fmtDuration(t.scheduled_minutes || 0) + " of " + fmtDuration(t.estimate_minutes) + " planned"));
      if (t.reminder_at) meta.appendChild(el("span", "reminder", PlannerReminders.repeats(t) + " · Next: " + PlannerReminders.next(t)));
      body.appendChild(meta);

      var actions = el("div", "task-actions");
      actions.appendChild(button("btn btn-ghost btn-small", "Edit", function () { openTaskForm(t); }, "edit-" + t.id));
      if (t.reminder_at) actions.appendChild(button("btn btn-ghost btn-small", "Edit reminder", function () { openReminder(t); }));
      var del = button("btn btn-ghost btn-small btn-danger", "Delete", function () { deleteTask(t); }, "del-" + t.id);
      del.disabled = !!t.example;
      actions.appendChild(del);
      append(li, box, body, actions);
      listEl.appendChild(li);
    });
  }

  function deleteTask(t) {
    if (t.example) return;
    if (!confirm("Delete “" + t.title + "”?")) return;
    refreshAfter(api("DELETE", "/api/tasks/" + t.id));
  }
  function deleteEvent(ev) {
    if (ev.example) return;
    if (!confirm("Delete “" + ev.title + "”?")) return;
    refreshAfter(api("DELETE", "/api/events/" + ev.id));
  }

  // ---------- dialogs ----------
  function rememberFocus(origin) {
    var src = origin || document.activeElement;
    returnFocusKey = src && src.getAttribute ? src.getAttribute("data-focus-key") : null;
  }
  function restoreFocus() {
    if (!returnFocusKey) return;
    var t = document.querySelector('[data-focus-key="' + returnFocusKey + '"]');
    if (t) t.focus();
    returnFocusKey = null;
  }
  ["task-dialog", "event-dialog", "details-dialog", "plan-dialog", "hours-dialog", "demo-dialog", "voice-dialog", "reminder-dialog"].forEach(function (id) {
    var d = $(id);
    d.addEventListener("close", function () { if (!document.querySelector("dialog[open]")) setTimeout(restoreFocus, 0); });
    d.addEventListener("click", function (e) { if (e.target === d) d.close(); }); // click on backdrop
  });

  // Task form
  function defaultDue() { var d = addDays(currentDate(), 1); d.setHours(17, 0, 0, 0); return dtInput(d.toISOString()); }
  function showFormError(id, msg) { var e = $(id); e.textContent = msg || ""; e.hidden = !msg; }

  function openTaskForm(task) {
    if (!$("details-dialog").open) rememberFocus();
    $("details-dialog").close();
    editingTaskId = task ? task.id : null;
    var ro = !!(task && task.example);
    $("form-title").textContent = task ? (ro ? "Example task" : "Edit task") : "Add task";
    $("save-btn").textContent = task ? "Save changes" : "Add task";
    $("save-btn").disabled = ro;
    $("task-example-note").hidden = !ro;
    $("f-title").value = task ? task.title : "";
    $("f-category").value = task ? task.category : "College";
    $("f-estimate").value = task && task.estimate_minutes ? String(task.estimate_minutes) : "";
    $("f-date-only").checked = !!(task && task.due_at.length === 10);
    $("f-due").type = $("f-date-only").checked ? "date" : "datetime-local";
    $("f-due").value = task ? (task.due_at.length === 10 ? task.due_at : dtInput(task.due_at)) : defaultDue();
    taskReminderSettings.fill(task);
    showFormError("form-error", "");
    $("task-dialog").showModal();
    $("f-title").focus();
  }

  $("task-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var title = $("f-title").value.trim();
    var due = $("f-date-only").checked ? $("f-due").value : localToUtc($("f-due").value);
    var reminderSettings = taskReminderSettings.read();
    var reminder = reminderSettings.reminder_at;
    var estRaw = $("f-estimate").value.trim();
    var estimate = estRaw === "" ? null : Math.round(Number(estRaw));
    if (!title) return showFormError("form-error", "Please enter a title.");
    if (!due || due === "invalid") return showFormError("form-error", "Please enter a valid due date and time.");
    if (reminder === "invalid") return showFormError("form-error", "Please enter a valid reminder time.");
    if (reminder && due.length > 10 && new Date(reminder) > new Date(due)) return showFormError("form-error", "Reminder must be at or before the due time.");
    if (estimate !== null && (isNaN(estimate) || estimate < 15 || estimate > 6000))
      return showFormError("form-error", "Estimated effort must be between 15 and 6000 minutes.");
    var payload = { title: title, category: $("f-category").value, due_at: due, due_timezone: TIMEZONE,
      estimate_minutes: estimate };
    Object.assign(payload, reminderSettings);
    var req = editingTaskId === null ? api("POST", "/api/tasks", payload) : api("PATCH", "/api/tasks/" + editingTaskId, payload);
    $("save-btn").disabled = true;
    req.then(function () { $("task-dialog").close(); return loadAll(true); })
      .catch(function (err) { showFormError("form-error", err.message); })
      .finally(function () { $("save-btn").disabled = false; });
  });
  $("f-date-only").addEventListener("change", function () {
    var value = $("f-due").value;
    $("f-due").type = this.checked ? "date" : "datetime-local";
    $("f-due").value = this.checked ? value.slice(0, 10) : "";
  });
  var taskReminderSettings = new PlannerReminders.Settings("f", $("f-reminder-settings"), function () {
    return { due_at: $("f-date-only").checked ? $("f-due").value : localToUtc($("f-due").value), due_timezone: TIMEZONE };
  });
  $("f-due").addEventListener("input", function () { taskReminderSettings.schedule(); });
  $("f-date-only").addEventListener("change", function () { taskReminderSettings.schedule(); });
  var reminderTask = null;
  var reminderSettings = new PlannerReminders.Settings("r", $("r-reminder-settings"), function () {
    return { due_at: reminderTask ? reminderTask.due_at : null, due_timezone: reminderTask ? reminderTask.due_timezone : TIMEZONE };
  });
  function openReminder(task) {
    rememberFocus(); $("details-dialog").close(); reminderTask = task;
    $("reminder-task-title").textContent = task.title + " · Due " + fmtDue(task.due_at);
    showFormError("reminder-edit-error", ""); reminderSettings.fill(task);
    $("reminder-dialog").showModal();
  }
  function turnOffReminder(task) {
    return refreshAfter(api("PATCH", "/api/tasks/" + task.id, { reminder_at: null, reminder_repeat: "none", reminder_interval_minutes: null, reminder_weekdays: [] }));
  }
  $("reminder-edit-cancel").addEventListener("click", function () { $("reminder-dialog").close(); });
  $("reminder-off").addEventListener("click", function () {
    $("reminder-off").disabled = true;
    api("PATCH", "/api/tasks/" + reminderTask.id, { reminder_at: null, reminder_repeat: "none", reminder_interval_minutes: null, reminder_weekdays: [] })
      .then(function () { $("reminder-dialog").close(); return loadAll(true); })
      .catch(function (err) { showFormError("reminder-edit-error", err.message); })
      .finally(function () { $("reminder-off").disabled = false; });
  });
  $("reminder-form").addEventListener("submit", function (e) {
    e.preventDefault(); if (!reminderTask || $("reminder-edit-save").disabled) return;
    var settings = reminderSettings.read();
    if (!settings.reminder_at) return showFormError("reminder-edit-error", "Choose the first reminder time, or turn off reminders.");
    $("reminder-edit-save").disabled = true;
    api("PATCH", "/api/tasks/" + reminderTask.id, settings).then(function () { $("reminder-dialog").close(); return loadAll(true); })
      .catch(function (err) { showFormError("reminder-edit-error", err.message); })
      .finally(function () { $("reminder-edit-save").disabled = false; });
  });
  $("cancel-btn").addEventListener("click", function () { $("task-dialog").close(); });

  // Event form
  function fillTaskOptions(selectedId, includeExamples) {
    var sel = $("e-task");
    sel.innerHTML = "";
    var none = el("option", "", "No assignment"); none.value = ""; sel.appendChild(none);
    var pool = (includeExamples ? allTasks() : tasks).filter(function (t) { return !t.completed || t.id === selectedId; })
      .sort(function (a, b) { return taskDate(a.due_at) - taskDate(b.due_at); });
    pool.forEach(function (t) {
      var o = el("option", "", t.title + " (due " + fmtDay(taskDate(t.due_at)) + ")");
      o.value = String(t.id);
      if (t.id === selectedId) o.selected = true;
      sel.appendChild(o);
    });
  }
  function syncEventKind() {
    var study = $("e-kind").value === "study";
    $("e-task-field").hidden = !study;
    $("e-title").placeholder = study ? "e.g. Review SQL joins" : "e.g. Meeting with clients";
  }
  function syncOvernight() {
    var s = $("e-start").value, e = $("e-end").value;
    $("e-overnight").hidden = !(s && e && e <= s);
  }
  function defaultEventDay() {
    var today = startOfDay(currentDate());
    if (window.matchMedia("(max-width: 760px)").matches && view === "week") return selectedDay;
    return today >= weekStart && today < addDays(weekStart, 7) ? today : weekStart;
  }

  function openEventForm(opts) {
    if (!$("details-dialog").open) rememberFocus();
    $("details-dialog").close();
    var ev = opts.event || null;
    editingEventId = ev ? ev.id : null;
    var ro = !!(opts.readOnly || (ev && ev.example));
    var kind = ev ? ev.kind : opts.kind;
    var start = ev ? new Date(ev.start_at) : opts.start;
    var end = ev ? new Date(ev.end_at) : opts.end;
    if (!start) {
      start = defaultEventDay(); start = new Date(start);
      if (kind === "shift") start.setHours(16, 0, 0, 0); else start.setHours(19, 0, 0, 0);
      end = new Date(start.getTime() + (kind === "shift" ? 300 : 90) * 60000);
    }
    $("event-form-title").textContent = ro ? "Example " + KIND_LABEL[kind].toLowerCase()
      : (ev ? "Edit " : "Add ") + KIND_LABEL[kind].toLowerCase();
    $("e-kind").value = kind;
    $("e-title").value = ev ? ev.title : (opts.title || "");
    $("e-date").value = dateInput(start);
    $("e-start").value = timeInput(start);
    $("e-end").value = timeInput(end);
    var taskId = ev ? ev.task_id : (opts.taskId === undefined ? null : opts.taskId);
    fillTaskOptions(taskId, ro);
    var note = ro ? "This is an example. It can’t be saved." + (opts.note ? " " + opts.note : "") : (opts.note || "");
    $("event-note").textContent = note; $("event-note").hidden = !note;
    $("event-save").textContent = ev ? "Save changes" : "Save";
    $("event-save").disabled = ro;
    showFormError("event-error", "");
    syncEventKind(); syncOvernight();
    $("event-dialog").showModal();
    $("e-title").focus();
  }

  $("e-kind").addEventListener("change", syncEventKind);
  $("e-start").addEventListener("input", syncOvernight);
  $("e-end").addEventListener("input", syncOvernight);
  $("e-task").addEventListener("change", function () {
    var t = taskById(isNaN(+$("e-task").value) ? $("e-task").value : +$("e-task").value);
    if (t && !$("e-title").value.trim()) $("e-title").value = "Study: " + t.title;
  });
  $("event-cancel").addEventListener("click", function () { $("event-dialog").close(); });

  $("event-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var kind = $("e-kind").value, title = $("e-title").value.trim();
    var date = $("e-date").value, st = $("e-start").value, en = $("e-end").value;
    if (!title) return showFormError("event-error", "Please enter a title.");
    if (!date || !st || !en) return showFormError("event-error", "Please choose a date, start time, and end time.");
    var start = new Date(date + "T" + st), end = new Date(date + "T" + en);
    if (isNaN(start) || isNaN(end)) return showFormError("event-error", "Please enter valid times.");
    if (end <= start) end = addDays(end, 1); // overnight shift
    var taskVal = $("e-task").value;
    var payload = { kind: kind, title: title, start_at: start.toISOString(), end_at: end.toISOString(),
      task_id: kind === "study" && taskVal ? parseInt(taskVal, 10) : null };
    var req = editingEventId === null ? api("POST", "/api/events", payload) : api("PATCH", "/api/events/" + editingEventId, payload);
    $("event-save").disabled = true;
    req.then(function (saved) {
      $("event-dialog").close();
      var hit = (saved && saved.conflicts) || [];
      showNotice(hit.length ? "Shift saved. It overlaps " + hit.length + " study session" + (hit.length > 1 ? "s" : "") + " (" +
        hit.map(function (x) { return x.title; }).join(", ") + "), now marked Schedule conflict. Use Resolve conflict to pick a new time." : "");
      weekStart = startOfWeek(start); selectedDay = startOfDay(start);
      if (view !== "week" && view !== "overview") setView("week");
      return loadAll(true);
    }).catch(function (err) { showFormError("event-error", err.message); })
      .finally(function () { $("event-save").disabled = false; });
  });

  // Details
  function openDetails(target, origin) {
    rememberFocus(origin);
    var item = target.item, list = $("details-list"), actions = $("details-actions");
    list.innerHTML = ""; actions.innerHTML = "";
    var pill = $("details-type");
    function row(label, value) { list.appendChild(el("dt", "", label)); list.appendChild(el("dd", "", value)); }

    if (target.type === "event") {
      var s = new Date(item.start_at), e = new Date(item.end_at);
      pill.className = "type-pill kind-" + item.kind;
      pill.textContent = KIND_LABEL[item.kind] + (item.example ? " · Example" : "");
      $("details-title").textContent = item.title;
      row("When", fmtDay(s) + " · " + fmtRange(s, e) + (sameDay(s, e) ? "" : " (next day)"));
      row("Length", fmtDuration((e - s) / 60000));
      if (item.kind === "study") { var linked = item.task_id ? taskById(item.task_id) : null; row("For", linked ? linked.title : "No assignment"); }
      if (item.conflict) {
        row("Schedule conflict", "Overlaps " + overlappingShifts(item).map(function (sh) {
          return sh.title + " (" + fmtRange(new Date(sh.start_at), new Date(sh.end_at)) + ")"; }).join(", ") +
          ". This time doesn’t count toward the assignment until you resolve it.");
        if (!item.example) actions.appendChild(button("btn btn-primary", "Resolve conflict", function () { resolveConflict(item); }));
      }
      actions.appendChild(button("btn btn-primary", item.example ? "View" : "Edit", function () { openEventForm({ event: item }); }));
      var del = button("btn btn-ghost btn-danger", "Delete", function () { $("details-dialog").close(); deleteEvent(item); });
      del.disabled = !!item.example;
      actions.appendChild(del);
    } else {
      var overdue = isOverdue(item);
      pill.className = "type-pill kind-deadline";
      pill.textContent = "Deadline · " + item.category + (item.example ? " · Example" : "");
      $("details-title").textContent = item.title;
      row("Due", fmtDue(item.due_at));
      row("Status", item.completed ? "Completed" : overdue ? "Overdue" : "Pending");
      row("Effort", item.estimate_minutes
        ? fmtDuration(item.scheduled_minutes || 0) + " of " + fmtDuration(item.estimate_minutes) + " scheduled" +
          (item.completed ? "" : " (scheduling doesn’t mark it complete)")
        : "Not estimated");
      if (item.conflict_count) row("Schedule conflict", fmtDuration(item.conflict_minutes) + " of study overlaps a work shift.");
      if (item.reminder_at) {
        row("Repeats", PlannerReminders.repeats(item));
        row("Next reminder", PlannerReminders.next(item));
        row("Upcoming occurrences", (item.reminder_occurrences || []).map(function (iso) { return PlannerReminders.fmt(iso, item.due_timezone); }).join("; ") || "None remaining");
        actions.appendChild(button("btn btn-outline", "Edit reminder", function () { openReminder(item); }));
        actions.appendChild(button("btn btn-ghost", "Turn off reminders", function () { $("details-dialog").close(); turnOffReminder(item); }));
      }
      var toggle = button("btn btn-primary", item.completed ? "Reopen" : "Mark complete", function () {
        $("details-dialog").close();
        refreshAfter(api("PATCH", "/api/tasks/" + item.id, { completed: !item.completed }));
      });
      toggle.disabled = !!item.example;
      actions.appendChild(toggle);
      if (!item.completed && !isOverdue(item))
        actions.appendChild(button("btn btn-outline", "Find time", function () { findTime(item); }));
      actions.appendChild(button("btn btn-ghost", item.example ? "View" : "Edit", function () { openTaskForm(item); }));
      var delT = button("btn btn-ghost btn-danger", "Delete", function () { $("details-dialog").close(); deleteTask(item); });
      delT.disabled = !!item.example;
      actions.appendChild(delT);
    }
    $("details-dialog").showModal();
    $("details-close").focus();
  }
  $("details-close").addEventListener("click", function () { $("details-dialog").close(); });

  // ---------- Add menu ----------
  var menu = $("add-menu-list"), menuOrigin = null;
  function openMenu(origin) {
    menuOrigin = origin;
    menu.hidden = false;
    $("add-btn").setAttribute("aria-expanded", "true");
    menu.querySelector(".menu-item").focus();
  }
  function closeMenu(refocus) {
    if (menu.hidden) return;
    menu.hidden = true;
    $("add-btn").setAttribute("aria-expanded", "false");
    if (refocus && menuOrigin) menuOrigin.focus();
  }
  $("add-task-btn").addEventListener("click", function () { closeMenu(false); openTaskForm(null); });
  $("add-btn").addEventListener("click", function (e) { e.stopPropagation(); menu.hidden ? openMenu(e.currentTarget) : closeMenu(true); });
  $("mobile-add").addEventListener("click", function (e) { e.stopPropagation(); menu.hidden ? openMenu(e.currentTarget) : closeMenu(true); });
  menu.addEventListener("keydown", function (e) {
    var items = Array.prototype.slice.call(menu.querySelectorAll(".menu-item"));
    var i = items.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
    else if (e.key === "Home") { e.preventDefault(); items[0].focus(); }
    else if (e.key === "End") { e.preventDefault(); items[items.length - 1].focus(); }
    else if (e.key === "Escape") { e.preventDefault(); closeMenu(true); }
    else if (e.key === "Tab") closeMenu(false);
  });
  menu.addEventListener("click", function (e) {
    var item = e.target.closest(".menu-item");
    if (!item) return;
    var kind = item.getAttribute("data-add");
    var origin = menuOrigin;
    closeMenu(false);
    if (origin) origin.focus();
    if (kind === "task") openTaskForm(null); else openEventForm({ kind: kind });
  });
  document.addEventListener("click", function (e) { if (!menu.hidden && !e.target.closest("#add-menu")) closeMenu(false); });

  $("mobile-find").addEventListener("click", function () { findTime(needsPlanning()[0] || null); });

  // ---------- navigation ----------
  function setView(v) {
    view = ["week", "overview", "tasks"].indexOf(v) >= 0 ? v : "week";
    if (location.hash !== "#" + view) history.replaceState(null, "", "#" + view);
    render(true);
  }
  window.addEventListener("hashchange", function () { setView(location.hash.slice(1)); $("main").focus({ preventScroll: true }); });
  function shiftWeek(n) { weekStart = addDays(weekStart, 7 * n); selectedDay = addDays(selectedDay, 7 * n); render(true); }
  $("prev-week").addEventListener("click", function () { shiftWeek(-1); });
  $("next-week").addEventListener("click", function () { shiftWeek(1); });
  $("today-btn").addEventListener("click", function () { weekStart = startOfWeek(currentDate()); selectedDay = startOfDay(currentDate()); render(true); });
  $("filter-category").addEventListener("change", function () { render(true); });
  $("filter-status").addEventListener("change", function () { render(true); });
  $("examples-toggle").addEventListener("change", function (e) {
    examplesOn = e.target.checked;
    localStorage.setItem("ws-examples", examplesOn ? "1" : "0");
    examples = exampleData();
    render(true);
  });

  // ---------- classroom workspace ----------
  function syncWorkspace(workspace) {
    var changed = !workspaceReady || fixedClock !== (workspace.demo ? workspace.now : null);
    fixedClock = workspace.demo ? workspace.now : null;
    workspaceReady = true;
    if (fixedClock) examplesOn = false;
    if (changed) {
      weekStart = startOfWeek(currentDate()); selectedDay = startOfDay(currentDate());
      $("filter-category").value = "All"; $("filter-status").value = "All";
      showNotice("");
    }
  }
  if ($("demo-btn")) $("demo-btn").addEventListener("click", function () {
    rememberFocus();
    $("demo-week").value = dateInput(weekStart);
    showFormError("demo-error", "");
    $("demo-dialog").showModal();
  });
  $("demo-cancel").addEventListener("click", function () { $("demo-dialog").close(); });
  $("demo-form").addEventListener("submit", function (e) {
    e.preventDefault();
    if (!$("demo-week").value) return showFormError("demo-error", "Choose a demo week.");
    $("demo-load").disabled = true;
    api("POST", "/api/demo", { week_start: $("demo-week").value, timezone: TIMEZONE })
      .then(function (workspace) {
        workspaceReady = false; syncWorkspace(workspace);
        $("demo-dialog").close(); setView("week"); return loadAll(true);
      }).catch(function (err) { showFormError("demo-error", err.message); })
      .finally(function () { $("demo-load").disabled = false; });
  });
  $("demo-exit").addEventListener("click", function () {
    $("demo-exit").disabled = true;
    api("POST", "/api/demo/exit").then(function () { return loadAll(true); })
      .catch(function (err) { showPageError(err.message); })
      .finally(function () { $("demo-exit").disabled = false; });
  });

  window.plannerVoice = {
    reference: function () { return { timezone: TIMEZONE, reference_date: currentDate().toISOString() }; },
    api: api, requestId: newRequestId, dtInput: dtInput, localToUtc: localToUtc,
    refresh: function (task) { weekStart = startOfWeek(taskDate(task.due_at)); selectedDay = startOfDay(taskDate(task.due_at)); return loadAll(true); },
    findTime: findTime
  };

  // ---------- start + reminder checks ----------
  // Check on load, every 10 seconds while the tab is visible, and right away on tab return.
  var checking = false;
  function check() {
    if (checking) return;
    checking = true;
    loadAll(false).finally(function () { checking = false; });
  }
  view = (location.hash.slice(1) || "week");
  if (["week", "overview", "tasks"].indexOf(view) < 0) view = "week";
  render(true);
  check();
  setInterval(function () { if (document.visibilityState === "visible") check(); }, 10000);
  document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible") check(); });
})();
