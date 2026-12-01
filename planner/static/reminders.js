// Shared settings and read-only server previews for voice, task, and reminder forms.
(function () {
  "use strict";
  var DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  var $ = function (id) { return document.getElementById(id); };
  function fmt(iso, tz) {
    return iso ? new Date(iso).toLocaleString(undefined, { timeZone: tz, weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "None remaining";
  }
  function repeats(t) {
    if (!t.reminder_at) return "Off";
    var clock = new Date(t.reminder_at).toLocaleTimeString(undefined, { timeZone: t.due_timezone || undefined, hour: "numeric", minute: "2-digit" });
    if (t.reminder_repeat === "daily") return "Daily at " + clock;
    if (t.reminder_repeat === "weekly") return "Weekly " + (t.reminder_weekdays || []).map(function (d) { return DAYS[d]; }).join(", ") + " at " + clock;
    if (t.reminder_repeat === "interval") return "Every " + t.reminder_interval_minutes / 60 + " hours";
    return "Once";
  }
  function next(t) { return fmt((t.reminder_occurrences || [])[0] || t.future_reminder_at, t.due_timezone); }
  function list(parent, values, tz) {
    parent.replaceChildren();
    (values || []).forEach(function (iso) { var li = document.createElement("li"); li.textContent = fmt(iso, tz); parent.appendChild(li); });
  }
  function Settings(prefix, mount, getContext) {
    this.prefix = prefix; this.context = getContext; this.version = 0; this.taskId = null;
    var self = this;
    var days = document.createElement("fieldset"); days.id = prefix + "-weekdays"; days.className = "reminder-weekdays";
    var legend = document.createElement("legend"); legend.textContent = "Weekdays"; days.appendChild(legend);
    DAYS.forEach(function (day, index) {
      var label = document.createElement("label"); label.className = "voice-check";
      var box = document.createElement("input"); box.type = "checkbox"; box.value = String(index); box.id = prefix + "-day-" + index;
      label.append(box, document.createTextNode(day)); days.appendChild(label);
    });
    var relative = document.createElement("label"); relative.className = "voice-check";
    var toggle = document.createElement("input"); toggle.type = "checkbox"; toggle.id = prefix + "-relative";
    relative.append(toggle, document.createTextNode("Day before deadline"));
    var clockLabel = document.createElement("label"); clockLabel.textContent = "Day-before reminder time";
    var clock = document.createElement("input"); clock.type = "time"; clock.id = prefix + "-relative-time"; clockLabel.appendChild(clock);
    var summary = document.createElement("dl"); summary.className = "reminder-summary";
    ["Repeats", "Next reminder"].forEach(function (text, i) {
      var term = document.createElement("dt"); term.textContent = text;
      var value = document.createElement("dd"); value.id = prefix + (i ? "-next" : "-repeats"); summary.append(term, value);
    });
    var heading = document.createElement("p"); heading.textContent = "Upcoming occurrences"; heading.className = "panel-hint";
    var occurrences = document.createElement("ol"); occurrences.id = prefix + "-occurrences"; occurrences.className = "reminder-occurrences";
    var err = document.createElement("p"); err.id = prefix + "-preview-error"; err.className = "form-error"; err.hidden = true;
    mount.append(days, relative, clockLabel, summary, heading, occurrences, err);
    this.days = days; this.relative = relative; this.clockLabel = clockLabel;
    [prefix + "-reminder", prefix + "-repeat", prefix + "-interval"].forEach(function (id) {
      $(id).addEventListener("input", function () { self.schedule(); }); $(id).addEventListener("change", function () { self.schedule(); });
    });
    mount.addEventListener("input", function () { self.schedule(); });
    mount.addEventListener("change", function () { self.schedule(); });
  }
  Settings.prototype.read = function () {
    var p = this.prefix, ref = this.context(), raw = $(p + "-reminder").value;
    var repeat = $(p + "-repeat").value;
    if (repeat === "none" && $(p + "-relative").checked) {
      var date = ref.due_at && (ref.due_at.length === 10 ? ref.due_at : window.plannerVoice.dtInput(ref.due_at).slice(0, 10));
      if (date && $(p + "-relative-time").value) {
        var day = new Date(date + "T12:00"); day.setDate(day.getDate() - 1);
        raw = day.getFullYear() + "-" + String(day.getMonth() + 1).padStart(2, "0") + "-" + String(day.getDate()).padStart(2, "0") + "T" + $(p + "-relative-time").value;
        $(p + "-reminder").value = raw;
      } else raw = "";
    }
    return { reminder_at: raw ? new Date(raw).toISOString() : null, reminder_repeat: repeat,
      reminder_interval_minutes: repeat === "interval" ? Number($(p + "-interval").value) * 60 : null,
      reminder_weekdays: repeat === "weekly" ? Array.from(this.days.querySelectorAll("input:checked")).map(function (b) { return Number(b.value); }) : [] };
  };
  Settings.prototype.fill = function (t) {
    var p = this.prefix; this.taskId = t && t.id || null;
    $(p + "-reminder").value = t ? window.plannerVoice.dtInput(t.reminder_at) : "";
    $(p + "-repeat").value = t && t.reminder_repeat || "none";
    $(p + "-interval").value = t && t.reminder_interval_minutes ? t.reminder_interval_minutes / 60 : "";
    $(p + "-relative").checked = false; $(p + "-relative-time").value = "";
    this.days.querySelectorAll("input").forEach(function (b) { b.checked = !!(t && (t.reminder_weekdays || []).includes(Number(b.value))); });
    this.schedule();
  };
  Settings.prototype.schedule = function () {
    var self = this; var version = ++this.version, p = this.prefix;
    clearTimeout(this.timer);
    var repeat = $(p + "-repeat").value;
    $(p + "-interval-label").hidden = repeat !== "interval";
    this.days.hidden = repeat !== "weekly";
    this.relative.hidden = repeat !== "none";
    this.clockLabel.hidden = repeat !== "none" || !$(p + "-relative").checked;
    $(p + "-reminder").disabled = repeat === "none" && $(p + "-relative").checked;
    var body = Object.assign({}, this.context(), this.read());
    if (this.taskId) body.task_id = this.taskId;
    $(p + "-repeats").textContent = repeats(body);
    $(p + "-next").textContent = "Checking…";
    $(p + "-preview-error").hidden = true;
    $(p + "-occurrences").replaceChildren();
    if (!body.due_at || !body.reminder_at) { $(p + "-next").textContent = body.reminder_repeat === "interval" ? "Choose the first reminder time" : "No reminder selected"; return; }
    this.timer = setTimeout(function () {
      window.plannerVoice.api("POST", "/api/reminders/preview", body).then(function (data) {
        if (version !== self.version) return;
        $(p + "-next").textContent = fmt((data.reminder_occurrences || [])[0], body.due_timezone);
        list($(p + "-occurrences"), data.reminder_occurrences, body.due_timezone);
      }).catch(function (error) { if (version === self.version) { $(p + "-preview-error").textContent = error.message; $(p + "-preview-error").hidden = false; $(p + "-next").textContent = "Check settings"; } });
    }, 150);
  };
  window.PlannerReminders = { Settings: Settings, repeats: repeats, next: next, fmt: fmt, list: list };
})();