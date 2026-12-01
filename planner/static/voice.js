// Browser speech recognition is optional. Confirmed text is parsed by Flask, never auto-saved.
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var bridge = window.plannerVoice;
  var Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  var recognition = null, draft = null, saved = null, requestId = null;
  var generation = 0, saving = false, parsing = false, transcript = "", captureBase = "";
  function error(message) { $("voice-error").textContent = message || ""; $("voice-error").hidden = !message; }
  function state(message, listening) {
    $("voice-state").textContent = message;
    $("voice-state").dataset.listening = String(!!listening);
    $("voice-start").disabled = !!listening || saving;
    $("voice-stop").disabled = !listening;
  }
  function stop(abort) {
    if (recognition) { if (abort) recognition.abort(); else recognition.stop(); }
    state("Ready — speak or type", false);
  }
  function close() { if (saving) return; stop(true); $("voice-dialog").close(); }
  $("speak-btn").addEventListener("click", function () {
    generation++; draft = null; saved = null; requestId = bridge.requestId(); saving = false; parsing = false; transcript = "";
    $("voice-form").reset(); voiceSettings.fill(null); error("");
    $("voice-review").hidden = true; $("voice-saved").hidden = true;
    $("voice-entry-label").hidden = false; $("voice-parse").hidden = false; $("voice-parse").disabled = false;
    $("voice-start").hidden = false; $("voice-stop").hidden = false; $("voice-cancel").hidden = false;
    $("voice-parse").textContent = "Review plan";
    $("voice-save").disabled = false;
    state(Recognition ? "Ready — speak or type" : "Speech recognition unavailable. Type your plan below.", false);
    $("voice-dialog").showModal(); $("voice-transcript").focus();
  });
  $("voice-start").addEventListener("click", function () {
    if (recognition) return;
    if (!Recognition) { state("Speech recognition unavailable. Type your plan below.", false); $("voice-transcript").focus(); return; }
    error("");
    captureBase = $("voice-transcript").value.trim();
    var run = generation;
    try {
      var rec = new Recognition(); recognition = rec;
      rec.lang = "en-US"; rec.interimResults = true; rec.continuous = true;
      rec.onstart = function () { if (run === generation && $("voice-dialog").open) state("Listening…", true); else rec.abort(); };
      rec.onresult = function (event) {
        if (run !== generation || !$("voice-dialog").open) return;
        var parts = [];
        for (var i = 0; i < event.results.length; i++) parts.push(event.results[i][0].transcript);
        $("voice-transcript").value = (captureBase + " " + parts.join(" ")).trim();
      };
      rec.onerror = function (event) {
        if (run !== generation) return;
        var message = event.error === "not-allowed" || event.error === "service-not-allowed"
          ? "Microphone permission denied. Type your plan below."
          : "Speech recognition stopped. Your text is kept; continue by typing.";
        state(message, false); recognition = null;
      };
      rec.onend = function () { if (recognition === rec) { recognition = null; state("Listening stopped — review or continue typing", false); } };
      state("Starting microphone…", true);
      rec.start();
    } catch (_err) { recognition = null; state("Speech recognition unavailable. Continue by typing.", false); }
  });
  $("voice-stop").addEventListener("click", function () { stop(false); });
  $("voice-cancel").addEventListener("click", close);
  $("voice-done").addEventListener("click", close);
  $("voice-dialog").addEventListener("cancel", function (event) { if (saving) event.preventDefault(); else stop(true); });
  $("voice-dialog").addEventListener("close", function () { generation++; stop(true); draft = null; transcript = ""; });

  function readDraft() {
    if (!draft) return null;
    return Object.assign({}, draft, voiceSettings.read(), {
      title: $("v-title").value.trim(), category: $("v-category").value,
      due_date: $("v-date").value, due_time: $("v-time").value || null,
      estimate_minutes: $("v-estimate").value ? Number($("v-estimate").value) : null,
      reminder_requested: $("v-wants").checked,
      reminder_repeat: $("v-wants").checked ? $("v-repeat").value : "none"
    });
  }
  function fullDate(value) {
    if (!value) return "Date needed";
    return new Date(value + "T12:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric" });
  }
  function fullTime(value) {
    return new Date(value).toLocaleString(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
  }
  function preview() {
    if (!draft) return;
    var d = readDraft();
    $("voice-time-label").hidden = !!d.due_time;
    $("v-interval-label").hidden = $("v-repeat").value !== "interval";
    var due = fullDate(d.due_date) + (d.due_time ? " at " + new Date(d.due_date + "T" + d.due_time).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : " · Time unspecified");
    var frequency = PlannerReminders.repeats(Object.assign({}, d, { due_timezone: bridge.reference().timezone }));
    $("voice-preview").textContent = "Deadline: " + due + ". " + (d.reminder_requested
      ? "In-app reminder: " + frequency + ". Next reminder: " + (d.reminder_at && d.reminder_at !== "invalid" ? fullTime(d.reminder_at) : "time needed") + "."
      : "No reminder.") + (d.estimate_minutes ? " Study estimate: " + d.estimate_minutes + " minutes." : "");
    var questions = [];
    if (!d.title) questions.push("What is the task title?");
    if (!d.due_date) questions.push("What date is it due?");
    if (d.date_choices && d.date_choices.length) questions.push("The weekday and date differ. Which date did you mean?");
    if (d.reminder_requested && !d.reminder_at) questions.push(d.reminder_repeat === "interval" ? "When should the first reminder be?" : "When should I remind you, and should it repeat?");
    if (d.reminder_repeat === "weekly" && !(d.reminder_weekdays || []).length) questions.push("Which weekdays should I remind you?");
    $("voice-question").textContent = questions.join(" "); $("voice-question").hidden = !questions.length;
    $("voice-save").disabled = saving || parsing || !!questions.length;
  }
  function showDraft(d) {
    draft = d; $("voice-review").hidden = false;
    $("voice-original").textContent = transcript;
    $("v-title").value = d.title || ""; $("v-category").value = d.category || "College";
    $("v-date").value = d.due_date || ""; $("v-time").value = d.due_time || "";
    $("v-estimate").value = d.estimate_minutes || "";
    $("v-wants").checked = !!d.reminder_requested;
    voiceSettings.fill(d);
    var choices = $("voice-date-choices"); choices.replaceChildren();
    (d.date_choices || []).forEach(function (value) {
      var b = document.createElement("button"); b.type = "button"; b.className = "btn btn-outline"; b.textContent = fullDate(value);
      b.addEventListener("click", function () { $("v-date").value = value; draft.date_choices = []; choices.replaceChildren(); preview(); });
      choices.appendChild(b);
    });
    $("voice-transcript").value = ""; $("voice-parse").textContent = "Apply follow-up";
    preview();
  }
  $("v-date").addEventListener("input", function () { if (draft) draft.date_choices = []; $("voice-date-choices").replaceChildren(); });
  var voiceSettings = new PlannerReminders.Settings("v", $("v-reminder-settings"), function () {
    return { due_at: $("v-time").value ? bridge.localToUtc($("v-date").value + "T" + $("v-time").value) : $("v-date").value,
      due_timezone: bridge.reference().timezone };
  });
  $("voice-review").addEventListener("input", function () { preview(); voiceSettings.schedule(); });
  $("voice-review").addEventListener("change", function () { preview(); voiceSettings.schedule(); });
  $("voice-parse").addEventListener("click", function () {
    if (parsing || saving) return;
    stop(false); error("");
    var text = $("voice-transcript").value.trim();
    if (!text) { error("Speak or type your plan first."); return; }
    var run = generation;
    var body = Object.assign({ transcript: text }, bridge.reference());
    if (draft) body.draft = readDraft();
    parsing = true; $("voice-parse").disabled = true; $("voice-save").disabled = true;
    bridge.api("POST", "/api/voice/draft", body).then(function (d) {
      if (run !== generation || !$("voice-dialog").open) return;
      transcript += (transcript ? "\n" : "") + text; showDraft(d);
    }).catch(function (err) { if (run === generation) error(err.message); })
      .finally(function () { if (run === generation) { parsing = false; $("voice-parse").disabled = false; preview(); } });
  });
  $("voice-form").addEventListener("submit", function (event) {
    event.preventDefault(); if (!draft || saving || parsing) return;
    var d = readDraft(); error("");
    if (!d.title || !d.due_date) return error("Enter a title and due date.");
    if (d.date_choices && d.date_choices.length) return error("Choose which date you meant.");
    if (d.reminder_requested && (!d.reminder_at || d.reminder_at === "invalid")) return error("Choose a reminder time.");
    if (!$("voice-form").checkValidity()) return error("Check the date, time, and study estimate fields.");
    var due = d.due_time ? bridge.localToUtc(d.due_date + "T" + d.due_time) : d.due_date;
    var body = { title: d.title, category: d.category, due_at: due, due_timezone: bridge.reference().timezone,
      reminder_at: d.reminder_requested ? d.reminder_at : null, reminder_repeat: d.reminder_repeat,
      reminder_interval_minutes: d.reminder_repeat === "interval" ? d.reminder_interval_minutes : null,
      reminder_weekdays: d.reminder_weekdays || [], estimate_minutes: d.estimate_minutes, request_id: requestId };
    saving = true; stop(true); $("voice-save").disabled = true; $("voice-cancel").disabled = true; $("voice-parse").disabled = true;
    bridge.api("POST", "/api/tasks", body).then(function (task) {
      saved = task;
      $("voice-review").hidden = true; $("voice-saved").hidden = false;
      $("voice-entry-label").hidden = true; $("voice-parse").hidden = true;
      $("voice-start").hidden = true; $("voice-stop").hidden = true; $("voice-cancel").hidden = true;
      return bridge.refresh(task);
    }).catch(function (err) { error(err.message); })
      .finally(function () { saving = false; $("voice-cancel").disabled = false; $("voice-parse").disabled = false; state(saved ? "Saved" : "Ready — speak or type", false); preview(); });
  });
  $("voice-find").addEventListener("click", function () { if (!saved) return; var task = saved; close(); bridge.findTime(task); });
})();