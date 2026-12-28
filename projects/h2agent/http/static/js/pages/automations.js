/* h2agent automations page: task CRUD, run-now, history, reports, scheduler status. */
(function () {
  "use strict";

  function ready(callback) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", callback);
    else callback();
  }

  ready(function () {
    var A = window.H2A;
    var state = {
      tasks: [],
      runs: [],
      options: null,
      role: "",
      user: "",
      all: false,
      editingId: "",
      runFilter: "",
      reportRunId: "",
      timer: null,
      cronTimer: null
    };
    var els = {
      error: document.querySelector("[data-h2a-auto-error]"),
      ok: document.querySelector("[data-h2a-auto-ok]"),
      scheduler: document.querySelector("[data-h2a-auto-scheduler]"),
      tasks: document.querySelector("[data-h2a-auto-tasks]"),
      taskCount: document.querySelector("[data-h2a-auto-task-count]"),
      all: document.querySelector("[data-h2a-auto-all]"),
      newBtn: document.querySelector("[data-h2a-auto-new]"),
      formWrap: document.querySelector("[data-h2a-auto-form-wrap]"),
      refreshBtn: document.querySelector("[data-h2a-auto-refresh]"),
      formTitle: document.querySelector("[data-h2a-auto-form-title]"),
      name: document.querySelector("[data-h2a-auto-name]"),
      desc: document.querySelector("[data-h2a-auto-desc]"),
      cron: document.querySelector("[data-h2a-auto-cron]"),
      cronPreset: document.querySelector("[data-h2a-auto-cron-preset]"),
      cronHint: document.querySelector("[data-h2a-auto-cron-hint]"),
      freqTabs: Array.prototype.slice.call(document.querySelectorAll("[data-h2a-auto-freq]")),
      freqPanels: Array.prototype.slice.call(document.querySelectorAll("[data-h2a-auto-freq-panel]")),
      weekdays: Array.prototype.slice.call(document.querySelectorAll("[data-h2a-auto-weekday]")),
      monthday: document.querySelector("[data-h2a-auto-monthday]"),
      hour: document.querySelector("[data-h2a-auto-hour]"),
      minute: document.querySelector("[data-h2a-auto-minute]"),
      tz: document.querySelector("[data-h2a-auto-tz]"),
      workspace: document.querySelector("[data-h2a-auto-workspace]"),
      preset: document.querySelector("[data-h2a-auto-preset]"),
      permission: document.querySelector("[data-h2a-auto-permission]"),
      model: document.querySelector("[data-h2a-auto-model]"),
      reasoning: document.querySelector("[data-h2a-auto-reasoning]"),
      sessionMode: document.querySelector("[data-h2a-auto-session-mode]"),
      team: document.querySelector("[data-h2a-auto-team]"),
      enabled: document.querySelector("[data-h2a-auto-enabled]"),
      prompt: document.querySelector("[data-h2a-auto-prompt]"),
      promptHint: document.querySelector("[data-h2a-auto-prompt-hint]"),
      formError: document.querySelector("[data-h2a-auto-form-error]"),
      save: document.querySelector("[data-h2a-auto-save]"),
      cancel: document.querySelector("[data-h2a-auto-cancel]"),
      runFilter: document.querySelector("[data-h2a-auto-run-filter]"),
      runsRefresh: document.querySelector("[data-h2a-auto-runs-refresh]"),
      runs: document.querySelector("[data-h2a-auto-runs]"),
      reportMeta: document.querySelector("[data-h2a-auto-report-meta]"),
      report: document.querySelector("[data-h2a-auto-report]")
    };
    if (!els.tasks) return;

    var STATUS_LABELS = {
      ok: "成功", failed: "失败", skipped: "已跳过", timeout: "超时",
      interrupted: "中断", cancelled: "已取消", running: "运行中"
    };
    var STATUS_TONES = {
      ok: "success", failed: "danger", skipped: "warning", timeout: "warning",
      interrupted: "warning", cancelled: "neutral", running: "info"
    };
    var SESSION_MODE_LABELS = { "new": "每次运行新建会话", "reuse": "复用任务专属会话" };
    var REASON_LABELS = { "": "继承 owner 默认", "off": "关闭 (off)", "low": "低 (low)", "high": "高 (high)", "max": "最高 (max)" };
    var PRESET_META = { standard: "标准", chat: "仅对话", ptc: "PTC", minimal: "极简", cordis: "创造" };
    var PERM_META = { "read-only": "只读", "workspace-write": "工作区内修改", "danger-full-access": "完全权限", auto: "自动审查" };
    var PRESET_LABELS = {
      standard: "标准模式（standard）", chat: "仅对话（chat）", ptc: "PTC 模式（ptc）", minimal: "极简模式（minimal）",
      cordis: "创造模式（cordis）"
    };
    var PERM_LABELS = {
      "read-only": "只读（read-only）",
      "workspace-write": "工作区内修改（workspace-write）",
      "danger-full-access": "完全权限（danger-full-access）",
      auto: "自动审查（auto，实验）"
    };
    var LIMIT_PROMPT = 16000;

    function ok(message) {
      A.hideError(els.error);
      if (els.ok) {
        els.ok.textContent = message || "";
        els.ok.hidden = !message;
      }
    }

    function fail(error) {
      if (els.ok) els.ok.hidden = true;
      A.showError(els.error, error);
    }

    function formFail(error) {
      A.showError(els.formError, error);
    }

    function formClear() {
      A.hideError(els.formError);
    }

    function actionBtn(label, cls, handler) {
      var btn = A.el("button", cls, label);
      btn.type = "button";
      btn.addEventListener("click", function () {
        Promise.resolve(handler()).catch(fail);
      });
      return btn;
    }

    function fillSelect(select, values, labels, selected) {
      if (!select) return;
      var list = (values || []).slice();
      if (selected && list.indexOf(selected) < 0) list.push(selected);
      A.clear(select);
      list.forEach(function (value) {
        var opt = document.createElement("option");
        opt.value = value;
        opt.textContent = labels && labels[value] ? labels[value] : value;
        select.appendChild(opt);
      });
      if (selected !== undefined && selected !== null && list.indexOf(selected) >= 0) select.value = selected;
      else if (list.length) select.value = list[0];
    }

    var FREQ_LABELS = { daily: "每天", weekly: "每周", monthly: "每月", custom: "自定义" };

    function cancelCronTimer() {
      if (state.cronTimer) { window.clearTimeout(state.cronTimer); state.cronTimer = null; }
    }

    function setCronHint(text, isError) {
      if (!els.cronHint) return;
      els.cronHint.textContent = text || "";
      els.cronHint.className = "ui-text ui-text-xs " + (isError ? "ui-text-danger" : "ui-text-muted");
    }

    function scheduleFreq() {
      var active = (els.freqTabs || []).filter(function (tab) { return tab.classList.contains("is-active"); })[0];
      return active ? String(active.getAttribute("data-h2a-auto-freq") || "custom") : "custom";
    }

    function setFreq(freq) {
      (els.freqTabs || []).forEach(function (tab) {
        var on = tab.getAttribute("data-h2a-auto-freq") === freq;
        tab.classList.toggle("is-active", on);
        tab.setAttribute("aria-selected", on ? "true" : "false");
      });
      (els.freqPanels || []).forEach(function (panel) {
        var kind = panel.getAttribute("data-h2a-auto-freq-panel");
        panel.hidden = kind === "time" ? freq === "custom" : kind !== freq;
      });
    }

    function selectedWeekdays() {
      var days = [];
      (els.weekdays || []).forEach(function (btn) {
        if (btn.classList.contains("is-active")) days.push(Number(btn.getAttribute("data-h2a-auto-weekday")));
      });
      return days.sort(function (a, b) { return a - b; });
    }

    function setWeekdays(days) {
      var picked = {};
      (days || []).forEach(function (day) {
        var value = Number(day);
        picked[value === 7 ? 0 : value] = true;
      });
      (els.weekdays || []).forEach(function (btn) {
        var on = !!picked[Number(btn.getAttribute("data-h2a-auto-weekday"))];
        btn.classList.toggle("is-active", on);
        btn.setAttribute("aria-pressed", on ? "true" : "false");
      });
    }

    function compactDays(days) {
      var sorted = days.slice().sort(function (a, b) { return a - b; });
      var out = [];
      var i = 0;
      while (i < sorted.length) {
        var start = sorted[i];
        var end = start;
        while (i + 1 < sorted.length && sorted[i + 1] === end + 1) {
          i += 1;
          end = sorted[i];
        }
        out.push(start === end ? String(start) : (start + "-" + end));
        i += 1;
      }
      return out.join(",");
    }

    function parseWhole(raw, low, high) {
      var text = String(raw === undefined || raw === null ? "" : raw).trim();
      if (!/^\d+$/.test(text)) return null;
      var value = Number(text);
      if (value < low || value > high) return null;
      return value;
    }

    function parseWeekdaysField(raw) {
      var text = String(raw || "").trim();
      if (!text || text === "*") return null;
      var picked = {};
      var parts = text.split(",");
      for (var i = 0; i < parts.length; i += 1) {
        var part = parts[i].trim();
        if (/^\d+$/.test(part)) {
          var one = Number(part);
          if (one < 0 || one > 7) return null;
          picked[one === 7 ? 0 : one] = true;
          continue;
        }
        var range = /^(\d+)-(\d+)$/.exec(part);
        if (!range) return null;
        var start = Number(range[1]);
        var end = Number(range[2]);
        if (start < 0 || end > 7 || start > end) return null;
        for (var d = start; d <= end; d += 1) picked[d === 7 ? 0 : d] = true;
      }
      var days = Object.keys(picked).map(Number);
      if (!days.length) return null;
      return days.sort(function (a, b) { return a - b; });
    }

    function buildVisualCron() {
      var freq = scheduleFreq();
      var hour = parseWhole(els.hour && els.hour.value, 0, 23);
      var minute = parseWhole(els.minute && els.minute.value, 0, 59);
      if (hour === null || minute === null) {
        return { ok: false, message: "时间无效：时 0–23、分 0–59（24 小时制）" };
      }
      if (freq === "daily") return { ok: true, cron: minute + " " + hour + " * * *" };
      if (freq === "weekly") {
        var days = selectedWeekdays();
        if (!days.length) return { ok: false, message: "每周至少选择一天" };
        return { ok: true, cron: minute + " " + hour + " * * " + compactDays(days) };
      }
      var day = parseWhole(els.monthday && els.monthday.value, 1, 31);
      if (day === null) return { ok: false, message: "每月几号需为 1–31 的整数" };
      return { ok: true, cron: minute + " " + hour + " " + day + " * *" };
    }

    function syncCronFromVisual() {
      cancelCronTimer();
      var freq = scheduleFreq();
      if (freq === "custom") {
        var custom = els.cron ? els.cron.value.trim() : "";
        setCronHint(custom ? "自定义表达式；保存时由服务端校验。" : "请填写 5 段 cron 表达式（分 时 日 月 周）。", !custom);
        return !!custom;
      }
      var built = buildVisualCron();
      if (!built.ok) {
        setCronHint(built.message, true);
        return false;
      }
      if (els.cron) els.cron.value = built.cron;
      setCronHint("已根据上方选择生成 Cron：" + built.cron, false);
      return true;
    }

    function applyCronToVisual(raw) {
      cancelCronTimer();
      var parts = String(raw || "").trim().split(/\s+/);
      if (parts.length !== 5) return false;
      var minute = parseWhole(parts[0], 0, 59);
      var hour = parseWhole(parts[1], 0, 23);
      if (minute === null || hour === null || parts[3] !== "*") return false;
      var dom = parts[2];
      var dow = parts[4];
      var freq = "";
      var days = null;
      var day = null;
      if (dom === "*" && dow === "*") {
        freq = "daily";
      } else if (dom === "*") {
        days = parseWeekdaysField(dow);
        if (!days) return false;
        freq = "weekly";
      } else if (dow === "*") {
        day = parseWhole(dom, 1, 31);
        if (day === null) return false;
        freq = "monthly";
      } else {
        return false;
      }
      if (els.hour) els.hour.value = String(hour);
      if (els.minute) els.minute.value = String(minute);
      if (day !== null && els.monthday) els.monthday.value = String(day);
      if (days) setWeekdays(days);
      setFreq(freq);
      setCronHint("已识别为 " + (FREQ_LABELS[freq] || freq) + "；修改上方选项会同步更新 Cron。", false);
      return true;
    }

    function handleCronInput() {
      var value = els.cron ? els.cron.value.trim() : "";
      if (!value) {
        setFreq("custom");
        setCronHint("请填写 5 段 cron 表达式（分 时 日 月 周）。", true);
        return;
      }
      if (!applyCronToVisual(value)) {
        setFreq("custom");
        setCronHint("当前为自定义表达式；可直接编辑，保存时由服务端校验。", false);
      }
    }

    function wsDisplay(wsId, fallback) {
      var list = (state.options && state.options.workspaces) || [];
      var hit = list.filter(function (w) { return w.id === wsId; })[0];
      if (hit) return hit.display_path || hit.name || "工作区";
      if (fallback && String(fallback).indexOf("/") >= 0) return String(fallback).split("/").pop() || "—";
      return fallback || "—";
    }

    function fillWorkspaces(selectedId) {
      A.clear(els.workspace);
      var list = (state.options && state.options.workspaces) || [];
      list.forEach(function (ws) {
        var opt = document.createElement("option");
        opt.value = ws.id;
        opt.textContent = (ws.name || ws.display_path || "工作区") + (ws.scope === "global" ? "（全局）" : "") + (ws.writable ? "" : "（只读）");
        els.workspace.appendChild(opt);
      });
      var want = selectedId || (state.options && state.options.defaults && state.options.defaults.workspace_id) || "";
      if (want && list.some(function (ws) { return ws.id === want; })) els.workspace.value = want;
      else if (list.length) els.workspace.value = list[0].id;
    }

    function updatePromptHint() {
      if (!els.promptHint) return;
      var limit = Number((state.options && state.options.limits && state.options.limits.prompt) || LIMIT_PROMPT);
      var used = els.prompt ? els.prompt.value.length : 0;
      els.promptHint.textContent = "已输入 " + used + " / " + limit + " 字符；模型/推理留空继承 owner 默认。";
    }

    function applyOptions(options) {
      state.options = options || {};
      var defaults = state.options.defaults || {};
      var limits = state.options.limits || {};
      fillSelect(els.preset, state.options.presets || [], PRESET_LABELS, defaults.preset);
      fillSelect(els.permission, state.options.permissions || [], PERM_LABELS, defaults.permission);
      fillSelect(els.sessionMode, state.options.session_modes || ["new", "reuse"], SESSION_MODE_LABELS, "new");
      fillSelect(els.reasoning, ["", "off", "low", "high", "max"], REASON_LABELS, "");
      fillWorkspaces("");
      if (els.tz) els.tz.value = defaults.timezone || "Asia/Shanghai";
      if (els.model) {
        els.model.placeholder = "继承 owner 默认" + (defaults.model ? "（" + defaults.model + "）" : "");
      }
      if (els.prompt) els.prompt.maxLength = Number(limits.prompt) || LIMIT_PROMPT;
      if (els.all) {
        var wrap = els.all.closest ? els.all.closest("label") : null;
        if (state.role === "system") {
          if (wrap) wrap.hidden = false;
          els.all.hidden = false;
        } else {
          if (wrap) wrap.hidden = true;
          els.all.hidden = true;
        }
      }
      updatePromptHint();
    }

    function showForm() {
      if (els.formWrap) els.formWrap.hidden = false;
    }

    function resetForm() {
      state.editingId = "";
      cancelCronTimer();
      formClear();
      if (els.formTitle) els.formTitle.textContent = "新建任务";
      var defaults = (state.options && state.options.defaults) || {};
      if (els.name) els.name.value = "";
      if (els.desc) els.desc.value = "";
      if (els.cronPreset) els.cronPreset.value = "";
      if (els.hour) els.hour.value = "9";
      if (els.minute) els.minute.value = "0";
      if (els.monthday) els.monthday.value = "1";
      setWeekdays([1, 2, 3, 4, 5]);
      setFreq("daily");
      if (els.cron) els.cron.value = "";
      syncCronFromVisual();
      if (els.tz) els.tz.value = defaults.timezone || "Asia/Shanghai";
      fillWorkspaces("");
      fillSelect(els.preset, (state.options && state.options.presets) || [], PRESET_LABELS, defaults.preset);
      fillSelect(els.permission, (state.options && state.options.permissions) || [], PERM_LABELS, defaults.permission);
      fillSelect(els.sessionMode, ["new", "reuse"], SESSION_MODE_LABELS, "new");
      if (els.model) els.model.value = "";
      if (els.reasoning) els.reasoning.value = "";
      if (els.team) els.team.checked = false;
      if (els.enabled) els.enabled.checked = true;
      if (els.prompt) els.prompt.value = "";
      updatePromptHint();
      if (els.formWrap) els.formWrap.hidden = true;
    }

    function renderScheduler(scheduler) {
      if (!els.scheduler) return;
      var s = scheduler || {};
      A.clear(els.scheduler);
      els.scheduler.appendChild(A.badge(s.running ? "调度器运行中" : "调度器未运行", s.running ? "success" : "warning"));
      var active = (s.active || []).map(function (item) {
        return (item.task_id || "?") + "（" + (item.trigger || "") + "）";
      });
      var parts = [
        "tick " + (Number(s.tick_seconds) || 0) + "s",
        "并发 " + (Number(s.active_count) || 0) + "/" + (Number(s.max_concurrency) || 2),
        "超时 " + Math.round(Number(s.timeout_seconds) || 0) + "s",
        "最近 tick " + A.fmtDateTime(s.last_tick_at),
        "启动恢复：中断 " + (Number(s.recovered_interrupted) || 0) + " / 跳过 " + (Number(s.recovered_skipped) || 0),
        "单实例锁：" + (s.lock_held ? "持有" : "未持有")
      ];
      if (active.length) parts.push("运行中：" + active.join("、"));
      if (s.stop_requested) parts.push("停止中…");
      if (s.pid) parts.push("pid " + s.pid);
      if (s.last_error) parts.push("最近错误：" + s.last_error);
      els.scheduler.appendChild(A.el("div", "h2a-auto-meta", parts.join(" · ")));
      if (!s.running) {
        els.scheduler.appendChild(A.el("div", "h2a-auto-meta h2a-auto-warn", "提示：调度器未运行（进程停止或未启动），任务不会被触发；进程停止期间错过的槽位不补跑。"));
      }
    }

    function renderTasks() {
      A.clear(els.tasks);
      var tasks = state.tasks || [];
      if (els.taskCount) els.taskCount.textContent = tasks.length ? "共 " + tasks.length + " 个任务" : "";
      if (!tasks.length) {
        els.tasks.appendChild(A.el("div", "h2a-empty", state.all ? "暂无自动化任务（全部用户）" : "还没有自动化任务；点击上方“新建任务”创建第一个任务"));
        return;
      }
      tasks.forEach(function (task) {
        var own = task.owner === state.user;
        var card = A.el("div", "h2a-auto-item" + (task.enabled ? "" : " is-disabled"));
        var top = A.el("div", "h2a-auto-top");
        var title = A.el("div", "h2a-auto-title");
        title.appendChild(A.el("span", "", task.name || task.id));
        if (task.running) title.appendChild(A.badge("运行中", "info"));
        else if (task.last_status) title.appendChild(A.badge(STATUS_LABELS[task.last_status] || task.last_status, STATUS_TONES[task.last_status] || "neutral"));
        title.appendChild(A.badge(task.enabled ? "已启用" : "已停用", task.enabled ? "success" : "neutral"));
        if (state.role === "system" && !own) title.appendChild(A.badge("他人任务·只读", "warning"));
        if (state.role === "system" && state.all) title.appendChild(A.badge("owner " + task.owner, "neutral"));
        top.appendChild(title);
        var actions = A.el("div", "h2a-auto-actions");
        if (own) {
          actions.appendChild(actionBtn("立即运行", "h2a-mini-btn", function () { return runNow(task); }));
          actions.appendChild(actionBtn(task.enabled ? "停用" : "启用", "h2a-mini-btn", function () { return toggleTask(task); }));
          actions.appendChild(actionBtn("编辑", "h2a-mini-btn", function () { editTask(task); return Promise.resolve(); }));
        }
        actions.appendChild(actionBtn("历史", "h2a-mini-btn", function () { return filterRuns(task.id); }));
        if (own) {
          actions.appendChild(actionBtn("删除", "h2a-mini-btn danger", function () { return deleteTask(task); }));
        }
        top.appendChild(actions);
        card.appendChild(top);
        var meta = A.el("div", "h2a-auto-meta-line");
        meta.appendChild(A.el("span", "h2a-auto-cron", task.cron + " · " + task.timezone));
        meta.appendChild(A.el("span", "", "下次触发：" + (task.enabled ? (task.next_run_local || "—") : "已停用")));
        meta.appendChild(A.el("span", "", "工作区：" + wsDisplay(task.workspace_id, task.workspace_path)));
        card.appendChild(meta);
        var meta2 = A.el("div", "h2a-auto-meta-line");
        meta2.appendChild(A.el("span", "", "运行模式 " + (PRESET_META[task.preset] || task.preset || "—") + " · 安全级别 " + (PERM_META[task.permission] || task.permission || "—") +
          (task.team ? " · 团队" : "") + (task.model ? " · 模型 " + task.model : "") +
          (task.reasoning ? " · 推理 " + task.reasoning : "")));
        meta2.appendChild(A.el("span", "", "会话方式 " + (task.session_mode === "reuse" ? "复用任务会话" : "每次新建会话") +
          (task.session_id ? " · 会话 " + task.session_id : "")));
        meta2.appendChild(A.el("span", "", "最近运行：" + (task.last_run_at ? A.fmtDateTime(task.last_run_at) : "尚未运行")));
        card.appendChild(meta2);
        if (task.description) card.appendChild(A.el("div", "h2a-auto-desc", task.description));
        els.tasks.appendChild(card);
      });
    }

    function renderRunFilter() {
      if (!els.runFilter) return;
      var current = state.runFilter;
      var tasks = state.tasks || [];
      A.clear(els.runFilter);
      var allOpt = document.createElement("option");
      allOpt.value = "";
      allOpt.textContent = "全部任务";
      els.runFilter.appendChild(allOpt);
      tasks.forEach(function (task) {
        var opt = document.createElement("option");
        opt.value = task.id;
        opt.textContent = task.name + (state.role === "system" && state.all ? "（" + task.owner + "）" : "");
        els.runFilter.appendChild(opt);
      });
      if (current && tasks.some(function (task) { return task.id === current; })) {
        els.runFilter.value = current;
      } else {
        state.runFilter = "";
        els.runFilter.value = "";
      }
    }

    function renderRuns() {
      if (!els.runs) return;
      A.clear(els.runs);
      var runs = state.runs || [];
      if (!runs.length) {
        els.runs.appendChild(A.el("div", "h2a-empty", "暂无运行记录；可点击任务「立即运行」或等待 cron 触发"));
        return;
      }
      runs.forEach(function (run) {
        var row = A.el("div", "h2a-auto-run" + (state.reportRunId === run.id ? " is-active" : ""));
        var top = A.el("div", "h2a-auto-top");
        var title = A.el("div", "h2a-auto-title");
        title.appendChild(A.el("span", "", (run.task_name || "（任务已删除）") + " · " + run.id));
        title.appendChild(A.badge(STATUS_LABELS[run.status] || run.status || "—", STATUS_TONES[run.status] || "neutral"));
        if (run.running) title.appendChild(A.badge("运行中", "info"));
        top.appendChild(title);
        var actions = A.el("div", "h2a-auto-actions");
        var reportBtn = A.el("button", "h2a-mini-btn", "报告");
        reportBtn.type = "button";
        reportBtn.addEventListener("click", function () { loadReport(run).catch(fail); });
        actions.appendChild(reportBtn);
        if (run.session_id) actions.appendChild(A.el("span", "h2a-auto-session", "会话 " + run.session_id));
        top.appendChild(actions);
        row.appendChild(top);
        var meta = A.el("div", "h2a-auto-meta-line");
        meta.appendChild(A.el("span", "", "触发：" + (run.trigger === "run-now" ? "立即运行" : "cron 排程")));
        meta.appendChild(A.el("span", "", "开始：" + A.fmtDateTime(run.started_at) +
          (run.ended_at ? " · 结束：" + A.fmtDateTime(run.ended_at) : "")));
        if (run.ended_at) meta.appendChild(A.el("span", "", "耗时 " + Number(run.duration_seconds || 0).toFixed(1) + "s"));
        if (state.role === "system" && state.all) meta.appendChild(A.el("span", "", "owner：" + run.owner));
        row.appendChild(meta);
        if (run.error) row.appendChild(A.el("div", "h2a-auto-error-text", run.error));
        els.runs.appendChild(row);
      });
    }

    async function loadReport(run) {
      state.reportRunId = run.id;
      renderRuns();
      A.clear(els.report);
      if (els.reportMeta) els.reportMeta.textContent = "加载报告…";
      var body = { action: "report", run_id: run.id };
      if (state.all) body.all = true;
      var data = await A.post("/api/automations", body);
      var info = data.run || run;
      if (els.reportMeta) {
        els.reportMeta.textContent = "任务：" + (info.task_name || "（任务已删除）") + " · 运行 " + info.id +
          " · 状态 " + (STATUS_LABELS[info.status] || info.status) + " · 报告可用：" + (data.available ? "是" : "否");
      }
      if (!data.available) {
        els.report.appendChild(A.el("div", "h2a-empty", "报告文件暂不可用（可能已被清理，或运行尚未结束）"));
        return;
      }
      var pre = A.el("pre", "h2a-auto-report-pre");
      pre.textContent = data.report_md || "（报告为空）";
      els.report.appendChild(pre);
    }

    async function load(withRuns) {
      var url = "/api/automations?runs=1";
      if (state.all) url += "&all=1";
      if (state.runFilter) url += "&task_id=" + encodeURIComponent(state.runFilter);
      var data = await A.get(url);
      state.user = data.user || "";
      state.role = data.role || "";
      state.tasks = data.tasks || [];
      state.runs = data.runs || [];
      var firstOptions = !state.options;
      if (data.options && firstOptions) {
        applyOptions(data.options);
        // Options can arrive while the user is already editing; do not wipe/hide that form.
        if (!els.formWrap || els.formWrap.hidden) resetForm();
      }
      renderScheduler(data.scheduler || {});
      renderTasks();
      renderRunFilter();
      renderRuns();
      return data;
    }

    async function loadRuns() {
      var body = { action: "runs", limit: 30 };
      if (state.runFilter) body.task_id = state.runFilter;
      if (state.all) body.all = true;
      var data = await A.post("/api/automations", body);
      state.runs = data.runs || [];
      renderRuns();
      return data;
    }

    async function runNow(task) {
      ok("");
      var data = await A.post("/api/automations", { action: "run_now", id: task.id });
      ok("已触发任务「" + task.name + "」（运行 " + (data.run && data.run.run_id ? data.run.run_id : "—") + "）；完成后可在历史/报告查看结果");
      await load(true);
    }

    async function toggleTask(task) {
      ok("");
      var data = await A.post("/api/automations", { action: "toggle", id: task.id, enabled: !task.enabled });
      var updated = data.task || {};
      ok("任务「" + task.name + "」已" + (updated.enabled ? "启用" : "停用"));
      await load(true);
    }

    async function deleteTask(task) {
      if (!window.confirm("删除任务「" + task.name + "」？\n仅删除任务定义；历史运行与报告保留。运行中的本轮会继续完成并写入历史。")) return;
      ok("");
      await A.post("/api/automations", { action: "delete", id: task.id });
      if (state.editingId === task.id) resetForm();
      ok("任务已删除；历史运行与报告保留");
      await load(true);
    }

    function editTask(task) {
      state.editingId = task.id;
      cancelCronTimer();
      showForm();
      formClear();
      if (els.formTitle) els.formTitle.textContent = "编辑任务：" + task.name;
      if (els.name) els.name.value = task.name || "";
      if (els.desc) els.desc.value = task.description || "";
      if (els.cron) els.cron.value = task.cron || "";
      if (els.cronPreset) els.cronPreset.value = "";
      if (!task.cron || !applyCronToVisual(task.cron)) {
        setFreq("custom");
        setCronHint(task.cron ? "当前为自定义表达式；可直接编辑，保存时由服务端校验。" : "请选择执行频率或填写 5 段 cron 表达式。", !task.cron);
      }
      if (els.tz) els.tz.value = task.timezone || "Asia/Shanghai";
      fillWorkspaces(task.workspace_id || "");
      fillSelect(els.preset, (state.options && state.options.presets) || [], PRESET_LABELS, task.preset);
      fillSelect(els.permission, (state.options && state.options.permissions) || [], PERM_LABELS, task.permission);
      fillSelect(els.sessionMode, ["new", "reuse"], SESSION_MODE_LABELS, task.session_mode || "new");
      if (els.model) els.model.value = task.model || "";
      if (els.reasoning) els.reasoning.value = task.reasoning || "";
      if (els.team) els.team.checked = !!task.team;
      if (els.enabled) els.enabled.checked = !!task.enabled;
      if (els.prompt) els.prompt.value = task.prompt || "";
      updatePromptHint();
      if (els.formWrap && els.formWrap.scrollIntoView) {
        els.formWrap.scrollIntoView({ block: "start", behavior: "smooth" });
      }
      ok("正在编辑任务「" + task.name + "」；保存后生效");
    }

    function collectForm() {
      return {
        name: els.name ? els.name.value.trim() : "",
        description: els.desc ? els.desc.value.trim() : "",
        cron: els.cron ? els.cron.value.trim() : "",
        timezone: els.tz ? (els.tz.value.trim() || "Asia/Shanghai") : "Asia/Shanghai",
        workspace_id: els.workspace ? els.workspace.value : "",
        preset: els.preset ? els.preset.value : "standard",
        permission: els.permission ? els.permission.value : "workspace-write",
        model: els.model ? els.model.value.trim() : "",
        reasoning: els.reasoning ? els.reasoning.value : "",
        session_mode: els.sessionMode ? els.sessionMode.value : "new",
        team: !!(els.team && els.team.checked),
        enabled: !!(els.enabled && els.enabled.checked),
        prompt: els.prompt ? els.prompt.value : ""
      };
    }

    async function saveTask() {
      formClear();
      if (state.cronTimer) {
        cancelCronTimer();
        handleCronInput();
      }
      if (!syncCronFromVisual()) {
        throw new Error((els.cronHint && els.cronHint.textContent) || "执行计划填写有误");
      }
      var payload = collectForm();
      var wasEdit = !!state.editingId;
      payload.action = wasEdit ? "update" : "create";
      if (wasEdit) payload.id = state.editingId;
      var data = await A.post("/api/automations", payload);
      var saved = data.task || {};
      resetForm();
      ok((wasEdit ? "任务已更新" : "任务已创建") + "：「" + (saved.name || payload.name) + "」" +
        (saved.enabled ? "；下次触发 " + (saved.next_run_local || "—") : "；当前已停用"));
      await load(true);
    }

    async function filterRuns(taskId) {
      state.runFilter = taskId || "";
      if (els.runFilter) els.runFilter.value = state.runFilter;
      await loadRuns();
      if (els.runs && els.runs.scrollIntoView) {
        els.runs.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
      ok(state.runFilter ? "已筛选该任务的运行历史" : "已显示全部运行历史");
    }

    if (els.all) {
      els.all.addEventListener("change", function () {
        state.all = !!els.all.checked;
        state.runFilter = "";
        load(true).then(function () {
          ok(state.all ? "已切换为全部任务视图（只读审计）" : "已切换为我的任务视图");
        }).catch(fail);
      });
    }
    if (els.newBtn) {
      els.newBtn.addEventListener("click", function () {
        resetForm();
        showForm();
        ok("已展开新建任务表单；填写后点击“保存任务”");
        if (els.formWrap && els.formWrap.scrollIntoView) {
          els.formWrap.scrollIntoView({ block: "nearest", behavior: "smooth" });
        }
      });
    }
    if (els.refreshBtn) {
      els.refreshBtn.addEventListener("click", function () {
        load(true).then(function () { ok("已刷新任务与调度器状态"); }).catch(fail);
      });
    }
    if (els.runsRefresh) {
      els.runsRefresh.addEventListener("click", function () {
        load(true).then(function () { ok("已刷新运行历史"); }).catch(fail);
      });
    }
    if (els.runFilter) {
      els.runFilter.addEventListener("change", function () {
        state.runFilter = els.runFilter.value || "";
        loadRuns().catch(fail);
      });
    }
    (els.freqTabs || []).forEach(function (tab) {
      tab.addEventListener("click", function () {
        var freq = tab.getAttribute("data-h2a-auto-freq");
        cancelCronTimer();
        if (freq === "weekly" && !selectedWeekdays().length) setWeekdays([1, 2, 3, 4, 5]);
        setFreq(freq);
        if (freq === "custom") {
          var custom = els.cron ? els.cron.value.trim() : "";
          setCronHint(custom ? "自定义表达式；可直接编辑，保存时由服务端校验。" : "请填写 5 段 cron 表达式（分 时 日 月 周）。", !custom);
          if (els.cron) els.cron.focus();
        } else {
          syncCronFromVisual();
        }
      });
    });
    (els.weekdays || []).forEach(function (btn) {
      btn.addEventListener("click", function () {
        var on = !btn.classList.contains("is-active");
        btn.classList.toggle("is-active", on);
        btn.setAttribute("aria-pressed", on ? "true" : "false");
        if (scheduleFreq() === "weekly") syncCronFromVisual();
      });
    });
    [els.monthday, els.hour, els.minute].forEach(function (field) {
      if (!field) return;
      var syncField = function () {
        if (scheduleFreq() !== "custom") syncCronFromVisual();
      };
      field.addEventListener("input", syncField);
      field.addEventListener("change", syncField);
    });
    if (els.cron) {
      els.cron.addEventListener("input", function () {
        cancelCronTimer();
        state.cronTimer = window.setTimeout(function () {
          state.cronTimer = null;
          handleCronInput();
        }, 220);
      });
      els.cron.addEventListener("blur", function () {
        cancelCronTimer();
        handleCronInput();
      });
    }
    if (els.cronPreset) {
      els.cronPreset.addEventListener("change", function () {
        if (!els.cronPreset.value) return;
        if (els.cron) els.cron.value = els.cronPreset.value;
        if (!applyCronToVisual(els.cronPreset.value)) {
          setFreq("custom");
          setCronHint("当前为自定义表达式；可直接编辑，保存时由服务端校验。", false);
        }
      });
    }
    if (els.save) els.save.addEventListener("click", function () { saveTask().catch(formFail); });
    if (els.cancel) els.cancel.addEventListener("click", function () { resetForm(); ok("已取消编辑"); });
    if (els.prompt) els.prompt.addEventListener("input", updatePromptHint);

    load(true).catch(fail);
    state.timer = window.setInterval(function () {
      if (document.hidden) return;
      load(false).catch(function () {});
    }, 8000);
  });
})();
