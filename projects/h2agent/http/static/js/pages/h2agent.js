/* h2agent chat page: DSH-style chat — markdown, tool timeline, optimistic send, config popover, team drawer. */
(function () {
  "use strict";

  function ready(cb) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", cb);
    else cb();
  }

  ready(function () {
    var A = window.H2A;
    if (!A) return;
    var state = {
      settings: null,
      workspaces: [],
      sessions: [],
      active: null,
      events: [],
      contextMeta: null,
      live: null,
      liveSig: "",
      lastSeq: 0,
      approvals: [],
      questions: [],
      approvalsSig: "",
      questionsSig: "",
      queue: [],
      running: false,
      changes: null,
      changesSig: "",
      changesOpen: false,
      diffCache: {},
      diffMode: "split",
      diffOpenPath: "",
      turnUsageTrigger: null,
      artifactOpenPath: "",
      artifactReqId: 0,
      artifactData: null,
      artifactTrigger: null,
      sideOpen: false,
      sideTab: "files",
      sideDiagSig: "",
      terminalSeq: 0,
      terminalBusy: false,
      pollTimer: null,
      trailingPolls: 0,
      sidebarTimer: null,
      sidebarBusy: false,
      sidebarWsSig: "",
      sidebarSessSig: "",
      sidebarSeq: 0,
      laneWarmTimer: null,
      laneKeepaliveTimer: null,
      files: [],
      openTools: {},
      pendingUser: null,
      search: "",
      teamAgents: {},
      teamAgentOrder: [],
      teamTasks: [],
      todos: [],
      todoCollapsed: false,
      todoSig: "",
      todoEventsSig: "",
      goal: null,
      goalCollapsed: false,
      goalSig: "",
      goalEventsSig: "",
      agentView: { id: null, rootId: null, data: null, loading: false, sending: false, timer: null, error: "", manual: false, justSent: false, parentTimer: null, pendingText: "", openKeys: {}, pending: [], pendingSeq: 0, itemSigs: {}, itemsSig: "", reqSeq: 0, inflight: 0 },
      longrun: { data: null, loading: false, error: "", open: false, timer: null, eventTimer: null, reqSeq: 0, busy: false, actionError: "", sig: "", renderedSig: "", openCps: {}, openHistory: false, fetchedAt: 0, eventsSeq: 0, pendingRender: false },
      busy: false,
      cmdkItems: [],
      cmdkIndex: 0,
      slashItems: [],
      slashIndex: 0,
      slashOpen: false,
      atItems: [],
      atIndex: 0,
      atOpen: false,
      runStartTs: 0,
      runEndTs: 0,
      runTiming: null,
      statDialogKind: "",
      statusTimer: null,
      activeTab: "chat",
      followTail: true,
      hasNewAway: false,
      turns: [],
      turnTotal: 0,
      activeTurn: null,
      pinnedTurn: null,
      busyTurn: null,
      loadingAll: false,
      autoLoading: false,
      autoCapped: false,
      railPreviewTurn: null,
      railHover: false,
      _railSig: "",
      jobs: {},
      dismissedJobs: {},
      eventsFirstSeq: 0,
      hasEarlier: false,
      eventsTotal: 0,
      eventsTruncated: false,
      loadingEarlier: false,
      views: {},
      viewKey: "",
      currentView: null,
      statsView: null,
      statsOpen: null,
      trajFilter: "all",
      trajQuery: "",
      wsOpen: {},
      composerDefaultsReady: false,
      composerDefaultsHydrating: false,
      composerDefaultsBusy: false,
      composerDefaultsDirty: false,
      composerDefaultsErrorShown: false,
      configOverlay: null,
      configBusy: false,
      openSeq: 0,
      openingSessionId: "",
      renaming: null
    };
    var PRESET_LABELS = {
      standard: "standard（标准）", chat: "chat", ptc: "ptc", minimal: "minimal（最小）",
      cordis: "cordis（创造）"
    };
    var PERM_LABELS = {
      "read-only": "read-only（仅可观看）", "workspace-write": "workspace-write（工作区内修改）",
      "danger-full-access": "danger-full-access（完全权限）", auto: "auto（自动审查）"
    };
    var REASON_LABELS = { off: "off（关闭）", low: "low", high: "high", max: "max" };
    var PRESET_SHORT = { standard: "Standard", chat: "Chat", ptc: "PTC", minimal: "Minimal", cordis: "Cordis" };
    var PRESET_META = { standard: "标准模式", chat: "仅对话", ptc: "PTC 模式", minimal: "极简模式", cordis: "创造模式" };
    var PERM_META = { "read-only": "只读", "workspace-write": "工作区内修改", "danger-full-access": "完全权限", auto: "自动审查" };
    var PRESET_DESC = {
      standard: "标准模式：工具、审批、计划、子代理与 MCP 全开",
      chat: "仅对话：不调用工具",
      ptc: "PTC：仅 system；请求头仅 run_code，内部可调用全部 host 工具（含 h2code MCP/memory_search/bash/skill 等）",
      minimal: "最小模式：最少工具与提示",
      cordis: "Cordis：面向插件与自动化编辑"
    };
    function presetShort(v) {
      if (PRESET_SHORT[v]) return PRESET_SHORT[v];
      var extra = (state.settings && state.settings.preset_meta) || {};
      return (extra[v] && (extra[v].name || extra[v].id)) || v || "Standard";
    }
    function applyTip(el, title, desc, meta) {
      if (!el) return;
      if (title) el.setAttribute("data-tip-title", title);
      if (desc) el.setAttribute("data-tip-desc", desc);
      if (meta) el.setAttribute("data-tip-meta", meta);
    }

    var els = {
      workspace: document.querySelector("[data-h2a-workspace]"),
      workspaceAdd: document.querySelector("[data-h2a-workspace-add]"),
      workspaceDefault: document.querySelector("[data-h2a-workspace-default]"),
      workspaceMore: document.querySelector("[data-h2a-workspace-more]"),
      workspaceMoreMenu: document.querySelector("[data-h2a-workspace-more-menu]"),
      workspaceMoreList: document.querySelector("[data-h2a-workspace-more-list]"),
      workspaceHint: document.querySelector("[data-h2a-workspace-hint]"),
      sessions: document.querySelector("[data-h2a-sessions]"),
      search: document.querySelector("[data-h2a-search]"),
      archived: document.querySelector("[data-h2a-archived]"),
      preset: document.querySelector("[data-h2a-preset]"),
      permission: document.querySelector("[data-h2a-permission]"),
      model: document.querySelector("[data-h2a-model]"),
      reasoning: document.querySelector("[data-h2a-reasoning]"),
      team: document.querySelector("[data-h2a-team]"),
      rm: document.querySelector("[data-h2a-rm]"),
      stats: document.querySelector("[data-h2a-stats]"),
      approvals: document.querySelector("[data-h2a-approvals]"),
      questions: document.querySelector("[data-h2a-questions]"),
      goalDock: document.querySelector("[data-h2a-goal-dock]"),
      todoDock: document.querySelector("[data-h2a-todo-dock]"),
      queue: document.querySelector("[data-h2a-queue]"),
      error: document.querySelector("[data-h2a-error]"),
      input: document.querySelector("[data-h2a-input]"),
      composer: document.querySelector("[data-h2a-composer]"),
      files: document.querySelector("[data-h2a-files]"),
      file: document.querySelector("[data-h2a-file]"),
      attach: document.querySelector("[data-h2a-attach]"),
      send: document.querySelector("[data-h2a-send]"),
      stop: document.querySelector("[data-h2a-stop]"),
      steer: document.querySelector("[data-h2a-steer]"),
      title: document.querySelector("[data-h2a-title]"),
      meta: document.querySelector("[data-h2a-meta]"),
      messages: document.querySelector("[data-h2a-messages]"),
      scroll: document.querySelector("[data-h2a-scroll]"),
      configPop: document.querySelector("[data-h2a-config]"),
      configClose: document.querySelector("[data-h2a-config-close]"),
      teamToggle: document.querySelector("[data-h2a-team-toggle]"),
      teamCount: document.querySelector("[data-h2a-team-count]"),
      teamPanel: document.querySelector("[data-h2a-team-panel]"),
      teamScrim: document.querySelector("[data-h2a-team-scrim]"),
      teamClose: document.querySelector("[data-h2a-team-close]"),
      teamBody: document.querySelector("[data-h2a-team-body]"),
      agentView: document.querySelector("[data-h2a-agent-view]"),
      agentBack: document.querySelector("[data-h2a-agent-back]"),
      agentClose: document.querySelector("[data-h2a-agent-close]"),
      agentDot: document.querySelector("[data-h2a-agent-dot]"),
      agentTitle: document.querySelector("[data-h2a-agent-title]"),
      agentMode: document.querySelector("[data-h2a-agent-mode]"),
      agentStatus: document.querySelector("[data-h2a-agent-status]"),
      agentMeta: document.querySelector("[data-h2a-agent-meta]"),
      agentPath: document.querySelector("[data-h2a-agent-path]"),
      agentChildren: document.querySelector("[data-h2a-agent-children]"),
      agentScroll: document.querySelector("[data-h2a-agent-scroll]"),
      agentItems: document.querySelector("[data-h2a-agent-items]"),
      agentLoading: document.querySelector("[data-h2a-agent-loading]"),
      agentError: document.querySelector("[data-h2a-agent-error]"),
      agentReadonly: document.querySelector("[data-h2a-agent-readonly]"),
      agentComposer: document.querySelector("[data-h2a-agent-composer]"),
      agentInput: document.querySelector("[data-h2a-agent-input]"),
      agentSend: document.querySelector("[data-h2a-agent-send]"),
      agentSteer: document.querySelector("[data-h2a-agent-steer]"),
      agentQueue: document.querySelector("[data-h2a-agent-queue]"),
      agentStats: document.querySelector("[data-h2a-agent-stats]"),
      drop: document.querySelector("[data-h2a-drop]"),
      fileHint: document.querySelector("[data-h2a-file-hint]"),
      chatShell: document.querySelector(".chat-shell"),
      sideToggle: document.querySelector("[data-h2a-side-toggle]"),
      side: document.querySelector("[data-h2a-side]"),
      sideClose: document.querySelector("[data-h2a-side-close]"),
      sideTabs: Array.prototype.slice.call(document.querySelectorAll("[data-h2a-side-tab]:not([hidden])")),
      sidePanels: Array.prototype.slice.call(document.querySelectorAll("[data-h2a-side-panel]")),
      sideFileHost: document.querySelector("[data-h2a-side-file-host]"),
      sideDiffHost: document.querySelector("[data-h2a-side-diff-host]"),
      sideDiag: document.querySelector("[data-h2a-side-diag]"),
      sideDiagRefresh: document.querySelector("[data-h2a-side-diag-refresh]"),
      terminalLocked: document.querySelector("[data-h2a-terminal-locked]"),
      terminalConsole: document.querySelector("[data-h2a-terminal-console]"),
      terminalForm: document.querySelector("[data-h2a-terminal-form]"),
      terminalInput: document.querySelector("[data-h2a-terminal-input]"),
      terminalRun: document.querySelector("[data-h2a-terminal-run]"),
      terminalOutput: document.querySelector("[data-h2a-terminal-output]"),
      terminalStatus: document.querySelector("[data-h2a-terminal-status]"),
      terminalClear: document.querySelector("[data-h2a-terminal-clear]"),
      terminalCwd: document.querySelector("[data-h2a-terminal-cwd]"),
      exportBtn: document.querySelector("[data-h2a-export]"),
      branchBtn: document.querySelector("[data-h2a-branch]"),
      cmdkBtn: document.querySelector("[data-h2a-cmdk-open]"),
      cmdk: document.querySelector("[data-h2a-cmdk]"),
      cmdkScrim: document.querySelector("[data-h2a-cmdk-scrim]"),
      cmdkInput: document.querySelector("[data-h2a-cmdk-input]"),
      cmdkList: document.querySelector("[data-h2a-cmdk-list]"),
      slashMenu: document.querySelector("[data-h2a-slash]"),
      plusToggle: document.querySelector("[data-h2a-plus-toggle]"),
      plusMenu: document.querySelector("[data-h2a-plus-menu]"),
      permToggle: document.querySelector("[data-h2a-perm-toggle]"),
      permMenu: document.querySelector("[data-h2a-perm-menu]"),
      permLabel: document.querySelector("[data-h2a-perm-label]"),
      modelToggle: document.querySelector("[data-h2a-model-toggle]"),
      modelMenu: document.querySelector("[data-h2a-model-menu]"),
      modelLabel: document.querySelector("[data-h2a-model-label]"),
      reasoningLabel: document.querySelector("[data-h2a-reasoning-label]"),
      atMenu: document.querySelector("[data-h2a-at-menu]"),
      statusStep: document.querySelector("[data-h2a-status-step]"),
      statusDot: document.querySelector("[data-h2a-status-dot]"),
      statusProgressLabel: document.querySelector("[data-h2a-status-progress-text]"),
      statusTokens: document.querySelector("[data-h2a-status-tokens]"),
      statusTokensLabel: document.querySelector("[data-h2a-status-tokens-text]"),
      statusContext: document.querySelector("[data-h2a-status-context]"),
      statusContextLabel: document.querySelector("[data-h2a-status-context-text]"),
      statusContextRing: document.querySelector("[data-h2a-context-ring]"),
      statDialog: document.querySelector("[data-h2a-stat-dialog]"),
      statusElapsed: document.querySelector("[data-h2a-status-elapsed]"),
      starters: document.querySelector("[data-h2a-starters]"),
      heroFeats: document.querySelector("[data-h2a-hero-feats]"),
      ctxWs: document.querySelector("[data-h2a-ctx-ws]"),
      ctxMode: document.querySelector("[data-h2a-ctx-mode]"),
      scroll: document.querySelector("[data-h2a-scroll]"),
      tabs: document.querySelector("[data-h2a-tabs]"),
      earlier: document.querySelector("[data-h2a-earlier]"),
      toBottom: document.querySelector("[data-h2a-to-bottom]"),
      turnRail: document.querySelector("[data-h2a-turn-rail]"),
      modeChip: document.querySelector("[data-h2a-mode-chip]"),
      panelTrajectory: document.querySelector("[data-h2a-panel=trajectory]"),
      panelStats: document.querySelector("[data-h2a-panel=stats]"),
      subagentsChip: document.querySelector("[data-h2a-subagents-chip]"),
      subagentsCount: document.querySelector("[data-h2a-subagents-count]"),
      jobsChip: document.querySelector("[data-h2a-jobs-chip]"),
      jobsCount: document.querySelector("[data-h2a-jobs-count]"),
      subagentsPop: document.querySelector("[data-h2a-subagents-pop]"),
      jobsPop: document.querySelector("[data-h2a-jobs-pop]"),
      longrunChip: document.querySelector("[data-h2a-longrun-chip]"),
      longrunLabel: document.querySelector("[data-h2a-longrun-label]"),
      longrunStatus: document.querySelector("[data-h2a-longrun-status]"),
      longrunDetail: document.querySelector("[data-h2a-longrun-detail]"),
      longrunPanel: document.querySelector("[data-h2a-longrun-panel]"),
      longrunScrim: document.querySelector("[data-h2a-longrun-scrim]"),
      longrunClose: document.querySelector("[data-h2a-longrun-close]"),
      longrunRefresh: document.querySelector("[data-h2a-longrun-refresh]"),
      longrunHeadSub: document.querySelector("[data-h2a-longrun-head-sub]"),
      longrunBody: document.querySelector("[data-h2a-longrun-body]"),
      lightbox: document.querySelector("[data-h2a-lightbox]"),
      lightboxImg: document.querySelector("[data-h2a-lightbox-img]"),
      statusProgress: document.querySelector("[data-h2a-status-progress]"),
      modeToggle: document.querySelector("[data-h2a-mode-toggle]"),
      modeMenu: document.querySelector("[data-h2a-mode-menu]"),
      wsToggle: document.querySelector("[data-h2a-ws-toggle]"),
      wsMenu: document.querySelector("[data-h2a-workspace-menu]"),
      searchToggle: document.querySelector("[data-h2a-search-toggle]"),
      searchWrap: document.querySelector("[data-h2a-search-wrap]"),
      viewToggle: document.querySelector("[data-h2a-view-toggle]"),
      viewMenu: document.querySelector("[data-h2a-view-menu]")
    };
    if (!els.messages || !els.input) return;

    function fail(error) {
      A.showError(els.error, error);
      if (error && error.message) A.toast(error.message, "error");
    }
    function clearError() { A.hideError(els.error); }

    function fillSelect(select, values, labels, selected) {
      if (!select) return;
      A.clear(select);
      values.forEach(function (value) {
        var opt = document.createElement("option");
        opt.value = value;
        opt.textContent = labels ? (labels[value] || value) : value;
        select.appendChild(opt);
      });
      if (selected && values.indexOf(selected) >= 0) select.value = selected;
      else if (values.length) select.value = values[0];
    }

    // ---------- model directory metadata (display names / context / image support) ----------
    var MODEL_PROVIDER_FALLBACKS = {
      deepseek: {
        context_window: 1048576,
        max_output_tokens: 256000,
        input_types: ["text"],
        models: [
          { id: "deepseek-flash", name: "DeepSeek Flash", context_window: 1048576, max_output_tokens: 256000, input_types: ["text", "image"] },
          { id: "deepseek-v4-pro", name: "DeepSeek V4 Pro", context_window: 1048576, max_output_tokens: 256000, input_types: ["text"] }
        ]
      },
      openai: {
        context_window: 1000000,
        max_output_tokens: 128000,
        input_types: ["text"],
        models: []
      }
    };
    function modelProvider() {
      return (state.settings && state.settings.llm && state.settings.llm.provider) || "deepseek";
    }
    function providerModelDefaults(provider) {
      var llm = state.settings && state.settings.llm;
      if (llm && llm.provider_defaults && llm.provider_defaults[provider]) return llm.provider_defaults[provider];
      return MODEL_PROVIDER_FALLBACKS[provider] || MODEL_PROVIDER_FALLBACKS.deepseek;
    }
    function normalizeInputTypes(list) {
      var out = [];
      (list || []).forEach(function (item) {
        var v = String(item || "").toLowerCase();
        if (v === "text" && out.indexOf("text") < 0) out.push("text");
        if ((v === "image" || v === "vision") && out.indexOf("image") < 0) out.push("image");
      });
      if (!out.length) out = ["text"];
      if (out.indexOf("text") < 0) out.unshift("text");
      return ["text", "image"].filter(function (x) { return out.indexOf(x) >= 0; });
    }
    function normalizeModelEntry(entry, provider) {
      var e = entry && typeof entry === "object" ? entry : { id: String(entry || "") };
      var id = String(e.id || "").trim();
      if (!id) return null;
      var defs = providerModelDefaults(provider);
      var known = null;
      (defs.models || []).forEach(function (item) { if (item && item.id === id) known = item; });
      var ctx = Number(e.context_window !== undefined ? e.context_window : (e.contextWindow !== undefined ? e.contextWindow : (known ? known.context_window : defs.context_window)));
      var maxOut = Number(e.max_output_tokens !== undefined ? e.max_output_tokens : (e.maxTokens !== undefined ? e.maxTokens : (known ? known.max_output_tokens : defs.max_output_tokens)));
      if (!isFinite(ctx) || ctx <= 0) ctx = Number(defs.context_window) || 1000000;
      if (!isFinite(maxOut) || maxOut <= 0) maxOut = Math.min(Number(defs.max_output_tokens) || 128000, ctx);
      var rawInputs = e.input_types !== undefined ? e.input_types : (e.input !== undefined ? e.input : (e.inputModalities !== undefined ? e.inputModalities : (known ? known.input_types : defs.input_types)));
      return {
        id: id,
        name: String(e.name || "").trim() || (known && known.name) || id,
        context_window: Math.round(ctx),
        max_output_tokens: Math.round(maxOut),
        input_types: normalizeInputTypes(rawInputs)
      };
    }
    function modelDirectory() {
      var llm = state.settings && state.settings.llm;
      if (!llm) return [];
      var provider = llm.provider || "deepseek";
      var dir = Array.isArray(llm.model_directory) && llm.model_directory.length ? llm.model_directory : (Array.isArray(llm.model_entries) ? llm.model_entries : []);
      var raw = dir.length ? dir : (llm.models || []);
      var out = [];
      var seen = {};
      raw.forEach(function (item) {
        var entry = normalizeModelEntry(item, provider);
        if (!entry || seen[entry.id]) return;
        seen[entry.id] = true;
        out.push(entry);
      });
      return out;
    }
    function modelEntryFor(id) {
      var mid = String(id || "").trim();
      var provider = modelProvider();
      var list = modelDirectory();
      for (var i = 0; i < list.length; i++) {
        if (list[i].id === mid) return list[i];
      }
      return normalizeModelEntry({ id: mid || "deepseek-flash" }, provider) || normalizeModelEntry({ id: "deepseek-flash" }, "deepseek");
    }
    function modelDisplayName(id) {
      var entry = modelEntryFor(id);
      return entry.name || entry.id || id;
    }
    function modelSupportsImage(id) {
      return (modelEntryFor(id).input_types || []).indexOf("image") >= 0;
    }
    function selectedComposerModel() {
      return (els.model && els.model.value) || (state.active && state.active.model) || "deepseek-flash";
    }
    function modelCapabilityNote(entry) {
      var imageOk = (entry.input_types || []).indexOf("image") >= 0;
      return "上下文 " + compactNum(entry.context_window) + " · " + (imageOk ? "支持图片" : "仅文本");
    }
    function fillModels(models, selected) {
      var provider = modelProvider();
      var list = [];
      var seen = {};
      (models || []).forEach(function (item) {
        var entry = normalizeModelEntry(item, provider);
        if (!entry || seen[entry.id]) return;
        seen[entry.id] = true;
        list.push(entry);
      });
      if (selected && !seen[selected]) {
        var extra = normalizeModelEntry({ id: selected }, provider);
        if (extra) list.push(extra);
      }
      if (!list.length) {
        var fallback = normalizeModelEntry({ id: "deepseek-flash" }, provider);
        if (fallback) list.push(fallback);
      }
      var target = selected && list.some(function (entry) { return entry.id === selected; }) ? selected : list[0].id;
      fillSelect(els.model, list.map(function (entry) { return entry.id; }), null, target);
      if (els.model) {
        list.forEach(function (entry) {
          for (var i = 0; i < els.model.options.length; i++) {
            if (els.model.options[i].value === entry.id) {
              els.model.options[i].textContent = entry.name || entry.id;
              els.model.options[i].title = entry.id + (entry.name && entry.name !== entry.id ? " · " + entry.name : "");
              break;
            }
          }
        });
        els.model.value = target;
      }
      updateComposerControls();
    }

    function configSummary() {
      var preset = els.preset ? els.preset.value : "standard";
      var perm = els.permission ? els.permission.value : "workspace-write";
      var model = els.model ? els.model.value : "";
      var parts = [preset, perm];
      if (model) parts.push(model);
      return parts.join(" · ");
    }
    function updateConfigSummary() {
      var text = configSummary();
      A.qsa("[data-h2a-config-summary]").forEach(function (node) { node.textContent = text; });
      var pv2 = els.preset ? els.preset.value : "standard";
      if (els.ctxMode) {
        els.ctxMode.textContent = presetShort(pv2);
        applyTip(els.ctxMode.closest("button"), "当前模式 · " + presetShort(pv2), (PRESET_DESC[pv2] || pv2) + "；点击打开模式菜单，新会话生效，已创建会话的模式不可改。");
      }
      if (els.ctxWs) {
        var opt = els.workspace && els.workspace.options ? els.workspace.options[els.workspace.selectedIndex] : null;
        var wsName = opt && opt.value ? String(opt.textContent || "").split("（")[0] : "";
        var ws = (state.workspaces || []).filter(function (w) { return w.id === (els.workspace && els.workspace.value); })[0];
        var activeWs = state.active ? (state.workspaces || []).filter(function (w) { return w.id === state.active.workspace_id; })[0] : null;
        if (!wsName && activeWs) wsName = activeWs.name || "工作区";
        var wsDisplay = ws ? (ws.display_path || ws.name || "—") : (activeWs ? (activeWs.display_path || activeWs.name || "—") : (wsName || "—"));
        els.ctxWs.textContent = wsName || "工作区";
        applyTip(els.ctxWs.closest("button"), "当前工作区" + (ws && ws.writable === false ? "（只读）" : ""), "路径：" + wsDisplay + "；点击打开工作区菜单，工作区可写范围由访问模式决定。", ws && ws.scope === "global" ? "全局工作区" : "用户工作区");
      }
      updateComposerControls();
      updateTerminalAccess();
    }

    function isNearBottom() {
      if (!els.scroll) return true;
      return els.scroll.scrollHeight - els.scroll.scrollTop - els.scroll.clientHeight < 160;
    }
    function updateToBottom() {
      var btn = els.toBottom;
      if (!btn) return;
      var empty = document.body.classList.contains("is-chat-empty");
      var hasChat = !empty && (state.active || state.events.length || state.pendingUser);
      var show = !!(hasChat && (state.activeTab || "chat") === "chat" && !isNearBottom());
      btn.hidden = !show;
      btn.classList.toggle("has-new", !!(show && state.hasNewAway));
    }
    function scrollBottom(smooth) {
      if (!els.scroll) return;
      state.pinnedTurn = null;
      els.scroll.scrollTo({ top: els.scroll.scrollHeight, behavior: smooth ? "smooth" : "auto" });
      state.followTail = true;
      state.hasNewAway = false;
      updateToBottom();
      try { syncTurnRailActive(true); } catch (err) { /* ignore */ }
    }
    function readStore(key) {
      try { return window.localStorage.getItem(key) || ""; } catch (err) { return ""; }
    }
    function writeStore(key, value) {
      try {
        if (value === null || value === undefined || value === "") window.localStorage.removeItem(key);
        else window.localStorage.setItem(key, String(value));
      } catch (err) { /* ignore */ }
    }
    var CHAT_TABS = ["chat", "trajectory", "stats"];
    function normalizeTab(tab) {
      var t = String(tab || "chat");
      return CHAT_TABS.indexOf(t) >= 0 ? t : "chat";
    }
    function tabStoreKey(id) { return "h2a.sessionTab." + String(id || ""); }
    function syncRoute() {
      if (window.location.pathname !== "/") return;
      try {
        var params = new URLSearchParams(window.location.search);
        var sid = state.active && state.active.id ? String(state.active.id) : "";
        var tab = normalizeTab(state.activeTab || "chat");
        if (sid) params.set("session", sid); else params.delete("session");
        if (sid && tab !== "chat") params.set("tab", tab); else params.delete("tab");
        var qs = params.toString();
        var next = window.location.pathname + (qs ? "?" + qs : "") + window.location.hash;
        if (window.location.pathname + window.location.search + window.location.hash !== next) {
          window.history.replaceState({ h2a: true }, "", next);
        }
      } catch (err) { /* ignore */ }
    }
    function rememberSession(id, tab) {
      var sid = String(id || "");
      if (sid) {
        writeStore("h2a.activeSession", sid);
        writeStore(tabStoreKey(sid), normalizeTab(tab || state.activeTab || "chat"));
      }
      state.activeTab = normalizeTab(tab || state.activeTab || "chat");
      syncRoute();
    }
    // 输入框草稿：按会话（新会话用 __new__）写入 localStorage；发送成功/清空即清除，刷新与切换会话自动恢复。
    var DRAFT_MAX = 200000;
    function draftUser() {
      if (state.settings && state.settings.user) return String(state.settings.user);
      var el = document.querySelector(".side-user-name");
      return (el && String(el.textContent || "").trim()) || "anon";
    }
    function draftKey(id) {
      // 已有会话按 sessionId 唯一；新对话草稿按登录用户隔离，避免同浏览器多账号串草稿。
      if (!id || id === "__new__") return "h2a.draft.__new__." + encodeURIComponent(draftUser());
      return "h2a.draft." + String(id);
    }
    function currentDraftKey() {
      return draftKey(state.active && state.active.id ? state.active.id : "__new__");
    }
    function saveDraftNow() {
      if (!els.input) return;
      var value = String(els.input.value || "");
      writeStore(currentDraftKey(), value.slice(0, DRAFT_MAX));
    }
    function clearDraftFor(id) {
      writeStore(draftKey(id), "");
    }
    function restoreDraftFor(id) {
      if (!els.input) return;
      els.input.value = readStore(draftKey(id)) || "";
      try { autoGrow(); } catch (err) { /* ignore */ }
      try { updateSlash(); updateAtMenu(); } catch (err2) { /* ignore */ }
      try { syncInputHints(); } catch (err3) { /* ignore */ }
    }
    function autoGrow() {
      if (!els.input) return;
      els.input.style.height = "auto";
      els.input.style.height = Math.min(els.input.scrollHeight, 220) + "px";
    }

    function updateStats() {
      if (!els.stats) return;
      if (state.autoLoading) {
        els.stats.textContent = "统计加载中…";
        updateStatus();
        return;
      }
      var st = computeStats();
      var tools = st.tools || 0;
      var tokens = st.total || 0;
      var ownTokens = st.rootTotal || 0;
      var childTokens = st.childUsage ? (st.childUsage.total || 0) : 0;
      var parts = [];
      if (tools) parts.push("工具 " + tools);
      if (tokens) parts.push("tokens " + A.fmtNum(tokens) + (childTokens ? "（自身 " + A.fmtNum(ownTokens) + "）" : ""));
      var agentCount = Object.keys(state.teamAgents || {}).length;
      if (agentCount) parts.push("子代理 " + agentCount);
      els.stats.textContent = parts.join(" · ");
      updateStatus();
      try {
        window.dispatchEvent(new CustomEvent("h2a:usage", {
          detail: { events: state.events || [], active: state.active || null, running: !!state.running }
        }));
      } catch (err) { /* ignore */ }
    }

    function renderWorkspaces(keepSelection) {
      var list = state.workspaces || [];
      if (!els.workspace) return;
      var previous = els.workspace.value;
      A.clear(els.workspace);
      list.forEach(function (ws) {
        var opt = document.createElement("option");
        opt.value = ws.id;
        opt.textContent = (ws.name || ws.display_path || "工作区") + (ws.scope === "global" ? "（全局）" : "") + (ws.writable ? "" : "（只读）");
        els.workspace.appendChild(opt);
      });
      if (state.active && state.active.workspace_id) els.workspace.value = state.active.workspace_id;
      else if (keepSelection && previous && list.some(function (item) { return item.id === previous; })) {
        els.workspace.value = previous;
      } else {
        var wantedWs = state.settings && state.settings.prefs ? state.settings.prefs.default_workspace_id : "";
        var def = (wantedWs && list.filter(function (item) { return item.id === wantedWs; })[0])
          || list.filter(function (item) { return item.default; })[0] || list[0];
        if (def) els.workspace.value = def.id;
      }
      var curWs = list.filter(function (item) { return item.id === els.workspace.value; })[0];
      els.workspace.title = curWs ? ("工作区：" + (curWs.display_path || curWs.name || "—") + (curWs.writable ? "" : "（只读）")) : "选择工作区";
      if (els.workspaceHint) {
        var cur = list.filter(function (item) { return item.id === els.workspace.value; })[0];
        els.workspaceHint.textContent = cur
          ? (cur.display_path || cur.name || "—") + (cur.writable ? "" : "（只读，请选择可写工作区或到设置添加）")
          : (state.settings && state.settings.role ? "当前角色 " + state.settings.role + "；可在设置页管理工作区" : "");
      }
      if (els.workspaceMoreMenu && !els.workspaceMoreMenu.hidden) renderWorkspaceMoreMenu();
    }

    function sessionItemNode(sess) {
      var isRenaming = !!(state.renaming && state.renaming.id === sess.id);
      var isLoading = state.openingSessionId === sess.id;
      var item = A.el("div", "session-item" + (state.active && state.active.id === sess.id ? " is-active" : "") + (isLoading ? " is-loading" : "") + (isRenaming ? " is-renaming" : ""));
      item.setAttribute("role", "button");
      item.tabIndex = 0;
      var statusLabel = sess.status === "running" ? "运行中" : sess.status === "error" ? "失败" : sess.status === "idle" ? "已完成" : (sess.status || "—");
      var wsName = (state.workspaces || []).filter(function (w) { return w.id === sess.workspace_id; })[0];
      var wsLabel = (wsName && wsName.name) || (sess.workspace_path ? String(sess.workspace_path).split("/").pop() : "—");
      if (!isRenaming) {
        applyTip(item, sess.title || "新会话", "工作区：" + wsLabel + " · " + (PRESET_META[sess.preset] || sess.preset || "—") + " · 模型：" + (sess.model || "—") + " · 访问模式：" + (PERM_META[sess.permission] || sess.permission || "—") + " · 状态：" + statusLabel + (sess.archived ? " · 已归档" : ""), "更新于 " + (A.fmtShort ? A.fmtShort(sess.updated_at || sess.created_at) : ""));
      }
      if (isLoading) {
        item.setAttribute("aria-busy", "true");
        var loading = A.el("span", "session-loading");
        loading.setAttribute("aria-hidden", "true");
        item.appendChild(loading);
      } else {
        item.appendChild(A.icon("message", "session-ico"));
      }
      var main = A.el("div", "session-main");
      if (isRenaming) {
        var renameInput = A.el("input", "session-rename-input");
        renameInput.type = "text";
        renameInput.value = state.renaming.value;
        renameInput.maxLength = 80;
        renameInput.setAttribute("data-h2a-rename-input", "");
        renameInput.setAttribute("aria-label", "重命名会话");
        renameInput.addEventListener("click", function (event) { event.stopPropagation(); });
        renameInput.addEventListener("dblclick", function (event) { event.stopPropagation(); });
        renameInput.addEventListener("input", function () {
          if (state.renaming && state.renaming.id === sess.id) state.renaming.value = renameInput.value;
        });
        renameInput.addEventListener("keydown", function (event) {
          if (event.isComposing || event.keyCode === 229) return;
          if (event.key === "Enter") {
            event.preventDefault();
            event.stopPropagation();
            commitRename(true);
          } else if (event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            cancelRename();
          } else {
            event.stopPropagation();
          }
        });
        renameInput.addEventListener("blur", function () {
          if (state.renaming && state.renaming.id === sess.id) commitRename(true);
        });
        main.appendChild(renameInput);
      } else {
        main.appendChild(A.el("div", "session-title", sess.title || "新会话"));
      }
      var meta = A.el("div", "session-meta");
      var dot = A.el("span", "dot" + (sess.status === "running" ? " is-running" : sess.status === "error" ? " is-error" : ""));
      meta.appendChild(dot);
      meta.appendChild(A.el("span", "", presetShort(sess.preset) + " · " + (sess.model || "")));
      meta.appendChild(A.el("span", "", A.fmtShort(sess.updated_at || sess.created_at)));
      main.appendChild(meta);
      item.appendChild(main);
      var actions = A.el("div", "session-actions");
      var renameBtn = A.el("button", "icon-btn");
      renameBtn.type = "button";
      renameBtn.title = "重命名会话（行内修改，点击其他位置自动保存）";
      renameBtn.setAttribute("data-h2a-rename", "");
      renameBtn.appendChild(A.icon("edit", ""));
      renameBtn.addEventListener("click", function (event) { event.stopPropagation(); renameSession(sess); });
      var archiveBtn = A.el("button", "icon-btn");
      archiveBtn.type = "button";
      archiveBtn.title = sess.archived ? "恢复会话" : "归档会话";
      archiveBtn.appendChild(A.icon("archive", ""));
      archiveBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        A.post("/api/sessions", { action: "update", id: sess.id, archived: !sess.archived }).then(function () {
          if (state.active && state.active.id === sess.id) state.active.archived = !sess.archived;
          return loadSessions();
        }).catch(fail);
      });
      var delBtn = A.el("button", "icon-btn");
      delBtn.type = "button";
      delBtn.title = "彻底删除会话";
      delBtn.appendChild(A.icon("trash", ""));
      delBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        if (!window.confirm("彻底删除会话「" + (sess.title || sess.id) + "」？将清理会话日志、缓存、上传与自动化引用，以及由该会话总结出的记忆（跨会话合并的记忆仅移除该来源），不可恢复；工作区文件不受影响。")) return;
        A.post("/api/sessions", { action: "delete", id: sess.id }).then(function () {
          if (state.active && state.active.id === sess.id) resetActive();
          return loadSessions();
        }).then(clearError).catch(fail);
      });
      actions.appendChild(renameBtn);
      actions.appendChild(archiveBtn);
      actions.appendChild(delBtn);
      item.appendChild(actions);
      item.addEventListener("click", function () {
        if (state.renaming && state.renaming.id === sess.id) return;
        openSession(sess.id).catch(fail);
      });
      item.addEventListener("keydown", function (event) {
        if (state.renaming && state.renaming.id === sess.id) return;
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openSession(sess.id).catch(fail); }
      });
      return item;
    }

    function newSessionInWorkspace(ws) {
      newSession();
      if (els.workspace && ws && ws.id) {
        els.workspace.value = ws.id;
        els.workspace.dispatchEvent(new Event("change", { bubbles: true }));
      }
      updateConfigSummary();
      renderSessions();
      if (els.input) els.input.focus();
    }

    function renderSessions() {
      if (!els.sessions) return;
      var renameSel = null;
      if (state.renaming) {
        var focusedRename = document.querySelector("[data-h2a-rename-input]");
        if (focusedRename && document.activeElement === focusedRename) {
          renameSel = { start: focusedRename.selectionStart, end: focusedRename.selectionEnd };
        }
      }
      A.clear(els.sessions);
      var needle = String(state.search || "").trim().toLowerCase();
      var list = (state.sessions || []).filter(function (sess) {
        if (!needle) return true;
        return (String(sess.title || "") + " " + String(sess.model || "") + " " + String(sess.preset || "") + " " + String(sess.id || "")).toLowerCase().indexOf(needle) >= 0;
      });
      var workspaces = state.workspaces || [];
      if (!workspaces.length) {
        els.sessions.appendChild(A.el("div", "session-empty", "还没有工作区；点击 + 添加工作区或到设置页添加"));
        return;
      }
      var curWs = els.workspace ? els.workspace.value : "";
      var activeWs = state.active && state.active.workspace_id ? state.active.workspace_id : curWs;
      var wsMap = {};
      workspaces.forEach(function (w) { wsMap[w.id] = w; });
      var byWs = {};
      list.forEach(function (sess) {
        var key = wsMap[sess.workspace_id] ? sess.workspace_id : "";
        if (!key) {
          var m2 = workspaces.filter(function (w) { return w.path && w.path === sess.workspace_path; })[0] || workspaces[0];
          key = m2 ? m2.id : "";
        }
        (byWs[key] = byWs[key] || []).push(sess);
      });
      var rendered = 0;
      workspaces.forEach(function (ws) {
        var sessions = byWs[ws.id] || [];
        if (needle && !sessions.length) return;
        rendered += 1;
        var stored = state.wsOpen[ws.id];
        var open = needle ? true : (stored !== undefined ? !!stored : (ws.id === activeWs || ws.id === curWs));
        var node = A.el("div", "ws-node" + (open ? " is-open" : "") + (ws.id === curWs ? " is-current" : ""));
        var head = A.el("div", "ws-node-head");
        head.setAttribute("role", "button");
        head.tabIndex = 0;
        head.appendChild(A.icon("chevron-right", "ws-chev"));
        head.appendChild(A.icon(open ? "folder-open" : "folder", "ws-ico"));
        head.appendChild(A.el("span", "ws-name", ws.name || ws.display_path || "工作区"));
        var addBtn = A.el("button", "ws-new");
        addBtn.type = "button";
        addBtn.title = "用此工作区新建会话";
        addBtn.setAttribute("aria-label", "用此工作区新建会话");
        addBtn.appendChild(A.icon("plus", ""));
        addBtn.addEventListener("click", function (ev) { ev.stopPropagation(); newSessionInWorkspace(ws); });
        head.appendChild(addBtn);
        applyTip(head, ws.name || ws.display_path || "工作区", "路径：" + (ws.display_path || "—") + (ws.scope === "global" ? " · 全局" : "") + (ws.writable === false ? " · 只读" : ""), "会话 " + sessions.length + " 个" + (ws.default ? " · 默认工作区" : "") + (ws.id === curWs ? " · 当前工作区" : ""));
        head.addEventListener("click", function () {
          state.wsOpen[ws.id] = !open;
          if (!state.active && els.workspace && els.workspace.value !== ws.id) {
            els.workspace.value = ws.id;
            els.workspace.dispatchEvent(new Event("change", { bubbles: true }));
          } else {
            updateConfigSummary();
          }
          renderSessions();
        });
        head.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); head.click(); }
        });
        node.appendChild(head);
        if (open) {
          var kids = A.el("div", "ws-sessions");
          if (!state.active && ws.id === curWs) {
            var newRow = A.el("button", "ws-session-new");
            newRow.type = "button";
            newRow.appendChild(A.icon("plus", ""));
            newRow.appendChild(A.el("span", "", "新会话"));
            newRow.addEventListener("click", function () { newSessionInWorkspace(ws); });
            kids.appendChild(newRow);
          }
          if (!sessions.length && (state.active || ws.id !== curWs)) {
            kids.appendChild(A.el("div", "ws-empty", needle ? "没有匹配的会话" : "还没有会话"));
          }
          sessions.forEach(function (sess) { kids.appendChild(sessionItemNode(sess)); });
          node.appendChild(kids);
        }
        els.sessions.appendChild(node);
      });
      if (needle && !rendered) {
        els.sessions.appendChild(A.el("div", "session-empty", "没有匹配的会话；试试标题、模型、模式或会话 id"));
      }
      if (state.renaming && renameSel) {
        var nextRename = document.querySelector("[data-h2a-rename-input]");
        if (nextRename && document.activeElement !== nextRename) {
          nextRename.focus();
          try { nextRename.setSelectionRange(renameSel.start, renameSel.end); } catch (error) { /* ignore */ }
        }
      }
    }


    function heroNode() {
      var hero = A.el("div", "chat-hero");
      var row = A.el("div", "chat-hero-row");
      row.appendChild(A.el("span", "chat-hero-mark", "H2"));
      row.appendChild(A.el("h1", "", "今天想和 H2Agent 做点什么？"));
      hero.appendChild(row);
      return hero;
    }

    function fillStarters() {
      var prompts = [
        "帮我梳理当前工作区的结构与最近改动",
        "调用 h2code-dev 工具查看项目与页面路由",
        "检查我的自动化任务状态并给出建议",
        "用团队模式拆解一个任务并执行"
      ];
      if (els.starters) {
        A.clear(els.starters);
        prompts.forEach(function (text) {
          var chip = A.el("button", "chat-starter");
          chip.type = "button";
          chip.appendChild(A.icon("sparkles", ""));
          chip.appendChild(A.el("span", "", text));
          chip.addEventListener("click", function () {
            els.input.value = text;
            autoGrow();
            els.input.focus();
          });
          els.starters.appendChild(chip);
        });
      }
      if (els.heroFeats) {
        A.clear(els.heroFeats);
        [["layers", "6 种模式"], ["shield-check", "4 级安全与核心审批"], ["plugin", "MCP · 团队 · 自动化"], ["terminal", "h2code 开发工具"]].forEach(function (pair) {
          var cap = A.el("span", "hero-cap");
          cap.appendChild(A.icon(pair[0], ""));
          cap.appendChild(A.el("span", "", pair[1]));
          els.heroFeats.appendChild(cap);
        });
      }
    }

    function toolIcon(name) {
      var n = String(name || "").toLowerCase();
      if (n.indexOf("bash") >= 0 || n.indexOf("terminal") >= 0 || n.indexOf("run_code") >= 0) return "terminal";
      if (n.indexOf("read") >= 0 || n.indexOf("file") >= 0) return "file-text";
      if (n.indexOf("write") >= 0 || n.indexOf("edit") >= 0 || n.indexOf("patch") >= 0) return "edit";
      if (n.indexOf("glob") >= 0 || n.indexOf("grep") >= 0 || n.indexOf("search") >= 0) return "search";
      if (n.indexOf("mcp") >= 0) return "plugin";
      if (n.indexOf("subagent") >= 0 || n.indexOf("team") >= 0) return "users";
      if (n.indexOf("web") >= 0 || n.indexOf("browser") >= 0 || n.indexOf("fetch") >= 0) return "globe";
      return "wrench";
    }

    function argsPreview(raw) {
      var data = null;
      try { data = typeof raw === "string" ? JSON.parse(raw || "{}") : raw; } catch (err) { data = null; }
      if (data && typeof data === "object") {
        var keys = ["file_path", "path", "command", "query", "url", "pattern", "task", "prompt", "description"];
        for (var i = 0; i < keys.length; i++) {
          if (data[keys[i]] !== undefined && data[keys[i]] !== null && data[keys[i]] !== "") {
            return String(data[keys[i]]).replace(/\s+/g, " ").slice(0, 110);
          }
        }
        var first = Object.keys(data)[0];
        if (first) return (first + ": " + String(data[first])).replace(/\s+/g, " ").slice(0, 110);
      }
      return String(raw || "").replace(/\s+/g, " ").slice(0, 110);
    }

    function prettyArgs(raw) {
      try {
        var data = typeof raw === "string" ? JSON.parse(raw || "{}") : raw;
        return JSON.stringify(data, null, 2).slice(0, 12000);
      } catch (err) {
        return String(raw || "").slice(0, 12000);
      }
    }

    function makeToolCard(opts) {
      var key = opts.key || ("tool-" + (opts.callId || Math.random()));
      var card = document.createElement("details");
      card.className = "tool-card" + (opts.isError ? " is-error" : opts.result !== undefined ? " is-done" : " is-running");
      card.setAttribute("data-key", key);
      if (state.openTools[key]) card.open = true;
      var summary = document.createElement("summary");
      var ico = A.el("span", "tool-ico");
      ico.appendChild(A.icon(opts.icon || toolIcon(opts.name), ""));
      summary.appendChild(ico);
      var sum = A.el("span", "tool-summary");
      var name = A.el("span", "tool-name");
      name.appendChild(document.createTextNode(opts.name || "tool"));
      if (opts.agent) {
        var tag = A.el("span", "mini-tag", opts.agent);
        name.appendChild(tag);
      }
      sum.appendChild(name);
      if (opts.preview) sum.appendChild(A.el("span", "tool-preview", opts.preview));
      summary.appendChild(sum);
      var status = A.el("span", "tool-status", opts.isError ? "失败" : opts.result !== undefined ? "完成" : "运行中");
      summary.appendChild(status);
      var chev = A.el("span", "tool-chevron");
      chev.appendChild(A.icon("chevron-down", ""));
      summary.appendChild(chev);
      card.appendChild(summary);
      var body = document.createElement("div");
      body.className = "tool-body";
      if (opts.args !== undefined && opts.args !== null && String(opts.args) !== "") {
        body.appendChild(A.el("div", "tool-section-label", "参数"));
        body.appendChild(A.el("pre", "tool-pre", prettyArgs(opts.args)));
      }
      if (opts.result !== undefined && opts.result !== null) {
        body.appendChild(A.el("div", "tool-section-label", opts.isError ? "错误" : "结果"));
        var pre = A.el("pre", "tool-pre is-result", String(opts.result || "").slice(0, 12000));
        body.appendChild(pre);
      }
      if (!body.firstChild) body.appendChild(A.el("div", "tool-section-label", "等待结果…"));
      card.appendChild(body);
      return card;
    }

    function fmtChangeNum(value) {
      var n = Number(value) || 0;
      return n >= 10000 ? compactNum(n) : String(n);
    }

    function usageFromList(list) {
      var out = { total: 0, prompt: 0, output: 0, input: 0, cacheRead: 0, cacheWrite: 0, hasCache: false, cacheReadDefined: false, cacheWriteDefined: false, route: "" };
      (list || []).forEach(function (usage) {
        if (!usage) return;
        var input = Number(usage.inputTokens) || 0;
        var output = Number(usage.outputTokens) || 0;
        var cr = Number(usage.cacheReadTokens) || 0;
        var cw = Number(usage.cacheWriteTokens) || 0;
        var total = usage.totalTokens === undefined || usage.totalTokens === null ? input + output + cr + cw : Number(usage.totalTokens) || 0;
        out.input += input;
        out.output += output;
        out.cacheRead += cr;
        out.cacheWrite += cw;
        out.total += total;
        out.prompt += Math.max(0, total - output);
        if (usage.cacheReadTokens !== undefined) { out.cacheReadDefined = true; out.hasCache = true; }
        if (usage.cacheWriteTokens !== undefined) { out.cacheWriteDefined = true; out.hasCache = true; }
      });
      return out.total ? out : null;
    }

    function usageTitle(u) {
      return "本轮单次用量：总计 " + compactNum(u.total) + " tok（上下文 " + compactNum(u.prompt) + " = 未缓存输入 " + compactNum(u.input) + " + 缓存读 " + compactNum(u.cacheRead) + " + 缓存写 " + compactNum(u.cacheWrite) + "；输出 " + compactNum(u.output) + "）";
    }

    var diffHover = { timer: null, hideTimer: null, node: null, path: "" };

    function diffStatusLabel(status) {
      if (status === "untracked") return "未跟踪（新增）";
      if (status === "added") return "新增";
      if (status === "deleted") return "已删除";
      if (status === "renamed") return "重命名";
      return "已修改";
    }

    function parseDiffRows(diffText) {
      var rows = [];
      var oldNo = 0;
      var newNo = 0;
      var lines = String(diffText || "").split(String.fromCharCode(10));
      lines.forEach(function (line) {
        if (!line) return;
        if (line.indexOf("@@") === 0) {
          var body = line.slice(2).trim();
          var at = body.indexOf(" +");
          if (at >= 0) {
            var oldPart = body.slice(0, at).trim();
            if (oldPart.charAt(0) === "-") oldPart = oldPart.slice(1);
            var plusPart = body.slice(at + 1).trim().split(" ")[0];
            if (plusPart.charAt(0) === "+") plusPart = plusPart.slice(1);
            oldNo = parseInt(oldPart.split(",")[0], 10) || 0;
            newNo = parseInt(plusPart.split(",")[0], 10) || 0;
          }
          rows.push({ type: "hunk", text: line });
          return;
        }
        var c = line.charAt(0);
        if (c === "+") {
          rows.push({ type: "add", oldNo: null, newNo: newNo, text: line.slice(1) });
          newNo += 1;
        } else if (c === "-") {
          rows.push({ type: "del", oldNo: oldNo, newNo: null, text: line.slice(1) });
          oldNo += 1;
        } else if (c === " ") {
          rows.push({ type: "ctx", oldNo: oldNo, newNo: newNo, text: line.slice(1) });
          oldNo += 1;
          newNo += 1;
        } else {
          rows.push({ type: "meta", text: line });
        }
      });
      return rows;
    }

    function splitDiffRows(rows, limit) {
      var out = [];
      var i = 0;
      while (i < rows.length) {
        var row = rows[i];
        if (row.type === "hunk") { out.push({ hunk: row.text }); i += 1; continue; }
        if (row.type === "meta") { i += 1; continue; }
        if (row.type === "ctx") {
          out.push({
            left: { no: row.oldNo, text: row.text, type: "ctx" },
            right: { no: row.newNo, text: row.text, type: "ctx" }
          });
          i += 1;
          continue;
        }
        var dels = [];
        var adds = [];
        while (i < rows.length && rows[i].type === "del") { dels.push(rows[i]); i += 1; }
        while (i < rows.length && rows[i].type === "add") { adds.push(rows[i]); i += 1; }
        var count = Math.max(dels.length, adds.length);
        if (!count) { i += 1; continue; }
        for (var k = 0; k < count; k += 1) {
          out.push({
            left: dels[k] ? { no: dels[k].oldNo, text: dels[k].text, type: "del" } : null,
            right: adds[k] ? { no: adds[k].newNo, text: adds[k].text, type: "add" } : null
          });
        }
      }
      var limited = !!limit && out.length > limit;
      return { rows: limited ? out.slice(0, limit) : out, total: out.length, limited: limited };
    }

    function diffCell(side, cell, isOld) {
      var el = A.el("div", "diff-cell " + (isOld ? "is-old" : "is-new"));
      if (!cell) {
        el.classList.add("is-empty");
        el.appendChild(A.el("span", "diff-ln", ""));
        el.appendChild(A.el("span", "diff-sign", ""));
        el.appendChild(A.el("span", "diff-text", ""));
        return el;
      }
      if (cell.type === "del") el.classList.add("is-del");
      else if (cell.type === "add") el.classList.add("is-add");
      else el.classList.add("is-ctx");
      el.appendChild(A.el("span", "diff-ln", cell.no === null || cell.no === undefined ? "" : String(cell.no)));
      el.appendChild(A.el("span", "diff-sign", cell.type === "del" ? "-" : cell.type === "add" ? "+" : " "));
      el.appendChild(A.el("span", "diff-text", cell.text || ""));
      return el;
    }

    function buildDiffView(diffText, opts) {
      opts = opts || {};
      var mode = opts.mode === "unified" ? "unified" : "split";
      var rows = parseDiffRows(diffText);
      var box = A.el("div", "diff-view " + (mode === "unified" ? "is-unified" : "is-split"));
      if (!rows.length) {
        box.appendChild(A.el("div", "diff-empty", "没有文本差异（可能仅权限/重命名/空文件）"));
        return box;
      }
      if (mode === "unified") {
        rows.forEach(function (row) {
          if (row.type === "hunk") { box.appendChild(A.el("div", "diff-hunk", row.text)); return; }
          if (row.type === "meta") return;
          var el = A.el("div", "diff-row is-uni");
          if (row.type === "del") el.classList.add("is-del");
          else if (row.type === "add") el.classList.add("is-add");
          else el.classList.add("is-ctx");
          el.appendChild(A.el("span", "diff-ln is-old-ln", row.oldNo === null || row.oldNo === undefined ? "" : String(row.oldNo)));
          el.appendChild(A.el("span", "diff-ln is-new-ln", row.newNo === null || row.newNo === undefined ? "" : String(row.newNo)));
          el.appendChild(A.el("span", "diff-sign", row.type === "del" ? "-" : row.type === "add" ? "+" : " "));
          el.appendChild(A.el("span", "diff-text", row.text || ""));
          box.appendChild(el);
        });
        return box;
      }
      var split = splitDiffRows(rows, opts.limit || 0);
      split.rows.forEach(function (row) {
        if (row.hunk) { box.appendChild(A.el("div", "diff-hunk", row.hunk)); return; }
        var line = A.el("div", "diff-row");
        line.appendChild(diffCell("old", row.left, true));
        line.appendChild(diffCell("new", row.right, false));
        box.appendChild(line);
      });
      if (split.limited) {
        box.appendChild(A.el("div", "diff-more", "… 还有 " + (split.total - split.rows.length) + " 行差异，点击查看完整文件详情"));
      }
      return box;
    }

    function diffCacheKey(path) {
      return (state.active && state.active.id ? state.active.id : "") + ":" + path;
    }

    function ensureDiff(path) {
      var key = diffCacheKey(path);
      if (state.diffCache[key]) return Promise.resolve(state.diffCache[key]);
      if (!state.active) return Promise.resolve({ ok: false, error: "没有活动会话" });
      var sid = state.active.id;
      return A.get("/api/changes?session_id=" + encodeURIComponent(sid) + "&path=" + encodeURIComponent(path)).then(function (data) {
        var res = { ok: true, data: data };
        state.diffCache[key] = res;
        return res;
      }).catch(function (error) {
        var res = { ok: false, error: error && error.message ? error.message : String(error) };
        state.diffCache[key] = res;
        return res;
      });
    }

    function hideDiffPop() {
      if (diffHover.timer) { window.clearTimeout(diffHover.timer); diffHover.timer = null; }
      if (diffHover.hideTimer) { window.clearTimeout(diffHover.hideTimer); diffHover.hideTimer = null; }
      if (diffHover.node && diffHover.node.parentNode) diffHover.node.parentNode.removeChild(diffHover.node);
      diffHover.node = null;
      diffHover.path = "";
    }

    function buildDiffPop(f, res) {
      var box = A.el("div", "diff-pop-inner");
      var head = A.el("div", "diff-pop-head");
      var title = A.el("div", "diff-pop-title");
      title.appendChild(A.icon("file-text", ""));
      title.appendChild(A.el("span", "diff-pop-path", f.path || ""));
      head.appendChild(title);
      var stat = A.el("span", "diff-pop-stat");
      stat.appendChild(A.el("span", "is-add", "+" + Number(f.adds || 0)));
      stat.appendChild(A.el("span", "is-del", "-" + Number(f.dels || 0)));
      head.appendChild(stat);
      box.appendChild(head);
      if (!res.ok) {
        box.appendChild(A.el("div", "diff-empty", "加载 diff 失败：" + (res.error || "未知错误")));
        return box;
      }
      var data = res.data || {};
      if (data.binary) {
        box.appendChild(A.el("div", "diff-empty", "二进制文件，无法以文本方式展示 diff"));
        box.appendChild(A.el("div", "diff-pop-hint", "点击右侧 +/− 或文件行查看文件详情"));
        return box;
      }
      if (!data.diff) {
        box.appendChild(A.el("div", "diff-empty", "没有文本差异（可能仅权限/重命名/空文件）"));
        box.appendChild(A.el("div", "diff-pop-hint", "点击右侧 +/− 或文件行查看文件详情"));
        return box;
      }
      box.appendChild(buildDiffView(data.diff, { mode: "split", limit: 12 }));
      box.appendChild(A.el("div", "diff-pop-hint", "点击右侧 +/− 或文件行查看完整文件详情"));
      return box;
    }

    function showDiffPop(row, f) {
      var path = f.path || "";
      ensureDiff(path).then(function (res) {
        if (diffHover.path !== path || !document.body.contains(row)) return;
        if (diffHover.node && diffHover.node.parentNode) diffHover.node.parentNode.removeChild(diffHover.node);
        diffHover.node = null;
        var node = A.el("div", "diff-pop");
        node.setAttribute("data-h2a-diff-pop", "");
        node.appendChild(buildDiffPop(f, res));
        document.body.appendChild(node);
        diffHover.node = node;
        var rect = row.getBoundingClientRect();
        var vw = window.innerWidth;
        var vh = window.innerHeight;
        var width = Math.min(760, Math.max(360, vw - 24));
        node.style.width = width + "px";
        var height = node.offsetHeight || 240;
        var left = Math.min(Math.max(8, rect.left), Math.max(8, vw - width - 8));
        node.style.left = left + "px";
        if (rect.top - height - 10 >= 8) node.style.top = (rect.top - height - 10) + "px";
        else node.style.top = Math.max(8, Math.min(vh - height - 8, rect.bottom + 8)) + "px";
      });
    }

    function closeDiffDrawer() {
      state.diffOpenPath = "";
      if (els.sideDiffHost) A.clear(els.sideDiffHost);
      var node = document.querySelector("body > [data-h2a-diff-drawer]");
      if (node && node.parentNode) node.parentNode.removeChild(node);
      var scrim = document.querySelector("[data-h2a-diff-scrim]");
      if (scrim && scrim.parentNode) scrim.parentNode.removeChild(scrim);
    }

    function renderDiffDrawerBody(drawer, f, res) {
      var body = drawer.querySelector(".diff-drawer-body");
      if (!body) return;
      A.clear(body);
      var mode = state.diffMode === "unified" ? "unified" : "split";
      var modeBtn = drawer.querySelector("[data-diff-mode]");
      if (modeBtn) modeBtn.textContent = mode === "split" ? "切换统一视图" : "切换并排视图";
      if (!res || !res.ok) {
        body.appendChild(A.el("div", "diff-empty", res && res.error === "加载中" ? "加载中…" : "加载 diff 失败：" + ((res && res.error) || "未知错误")));
        return;
      }
      var data = res.data || {};
      if (data.binary) {
        body.appendChild(A.el("div", "diff-empty", "二进制文件，无法以文本方式展示 diff"));
      } else if (!data.diff) {
        body.appendChild(A.el("div", "diff-empty", "没有文本差异（可能仅权限/重命名/空文件）"));
      } else {
        body.appendChild(buildDiffView(data.diff, { mode: mode, limit: 0 }));
        if (data.truncated) body.appendChild(A.el("div", "diff-more", "diff 过长，已截断显示（仅展示前 400 行）"));
      }
      var note = A.el("div", "diff-drawer-note", "未提交改动（相对 HEAD）· " + diffStatusLabel(data.status || f.status) + " · +" + Number(data.adds === undefined ? f.adds || 0 : data.adds) + " -" + Number(data.dels === undefined ? f.dels || 0 : data.dels));
      body.appendChild(note);
    }

    function openDiffDrawer(f) {
      if (!state.active) return;
      hideDiffPop();
      closeDiffDrawer();
      if (!els.sideDiffHost) return;
      openSidebar("changes");
      var path = f.path || "";
      state.diffOpenPath = path;
      var drawer = A.el("aside", "diff-drawer is-side");
      drawer.setAttribute("data-h2a-diff-drawer", "");
      drawer.setAttribute("data-path", path);
      var head = A.el("div", "diff-drawer-head");
      var title = A.el("div", "diff-drawer-title");
      title.appendChild(A.icon("file-text", ""));
      title.appendChild(A.el("span", "diff-drawer-path", path));
      head.appendChild(title);
      var stat = A.el("span", "diff-drawer-stat");
      stat.appendChild(A.el("span", "is-add", "+" + Number(f.adds || 0)));
      stat.appendChild(A.el("span", "is-del", "-" + Number(f.dels || 0)));
      head.appendChild(stat);
      var tools = A.el("div", "diff-drawer-tools");
      var modeBtn = A.el("button", "diff-drawer-btn", state.diffMode === "split" ? "切换统一视图" : "切换并排视图");
      modeBtn.type = "button";
      modeBtn.setAttribute("data-diff-mode", "");
      modeBtn.addEventListener("click", function () {
        state.diffMode = state.diffMode === "split" ? "unified" : "split";
        var cached = state.diffCache[diffCacheKey(path)];
        if (cached) renderDiffDrawerBody(drawer, f, cached);
        else ensureDiff(path).then(function (res) { if (state.diffOpenPath === path) renderDiffDrawerBody(drawer, f, res); });
      });
      tools.appendChild(modeBtn);
      var copyBtn = A.el("button", "diff-drawer-btn", "复制路径");
      copyBtn.type = "button";
      copyBtn.addEventListener("click", function () {
        A.copy(path).then(function () { A.toast("已复制文件路径", "success"); });
      });
      tools.appendChild(copyBtn);
      var closeBtn = A.el("button", "diff-drawer-btn is-close");
      closeBtn.type = "button";
      closeBtn.title = "关闭文件详情";
      closeBtn.setAttribute("data-diff-close", "");
      closeBtn.appendChild(A.icon("close", ""));
      closeBtn.addEventListener("click", closeDiffDrawer);
      tools.appendChild(closeBtn);
      head.appendChild(tools);
      drawer.appendChild(head);
      var body = A.el("div", "diff-drawer-body");
      body.appendChild(A.el("div", "diff-empty", "加载中…"));
      drawer.appendChild(body);
      els.sideDiffHost.appendChild(drawer);
      var cached = state.diffCache[diffCacheKey(path)];
      if (cached) renderDiffDrawerBody(drawer, f, cached);
      else ensureDiff(path).then(function (res) { if (state.diffOpenPath === path) renderDiffDrawerBody(drawer, f, res); });
    }

    function artifactBaseName(path) {
      var cut = Math.max(path.lastIndexOf("/"), path.lastIndexOf(String.fromCharCode(92)));
      return path.slice(cut + 1) || "文件";
    }

    function localArtifactPath(href) {
      var raw = String(href || "").trim();
      if (!raw) return "";
      var bs = String.fromCharCode(92);
      if (raw.toLowerCase().indexOf("file://") === 0) {
        try {
          var fileUrl = new URL(raw);
          // file:///C:/x -> pathname /C:/x；file://server/share -> UNC \\server\share。
          var host = fileUrl.host && fileUrl.host !== "localhost" ? bs + bs + fileUrl.host : "";
          raw = host + fileUrl.pathname;
        } catch (e) { raw = raw.slice(7); }
      }
      try { raw = decodeURIComponent(raw); } catch (e) { /* keep raw */ }
      // Windows file URL pathname 带前导斜杠：/C:/x -> C:/x。
      if (raw.length > 3 && raw.charAt(0) === "/" && raw.charAt(2) === ":" && (raw.charAt(3) === "/" || raw.charAt(3) === bs)) {
        raw = raw.slice(1);
      }
      var prefixes = ["/Users/", "/home/", "/private/", "/tmp/", "/var/", "/Volumes/", "/opt/", "/srv/", "/root/", "/mnt/", "/media/"];
      for (var i = 0; i < prefixes.length; i++) {
        if (raw.indexOf(prefixes[i]) === 0) return raw;
      }
      if (raw.length > 2 && raw.charAt(1) === ":" && (raw.charAt(2) === "/" || raw.charAt(2) === bs)) return raw;
      if (raw.indexOf(bs + bs) === 0 && raw.length > 2) return raw;
      if (raw.indexOf("//") === 0 && raw.length > 2 && raw.indexOf("///") !== 0) return raw;
      return "";
    }

    function artifactKindLabel(kind) {
      var map = { image: "图片", video: "视频", audio: "音频", pdf: "PDF", text: "文本", binary: "文件" };
      return map[kind] || "文件";
    }

    function artifactKindIcon(kind) {
      var map = { image: "image", video: "video", audio: "play", pdf: "file-text", text: "file-text", binary: "file" };
      return map[kind] || "file";
    }

    function fmtArtifactSize(n) {
      var size = Number(n) || 0;
      if (size < 1024) return size + " B";
      if (size < 1024 * 1024) return (size / 1024).toFixed(size < 10240 ? 1 : 0) + " KB";
      if (size < 1024 * 1024 * 1024) return (size / (1024 * 1024)).toFixed(1) + " MB";
      return (size / (1024 * 1024 * 1024)).toFixed(2) + " GB";
    }

    function closeArtifactPreview() {
      var drawer = document.querySelector("[data-h2a-artifact-drawer]");
      if (drawer) drawer.remove();
      var scrim = document.querySelector("[data-h2a-artifact-scrim]");
      if (scrim) scrim.remove();
      document.documentElement.classList.remove("h2a-artifact-open");
      state.artifactReqId += 1;
      var trigger = state.artifactTrigger;
      state.artifactOpenPath = "";
      state.artifactData = null;
      state.artifactTrigger = null;
      if (trigger && document.body.contains(trigger) && trigger.focus) {
        try { trigger.focus({ preventScroll: true }); } catch (e) { /* ignore */ }
      }
    }

    function renderArtifactError(shell, path, err) {
      var badge = shell.drawer.querySelector("[data-h2a-artifact-kind]");
      if (badge) badge.textContent = "无法打开";
      var meta = shell.drawer.querySelector("[data-h2a-artifact-meta]");
      if (meta) meta.textContent = "仅支持当前工作区内仍存在的普通文件";
      var body = shell.drawer.querySelector("[data-h2a-artifact-body]");
      A.clear(body);
      body.className = "artifact-body";
      var box = A.el("div", "artifact-error");
      box.setAttribute("data-h2a-artifact-error", "");
      box.appendChild(A.icon("alert-circle", ""));
      box.appendChild(A.el("div", "artifact-error-title", "无法打开该文件"));
      box.appendChild(A.el("div", "artifact-error-msg", (err && err.message) ? String(err.message) : "文件不存在或无法读取"));
      box.appendChild(A.el("div", "artifact-error-hint", artifactBaseName(path)));
      body.appendChild(box);
    }

    function fillArtifact(shell, data) {
      var drawer = shell.drawer;
      state.artifactData = data;
      drawer.setAttribute("data-artifact-kind", data.kind || "binary");
      drawer.setAttribute("data-artifact-url", data.url || "");
      drawer.setAttribute("data-artifact-reused", data.reused ? "true" : "false");
      drawer.setAttribute("data-artifact-path", data.display_path || "");
      var badge = drawer.querySelector("[data-h2a-artifact-kind]");
      if (badge) badge.textContent = artifactKindLabel(data.kind);
      var ico = drawer.querySelector(".artifact-title .ico");
      if (ico) {
        var use = ico.querySelector("use");
        if (use) use.setAttribute("href", "#i-" + artifactKindIcon(data.kind));
      }
      var until = new Date(Number(data.expires_at || 0) * 1000);
      var untilTxt = isNaN(until.getTime()) ? "" : ("至 " + ("0" + until.getHours()).slice(-2) + ":" + ("0" + until.getMinutes()).slice(-2));
      var meta = drawer.querySelector("[data-h2a-artifact-meta]");
      if (meta) {
        var parts = [artifactKindLabel(data.kind), fmtArtifactSize(data.size)];
        var where = (data.workspace ? data.workspace + " / " : "") + (data.display_path || data.name || "");
        if (where) parts.push(where);
        parts.push((data.reused ? "复用临时链接" : "已生成临时链接") + (untilTxt ? " · " + untilTxt : "") + "（30 分钟有效）");
        meta.textContent = parts.join(" · ");
      }
      var open = drawer.querySelector("[data-h2a-artifact-open]");
      var dl = drawer.querySelector("[data-h2a-artifact-download]");
      if (open) { open.href = data.url; open.hidden = false; }
      if (dl) { dl.href = data.url; dl.setAttribute("download", data.name || "file"); dl.hidden = false; }
      var body = drawer.querySelector("[data-h2a-artifact-body]");
      A.clear(body);
      body.className = "artifact-body";
      var kind = data.kind || "binary";
      var path = state.artifactOpenPath;
      if (kind === "image") {
        body.classList.add("is-media");
        var img = A.el("img", "artifact-img");
        img.alt = data.name || "图片预览";
        img.src = data.url;
        var imgNote = A.el("div", "artifact-note", "");
        imgNote.hidden = true;
        img.addEventListener("error", function () { imgNote.hidden = false; imgNote.textContent = "图片加载失败，可点击右上角「新窗口打开」或「下载」。"; });
        body.appendChild(img);
        body.appendChild(imgNote);
      } else if (kind === "video") {
        body.classList.add("is-media");
        var video = A.el("video", "artifact-video");
        video.controls = true;
        video.playsInline = true;
        video.preload = "metadata";
        video.src = data.url;
        video.setAttribute("data-h2a-artifact-video", "");
        var vNote = A.el("div", "artifact-note", "");
        vNote.hidden = true;
        video.addEventListener("error", function () { vNote.hidden = false; vNote.textContent = "浏览器无法直接播放此视频（编码或容器不支持），可点击右上角「新窗口打开」或「下载」后用本地播放器查看。"; });
        body.appendChild(video);
        body.appendChild(vNote);
      } else if (kind === "audio") {
        body.classList.add("is-media");
        var audio = A.el("audio", "artifact-audio");
        audio.controls = true;
        audio.src = data.url;
        body.appendChild(audio);
        body.appendChild(A.el("div", "artifact-note", data.name || "音频"));
      } else if (kind === "pdf") {
        body.classList.add("is-pdf");
        var frame = A.el("iframe", "artifact-pdf");
        frame.src = data.url;
        frame.title = data.name || "PDF";
        body.appendChild(frame);
      } else if (kind === "text") {
        body.classList.add("is-text");
        var wrap = A.el("div", "artifact-text-wrap");
        wrap.appendChild(A.el("div", "artifact-loading", "正在读取文本…"));
        body.appendChild(wrap);
        var lower = String(data.name || "").toLowerCase();
        var isMd = lower.slice(-3) === ".md" || lower.slice(-9) === ".markdown";
        fetch(data.url, { credentials: "same-origin" }).then(function (resp) {
          if (!resp.ok) throw new Error("读取失败（" + resp.status + "）");
          return resp.text();
        }).then(function (text) {
          if (state.artifactOpenPath !== path || state.artifactReqId !== shell.reqId) return;
          A.clear(wrap);
          if (isMd) {
            var md = A.el("div", "artifact-md msg-markdown");
            A.markdown(md, text);
            wrap.appendChild(md);
          } else {
            var codeBox = A.el("div", "artifact-code");
            var editor = null;
            if (window.H2AEditor) {
              var textarea = A.el("textarea", "artifact-code-input");
              textarea.value = text;
              textarea.readOnly = true;
              textarea.setAttribute("aria-label", (data.name || "文件") + " 代码预览");
              codeBox.appendChild(textarea);
              wrap.classList.add("is-code");
              wrap.appendChild(codeBox);
              try {
                editor = window.H2AEditor.create(textarea, {
                  language: data.language || "text",
                  readOnly: true,
                  value: text
                });
              } catch (err) {
                editor = null;
              }
              if (editor && editor.cm) {
                editor.cm.setOption("readOnly", true);
                if (window.ResizeObserver) {
                  var resizeObserver = new window.ResizeObserver(function () {
                    try { editor.refresh(); } catch (err) { /* ignore */ }
                  });
                  resizeObserver.observe(codeBox);
                }
              }
            }
            if (!editor) {
              A.clear(wrap);
              wrap.classList.remove("is-code");
              var pre = A.el("pre", "artifact-text");
              var code = A.el("code", "");
              code.textContent = text;
              pre.appendChild(code);
              wrap.appendChild(pre);
            }
          }
        }).catch(function (err) {
          if (state.artifactOpenPath !== path || state.artifactReqId !== shell.reqId) return;
          A.clear(wrap);
          wrap.appendChild(A.el("div", "artifact-note", "文本读取失败：" + ((err && err.message) || "请稍后重试")));
        });
      } else {
        var bin = A.el("div", "artifact-binary");
        bin.appendChild(A.icon(artifactKindIcon(kind), ""));
        bin.appendChild(A.el("div", "artifact-binary-name", data.name || "文件"));
        bin.appendChild(A.el("div", "artifact-binary-meta", fmtArtifactSize(data.size) + " · " + (data.mime || "application/octet-stream")));
        bin.appendChild(A.el("div", "artifact-note", "该格式暂不支持在线预览，可点击右上角「新窗口打开」或「下载」。"));
        body.appendChild(bin);
      }
    }

    function openArtifactPreview(path, trigger, opts) {
      if (!path) return;
      opts = opts || {};
      var inline = !!opts.inline;
      var inlineHost = inline ? opts.host : null;
      if (!inlineHost) inline = false;
      closeStatDialog();
      closeTurnUsage();
      closeArtifactPreview();
      var name = artifactBaseName(path);
      var reqId = state.artifactReqId + 1;
      state.artifactReqId = reqId;
      state.artifactOpenPath = path;
      state.artifactTrigger = trigger || null;
      if (!inline) document.documentElement.classList.add("h2a-artifact-open");
      var scrim = null;
      if (!inline) {
        scrim = A.el("div", "artifact-scrim");
        scrim.setAttribute("data-h2a-artifact-scrim", "");
        scrim.addEventListener("click", closeArtifactPreview);
      }
      var drawer = A.el("aside", "artifact-drawer" + (inline ? " is-inline" : ""));
      drawer.setAttribute("data-h2a-artifact-drawer", "");
      drawer.setAttribute("role", inline ? "region" : "dialog");
      if (!inline) drawer.setAttribute("aria-modal", "true");
      drawer.setAttribute("aria-label", "文件预览");
      drawer.setAttribute("data-path", path);
      var head = A.el("div", "artifact-head");
      var main = A.el("div", "artifact-head-main");
      var title = A.el("div", "artifact-title");
      title.appendChild(A.icon("file", ""));
      title.appendChild(A.el("span", "artifact-name", name));
      var badge = A.el("span", "artifact-badge", "加载中");
      badge.setAttribute("data-h2a-artifact-kind", "");
      title.appendChild(badge);
      main.appendChild(title);
      var meta = A.el("div", "artifact-sub", "正在生成 30 分钟临时链接并复制文件…");
      meta.setAttribute("data-h2a-artifact-meta", "");
      main.appendChild(meta);
      head.appendChild(main);
      var tools = A.el("div", "artifact-tools");
      var open = A.el("a", "artifact-btn");
      open.setAttribute("data-h2a-artifact-open", "");
      open.href = "#";
      open.target = "_blank";
      open.rel = "noopener noreferrer";
      open.title = "在新窗口打开";
      open.hidden = true;
      open.appendChild(A.icon("external", ""));
      open.appendChild(A.el("span", "artifact-btn-label", "新窗口"));
      var dl = A.el("a", "artifact-btn");
      dl.setAttribute("data-h2a-artifact-download", "");
      dl.href = "#";
      dl.title = "下载文件";
      dl.hidden = true;
      dl.appendChild(A.icon("download", ""));
      dl.appendChild(A.el("span", "artifact-btn-label", "下载"));
      var closeBtn = A.el("button", "artifact-btn is-close");
      closeBtn.type = "button";
      closeBtn.setAttribute("data-h2a-artifact-close", "");
      closeBtn.setAttribute("aria-label", "关闭预览");
      closeBtn.title = "关闭预览";
      closeBtn.appendChild(A.icon("close", ""));
      closeBtn.addEventListener("click", closeArtifactPreview);
      tools.appendChild(open); tools.appendChild(dl); tools.appendChild(closeBtn);
      head.appendChild(tools);
      drawer.appendChild(head);
      var body = A.el("div", "artifact-body");
      body.setAttribute("data-h2a-artifact-body", "");
      body.appendChild(A.el("div", "artifact-loading", "正在生成临时链接…"));
      drawer.appendChild(body);
      if (inline) {
        A.clear(inlineHost);
        inlineHost.appendChild(drawer);
      } else {
        document.body.appendChild(scrim);
        document.body.appendChild(drawer);
      }
      A.post("/api/files", { action: "artifact", path: path }).then(function (data) {
        if (state.artifactOpenPath !== path || state.artifactReqId !== reqId) return;
        fillArtifact({ drawer: drawer, reqId: reqId }, data);
      }).catch(function (err) {
        if (state.artifactOpenPath !== path || state.artifactReqId !== reqId) return;
        renderArtifactError({ drawer: drawer }, path, err);
      });
    }

    function openSideArtifact(path, trigger) {
      if (!path) return;
      openSidebar("files");
      if (!els.sideFileHost) {
        openArtifactPreview(path, trigger);
        return;
      }
      openArtifactPreview(path, trigger, { inline: true, host: els.sideFileHost });
    }

    function changesCard(changes) {
      if (!changes || !Number(changes.total)) return null;
      var files = changes.files || [];
      var open = !!state.changesOpen;
      var wrap = A.el("div", "msg-changes" + (open ? " is-open" : ""));
      wrap.setAttribute("data-h2a-changes", "");
      var head = A.el("button", "msg-changes-head");
      head.type = "button";
      head.title = open ? "收起未提交改动" : "展开未提交改动";
      var ico = A.el("span", "msg-changes-ico");
      ico.appendChild(A.icon("file-text", ""));
      head.appendChild(ico);
      var copy = A.el("span", "msg-changes-copy");
      copy.appendChild(A.el("span", "msg-changes-title", "已编辑 " + Number(changes.total) + " 个文件"));
      var stat = A.el("span", "msg-changes-stat");
      stat.appendChild(A.el("span", "is-add", "+" + fmtChangeNum(changes.additions)));
      stat.appendChild(A.el("span", "is-del", "-" + fmtChangeNum(changes.deletions)));
      copy.appendChild(stat);
      head.appendChild(copy);
      var chev = A.el("span", "msg-changes-chev");
      chev.appendChild(A.icon("chevron-down", ""));
      head.appendChild(chev);
      head.addEventListener("click", function () {
        state.changesOpen = !state.changesOpen;
        hideDiffPop();
        renderMessages(false);
      });
      wrap.appendChild(head);
      var list = A.el("div", "msg-changes-list");
      var shown = open ? files : files.slice(0, 4);
      shown.forEach(function (f) {
        var path = f.path || "";
        var row = A.el("div", "msg-change-file");
        row.setAttribute("role", "button");
        row.setAttribute("tabindex", "0");
        row.setAttribute("data-change-path", path);
        row.setAttribute("aria-label", path + " · +" + Number(f.adds || 0) + " -" + Number(f.dels || 0) + " · 点击查看文件修改详情");
        row.appendChild(A.el("span", "msg-change-path", path));
        var delta = A.el("span", "msg-change-delta");
        delta.setAttribute("data-change-open", path);
        delta.setAttribute("aria-label", "查看 " + path + " 的文件修改详情");
        delta.appendChild(A.el("span", "is-add", "+" + fmtChangeNum(f.adds)));
        delta.appendChild(A.el("span", "is-del", "-" + fmtChangeNum(f.dels)));
        delta.appendChild(A.icon("chevron-right", ""));
        row.appendChild(delta);
        row.addEventListener("click", function () { openDiffDrawer(f); });
        row.addEventListener("keydown", function (event) {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            openDiffDrawer(f);
          }
        });
        row.addEventListener("mouseenter", function () {
          hideDiffPop();
          diffHover.path = path;
          diffHover.timer = window.setTimeout(function () { showDiffPop(row, f); }, 160);
          ensureDiff(path);
        });
        row.addEventListener("mouseleave", function () {
          if (diffHover.path !== path) return;
          if (diffHover.timer) { window.clearTimeout(diffHover.timer); diffHover.timer = null; }
          diffHover.path = "";
          diffHover.hideTimer = window.setTimeout(hideDiffPop, 150);
        });
        list.appendChild(row);
      });
      if (Number(changes.total) > 4) {
        var more = A.el("button", "msg-changes-more", open ? "收起" : "全部 " + Number(changes.total) + " 个文件");
        more.type = "button";
        more.appendChild(A.icon(open ? "chevron-up" : "chevron-down", ""));
        more.addEventListener("click", function () {
          state.changesOpen = !state.changesOpen;
          hideDiffPop();
          renderMessages(false);
        });
        list.appendChild(more);
      }
      wrap.appendChild(list);
      return wrap;
    }

    function assistantNode(text, raw, extraMeta, opts) {
      opts = opts || {};
      var wrap = A.el("div", "msg msg-assistant");
      var body = A.el("div", "msg-body");
      var md = A.el("div", "msg-markdown");
      A.markdown(md, text || "");
      body.appendChild(md);
      if (opts.changes) {
        var card = changesCard(opts.changes);
        if (card) body.appendChild(card);
      }
      var actions = A.el("div", "msg-actions");
      var copyBtn = A.el("button", "msg-icon-btn");
      copyBtn.type = "button";
      copyBtn.title = "复制";
      copyBtn.appendChild(A.icon("copy", ""));
      copyBtn.addEventListener("click", function () {
        A.copy(raw || text || "").then(function () { A.toast("已复制回复", "success"); });
      });
      actions.appendChild(copyBtn);
      if (opts.branchSeq !== undefined && opts.branchSeq !== null) {
        var branchBtn = A.el("button", "msg-icon-btn");
        branchBtn.type = "button";
        branchBtn.title = "从这里分支新对话";
        branchBtn.setAttribute("data-h2a-branch-seq", String(opts.branchSeq));
        branchBtn.appendChild(A.icon("tree", ""));
        branchBtn.addEventListener("click", function () { branchSession(opts.branchSeq).catch(fail); });
        actions.appendChild(branchBtn);
      }
      if (opts.usage) {
        var usageEl = A.el("button", "msg-usage");
        usageEl.type = "button";
        usageEl.setAttribute("data-h2a-turn-usage", "");
        usageEl.setAttribute("aria-haspopup", "dialog");
        usageEl.setAttribute("aria-expanded", "false");
        usageEl.appendChild(A.icon("database", "usage-ico"));
        usageEl.appendChild(A.el("span", "msg-usage-label", "用量 " + fmtTokenCompact(opts.usage.total) + " tok"));
        usageEl.addEventListener("click", function (event) {
          event.stopPropagation();
          if (state.turnUsageTrigger === usageEl) { closeTurnUsage(); return; }
          openTurnUsage(usageEl, opts.usage);
        });
        actions.appendChild(usageEl);
      }
      if (extraMeta) actions.appendChild(A.el("span", "msg-time", extraMeta));
      body.appendChild(actions);
      wrap.appendChild(body);
      return wrap;
    }

    function userNode(text, files, ev) {
      var wrap = A.el("div", "msg msg-user");
      if (ev && ev.data && ev.data.autoResume) {
        var autoTag = A.el("div", "msg-auto-tag");
        var autoMeta = ev.data.resume || {};
        var autoLabel = autoMeta.reason === "restart"
          ? "自动继续 · 重启恢复"
          : ("自动继续 · 第 " + (autoMeta.attempt || 1) + "/" + (autoMeta.maxAttempts || 6) + " 次自动重试");
        autoTag.appendChild(A.icon("sparkles", ""));
        autoTag.appendChild(A.el("span", "", autoLabel));
        wrap.appendChild(autoTag);
      }
      if (ev && ev.data && ev.data.steering) {
        var steerTag = A.el("div", "msg-steer-tag");
        steerTag.appendChild(A.icon("send", ""));
        steerTag.appendChild(A.el("span", "", "补充指令 · 未停止当前轮，模型将在下一步结合调整"));
        wrap.appendChild(steerTag);
      }
      if (files && files.length) {
        var fileRow = A.el("div", "msg-user-files");
        files.forEach(function (f) {
          var pill = A.el("span", "file-pill");
          pill.appendChild(A.icon("file", ""));
          pill.appendChild(A.el("span", "", f.filename || f.name || "附件"));
          fileRow.appendChild(pill);
        });
        wrap.appendChild(fileRow);
      }
      wrap.appendChild(A.el("div", "msg-user-bubble", text || "（仅附件）"));
      var actions = A.el("div", "msg-actions");
      var t = ev ? fmtClock(flowTime(ev)) : "";
      if (t) actions.appendChild(A.el("span", "msg-time", t));
      var copyBtn = A.el("button", "msg-icon-btn");
      copyBtn.type = "button";
      copyBtn.title = "复制";
      copyBtn.appendChild(A.icon("copy", ""));
      copyBtn.addEventListener("click", function () {
        A.copy(text || "").then(function () { A.toast("已复制", "success"); });
      });
      actions.appendChild(copyBtn);
      wrap.appendChild(actions);
      return wrap;
    }

    function subagentNode(agentId, text, data) {
      var wrap = A.el("div", "msg msg-assistant");
      var row = A.el("div", "msg-assistant-row");
      row.appendChild(A.el("span", "msg-avatar", "A"));
      var body = A.el("div", "msg-body");
      var agent = (state.teamAgents || {})[agentId] || {};
      var chip = A.el("div", "agent-chip");
      chip.appendChild(A.el("span", "agent-dot"));
      chip.appendChild(A.el("span", "", (agent.name || "子代理") + (agent.label ? " · " + agent.label : "")));
      if (agentId && state.active) {
        chip.classList.add("is-clickable");
        chip.setAttribute("data-agent-id", agentId);
        chip.title = "点击查看子代理会话";
        chip.addEventListener("click", function () { openAgentView(agentId); });
      }
      body.appendChild(chip);
      var content = A.el("div", "");
      A.markdown(content, text || "");
      body.appendChild(content);
      row.appendChild(body);
      wrap.appendChild(row);
      return wrap;
    }

    function systemNote(iconName, text, tone) {
      var note = A.el("div", "system-note" + (tone ? " is-" + tone : ""));
      note.appendChild(A.icon(iconName || "info", ""));
      note.appendChild(A.el("span", "", text));
      return note;
    }

    function flowTime(ev) {
      var t = Number(ev && (ev.time !== undefined ? ev.time : ev.created_at));
      if (!isFinite(t) || t <= 0) return 0;
      return t > 1e12 ? t / 1000 : t;
    }

    function tsMs(value) {
      var v = Number(value) || 0;
      return v > 1e12 ? v : v * 1000;
    }

    function fmtClock(sec) {
      if (!sec) return "";
      try {
        var d = new Date(sec * 1000);
        return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
      } catch (err) { return ""; }
    }

    function fmtDur(sec) {
      sec = Math.max(0, Math.round(Number(sec) || 0));
      var days = Math.floor(sec / 86400);
      var hours = Math.floor((sec % 86400) / 3600);
      var minutes = Math.floor((sec % 3600) / 60);
      var seconds = sec % 60;
      if (days > 0) return days + "天" + hours + "小时" + minutes + "分" + seconds + "秒";
      if (hours > 0) return hours + "小时" + minutes + "分" + seconds + "秒";
      if (minutes > 0) return minutes + "分" + seconds + "秒";
      return seconds + "秒";
    }

    function fmtTokenCompact(value) {
      var n = Math.max(0, Number(value) || 0);
      if (n < 1000) return String(Math.round(n));
      var scaled = function (x) { return x >= 100 ? String(Math.round(x)) : String(Math.round(x * 10) / 10); };
      if (n < 1000000) return scaled(n / 1000) + "K";
      return scaled(n / 1000000) + "M";
    }

    function fmtTokenExact(value) {
      var digits = String(Math.max(0, Math.round(Number(value) || 0)));
      var out = "";
      for (var i = digits.length; i > 0; i -= 3) out = digits.slice(Math.max(0, i - 3), i) + (out ? "," + out : "");
      return out || "0";
    }

    function fmtCacheHitPct(rate, places) {
      if (rate === null || rate === undefined || !isFinite(Number(rate))) return null;
      // cacheHitRate() 返回 0-100 的百分数（不是 0-1 比例），这里按百分数直接格式化。
      var pct = Math.max(0, Math.min(100, Number(rate)));
      if (pct >= 100) return "100";
      var one = places === 1;
      var rounded = one ? Math.round(pct * 10) / 10 : Math.round(pct);
      if (rounded >= 100) return (Math.floor(pct * 10) / 10).toFixed(1);
      return one ? rounded.toFixed(1) : String(rounded);
    }

    function fmtCtxPct(pct) {
      if (pct === null || pct === undefined || !isFinite(Number(pct))) return null;
      var n = Math.max(0, Number(pct));
      if (n > 0 && n < 10) return (Math.round(n * 10) / 10) + "%";
      return Math.round(n) + "%";
    }

    function fmtStatDuration(ms) {
      var sec = Math.max(0, Number(ms) || 0) / 1000;
      if (sec < 60) return (Math.round(sec * 10) / 10) + "秒";
      var whole = Math.round(sec);
      return Math.floor(whole / 60) + "分" + (whole % 60) + "秒";
    }

    function parseArgs(raw) {
      try {
        var data = typeof raw === "string" ? JSON.parse(raw || "{}") : raw;
        return data && typeof data === "object" ? data : {};
      } catch (err) { return {}; }
    }

    function exitCodeOf(res) {
      var m = /(?:exit code|退出码|exit status)[:\s]+(\d+)/i.exec(String((res && res.text) || ""));
      return m ? Number(m[1]) : null;
    }

    function classifyTool(name, args) {
      var n = String(name || "").toLowerCase();
      args = args || {};
      if (n.indexOf("read_image") >= 0) return { kind: "image", label: "读取图片", icon: "image", summary: String(args.file_path || args.path || "") };
      if (n === "run_code" || n.indexOf("run_code") >= 0) return { kind: "code", label: "代码", icon: "code", summary: String(args.description || "执行 TypeScript 程序"), code: String(args.code || "") };
      if (n === "apply_patch" || n.indexOf("patch") >= 0 || n === "write" || n.indexOf("write") >= 0 || n === "edit" || n.indexOf("edit") >= 0 || n === "create") return { kind: "code", label: "代码", icon: "code", summary: String(args.description || args.file_path || args.path || "修改代码") };
      if (n === "bash" || n === "pwsh" || n === "terminal" || n === "shell" || n.indexOf("bash") >= 0 || n.indexOf("terminal") >= 0) return { kind: "command", label: "运行命令", icon: "terminal", summary: String(args.description || args.command || "运行命令"), command: String(args.command || "") };
      if (n.indexOf("read") >= 0 || n.indexOf("file_read") >= 0) return { kind: "file", label: "读取文件", icon: "file-text", summary: String(args.file_path || args.path || "") };
      if (n.indexOf("glob") >= 0 || n.indexOf("grep") >= 0 || n.indexOf("search") >= 0 || n.indexOf("find") >= 0) return { kind: "search", label: "搜索", icon: "search", summary: String(args.pattern || args.query || args.path || "") };
      if (n.indexOf("web") >= 0 || n.indexOf("fetch") >= 0 || n.indexOf("browser") >= 0) return { kind: "web", label: "网络", icon: "globe", summary: String(args.url || args.query || "") };
      if (n.indexOf("agent") >= 0 || n.indexOf("subagent") >= 0) return { kind: "agent", label: "子智能体", icon: "users", summary: String(args.description || args.task || args.prompt || "") };
      if (n.indexOf("team_task") >= 0) return { kind: "team", label: "团队任务", icon: "users", summary: String(args.subject || args.task_id || "") };
      if (n.indexOf("schedule") >= 0 || n.indexOf("automation") >= 0) return { kind: "schedule", label: "自动化", icon: "clock", summary: String(args.description || args.name || "") };
      if (n.indexOf("mcp__") === 0) return { kind: "mcp", label: "MCP 工具", icon: "plugin", summary: n.replace(/^mcp__[^_]+__/, "") };
      return { kind: "tool", label: n || "工具", icon: toolIcon(n), summary: String(args.description || argsPreview(JSON.stringify(args))) };
    }

    function codeFenceBlock(lang, code) {
      var wrap = A.el("div", "flow-code");
      var fence = String.fromCharCode(96, 96, 96);
      var safeLang = String(lang || "text").replace(/[^A-Za-z0-9+#._-]/g, "") || "text";
      A.markdown(wrap, fence + safeLang + String.fromCharCode(10) + String(code || "") + String.fromCharCode(10) + fence);
      return wrap;
    }

    function imageThumb(src, cls) {
      var img = A.el("img", cls || "flow-img");
      img.loading = "lazy";
      img.alt = "图片";
      img.src = src;
      img.title = "点击放大";
      return img;
    }

    function flowRow(opts) {
      var key = opts.key || ("flow-" + Math.random());
      var openMap = opts.openMap || state.openTools;
      var det = document.createElement("details");
      det.className = "flow-row" + (opts.tone ? " is-" + opts.tone : "") + (opts.badgeTone === "error" ? " is-error" : "");
      det.setAttribute("data-key", key);
      if (openMap[key]) det.open = true;
      var sum = document.createElement("summary");
      sum.className = "flow-summary";
      var ico = A.el("span", "flow-ico");
      ico.appendChild(A.icon(opts.icon || "wrench", ""));
      sum.appendChild(ico);
      var main = A.el("span", "flow-main");
      main.appendChild(A.el("span", "flow-title", opts.label || "工具"));
      main.appendChild(A.el("span", "flow-sep", "·"));
      main.appendChild(A.el("span", "flow-text", opts.summary || ""));
      if (opts.badge) main.appendChild(A.el("span", "flow-badge" + (opts.badgeTone ? " is-" + opts.badgeTone : ""), opts.badge));
      if (opts.aside) main.appendChild(A.el("span", "flow-aside", opts.aside));
      sum.appendChild(main);
      if (opts.summary || opts.tipDesc) {
        sum.setAttribute("data-tip-title", opts.tipTitle || opts.label || "工具");
        sum.setAttribute("data-tip-desc", opts.tipDesc || opts.summary || "");
        if (opts.tipMeta) sum.setAttribute("data-tip-meta", opts.tipMeta);
      }
      det.appendChild(sum);
      var body = A.el("div", "flow-body");
      (opts.content || []).forEach(function (node) { if (node) body.appendChild(node); });
      if (body.firstChild) {
        var chev = A.el("span", "flow-chev");
        chev.appendChild(A.icon("chevron-down", ""));
        sum.appendChild(chev);
        det.appendChild(body);
      }
      det.addEventListener("toggle", function () { openMap[key] = det.open; });
      return det;
    }

    function toolFlowNode(ev, res, opts) {
      opts = opts || {};
      var d = ev.data || {};
      var args = parseArgs(d.arguments);
      var info = classifyTool(d.name, args);
      var key = opts.key || ("tool-" + (d.callId || ev.seq || Math.random()));
      var durMs = Number(opts.durationMs !== undefined ? opts.durationMs : d.durationMs) || 0;
      var durNote = durMs > 0 ? " · 耗时 " + fmtMs(durMs) : "";
      var durAside = durMs > 0 ? fmtMs(durMs) : "";
      var isError = !!(res && res.isError);
      var baseTipMeta = String(d.name || "tool") + (d.callId ? " · " + String(d.callId).slice(0, 14) : "") + (isError ? " · 失败" : (res ? " · 已完成" : " · 运行中")) + durNote;
      var body = [];
      var badge = "";
      var badgeTone = "";
      var summary = info.summary || "";
      if (info.kind === "image") {
        if (res && res.images && res.images.length) {
          res.images.forEach(function (im) { body.push(imageThumb("data:" + (im.mimeType || "image/png") + ";base64," + im.data, "flow-img")); });
        } else if (res && !isError && String(res.text || "").indexOf("<type>image</type>") >= 0) {
          var imagePath = /<path>([^<]+)<\/path>/.exec(String(res.text || ""));
          if (imagePath) body.push(imageThumb(imagePath[1], "flow-img"));
        }
        if (res && res.text && String(res.text).trim()) body.push(codeFenceBlock("text", String(res.text).slice(0, 6000)));
        if (!summary && res && res.text) summary = String(res.text).split(String.fromCharCode(10))[0].slice(0, 120);
        if (isError) { badge = "失败"; badgeTone = "error"; }
        return flowRow({ key: key, icon: info.icon, label: info.label, summary: summary, content: body, badge: badge, badgeTone: badgeTone, tipMeta: baseTipMeta, openMap: opts.openMap, aside: durAside });
      }
      if (info.kind === "code") {
        var code = info.code || args.code || args.patch || args.input || args.content || args.new_string || "";
        if (code) body.push(codeFenceBlock(args.language || (args.patch ? "diff" : (info.code ? "ts" : "text")), String(code).slice(0, 20000)));
        else body.push(codeFenceBlock("json", prettyArgs(d.arguments)));
        if (res && res.text && String(res.text).trim()) body.push(codeFenceBlock("text", String(res.text).slice(0, 12000)));
        if (isError) { badge = "失败"; badgeTone = "error"; }
        return flowRow({ key: key, icon: info.icon, label: info.label, summary: summary, content: body, badge: badge, badgeTone: badgeTone, tipMeta: baseTipMeta, openMap: opts.openMap, aside: durAside });
      }
      if (info.kind === "command") {
        var cmd = info.command || args.command || "";
        if (cmd) body.push(codeFenceBlock("bash", String(cmd).slice(0, 8000)));
        if (res && res.text && String(res.text).trim()) body.push(codeFenceBlock("text", String(res.text).slice(0, 12000)));
        var codeNum = res ? exitCodeOf(res) : null;
        if (isError || (codeNum !== null && codeNum !== 0)) { badge = codeNum !== null ? "退出码 " + codeNum : "失败"; badgeTone = "error"; }
        return flowRow({ key: key, icon: info.icon, label: info.label, summary: summary, content: body, badge: badge, badgeTone: badgeTone, tipMeta: baseTipMeta, openMap: opts.openMap, aside: durAside });
      }
      body.push(codeFenceBlock("json", prettyArgs(d.arguments)));
      if (res && res.images && res.images.length) {
        res.images.forEach(function (im) { body.push(imageThumb("data:" + (im.mimeType || "image/png") + ";base64," + im.data, "flow-img")); });
      }
      if (res && res.text && String(res.text).trim()) body.push(codeFenceBlock("text", String(res.text).slice(0, 10000)));
      if (isError) { badge = "失败"; badgeTone = "error"; }
      return flowRow({ key: key, icon: info.icon, label: info.label, summary: summary, content: body, badge: badge, badgeTone: badgeTone, tipMeta: baseTipMeta, openMap: opts.openMap, aside: durAside });
    }

    function thinkingFlowNode(ev, idx, opts) {
      var text = String((ev.data && ev.data.text) || "");
      var summary = text.replace(/\s+/g, " ").trim().slice(0, 120);
      var body = [];
      if (text) {
        var md = A.el("div", "flow-thinking");
        A.markdown(md, text);
        md.__h2aThinkingSource = text;
        body.push(md);
      }
      return flowRow({ key: (opts && opts.key) || ("think-" + idx), icon: "lightbulb", label: "思考", summary: summary || "思考过程", content: body, tipMeta: "点击展开完整思考内容", openMap: opts && opts.openMap, aside: (opts && opts.aside) || "" });
    }

    function runningRowNode(waiting) {
      var row = A.el("div", "flow-row running-row" + (waiting ? " is-waiting" : ""));
      var ico = A.el("span", "flow-ico running-ico");
      ico.appendChild(A.el("span", "running-spinner"));
      row.appendChild(ico);
      var main = A.el("span", "flow-main");
      var text = A.el("span", "running-text");
      text.appendChild(A.el("span", "flow-title running-title", waiting ? "等待你的确认" : "H2吃白米饭中"));
      text.appendChild(A.el("span", "flow-sep", "·"));
      text.appendChild(A.el("span", "flow-text", "用时 "));
      var el = A.el("span", "running-elapsed", "0秒");
      el.setAttribute("data-h2a-running-elapsed", "1");
      text.appendChild(el);
      text.appendChild(A.el("span", "running-dots", "···"));
      main.appendChild(text);
      row.appendChild(main);
      return row;
    }

    function collectJobs() {
      var map = {};
      state.events.forEach(function (ev) {
        if (ev.type !== "job.registered" && ev.type !== "job.settled") return;
        var d = ev.data || {};
        var id = String(d.jobId || d.id || "");
        if (!id) return;
        var j = map[id] || { id: id, kind: d.kind || "job", label: d.label || "", startedAt: 0, finishedAt: 0, settled: false, status: "running", detail: "", agent: d.agentSessionId || "" };
        if (d.kind) j.kind = String(d.kind);
        if (d.label) j.label = String(d.label);
        if (d.startedAt) j.startedAt = tsMs(d.startedAt);
        if (d.agentSessionId) j.agent = String(d.agentSessionId);
        if (ev.type === "job.settled") {
          j.settled = true;
          j.status = String(d.status || "finished");
          j.finishedAt = d.finishedAt ? tsMs(d.finishedAt) : flowTime(ev) * 1000;
          if (d.detail) j.detail = String(d.detail);
        }
        map[id] = j;
      });
      if (state.dismissedJobs) Object.keys(map).forEach(function (id) { if (map[id].settled && state.dismissedJobs[id]) delete map[id]; });
      state.jobs = map;
    }

    function jobElapsed(job) {
      if (!job || !job.startedAt) return "";
      var end = job.finishedAt || Date.now();
      return fmtDur(Math.max(0, (end - job.startedAt) / 1000));
    }

    function closePopovers() {
      [["subagentsPop", "subagentsChip"], ["jobsPop", "jobsChip"]].forEach(function (pair) {
        var node = els[pair[0]];
        if (node) node.hidden = true;
        var chip = els[pair[1]];
        if (chip) chip.setAttribute("aria-expanded", "false");
      });
    }

    function openPopover(which) {
      var isSub = which === "subagents";
      var node = isSub ? els.subagentsPop : els.jobsPop;
      if (!node) return;
      var wasOpen = !node.hidden;
      closePopovers();
      if (wasOpen) return;
      if (isSub) renderSubagentsPop(); else renderJobsPop();
      node.hidden = false;
      var chip = isSub ? els.subagentsChip : els.jobsChip;
      if (chip) chip.setAttribute("aria-expanded", "true");
    }

    function renderSubagentsPop() {
      var node = els.subagentsPop;
      if (!node) return;
      A.clear(node);
      var scope = currentScope();
      if (scope.isRoot && state.autoLoading) {
        var lhead = A.el("div", "pop-head");
        lhead.appendChild(A.el("strong", "", "子智能体"));
        lhead.appendChild(A.el("span", "pop-sub", "加载中…"));
        node.appendChild(lhead);
        node.appendChild(A.el("div", "pop-empty", "正在补齐全量事件以加载全部子代理名称与状态（已加载 " + (state.events || []).length + " / 共 " + (Number(state.eventsTotal) || "…") + " 条）…"));
        return;
      }
      collectTeam();
      var children = scopeDirectChildren(scope);
      var running = scopeChildrenRunning(children);
      var head = A.el("div", "pop-head");
      head.appendChild(A.el("strong", "", "子智能体"));
      head.appendChild(A.el("span", "pop-sub", (scope.isRoot ? "主会话" : "当前代理 " + scopeLabel(scope)) + " · 直接子代 " + children.length + " 个 · " + running + " 运行中"));
      if (!scope.isRoot) {
        var parentId = String((scope.agent && scope.agent.parent_session_id) || "");
        if (parentId) {
          var up = A.el("button", "pop-link", parentId === String(scope.rootId || "") ? "返回主会话" : "返回上级");
          up.type = "button";
          up.addEventListener("click", function () { closePopovers(); if (parentId === String(scope.rootId || "")) closeAgentView(); else openAgentView(parentId); });
          head.appendChild(up);
        }
      }
      node.appendChild(head);
      if (!children.length) {
        node.appendChild(A.el("div", "pop-empty", "当前代理暂无直接子代（下一代）。子代理会出现在这里，可点击下钻查看；返回上级用面包屑或返回按钮。"));
        return;
      }
      children.forEach(function (child) {
        var team = (state.teamAgents || {})[child.id] || {};
        var cumTok = Number(child.tokensCumulative !== undefined && child.tokensCumulative !== null ? child.tokensCumulative : (team.tokensCumulative !== undefined ? team.tokensCumulative : (child.tokensTotal || team.tokensTotal || 0))) || 0;
        var ownKnown = team.tokensOwn !== undefined || child.tokensOwn !== undefined;
        var ownTok = Number(team.tokensOwn !== undefined ? team.tokensOwn : (child.tokensOwn !== undefined ? child.tokensOwn : (team.tokensTotal || 0))) || 0;
        var childRunning = child.running !== undefined ? agentEffectiveRunning({ running: child.running, status: child.status }) : agentEffectiveRunning(child);
        var childStatusRaw = String(child.status || team.status || "").toLowerCase();
        var statusText = childRunning ? "运行中" : childStatusRaw === "error" ? "出错" : childStatusRaw === "aborted" ? "已中止" : "空闲";
        var row = A.el("button", "pop-row");
        row.type = "button";
        row.setAttribute("data-depth", "1");
        row.setAttribute("data-agent-id", child.id);
        row.setAttribute("data-tokens-cumulative", String(cumTok));
        row.appendChild(A.el("span", "pop-dot" + (childRunning ? " is-running" : (statusText === "出错" || statusText === "已中止") ? " is-error" : "")));
        var copy = A.el("span", "pop-copy");
        copy.appendChild(A.el("span", "pop-title", child.label || child.name || "子智能体"));
        copy.appendChild(A.el("span", "pop-desc", (child.name || team.name || "agent") + " · " + agentModeText(child.mode || team.mode) + " · " + statusText + (team.messages && team.messages.length ? " · " + team.messages.length + " 条消息" : "")));
        row.appendChild(copy);
        var right = A.el("span", "pop-right");
        if (cumTok) right.appendChild(A.el("span", "pop-meta", "累计 " + compactNum(cumTok) + " tok"));
        if (team.startedAt && team.endedAt) right.appendChild(A.el("span", "pop-meta", fmtDur(team.endedAt - team.startedAt)));
        right.appendChild(A.icon("chevron-right", ""));
        row.appendChild(right);
        row.title = "点击下钻查看 " + (child.label || child.name || child.id) + " · 累计 " + fmtTokenExact(cumTok) + " tok" + (ownKnown ? "（自身 " + fmtTokenExact(ownTok) + (cumTok > ownTok ? " + 后代 " + fmtTokenExact(cumTok - ownTok) : "") + "）" : "（含后代）");
        row.addEventListener("click", function () { closePopovers(); openAgentView(child.id); });
        node.appendChild(row);
      });
    }

    function renderJobsPop() {
      var node = els.jobsPop;
      if (!node) return;
      A.clear(node);
      var scope = currentScope();
      if (scope.isRoot && state.autoLoading) {
        var jhead = A.el("div", "pop-head");
        jhead.appendChild(A.el("strong", "", "后台任务"));
        jhead.appendChild(A.el("span", "pop-sub", "加载中…"));
        node.appendChild(jhead);
        node.appendChild(A.el("div", "pop-empty", "正在补齐全量事件以加载全部后台任务（已加载 " + (state.events || []).length + " / 共 " + (Number(state.eventsTotal) || "…") + " 条）…"));
        return;
      }
      var data = ownJobsForScope(scope);
      var dismissed = state.dismissedJobs || {};
      var jobs = data.items.filter(function (j) { return !(j.settled && dismissed[j.id]); });
      var active = jobs.filter(agentJobIsRunning);
      var done = jobs.filter(function (j) { return !agentJobIsRunning(j); }).sort(function (a, b) { return (Number(b.finishedAt) || 0) - (Number(a.finishedAt) || 0); });
      var head = A.el("div", "pop-head");
      head.appendChild(A.el("strong", "", "后台任务"));
      head.appendChild(A.el("span", "pop-sub", (scope.isRoot ? "主会话" : "当前代理 " + scopeLabel(scope)) + " · " + active.length + " 进行中 · " + done.length + " 已结束"));
      if (done.length) {
        var clear = A.el("button", "pop-link", "清空");
        clear.type = "button";
        clear.addEventListener("click", function () {
          done.forEach(function (j) { state.dismissedJobs[j.id] = true; });
          renderJobsPop(); updateHeader();
        });
        head.appendChild(clear);
      }
      node.appendChild(head);
      if (!jobs.length) {
        node.appendChild(A.el("div", "pop-empty", "当前代理名下没有后台任务。后台任务来自 DSH 运行时 job/registered · job/settled 事件（如 bash 后台运行）；这里只显示当前代理自己名下的任务。"));
        return;
      }
      if (active.length) {
        node.appendChild(A.el("div", "pop-section", "进行中"));
        active.forEach(function (j) {
          var row = A.el("div", "pop-row is-static");
          row.appendChild(A.el("span", "pop-dot is-running"));
          var copy = A.el("span", "pop-copy");
          copy.appendChild(A.el("span", "pop-title", j.label || j.kind || "后台任务"));
          copy.appendChild(A.el("span", "pop-desc", (j.kind || "job") + (jobElapsed(j) ? " · " + jobElapsed(j) : "")));
          row.appendChild(copy);
          var right = A.el("span", "pop-right");
          right.appendChild(A.el("span", "pop-meta", "进行中"));
          row.appendChild(right);
          node.appendChild(row);
        });
      }
      if (done.length) {
        node.appendChild(A.el("div", "pop-section", "已结束 " + done.length));
        done.slice(0, 12).forEach(function (j) {
          var row = A.el("div", "pop-row is-static");
          row.appendChild(A.el("span", "pop-dot is-done"));
          var copy = A.el("span", "pop-copy");
          copy.appendChild(A.el("span", "pop-title", j.label || j.kind || "后台任务"));
          copy.appendChild(A.el("span", "pop-desc", (j.kind || "job") + " · " + (j.status || "finished") + " · " + jobElapsed(j)));
          row.appendChild(copy);
          var right = A.el("span", "pop-right");
          right.appendChild(A.el("span", "pop-meta", j.status === "failed" ? "失败" : "已结束"));
          row.appendChild(right);
          node.appendChild(row);
        });
        if (done.length > 12) node.appendChild(A.el("div", "pop-empty", "另有 " + (done.length - 12) + " 个已结束后台任务"));
      }
      node.appendChild(A.el("div", "pop-note", "停止后台任务：在对话中让模型调用 job_kill，或在「轨迹」查看其记录。只统计当前代理自己名下任务。"));
    }

    // ===== Trajectory / Stats shared helpers (DSH-like completeness) =====
    function norm(value) {
      return String(value === undefined || value === null ? "" : value)
        .split(String.fromCharCode(10)).join(" ")
        .split(String.fromCharCode(13)).join(" ")
        .split(String.fromCharCode(9)).join(" ")
        .replace(/ {2,}/g, " ").trim();
    }

    function saneMs(ms) {
      var now = Date.now();
      var lo = Date.UTC(2000, 0, 1);
      var hi = now + 86400000;
      while (ms > hi) ms = ms / 1000;
      while (ms > 0 && ms < lo) ms = ms * 1000;
      return ms;
    }

    function atSec(value) { return saneMs(tsMs(value)) / 1000; }

    function evAt(ev) {
      if (!ev) return 0;
      var d = ev.data || {};
      if (d.at) return atSec(d.at);
      return atSec(flowTime(ev));
    }

    function fmtMs(ms) {
      if (ms === null || ms === undefined || !isFinite(ms) || ms < 0) return "—";
      if (ms < 1000) return Math.round(ms) + " ms";
      if (ms < 60000) return (ms / 1000).toFixed(2) + " s";
      return (ms / 60000).toFixed(2) + " min";
    }

    function padNum(n, w) { return ("000" + Math.round(n)).slice(-w); }

    function fmtStamp(sec) {
      if (!sec) return "—";
      var d = new Date(sec * 1000);
      return padNum(d.getMonth() + 1, 2) + "-" + padNum(d.getDate(), 2) + " " +
        padNum(d.getHours(), 2) + ":" + padNum(d.getMinutes(), 2) + ":" + padNum(d.getSeconds(), 2) + "." + padNum(d.getMilliseconds(), 3);
    }

    function fmtClockMs(sec) {
      if (!sec) return "";
      var d = new Date(sec * 1000);
      return padNum(d.getHours(), 2) + ":" + padNum(d.getMinutes(), 2) + ":" + padNum(d.getSeconds(), 2);
    }

    function cacheHitRate(cacheRead, prompt) {
      return window.H2A && window.H2A.cacheHitRate ? window.H2A.cacheHitRate(cacheRead, prompt) : null;
    }

    function fmtPct(rate) {
      return window.H2A && window.H2A.fmtPct ? window.H2A.fmtPct(rate) : "—";
    }

    function usageOfData(data) {
      var u = (data && data.usage) || {};
      var i = Number(u.inputTokens) || 0, o = Number(u.outputTokens) || 0;
      var cr = u.cacheReadTokens === undefined ? 0 : Number(u.cacheReadTokens) || 0;
      var cw = u.cacheWriteTokens === undefined ? 0 : Number(u.cacheWriteTokens) || 0;
      var tt = (u.totalTokens === undefined || u.totalTokens === null) ? i + o + cr + cw : Number(u.totalTokens) || 0;
      var prompt = i + cr + cw;
      if (!prompt && tt) prompt = Math.max(0, tt - o);
      return {
        input: i, output: o, cacheRead: cr, cacheWrite: cw, total: tt, prompt: Math.max(0, prompt),
        hasCache: u.cacheReadTokens !== undefined || u.cacheWriteTokens !== undefined || cr > 0 || cw > 0,
        hit: cacheHitRate(cr, Math.max(0, prompt))
      };
    }

    function toolShort(name) { return String(name || "tool").replace(/^mcp__[^_]+__/, ""); }

    function agentLabel(id) {
      var info = (state.teamAgents || {})[id];
      if (info && (info.label || info.name)) return String(info.label || info.name);
      return id ? "子智能体 " + String(id).slice(0, 10) : "子智能体";
    }

    function recordGroupOf(evType) {
      if (evType === "user.message") return "user";
      if (evType === "assistant.message" || evType === "thinking.message") return "model";
      if (evType === "tool.call" || evType === "tool.result") return "tool";
      if (evType === "subagent.tool.call" || evType === "subagent.tool.result") return "subtool";
      if (evType.indexOf("subagent.") === 0) return "agent";
      if (evType.indexOf("job.") === 0) return "job";
      if (evType.indexOf("plan.") === 0 || evType.indexOf("goal.") === 0 || evType.indexOf("team.") === 0) return "meta";
      return "";
    }

    function contextRecordsFrom(evs, callNameMap) {
      var rows = [];
      (evs || []).forEach(function (ev) {
        var d = ev.data || {};
        var at = evAt(ev);
        if (ev.type === "user.message" && d.attachments && d.attachments.length) {
          rows.push({
            tag: "上下文", tone: "context", group: "context", at: at,
            title: "用户附件 x" + d.attachments.length,
            text: d.attachments.map(function (a) { return a.filename || a.name || a.mime || "附件"; }).join(" · "),
            raw: JSON.stringify(d.attachments).slice(0, 1200)
          });
        }
        if ((ev.type === "tool.result" || ev.type === "subagent.tool.result") && d.images && d.images.length) {
          var key = ev.type === "subagent.tool.result" ? ((d.agentSessionId || "") + ":" + (d.callId || "")) : (d.callId || "");
          var info = callNameMap[key] || {};
          var label = info.name ? toolShort(info.name) : "图片";
          var path = info.summary || info.path || "";
          rows.push({
            tag: "上下文", tone: "context", group: "context", at: at,
            title: "图片 x" + d.images.length + " · " + label,
            text: path || "读取图片结果已作为上下文注入",
            raw: JSON.stringify(d.images.map(function (img) { return { mimeType: img.mimeType || img.mime, bytes: img.data ? Math.round(String(img.data).length * 0.75) : 0 }; }))
          });
        }
      });
      return rows;
    }

    // ---------- Per-session view state & event paging ----------
    function freshSessionView() {
      return {
        statsView: { totals: true, events: false, delta: false, ctxMode: "latest", expandAll: false, turnFolded: {} },
        statsOpen: {},
        trajFilter: "all",
        trajQuery: "",
        trajFolded: {}
      };
    }
    function sessionViewKey() { return state.active && state.active.id ? String(state.active.id) : "__new__"; }
    function activateSessionView(key) {
      var k = String(key || "__new__");
      state.views = state.views || {};
      if (!state.views[k]) state.views[k] = freshSessionView();
      var v = state.views[k];
      state.currentView = v;
      state.viewKey = k;
      state.statsView = v.statsView;
      state.statsOpen = v.statsOpen;
      state.trajFilter = v.trajFilter;
      state.trajQuery = v.trajQuery;
      return v;
    }
    function currentView() {
      if (!state.currentView || state.viewKey !== sessionViewKey()) return activateSessionView(sessionViewKey());
      return state.currentView;
    }

    var AUTO_FULL_MAX_EVENTS = 12000;
    var AUTO_FULL_MAX_PAGES = 8;
    function updateEarlierBar() {
      var bar = els.earlier;
      if (!bar) return;
      var evs = state.events || [];
      var total = Number(state.eventsTotal) || evs.length;
      var turns = state.turns || [];
      var turnTotal = Math.max(Number(state.turnTotal) || 0, turns.length);
      var loadedTurns = loadedTurnCount();
      var truncated = !!state.eventsTruncated || total > evs.length || !!state.hasEarlier;
      var busyAuto = !!state.autoLoading;
      var allLoaded = !state.hasEarlier && !state.loadingEarlier && !state.loadingAll && !busyAuto && (!state.eventsFirstSeq || state.eventsFirstSeq <= 1);
      var show = !!state.active && !allLoaded && (truncated || state.hasEarlier || state.loadingEarlier || state.loadingAll || busyAuto);
      bar.hidden = !show;
      A.clear(bar);
      if (!show) return;
      var btn = A.el("button", "earlier-btn", busyAuto ? "正在加载全量…" : (state.loadingEarlier ? (state.busyTurn ? "正在加载第 " + state.busyTurn + " 轮…" : "正在加载更早…") : "加载更早"));
      btn.type = "button";
      btn.setAttribute("data-h2a-load-earlier", "1");
      btn.disabled = !!state.loadingEarlier || !!state.loadingAll || busyAuto || !state.hasEarlier;
      btn.addEventListener("click", function () { loadEarlierEvents({ preserve: true }).catch(fail); });
      bar.appendChild(btn);
      if (state.hasEarlier) {
        var allBtn = A.el("button", "earlier-btn earlier-all", busyAuto ? "正在加载全量…" : (state.loadingAll ? "正在加载全部…" : "加载全部（" + (turnTotal || "?") + " 轮）"));
        allBtn.type = "button";
        allBtn.setAttribute("data-h2a-load-all", "1");
        allBtn.disabled = !!state.loadingAll || !!state.loadingEarlier || busyAuto;
        allBtn.addEventListener("click", function () { loadAllEvents().catch(fail); });
        bar.appendChild(allBtn);
      }
      var firstSeq = state.eventsFirstSeq || (evs[0] && evs[0].seq) || 0;
      var lastSeq = evs.length ? evs[evs.length - 1].seq : 0;
      var note;
      if (busyAuto) {
        note = "正在补齐全量事件用于统计/头部/团队/子代理（已加载 " + evs.length + " / 共 " + total + " 条）…";
      } else if (state.hasEarlier) {
        note = state.autoCapped
          ? "已自动加载 " + evs.length + " / 共 " + total + " 条（自动加载上限 " + AUTO_FULL_MAX_EVENTS + " 条）；统计/头部/团队/子代理仅基于已加载范围；点「加载全部」可继续加载剩余事件。"
          : "已加载 " + loadedTurns + " / " + (turnTotal || loadedTurns) + " 轮（" + evs.length + " / 共 " + total + " 条事件，seq " + firstSeq + "-" + lastSeq + "）；统计/头部/团队/子代理仅基于已加载范围；点「加载全部」补齐。";
      } else if (truncated) {
        note = "已加载 " + evs.length + " 条，共 " + total + " 条；统计/头部/团队/子代理基于已加载事件。";
      } else {
        note = "已加载全部 " + (turnTotal || turns.length || loadedTurns || 1) + " 轮 · " + evs.length + " 条事件（统计/头部/团队/子代理已全量）。";
      }
      bar.appendChild(A.el("span", "earlier-note", note));
      applyTip(bar, "全量事件与统计口径", "打开会话会自动补齐全量事件用于统计/头部/团队/子代理（单会话自动上限 " + AUTO_FULL_MAX_EVENTS + " 条）；超出上限会显示截断说明并保留「加载更早/加载全部」；加载过程不打断当前阅读位置。", "统计/头部/团队/子代理基于已加载事件");
    }

    async function loadEarlierEvents(opts) {
      opts = opts || {};
      if (state.loadingEarlier || !state.active || !state.hasEarlier || !state.eventsFirstSeq) return;
      state.autoCapped = false;
      var id = state.active.id;
      state.pinnedTurn = null;
      var before = state.eventsFirstSeq;
      var prevHeight = els.scroll ? els.scroll.scrollHeight : 0;
      var prevTop = els.scroll ? els.scroll.scrollTop : 0;
      state.loadingEarlier = true;
      updateEarlierBar();
      try {
        var data = await A.get("/api/sessions?id=" + encodeURIComponent(id) + "&before=" + encodeURIComponent(before) + "&paging=turns");
        if (!state.active || state.active.id !== id) return;
        var seen = {};
        state.events.forEach(function (ev) { seen[ev.seq] = true; });
        var older = (data.events || []).filter(function (ev) { return ev && !seen[ev.seq]; });
        if (older.length) {
          state.events = older.concat(state.events);
          state.events.sort(function (a, b) { return (a.seq || 0) - (b.seq || 0); });
        }
        state.lastSeq = state.events.reduce(function (max, ev) { return Math.max(max, ev.seq || 0); }, state.lastSeq || 0);
        state.eventsFirstSeq = Number(data.events_first_seq) || (state.events[0] && state.events[0].seq) || before;
        state.hasEarlier = !!data.has_earlier;
        if (data.events_total !== undefined && data.events_total !== null) state.eventsTotal = Number(data.events_total) || state.eventsTotal;
        if (data.events_truncated !== undefined) state.eventsTruncated = !!data.events_truncated;
        if (Array.isArray(data.turns) && data.turns.length) syncTurnsFromData(data);
        else mergeTurnsFromEvents();
        state.loadingEarlier = false;
        updateEarlierBar();
        renderMessages(false);
        if (opts.preserve !== false && !opts.fromJump && state.activeTab === "chat" && els.scroll && prevHeight) {
          var delta = els.scroll.scrollHeight - prevHeight;
          if (delta > 0) els.scroll.scrollTop = prevTop + delta;
        }
        if (state.activeTab === "trajectory") renderTrajectory();
        else if (state.activeTab === "stats") renderStatsPanel();
        updateStats();
        syncTurnRail();
        syncTurnRailActive(false);
      } catch (err) {
        state.loadingEarlier = false;
        updateEarlierBar();
        throw err;
      }
    }

    // ---------- Runtime event rows (approval / question / error / compaction / context) ----------
    var EVENT_KIND_LABEL = { tool: "工具", agent: "子智能体", subtool: "子工具", context: "上下文", job: "后台", approval: "审批", question: "提问", error: "错误", compaction: "压缩", meta: "事件" };
    var APPROVAL_OUTCOME = { "allowed-once": "允许一次", "allowed": "允许", "rejected": "拒绝", "expired": "已过期", "cancelled": "已取消", "session": "本会话允许" };
    function approvalOutcome(outcome) { return APPROVAL_OUTCOME[String(outcome || "")] || String(outcome || "未知"); }
    function firstQuestionText(questions) {
      if (!Array.isArray(questions) || !questions.length) return "";
      var q = questions[0];
      if (typeof q === "string") return q;
      if (!q || typeof q !== "object") return String(q || "");
      return String(q.question || q.text || q.header || q.prompt || q.label || q.title || "");
    }
    function rawDataOf(d) {
      if (d && typeof d.raw === "string") {
        try { var parsed = JSON.parse(d.raw); if (parsed && typeof parsed === "object") return parsed; } catch (err) { /* ignore */ }
        return { text: d.raw };
      }
      if (d && d.raw && typeof d.raw === "object") return d.raw;
      return {};
    }
    function genericEventText(d) {
      if (!d || typeof d !== "object") return "";
      var bits = [];
      ["provider", "model", "name", "toolName", "status", "reason", "kind", "mode", "preset", "cwd", "id"].forEach(function (k) {
        if (d[k] !== undefined && d[k] !== null && d[k] !== "") bits.push(k + "=" + String(d[k]).slice(0, 60));
      });
      if (d.shadowedTokenCount !== undefined) bits.push("shadowed=" + d.shadowedTokenCount);
      if (d.retry !== undefined) bits.push("retry=" + d.retry);
      if (d.attempt !== undefined) bits.push("attempt=" + d.attempt);
      if (d.error) bits.push("error=" + String(d.error).slice(0, 120));
      if (!bits.length && d.raw) return norm(typeof d.raw === "string" ? d.raw : JSON.stringify(d.raw)).slice(0, 200);
      return bits.join(" · ");
    }
    function runtimeEventRow(ev, at) {
      var t = String((ev && ev.type) || "");
      var d0 = (ev && ev.data) || {};
      var d = d0;
      if (t.indexOf("compaction") === 0 || t.indexOf("context.") === 0 || t.indexOf("request.") === 0 || t.indexOf("system.") === 0 || t.indexOf("model.") === 0) {
        var rd = rawDataOf(d0);
        if (Object.keys(rd).length) {
          d = {};
          Object.keys(rd).forEach(function (k) { d[k] = rd[k]; });
          Object.keys(d0).forEach(function (k) { if (k !== "raw") d[k] = d0[k]; });
        }
      }
      if (t === "approval.request" || t === "approval.asked") {
        return { kind: "approval", at: at, name: "审批请求", text: (d.toolName || "工具") + (d.core ? " · 核心操作" : " · 单次授权") + (d.reason ? " · " + norm(d.reason).slice(0, 120) : ""), full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t === "approval.decided") {
        return { kind: "approval", at: at, name: "审批结果", text: approvalOutcome(d.outcome) + (d.scope === "session" ? "（本会话）" : "") + (d.toolName ? " · " + d.toolName : "") + (d.id ? " · " + d.id : ""), full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t === "approval.auto" || t === "approval.auto_allowed") {
        var autoTag = d.core === false && d.permission === "danger-full-access" ? "完全权限自动同意" : "核心授权";
        return { kind: "approval", at: at, name: "自动允许", text: (d.toolName || d.tool || "工具") + (d.reason ? " · " + norm(d.reason).slice(0, 110) : "") + " · " + autoTag, full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t === "approval.auto_rejected") {
        return { kind: "approval", at: at, name: "自动拒绝", text: (d.toolName || "工具") + (d.unattended ? " · 未值守" : "") + (d.reason ? " · " + norm(d.reason).slice(0, 110) : ""), full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t === "approval.policy") {
        return { kind: "approval", at: at, name: "审批策略", text: genericEventText(d) || "审批策略判定", full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t === "question.request") {
        var qs = d.questions || [];
        var q0 = firstQuestionText(qs);
        return { kind: "question", at: at, name: "提问", text: (qs.length || 1) + " 个问题" + (q0 ? " · " + q0.slice(0, 150) : ""), full: JSON.stringify(d0).slice(0, 1600) };
      }
      if (t === "question.answered") {
        return { kind: "question", at: at, name: "已回答", text: d.cancelled ? "已取消 / 未回答" : "已收到回答" + (d.answer ? " · " + norm(typeof d.answer === "string" ? d.answer : JSON.stringify(d.answer)).slice(0, 120) : ""), full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t === "question.auto_cancelled") {
        return { kind: "question", at: at, name: "提问取消", text: "未值守自动取消 · " + ((d.questions && d.questions.length) || 1) + " 个问题", full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t.indexOf("question.") === 0) {
        return { kind: "question", at: at, name: "提问事件", text: genericEventText(d) || t, full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t === "run.error") {
        return { kind: "error", at: at, name: "运行错误", text: norm(d.message || d.error || "未知错误").slice(0, 240), full: JSON.stringify(d0).slice(0, 1600) };
      }
      if (t === "run.cancelled") {
        return { kind: "error", at: at, name: "运行取消", text: "原因 " + String(d.reason || "user") + (d.unattended ? " · 未值守" : ""), full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t === "turn.end" && (d.error || (d.reason && d.reason !== "completed"))) {
        return { kind: "error", at: at, name: "回合错误", text: String(d.reason || "error") + (d.error ? " · " + norm(d.error).slice(0, 200) : ""), full: JSON.stringify(d0).slice(0, 1600) };
      }
      if (t === "compaction" || t.indexOf("compaction.") === 0 || t.indexOf("compaction/") === 0 || t.indexOf("context.compact") === 0) {
        var bits = [];
        if (d.shadowedTokenCount !== undefined) bits.push("压缩 " + compactNum(d.shadowedTokenCount) + " tok");
        if (d.summaryChars !== undefined) bits.push("摘要 " + compactNum(d.summaryChars) + " 字符");
        if (d.tokensBefore !== undefined && d.tokensAfter !== undefined) bits.push("上下文 " + compactNum(d.tokensBefore) + " → " + compactNum(d.tokensAfter));
        if (d.before !== undefined && d.after !== undefined) bits.push("上下文 " + compactNum(d.before) + " → " + compactNum(d.after));
        if (t.indexOf("summary") >= 0) {
          var stxt = typeof d0.raw === "string" ? d0.raw : String(d.summary || d.text || "");
          if (stxt) bits.push("摘要 " + compactNum(stxt.length) + " 字符");
        }
        if (t.indexOf("prune") >= 0) bits.push("裁剪");
        var cname = t.indexOf("summary") >= 0 ? "压缩摘要" : t.indexOf("prune") >= 0 ? "上下文裁剪" : t.indexOf("end") >= 0 ? "压缩结束" : t.indexOf("start") >= 0 ? "压缩开始" : "上下文压缩";
        return { kind: "compaction", at: at, name: cname, text: bits.length ? bits.join(" · ") : (genericEventText(d) || "上下文压缩"), full: JSON.stringify(d0).slice(0, 2000) };
      }
      if (t === "request.context") {
        return { kind: "context", at: at, name: "请求上下文", text: (d.provider || "—") + " / " + (d.model || "—") + (d.contextWindow ? " · 窗口 " + compactNum(d.contextWindow) : ""), full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t === "request.header") {
        var hb = [];
        ["provider", "model", "preset", "mode", "cwd"].forEach(function (k) { if (d[k]) hb.push(k + "=" + String(d[k]).slice(0, 50)); });
        if (d.toolCount !== undefined) hb.push("tools=" + d.toolCount);
        return { kind: "context", at: at, name: "请求头", text: hb.join(" · ") || genericEventText(d) || "请求头", full: JSON.stringify(d0).slice(0, 1600) };
      }
      if (t === "system.message" || t.indexOf("system.") === 0) {
        var sysRaw = typeof d0.raw === "string" ? d0.raw : "";
        return { kind: "context", at: at, name: "系统提示词", text: sysRaw ? "字符 " + compactNum(sysRaw.length) + " · " + genericEventText(d) : (genericEventText(d) || t), full: JSON.stringify(d0).slice(0, 1600) };
      }
      if (t === "model.selection") {
        return { kind: "context", at: at, name: "模型选择", text: genericEventText(d) || t, full: JSON.stringify(d0).slice(0, 1200) };
      }
      if (t.indexOf("llm.") === 0 && t.indexOf("retry") >= 0) {
        return { kind: "context", at: at, name: t.indexOf("started") >= 0 ? "重试开始" : "模型重试", text: genericEventText(d) || t, full: JSON.stringify(d0).slice(0, 1400) };
      }
      if (t.indexOf("request.") === 0 || t.indexOf("context.") === 0 || t.indexOf("model.") === 0) {
        var label = t.indexOf("request.") === 0 ? "请求事件" : t.indexOf("model.") === 0 ? "模型事件" : "上下文事件";
        return { kind: "context", at: at, name: label, text: genericEventText(d) || t, full: JSON.stringify(d0).slice(0, 1600) };
      }
      if (t.indexOf("longrun.") === 0) {
        return { kind: "context", at: at, name: "长任务", text: longrunEventText(ev), full: JSON.stringify(d0).slice(0, 1600) };
      }
      return null;
    }

    // ---------- Trajectory ----------
    function trajRecords() {
      var evs = state.events || [];
      var callMap = {}, subCallMap = {}, callNameMap = {}, toolResults = {}, subToolResults = {};
      var jobRegs = {}, jobSettles = {};
      evs.forEach(function (ev) {
        var d = ev.data || {};
        if (ev.type === "tool.call") {
          callMap[d.callId || ""] = ev;
          var info = classifyTool(d.name, parseArgs(d.arguments));
          callNameMap[d.callId || ""] = { name: d.name, summary: info.summary, kind: info.kind };
        }
        if (ev.type === "tool.result") toolResults[d.callId || ""] = ev;
        if (ev.type === "subagent.tool.call") {
          var k = (d.agentSessionId || "") + ":" + (d.callId || "");
          subCallMap[k] = ev;
          var info2 = classifyTool(d.name, parseArgs(d.arguments));
          callNameMap[k] = { name: d.name, summary: info2.summary, kind: info2.kind };
        }
        if (ev.type === "subagent.tool.result") subToolResults[(d.agentSessionId || "") + ":" + (d.callId || "")] = ev;
        if (ev.type === "job.registered") { var jr = String(d.jobId || d.id || ""); if (jr) jobRegs[jr] = ev; }
        if (ev.type === "job.settled") { var js = String(d.jobId || d.id || ""); if (js) jobSettles[js] = ev; }
      });
      var records = [];
      var turnNo = 0;
      var turnStarts = [];
      function pushRec(rec) {
        rec.turn = Number(rec.turn) || turnNo || 1;
        records.push(rec);
      }
      evs.forEach(function (ev) {
        var d = ev.data || {};
        var at = evAt(ev);
        if (ev.type === "user.message") {
          turnNo += 1;
          turnStarts.push({ no: turnNo, at: at });
        } else if (ev.type === "turn.start") {
          if (Number(d.turn)) turnNo = Math.max(turnNo, Number(d.turn));
          if (!turnStarts.length || turnStarts[turnStarts.length - 1].no !== (turnNo || 1)) turnStarts.push({ no: turnNo || 1, at: at });
        }
        var curTurn = Number(d.turn) || turnNo || 1;
        var curStep = Number(d.step) || 0;
        var rt = runtimeEventRow(ev, at);
        if (rt) {
          var rgroup = rt.kind === "error" ? "error" : (rt.kind === "approval" || rt.kind === "question") ? "approval" : rt.kind === "compaction" ? "compaction" : "context";
          var rtag = rt.kind === "error" ? "错误" : rt.kind === "question" ? "提问" : rt.kind === "approval" ? "审批" : rt.kind === "compaction" ? "压缩" : "上下文";
          pushRec({ tag: rtag, tone: rt.kind === "error" ? "error" : (rt.kind === "approval" || rt.kind === "question") ? "approval" : rt.kind === "compaction" ? "compaction" : "context", group: rgroup, at: at, turn: curTurn, step: curStep, title: rt.name, text: rt.text, raw: rt.full || rt.text, isError: rt.kind === "error", kindLabel: rt.name });
          return;
        }
        if (ev.type === "user.message") {
          var utxt = String(d.text || "");
          var atts = Array.isArray(d.attachments) ? d.attachments : [];
          pushRec({ tag: "用户", tone: "info", group: "user", at: at, turn: curTurn, step: curStep, text: utxt || (atts.length ? "（仅附件）" : ""), raw: utxt, title: d.unattended ? "自动化触发" : "", kindLabel: "用户消息" });
        } else if (ev.type === "thinking.message") {
          var th = String(d.text || "");
          if (th) pushRec({ tag: "思考", tone: "think", group: "model", at: at, turn: curTurn, step: curStep, text: th, raw: th, title: "", kindLabel: "思考" });
        } else if (ev.type === "assistant.message") {
          var atx = String(d.text || "");
          if (atx) pushRec({ tag: "助手", tone: "assistant", group: "model", at: at, turn: curTurn, step: curStep, text: atx, raw: atx, title: "", kindLabel: "助手回复" });
        } else if (ev.type === "tool.call") {
          var res = toolResults[d.callId || ""] || null;
          var args = parseArgs(d.arguments);
          var info = classifyTool(d.name, args);
          var rdata = res ? (res.data || {}) : {};
          var durMs = res ? Math.max(0, (evAt(res) - at) * 1000) : null;
          var body = String(d.name || "tool") + " " + JSON.stringify(args).slice(0, 500);
          if (res) body += " → " + norm(rdata.text || "").slice(0, 700) + (rdata.isError ? " [失败]" : "");
          pushRec({
            tag: info.label, tone: info.kind === "image" ? "image" : info.kind === "code" ? "code" : "tool", group: "tool",
            at: at, endAt: res ? evAt(res) : 0, durationMs: durMs, turn: curTurn, step: curStep, title: info.summary || "",
            text: body, raw: "工具：" + String(d.name || "") + String.fromCharCode(10) + "参数：" + String(d.arguments || "") + (res ? String.fromCharCode(10) + "结果：" + String(rdata.text || "") : ""),
            isError: !!(rdata.isError), running: !res, kindLabel: "工具调用"
          });
        } else if (ev.type === "tool.result") {
          if (!callMap[d.callId || ""]) {
            pushRec({ tag: "工具", tone: "tool", group: "tool", at: at, turn: curTurn, step: curStep, text: norm(d.text || "").slice(0, 700), raw: String(d.text || ""), isError: !!d.isError, kindLabel: "工具结果" });
          }
        } else if (ev.type === "subagent.usage") {
          var cu = usageOfData(d);
          var tm = d.timing || {};
          var bits = ["Token " + compactNum(cu.total) + "（↑" + compactNum(cu.prompt) + " ↓" + compactNum(cu.output) + "）"];
          if (cu.hasCache) bits.push("缓存命中 " + fmtPct(cu.hit));
          if (tm.firstAt && d.at) bits.push("首 token " + fmtMs(Math.max(0, atSec(tm.firstAt) - atSec(d.at))));
          pushRec({ tag: "子智能体", tone: "agent", group: "agent", at: at, turn: curTurn, step: curStep, title: agentLabel(d.agentSessionId), text: "模型调用 · " + bits.join(" · "), raw: "step " + String(d.step || "—") + " · " + bits.join(" · "), kindLabel: "子智能体模型调用" });
        } else if (ev.type === "subagent.message") {
          var stxt = String(d.text || "");
          if (stxt) pushRec({ tag: "子智能体", tone: "agent", group: "agent", at: at, turn: curTurn, step: curStep, title: agentLabel(d.agentSessionId), text: stxt, raw: stxt, kindLabel: "子智能体输出" });
        } else if (ev.type === "subagent.thinking") {
          var sth = String(d.text || "");
          if (sth) pushRec({ tag: "子智能体", tone: "agent", group: "agent", at: at, turn: curTurn, step: curStep, title: agentLabel(d.agentSessionId) + " · 思考", text: sth, raw: sth, kindLabel: "子智能体思考" });
        } else if (ev.type === "subagent.tool.call") {
          var k2 = (d.agentSessionId || "") + ":" + (d.callId || "");
          var sres = subToolResults[k2] || null;
          var sargs = parseArgs(d.arguments);
          var sinfo = classifyTool(d.name, sargs);
          var sdata = sres ? (sres.data || {}) : {};
          var sbody = String(d.name || "tool") + " " + JSON.stringify(sargs).slice(0, 420);
          if (sres) sbody += " → " + norm(sdata.text || "").slice(0, 600) + (sdata.isError ? " [失败]" : "");
          pushRec({
            tag: sinfo.label, tone: "subtool", group: "subtool", at: at, endAt: sres ? evAt(sres) : 0,
            durationMs: sres ? Math.max(0, (evAt(sres) - at) * 1000) : null, turn: curTurn, step: curStep,
            title: agentLabel(d.agentSessionId) + " · " + (sinfo.summary || toolShort(d.name)),
            text: sbody, raw: "子工具：" + String(d.name || "") + String.fromCharCode(10) + "参数：" + String(d.arguments || "") + (sres ? String.fromCharCode(10) + "结果：" + String(sdata.text || "") : ""),
            isError: !!sdata.isError, running: !sres, kindLabel: "子工具调用"
          });
        } else if (ev.type === "subagent.tool.result") {
          if (!subCallMap[(d.agentSessionId || "") + ":" + (d.callId || "")]) {
            pushRec({ tag: "子工具", tone: "subtool", group: "subtool", at: at, turn: curTurn, step: curStep, title: agentLabel(d.agentSessionId), text: norm(d.text || "").slice(0, 600), raw: String(d.text || ""), isError: !!d.isError, kindLabel: "子工具结果" });
          }
        } else if (ev.type === "subagent.start" || ev.type === "subagent.catalog" || ev.type === "subagent.status" || ev.type === "subagent.turn.end") {
          var info3 = (state.teamAgents || {})[d.agentSessionId || ""] || {};
          var label = info3.label || info3.name || d.name || d.label || d.agentSessionId || "";
          var desc = ev.type === "subagent.start" ? "启动子智能体" : ev.type === "subagent.catalog" ? "登记子智能体" : ev.type === "subagent.status" ? "状态 " + String(d.status || "") : "结束 · " + String(d.reason || d.status || "");
          pushRec({ tag: "子智能体", tone: "agent", group: "agent", at: at, turn: curTurn, step: curStep, title: label ? "子智能体 " + label : "", text: desc, raw: desc, kindLabel: desc });
        } else if (ev.type === "job.registered") {
          var jid = String(d.jobId || d.id || "");
          var settle = jobSettles[jid];
          var settleAt = settle ? evAt(settle) : 0;
          var settleData = settle ? (settle.data || {}) : {};
          pushRec({ tag: "后台任务", tone: "job", group: "job", at: at, endAt: settleAt, durationMs: settleAt ? Math.max(0, (settleAt - at) * 1000) : null, turn: curTurn, running: !settle, title: d.label || d.kind || "后台任务", text: "注册 " + jid + " · " + String(d.kind || "job") + (settle ? " → " + String(settleData.status || "结束") : " · 进行中"), raw: JSON.stringify(d).slice(0, 800), kindLabel: settle ? "后台任务" : "后台任务（进行中）" });
        } else if (ev.type === "job.settled") {
          var jid2 = String(d.jobId || d.id || "");
          var reg = jobRegs[jid2];
          var regAt = reg ? evAt(reg) : 0;
          pushRec({ tag: "后台任务", tone: "job", group: "job", at: at, endAt: at, durationMs: regAt ? Math.max(0, (at - regAt) * 1000) : null, turn: curTurn, title: d.label || d.kind || "后台任务", text: "结束 " + jid2 + " · " + String(d.status || "") + (d.detail ? " · " + norm(d.detail).slice(0, 180) : ""), raw: String(d.detail || JSON.stringify(d)).slice(0, 800), kindLabel: "后台任务结束" });
        } else if (ev.type.indexOf("plan.") === 0 || ev.type.indexOf("goal.") === 0 || ev.type.indexOf("team.") === 0) {
          var g = ev.type.split(".")[0];
          pushRec({ tag: g === "team" ? "团队" : g === "plan" ? "计划" : "目标", tone: "info", group: "meta", at: at, turn: curTurn, step: curStep, text: JSON.stringify(d).slice(0, 400), raw: JSON.stringify(d), kindLabel: ev.type });
        }
      });
      var ptc = collectPtcMap();
      Object.keys(ptc.byRoot).forEach(function (root) {
        ptc.byRoot[root].forEach(function (item) {
          var info = classifyTool(item.name, parseArgs(item.arguments));
          var args = parseArgs(item.arguments);
          var body = String(item.name || "tool") + " " + JSON.stringify(args).slice(0, 420);
          var rtext = item.result ? item.result.text || "" : "";
          if (item.result) body += " → " + norm(rtext).slice(0, 600) + (item.result.isError ? " [失败]" : "");
          records.push({
            tag: info.label, tone: "subtool", group: "subtool",
            at: item.startedAt || item.finishedAt || 0, endAt: item.finishedAt || 0,
            durationMs: item.startedAt && item.finishedAt ? Math.max(0, (item.finishedAt - item.startedAt) * 1000) : null,
            title: (info.summary || "") + " · 子调用" + (item.depth ? " L" + (item.depth + 1) : ""),
            text: body,
            raw: "子调用：" + String(item.name || "") + String.fromCharCode(10) + "参数：" + String(item.arguments || "") + (item.result ? String.fromCharCode(10) + "结果：" + String(rtext) : ""),
            isError: !!(item.result && item.result.isError),
            isSubCall: true, depth: item.depth || 0, kindLabel: "子调用"
          });
        });
      });
      var ctx = contextRecordsFrom(evs, callNameMap);
      ctx.forEach(function (r) {
        var tn = 1;
        turnStarts.forEach(function (ts) { if (ts.at && r.at && ts.at <= r.at + 1.5) tn = ts.no; });
        r.turn = tn;
      });
      var all = records.concat(ctx);
      if (state.running) {
        var lastEv = null;
        for (var i = evs.length - 1; i >= 0; i--) { if (evs[i].type !== "run.start" && evs[i].type !== "turn.start") { lastEv = evs[i]; break; } }
        var waitText = "正在运行，等待模型或工具返回…";
        if (lastEv && lastEv.type === "tool.call") waitText = "正在运行工具：" + String((lastEv.data || {}).name || "tool");
        else if (lastEv && lastEv.type === "approval.request") waitText = "等待审批确认…";
        else if (lastEv && lastEv.type === "question.request") waitText = "等待回答…";
        var lastAt = evs.length ? evAt(evs[evs.length - 1]) : 0;
        all.push({ tag: "运行中", tone: "running", group: "running", at: Math.max(lastAt || 0, Date.now() / 1000), turn: turnNo || 1, title: "运行中", text: waitText, raw: waitText, kindLabel: "运行中", isRunning: true });
      }
      all.sort(function (a, b) { return (a.at || 0) - (b.at || 0); });
      return all;
    }

    function trajLaneBlocks(records, evs) {
      var blocks = { input: [], model: [], tool: [], sub: [], context: [], job: [] };
      var firstAt = 0, lastAt = 0;
      function add(lane, at, endAt, tip) {
        if (!at) return;
        if (!firstAt || at < firstAt) firstAt = at;
        var e = endAt && endAt > at ? endAt : at;
        if (e > lastAt) lastAt = e;
        blocks[lane].push({ at: at, endAt: e, tip: tip });
      }
      records.forEach(function (r) {
        if (r.group === "user") add("input", r.at, 0, "用户消息");
        else if (r.group === "context") add("context", r.at, 0, r.kindLabel || "上下文");
        else if (r.group === "compaction") add("context", r.at, 0, r.kindLabel || "压缩");
        else if (r.group === "approval") add("context", r.at, 0, r.kindLabel || "审批/提问");
        else if (r.group === "tool") add("tool", r.at, r.endAt, r.kindLabel || "工具");
        else if (r.group === "subtool") add("sub", r.at, r.endAt, r.kindLabel || "子工具");
        else if (r.group === "job") add("job", r.at, r.endAt, r.kindLabel || "后台任务");
      });
      (evs || []).forEach(function (ev) {
        var d = ev.data || {};
        var at = evAt(ev);
        if (ev.type === "assistant.usage") {
          var first = d.timing && d.timing.firstAt ? atSec(d.timing.firstAt) : at;
          var last = d.timing && d.timing.lastAt ? atSec(d.timing.lastAt) : at;
          add("model", first || at, last || at, "模型调用");
        } else if (ev.type === "subagent.usage") {
          var f2 = d.timing && d.timing.firstAt ? atSec(d.timing.firstAt) : at;
          var l2 = d.timing && d.timing.lastAt ? atSec(d.timing.lastAt) : at;
          add("sub", f2 || at, l2 || at, "子智能体模型调用");
        } else if (ev.type === "thinking.message" || ev.type === "assistant.message") {
          add("model", at, 0, ev.type === "thinking.message" ? "思考" : "回复");
        }
      });
      return { blocks: blocks, firstAt: firstAt, lastAt: lastAt };
    }

    function trajFiltered() {
      var q = String(state.trajQuery || "").toLowerCase();
      var f = state.trajFilter || "all";
      return trajRecords().filter(function (it) {
        if (f !== "all" && it.group !== f) return false;
        if (!q) return true;
        return (it.tag + " " + (it.title || "") + " " + (it.text || "") + " " + (it.raw || "")).toLowerCase().indexOf(q) >= 0;
      });
    }

    function trajRecordNode(it) {
      var row = A.el("div", "traj-item" + (it.isError ? " is-error" : "") + (it.isRunning ? " is-running" : "") + (it.running ? " is-pending" : "") + (it.isSubCall ? " is-subcall" : ""));
      if (it.isSubCall) row.style.marginLeft = (12 + (Number(it.depth) || 0) * 14) + "px";
      row.setAttribute("data-traj-group", it.group || "");
      if (it.turn) row.setAttribute("data-traj-turn", String(it.turn));
      if (it.at) row.setAttribute("data-at", String(Math.round(it.at * 1000)));
      row.appendChild(A.el("span", "traj-time", it.at ? fmtClockMs(it.at) : "—"));
      row.appendChild(A.el("span", "traj-badge is-" + (it.tone || "info"), it.tag));
      var body = A.el("div", "traj-copy");
      if (it.title) body.appendChild(A.el("span", "traj-title", it.title));
      var preview = norm(it.text || "").slice(0, 420);
      if (preview) body.appendChild(A.el("span", "traj-text", preview));
      var full = it.raw || it.text || "";
      if (full && norm(full).length > preview.length + 20) {
        row.classList.add("is-expandable");
        var more = A.el("button", "traj-expand", "展开");
        more.type = "button";
        more.addEventListener("click", function (ev) {
          ev.stopPropagation();
          var open = row.classList.toggle("is-open");
          more.textContent = open ? "收起" : "展开";
          body.querySelector(".traj-text").textContent = open ? String(full).slice(0, 4000) : preview;
        });
        row.addEventListener("click", function () { if (window.getSelection && String(window.getSelection()).length) return; more.click(); });
        body.appendChild(more);
      }
      row.appendChild(body);
      if (it.running || it.isRunning) row.appendChild(A.el("span", "traj-duration is-running", it.isRunning ? "运行中" : "进行中"));
      else if (it.durationMs !== null && it.durationMs !== undefined) row.appendChild(A.el("span", "traj-duration", fmtMs(it.durationMs)));
      return row;
    }

    function trajBandMeta() {
      var st = computeStats();
      var req = 0;
      var steps = [];
      (state.events || []).forEach(function (ev) {
        if (ev.type === "step.start") {
          var d = ev.data || {};
          req += 1;
          steps.push({ turn: Number(d.turn) || 1, step: Number(d.step) || 1, at: evAt(ev), req: req });
        }
      });
      return { turns: st.turnsDetail || [], steps: steps };
    }

    function trajStepBandNode(turnNo, s) {
      var row = A.el("div", "traj-step-band");
      row.setAttribute("data-traj-step", String(turnNo) + ":" + String(s.step));
      row.appendChild(A.el("span", "traj-step-pill", "请求 #" + s.req + " · 第 " + s.step + " 步开始"));
      row.appendChild(A.el("span", "traj-step-meta", "第 " + turnNo + " 轮" + (s.at ? " · " + fmtStamp(s.at) : "")));
      return row;
    }

    function updateTrajList() {
      var panel = els.panelTrajectory;
      if (!panel) return;
      var listEl = panel.querySelector("[data-h2a-traj-list]");
      if (!listEl) return;
      var items = trajFiltered();
      var view = currentView();
      var q = String(state.trajQuery || "").toLowerCase();
      var f = state.trajFilter || "all";
      A.clear(listEl);
      var countEl = panel.querySelector("[data-h2a-traj-count]");
      if (countEl) countEl.textContent = items.length + " 条";
      if (!items.length) {
        listEl.appendChild(A.el("div", "traj-empty", state.trajQuery ? "没有匹配的轨迹事件，试试清空搜索或切换筛选。" : "当前筛选下没有事件。"));
        return;
      }
      var meta = trajBandMeta();
      var turnMap = {};
      meta.turns.forEach(function (t) { turnMap[String(t.no)] = t; });
      var groups = {}, order = [];
      items.forEach(function (it) {
        var tn = String(it.turn || 1);
        if (!groups[tn]) { groups[tn] = []; order.push(tn); }
        groups[tn].push(it);
      });
      order.sort(function (a, b) { return (Number(a) || 0) - (Number(b) || 0); });
      var showSteps = f === "all" && !q && meta.steps.length > 0;
      var stepByTurn = {};
      meta.steps.forEach(function (s) { var k = String(s.turn); (stepByTurn[k] = stepByTurn[k] || []).push(s); });
      order.forEach(function (key) {
        var turnNo = Number(key) || 1;
        var tm = turnMap[key] || { no: turnNo, steps: 0, tools: 0, start: 0, end: 0, trigger: "", error: "" };
        var folded = !!(view.trajFolded && view.trajFolded[key]);
        var band = A.el("div", "traj-turn-band" + (folded ? " is-folded" : "") + (tm.running ? " is-running" : "") + (tm.error ? " has-error" : ""));
        band.setAttribute("data-traj-turn", key);
        var foldBtn = A.el("button", "traj-fold", folded ? "展开" : "收起");
        foldBtn.type = "button";
        foldBtn.setAttribute("aria-expanded", folded ? "false" : "true");
        foldBtn.setAttribute("data-traj-fold", key);
        foldBtn.setAttribute("aria-label", "展开或折叠第 " + turnNo + " 轮");
        foldBtn.addEventListener("click", function () {
          view.trajFolded = view.trajFolded || {};
          view.trajFolded[key] = !view.trajFolded[key];
          updateTrajList();
        });
        band.appendChild(foldBtn);
        band.appendChild(A.el("strong", "", "第 " + turnNo + " 轮"));
        var bits = [];
        if (tm.start) bits.push(fmtStamp(tm.start));
        bits.push((tm.steps || 0) + " 步");
        if (tm.tools) bits.push("工具 " + tm.tools + " 次");
        if (tm.start && tm.end && tm.end > tm.start) bits.push("时长 " + fmtMs((tm.end - tm.start) * 1000));
        if (tm.errors) bits.push("失败 " + tm.errors);
        band.appendChild(A.el("span", "traj-turn-meta", bits.join(" · ")));
        if (tm.running) band.appendChild(A.el("span", "traj-turn-badge is-running", "进行中"));
        if (tm.error) band.appendChild(A.el("span", "traj-turn-badge is-error", "错误"));
        if (tm.trigger) {
          var trig = A.el("span", "traj-turn-trigger", "· " + norm(tm.trigger).slice(0, 60));
          applyTip(trig, "第 " + turnNo + " 轮触发", tm.trigger, "用户输入（截断）");
          band.appendChild(trig);
        }
        listEl.appendChild(band);
        if (folded) return;
        var turnSteps = (stepByTurn[key] || []).slice().sort(function (a, b) { return a.step - b.step; });
        var si = 0;
        groups[key].forEach(function (it) {
          if (showSteps) {
            while (si < turnSteps.length && turnSteps[si].at && it.at && turnSteps[si].at <= it.at + 0.002) {
              listEl.appendChild(trajStepBandNode(turnNo, turnSteps[si]));
              si += 1;
            }
          }
          listEl.appendChild(trajRecordNode(it));
        });
        if (showSteps) {
          while (si < turnSteps.length) { listEl.appendChild(trajStepBandNode(turnNo, turnSteps[si])); si += 1; }
        }
      });
    }

    function renderTrajectory() {
      var panel = els.panelTrajectory;
      if (!panel) return;
      collectTeam(); collectJobs();
      A.clear(panel);
      var stats = computeStats();
      var records = trajRecords();
      var evs = state.events || [];
      var range = trajLaneBlocks(records, evs);
      var wrap = A.el("div", "traj-wrap");
      var head = A.el("div", "traj-head");
      var metrics = A.el("div", "traj-summary");
      var span = range.lastAt && range.firstAt ? Math.max(0, range.lastAt - range.firstAt) : 0;
      var activeMs = stats.activeMs || 0;
      var ctxEvtCount = (stats.runtimeEvents || []).filter(function (e) { return e.kind === "context" || e.kind === "compaction"; }).length;
      metrics.innerHTML = "";
      [
        ["时长", activeMs ? fmtDur(activeMs / 1000) : (span ? fmtDur(span) : "—"), "活跃时长 = Σ轮次时长（首事件→轮末），不含轮间空闲；下方时间线仍按绝对时间轴显示。"],
        ["轮次", String(stats.turns), "轮次按引擎 turn.start / user.message 统计；子智能体调用另计。"],
        ["步骤", String(stats.steps), "根会话步骤（step/start→step/end / assistant.usage）；子智能体模型调用另计。"],
        ["工具调用", String(stats.toolCalls) + (stats.toolErrors ? "（失败 " + stats.toolErrors + "）" : ""), "根工具 + 子工具 call→result；失败按 tool.result.isError。"],
        ["子工具", String(stats.subTools), "子智能体发起的工具调用。"],
        ["子智能体", String(stats.subagents), "subagent.* 事件与团队状态。"],
        ["后台任务", String(stats.jobs), "job.registered / job.settled 事件计数（不受后台任务弹层“已读”影响）。"],
        ["上下文", String((stats.contextCount || 0) + ctxEvtCount), "上下文注入（附件、图片）与 request/context、context.*、压缩等事件。"]
      ].forEach(function (pair) {
        var item = A.el("span", "traj-metric");
        item.appendChild(A.el("span", "traj-metric-label", pair[0]));
        item.appendChild(A.el("strong", "", pair[1]));
        applyTip(item, pair[0], pair[2], "轨迹摘要");
        metrics.appendChild(item);
      });
      head.appendChild(metrics);
      var tools = A.el("div", "traj-tools");
      var search = A.el("input", "traj-search");
      search.type = "search";
      search.placeholder = "搜索轨迹（工具 / 参数 / 文本 / 子智能体）…";
      search.setAttribute("data-h2a-traj-search", "1");
      search.setAttribute("aria-label", "搜索轨迹");
      search.value = state.trajQuery || "";
      tools.appendChild(search);
      var select = document.createElement("select");
      select.className = "traj-filter";
      select.setAttribute("data-h2a-traj-filter", "1");
      select.setAttribute("aria-label", "筛选轨迹类型");
      [["all", "全部事件"], ["user", "用户输入"], ["model", "思考与回复"], ["tool", "工具 / 命令"], ["subtool", "子工具"], ["agent", "子智能体"], ["context", "上下文注入"], ["approval", "审批 / 提问"], ["error", "错误"], ["compaction", "压缩"], ["job", "后台任务"], ["running", "运行中"], ["meta", "计划 / 目标 / 团队"]].forEach(function (pair) {
        var opt = document.createElement("option");
        opt.value = pair[0]; opt.textContent = pair[1];
        if ((state.trajFilter || "all") === pair[0]) opt.selected = true;
        select.appendChild(opt);
      });
      select.addEventListener("change", function () {
        state.trajFilter = select.value || "all";
        if (state.currentView) state.currentView.trajFilter = state.trajFilter;
        updateTrajList();
      });
      tools.appendChild(select);
      var count = A.el("span", "traj-count", "");
      count.setAttribute("data-h2a-traj-count", "1");
      tools.appendChild(count);
      head.appendChild(tools);
      wrap.appendChild(head);

      if (!evs.length) {
        wrap.appendChild(A.el("div", "traj-empty", "暂无轨迹；发送消息后这里会显示模型调用、工具、子智能体、上下文与后台任务的完整时间线。"));
        panel.appendChild(wrap);
        return;
      }
      var laneWrap = A.el("div", "traj-lanes");
      var laneDefs = [["input", "输入"], ["model", "模型"], ["tool", "工具"], ["sub", "子工具"], ["context", "上下文"], ["job", "后台"]];
      var ticks = A.el("div", "traj-ticks");
      ticks.appendChild(A.el("span", "traj-tick-spacer"));
      var tickTrack = A.el("div", "traj-tick-track");
      for (var ti = 0; ti <= 4; ti++) {
        var frac = ti / 4;
        var ts = range.firstAt + span * frac;
        var tick = A.el("span", "traj-tick");
        tick.style.left = (frac * 100).toFixed(2) + "%";
        tick.textContent = span > 0 ? fmtClockMs(ts) : (ti === 0 ? "0s" : "");
        tickTrack.appendChild(tick);
      }
      ticks.appendChild(tickTrack);
      laneWrap.appendChild(ticks);
      laneDefs.forEach(function (pair) {
        var laneKey = pair[0];
        var lr = A.el("div", "traj-lane-row is-" + laneKey);
        lr.appendChild(A.el("span", "traj-lane-label", pair[1]));
        var track = A.el("span", "traj-track");
        var items = range.blocks[laneKey] || [];
        items.forEach(function (blk) {
          var left = 0, widthPct = 0;
          if (span > 0) {
            left = Math.max(0, Math.min(98, ((blk.at - range.firstAt) / span) * 100));
            widthPct = blk.endAt > blk.at ? Math.max(0.6, ((blk.endAt - blk.at) / span) * 100) : 0;
            if (left + widthPct > 100) widthPct = Math.max(0, 100 - left);
          }
          var node = A.el("span", "traj-block");
          node.style.left = left.toFixed(2) + "%";
          if (widthPct) { node.style.width = widthPct.toFixed(2) + "%"; node.classList.add("is-span"); }
          var dur = blk.endAt > blk.at ? " · " + fmtMs((blk.endAt - blk.at) * 1000) : "";
          node.setAttribute("data-tip-title", blk.tip || "轨迹");
          node.setAttribute("data-tip-desc", fmtStamp(blk.at) + (dur ? " · 时长 " + fmtMs((blk.endAt - blk.at) * 1000) : ""));
          node.setAttribute("data-tip-meta", "lane " + pair[1]);
          track.appendChild(node);
        });
        if (!items.length) track.appendChild(A.el("span", "traj-lane-empty", "—"));
        lr.appendChild(track);
        laneWrap.appendChild(lr);
      });
      wrap.appendChild(laneWrap);
      var listEl = A.el("div", "traj-list");
      listEl.setAttribute("data-h2a-traj-list", "1");
      wrap.appendChild(listEl);
      panel.appendChild(wrap);
      updateTrajList();
    }

    // ---------- Stats (per-step, DSH-like) ----------
    function computeStats() {
      var evs = state.events || [];
      var hasRootUsage = evs.some(function (e) { return e.type === "assistant.usage"; });
      var hasChildUsage = evs.some(function (e) { return e.type === "subagent.usage"; });
      var activeModelId = (state.active && state.active.model) || selectedComposerModel();
      var configuredModel = modelEntryFor(activeModelId);
      var contextMeta = state.contextMeta || {};
      var contextSummarySystem = Math.max(0, Math.round(Number(contextMeta.system_tokens) || 0));
      var contextSummaryTools = Math.max(0, Math.round(Number(contextMeta.tools_tokens) || 0));
      var useContextSummarySystem = contextSummarySystem > 0;
      var useContextSummaryTools = contextSummaryTools > 0;
      var useContextSummaryWindow = Number(contextMeta.context_window) > 0;
      var ctxWindow = Number(configuredModel && configuredModel.context_window) || 0;
      var ctxWindowSource = ctxWindow > 0 ? "config" : "";
      if (Number(contextMeta.context_window) > 0) {
        ctxWindow = Number(contextMeta.context_window);
        ctxWindowSource = "event";
      }
      var modelName = activeModelId || "";
      var steps = [];
      var stepMap = {};
      var turns = {};
      var userMsgs = [];
      var turnCounter = 0;
      var currentStep = null;
      var callMap = {};
      var childEvents = [];
      var childAgentIds = {};
      var isRunning = !!state.running;
      var runtimeEvents = [];
      var heuristicSystemTokens = contextSummarySystem;
      var heuristicToolsTokens = contextSummaryTools;
      var systemTokenHashes = {};
      var eventFirstAt = 0;
      var eventLastAt = 0;
      function touchAt(at) {
        if (!at) return;
        if (!eventFirstAt || at < eventFirstAt) eventFirstAt = at;
        if (at > eventLastAt) eventLastAt = at;
      }
      function ensureTurn(no, at, trigger) {
        var n = Number(no) || turnCounter || 1;
        var key = String(n);
        if (!turns[key]) turns[key] = { no: n, trigger: trigger || "", start: 0, end: 0, error: "", lastStep: null, attachments: 0, unattended: false, source: "", sender: "" };
        var t = turns[key];
        if (trigger && !t.trigger) t.trigger = trigger;
        if (at) { if (!t.start || at < t.start) t.start = at; if (at > t.end) t.end = at; }
        return t;
      }
      function nextStepNo(turnNo) {
        var n = 0;
        steps.forEach(function (s) { if (s.turn === turnNo && s.step > n) n = s.step; });
        return n + 1;
      }
      function ensureStep(turnNo, stepNo, at, startAt) {
        var tno = Number(turnNo) || turnCounter || 1;
        var sno = Number(stepNo) || 1;
        var key = tno + ":" + sno;
        if (!stepMap[key]) {
          var t = ensureTurn(tno, at, "");
          var s = {
            key: key, turn: tno, step: sno, order: steps.length, startAt: startAt || 0, endAt: 0, ended: false,
            firstAt: 0, lastAt: 0, usageAt: 0, usage: null, tools: [], texts: [], thinking: "", errors: 0,
            extras: [], running: false, usageSource: ""
          };
          stepMap[key] = s; steps.push(s); t.lastStep = s;
        }
        var s2 = stepMap[key];
        if (at) {
          if (!s2.startAt) s2.startAt = at;
          if (at > s2.endAt) s2.endAt = Math.max(s2.endAt, 0);
          var tt2 = turns[String(tno)];
          if (tt2 && at > (tt2.end || 0)) tt2.end = at;
        }
        return s2;
      }
      function ensureCurrentStep(at) {
        if (currentStep) return currentStep;
        currentStep = ensureStep(turnCounter || 1, nextStepNo(turnCounter || 1), at);
        return currentStep;
      }
      function stepFor(turnNo, stepNo, at, fresh) {
        if (turnNo && stepNo) return ensureStep(turnNo, stepNo, at);
        if (turnNo && !stepNo) {
          var t = ensureTurn(turnNo, at, "");
          if (t.lastStep && !fresh) return t.lastStep;
          return ensureStep(turnNo, fresh ? nextStepNo(turnNo) : 1, at);
        }
        if (fresh || !currentStep) {
          var t2 = ensureTurn(turnCounter || 1, at, "");
          currentStep = ensureStep(t2.no, fresh ? nextStepNo(t2.no) : 1, at);
        }
        return currentStep;
      }
      evs.forEach(function (ev) {
        var d = ev.data || {};
        var at = evAt(ev);
        touchAt(at);
        if (ev.type === "system.message") {
          if (!useContextSummarySystem) {
            var sTok = Number(d.heuristicTokens) || 0;
            var sHash = String(d.textHash || "");
            var rawSys = "";
            if (!sTok && d.raw) {
              rawSys = typeof d.raw === "string" ? d.raw : JSON.stringify(d.raw);
              sTok = Math.max(0, Math.round(String(rawSys || "").length / 4));
            }
            if (!sHash) sHash = rawSys ? "raw:" + String(rawSys).slice(0, 96) : "seq:" + String(ev.seq || 0);
            if (sTok > 0 && !systemTokenHashes[sHash]) {
              systemTokenHashes[sHash] = true;
              heuristicSystemTokens += sTok;
            }
          }
        } else if (ev.type === "request.header") {
          if (!useContextSummaryTools) {
            var tTok = Number(d.heuristicToolsTokens) || 0;
            if (!tTok && d.raw) {
              var rawHdr = typeof d.raw === "string" ? d.raw : JSON.stringify(d.raw);
              var tPos = String(rawHdr || "").indexOf('"tools"');
              if (tPos >= 0) tTok = Math.round((String(rawHdr).length - tPos) / 4);
            }
            heuristicToolsTokens = Math.max(0, Math.round(tTok));
          }
        }
        var rtEv = runtimeEventRow(ev, at);
        if (rtEv) {
          rtEv.turn = Number(d.turn) || turnCounter || 1;
          rtEv.step = Number(d.step) || 0;
          runtimeEvents.push(rtEv);
        }
        if (ev.type === "user.message") {
          turnCounter += 1;
          userMsgs.push(String(d.text || ""));
          var ut = ensureTurn(turnCounter, at, norm(d.text || "").slice(0, 140));
          ut.start = ut.start || at;
          if (d.attachments && d.attachments.length) ut.attachments = d.attachments.length;
          if (d.unattended) ut.unattended = true;
          if (d.source) ut.source = typeof d.source === "string" ? d.source : String((d.source && (d.source.kind || d.source.type)) || "");
          if (d.sender) ut.sender = String(d.sender);
          currentStep = null;
          return;
        }
        if (ev.type === "turn.start") {
          var tt = ensureTurn(d.turn || turnCounter || 1, at, "");
          tt.start = tt.start || at;
          if (d.unattended) tt.unattended = true;
          return;
        }
        if (ev.type === "turn.end") {
          var te = ensureTurn(d.turn || turnCounter || 1, at, "");
          if (at) te.end = Math.max(te.end || 0, at);
          if (d.error) te.error = String(d.error).slice(0, 240);
          return;
        }
        if (ev.type === "step.start") {
          currentStep = ensureStep(d.turn || turnCounter || 1, d.step || 1, at);
          return;
        }
        if (ev.type === "step.end") {
          var se = ensureStep(d.turn || turnCounter || 1, d.step || 1, at);
          se.endAt = at; se.ended = true;
          return;
        }
        if (ev.type === "request.context") {
          if (!useContextSummaryWindow && Number(d.contextWindow) > 0) {
            ctxWindow = Number(d.contextWindow);
            ctxWindowSource = "event";
          }
          if (d.model) modelName = String(d.model);
          return;
        }
        if (ev.type === "assistant.usage") {
          var su = stepFor(d.turn, d.step, at, false);
          su.usage = usageOfData({ usage: d.usage });
          su.usageAt = at;
          su.lastAt = d.timing && d.timing.lastAt ? atSec(d.timing.lastAt) : at;
          su.firstAt = d.timing && d.timing.firstAt ? atSec(d.timing.firstAt) : 0;
          su.usageSource = "assistant.usage";
          if (!su.startAt) su.startAt = su.firstAt || at;
          su.endAt = Math.max(su.endAt || 0, su.lastAt);
          currentStep = su;
          return;
        }
        if (ev.type === "assistant.message") {
          var fresh = !d.turn && !d.step && (!currentStep || !!currentStep.usage);
          var am = stepFor(d.turn, d.step, at, fresh);
          if (!hasRootUsage && d.usage) {
            am.usage = usageOfData({ usage: d.usage });
            am.usageAt = at; am.lastAt = am.lastAt || at; am.usageSource = "assistant.message";
            if (!am.startAt) am.startAt = (turns[String(am.turn)] || {}).start || at;
          }
          if (d.timing && d.timing.firstAt) am.firstAt = am.firstAt || atSec(d.timing.firstAt);
          if (d.text) am.texts.push(String(d.text));
          am.endAt = Math.max(am.endAt || 0, at);
          currentStep = am;
          return;
        }
        if (ev.type === "thinking.message") {
          var tm = stepFor(d.turn, d.step, at, false);
          tm.thinking += (tm.thinking ? String.fromCharCode(10) : "") + String(d.text || "");
          if (!tm.startAt) tm.startAt = at;
          tm.endAt = Math.max(tm.endAt || 0, at);
          return;
        }
        if (ev.type === "tool.call") {
          var tc = stepFor(d.turn, d.step, at, false);
          if (!tc.startAt) tc.startAt = at;
          var tool = { callId: d.callId || "", name: String(d.name || "tool"), args: d.arguments || "", at: at, resAt: 0, result: "", isError: false, images: [], turn: d.turn, step: d.step };
          callMap[tool.callId] = tool; tc.tools.push(tool);
          tc.endAt = Math.max(tc.endAt || 0, at);
          currentStep = tc;
          return;
        }
        if (ev.type === "tool.result") {
          var tr = callMap[d.callId || ""];
          if (!tr) {
            var ts = stepFor(d.turn, d.step, at, false);
            tr = { callId: d.callId || "", name: String(d.name || "tool"), args: "", at: at, resAt: 0, result: "", isError: false, images: [], turn: d.turn, step: d.step };
            ts.tools.push(tr);
          }
          tr.resAt = at || tr.at; tr.result = String(d.text || ""); tr.isError = !!d.isError; tr.images = d.images || [];
          var trStep = stepMap[String(tr.turn || turnCounter || 1) + ":" + String(tr.step || 1)] || currentStep || ensureCurrentStep(at);
          trStep.endAt = Math.max(trStep.endAt || 0, at);
          return;
        }
        if (ev.type === "subagent.usage") {
          childAgentIds[d.agentSessionId || ""] = true;
          childEvents.push({ kind: "subagent", at: at, turn: d.turn, step: d.step, usage: usageOfData({ usage: d.usage }), timing: d.timing || null, agentSessionId: d.agentSessionId || "" });
          return;
        }
        if (ev.type === "subagent.message") {
          childAgentIds[d.agentSessionId || ""] = true;
          if (!hasChildUsage && d.usage) childEvents.push({ kind: "subagent", at: at, turn: d.turn, step: d.step, usage: usageOfData({ usage: d.usage }), agentSessionId: d.agentSessionId || "" });
          childEvents.push({ kind: "agent", at: at, turn: d.turn, step: d.step, agentSessionId: d.agentSessionId || "", text: String(d.text || "") });
          return;
        }
        if (ev.type === "subagent.thinking") { childEvents.push({ kind: "agent-think", at: at, agentSessionId: d.agentSessionId || "", text: String(d.text || "") }); return; }
        if (ev.type === "subagent.tool.call") {
          childAgentIds[d.agentSessionId || ""] = true;
          var stc = { callId: d.callId || "", name: String(d.name || "tool"), args: d.arguments || "", at: at, resAt: 0, result: "", isError: false, agentSessionId: d.agentSessionId || "", turn: d.turn, step: d.step, pairKey: (d.agentSessionId || "") + ":" + (d.callId || "") };
          callMap["sub:" + stc.pairKey] = stc;
          childEvents.push({ kind: "subtool", at: at, turn: d.turn, step: d.step, tool: stc, agentSessionId: d.agentSessionId || "" });
          return;
        }
        if (ev.type === "subagent.tool.result") {
          var sk = (d.agentSessionId || "") + ":" + (d.callId || "");
          var st = callMap["sub:" + sk];
          if (st) { st.resAt = at; st.result = String(d.text || ""); st.isError = !!d.isError; }
          else childEvents.push({ kind: "subtool-result", at: at, agentSessionId: d.agentSessionId || "", text: String(d.text || ""), isError: !!d.isError });
          return;
        }
        if (ev.type === "subagent.start" || ev.type === "subagent.catalog" || ev.type === "subagent.status" || ev.type === "subagent.turn.end") {
          if (d.agentSessionId) childAgentIds[d.agentSessionId] = true;
          childEvents.push({ kind: "agent-meta", at: at, turn: d.turn, step: d.step, agentSessionId: d.agentSessionId || "", type: ev.type, data: d });
          return;
        }
        if (ev.type === "job.registered" || ev.type === "job.settled") {
          childEvents.push({ kind: "job", at: at, type: ev.type, data: d });
          return;
        }
        if (ev.type === "run.error") {
          var lastTurn = ensureTurn(turnCounter || 1, at, "");
          if (!lastTurn.error) lastTurn.error = String(d.message || d.error || "").slice(0, 240);
        }
        if (ev.type === "run.cancelled") {
          var cancelTurn = ensureTurn(turnCounter || 1, at, "");
          if (!cancelTurn.error) cancelTurn.error = "运行取消（" + String(d.reason || "user") + "）";
        }
      });
      if (!steps.length) {
        var t0 = ensureTurn(turnCounter || 1, eventFirstAt, userMsgs[turnCounter - 1] || "");
        var s0 = ensureStep(t0.no, 1, eventFirstAt || t0.start);
        s0.startAt = t0.start || eventFirstAt;
      }
      steps.forEach(function (s) { s.order = steps.indexOf(s); });
      steps.sort(function (a, b) { return a.turn - b.turn || a.step - b.step; });
      var ptcMap = collectPtcMap();
      var ptcCallCount = 0;
      steps.forEach(function (s) {
        s.tools.forEach(function (t) {
          t.ptc = (ptcMap.byRoot && ptcMap.byRoot[String(t.callId || "")]) || [];
          ptcCallCount += t.ptc.length;
        });
      });
      var prevLatest = 0, cumCtx = 0;
      var totalToolMs = 0, totalModelMs = 0, totalFirst = 0, firstCount = 0, totalMsSum = 0, totalOut = 0, totalDecodeMs = 0;
      var rootOutput = 0, rootPrompt = 0, rootCacheRead = 0, rootCacheWrite = 0, rootInput = 0, rootTotal = 0, rootHasCache = false;
      var rootErrors = 0, rootToolCalls = 0;
      steps.forEach(function (s, i) {
        var next = steps[i + 1];
        var tObj = turns[String(s.turn)] || {};
        if (!s.startAt) s.startAt = s.firstAt || s.usageAt || (s.tools[0] && s.tools[0].at) || tObj.start || (userMsgs[s.turn - 1] ? 0 : 0);
        if (!s.lastAt) s.lastAt = s.usageAt || 0;
        var nextStart = next ? (next.startAt || next.firstAt || next.usageAt || 0) : 0;
        var modelEnd = s.lastAt || s.usageAt || 0;
        var runningNow = isRunning && i === steps.length - 1 && !s.ended;
        var end = s.endAt || 0;
        if (runningNow) end = Math.max(end || 0, Date.now() / 1000);
        else if (!end) end = s.ended ? end : (nextStart || modelEnd || 0);
        if (s.ended && s.endAt) end = s.endAt;
        if (!s.startAt && end) s.startAt = end;
        s.startAt = s.startAt || 0;
        s.endAt = end || 0;
        var totalMs = s.startAt && s.endAt ? Math.max(0, (s.endAt - s.startAt) * 1000) : null;
        var toolSum = 0, pendingTools = 0;
        s.tools.forEach(function (t) {
          if (t.resAt && t.at) toolSum += Math.max(0, (t.resAt - t.at) * 1000);
          else if (!t.resAt) pendingTools += 1;
        });
        var toolMs = toolSum;
        s.toolPending = pendingTools;
        var modelMs = modelEnd && s.startAt ? Math.max(0, (modelEnd - s.startAt) * 1000) : null;
        if (modelMs === null && totalMs !== null) modelMs = totalMs;
        var firstTokenMs = s.firstAt && s.startAt ? Math.max(0, (s.firstAt - s.startAt) * 1000) : null;
        var decodeMs = s.firstAt && s.lastAt ? Math.max(0, (s.lastAt - s.firstAt) * 1000) : (modelMs !== null && firstTokenMs !== null ? Math.max(0, modelMs - firstTokenMs) : null);
        var output = s.usage ? s.usage.output : 0;
        var speed = output && decodeMs ? output / (decodeMs / 1000) : (output && modelMs ? output / (modelMs / 1000) : null);
        s.running = runningNow;
        s.totalMs = totalMs; s.modelMs = modelMs; s.toolMs = toolMs; s.firstTokenMs = firstTokenMs; s.decodeMs = decodeMs; s.outputSpeed = speed;
        s.toolErrors = s.tools.filter(function (t) { return t.isError; }).length;
        s.errors = s.toolErrors;
        s.output = output;
        s.outputText = s.texts.join(String.fromCharCode(10));
        s.toolNames = s.tools.map(function (t) { return toolShort(t.name); });
        s.execSummary = s.toolNames.length ? s.toolNames.map(function (n) { return n; }).join(" · ") : (s.outputText ? norm(s.outputText).slice(0, 80) : (s.thinking ? "思考" : (s.running ? "生成中" : "—")));
        s.trigger = tObj.trigger || userMsgs[s.turn - 1] || "";
        var usageCtx = s.usage ? s.usage.prompt : 0;
        s.ctxLatest = usageCtx || prevLatest;
        s.ctxDelta = usageCtx ? usageCtx - prevLatest : 0;
        cumCtx += usageCtx;
        s.ctxCum = cumCtx;
        prevLatest = s.ctxLatest;
        if (s.usage) {
          rootInput += s.usage.input; rootOutput += s.usage.output; rootPrompt += s.usage.prompt;
          rootCacheRead += s.usage.cacheRead; rootCacheWrite += s.usage.cacheWrite; rootTotal += s.usage.total;
          if (s.usage.hasCache) rootHasCache = true;
        }
        rootErrors += s.errors;
        rootToolCalls += s.tools.length;
        if (toolMs) totalToolMs += toolMs;
        if (modelMs) totalModelMs += modelMs;
        if (decodeMs) totalDecodeMs += decodeMs;
        if (totalMs) totalMsSum += totalMs;
        if (firstTokenMs !== null) { totalFirst += firstTokenMs; firstCount += 1; }
        totalOut += output;
      });
      // Assign child/context/job events to steps and build stats event rows.
      var extras = [];
      childEvents.forEach(function (ce) {
        var target = null;
        if (ce.turn && ce.step) target = stepMap[String(ce.turn) + ":" + String(ce.step)] || null;
        if (!target) {
          var best = null;
          steps.forEach(function (s) { if (s.startAt && ce.at && s.startAt <= ce.at + 1 && (!best || (s.startAt > best.startAt))) best = s; });
          target = best || currentStep || steps[steps.length - 1] || null;
        }
        ce.stepKey = target ? target.key : "";
        extras.push(ce);
      });
      var ctxByStep = {};
      var callNameMap = {};
      state.events.forEach(function (ev) {
        var d = ev.data || {};
        if (ev.type === "tool.call") callNameMap[d.callId || ""] = { name: d.name, summary: classifyTool(d.name, parseArgs(d.arguments)).summary };
        if (ev.type === "subagent.tool.call") callNameMap[(d.agentSessionId || "") + ":" + (d.callId || "")] = { name: d.name, summary: classifyTool(d.name, parseArgs(d.arguments)).summary };
      });
      contextRecordsFrom(state.events || [], callNameMap).forEach(function (cr) {
        var target = null;
        steps.forEach(function (s) { if (s.startAt && cr.at && s.startAt <= cr.at + 2 && (!target || (s.startAt > target.startAt))) target = s; });
        if (target) (ctxByStep[target.key] = ctxByStep[target.key] || []).push(cr);
      });
      steps.forEach(function (s) {
        s.extras = extras.filter(function (e) { return e.stepKey === s.key; });
        s.contexts = ctxByStep[s.key] || [];
      });
      // Child aggregates
      var childUsage = { input: 0, output: 0, prompt: 0, total: 0, cacheRead: 0, cacheWrite: 0, hasCache: false };
      var childSteps = 0, childModelMs = 0, childDecodeMs = 0, childToolMs = 0, childTools = 0, childErrors = 0;
      extras.forEach(function (e) {
        if (e.kind === "subagent" && e.usage) {
          childSteps += 1; var u = e.usage;
          childUsage.input += u.input; childUsage.output += u.output; childUsage.prompt += u.prompt; childUsage.total += u.total;
          childUsage.cacheRead += u.cacheRead; childUsage.cacheWrite += u.cacheWrite; if (u.hasCache) childUsage.hasCache = true;
          if (e.timing && e.at) { var f = e.timing.firstAt ? atSec(e.timing.firstAt) : 0; var l = e.timing.lastAt ? atSec(e.timing.lastAt) : 0; if (f && l && l > f) childModelMs += (l - f) * 1000; if (f && l && l > f) childDecodeMs += (l - f) * 1000; }
        }
        if (e.kind === "subtool" && e.tool) {
          childTools += 1; if (e.tool.isError) childErrors += 1;
          if (e.tool.resAt && e.tool.at) childToolMs += Math.max(0, (e.tool.resAt - e.tool.at) * 1000);
        }
        if (e.kind === "subtool-result" && e.isError) childErrors += 1;
      });
      var jobReg = {}, jobSettled = {}, jobAgent = {};
      evs.forEach(function (ev) {
        var jd = ev.data || {};
        if (ev.type !== "job.registered" && ev.type !== "job.settled") return;
        var jid = String(jd.jobId || jd.id || "") || (ev.type + ":" + String(ev.seq || ""));
        jobAgent[jid] = String(jd.agentSessionId || "");
        if (ev.type === "job.registered") jobReg[jid] = true; else jobSettled[jid] = true;
      });
      var jobIds = {};
      Object.keys(jobReg).forEach(function (id) { jobIds[id] = true; });
      Object.keys(jobSettled).forEach(function (id) { jobIds[id] = true; });
      var jobSource = (Object.keys(jobReg).length || Object.keys(jobSettled).length) ? "events" : "state";
      if (!Object.keys(jobIds).length) Object.keys(state.jobs || {}).forEach(function (id) { jobIds[id] = true; });
      var rootJobIds = {};
      if (jobSource === "events") Object.keys(jobIds).forEach(function (id) { if (!jobAgent[id]) rootJobIds[id] = true; });
      else Object.keys(state.jobs || {}).forEach(function (id) { if (!state.jobs[id].agent) rootJobIds[id] = true; });
      var rootJobs = Object.keys(rootJobIds).length;
      var rootJobsRunning = jobSource === "events"
        ? Object.keys(rootJobIds).filter(function (id) { return jobReg[id] && !jobSettled[id]; }).length
        : Object.keys(rootJobIds).filter(function (id) { return !state.jobs[id].settled; }).length;
      var jobsRunning = jobSource === "events"
        ? Object.keys(jobIds).filter(function (id) { return jobReg[id] && !jobSettled[id]; }).length
        : Object.keys(state.jobs || {}).filter(function (id) { return !state.jobs[id].settled; }).length;
      var rootSpeed = rootOutput && totalDecodeMs ? rootOutput / (totalDecodeMs / 1000) : (rootOutput && totalModelMs ? rootOutput / (totalModelMs / 1000) : null);
      var rootCacheHit = rootHasCache ? cacheHitRate(rootCacheRead, rootPrompt) : null;
      var childSpeed = childUsage.output && childDecodeMs ? childUsage.output / (childDecodeMs / 1000) : null;
      var childCacheHit = childUsage.hasCache ? cacheHitRate(childUsage.cacheRead, childUsage.prompt) : null;
      var hasCache = rootHasCache || childUsage.hasCache;
      var total = rootTotal + childUsage.total;
      var prompt = rootPrompt + childUsage.prompt;
      var output = rootOutput + childUsage.output;
      var input = rootInput + childUsage.input;
      var cacheRead = rootCacheRead + childUsage.cacheRead;
      var cacheWrite = rootCacheWrite + childUsage.cacheWrite;
      var lastCtx = prevLatest || 0;
      var ctxSystem = Math.max(0, Math.round(heuristicSystemTokens));
      var ctxTools = Math.max(0, Math.round(heuristicToolsTokens));
      if (lastCtx > 0 && ctxSystem + ctxTools > lastCtx) {
        var ctxScale = lastCtx / (ctxSystem + ctxTools);
        ctxSystem = Math.round(ctxSystem * ctxScale);
        ctxTools = Math.round(ctxTools * ctxScale);
      }
      var ctxMessages = lastCtx > 0 ? Math.max(0, lastCtx - ctxSystem - ctxTools) : 0;
      var ctxBreakdown = lastCtx > 0 ? { system: ctxSystem, tools: ctxTools, messages: ctxMessages, total: ctxSystem + ctxTools + ctxMessages } : null;
      var duration = eventFirstAt && eventLastAt ? Math.max(0, eventLastAt - eventFirstAt) : (totalMsSum ? totalMsSum / 1000 : 0);
      var modelMsTotal = totalModelMs;
      var allModelMs = totalModelMs + childModelMs;
      var allDecodeMs = totalDecodeMs + childDecodeMs;
      var allToolMs = totalToolMs + childToolMs;
      var allToolCalls = rootToolCalls + childTools;
      var allErrors = rootErrors + childErrors;
      var pendingTools = steps.reduce(function (n, s) { return n + (s.toolPending || 0); }, 0);
      var subAgents = Object.keys(childAgentIds).length || Object.keys(state.teamAgents || {}).length;
      var subagentCount = subAgents;
      var jobs = Object.keys(jobIds).length;
      var tokPerSec = duration > 0 && output ? output / duration : 0;
      var firstAvg = firstCount ? totalFirst / firstCount : null;
      var turnsCount = Math.max(userMsgs.length, Object.keys(turns).length);
      runtimeEvents.forEach(function (re) {
        var target = null;
        if (re.turn && re.step) target = stepMap[String(re.turn) + ":" + String(re.step)] || null;
        if (!target && re.at) {
          var best = null;
          steps.forEach(function (s) { if (s.startAt && re.at + 1 >= s.startAt && (!best || s.startAt >= best.startAt)) best = s; });
          target = best || steps[steps.length - 1] || null;
        }
        if (!target) target = steps[steps.length - 1] || null;
        if (target) (target.runtimeEvents = target.runtimeEvents || []).push(re);
      });
      steps.forEach(function (s) { if (s.runtimeEvents) s.runtimeEvents.sort(function (a, b) { return (a.at || 0) - (b.at || 0); }); });
      var turnsList = Object.keys(turns).map(function (k) {
        var t = turns[k];
        var ss = steps.filter(function (s) { return s.turn === t.no; });
        var tStart = t.start || (ss[0] && ss[0].startAt) || 0;
        var tEnd = t.end || 0;
        ss.forEach(function (s) { if (s.endAt && s.endAt > tEnd) tEnd = s.endAt; });
        var rtErr = 0;
        ss.forEach(function (s) { (s.runtimeEvents || []).forEach(function (er) { if (er.kind === "error") rtErr += 1; }); });
        return {
          no: t.no, trigger: t.trigger || "", start: tStart, end: tEnd, steps: ss.length,
          tools: ss.reduce(function (n, s) { return n + s.tools.length; }, 0),
          output: ss.reduce(function (n, s) { return n + (s.output || 0); }, 0),
          running: ss.some(function (s) { return s.running; }),
          errors: ss.reduce(function (n, s) { return n + (s.errors || 0); }, 0),
          runtimeErrors: rtErr, error: t.error || "",
          attachments: t.attachments || 0, unattended: !!t.unattended, source: t.source || "", sender: t.sender || ""
        };
      }).sort(function (a, b) { return a.no - b.no; });
      var activeMs = 0;
      turnsList.forEach(function (t) { if (t.start && t.end && t.end > t.start) activeMs += (t.end - t.start) * 1000; });
      return {
        turns: turnsCount, steps: steps.length, input: input, prompt: prompt, output: output, total: total,
        cacheRead: cacheRead, cacheWrite: cacheWrite, hasCache: hasCache, cacheHit: hasCache ? cacheHitRate(cacheRead, prompt) : null,
        duration: duration, tokPerSec: tokPerSec, tools: rootToolCalls, toolCalls: allToolCalls, toolErrors: allErrors, rootToolErrors: rootErrors, toolPending: pendingTools,
        subTools: childTools, ptcCalls: ptcCallCount, subSteps: childSteps, subagents: subagentCount, jobs: jobs, jobsRunning: jobsRunning, rootJobs: rootJobs, rootJobsRunning: rootJobsRunning,
        lastCtx: lastCtx, contextPct: ctxWindow && lastCtx ? Math.min(999, Math.round((lastCtx / ctxWindow) * 1000) / 10) : null,
        contextBreakdown: ctxBreakdown, contextSystem: ctxSystem, contextTools: ctxTools, contextMessages: ctxMessages,
        ctxWindow: ctxWindow, ctxWindowSource: ctxWindowSource, modelName: modelName, stepsDetail: steps, turnsDetail: turnsList,
        runtimeEvents: runtimeEvents, activeMs: activeMs, jobSource: jobSource,
        childUsage: childUsage, rootOutput: rootOutput, rootPrompt: rootPrompt, rootCacheRead: rootCacheRead, rootCacheWrite: rootCacheWrite, rootInput: rootInput, rootTotal: rootTotal,
        rootHasCache: rootHasCache, rootCacheHit: rootCacheHit, rootSpeed: rootSpeed, rootDecodeMs: totalDecodeMs, rootToolMs: totalToolMs, rootModelMs: totalModelMs,
        rootToolCalls: rootToolCalls, rootToolErrors: rootErrors, rootFirstSum: totalFirst, rootTotalMs: totalMsSum,
        childTools: childTools, childErrors: childErrors, childToolMs: childToolMs, childModelMs: childModelMs, childDecodeMs: childDecodeMs, childSpeed: childSpeed, childCacheHit: childCacheHit,
        firstTokenAvg: firstAvg, firstTokenCount: firstCount,
        modelMs: allModelMs, toolMs: allToolMs, decodeMs: allDecodeMs,
        modelSpeed: allDecodeMs > 0 ? (output / (allDecodeMs / 1000)) : (allModelMs > 0 ? output / (allModelMs / 1000) : tokPerSec),
        contextCount: steps.reduce(function (n, s) { return n + (s.contexts ? s.contexts.length : 0); }, 0),
        extras: extras, eventFirstAt: eventFirstAt, eventLastAt: eventLastAt
      };
    }

    function statsStepContext(s, view) {
      return view.ctxMode === "cumulative" ? s.ctxCum : s.ctxLatest;
    }

    function statsEventRows(step, view) {
      var rows = [];
      step.tools.forEach(function (t) {
        var res = norm(t.result || "").slice(0, 180);
        rows.push({
          kind: "tool", at: t.at, name: toolShort(t.name) + (t.isError ? " [失败]" : ""),
          text: (t.args ? norm(t.args).slice(0, 160) + (res ? " → " : "") : "") + res,
          ms: t.resAt && t.at ? Math.max(0, (t.resAt - t.at) * 1000) : null,
          full: String(t.name || "") + String.fromCharCode(10) + String(t.args || "") + String.fromCharCode(10) + String(t.result || "")
        });
        (t.ptc || []).forEach(function (item) {
          var info = classifyTool(item.name, parseArgs(item.arguments));
          var rtext = item.result ? norm(item.result.text || "").slice(0, 170) : "";
          var ms = item.startedAt && item.finishedAt ? Math.max(0, (item.finishedAt - item.startedAt) * 1000) : null;
          rows.push({
            kind: "subtool", at: item.startedAt || item.finishedAt || t.at,
            name: info.label + " [子调用]" + (item.result && item.result.isError ? " [失败]" : ""),
            text: norm(item.arguments || "").slice(0, 150) + (rtext ? " → " + rtext : ""),
            ms: ms,
            full: String(item.name || "") + String.fromCharCode(10) + String(item.arguments || "") + String.fromCharCode(10) + String(item.result ? item.result.text || "" : "")
          });
        });
      });
      (step.extras || []).forEach(function (e) {
        if (e.kind === "subagent" && e.usage) {
          var bits = ["Token " + compactNum(e.usage.total) + "（↑" + compactNum(e.usage.prompt) + " ↓" + compactNum(e.usage.output) + "）"];
          if (e.usage.hasCache) bits.push("缓存 " + fmtPct(e.usage.hit));
          if (e.timing && e.timing.firstAt && e.at) bits.push("首 token " + fmtMs(Math.max(0, atSec(e.timing.firstAt) - atSec(e.at))));
          rows.push({ kind: "agent", at: e.at, name: agentLabel(e.agentSessionId) + " · 模型调用", text: bits.join(" · "), full: bits.join(String.fromCharCode(10)) });
        } else if (e.kind === "agent") {
          rows.push({ kind: "agent", at: e.at, name: agentLabel(e.agentSessionId) + " · 输出", text: norm(e.text || "").slice(0, 240), full: String(e.text || "") });
        } else if (e.kind === "agent-think") {
          rows.push({ kind: "agent", at: e.at, name: agentLabel(e.agentSessionId) + " · 思考", text: norm(e.text || "").slice(0, 240), full: String(e.text || "") });
        } else if (e.kind === "agent-meta") {
          var md = e.data || {};
          var desc = e.type === "subagent.start" ? "启动" : e.type === "subagent.catalog" ? "登记" : e.type === "subagent.status" ? "状态 " + String(md.status || "") : "结束 · " + String(md.reason || md.status || "");
          rows.push({ kind: "agent", at: e.at, name: agentLabel(e.agentSessionId) + " · " + desc, text: [md.label || md.name || "", md.error || ""].filter(Boolean).join(" · ").slice(0, 180), full: JSON.stringify(md).slice(0, 800) });
        } else if (e.kind === "subtool" && e.tool) {
          var t = e.tool;
          rows.push({ kind: "subtool", at: t.at, name: toolShort(t.name) + " [子工具]" + (t.isError ? " [失败]" : ""), text: norm(t.args || "").slice(0, 150) + (t.result ? " → " + norm(t.result).slice(0, 160) : ""), ms: t.resAt && t.at ? Math.max(0, (t.resAt - t.at) * 1000) : null, full: String(t.name || "") + String.fromCharCode(10) + String(t.args || "") + String.fromCharCode(10) + String(t.result || "") });
        } else if (e.kind === "subtool-result") {
          rows.push({ kind: "subtool", at: e.at, name: "子工具结果", text: norm(e.text || "").slice(0, 160), full: String(e.text || "") });
        } else if (e.kind === "job") {
          var jd = e.data || {};
          rows.push({ kind: "job", at: e.at, name: "后台任务 " + String(jd.label || jd.kind || jd.jobId || ""), text: e.type === "job.settled" ? "结束 · " + String(jd.status || "") + (jd.detail ? " · " + norm(jd.detail).slice(0, 120) : "") : "注册" + (jd.kind ? " · " + String(jd.kind) : ""), full: JSON.stringify(jd).slice(0, 800) });
        }
      });
      (step.contexts || []).forEach(function (c) {
        rows.push({ kind: "context", at: c.at, name: c.title || "上下文", text: norm(c.text || "").slice(0, 180), full: c.raw || c.text || "" });
      });
      (step.runtimeEvents || []).forEach(function (er) {
        rows.push({ kind: er.kind || "meta", at: er.at, name: er.name || "", text: er.text || "", full: er.full || er.text || "", ms: er.ms || null, error: er.kind === "error" });
      });
      rows.sort(function (a, b) { return (a.at || 0) - (b.at || 0); });
      return rows;
    }

    function renderStatsPanel() {
      var panel = els.panelStats;
      if (!panel) return;
      if (state.autoLoading) {
        A.clear(panel);
        var loadingWrap = A.el("div", "stats-wrap");
        var loadingNote = A.el("div", "stats-loading-note", "正在补齐全量事件用于统计（已加载 " + (state.events || []).length + " / 共 " + (Number(state.eventsTotal) || "…") + " 条）…");
        loadingNote.style.padding = "24px";
        loadingNote.style.color = "var(--muted)";
        loadingNote.style.fontSize = "13px";
        loadingWrap.appendChild(loadingNote);
        panel.appendChild(loadingWrap);
        return;
      }
      collectTeam(); collectJobs();
      var directChildren = rootDirectChildren();
      var st = computeStats();
      var cv = currentView();
      var view = state.statsView || cv.statsView || (cv.statsView = { totals: true, events: false, delta: false, ctxMode: "latest", expandAll: false, turnFolded: {} });
      view.turnFolded = view.turnFolded || {};
      state.statsOpen = state.statsOpen || cv.statsOpen || {};
      cv.statsOpen = state.statsOpen;
      state.statsView = view;
      A.clear(panel);
      var wrap = A.el("div", "stats-wrap");
      var cards = A.el("div", "stats-cards");
      var child = st.childUsage || { total: 0, prompt: 0, output: 0, cacheRead: 0, cacheWrite: 0, hasCache: false };
      var rootCache = st.rootHasCache ? fmtPct(st.rootCacheHit) : "—";
      var rootSpeedTxt = st.rootSpeed ? Math.round(st.rootSpeed) + " tok/s" : "—";
      var cardDefs = [
        ["轮次 / 步骤", st.turns + " 轮 · " + st.steps + " 步", "根步骤 " + st.steps + " · 子步骤 " + st.subSteps + (child.total ? " · 含子智能体" : ""), "轮次按 user.message / 引擎 turn 统计；步骤按 DSH step/start→step/end/assistant.usage 统计（含仅工具调用、无文本的步骤）；表与合计仅根会话；子智能体模型调用另计 " + st.subSteps + " 步。"],
        ["Token 总量", compactNum(st.total || 0), "↑" + compactNum(st.rootPrompt) + " ↓" + compactNum(st.rootOutput) + (child.total ? " · 子智能体 +" + compactNum(child.total) : "") + (child.total ? " · 自身 " + compactNum(st.rootTotal) : ""), "总 Token = 主会话自身 " + compactNum(st.rootTotal || 0) + " + 全部后代 " + compactNum(child.total || 0) + "；主会话自身 totalTokens（input + output + cacheRead + cacheWrite）；prompt（上下文）= input + cacheRead + cacheWrite；未缓存输入 " + compactNum(st.rootInput || 0) + " · 缓存读 " + compactNum(st.rootCacheRead) + " · 缓存写 " + compactNum(st.rootCacheWrite || 0) + "（自身明细）；子智能体含下级另计 " + compactNum(child.total) + " tokens。"],
        ["缓存命中", rootCache, st.rootHasCache ? compactNum(st.rootCacheRead) + " / " + compactNum(st.rootPrompt) + " prompt" + (child.hasCache ? " · 子 " + fmtPct(st.childCacheHit) : "") : "runtime 未上报缓存字段", "cacheReadTokens / 上下文（prompt）= cacheReadTokens / (inputTokens + cacheReadTokens + cacheWriteTokens)，上限 100%；根会话口径；缓存写入不计命中；子智能体命中率在事件行查看。"],
        ["上下文", st.lastCtx ? compactNum(st.lastCtx) + (st.contextPct !== null ? " · ≈" + st.contextPct + "%" : "") : "—", st.ctxWindow ? "窗口 " + compactNum(st.ctxWindow) + (st.ctxWindowSource === "config" ? " · 模型目录回退" : " · 最新口径") : "窗口未配置 · 最新口径", "上下文 = 最近一个根步骤的 prompt（input + cacheRead + cacheWrite，不含 output）；窗口优先取 request/context 的 contextWindow，未上报时回退模型目录中所选模型的上下文窗口；两者都缺失时不给百分比。"],
        ["输出速度", rootSpeedTxt, "输出 / 解码用时" + (st.rootSpeed ? " · 根" : ""), "根会话 outputTokens ÷ decode（首个流式 token → assistant/message 完成）；流式 timing 缺失时回退输出 ÷ 模型用时；子智能体速度另计。"],
        ["首 token", st.firstTokenAvg !== null ? fmtMs(st.firstTokenAvg) : "—", st.firstTokenCount ? "平均 · " + st.firstTokenCount + " 步有 timing" : "runtime 未上报流式 timing", "TTFT：根步骤开始 → 首个流式 token（assistant/message.stream 的最早 time/time0）；无 timing 显示 —；卡片为平均，合计行为 Σ。"],
        ["模型用时", st.rootModelMs ? fmtMs(st.rootModelMs) : "—", "根 · 步骤开始 → 模型完成" + (st.childModelMs ? " · 子 " + fmtMs(st.childModelMs) : ""), "根步骤按 step/start → assistant/message 计时（含首 token 等待与生成）；子智能体模型调用另计。"],
        ["工具用时", st.rootToolMs ? fmtMs(st.rootToolMs) : "—", "根 " + st.rootToolCalls + " 次" + (st.rootToolErrors ? " · 失败 " + st.rootToolErrors : "") + (st.toolPending ? " · 进行中 " + st.toolPending : "") + (st.childTools ? " · 子 " + st.childTools + " 次" : ""), "根工具调用 call → result 配对耗时之和；未决调用不计入并标 ≥/进行中；子工具另计 " + st.childTools + " 次。"],
        ["子智能体", String(directChildren.length), st.subSteps ? st.subSteps + " 步 · " + compactNum(child.total) + " tok" + (st.subagents > directChildren.length ? " · 全部后代 " + st.subagents : "") : "未派生或未上报", "当前根会话直接子代（下一代）数量；子智能体全部后代模型调用 " + st.subSteps + " 步、累计 Token " + compactNum(child.total) + "；根表/合计不含子；事件行（显示事件行开关）与轨迹包含子代理行。"],
        ["后台任务", String(st.rootJobs || 0), ((st.rootJobsRunning || 0) ? "进行中 " + st.rootJobsRunning + " · 已结束 " + ((st.rootJobs || 0) - st.rootJobsRunning) : "无进行中") + (st.jobSource === "state" ? " · 状态兜底" : ""), "当前根会话自身名下 job（无 agentSessionId）按 job.registered / job.settled 事件计数（不受后台任务弹层“已读”影响）；无 job 事件时回退 state.jobs；事件被分页截断时仅统计已加载事件。"]
      ];
      cardDefs.forEach(function (c) {
        var card = A.el("div", "stats-card");
        card.appendChild(A.el("span", "stats-card-label", c[0]));
        card.appendChild(A.el("strong", "stats-card-value", c[1]));
        card.appendChild(A.el("span", "stats-card-sub", c[2]));
        applyTip(card, c[0], c[3], "悬停查看口径");
        cards.appendChild(card);
      });
      wrap.appendChild(cards);

      var bar = A.el("div", "stats-bar");
      var info = A.el("span", "stats-info", "模型 " + (st.modelName || "—") + " · 上下文窗口 " + (st.ctxWindow ? compactNum(st.ctxWindow) : "未上报") + " · 根步骤 " + st.steps + " / 子步骤 " + st.subSteps + " · 表/合计仅根会话；速度按解码用时");
      bar.appendChild(info);
      var controls = A.el("div", "stats-controls");
      [["totals", "显示合计行", "合计行：根会话总额；上下文随口径（累计=各步 prompt 之和），总用时=模型+工具（不含跨轮空隙）"], ["events", "显示事件行（含子智能体）", "在对应步骤下显示事件行：审批/提问、子智能体、子工具、后台任务、上下文/压缩、错误等；不参与步骤与合计"], ["delta", "显示上下文增量", "显示相邻步骤/轮次的 prompt 差值（带正负号，压缩后可为负）"]].forEach(function (pair) {
        var lab = A.el("label", "stats-toggle");
        var cb = document.createElement("input");
        cb.type = "checkbox"; cb.checked = !!view[pair[0]];
        cb.setAttribute("data-stats-toggle", pair[0]);
        cb.addEventListener("change", function () { view[pair[0]] = !!cb.checked; renderStatsPanel(); });
        lab.appendChild(cb);
        lab.appendChild(A.el("span", "", pair[1]));
        applyTip(lab, pair[1], pair[2], "统计开关");
        controls.appendChild(lab);
      });
      var seg = A.el("span", "stats-seg");
      seg.appendChild(A.el("span", "stats-seg-label", "上下文口径"));
      [["latest", "最新"], ["cumulative", "累计"]].forEach(function (pair) {
        var b = A.el("button", "stats-seg-btn" + (view.ctxMode === pair[0] ? " is-active" : ""), pair[1]);
        b.type = "button";
        b.setAttribute("data-stats-ctxmode", pair[0]);
        b.addEventListener("click", function () { view.ctxMode = pair[0]; renderStatsPanel(); });
        seg.appendChild(b);
      });
      controls.appendChild(seg);
      var expand = A.el("button", "stats-expand-all", view.expandAll ? "收起全部" : "展开全部");
      expand.type = "button";
      expand.addEventListener("click", function () { view.expandAll = !view.expandAll; state.statsOpen = {}; cv.statsOpen = state.statsOpen; renderStatsPanel(); });
      controls.appendChild(expand);
      bar.appendChild(controls);
      wrap.appendChild(bar);

      var tableWrap = A.el("div", "stats-table-wrap");
      var table = document.createElement("table");
      table.className = "stats-table stats-steps";
      var colgroup = document.createElement("colgroup");
      [11.5, 14, 13, 6.5, 5.5, 6.5, 6.5, 7, 8.5, 6.5, 14.5].forEach(function (w) { var c = document.createElement("col"); c.style.width = w + "%"; colgroup.appendChild(c); });
      table.appendChild(colgroup);
      var thead = document.createElement("thead");
      var hr = document.createElement("tr");
      var cols = [
        ["轮次 / 步骤", "轮次行聚合轮内根步骤；步骤行显示第 N 步与详情开关；表/合计仅根会话，子智能体在事件行与子智能体卡片中体现", "轮次 / 步骤"],
        ["触发", "轮次行：用户触发文本 + 自动化/附件标记；步骤行：开始时间（MM-DD HH:MM:SS.mmm）与距上步间隔（≥1s）；悬停看完整提示词", "触发"],
        ["执行内容", "轮次行：工具 Top3 + 合计；步骤行：根工具调用与参数摘要、回答预览；无工具时为回复/思考摘要；失败标红", "执行内容"],
        ["上下文", "上下文 = prompt（input + cacheRead + cacheWrite，不含 output）；最新 = 该步骤值（未上报步骤沿用上一步）；累计 = 各步骤之和；增量 = 与上一步/上一轮之差（压缩后可为负）；表/合计仅根", "上下文"],
        ["输出", "该步骤 outputTokens（根）", "输出"],
        ["缓存命中", "该步骤 cacheReadTokens / promptTokens（DSH 同口径，上限 100%）；轮次按 token 加权", "缓存命中"],
        ["首 token", "步骤开始 → 首个流式 token（TTFT）；需 runtime 上报 stream timing；轮次/合计为 Σ", "首 token"],
        ["模型用时", "步骤开始 → 模型完成（最后流式 token / assistant/message）；含首 token 等待与生成", "模型用时"],
        ["输出速度", "该步骤输出 token ÷ 解码用时（首 token → assistant/message 完成）；无解码计时时回退模型用时", "输出速度"],
        ["工具用时", "该步骤配对工具调用 call→result 耗时之和；未决调用不计入（显示 ≥）；轮次/合计为 Σ", "工具用时"],
        ["总用时", "步骤开始 → step/end（运行中为到当前时刻）；条形按同轮最大步骤归一；分段：首 token / 解码 / 工具 / 其余", "总用时"]
      ];
      cols.forEach(function (h) { var th = A.el("th", "", h[0]); applyTip(th, h[0], h[1], h[2]); hr.appendChild(th); });
      thead.appendChild(hr); table.appendChild(thead);
      var tbody = document.createElement("tbody");

      var turnMetaMap = {};
      (st.turnsDetail || []).forEach(function (t) { turnMetaMap[String(t.no)] = t; });
      var maxStepByTurn = {};
      st.stepsDetail.forEach(function (s) { var k = String(s.turn); maxStepByTurn[k] = Math.max(maxStepByTurn[k] || 0, s.totalMs || 0); });
      var turnGroups = {}, turnOrder = [];
      st.stepsDetail.forEach(function (s) {
        var tg = turnGroups[String(s.turn)];
        if (!tg) {
          tg = { turn: s.turn, steps: [], trigger: s.trigger || "", startAt: 0, endAt: 0, prompt: 0, promptSum: 0, latestCtx: 0, cacheRead: 0, hasCache: false, modelMs: 0, decodeMs: 0, toolMs: 0, toolPending: 0, firstTokenMs: 0, firstN: 0, output: 0, errors: 0, runtimeErrors: 0, running: false, tools: {}, toolErrors: 0, delta: 0 };
          turnGroups[String(s.turn)] = tg; turnOrder.push(tg);
        }
        tg.steps.push(s);
        if (s.startAt && (!tg.startAt || s.startAt < tg.startAt)) tg.startAt = s.startAt;
        if (s.endAt && s.endAt > tg.endAt) tg.endAt = s.endAt;
        tg.output += s.output || 0;
        if (s.usage) { tg.prompt += s.usage.prompt; tg.promptSum += s.usage.prompt; tg.cacheRead += s.usage.cacheRead; if (s.usage.hasCache) tg.hasCache = true; }
        tg.modelMs += s.modelMs || 0; tg.decodeMs += s.decodeMs || 0; tg.toolMs += s.toolMs || 0;
        tg.toolPending += s.toolPending || 0;
        if (s.firstTokenMs !== null) { tg.firstTokenMs += s.firstTokenMs; tg.firstN += 1; }
        tg.errors += s.errors || 0;
        (s.runtimeEvents || []).forEach(function (er) { if (er.kind === "error") tg.runtimeErrors += 1; });
        if (s.running) tg.running = true;
        s.tools.forEach(function (t) { var n = toolShort(t.name); tg.tools[n] = (tg.tools[n] || 0) + 1; if (t.isError) tg.toolErrors += 1; });
      });
      turnOrder.forEach(function (tg) {
        var lastStep = tg.steps[tg.steps.length - 1];
        tg.latestCtx = lastStep ? lastStep.ctxLatest : 0;
        tg.ctxVal = view.ctxMode === "cumulative" ? tg.promptSum : tg.latestCtx;
        tg.trigger = tg.trigger || (turnMetaMap[String(tg.turn)] || {}).trigger || "";
      });
      turnOrder.forEach(function (tg, idx) { tg.delta = idx > 0 ? (tg.ctxVal - turnOrder[idx - 1].ctxVal) : 0; });
      var maxTurnWall = 0;
      turnOrder.forEach(function (tg) { var w = tg.startAt && tg.endAt && tg.endAt > tg.startAt ? (tg.endAt - tg.startAt) * 1000 : 0; if (w > maxTurnWall) maxTurnWall = w; });

      function tdCell(cls, label, tip) {
        var td = A.el("td", cls || "");
        if (label) td.setAttribute("data-label", label);
        if (tip) applyTip(td, tip[0], tip[1], tip[2]);
        return td;
      }
      function makeTotalBar(totalMs, scaleMs, parts, running) {
        var barEl = A.el("span", "stats-bar-mini is-total" + (running ? " is-running" : ""));
        var total = Math.max(1, totalMs || 0);
        var used = 0;
        (parts || []).forEach(function (p) {
          if (!p[1] || p[1] <= 0) return;
          used += p[1];
          var seg = A.el("span", "stats-bar-seg is-" + p[0]);
          seg.style.width = Math.min(100, Math.max(2, (p[1] / total) * 100)).toFixed(1) + "%";
          barEl.appendChild(seg);
        });
        if (total - used > 0) {
          var rest = A.el("span", "stats-bar-seg is-rest");
          rest.style.width = Math.max(2, ((total - used) / total) * 100).toFixed(1) + "%";
          barEl.appendChild(rest);
        }
        barEl.style.width = Math.max(6, Math.min(100, Math.round((total / Math.max(1, scaleMs)) * 100))) + "%";
        return barEl;
      }

      function appendTurnRow(tg) {
        var tr = document.createElement("tr");
        var tm = turnMetaMap[String(tg.turn)] || {};
        var folded = !!view.turnFolded[String(tg.turn)];
        var hasErr = !!(tg.errors || tg.runtimeErrors || tm.error);
        tr.className = "stats-step stats-turn-row" + (hasErr ? " has-error" : "") + (tg.running ? " is-running" : "") + (folded ? " is-folded" : "");
        tr.setAttribute("data-turn", String(tg.turn));
        var td0 = tdCell("stats-turn", "轮次");
        var foldBtn = A.el("button", "stats-turn-fold", folded ? "▸" : "▾");
        foldBtn.type = "button";
        foldBtn.setAttribute("data-stats-turn-fold", String(tg.turn));
        foldBtn.setAttribute("aria-expanded", folded ? "false" : "true");
        foldBtn.setAttribute("aria-label", "展开或折叠第 " + tg.turn + " 轮");
        foldBtn.addEventListener("click", function () { view.turnFolded[String(tg.turn)] = !view.turnFolded[String(tg.turn)]; renderStatsPanel(); });
        td0.appendChild(foldBtn);
        td0.appendChild(A.el("strong", "", "第 " + tg.turn + " 轮"));
        td0.appendChild(A.el("span", "stats-sub", " · " + tg.steps.length + " 步" + (tg.startAt ? " · " + fmtStamp(tg.startAt) : "")));
        if (tg.errors) td0.appendChild(A.el("span", "stats-badge is-error", "失败 " + tg.errors));
        if (tg.runtimeErrors || tm.error) td0.appendChild(A.el("span", "stats-badge is-error", "错误" + (tg.runtimeErrors > 1 ? " " + tg.runtimeErrors : "")));
        if (tg.running) td0.appendChild(A.el("span", "stats-badge is-running", "进行中"));
        applyTip(td0, "第 " + tg.turn + " 轮", (tm.error ? tm.error + " · " : "") + "根步骤 " + tg.steps.length + " 步 · 工具 " + tg.steps.reduce(function (n, s) { return n + s.tools.length; }, 0) + " 次；点击 ▾ 折叠/展开本轮步骤", "轮次聚合根步骤");
        tr.appendChild(td0);

        var td1 = tdCell("stats-trigger", "触发");
        if (tg.trigger) {
          td1.appendChild(A.el("span", "stats-trigger-text", norm(tg.trigger).slice(0, 90)));
          applyTip(td1, "本轮触发", tg.trigger + (tg.startAt ? " · " + fmtStamp(tg.startAt) : ""), "用户输入（截断）");
        } else td1.textContent = "—";
        if (tm.unattended || tg.unattended) td1.appendChild(A.el("span", "stats-pill is-auto", "自动化"));
        if (tm.attachments || tg.attachments) td1.appendChild(A.el("span", "stats-pill", "附件 ×" + (tm.attachments || tg.attachments)));
        if (tm.source || tg.source) td1.appendChild(A.el("span", "stats-pill", String(tm.source || tg.source).slice(0, 18)));
        if (tm.sender || tg.sender) td1.appendChild(A.el("span", "stats-pill", String(tm.sender || tg.sender).slice(0, 18)));
        tr.appendChild(td1);

        var td2 = tdCell("stats-tools", "执行内容");
        var tn = Object.keys(tg.tools);
        if (tn.length) {
          tn.slice(0, 3).forEach(function (n) { td2.appendChild(A.el("span", "stats-tool-chip", n + (tg.tools[n] > 1 ? " ×" + tg.tools[n] : ""))); });
          if (tn.length > 3) td2.appendChild(A.el("span", "stats-tool-more", "其他 " + (tn.length - 3) + " 项"));
          if (tg.toolErrors) td2.appendChild(A.el("span", "stats-tool-chip is-error", "失败 " + tg.toolErrors));
        }
        var lastStep = tg.steps[tg.steps.length - 1];
        var ans = lastStep ? norm(lastStep.outputText || "").slice(0, 80) : "";
        if (ans) td2.appendChild(A.el("span", "stats-exec-text stats-answer-preview", (tn.length ? "回答 · " : "") + ans));
        else if (!tn.length) td2.appendChild(A.el("span", "stats-exec-text", tg.running ? "生成中…" : hasErr ? "失败 / 中断" : "无工具调用"));
        if (!tn.length && lastStep && lastStep.thinking && !ans) td2.appendChild(A.el("span", "stats-exec-text stats-answer-preview", "思考 · " + norm(lastStep.thinking).slice(0, 60)));
        tr.appendChild(td2);

        var ctxTd = tdCell("is-num stats-ctx", "上下文", ["上下文（" + (view.ctxMode === "cumulative" ? "累计" : "最新") + "）", view.ctxMode === "cumulative" ? "累计 = 本轮各根步骤 prompt 之和" : "最新 = 本轮最后一个根步骤 prompt（未上报步骤沿用上一步）", "表/合计仅根会话"]);
        if (tg.ctxVal) ctxTd.appendChild(A.el("span", "", compactNum(tg.ctxVal))); else ctxTd.textContent = "—";
        if (view.delta && tg.delta) ctxTd.appendChild(A.el("span", "stats-delta" + (tg.delta < 0 ? " is-neg" : ""), (tg.delta > 0 ? " +" : " −") + compactNum(Math.abs(tg.delta))));
        tr.appendChild(ctxTd);

        var outTd = tdCell("is-num stats-out", "输出");
        outTd.textContent = tg.output ? compactNum(tg.output) : "—";
        tr.appendChild(outTd);

        var cacheTd = tdCell("is-num stats-cache", "缓存命中");
        cacheTd.textContent = tg.hasCache ? fmtPct(cacheHitRate(tg.cacheRead, tg.prompt)) : "—";
        if (tg.hasCache) applyTip(cacheTd, "轮次缓存命中", "加权：Σ cacheRead(" + compactNum(tg.cacheRead) + ") ÷ Σ prompt(" + compactNum(tg.prompt) + ") = " + fmtPct(cacheHitRate(tg.cacheRead, tg.prompt)), "按 token 加权，根会话");
        tr.appendChild(cacheTd);

        var ttftTd = tdCell("is-num stats-ttft", "首 token");
        ttftTd.textContent = tg.firstN ? fmtMs(tg.firstTokenMs) : "—";
        if (tg.firstN) applyTip(ttftTd, "轮次首 token", "Σ 各步 TTFT（" + tg.firstN + " 步有 timing）= " + fmtMs(tg.firstTokenMs), "首 token 等待之和");
        tr.appendChild(ttftTd);

        var modelTd = tdCell("is-num stats-model", "模型用时");
        modelTd.textContent = tg.modelMs ? fmtMs(tg.modelMs) : "—";
        tr.appendChild(modelTd);

        var tpsTd = tdCell("is-num stats-tps", "输出速度");
        var tSpeed = tg.output && tg.decodeMs ? tg.output / (tg.decodeMs / 1000) : 0;
        tpsTd.textContent = tSpeed ? Math.round(tSpeed) + " tok/s" : "—";
        if (tSpeed) applyTip(tpsTd, "轮次输出速度", "Σoutput " + compactNum(tg.output) + " ÷ Σ解码 " + fmtMs(tg.decodeMs) + " = " + Math.round(tSpeed) + " tok/s", "解码速率（首 token 后）");
        tr.appendChild(tpsTd);

        var toolTd = tdCell("is-num stats-tooltime", "工具用时");
        if (tg.toolMs) toolTd.textContent = (tg.toolPending ? "≥ " : "") + fmtMs(tg.toolMs);
        else if (tg.toolPending) toolTd.textContent = "≥ 等待 " + tg.toolPending;
        else toolTd.textContent = "—";
        applyTip(toolTd, "工具用时", "Σ 根工具 call→result = " + (tg.toolMs ? fmtMs(tg.toolMs) : "—") + (tg.toolPending ? "；另有 " + tg.toolPending + " 个未决调用（≥）" : "") + "；条形在总用时列展示", "根工具耗时之和");
        tr.appendChild(toolTd);

        var wall = tg.startAt && tg.endAt && tg.endAt > tg.startAt ? (tg.endAt - tg.startAt) * 1000 : 0;
        var totalTd = tdCell("is-num stats-total-time", "总用时");
        if (wall) {
          totalTd.appendChild(makeTotalBar(wall, Math.max(1, maxTurnWall), [["ttft", tg.firstTokenMs], ["decode", tg.decodeMs], ["tool", tg.toolMs]], tg.running));
          totalTd.appendChild(A.el("span", "", (tg.running ? "≥ " : "") + fmtMs(wall)));
          var rest = Math.max(0, wall - (tg.firstTokenMs + tg.decodeMs + tg.toolMs));
          applyTip(totalTd, "第 " + tg.turn + " 轮总用时", "轮次首步开始→末步结束；首 token " + (tg.firstN ? fmtMs(tg.firstTokenMs) : "—") + " · 解码 " + (tg.decodeMs ? fmtMs(tg.decodeMs) : "—") + " · 工具 " + (tg.toolMs ? fmtMs(tg.toolMs) : "—") + " · 其余 " + fmtMs(rest) + (tg.running ? " · 进行中（≥）" : ""), "含轮内工具/等待，不含轮间空闲");
        } else totalTd.textContent = "—";
        tr.appendChild(totalTd);
        return tr;
      }

      var prevStepByTurn = {};
      var renderedTurns = {};
      st.stepsDetail.forEach(function (s) {
        var key = String(s.turn);
        if (!renderedTurns[key] && turnGroups[key]) {
          renderedTurns[key] = true;
          tbody.appendChild(appendTurnRow(turnGroups[key]));
        }
        if (view.turnFolded[key]) { prevStepByTurn[key] = s; return; }
        var stepHasErr = (s.runtimeEvents || []).some(function (er) { return er.kind === "error"; });
        var tr = document.createElement("tr");
        tr.className = "stats-step is-substep" + (s.errors || stepHasErr ? " has-error" : "") + (s.running ? " is-running" : "");
        tr.setAttribute("data-step-key", s.key);
        var td0 = tdCell("stats-turn", "步骤");
        td0.appendChild(A.el("strong", "", "第 " + s.step + " 步"));
        var detailOpen = view.expandAll || !!state.statsOpen[s.key];
        var detailBtn = A.el("button", "stats-detail-btn", detailOpen ? "收起" : "详情");
        detailBtn.type = "button";
        detailBtn.setAttribute("data-stats-detail", s.key);
        detailBtn.setAttribute("aria-expanded", detailOpen ? "true" : "false");
        detailBtn.addEventListener("click", function () {
          if (view.expandAll) { view.expandAll = false; st.stepsDetail.forEach(function (x) { state.statsOpen[x.key] = x.key !== s.key; }); }
          else state.statsOpen[s.key] = !state.statsOpen[s.key];
          renderStatsPanel();
        });
        td0.appendChild(detailBtn);
        td0.appendChild(A.el("span", "stats-sub", " · 第 " + s.turn + " 轮"));
        if (s.errors) td0.appendChild(A.el("span", "stats-badge is-error", "失败 " + s.errors));
        if (s.running) td0.appendChild(A.el("span", "stats-badge is-running", "进行中"));
        if (s.firstTokenMs === null && s.modelMs === null) td0.appendChild(A.el("span", "stats-badge is-unknown", "起止未知"));
        tr.appendChild(td0);

        var prev = prevStepByTurn[key] || null;
        var gap = prev && prev.startAt && s.startAt && s.startAt > prev.startAt ? (s.startAt - prev.startAt) : 0;
        var td1 = tdCell("stats-trigger", "触发");
        td1.appendChild(A.el("span", "stats-trigger-time", s.startAt ? fmtStamp(s.startAt) : "—"));
        if (gap >= 1) td1.appendChild(A.el("span", "stats-gap", "距上步 " + fmtMs(gap * 1000)));
        if (s.trigger) applyTip(td1, "触发提示词", s.trigger + (s.startAt ? " · " + fmtStamp(s.startAt) : ""), "本轮用户输入（截断）；完整内容见对话页");
        tr.appendChild(td1);

        var td2 = tdCell("stats-tools", "执行内容");
        if (s.tools.length) {
          var seen = {};
          s.tools.forEach(function (t) {
            var n = toolShort(t.name);
            seen[n] = (seen[n] || 0) + 1;
          });
          Object.keys(seen).forEach(function (n) {
            var b = A.el("span", "stats-tool-chip" + (s.tools.some(function (t) { return toolShort(t.name) === n && t.isError; }) ? " is-error" : ""), n + (seen[n] > 1 ? " ×" + seen[n] : ""));
            td2.appendChild(b);
          });
          s.tools.slice(0, 1).forEach(function (t) {
            var argsPreview = norm(t.args || "").slice(0, 70);
            if (argsPreview && argsPreview !== "{}") td2.appendChild(A.el("span", "stats-tool-args", " " + argsPreview));
          });
        }
        var ansPreview = norm(s.outputText || "").slice(0, 90);
        if (ansPreview) td2.appendChild(A.el("span", "stats-exec-text stats-answer-preview", (s.tools.length ? "回答 · " : "") + ansPreview));
        else if (!s.tools.length) td2.appendChild(A.el("span", "stats-exec-text", s.running ? "生成中…" : (s.thinking ? "思考 · " + norm(s.thinking).slice(0, 70) : "—")));
        tr.appendChild(td2);

        var ctxVal = statsStepContext(s, view);
        var ctxTd = tdCell("is-num stats-ctx", "上下文", ["上下文（" + (view.ctxMode === "cumulative" ? "累计" : "最新") + "）", (view.ctxMode === "cumulative" ? "累计 = 各步骤 prompt 之和" : "最新 = 该步骤 prompt（input + cacheRead + cacheWrite）") + (s.usage ? "；本步 prompt " + compactNum(s.usage.prompt) + " = 未缓存 " + compactNum(s.usage.input) + " + 读 " + compactNum(s.usage.cacheRead) + " + 写 " + compactNum(s.usage.cacheWrite) + "；output " + compactNum(s.usage.output) + " 不计入上下文" : "；该步骤未上报 usage，沿用上一步"), s.ctxDelta ? "增量 " + (s.ctxDelta > 0 ? "+" : "−") + compactNum(Math.abs(s.ctxDelta)) : ""]);
        if (ctxVal) ctxTd.appendChild(A.el("span", "", compactNum(ctxVal))); else ctxTd.textContent = "—";
        if (view.delta && s.ctxDelta) ctxTd.appendChild(A.el("span", "stats-delta" + (s.ctxDelta < 0 ? " is-neg" : ""), (s.ctxDelta > 0 ? " +" : " −") + compactNum(Math.abs(s.ctxDelta))));
        if (view.ctxMode === "cumulative" && s.ctxLatest) ctxTd.appendChild(A.el("span", "stats-sub", " 本步 " + compactNum(s.ctxLatest)));
        tr.appendChild(ctxTd);

        var outTd = tdCell("is-num stats-out", "输出");
        outTd.textContent = s.output ? compactNum(s.output) : "—";
        tr.appendChild(outTd);

        var cacheTd = tdCell("is-num stats-cache", "缓存命中");
        cacheTd.textContent = s.usage && s.usage.hasCache ? fmtPct(s.usage.hit) : "—";
        if (s.usage && s.usage.hasCache) applyTip(cacheTd, "缓存命中", "cacheRead " + compactNum(s.usage.cacheRead) + " ÷ prompt " + compactNum(s.usage.prompt) + " = " + fmtPct(s.usage.hit) + (s.usage.hit !== null && s.usage.hit < 0.01 && s.usage.prompt > 0 ? " · 缓存未命中" : ""), "根步骤口径，上限 100%");
        tr.appendChild(cacheTd);

        var ttftTd = tdCell("is-num stats-ttft", "首 token");
        ttftTd.textContent = s.firstTokenMs !== null ? fmtMs(s.firstTokenMs) : "—";
        if (s.firstTokenMs === null) applyTip(ttftTd, "首 token 未知", "runtime 未上报流式 timing（或旧会话缺少 step/start）；显示 — 而不是 0", "起止未知");
        tr.appendChild(ttftTd);

        var modelTd = tdCell("is-num stats-model", "模型用时");
        modelTd.textContent = s.modelMs !== null ? fmtMs(s.modelMs) : "—";
        tr.appendChild(modelTd);

        var tpsTd = tdCell("is-num stats-tps", "输出速度");
        tpsTd.textContent = s.outputSpeed ? Math.round(s.outputSpeed) + " tok/s" : "—";
        if (s.outputSpeed) applyTip(tpsTd, "输出速度", "output " + compactNum(s.output) + " ÷ 解码 " + fmtMs(s.decodeMs) + " = " + Math.round(s.outputSpeed) + " tok/s" + (s.firstAt && s.lastAt ? "" : "（回退模型用时）"), "解码速率（首 token 后）");
        tr.appendChild(tpsTd);

        var toolTd = tdCell("is-num stats-tooltime", "工具用时");
        if (s.toolMs) toolTd.textContent = (s.toolPending ? "≥ " : "") + fmtMs(s.toolMs);
        else if (s.toolPending) toolTd.textContent = "≥ 等待 " + s.toolPending;
        else toolTd.textContent = "—";
        if (s.toolMs || s.toolPending) applyTip(toolTd, "工具用时", "Σ 配对 call→result = " + (s.toolMs ? fmtMs(s.toolMs) : "—") + (s.toolPending ? "；未决 " + s.toolPending + " 个（≥）" : ""), "未决调用不计入");
        tr.appendChild(toolTd);

        var stepTotalTd = tdCell("is-num stats-total-time", "总用时");
        var maxStep = Math.max(1, maxStepByTurn[String(s.turn)] || 0);
        if (s.totalMs) {
          stepTotalTd.appendChild(makeTotalBar(s.totalMs, maxStep, [["ttft", s.firstTokenMs], ["decode", s.decodeMs], ["tool", s.toolMs]], s.running));
          stepTotalTd.appendChild(A.el("span", "", (s.running ? "≥ " : "") + fmtMs(s.totalMs)));
          var rest = Math.max(0, s.totalMs - ((s.firstTokenMs || 0) + (s.decodeMs || 0) + (s.toolMs || 0)));
          applyTip(stepTotalTd, "第 " + s.turn + " 轮 · 第 " + s.step + " 步总用时", "开始 " + (s.startAt ? fmtStamp(s.startAt) : "—") + " · 首 token " + (s.firstTokenMs !== null ? fmtMs(s.firstTokenMs) : "—") + " · 解码 " + (s.decodeMs !== null ? fmtMs(s.decodeMs) : "—") + " · 工具 " + (s.toolMs ? fmtMs(s.toolMs) : "—") + " · 其余 " + fmtMs(rest) + " · 总 " + (s.running ? "≥ " : "") + fmtMs(s.totalMs), "条形按同轮最大步骤归一；分段：首 token / 解码 / 工具 / 其余");
        } else stepTotalTd.textContent = "—";
        tr.appendChild(stepTotalTd);
        tbody.appendChild(tr);
        prevStepByTurn[key] = s;

        if (view.events) {
          statsEventRows(s, view).forEach(function (er) {
            var evTr = document.createElement("tr");
            evTr.className = "stats-event-row is-" + er.kind + (er.kind === "error" ? " is-error" : "");
            var evTd = A.el("td", "");
            evTd.setAttribute("colspan", "11");
            var inner = A.el("div", "stats-event-inner");
            inner.appendChild(A.el("span", "stats-event-indent", "↳"));
            inner.appendChild(A.el("span", "stats-event-time", er.at ? fmtClockMs(er.at) : ""));
            inner.appendChild(A.el("span", "stats-event-badge is-" + er.kind, EVENT_KIND_LABEL[er.kind] || "事件"));
            if (er.name) inner.appendChild(A.el("span", "stats-event-name", er.name));
            if (er.text) inner.appendChild(A.el("span", "stats-event-text", er.text));
            if (er.ms) inner.appendChild(A.el("span", "stats-event-dur", fmtMs(er.ms)));
            if (er.full) applyTip(inner, er.name || "事件", String(er.full).slice(0, 1400), "事件行不参与步骤/合计");
            evTd.appendChild(inner);
            evTr.appendChild(evTd);
            tbody.appendChild(evTr);
          });
        }
        if (detailOpen) {
          var det = document.createElement("tr");
          det.className = "stats-detail-row";
          var detTd = A.el("td", "");
          detTd.setAttribute("colspan", "11");
          var grid = A.el("div", "stats-detail-grid");
          var timing = A.el("div", "stats-detail-card");
          timing.appendChild(A.el("div", "stats-detail-title", "计时与上下文"));
          [
            ["步骤开始", s.startAt ? fmtStamp(s.startAt) : "—"],
            ["步骤结束", s.ended && s.endAt ? fmtStamp(s.endAt) : (s.running ? "进行中" : (s.endAt ? fmtStamp(s.endAt) : "—"))],
            ["首 token", s.firstTokenMs !== null ? fmtMs(s.firstTokenMs) : "—"],
            ["首 token → 完成", s.decodeMs !== null ? fmtMs(s.decodeMs) : "—"],
            ["模型用时", s.modelMs !== null ? fmtMs(s.modelMs) : "—"],
            ["工具用时", s.toolMs ? fmtMs(s.toolMs) + (s.toolPending ? "（≥，进行中 " + s.toolPending + "）" : "") : (s.toolPending ? "≥ 等待 " + s.toolPending : "—")],
            ["总用时", s.totalMs !== null ? (s.running ? "≥ " : "") + fmtMs(s.totalMs) : "—"],
            ["Usage", s.usage ? ("total " + compactNum(s.usage.total) + " = ↑" + compactNum(s.usage.prompt) + "（未缓存 " + compactNum(s.usage.input) + " / 读 " + compactNum(s.usage.cacheRead) + " / 写 " + compactNum(s.usage.cacheWrite) + "）+ ↓" + compactNum(s.usage.output)) : "未上报"]
          ].forEach(function (pair) { var line = A.el("div", "stats-detail-line"); line.appendChild(A.el("span", "stats-detail-k", pair[0])); line.appendChild(A.el("span", "stats-detail-v", pair[1])); timing.appendChild(line); });
          grid.appendChild(timing);
          var toolsCard = A.el("div", "stats-detail-card");
          toolsCard.appendChild(A.el("div", "stats-detail-title", "工具与结果（" + s.tools.length + "）"));
          if (!s.tools.length) toolsCard.appendChild(A.el("div", "stats-detail-empty", "本步骤没有根工具调用。"));
          s.tools.forEach(function (t) {
            var item = A.el("div", "stats-detail-tool" + (t.isError ? " is-error" : ""));
            item.appendChild(A.el("div", "stats-detail-tool-head", toolShort(t.name) + (t.isError ? " · 失败" : "") + (t.resAt && t.at ? " · " + fmtMs(Math.max(0, (t.resAt - t.at) * 1000)) : " · 进行中")));
            if (t.args) item.appendChild(A.el("pre", "stats-detail-pre", String(t.args).slice(0, 900)));
            if (t.result) item.appendChild(A.el("pre", "stats-detail-pre is-result", String(t.result).slice(0, 900)));
            toolsCard.appendChild(item);
          });
          if (s.outputText) {
            var outCard = A.el("div", "stats-detail-card");
            outCard.appendChild(A.el("div", "stats-detail-title", "助手输出"));
            outCard.appendChild(A.el("pre", "stats-detail-pre", String(s.outputText).slice(0, 1400)));
            grid.appendChild(outCard);
          }
          if (s.thinking) {
            var thCard = A.el("div", "stats-detail-card");
            thCard.appendChild(A.el("div", "stats-detail-title", "思考"));
            thCard.appendChild(A.el("pre", "stats-detail-pre", String(s.thinking).slice(0, 1000)));
            grid.appendChild(thCard);
          }
          grid.appendChild(toolsCard);
          detTd.appendChild(grid);
          det.appendChild(detTd);
          tbody.appendChild(det);
        }
      });
      if (!st.stepsDetail.length) {
        var emptyTr = document.createElement("tr");
        emptyTr.className = "stats-empty-row";
        var emptyTd = A.el("td", "stats-empty", "暂无统计；发送消息后显示每步 Token、缓存命中、上下文与计时。");
        emptyTd.setAttribute("colspan", "11");
        emptyTr.appendChild(emptyTd); tbody.appendChild(emptyTr);
      } else if (view.totals) {
        var totalTr = document.createElement("tr");
        totalTr.className = "stats-total";
        var tt0 = tdCell("stats-turn", "合计");
        tt0.appendChild(A.el("strong", "", "合计"));
        tt0.appendChild(A.el("span", "stats-sub", " · " + st.turns + " 轮 · " + st.steps + " 步"));
        applyTip(tt0, "合计", "共 " + st.turns + " 轮 · " + st.steps + " 根步骤；表/合计仅根会话（子智能体见事件行与卡片子行）", "根会话合计");
        totalTr.appendChild(tt0);
        var tTrig = tdCell("stats-trigger", "触发");
        tTrig.textContent = "—";
        totalTr.appendChild(tTrig);
        var tTools = tdCell("stats-tools", "执行内容");
        tTools.textContent = "根工具 " + st.rootToolCalls + " 次" + (st.rootToolErrors ? " · 失败 " + st.rootToolErrors : "") + (st.toolPending ? " · 进行中 " + st.toolPending : "");
        if (st.childTools) tTools.appendChild(A.el("span", "stats-sub", " · 子工具 " + st.childTools + " 次另计"));
        totalTr.appendChild(tTools);
        var sumPrompt = st.stepsDetail.reduce(function (n, s) { return n + (s.usage ? s.usage.prompt : 0); }, 0);
        var tCtx = tdCell("is-num stats-ctx", "上下文");
        tCtx.textContent = view.ctxMode === "cumulative" ? (sumPrompt ? compactNum(sumPrompt) : "—") : (st.lastCtx ? compactNum(st.lastCtx) : "—");
        applyTip(tCtx, "合计上下文", view.ctxMode === "cumulative" ? "累计 = 各根步骤 prompt 之和" : "最新 = 最后一个根步骤 prompt；切到累计可看各步 prompt 之和", "合计行随上下文口径");
        if (view.ctxMode === "latest" && sumPrompt) tCtx.appendChild(A.el("span", "stats-sub", " 累计 " + compactNum(sumPrompt)));
        totalTr.appendChild(tCtx);
        var tOut = tdCell("is-num stats-out", "输出");
        tOut.textContent = st.rootOutput ? compactNum(st.rootOutput) : "—";
        totalTr.appendChild(tOut);
        var tCache = tdCell("is-num stats-cache", "缓存命中");
        tCache.textContent = st.rootHasCache ? fmtPct(st.rootCacheHit) : "—";
        if (st.rootHasCache) applyTip(tCache, "合计缓存命中", "加权：cacheRead " + compactNum(st.rootCacheRead) + " ÷ prompt " + compactNum(st.rootPrompt) + " = " + fmtPct(st.rootCacheHit), "根会话，按 token 加权");
        totalTr.appendChild(tCache);
        var tTtft = tdCell("is-num stats-ttft", "首 token");
        tTtft.textContent = st.firstTokenCount ? fmtMs(st.rootFirstSum || 0) : "—";
        if (st.firstTokenCount) applyTip(tTtft, "合计首 token", "Σ 各根步骤 TTFT = " + fmtMs(st.rootFirstSum || 0) + "（" + st.firstTokenCount + " 步有 timing；平均 " + fmtMs(st.firstTokenAvg || 0) + "）", "Σ 首 token 等待");
        totalTr.appendChild(tTtft);
        var tModel = tdCell("is-num stats-model", "模型用时");
        tModel.textContent = st.rootModelMs ? fmtMs(st.rootModelMs) : "—";
        totalTr.appendChild(tModel);
        var tTps = tdCell("is-num stats-tps", "输出速度");
        tTps.textContent = st.rootSpeed ? Math.round(st.rootSpeed) + " tok/s" : "—";
        if (st.rootSpeed) applyTip(tTps, "合计输出速度", "Σoutput " + compactNum(st.rootOutput) + " ÷ Σ解码 " + fmtMs(st.rootDecodeMs) + " = " + Math.round(st.rootSpeed) + " tok/s", "根会话解码速率");
        totalTr.appendChild(tTps);
        var tTool = tdCell("is-num stats-tooltime", "工具用时");
        tTool.textContent = st.rootToolMs ? fmtMs(st.rootToolMs) : "—";
        if (st.rootToolMs) applyTip(tTool, "合计工具用时", "Σ 根工具 call→result = " + fmtMs(st.rootToolMs) + "；未决调用不计入", "根会话工具耗时之和");
        totalTr.appendChild(tTool);
        var wallTotal = (st.rootModelMs || 0) + (st.rootToolMs || 0);
        var wallFallback = wallTotal || st.rootTotalMs || 0;
        var anyRunning = st.stepsDetail.some(function (s) { return s.running; });
        var tWall = tdCell("is-num stats-total-time", "总用时");
        if (wallFallback) {
          tWall.appendChild(makeTotalBar(wallFallback, wallFallback, [["ttft", st.rootFirstSum || 0], ["decode", st.rootDecodeMs || 0], ["tool", st.rootToolMs || 0]], anyRunning));
          tWall.appendChild(A.el("span", "", (anyRunning ? "≥ " : "") + fmtMs(wallFallback)));
          applyTip(tWall, "合计总用时", "合计总用时 = 模型 " + (st.rootModelMs ? fmtMs(st.rootModelMs) : "—") + " + 工具 " + (st.rootToolMs ? fmtMs(st.rootToolMs) : "—") + " = " + fmtMs(wallFallback) + "；不含跨轮空隙" + (wallTotal ? "" : "（旧会话缺少模型/工具计时，回退 Σ步骤总用时）") + (anyRunning ? "；运行中为 ≥ 当前已用，未决工具未计入" : ""), "合计总用时 = 模型 + 工具（根）；不含跨轮空隙");
        } else tWall.textContent = "—";
        totalTr.appendChild(tWall);
        tbody.appendChild(totalTr);
      }
      table.appendChild(tbody);
      tableWrap.appendChild(table);
      wrap.appendChild(tableWrap);
      var footBits = [
        "本窗口 " + st.turns + " 轮 · " + st.steps + " 步",
        "根工具 " + st.rootToolCalls + (st.rootToolErrors ? "（失败 " + st.rootToolErrors + "）" : ""),
        "子工具 " + st.subTools,
        "子智能体 " + st.subagents + (st.subSteps ? "（" + st.subSteps + " 步）" : ""),
        "后台任务 " + st.jobs + (st.jobSource === "state" ? "（状态兜底）" : ""),
        "上下文 " + (st.lastCtx ? compactNum(st.lastCtx) + (st.contextPct !== null ? "（≈" + st.contextPct + "%）" : "（窗口未上报）") : "—"),
        "表/合计仅根会话；事件行含子智能体/审批/错误/压缩"
      ];
      var foot = A.el("div", "stats-foot", footBits.join(" · "));
      applyTip(foot, "统计口径", "上下文 = prompt = input + cacheRead + cacheWrite（不含 output）；缓存命中 = cacheRead / prompt（上限 100%）；首 token = 步骤开始→首个流式 token；模型用时 = 步骤开始→assistant/message；输出速度 = output ÷ 解码用时；工具用时 = Σ(call→result)；总用时 = step/start→step/end（合计 = 模型+工具，不含跨轮空隙）；卡片为根会话口径，子智能体在子行/事件行/轨迹；后台任务按 job.* 事件计数。", "表/合计仅根；事件行不参与合计");
      wrap.appendChild(foot);
      panel.appendChild(wrap);
    }

    function updateTabsUI() {
      var empty = document.body.classList.contains("is-chat-empty");
      var show = !empty && (state.active || state.events.length || state.pendingUser);
      if (els.tabs) els.tabs.hidden = !show;
      if (els.modeChip) els.modeChip.hidden = !show;
      var tab = show ? (state.activeTab || "chat") : "chat";
      A.qsa("[data-h2a-tab]").forEach(function (b) {
        var on = b.getAttribute("data-h2a-tab") === tab;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-selected", on ? "true" : "false");
        b.tabIndex = on ? 0 : -1;
      });
      if (els.scroll) els.scroll.hidden = show && tab !== "chat";
      var shellNode = document.querySelector(".chat-shell");
      if (shellNode) shellNode.setAttribute("data-chat-view", show && tab !== "chat" ? tab : "chat");
      if (els.panelTrajectory) els.panelTrajectory.hidden = !(show && tab === "trajectory");
      if (els.panelStats) els.panelStats.hidden = !(show && tab === "stats");
      collectTeam();
      var scope = currentScope();
      var scopeChildren = scopeDirectChildren(scope);
      var scopeJobs = ownJobsForScope(scope);
      if (els.subagentsChip) els.subagentsChip.hidden = !show;
      if (els.jobsChip) els.jobsChip.hidden = !show;
      var loadingStats = !!state.autoLoading;
      if (els.subagentsCount) els.subagentsCount.textContent = loadingStats ? "…" : String(scopeChildren.length);
      if (els.jobsCount) els.jobsCount.textContent = loadingStats ? "…" : String(scopeJobs.running);
      if (show && tab === "trajectory") renderTrajectory();
      if (show && tab === "stats") renderStatsPanel();
      updateEarlierBar();
      syncTurnRail();
      updateToBottom();
    }

    function setActiveTab(tab) {
      state.activeTab = normalizeTab(tab);
      if (state.active && state.active.id) writeStore(tabStoreKey(state.active.id), state.activeTab);
      syncRoute();
      closePopovers();
      closeComposerMenus();
      updateTabsUI();
      if (state.activeTab === "chat") { try { scrollBottom(false); } catch (err) {} syncTurnRail(true); }
      updateToBottom();
    }

    function updateHeader() {
      collectTeam();
      collectJobs();
      updateTabsUI();
      var pv = els.preset ? els.preset.value : "standard";
      if (els.modeChip) { els.modeChip.textContent = presetShort(pv); applyTip(els.modeChip, "会话模式 · " + presetShort(pv), PRESET_DESC[pv] || pv); }
      if (state.autoLoading) {
        var loadedNow = (state.events || []).length;
        var totalNow = Number(state.eventsTotal) || loadedNow;
        applyTip(els.subagentsChip, "子智能体（加载中）", "正在补齐全量事件用于统计/头部/团队/子代理（已加载 " + loadedNow + " / 共 " + totalNow + " 条）；完成后显示当前代理直接子代。", "统计加载中");
        applyTip(els.jobsChip, "后台任务（加载中）", "正在补齐全量事件用于统计/头部/团队/子代理（已加载 " + loadedNow + " / 共 " + totalNow + " 条）；完成后显示当前代理自己名下后台任务。", "统计加载中");
        if (els.subagentsChip) els.subagentsChip.setAttribute("data-running", "…");
        if (els.jobsChip) els.jobsChip.setAttribute("data-running", "…");
        return;
      }
      var scope = currentScope();
      var scopeChildren = scopeDirectChildren(scope);
      var scopeJobs = ownJobsForScope(scope);
      var scopeName = scopeLabel(scope);
      var runningAgents = scopeChildrenRunning(scopeChildren);
      var doneJobs = scopeJobs.items.filter(function (j) { return !agentJobIsRunning(j); }).length;
      applyTip(els.subagentsChip, "子智能体（当前视角）", "当前视角：" + scopeName + " · 直接子代 " + scopeChildren.length + " 个（运行中 " + runningAgents + " · 已结束 " + (scopeChildren.length - runningAgents) + "）。点击查看并下钻；子代理过程记录在「轨迹」。", "根=根的子代；子=子的子代");
      applyTip(els.jobsChip, "后台任务（当前视角）", "当前视角：" + scopeName + " · 自己名下后台任务 进行中 " + scopeJobs.running + " · 已结束 " + doneJobs + "。来自 DSH 运行时 job/registered · job/settled 事件；点击查看列表。", "只统计当前代理自己名下任务");
      if (els.subagentsChip) { els.subagentsChip.setAttribute("data-running", String(runningAgents)); els.subagentsChip.setAttribute("data-count", String(scopeChildren.length)); }
      if (els.jobsChip) { els.jobsChip.setAttribute("data-running", String(scopeJobs.running)); els.jobsChip.setAttribute("data-count", String(scopeJobs.items.length)); }
    }

    function openLightbox(src) {
      if (!src || !els.lightbox || !els.lightboxImg) return;
      els.lightboxImg.src = src;
      els.lightbox.hidden = false;
    }

    function closeLightbox() {
      if (els.lightbox) els.lightbox.hidden = true;
      if (els.lightboxImg) els.lightboxImg.removeAttribute("src");
    }

    function ensureLocalImage(img, done) {
      var src = img && img.getAttribute ? img.getAttribute("src") || "" : "";
      var local = localArtifactPath(src);
      if (!local) {
        if (typeof done === "function") done(null, src);
        return false;
      }
      if (img.getAttribute("data-h2a-local-failed") === "1") {
        if (typeof done === "function") done(new Error("本地图片预览失败"));
        return false;
      }
      if (img.__h2aLocalCallbacks) {
        if (typeof done === "function") img.__h2aLocalCallbacks.push(done);
        return true;
      }
      img.__h2aLocalCallbacks = typeof done === "function" ? [done] : [];
      var finish = function (err, url) {
        var callbacks = img.__h2aLocalCallbacks || [];
        img.__h2aLocalCallbacks = null;
        callbacks.forEach(function (cb) {
          try { cb(err, url); } catch (e) { /* ignore */ }
        });
      };
      A.post("/api/files", { action: "artifact", path: local }).then(function (data) {
        var url = data && data.url ? String(data.url) : "";
        if (!url) throw new Error("本地图片预览失败");
        img.title = "点击放大";
        img.src = url;
        finish(null, url);
      }, function (err) {
        img.setAttribute("data-h2a-local-failed", "1");
        img.title = "本地图片预览失败";
        finish(err || new Error("本地图片预览失败"), "");
      });
      return true;
    }

    function renderHero() {
      document.body.classList.add("is-chat-empty");
      A.clear(els.messages);
      els.messages.appendChild(heroNode());
    }

    // PTC 子调用（run_code 内层 bash 等）与上下文注入：DSH 风格嵌套/紧凑行。
    function collectPtcMap() {
      var bySub = {}, order = [];
      (state.events || []).forEach(function (ev) {
        var d = ev.data || {};
        if (ev.type !== "tool.ptc.start" && ev.type !== "tool.ptc.result") return;
        var sub = String(d.subCallId || "");
        if (!sub) return;
        var item = bySub[sub];
        if (!item) {
          item = {
            subCallId: sub,
            rootCallId: String(d.rootCallId || ""),
            parentCallId: String(d.parentCallId || ""),
            name: String(d.name || "tool"),
            arguments: d.arguments || "{}",
            startedAt: 0,
            finishedAt: 0,
            result: null,
            order: order.length,
            depth: 0
          };
          bySub[sub] = item;
          order.push(item);
        }
        if (d.rootCallId) item.rootCallId = String(d.rootCallId);
        if (d.parentCallId) item.parentCallId = String(d.parentCallId);
        if (d.name) item.name = String(d.name);
        if (d.arguments) item.arguments = d.arguments;
        if (ev.type === "tool.ptc.start") {
          if (!item.startedAt) item.startedAt = evAt(ev);
        } else {
          item.finishedAt = evAt(ev);
          item.result = { text: String(d.text || ""), isError: !!d.isError, images: d.images || [] };
        }
      });
      var byRoot = {};
      order.forEach(function (item) {
        var root = item.rootCallId || item.parentCallId || "";
        item.rootCallId = root;
        (byRoot[root] = byRoot[root] || []).push(item);
      });
      Object.keys(byRoot).forEach(function (root) {
        var list = byRoot[root], map = {};
        list.forEach(function (x) { map[x.subCallId] = x; });
        list.forEach(function (x) {
          var depth = 0, p = x.parentCallId, guard = 0;
          while (p && map[p] && guard < 8) { depth += 1; p = map[p].parentCallId; guard += 1; }
          x.depth = depth;
        });
        list.sort(function (a, b) { return a.order - b.order; });
      });
      return { bySub: bySub, byRoot: byRoot };
    }

    function ptcFlowNodes(ptc, rootCallId) {
      var list = (ptc.byRoot && ptc.byRoot[String(rootCallId || "")]) || [];
      return list.map(function (item) {
        var fakeEv = {
          type: "tool.call", seq: 0, time: 0,
          data: { callId: item.subCallId, name: item.name, arguments: item.arguments }
        };
        var res = item.result ? { text: item.result.text, isError: item.result.isError, images: item.result.images } : null;
        var node = toolFlowNode(fakeEv, res);
        node.classList.add("flow-row-ptc");
        node.setAttribute("data-ptc-depth", String(item.depth || 0));
        node.setAttribute("data-ptc-root", String(rootCallId || ""));
        return node;
      });
    }

    var CONTEXT_SKIP_KINDS = {
      "time-context": 1, "ptc-mode": 1, "skill-catalog": 1, "runtime-context": 1,
      "goal": 1, "tool-goal": 1, "tool-jobs": 1, "compact-checkpoint": 1,
      "agent-message": 1, "subagent-settled": 1
    };
    function contextInjectionNode(ev, idx, seen) {
      var d = ev.data || {};
      var kind = String(d.kind || "");
      if (!kind || CONTEXT_SKIP_KINDS[kind]) return null;
      var show = kind.indexOf(":") >= 0 || ["skill-invocation", "agent-instructions", "session-reference", "branch-context", "repeat-tool-reminder"].indexOf(kind) >= 0;
      if (!show) return null;
      var label = String(d.label || kind);
      var key = kind + "|" + label + "|" + (d.turn === undefined ? "" : d.turn) + "|" + (d.step === undefined ? "" : d.step);
      if (seen[key]) return null;
      seen[key] = true;
      var text = String(d.text || "");
      var body = [];
      if (text) {
        var md = A.el("div", "flow-thinking");
        A.markdown(md, text);
        body.push(md);
      }
      var tipDesc = "来源：" + kind;
      if (d.turn !== undefined) tipDesc += " · 第 " + d.turn + " 轮" + (d.step !== undefined ? " / 步 " + d.step : "");
      var node = flowRow({
        key: "ctx-" + idx + "-" + kind, icon: "layers", label: "上下文注入", summary: label,
        content: body, tipTitle: "上下文注入", tipDesc: tipDesc, tipMeta: "点击展开注入内容"
      });
      node.classList.add("flow-row-context");
      node.setAttribute("data-context-kind", kind);
      return node;
    }

    // ---------- turn outline, right-side turn rail, turn-based paging ----------
    function previewText(value, limit) {
      var text = String(value === null || value === undefined ? "" : value).replace(/\s+/g, " ").trim();
      if (text.length <= limit) return text;
      return text.slice(0, Math.max(1, limit - 1)).replace(/\s+$/, "") + "…";
    }
    function turnTimeText(t) {
      var v = Number(t) || 0;
      if (!v) return "";
      if (v > 1e12) v = v / 1000;
      var d = new Date(v * 1000);
      if (isNaN(d.getTime())) return "";
      return (d.getHours() < 10 ? "0" : "") + d.getHours() + ":" + (d.getMinutes() < 10 ? "0" : "") + d.getMinutes();
    }
    function deriveTurnOutline(events) {
      var turns = [], pending = null;
      function nextNo() { return turns.length ? Number(turns[turns.length - 1].n) + 1 : 1; }
      function finalize() {
        if (!pending) return;
        turns.push({ n: nextNo(), seq: pending.seq, time: pending.time, prompt: pending.text, response: "", has_error: false });
        pending = null;
      }
      (events || []).forEach(function (ev) {
        var typ = ev.type || "", d = ev.data || {}, seq = Number(ev.seq) || 0, at = ev.time;
        if (typ === "user.message") {
          if (pending) finalize();
          pending = { seq: seq, text: previewText(d.text || "", 160), time: at };
          return;
        }
        if (typ === "turn.start") {
          var no = parseInt(d.turn, 10);
          if (!no || no <= 0 || (turns.length && no <= Number(turns[turns.length - 1].n))) no = nextNo();
          turns.push({ n: no, seq: pending ? pending.seq : seq, time: pending ? pending.time : at, prompt: pending ? pending.text : "", response: "", has_error: false });
          pending = null;
          return;
        }
        if (typ === "assistant.message") {
          if (turns.length && typeof d.text === "string" && d.text.trim()) turns[turns.length - 1].response = previewText(d.text, 260);
          return;
        }
        if (typ === "run.error") {
          if (turns.length) {
            turns[turns.length - 1].has_error = true;
            if (!turns[turns.length - 1].response && d.message) turns[turns.length - 1].response = previewText("错误：" + d.message, 260);
          }
          return;
        }
        if (typ === "turn.end" && d.reason === "error" && turns.length) turns[turns.length - 1].has_error = true;
      });
      finalize();
      return turns;
    }
    function normalizeTurnOutline(raw) {
      var out = [];
      (raw || []).forEach(function (item) {
        if (!item || typeof item !== "object") return;
        var n = parseInt(item.n !== undefined ? item.n : item.turn, 10);
        if (!n || n <= 0) n = out.length + 1;
        out.push({
          n: n, seq: Number(item.seq) || 0, time: item.time,
          prompt: String(item.prompt || ""), response: String(item.response || ""),
          has_error: !!item.has_error
        });
      });
      out.sort(function (a, b) { return a.n - b.n || a.seq - b.seq; });
      return out;
    }
    function mergeTurnOutlines(base, extra) {
      var map = {}, out = [];
      (base || []).forEach(function (item) { if (item && item.n) { map[item.n] = item; out.push(item); } });
      (extra || []).forEach(function (item) {
        if (!item || !item.n) return;
        var cur = map[item.n];
        if (!cur) { map[item.n] = item; out.push(item); return; }
        if (item.prompt && !cur.prompt) cur.prompt = item.prompt;
        if (item.response && (!cur.response || item.response.length > cur.response.length)) cur.response = item.response;
        if (item.has_error) cur.has_error = true;
        if (!cur.seq && item.seq) cur.seq = item.seq;
        if (!cur.time && item.time) cur.time = item.time;
      });
      out.sort(function (a, b) { return a.n - b.n || a.seq - b.seq; });
      return out;
    }
    function syncTurnsFromData(data) {
      data = data || {};
      var server = Array.isArray(data.turns) ? normalizeTurnOutline(data.turns) : [];
      var derived = deriveTurnOutline(state.events || []);
      state.turns = mergeTurnOutlines(server, derived);
      state.turnTotal = Math.max(Number(data.turn_total) || 0, state.turns.length);
      state._railSig = "";
    }
    function mergeTurnsFromEvents() {
      var derived = deriveTurnOutline(state.events || []);
      state.turns = mergeTurnOutlines(state.turns || [], derived);
      state.turnTotal = Math.max(Number(state.turnTotal) || 0, state.turns.length);
    }
    function turnByNumber(n) {
      var list = state.turns || [];
      for (var i = 0; i < list.length; i++) if (Number(list[i].n) === Number(n)) return list[i];
      return null;
    }
    function turnIsLoaded(t) {
      if (!t || !state.events.length) return false;
      var seq = Number(t.seq) || 0;
      var first = Number(state.eventsFirstSeq) || Number(state.events[0].seq) || 0;
      var last = Number(state.lastSeq) || Number(state.events[state.events.length - 1].seq) || 0;
      if (!seq || seq < first) return false;
      return !last || seq <= last;
    }
    function loadedTurnCount() {
      return (state.turns || []).filter(turnIsLoaded).length;
    }
    function hideTurnPreview() {
      state.railPreviewTurn = null;
      var rail = els.turnRail;
      if (!rail) return;
      var prev = rail.querySelector("[data-h2a-turn-preview]");
      if (prev) prev.hidden = true;
      A.qsa(".turn-rail-mark", rail).forEach(function (m) { m.classList.remove("is-preview"); });
    }
    function positionTurnRail() {
      var rail = els.turnRail;
      if (!rail || rail.hidden) return;
      var shell = els.chatShell || document.querySelector(".chat-shell");
      if (!shell) return;
      var sr = shell.getBoundingClientRect();
      var sc = els.scroll ? els.scroll.getBoundingClientRect() : sr;
      var dock = document.querySelector(".chat-dock");
      var dockTop = dock ? dock.getBoundingClientRect().top : sr.bottom;
      var bandTop = Math.max(sc.top + 8, sr.top + 58);
      var bandBottom = Math.max(bandTop + 110, dockTop - 14);
      var count = (state.turns || []).length;
      var contentH = count * 10 + 12;
      var maxH = Math.max(110, Math.min(420, bandBottom - bandTop));
      var h = Math.max(40, Math.min(contentH, maxH));
      rail.style.top = Math.round(bandTop + (bandBottom - bandTop - h) / 2 - sr.top) + "px";
      rail.style.height = Math.round(h) + "px";
      var scroller = rail.querySelector(".turn-rail-scroller");
      if (scroller) scroller.classList.toggle("is-scrollable", scroller.scrollHeight > scroller.clientHeight + 2);
    }
    function showTurnPreview(turnNo, mark) {
      var rail = els.turnRail;
      if (!rail) return;
      var t = turnByNumber(turnNo);
      if (!t) return;
      var prev = rail.querySelector("[data-h2a-turn-preview]");
      if (!prev) return;
      state.railPreviewTurn = Number(turnNo);
      A.qsa(".turn-rail-mark", rail).forEach(function (m) { m.classList.toggle("is-preview", m === mark); });
      A.clear(prev);
      var head = A.el("div", "turn-rail-preview-head");
      head.appendChild(A.el("span", "turn-rail-preview-turn", "第 " + t.n + " 轮"));
      var tm = turnTimeText(t.time);
      if (tm) head.appendChild(A.el("span", "", tm));
      if (t.has_error) head.appendChild(A.el("span", "turn-rail-preview-err", "失败"));
      if (!turnIsLoaded(t)) head.appendChild(A.el("span", "", "未加载 · 点击按需加载"));
      prev.appendChild(head);
      var prompt = String(t.prompt || "").trim();
      var resp = String(t.response || "").trim();
      if (prompt) prev.appendChild(A.el("div", "turn-rail-preview-prompt", prompt));
      if (resp) prev.appendChild(A.el("div", "turn-rail-preview-response", resp));
      if (!prompt && !resp) prev.appendChild(A.el("div", "turn-rail-preview-prompt", "本轮暂无提问/回复摘要"));
      prev.hidden = false;
      var scroller = rail.querySelector(".turn-rail-scroller");
      var markTop = mark.offsetTop - (scroller ? scroller.scrollTop : 0);
      var ph = prev.offsetHeight || 74;
      var rh = rail.clientHeight || 300;
      var top = Math.max(0, Math.min(rh - ph, markTop + 5 - ph / 2));
      prev.style.top = Math.round(top) + "px";
    }
    function buildTurnRailMarks() {
      var rail = els.turnRail;
      if (!rail) return;
      A.clear(rail);
      var scroller = A.el("div", "turn-rail-scroller");
      var marks = A.el("div", "turn-rail-marks");
      (state.turns || []).forEach(function (t) {
        var mark = A.el("button", "turn-rail-mark");
        mark.type = "button";
        mark.setAttribute("data-h2a-turn-mark", "1");
        mark.setAttribute("data-turn", String(t.n));
        mark.setAttribute("aria-label", "第 " + t.n + " 轮：" + (turnIsLoaded(t) ? "跳转到本轮" : "加载并跳转到本轮"));
        mark.addEventListener("mouseenter", function () { showTurnPreview(t.n, mark); });
        mark.addEventListener("focus", function () { showTurnPreview(t.n, mark); });
        mark.addEventListener("blur", function () { hideTurnPreview(); });
        mark.addEventListener("click", function () { jumpToTurn(t.n).catch(fail); });
        marks.appendChild(mark);
      });
      scroller.appendChild(marks);
      rail.appendChild(scroller);
      var preview = A.el("div", "turn-rail-preview");
      preview.setAttribute("data-h2a-turn-preview", "1");
      preview.setAttribute("role", "tooltip");
      preview.hidden = true;
      rail.appendChild(preview);
      rail.onmouseenter = function () { state.railHover = true; };
      rail.onmouseleave = function () { state.railHover = false; hideTurnPreview(); };
    }
    function updateTurnRailClasses(centerActive) {
      var rail = els.turnRail;
      if (!rail || rail.hidden) return;
      var active = state.activeTurn;
      var marks = A.qsa(".turn-rail-mark", rail);
      var scroller = rail.querySelector(".turn-rail-scroller");
      marks.forEach(function (mark) {
        var n = Number(mark.getAttribute("data-turn"));
        var t = turnByNumber(n);
        if (!t) return;
        var loaded = turnIsLoaded(t);
        mark.classList.toggle("is-unloaded", !loaded);
        mark.classList.toggle("is-active", Number(active) === n);
        mark.classList.toggle("is-busy", Number(state.busyTurn) === n);
        mark.classList.toggle("is-error", !!t.has_error);
        mark.setAttribute("data-turn-loaded", loaded ? "1" : "0");
        if (Number(active) === n) mark.setAttribute("aria-current", "true");
        else mark.removeAttribute("aria-current");
        mark.setAttribute("aria-label", "第 " + n + " 轮：" + (loaded ? "跳转到本轮" : "加载并跳转到本轮"));
      });
      if (centerActive && scroller && active !== null && active !== undefined && !state.railHover) {
        var am = marks.filter(function (m) { return Number(m.getAttribute("data-turn")) === Number(active); })[0];
        if (am) {
          var top = am.offsetTop, h = scroller.clientHeight;
          if (top < scroller.scrollTop + 24 || top > scroller.scrollTop + h - 24) {
            scroller.scrollTop = Math.max(0, top - h / 2 + 5);
          }
        }
      }
    }
    function currentVisibleAnchorSeq() {
      var evs = state.events || [];
      if (!evs.length || !els.messages) return 0;
      if (isNearBottom()) return Number(state.lastSeq) || Number(evs[evs.length - 1].seq) || 0;
      var top = els.scroll.getBoundingClientRect().top + 84;
      var nodes = els.messages.children;
      for (var i = 0; i < nodes.length; i++) {
        var r = nodes[i].getBoundingClientRect();
        if (r.bottom >= top) {
          var seq = Number(nodes[i].getAttribute("data-seq")) || 0;
          if (seq) return seq;
        }
      }
      return Number(state.eventsFirstSeq) || Number(evs[0].seq) || 0;
    }
    function syncTurnRailActive(centerActive) {
      if (!els.turnRail || els.turnRail.hidden) return;
      var turns = state.turns || [];
      if (!turns.length) return;
      if (state.pinnedTurn !== null && state.pinnedTurn !== undefined && turnByNumber(state.pinnedTurn)) {
        state.activeTurn = Number(state.pinnedTurn);
        updateTurnRailClasses(!!centerActive || true);
        return;
      }
      var seq = currentVisibleAnchorSeq();
      var active = turns[0];
      for (var i = 0; i < turns.length; i++) {
        if ((Number(turns[i].seq) || 0) <= seq) active = turns[i];
        else break;
      }
      var changed = state.activeTurn !== active.n;
      state.activeTurn = active.n;
      updateTurnRailClasses(!!centerActive || changed);
    }
    function syncTurnRail(centerActive) {
      if (!els.turnRail) return;
      var empty = document.body.classList.contains("is-chat-empty");
      var turns = state.turns || [];
      var tab = state.activeTab || "chat";
      var show = !!state.active && tab === "chat" && !empty && turns.length >= 2;
      els.turnRail.hidden = !show;
      if (!show) { hideTurnPreview(); return; }
      var sig = turns.map(function (t) {
        return t.n + ":" + (t.seq || 0) + ":" + ((t.prompt || "").length) + ":" + ((t.response || "").length) + ":" + (t.has_error ? 1 : 0);
      }).join("|") + "@" + (state.eventsFirstSeq || 0) + ":" + (state.lastSeq || 0);
      if (state._railSig !== sig || !els.turnRail.querySelector(".turn-rail-mark")) {
        buildTurnRailMarks();
        state._railSig = sig;
      }
      positionTurnRail();
      syncTurnRailActive(!!centerActive);
      updateTurnRailClasses(!!centerActive);
    }
    async function jumpToTurn(n) {
      var t = turnByNumber(n);
      if (!t) return;
      hideTurnPreview();
      if (!turnIsLoaded(t)) {
        state.busyTurn = Number(n);
        updateTurnRailClasses(true);
        updateEarlierBar();
        try {
          var jumpId = state.active.id;
          var seen = {};
          state.events.forEach(function (ev) { if (ev && ev.seq !== undefined) seen[ev.seq] = true; });
          var guard = 0;
          while (state.active && state.active.id === jumpId && state.hasEarlier && Number(state.eventsFirstSeq) > (Number(t.seq) || 0) && guard < 40) {
            guard += 1;
            var jdata = await A.get("/api/sessions?id=" + encodeURIComponent(jumpId) + "&before=" + encodeURIComponent(state.eventsFirstSeq) + "&paging=turns&turns=40");
            if (!state.active || state.active.id !== jumpId) return;
            var jolder = (jdata.events || []).filter(function (ev) { return ev && !seen[ev.seq]; });
            jolder.forEach(function (ev) { seen[ev.seq] = true; });
            if (jolder.length) {
              state.events = jolder.concat(state.events);
              state.events.sort(function (a, b) { return (a.seq || 0) - (b.seq || 0); });
            }
            state.eventsFirstSeq = Number(jdata.events_first_seq) || (state.events[0] && state.events[0].seq) || 0;
            state.hasEarlier = !!jdata.has_earlier;
            if (jdata.events_total !== undefined && jdata.events_total !== null) state.eventsTotal = Number(jdata.events_total) || state.eventsTotal;
            if (Array.isArray(jdata.turns) && jdata.turns.length) syncTurnsFromData(jdata);
            if (!jolder.length) break;
          }
          mergeTurnsFromEvents();
          renderMessages(false);
          updateStats();
        } finally {
          state.busyTurn = null;
          updateEarlierBar();
          syncTurnRail();
        }
      }
      state.pinnedTurn = Number(t.n);
      var target = Number(t.seq) || 0;
      var node = null;
      var nodes = els.messages ? els.messages.children : [];
      for (var i = 0; i < nodes.length; i++) {
        var seq = Number(nodes[i].getAttribute("data-seq")) || 0;
        if (seq && seq >= target) { node = nodes[i]; break; }
      }
      if (!node && nodes.length) node = nodes[0];
      state.activeTurn = Number(t.n);
      if (!node) { updateTurnRailClasses(true); return; }
      var sr = els.scroll.getBoundingClientRect();
      var rr = node.getBoundingClientRect();
      var top = els.scroll.scrollTop + (rr.top - sr.top) - 18;
      state.followTail = false;
      state.hasNewAway = false;
      state.activeTurn = Number(t.n);
      els.scroll.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
      updateToBottom();
      window.setTimeout(function () { syncTurnRail(true); updateToBottom(); }, 380);
      window.setTimeout(function () { syncTurnRail(true); updateToBottom(); }, 760);
    }
    function appendSeqNode(node, ev) {
      if (node && ev && ev.seq !== undefined) node.setAttribute("data-seq", String(ev.seq));
      els.messages.appendChild(node);
      return node;
    }
    async function loadFullEvents(opts) {
      opts = opts || {};
      var auto = !!opts.auto;
      if (state.loadingAll || state.loadingEarlier || !state.active || !state.hasEarlier) return;
      var id = state.active.id;
      var gen = state.openSeq;
      if (!auto) {
        var turnCount = Number(state.turnTotal) || (state.turns || []).length;
        var totalForConfirm = Number(state.eventsTotal) || state.events.length;
        if (!window.confirm("加载全部 " + (turnCount || "?") + " 轮 / " + totalForConfirm + " 条事件？会话很长时可能较慢并占用更多内存；仅统计/轨迹需要全量时再加载。")) return;
        A.hideError(els.error);
        state.autoCapped = false;
      }
      var maxEvents = auto ? AUTO_FULL_MAX_EVENTS : 60000;
      var maxPages = auto ? AUTO_FULL_MAX_PAGES : 60;
      state.loadingAll = true;
      state.loadingEarlier = true;
      state.autoLoading = auto;
      updateEarlierBar();
      try { updateHeader(); } catch (e1) { /* loading chrome best-effort */ }
      try { updateStats(); } catch (e2) { /* loading status best-effort */ }
      if (state.activeTab === "stats") { try { renderStatsPanel(); } catch (e3) { /* ignore */ } }
      if (els.teamPanel && !els.teamPanel.hidden) { try { renderTeam(); } catch (e4) { /* ignore */ } }
      if (els.subagentsPop && !els.subagentsPop.hidden) { try { renderSubagentsPop(); } catch (e5) { /* ignore */ } }
      if (els.jobsPop && !els.jobsPop.hidden) { try { renderJobsPop(); } catch (e6) { /* ignore */ } }
      if (state.statDialogKind && els.statDialog && !els.statDialog.hidden) { try { renderStatDialog(state.statDialogKind, computeStats()); } catch (e7) { /* ignore */ } }
      var nearBottom = state.followTail || !els.scroll || (els.scroll.scrollHeight - els.scroll.scrollTop - els.scroll.clientHeight < 120);
      var finish = function () {
        if (state.openSeq !== gen) return;
        state.loadingEarlier = false;
        state.loadingAll = false;
        state.autoLoading = false;
      };
      try {
        var seen = {};
        state.events.forEach(function (ev) { if (ev && ev.seq !== undefined) seen[ev.seq] = true; });
        var guard = 0;
        var capReached = false;
        while (state.active && state.active.id === id && state.openSeq === gen && state.hasEarlier && (Number(state.eventsFirstSeq) || 0) > 1 && guard < maxPages) {
          if (state.events.length >= maxEvents) { capReached = true; break; }
          guard += 1;
          var data = await A.get("/api/sessions?id=" + encodeURIComponent(id) + "&before=" + encodeURIComponent(state.eventsFirstSeq) + "&limit=2000");
          if (!state.active || state.active.id !== id || state.openSeq !== gen) { finish(); if (state.active && state.active.id === id) updateEarlierBar(); return; }
          var older = (data.events || []).filter(function (ev) { return ev && !seen[ev.seq]; });
          older.forEach(function (ev) { seen[ev.seq] = true; });
          if (older.length) {
            state.events = older.concat(state.events);
            state.events.sort(function (a, b) { return (a.seq || 0) - (b.seq || 0); });
          }
          state.eventsFirstSeq = Number(data.events_first_seq) || (state.events[0] && state.events[0].seq) || 0;
          state.hasEarlier = !!data.has_earlier;
          if (data.events_total !== undefined && data.events_total !== null) state.eventsTotal = Number(data.events_total) || state.eventsTotal;
          if (Array.isArray(data.turns)) {
            state.turns = normalizeTurnOutline(data.turns);
            state.turnTotal = Math.max(Number(data.turn_total) || 0, state.turns.length);
            state._railSig = "";
          }
          updateEarlierBar();
          if (!older.length) break;
          if (state.events.length >= maxEvents) { capReached = !!(state.hasEarlier || state.events.length < (Number(state.eventsTotal) || state.events.length)); break; }
          await new Promise(function (resolve) { window.setTimeout(resolve, 0); });
        }
        if (!state.active || state.active.id !== id || state.openSeq !== gen) { finish(); return; }
        state.autoCapped = !!(auto && state.hasEarlier && (capReached || state.events.length >= maxEvents || guard >= maxPages));
        mergeTurnsFromEvents();
        state.eventsTruncated = !!state.hasEarlier || state.events.length < (Number(state.eventsTotal) || state.events.length);
        finish();
        updateEarlierBar();
        var curTop = els.scroll ? els.scroll.scrollTop : 0;
        var curHeight = els.scroll ? els.scroll.scrollHeight : 0;
        renderMessages(false);
        if (els.scroll && state.activeTab === "chat") {
          var delta = els.scroll.scrollHeight - curHeight;
          if (nearBottom && state.followTail) scrollBottom(false);
          else if (delta > 0) els.scroll.scrollTop = curTop + delta;
        }
        if (state.activeTab === "trajectory") renderTrajectory();
        else if (state.activeTab === "stats") renderStatsPanel();
        updateStats();
        syncTurnRail();
        updateHeader();
        if (els.teamPanel && !els.teamPanel.hidden) { try { renderTeam(); } catch (e8) { /* ignore */ } }
        if (els.subagentsPop && !els.subagentsPop.hidden) { try { renderSubagentsPop(); } catch (e9) { /* ignore */ } }
        if (els.jobsPop && !els.jobsPop.hidden) { try { renderJobsPop(); } catch (e10) { /* ignore */ } }
        if (state.statDialogKind && els.statDialog && !els.statDialog.hidden) { try { renderStatDialog(state.statDialogKind, computeStats()); } catch (e11) { /* ignore */ } }
      } catch (err) {
        finish();
        if (state.openSeq === gen) {
          updateEarlierBar();
          try { updateHeader(); updateStats(); } catch (e12) { /* ignore */ }
          if (state.activeTab === "stats") { try { renderStatsPanel(); } catch (e13) { /* ignore */ } }
          if (els.teamPanel && !els.teamPanel.hidden) { try { renderTeam(); } catch (e14) { /* ignore */ } }
          if (els.subagentsPop && !els.subagentsPop.hidden) { try { renderSubagentsPop(); } catch (e15) { /* ignore */ } }
          if (els.jobsPop && !els.jobsPop.hidden) { try { renderJobsPop(); } catch (e16) { /* ignore */ } }
        }
        if (!auto) throw err;
      }
    }
    function loadAllEvents() {
      return loadFullEvents({ auto: false });
    }
    function autoLoadFullEvents() {
      return loadFullEvents({ auto: true });
    }
    // ---------- subagent viewer shared helpers (pure where possible; exposed for tests) ----------
    function agentHash32(value) {
      var raw = String(value === undefined || value === null ? "" : value);
      var h = 2166136261;
      for (var i = 0; i < raw.length; i++) {
        h ^= raw.charCodeAt(i);
        h = Math.imul ? Math.imul(h, 16777619) : ((h * 16777619) | 0);
      }
      return (h >>> 0).toString(36);
    }
    function agentItemContentKey(item) {
      item = item || {};
      var kind = String(item.kind || "assistant");
      if (kind === "tool") {
        if (item.callId) return "tool:" + String(item.callId);
        return "tool:" + agentHash32(String(item.name || "") + "|" + String(item.arguments || ""));
      }
      if (kind === "user") return "user:" + agentHash32(String(item.text || "")) + (item.delivery === "steer" || item.steering ? ":steer" : "");
      if (kind === "thinking") return "think:" + agentHash32(String(item.text || ""));
      if (kind === "assistant") return "assistant:" + agentHash32(String(item.text || ""));
      if (kind === "error") return "error:" + agentHash32(String(item.text || ""));
      return kind + ":" + agentHash32(String(item.text || item.name || ""));
    }
    function agentItemKeys(items) {
      var seen = {};
      var keys = [];
      (items || []).forEach(function (item) {
        var base = item && item.key !== undefined && item.key !== null && String(item.key) !== ""
          ? String(item.key)
          : agentItemContentKey(item);
        var count = seen[base] || 0;
        seen[base] = count + 1;
        keys.push(count ? base + "#" + (count + 1) : base);
      });
      return keys;
    }
    function agentItemSignature(item) {
      item = item || {};
      var fields = ["key", "kind", "text", "name", "arguments", "result", "isError", "callId", "turn", "step", "at", "durationMs", "delivery", "steering", "attachments", "files", "images", "hasResult", "resultAt", "finishedAt", "usage"];
      var out = {};
      fields.forEach(function (field) { if (item[field] !== undefined) out[field] = item[field]; });
      return JSON.stringify(out);
    }
    function agentEffectiveRunning(agent) {
      if (!agent || typeof agent !== "object") return false;
      var status = String(agent.status || "").toLowerCase();
      if (agent.running === false) return false;
      if (status === "idle" || status === "error" || status === "completed" || status === "cancelled" || status === "aborted") return false;
      if (agent.running === true) return true;
      return status === "running";
    }
    function agentTokenTotal(value) {
      if (value === undefined || value === null) return 0;
      if (typeof value === "number") return Number(value) || 0;
      if (typeof value === "object") {
        if (value.total !== undefined && value.total !== null) return Number(value.total) || 0;
        if (value.totalTokens !== undefined && value.totalTokens !== null) return Number(value.totalTokens) || 0;
        return (Number(value.input) || 0) + (Number(value.output) || 0) + (Number(value.cacheRead) || 0) + (Number(value.cacheWrite) || 0);
      }
      return Number(value) || 0;
    }
    function agentCumulativeToken(data) {
      data = data || {};
      var agent = data.agent || {};
      if (agent.tokens_total !== undefined && agent.tokens_total !== null) return agentTokenTotal(agent.tokens_total);
      if (agent.tokens_cumulative !== undefined && agent.tokens_cumulative !== null) return agentTokenTotal(agent.tokens_cumulative);
      if (data.tokens !== undefined && data.tokens !== null) return agentTokenTotal(data.tokens);
      return 0;
    }
    function agentOwnToken(data) {
      data = data || {};
      var agent = data.agent || {};
      if (agent.own_tokens !== undefined && agent.own_tokens !== null) return agentTokenTotal(agent.own_tokens);
      if (agent.tokens_own !== undefined && agent.tokens_own !== null) return agentTokenTotal(agent.tokens_own);
      if (data.tokens !== undefined && data.tokens !== null) return agentTokenTotal(data.tokens);
      return 0;
    }
    function computeTeamTokenTotals(agents, rootId) {
      agents = agents || {};
      var children = {};
      var memo = {};
      Object.keys(agents).forEach(function (id) {
        var parent = String((agents[id] && agents[id].parentId) || "");
        if (parent && parent !== rootId && parent !== id && agents[parent]) (children[parent] = children[parent] || []).push(id);
      });
      function calc(id, stack) {
        if (memo[id]) return memo[id];
        var node = agents[id] || {};
        var result = { own: Number(node.tokensTotal) || 0, cumulative: Number(node.tokensTotal) || 0, descendants: 0 };
        memo[id] = result;
        if (!stack[id]) {
          stack[id] = true;
          (children[id] || []).forEach(function (childId) {
            var sub = calc(childId, stack);
            result.cumulative += sub.cumulative;
            result.descendants += 1 + sub.descendants;
          });
          stack[id] = false;
        }
        return result;
      }
      Object.keys(agents).forEach(function (id) { calc(id, {}); });
      return memo;
    }
    function agentJobIsRunning(job) {
      if (!job) return false;
      if (job.settled === true) return false;
      if (job.running === false) return false;
      var status = String(job.status || "").toLowerCase();
      if (status === "completed" || status === "finished" || status === "failed" || status === "error" || status === "cancelled" || status === "killed" || status === "settled") return false;
      return true;
    }
    function reconcilePendingList(pending, items, now) {
      var counts = {};
      (items || []).forEach(function (item) {
        if (item && item.kind === "user") {
          var text = String(item.text || "");
          counts[text] = (counts[text] || 0) + 1;
        }
      });
      var removedByText = {};
      return (pending || []).filter(function (entry) {
        if (!entry) return false;
        if (entry.expiresAt && now > entry.expiresAt) return false;
        var text = String(entry.text || "");
        var seen = counts[text] || 0;
        var baseline = Number(entry.baseline) || 0;
        var removed = removedByText[text] || 0;
        if (seen > baseline + removed) {
          removedByText[text] = removed + 1;
          return false;
        }
        return true;
      });
    }
    function currentScope() {
      var av = state.agentView;
      var rootId = String((state.active && state.active.id) || "");
      if (av && av.id && els.agentView && !els.agentView.hidden) {
        var data = av.data || {};
        return { isRoot: false, id: String(av.id), rootId: rootId, agent: data.agent || null, data: data };
      }
      return { isRoot: true, id: rootId, rootId: rootId, agent: null, data: null };
    }
    function scopeLabel(scope) {
      scope = scope || currentScope();
      if (!scope || scope.isRoot) return "主会话";
      var agent = scope.agent || (scope.data && scope.data.agent) || {};
      return String(agent.label || agent.name || shortId(scope.id) || "子代理");
    }
    function eventJobsForScope(scope) {
      scope = scope || currentScope();
      var map = {};
      (state.events || []).forEach(function (ev) {
        if (ev.type !== "job.registered" && ev.type !== "job.settled") return;
        var d = ev.data || {};
        var id = String(d.jobId || d.id || "");
        if (!id) return;
        var agentId = String(d.agentSessionId || "");
        if (scope.isRoot ? !!agentId : agentId !== String(scope.id)) return;
        var job = map[id] || { id: id, kind: "job", label: "", status: "running", settled: false, startedAt: 0, finishedAt: 0, detail: "", agent: agentId };
        if (d.kind) job.kind = String(d.kind);
        if (d.label) job.label = String(d.label);
        if (d.startedAt) { var stuck = Number(d.startedAt) || 0; job.startedAt = stuck > 1e12 ? stuck : stuck * 1000; }
        if (ev.type === "job.settled") {
          job.settled = true;
          job.status = String(d.status || "finished");
          var finished = d.finishedAt ? Number(d.finishedAt) : flowTime(ev) * 1000;
          if (finished && finished < 1e12) finished = finished * 1000;
          job.finishedAt = finished || 0;
          if (d.detail) job.detail = String(d.detail);
        }
        map[id] = job;
      });
      return Object.keys(map).map(function (id) { return map[id]; });
    }
    function detailJobsForScope(scope) {
      var jobs = scope && scope.agent && scope.agent.jobs;
      if (!jobs || !Array.isArray(jobs.items)) return null;
      return jobs.items.map(function (item) {
        item = item || {};
        var settled = item.settled !== undefined ? !!item.settled : !agentJobIsRunning(item);
        return {
          id: String(item.id || item.jobId || ""), kind: String(item.kind || "job"), label: String(item.label || ""),
          status: String(item.status || (settled ? "finished" : "running")), settled: settled,
          running: !settled, startedAt: Number(item.startedAt) || 0, finishedAt: Number(item.finishedAt) || 0,
          detail: String(item.detail || ""), agent: String(scope.id || ""), fromDetail: true
        };
      }).filter(function (item) { return !!item.id; });
    }
    function ownJobsForScope(scope) {
      scope = scope || currentScope();
      var items = [];
      var seen = {};
      var detail = scope.isRoot ? null : detailJobsForScope(scope);
      if (detail) detail.forEach(function (job) { if (!seen[job.id]) { seen[job.id] = true; items.push(job); } });
      eventJobsForScope(scope).forEach(function (job) { if (!seen[job.id]) { seen[job.id] = true; items.push(job); } });
      if (!detail) {
        Object.keys(state.jobs || {}).forEach(function (id) {
          var job = state.jobs[id];
          if (!job || seen[id]) return;
          var agentId = String(job.agent || "");
          if (scope.isRoot ? !!agentId : agentId !== String(scope.id)) return;
          seen[id] = true;
          items.push({ id: id, kind: job.kind || "job", label: job.label || "", status: job.status || (job.settled ? "finished" : "running"), settled: !!job.settled, running: !job.settled, startedAt: Number(job.startedAt) || 0, finishedAt: Number(job.finishedAt) || 0, detail: job.detail || "", agent: agentId });
        });
      }
      items.sort(function (a, b) {
        var ar = agentJobIsRunning(a) ? 0 : 1, br = agentJobIsRunning(b) ? 0 : 1;
        if (ar !== br) return ar - br;
        if (ar === 0) return (Number(a.startedAt) || 0) - (Number(b.startedAt) || 0);
        return (Number(b.finishedAt) || 0) - (Number(a.finishedAt) || 0);
      });
      return { items: items, running: items.filter(agentJobIsRunning).length, total: items.length };
    }
    function rootDirectChildren() {
      collectTeam();
      var rootId = String((state.active && state.active.id) || "");
      var agents = state.teamAgents || {};
      var order = (state.teamAgentOrder && state.teamAgentOrder.length) ? state.teamAgentOrder : Object.keys(agents);
      var out = [];
      order.forEach(function (id) {
        var agent = agents[id];
        if (!agent) return;
        var parent = String(agent.parentId || "");
        if (!parent || parent === rootId || parent === id || !agents[parent]) out.push(agent);
      });
      return out;
    }
    function agentDirectChildren(agent, data) {
      agent = agent || (data && data.agent) || {};
      var id = String(agent.id || "");
      if (!id) return [];
      var out = [];
      var seen = {};
      var agents = state.teamAgents || {};
      var descMap = {};
      (Array.isArray(agent.descendants) ? agent.descendants : []).forEach(function (item) {
        if (item && item.id) descMap[String(item.id)] = item;
      });
      (Array.isArray(agent.children) ? agent.children : []).forEach(function (child) {
        child = child || {};
        var childId = String(child.id || child.agentSessionId || "");
        if (!childId || seen[childId]) return;
        seen[childId] = true;
        var team = agents[childId] || {};
        var descendant = descMap[childId] || {};
        var running = child.running !== undefined ? !!child.running : (String(child.status || team.status || "") === "running");
        var cum = child.tokensCumulative !== undefined && child.tokensCumulative !== null ? Number(child.tokensCumulative) || 0
          : (child.tokens_total !== undefined && child.tokens_total !== null ? Number(child.tokens_total) || 0
          : (team.tokensCumulative !== undefined ? Number(team.tokensCumulative) || 0
          : (descendant.tokens_total !== undefined && descendant.tokens_total !== null ? Number(descendant.tokens_total) || 0
          : Number(team.tokensTotal) || 0)));
        out.push({
          id: childId, name: child.name || team.name || "", label: child.label || team.label || "", mode: child.mode || team.mode || "",
          status: child.status || (running ? "running" : team.status || "idle"), running: running,
          parentId: String(child.parent_session_id || child.parentSessionId || child.parentId || id),
          delegation_depth: child.delegation_depth || team.depth || 0,
          tokensOwn: Number(team.tokensOwn !== undefined ? team.tokensOwn : team.tokensTotal) || 0,
          tokensTotal: Number(team.tokensTotal) || 0, tokensCumulative: cum,
          startedAt: team.startedAt || 0, endedAt: team.endedAt || 0, messages: team.messages || []
        });
      });
      var order = (state.teamAgentOrder && state.teamAgentOrder.length) ? state.teamAgentOrder : Object.keys(agents);
      order.forEach(function (childId) {
        var team = agents[childId];
        if (!team || seen[childId] || String(team.parentId || "") !== id) return;
        seen[childId] = true;
        out.push(team);
      });
      out.sort(function (a, b) {
        var aa = agents[a.id] || a, bb = agents[b.id] || b;
        var at = Number(aa.startedAt || aa.endedAt || 0), bt = Number(bb.startedAt || bb.endedAt || 0);
        if (at !== bt) return at - bt;
        var an = String(aa.name || aa.label || a.id), bn = String(bb.name || bb.label || b.id);
        return an < bn ? -1 : an > bn ? 1 : 0;
      });
      return out;
    }
    function scopeDirectChildren(scope) {
      scope = scope || currentScope();
      if (scope.isRoot) return rootDirectChildren();
      return agentDirectChildren(scope.agent || (scope.data && scope.data.agent) || {}, scope.data);
    }
    function scopeChildrenRunning(children) {
      return (children || []).filter(function (child) {
        if (!child) return false;
        if (child.running !== undefined) return agentEffectiveRunning({ running: child.running, status: child.status });
        return agentEffectiveRunning(child);
      }).length;
    }

    // ---------- subagent session viewer (DSH-like: one-shot read-only / continuable input) ----------
    function agentModeText(mode) {
      if (mode === "continuable") return "可复用";
      if (mode === "one-shot") return "一次性";
      if (mode === "external") return "外部任务";
      return "未知模式";
    }
    function agentProviderText(provider) {
      if (provider === "fork") return "继承上下文";
      if (provider === "spawn") return "独立上下文";
      return provider || "";
    }
    function autoGrowAgentInput() {
      if (!els.agentInput) return;
      els.agentInput.style.height = "auto";
      els.agentInput.style.height = Math.min(150, Math.max(42, els.agentInput.scrollHeight)) + "px";
    }
    function stopAgentPolling() {
      var av = state.agentView;
      if (av.timer) { window.clearTimeout(av.timer); window.clearInterval(av.timer); av.timer = null; }
      if (av.parentTimer) { window.clearTimeout(av.parentTimer); av.parentTimer = null; }
    }
    function closeAgentView(silent) {
      var av = state.agentView;
      var wasOpen = !!(els.agentView && !els.agentView.hidden);
      stopAgentPolling();
      if (els.agentView) els.agentView.hidden = true;
      document.body.classList.remove("agent-view-open");
      if (els.agentPath) { els.agentPath.hidden = true; A.clear(els.agentPath); }
      if (els.agentChildren) { els.agentChildren.hidden = true; A.clear(els.agentChildren); }
      if (els.agentItems) A.clear(els.agentItems);
      if (els.agentQueue) { els.agentQueue.hidden = true; A.clear(els.agentQueue); }
      if (els.agentStats) { els.agentStats.hidden = true; A.clear(els.agentStats); }
      if (els.agentReadonly) { els.agentReadonly.hidden = true; els.agentReadonly.textContent = ""; }
      if (els.agentError) { els.agentError.hidden = true; els.agentError.textContent = ""; }
      av.id = null; av.rootId = null; av.data = null; av.loading = false; av.sending = false;
      av.error = ""; av.manual = false; av.justSent = false; av.pendingText = "";
      av.openKeys = {}; av.pending = []; av.itemSigs = {}; av.itemsSig = ""; av.reqSeq = 0; av.inflight = 0;
      try { updateHeader(); } catch (err) { /* header refresh is best-effort */ }
      if (wasOpen && !silent) refreshAgentParent();
    }
    function refreshAgentParent() {
      var av = state.agentView;
      if (!state.active || av.manual) return;
      if (av.parentTimer) window.clearTimeout(av.parentTimer);
      av.parentTimer = window.setTimeout(function () {
        av.parentTimer = null;
        if (!state.active) return;
        refreshActive(false).catch(function () {});
        if (els.teamPanel && !els.teamPanel.hidden) renderTeam();
      }, 120);
    }
    function renderAgentHeader(agent, data) {
      agent = agent || {};
      data = data || state.agentView.data || {};
      var running = agentEffectiveRunning(agent);
      var status = running ? "running" : (String(agent.status || "").toLowerCase() === "error" ? "error" : "idle");
      if (els.agentTitle) {
        var title = agent.name ? (agent.name + (agent.label && agent.label !== agent.name ? " · " + agent.label : "")) : (agent.label || "子代理");
        els.agentTitle.textContent = title;
        els.agentTitle.title = title;
      }
      if (els.agentMode) {
        els.agentMode.textContent = agent.id ? (agent.mode_label || agentModeText(agent.mode)) : "";
        els.agentMode.className = "agent-mode-tag" + (agent.mode ? " is-" + agent.mode : "");
      }
      var stopReason = String(agent.stop_reason || "").toLowerCase();
      if (els.agentStatus) {
        els.agentStatus.textContent = status === "running" ? "运行中" : status === "error" ? "出错" : (stopReason === "aborted" ? "已中止" : "已完成");
        els.agentStatus.className = "agent-view-status" + (status === "running" ? " is-running" : status === "error" ? " is-error" : "");
        els.agentStatus.title = stopReason ? ("终态：" + stopReason) : "";
      }
      if (els.agentDot) els.agentDot.className = "agent-view-dot" + (status === "running" ? " is-running" : status === "error" ? " is-error" : "");
      if (els.agentMeta) {
        var meta = [];
        if (agent.mode) meta.push(agent.mode_label || agentModeText(agent.mode));
        var prov = agentProviderText(agent.provider);
        if (prov) meta.push(prov);
        if (agent.model) meta.push(agent.model);
        var cumTok = agentCumulativeToken(data);
        var ownTok = agentOwnToken(data);
        var hasTokenInfo = !!(data && (data.tokens || agent.tokens_total !== undefined || agent.own_tokens !== undefined || agent.tokens_cumulative !== undefined));
        if (hasTokenInfo) {
          var tokTxt = "累计 " + fmtTokenExact(cumTok) + " tok";
          if (cumTok > ownTok) tokTxt += "（自身 " + fmtTokenExact(ownTok) + "）";
          meta.push(tokTxt);
        }
        if (Number(agent.delegation_depth || 1) > 1) meta.push("深度 " + agent.delegation_depth);
        meta.push(agent.source === "events" ? "来自会话投影" : "来自子会话日志");
        els.agentMeta.textContent = meta.join(" · ");
        els.agentMeta.setAttribute("data-h2a-agent-tokens-total", String(cumTok));
        els.agentMeta.setAttribute("data-h2a-agent-tokens-own", String(ownTok));
        els.agentMeta.title = meta.join(" · ") + (hasTokenInfo ? "；累计 Token = 当前代理自身 + 全部后代（" + fmtTokenExact(cumTok) + "）" : "");
      }
      renderAgentScopeStats(agent, data, running);
    }
    function renderAgentScopeStats(agent, data, running) {
      if (!els.agentStats) return;
      A.clear(els.agentStats);
      if (!agent || !agent.id) { els.agentStats.hidden = true; return; }
      els.agentStats.hidden = false;
      var children = agentDirectChildren(agent, data);
      var jobs = ownJobsForScope({ isRoot: false, id: String(agent.id), rootId: String(state.agentView.rootId || ""), agent: agent, data: data });
      var runningChildren = scopeChildrenRunning(children);
      var subBtn = A.el("button", "agent-stat-pill" + (children.length ? "" : " is-zero"));
      subBtn.type = "button";
      subBtn.setAttribute("data-h2a-agent-stat", "subagents");
      subBtn.appendChild(A.icon("users", ""));
      subBtn.appendChild(A.el("span", "", "子智能体 " + children.length + (runningChildren ? " · " + runningChildren + " 运行中" : "")));
      subBtn.title = "当前代理的直接子代（下一代）：" + children.length + " 个" + (runningChildren ? "，运行中 " + runningChildren : "") + "；点击查看并下钻";
      subBtn.addEventListener("click", function (event) { event.stopPropagation(); openPopover("subagents"); });
      els.agentStats.appendChild(subBtn);
      var jobBtn = A.el("button", "agent-stat-pill" + (jobs.running ? "" : " is-zero"));
      jobBtn.type = "button";
      jobBtn.setAttribute("data-h2a-agent-stat", "jobs");
      jobBtn.appendChild(A.icon("layers", ""));
      jobBtn.appendChild(A.el("span", "", "后台任务 " + jobs.running + (jobs.running ? " 运行中" : "")));
      jobBtn.title = "当前代理自己名下后台任务：进行中 " + jobs.running + " · 已结束 " + (jobs.total - jobs.running) + "；点击查看";
      jobBtn.addEventListener("click", function (event) { event.stopPropagation(); openPopover("jobs"); });
      els.agentStats.appendChild(jobBtn);
      var createdMs = Number(agent.created_at) || 0;
      var updatedMs = Number(agent.updated_at) || 0;
      if (createdMs && updatedMs && updatedMs >= createdMs) {
        var durEl = A.el("span", "agent-stat-text");
        durEl.appendChild(A.icon("clock", ""));
        durEl.appendChild(A.el("span", "", "耗时 " + fmtDur(Math.max(0, (updatedMs - createdMs) / 1000))));
        durEl.title = "当前代理自身+后代的活动时间跨度（首末事件/日志时间估算）";
        els.agentStats.appendChild(durEl);
      }
    }
    function agentItemAtSeconds(item) {
      var at = Number(item && item.at);
      if (!at || !isFinite(at)) return 0;
      return at > 1e12 ? at / 1000 : at;
    }
    function agentItemClock(item) {
      var sec = agentItemAtSeconds(item);
      if (!sec) return "";
      try { return fmtClock(sec); } catch (err) { return ""; }
    }
    function agentItemDurationMs(item) {
      if (!item) return 0;
      var direct = Number(item.durationMs !== undefined ? item.durationMs : item.elapsedMs);
      if (direct > 0) return direct;
      var start = Number(item.at) || 0;
      var end = Number(item.resultAt || item.finishedAt || item.endedAt || 0) || 0;
      if (start && end && end > start) return end - start;
      return 0;
    }
    function agentItemResult(item) {
      if (!item || item.kind !== "tool") return null;
      var hasResult = item.hasResult === true || item.resultAt !== undefined || item.finishedAt !== undefined || (item.result !== undefined && item.result !== null && String(item.result) !== "");
      var images = Array.isArray(item.images) ? item.images : [];
      if (!hasResult && !item.isError && !images.length) return null;
      return { text: String(item.result === undefined || item.result === null ? "" : item.result), isError: !!item.isError, images: images };
    }
    function buildAgentItemNode(item, agent, index, key) {
      item = item || {};
      var av = state.agentView;
      var kind = String(item.kind || "assistant");
      var atSec = agentItemAtSeconds(item);
      var evTime = { time: atSec || 0, data: {} };
      var wrap = A.el("div", "agent-item agent-item-host");
      wrap.setAttribute("data-item-key", key || "");
      wrap.setAttribute("data-item-kind", kind);
      var content = null;
      if (kind === "user") {
        evTime.data.steering = item.delivery === "steer" || !!item.steering;
        var files = Array.isArray(item.attachments) ? item.attachments : (Array.isArray(item.files) ? item.files : []);
        content = userNode(item.text || "", files, evTime);
        wrap.title = index === 0 ? "父代理派发任务" : "继续输入";
      } else if (kind === "assistant") {
        var usage = item.usage ? usageFromList([item.usage]) : null;
        content = assistantNode(item.text || "", item.text || "", agentItemClock(item), { usage: usage, branchSeq: null, changes: null });
      } else if (kind === "thinking") {
        var tEv = { type: "thinking.message", time: atSec || 0, data: { text: String(item.text || "") } };
        var thinkDur = agentItemDurationMs(item);
        content = thinkingFlowNode(tEv, index, { key: "think:" + key, openMap: av.openKeys, aside: thinkDur > 0 ? fmtMs(thinkDur) : "" });
      } else if (kind === "tool") {
        var toolDur = agentItemDurationMs(item);
        var toolEv = {
          type: "tool.call", seq: index + 1, time: atSec || 0,
          data: {
            callId: item.callId || key, name: String(item.name || "tool"), arguments: item.arguments || "",
            turn: item.turn, step: item.step, durationMs: toolDur
          }
        };
        content = toolFlowNode(toolEv, agentItemResult(item), { key: "tool:" + key, openMap: av.openKeys, durationMs: toolDur });
      } else if (kind === "error") {
        var alert = A.el("div", "alert-card");
        alert.appendChild(A.icon("alert-circle", ""));
        alert.appendChild(A.el("span", "", item.text ? ("运行失败：" + String(item.text)) : "子代理运行失败"));
        content = alert;
      } else {
        content = systemNote("info", String(item.text || item.name || kind));
      }
      if (content) wrap.appendChild(content);
      return wrap;
    }
    function syncAgentEmptyState(show) {
      if (!els.agentItems) return;
      var empty = els.agentItems.querySelector(".agent-view-empty");
      if (show && !empty) els.agentItems.appendChild(A.el("div", "agent-view-empty", "该子代理还没有可显示的消息。"));
      else if (!show && empty) empty.remove();
    }
    function renderAgentItems(data, initial) {
      if (!els.agentItems) return;
      var av = state.agentView;
      var sc = els.agentScroll;
      var items = (data && data.items) || [];
      var agent = (data && data.agent) || {};
      var keys = agentItemKeys(items);
      var sigs = items.map(agentItemSignature);
      var sig = String((data && data.source) || "") + "|" + sigs.join("\u0001");
      var near = !sc || !!initial || (sc.scrollHeight - sc.scrollTop - sc.clientHeight < 90);
      var keepTop = sc ? sc.scrollTop : 0;
      if (!initial && sig === av.itemsSig && els.agentItems.children.length) return;
      if (!items.length) {
        A.clear(els.agentItems);
        syncAgentEmptyState(true);
        av.itemsSig = sig;
        av.itemSigs = {};
        if (sc) sc.scrollTop = near ? sc.scrollHeight : keepTop;
        return;
      }
      syncAgentEmptyState(false);
      var existing = A.qsa("[data-item-key]", els.agentItems);
      var canPatch = !initial && existing.length > 0 && existing.length <= keys.length;
      if (canPatch) {
        for (var ei = 0; ei < existing.length; ei++) {
          if (existing[ei].getAttribute("data-item-key") !== keys[ei]) { canPatch = false; break; }
        }
      }
      if (!canPatch) {
        A.clear(els.agentItems);
        existing = [];
      }
      for (var i = 0; i < items.length; i++) {
        var key = keys[i];
        var item = items[i];
        var oldNode = canPatch && i < existing.length ? existing[i] : null;
        var oldSig = av.itemSigs[key];
        if (oldNode && oldSig === sigs[i] && oldNode.getAttribute("data-item-kind") === String(item.kind || "assistant")) continue;
        var node = buildAgentItemNode(item, agent, i, key);
        if (oldNode && canPatch) els.agentItems.replaceChild(node, oldNode);
        else els.agentItems.appendChild(node);
      }
      if (canPatch && existing.length > items.length) {
        for (var j = items.length; j < existing.length; j++) {
          if (existing[j] && existing[j].parentNode === els.agentItems) els.agentItems.removeChild(existing[j]);
        }
      }
      var nextSigs = {};
      keys.forEach(function (k, idx) { nextSigs[k] = sigs[idx]; });
      av.itemSigs = nextSigs;
      av.itemsSig = sig;
      if (sc) {
        if (near || initial) sc.scrollTop = sc.scrollHeight;
        else sc.scrollTop = Math.min(keepTop, sc.scrollHeight);
      }
    }
    function agentUserCount(items, text) {
      var n = 0;
      (items || []).forEach(function (it) { if (it && it.kind === "user" && String(it.text || "") === String(text || "")) n += 1; });
      return n;
    }
    function renderAgentQueue() {
      if (!els.agentQueue) return;
      var av = state.agentView;
      var pending = av.pending || [];
      A.clear(els.agentQueue);
      els.agentQueue.hidden = !pending.length;
      if (!pending.length) return;
      els.agentQueue.appendChild(A.el("span", "queue-label", "待确认 " + pending.length));
      pending.forEach(function (p) {
        var row = A.el("span", "agent-queue-item");
        row.setAttribute("data-pending-id", String(p.id || ""));
        row.appendChild(A.el("span", "queue-text", String(p.text || "").slice(0, 140)));
        var tagText = p.delivery === "steer" ? (p.state === "sending" ? "插队发送中" : "已插队") : (p.state === "sending" ? "排队发送中" : "排队中");
        row.appendChild(A.el("span", "agent-queue-tag" + (p.delivery === "steer" ? " is-steer" : "") + (p.state === "sending" ? " is-sending" : ""), tagText));
        els.agentQueue.appendChild(row);
      });
    }
    function reconcileAgentPending(items) {
      var av = state.agentView;
      var before = (av.pending || []).length;
      av.pending = reconcilePendingList(av.pending || [], items || [], Date.now());
      return av.pending.length !== before;
    }
      function agentPathList(agent) {
      var list = agent && Array.isArray(agent.ancestors) ? agent.ancestors.slice() : [];
      if (list.length || !state.active) return list;
      var rootId = String(state.agentView.rootId || state.active.id || "");
      var byId = state.teamAgents || {};
      var seen = {};
      var out = [];
      var pid = String((agent && agent.parent_session_id) || "");
      while (pid && pid !== rootId && !seen[pid] && out.length < 8) {
        seen[pid] = true;
        var info = byId[pid] || {};
        out.push({
          id: pid,
          name: String(info.name || ""),
          label: String(info.label || ""),
          mode: String(info.mode || "")
        });
        pid = String(info.parentId || "");
      }
      out.reverse();
      return out;
    }

    function agentChildList(agent) {
      return agentDirectChildren(agent, state.agentView.data);
    }

    function agentPathButton(rootId, id, text) {
      var btn = A.el("button", "agent-path-btn", text);
      btn.type = "button";
      btn.setAttribute("data-agent-path-id", id);
      btn.title = "返回 " + text;
      btn.addEventListener("click", function () {
        if (id === rootId) closeAgentView();
        else openAgentView(id);
      });
      return btn;
    }

    function renderAgentNav(data) {
      var agent = (data && data.agent) || {};
      var rootId = String(state.agentView.rootId || (state.active && state.active.id) || "");
      if (els.agentPath) {
        A.clear(els.agentPath);
        var path = agent.id ? agentPathList(agent) : [];
        els.agentPath.hidden = !path.length;
        if (path.length) {
          els.agentPath.appendChild(agentPathButton(rootId, rootId, "主会话"));
          path.forEach(function (item) {
            var id = String(item.id || "");
            if (!id) return;
            els.agentPath.appendChild(A.el("span", "agent-path-sep", "›"));
            els.agentPath.appendChild(agentPathButton(rootId, id, item.label || item.name || shortId(id)));
          });
          els.agentPath.appendChild(A.el("span", "agent-path-sep", "›"));
          els.agentPath.appendChild(A.el("span", "agent-path-current", agent.label || agent.name || shortId(agent.id)));
        }
      }
      if (els.agentChildren) {
        A.clear(els.agentChildren);
        var kids = agent.id ? agentChildList(agent) : [];
        els.agentChildren.hidden = !kids.length;
        if (kids.length) {
          els.agentChildren.appendChild(A.el("span", "agent-children-label", "子代理"));
          kids.forEach(function (child) {
            var id = String((child && child.id) || "");
            if (!id) return;
            var label = String((child && (child.label || child.name)) || shortId(id));
            var chip = A.el("button", "agent-child-chip");
            chip.type = "button";
            chip.setAttribute("data-agent-child-id", id);
            chip.title = "查看子代理会话 " + label;
            var childRunning = child && (child.running !== undefined ? agentEffectiveRunning({ running: child.running, status: child.status }) : agentEffectiveRunning(child));
            var dotClass = childRunning ? " is-running" : child && (child.status === "error" || child.status === "aborted") ? " is-error" : "";
            chip.appendChild(A.el("span", "pop-dot" + dotClass));
            chip.appendChild(A.el("span", "", label));
            chip.addEventListener("click", function () { openAgentView(id); });
            els.agentChildren.appendChild(chip);
          });
        }
      }
    }

    function renderAgentView(initial) {
      var av = state.agentView;
      var data = av.data;
      var agent = (data && data.agent) || {};
      var running = agentEffectiveRunning(agent);
      if (els.agentLoading) els.agentLoading.hidden = !av.loading || !!data;
      if (els.agentError) {
        els.agentError.hidden = !av.error;
        els.agentError.textContent = av.error || "";
      }
      renderAgentHeader(agent, data);
      renderAgentNav(data);
      if (data) renderAgentItems(data, !!initial);
      renderAgentQueue();
      var canMsg = !!(agent && agent.can_message);
      if (els.agentReadonly) {
        var ro = agent && agent.id && !canMsg ? (agent.readonly_reason || "仅可查看会话，不支持继续输入。") : "";
        els.agentReadonly.hidden = !ro;
        els.agentReadonly.textContent = ro ? ("⚠ " + ro) : "";
      }
      if (els.agentComposer) {
        els.agentComposer.hidden = !canMsg;
        var canSteer = canMsg && (agent.can_steer !== undefined && agent.can_steer !== null ? !!agent.can_steer : running);
        if (els.agentInput) {
          els.agentInput.disabled = false;
          els.agentInput.placeholder = running
            ? "子代理运行中：Enter 排队，Ctrl+Enter 插队，Shift+Enter 换行…"
            : ("继续给 " + (agent.name || agent.label || "子代理") + " 发消息…（Enter 发送，Shift+Enter 换行）");
        }
        if (els.agentSend) {
          els.agentSend.disabled = !!av.manual;
          els.agentSend.classList.toggle("is-queueing", running && !av.manual);
          els.agentSend.title = running ? "排队发送（Enter）" : "发送给子代理";
        }
        if (els.agentSteer) {
          els.agentSteer.hidden = !(canSteer && running && !av.manual);
          els.agentSteer.disabled = !!av.manual;
        }
      }
      try { updateHeader(); } catch (err) { /* scope chrome is best-effort */ }
    }
    function scheduleAgentPoll(delay) {
      var av = state.agentView;
      if (av.timer) { window.clearTimeout(av.timer); av.timer = null; }
      if (!delay || !av.id || av.manual || !els.agentView || els.agentView.hidden) return;
      av.timer = window.setTimeout(function () {
        av.timer = null;
        if (!els.agentView || els.agentView.hidden || !state.agentView.id || state.agentView.manual) return;
        loadAgentView(false).catch(function () {});
      }, delay);
    }
    function maybeAgentPoll() {
      var av = state.agentView;
      if (!av.id || av.manual || !els.agentView || els.agentView.hidden) { stopAgentPolling(); return; }
      var running = agentEffectiveRunning(av.data && av.data.agent);
      var pending = (av.pending || []).length > 0;
      if (running) scheduleAgentPoll(1100);
      else if (pending) scheduleAgentPoll(1600);
      else stopAgentPolling();
    }
    async function loadAgentView(initial) {
      var av = state.agentView;
      if (!av.id || !av.rootId || av.manual) return;
      if (!initial && av.loading) return;
      var had = av.data;
      var wasRunning = !!(had && agentEffectiveRunning(had.agent));
      var reqId = (av.reqSeq || 0) + 1;
      av.reqSeq = reqId;
      if (initial) { av.loading = true; renderAgentView(true); }
      try {
        var data = await A.get("/api/sessions?id=" + encodeURIComponent(av.rootId) + "&agent=" + encodeURIComponent(av.id));
        if (reqId !== av.reqSeq || av.id !== state.agentView.id) return;
        av.loading = false; av.error = ""; av.data = data;
        reconcileAgentPending(data.items || []);
        var nowRunning = agentEffectiveRunning(data.agent);
        renderAgentView(!!initial);
        if ((wasRunning && !nowRunning) || (av.justSent && !nowRunning)) {
          av.justSent = false;
          refreshAgentParent();
        }
        var pendingNow = (av.pending || []).length > 0;
        scheduleAgentPoll(nowRunning ? 1100 : (pendingNow ? 1600 : 0));
      } catch (err) {
        if (reqId !== av.reqSeq || av.id !== state.agentView.id) return;
        av.loading = false;
        av.error = (err && err.message) || "加载子代理会话失败";
        renderAgentView(false);
        var retry = agentEffectiveRunning(av.data && av.data.agent) || (av.pending || []).length > 0;
        scheduleAgentPoll(retry ? 1800 : 0);
      }
    }
    function startAgentPolling() {
      maybeAgentPoll();
    }
    function openAgentView(id) {
      if (!els.agentView || !state.active) return;
      stopAgentPolling();
      closePopovers();
      setTeam(false);
      closeLongrunDrawer();
      var av = state.agentView;
      var nextId = String(id || "");
      var changedAgent = av.id !== nextId;
      av.id = nextId; av.rootId = state.active.id; av.data = null; av.error = "";
      av.loading = true; av.sending = false; av.manual = false; av.justSent = false; av.pendingText = "";
      av.reqSeq = (av.reqSeq || 0) + 1; av.inflight = 0;
      if (changedAgent) {
        av.openKeys = {}; av.pending = []; av.pendingSeq = 0; av.itemSigs = {}; av.itemsSig = "";
        if (els.agentItems) A.clear(els.agentItems);
        if (els.agentQueue) { els.agentQueue.hidden = true; A.clear(els.agentQueue); }
        if (els.agentScroll) els.agentScroll.scrollTop = 0;
      }
      els.agentView.hidden = false;
      document.body.classList.add("agent-view-open");
      renderAgentView(true);
      try { updateHeader(); } catch (err) { /* scope chrome is best-effort */ }
      loadAgentView(true).catch(function () {});
      window.setTimeout(function () { if (els.agentInput && !els.agentInput.disabled) { try { els.agentInput.focus(); } catch (err) {} } }, 80);
    }
    function showAgentDetail(detail, opts) {
      if (!els.agentView || !detail || !detail.agent) return;
      stopAgentPolling();
      var av = state.agentView;
      av.id = detail.agent.id || "preview";
      av.rootId = (opts && opts.rootId) || (state.active && state.active.id) || "";
      av.data = detail; av.loading = false; av.error = ""; av.manual = true; av.sending = false; av.justSent = false;
      av.openKeys = {}; av.pending = []; av.itemSigs = {}; av.itemsSig = "";
      els.agentView.hidden = false;
      document.body.classList.add("agent-view-open");
      renderAgentView(true);
      try { updateHeader(); } catch (err) { /* scope chrome is best-effort */ }
    }
    async function sendAgentMessage(delivery) {
      var av = state.agentView;
      var agent = av.data && av.data.agent;
      if (!av.id || !agent || !agent.can_message || av.manual) return;
      var input = els.agentInput;
      var text = String((input && input.value) || "").trim();
      if (!text) { if (input) input.focus(); return; }
      var running = agentEffectiveRunning(agent);
      var mode = delivery === "steer" ? "steer" : "queue";
      var canSteer = agent.can_steer !== undefined && agent.can_steer !== null ? !!agent.can_steer : running;
      if (mode === "steer" && (!running || !canSteer)) mode = "queue";
      var pending = {
        id: "ap-" + (++av.pendingSeq) + "-" + Date.now(),
        text: text, delivery: mode, state: "sending",
        baseline: agentUserCount(av.data && av.data.items, text),
        at: Date.now(), expiresAt: Date.now() + 60000
      };
      av.pending.push(pending);
      av.inflight = (av.inflight || 0) + 1;
      av.sending = true; av.error = ""; av.justSent = true;
      if (input) { input.value = ""; autoGrowAgentInput(); }
      renderAgentView(false);
      scheduleAgentPoll(500);
      try {
        var res = await A.post("/api/sessions", { action: "agent_message", id: av.rootId, agent: av.id, text: text, delivery: mode });
        av.inflight = Math.max(0, (av.inflight || 1) - 1);
        av.sending = av.inflight > 0;
        if (res && res.ok === false) throw new Error(res.error || res.message || "发送失败");
        var current = null;
        for (var i = av.pending.length - 1; i >= 0; i--) { if (av.pending[i].id === pending.id) { current = av.pending[i]; break; } }
        if (current) {
          current.state = "accepted";
          var returned = res && (res.delivery || res.mode || "");
          if (returned === "steer" || returned === "queue") current.delivery = returned;
          if (res && res.fallback === "queue") current.delivery = "queue";
        }
        if (delivery === "steer") {
          if (res && res.fallback === "not_running") A.toast("子代理当前未运行，已加入排队", "success");
          else if (res && res.fallback === "steer_failed") A.toast("实时插队失败，已回退排队", "success");
          else if (res && res.fallback === "steer_unavailable") A.toast("旧版守卫不支持插队，已加入排队", "success");
          else if (res && ((res.delivery && res.delivery !== "steer") || res.fallback === "queue")) A.toast("实时插队不可用，已加入排队", "success");
          else if (mode === "steer" && res && (res.delivery === "steer" || res.mode === "steer" || res.steered === true)) A.toast("已插队：不停止当前轮，模型将在下一步结合调整", "success");
          else if (mode === "steer") A.toast("已提交插队请求，等待子代理确认", "success");
          else if (!running) A.toast("当前未运行，已作为排队消息发送", "success");
          else A.toast("当前子代理不支持插队，已加入排队", "success");
        } else {
          A.toast(running ? "已加入排队，当前轮结束后自动处理" : "已发送给子代理", "success");
        }
        renderAgentView(false);
        scheduleAgentPoll(350);
      } catch (err) {
        av.inflight = Math.max(0, (av.inflight || 1) - 1);
        av.sending = av.inflight > 0;
        av.pending = av.pending.filter(function (item) { return item.id !== pending.id; });
        av.error = (err && err.message) || "发送失败";
        if (input && !input.value) input.value = text;
        renderAgentView(false);
        fail(err);
      }
    }
    function renderMessages(force) {
      hideDiffPop();
      if (state.turnUsageTrigger) closeTurnUsage();
      renderTodoDock();
      var emptyState = !state.active && !state.events.length && !state.pendingUser;
      document.body.classList.toggle("is-chat-empty", emptyState);
      if (emptyState) {
        closePopovers();
        updateTabsUI();
        renderHero();
        updateStatus();
        syncTurnRail();
        updateToBottom();
        return;
      }
      var nearBottom = isNearBottom() || force;
      A.clear(els.messages);
      if (!state.events.length && state.pendingUser) {
        if (state.pendingUser.text || (state.pendingUser.files && state.pendingUser.files.length)) {
          els.messages.appendChild(userNode(state.pendingUser.text, state.pendingUser.files));
        }
      }
      var results = {};
      var subResults = {};
      state.events.forEach(function (ev) {
        var d = ev.data || {};
        if (ev.type === "tool.result" && d.callId) results[d.callId] = d;
        if (ev.type === "subagent.tool.result" && d.callId && d.agentSessionId) subResults[d.agentSessionId + ":" + d.callId] = d;
      });
      var ptc = collectPtcMap();
      var rootCalls = {};
      state.events.forEach(function (ev) {
        if (ev.type === "tool.call" && ev.data && ev.data.callId) rootCalls[String(ev.data.callId)] = true;
      });
      var qRequests = {};
      state.events.forEach(function (ev) {
        if (ev.type === "question.request" && ev.data && ev.data.id) {
          qRequests[String(ev.data.id)] = ev.data.questions || [];
        }
      });
      var usageByTurn = {};
      var routeByTurn = {};
      var lastAssistantByTurn = {};
      var eventBoundary = [];
      var boundary = -1;
      state.events.forEach(function (ev, idx) {
        var ud = ev.data || {};
        if (ev.type === "user.message") boundary += 1;
        var bk = String(boundary >= 0 ? boundary : 0);
        eventBoundary[idx] = bk;
        if (ev.type === "assistant.usage" && ud.usage) {
          if (!usageByTurn[bk]) usageByTurn[bk] = [];
          usageByTurn[bk].push(ud.usage);
        }
        if (ev.type === "request.header" && (ud.provider || ud.model)) {
          var rp = String(ud.provider || "");
          var rm = String(ud.model || "");
          routeByTurn[bk] = rp && rm ? rp + "/" + rm : (rp || rm);
        }
        if (ev.type === "assistant.message" && !ud.agentSessionId) {
          lastAssistantByTurn[bk] = idx;
        }
      });
      var turnUsage = {};
      Object.keys(usageByTurn).forEach(function (k) { turnUsage[k] = usageFromList(usageByTurn[k]); });
      var lastAssistantIdx = -1;
      state.events.forEach(function (ev, idx) {
        if (ev.type === "assistant.message" && !((ev.data || {}).agentSessionId)) lastAssistantIdx = idx;
      });
      if (lastAssistantIdx < 0) {
        state.events.forEach(function (ev, idx) { if (ev.type === "run.end") lastAssistantIdx = idx; });
      }
      function usageForEvent(ev, idx) {
        var d = ev.data || {};
        var bk = eventBoundary[idx] === undefined ? "0" : eventBoundary[idx];
        var fallbackRoute = "";
        if (state.active && state.active.provider && state.active.model) {
          var fp = String(state.active.provider);
          var fm = String(state.active.model);
          if (fp === "deepseek" && fm.indexOf("deepseek") === 0) fp = "deepseek-official";
          fallbackRoute = fp + "/" + fm;
        }
        function withRoute(u) {
          if (u && !u.route) u.route = routeByTurn[bk] || fallbackRoute || "";
          return u;
        }
        if (ev.type === "assistant.message") {
          if (lastAssistantByTurn[bk] === idx) return withRoute(turnUsage[bk] || usageFromList([d.usage]));
          return null;
        }
        if (ev.type === "run.end") {
          return withRoute(turnUsage[bk] || usageFromList([d.usage]));
        }
        return null;
      }
      var seenCtx = {};
      var orphanPtc = {};
      var hasAssistant = false;
      state.events.forEach(function (ev, idx) {
        var d = ev.data || {};
        var type = ev.type || "";
        if (type === "user.message") {
          appendSeqNode(userNode(d.text || "", d.attachments || [], ev), ev);
        } else if (type === "assistant.message") {
          hasAssistant = true;
          if (d.agentSessionId) return;
          appendSeqNode(assistantNode(d.text || "", d.text || "", fmtClock(flowTime(ev)), {
            usage: usageForEvent(ev, idx),
            branchSeq: ev.seq,
            changes: idx === lastAssistantIdx ? state.changes : null
          }), ev);
        } else if (type === "thinking.message") {
          appendSeqNode(thinkingFlowNode(ev, idx), ev);
        } else if (type === "tool.call") {
          var res = results[d.callId];
          appendSeqNode(toolFlowNode(ev, res), ev);
          ptcFlowNodes(ptc, d.callId).forEach(function (node) { appendSeqNode(node, ev); });
        } else if (type === "tool.ptc.start" || type === "tool.ptc.result") {
          var ptcRoot = String(d.rootCallId || "");
          if (!rootCalls[ptcRoot] && !orphanPtc[ptcRoot]) {
            orphanPtc[ptcRoot] = true;
            ptcFlowNodes(ptc, ptcRoot).forEach(function (node) { appendSeqNode(node, ev); });
          }
        } else if (type === "context.injection") {
          var ctxNode = contextInjectionNode(ev, idx, seenCtx);
          if (ctxNode) appendSeqNode(ctxNode, ev);
        } else if (type === "tool.result") {
          if (d.callId && results[d.callId] && state.events.some(function (x) { return x.type === "tool.call" && x.data && x.data.callId === d.callId; })) return;
          var fakeEv = { type: "tool.call", seq: ev.seq, time: ev.time, data: { callId: d.callId, name: d.name || "工具结果", arguments: "" } };
          appendSeqNode(toolFlowNode(fakeEv, d), ev);
        } else if (type.indexOf("subagent.") === 0) {
          /* DSH parity: subagent details live in header popover + trajectory + team drawer */
        } else if (type.indexOf("job.") === 0) {
          /* DSH parity: background jobs live in header popover + trajectory */
        } else if (type.indexOf("plan.") === 0 || type.indexOf("goal.") === 0) {
          var kind = type.indexOf("plan.") === 0 ? "计划" : "目标";
          var plan = document.createElement("details");
          plan.className = "plan-card";
          var pkey = "plan-" + idx;
          plan.setAttribute("data-key", pkey);
          if (state.openTools[pkey]) plan.open = true;
          var psum = document.createElement("summary");
          psum.appendChild(A.icon(type.indexOf("plan.") === 0 ? "list" : "target", ""));
          psum.appendChild(A.el("span", "", kind + " · " + type));
          plan.appendChild(psum);
          plan.appendChild(A.el("pre", "tool-pre", JSON.stringify(d, null, 2).slice(0, 8000)));
          appendSeqNode(plan, ev);
        } else if (type.indexOf("longrun.") === 0) {
          var lrEvNode = systemNote(longrunEventIcon(type), longrunEventText(ev), longrunEventTone(type));
          lrEvNode.setAttribute("data-longrun-event", type.replace("longrun.", ""));
          appendSeqNode(lrEvNode, ev);
        } else if (type === "team.task") {
          var tlTask = (d.raw && d.raw.task) || d.task || {};
          var tlText = "团队任务 " + (tlTask.id || "") + "：" + (tlTask.subject || "（任务）");
          if (tlTask.owner) tlText += " · 负责人 " + tlTask.owner;
          if (tlTask.status) tlText += " · " + tlTask.status;
          if (tlTask.revision) tlText += "（rev " + tlTask.revision + "）";
          appendSeqNode(systemNote("users", tlText), ev);
        } else if (type.indexOf("team.") === 0) {
          appendSeqNode(systemNote("users", "团队事件：" + type.replace("team.", "")), ev);
        } else if (type === "auto.retry.scheduled" || type === "auto.resume.scheduled") {
          appendSeqNode(systemNote("alert-circle", String(d.message || "已安排自动继续"), "warning"), ev);
        } else if (type === "auto.resume.started") {
          appendSeqNode(systemNote("sparkles", "自动继续：" + String(d.message || "开始恢复运行")), ev);
        } else if (type === "auto.retry.gave_up") {
          appendSeqNode(systemNote("alert-circle", String(d.message || "自动重试已达上限，已停止"), "error"), ev);
        } else if (type === "auto.retry.skipped") {
          appendSeqNode(systemNote("alert-circle", String(d.message || "不可重试错误，未自动重试"), "warning"), ev);
        } else if (type === "auto.retry.cancelled") {
          appendSeqNode(systemNote("alert-circle", String(d.message || "已取消自动续跑")), ev);
        } else if (type === "run.interrupted") {
          appendSeqNode(systemNote("alert-circle", String(d.message || "运行中断"), "warning"), ev);
        } else if (type === "approval.auto") {
          var autoNote = d.core === false && d.permission === "danger-full-access"
            ? "已按完全权限策略自动同意（非核心）："
            : "已按本会话核心授权自动允许：";
          appendSeqNode(systemNote("shield-check", autoNote + (d.toolName || "操作"), "success"), ev);
        } else if (type === "approval.decided") {
          var label = d.outcome === "allowed-once" ? "已允许一次" : d.outcome === "rejected" ? "已拒绝" : "已过期";
          if (d.scope === "session") label = "已允许（本会话内）";
          appendSeqNode(systemNote("shield-check", "审批：" + label + " · " + (d.toolName || d.id || ""), d.outcome === "rejected" ? "error" : "success"), ev);
        } else if (type === "question.answered") {
          var qaNode = questionSummaryNode(ev, qRequests);
          if (qaNode) appendSeqNode(qaNode, ev);
        } else if (type === "run.error") {
          var alert = A.el("div", "alert-card");
          alert.appendChild(A.icon("alert-circle", ""));
          alert.appendChild(A.el("span", "", "运行失败：" + (d.message || "未知错误")));
          appendSeqNode(alert, ev);
        } else if (type === "run.cancelled") {
          appendSeqNode(systemNote("pause", "已停止本轮运行"), ev);
        } else if (type === "turn.end" && d.reason && d.reason !== "completed") {
          if (d.reason === "cancelled") appendSeqNode(systemNote("pause", "已停止本轮运行"), ev);
          else appendSeqNode(systemNote("info", "回合结束：" + d.reason), ev);
        } else if (type === "run.end") {
          if (d.finalResponse && !hasAssistant) {
            appendSeqNode(assistantNode(d.finalResponse, d.finalResponse, fmtClock(flowTime(ev)), {
              usage: usageForEvent(ev, idx),
              branchSeq: ev.seq,
              changes: idx === lastAssistantIdx ? state.changes : null
            }), ev);
            hasAssistant = true;
          }
        }
      });
      if (state.changes && lastAssistantIdx < 0) {
        var loneChanges = changesCard(state.changes);
        if (loneChanges) els.messages.appendChild(loneChanges);
      }
      if (state.pendingUser && state.events.length) {
        els.messages.appendChild(userNode(state.pendingUser.text, state.pendingUser.files));
      }
      if (state.running) {
        var waiting = state.approvals.length || state.questions.length;
        els.messages.appendChild(runningRowNode(waiting));
      }
      renderLiveAssistant();
      collectTeam();
      collectJobs();
      updateHeader();
      updateStatus();
      syncTurnRail();
      if (nearBottom) scrollBottom(false);
      else {
        if (state.running) state.hasNewAway = true;
        updateToBottom();
      }
    }

    function liveMatchesSettled(text) {
      var evs = state.events || [];
      for (var i = evs.length - 1; i >= 0; i--) {
        var ev = evs[i];
        if (!ev || ev.type !== "assistant.message") continue;
        var d = ev.data || {};
        if (d.agentSessionId) continue;
        return String(d.text || "") === text;
      }
      return false;
    }

    function liveAssistantNode() {
      var wrap = A.el("div", "msg msg-assistant is-live");
      wrap.setAttribute("data-h2a-live", "");
      var body = A.el("div", "msg-body");
      var head = A.el("div", "msg-live-head");
      head.appendChild(A.el("span", "msg-live-dot"));
      head.appendChild(A.el("span", "msg-live-label", "正在生成…"));
      body.appendChild(head);
      var md = A.el("div", "msg-markdown");
      md.setAttribute("aria-live", "polite");
      body.appendChild(md);
      wrap.appendChild(body);
      return wrap;
    }

    function renderLiveAssistant() {
      if (!els.messages) return;
      var live = state.live && typeof state.live === "object" ? state.live : null;
      var text = live ? String(live.text || "") : "";
      if (text && liveMatchesSettled(text)) text = "";
      if (text && !text.trim()) text = "";
      var old = els.messages.querySelector("[data-h2a-live]");
      if (!text) {
        if (old) old.remove();
        state.liveSig = "";
        updateToBottom();
        return;
      }
      var sig = [
        String(live.attemptId || ""),
        String(live.turn || 0),
        String(live.step || 0),
        String(text.length),
        text.slice(-64)
      ].join("|");
      if (old && state.liveSig === sig) return;
      if (!old) {
        old = liveAssistantNode();
        var runningRow = els.messages.querySelector(".running-row");
        if (runningRow) els.messages.insertBefore(old, runningRow);
        else els.messages.appendChild(old);
      }
      var md = old.querySelector(".msg-markdown");
      if (md) { A.clear(md); A.markdown(md, text); }
      state.liveSig = sig;
      if (state.followTail || isNearBottom()) scrollBottom(false);
      else updateToBottom();
    }

    function collectOpenTools() {
      A.qsa("details[data-key]", els.messages).forEach(function (node) {
        state.openTools[node.getAttribute("data-key")] = node.open;
      });
    }

    function shortId(value) {
      var raw = String(value || "");
      return raw.length > 10 ? raw.slice(0, 8) : raw;
    }

    function collectTeam() {
      var agents = {};
      var tasks = [];
      var taskMap = {};
      function agent(id) {
        id = String(id || "unknown");
        if (!agents[id]) agents[id] = { id: id, name: "", label: "", mode: "", status: "running", parentId: "", depth: 1, messages: [], tools: [], calls: {}, tokensIn: 0, tokensOut: 0, tokensTotal: 0, cacheRead: 0, startedAt: 0, endedAt: 0 };
        return agents[id];
      }
      function touch(a, ev) {
        var t = flowTime(ev);
        if (t) { if (!a.startedAt || t < a.startedAt) a.startedAt = t; if (t > a.endedAt) a.endedAt = t; }
      }
      function addUsage(a, u) {
        u = u || {};
        var i = Number(u.inputTokens) || 0, o = Number(u.outputTokens) || 0;
        a.tokensIn += i; a.tokensOut += o;
        a.tokensTotal += u.totalTokens === undefined || u.totalTokens === null ? i + o : Number(u.totalTokens) || 0;
        if (u.cacheReadTokens !== undefined) a.cacheRead += Number(u.cacheReadTokens) || 0;
      }
      var usageEventAgents = {};
      state.events.forEach(function (ev) {
        if (ev.type === "subagent.usage" && ev.data && ev.data.agentSessionId) usageEventAgents[String(ev.data.agentSessionId)] = true;
      });
      state.events.forEach(function (ev) {
        var d = ev.data || {};
        var a;
        if (ev.type === "subagent.start") {
          a = agent(d.agentSessionId || d.childId); touch(a, ev); if (d.name) a.name = d.name;
          if (d.parentSessionId) a.parentId = String(d.parentSessionId);
        } else if (ev.type === "subagent.catalog") {
          a = agent(d.childId || d.agentSessionId); touch(a, ev); if (d.name) a.name = d.name; if (d.label) a.label = d.label; if (d.mode) a.mode = d.mode;
          if (d.parentSessionId) a.parentId = String(d.parentSessionId);
        } else if (ev.type === "subagent.status") {
          a = agent(d.agentSessionId); touch(a, ev); a.status = d.status || a.status;
        } else if (ev.type === "subagent.usage") {
          a = agent(d.agentSessionId); touch(a, ev); addUsage(a, d.usage);
        } else if (ev.type === "subagent.message") {
          a = agent(d.agentSessionId); touch(a, ev); a.messages.push(d.text || ""); a.status = "running";
          if (!usageEventAgents[String(d.agentSessionId || "")]) addUsage(a, d.usage);
        } else if (ev.type === "subagent.thinking") {
          a = agent(d.agentSessionId); touch(a, ev);
        } else if (ev.type === "subagent.tool.call") {
          a = agent(d.agentSessionId); touch(a, ev); a.calls[d.callId] = d.name || "tool";
          a.tools.push({ name: d.name || "tool", callId: d.callId, isError: false });
        } else if (ev.type === "subagent.tool.result") {
          a = agent(d.agentSessionId); touch(a, ev);
          var prior = null;
          for (var ti = a.tools.length - 1; ti >= 0; ti--) {
            if (a.tools[ti].callId && a.tools[ti].callId === d.callId) { prior = a.tools[ti]; break; }
          }
          if (prior) {
            prior.isError = !!d.isError;
            if ((!prior.name || prior.name === "result") && a.calls[d.callId]) prior.name = a.calls[d.callId];
          } else {
            a.tools.push({ name: a.calls[d.callId] || d.name || "result", callId: d.callId, isError: !!d.isError });
          }
        } else if (ev.type === "subagent.turn.end") {
          a = agent(d.agentSessionId); touch(a, ev); a.status = d.reason === "error" ? "error" : "idle";
        } else if (ev.type === "team.task") {
          var rawTask = (d.raw && d.raw.task) || d.task || {};
          if (rawTask.id) {
            var oldTask = taskMap[rawTask.id];
            if (!oldTask || Number(rawTask.revision || 0) >= Number(oldTask.revision || 0)) {
              taskMap[rawTask.id] = { id: rawTask.id, subject: rawTask.subject || "", status: rawTask.status || "", owner: rawTask.ownerName || rawTask.owner || rawTask.assignee || "", revision: Number(rawTask.revision) || 0, description: rawTask.description || "", fromEvent: true };
            }
          }
        } else if (ev.type === "tool.call" && String(d.name || "").indexOf("team_task_") === 0) {
          var args = {};
          try { args = JSON.parse(d.arguments || "{}"); } catch (err) { args = {}; }
          tasks.push({ callId: d.callId || "", name: d.name || "team_task", subject: args.subject || args.task_id || "", detail: args.description || "", result: "", isError: false });
        } else if (ev.type === "tool.result" && tasks.length) {
          for (var i2 = tasks.length - 1; i2 >= 0; i2--) {
            if (tasks[i2].callId && tasks[i2].callId === d.callId && !tasks[i2].result) {
              tasks[i2].result = String(d.text || "").slice(0, 220);
              tasks[i2].isError = !!d.isError;
              break;
            }
          }
        }
      });
      // 根已结束但子代理缺少终态事件（仅旧 subagent.status=running）时修正 stale running：
      // 根 run.cancelled/run.error/run.end 或根会话已非 running，且子代理最后事件不晚于根结束时间 → 归为终态。
      var rootLastStart = 0, rootLastEnd = 0, rootLastEndType = "", rootLastAny = 0, rootLastEndEv = null;
      (state.events || []).forEach(function (ev) {
        var t = flowTime(ev);
        if (!t) return;
        var d = ev.data || {};
        if (ev.type === "run.start") { if (t > rootLastStart) rootLastStart = t; return; }
        if (ev.type === "run.end" || ev.type === "run.cancelled" || ev.type === "run.error") {
          if (t >= rootLastEnd) { rootLastEnd = t; rootLastEndType = ev.type; rootLastEndEv = ev; }
          return;
        }
        if (!d.agentSessionId && !d.childId) { if (t > rootLastAny) rootLastAny = t; }
      });
      var rootRunningNow = !!(state.running || (state.active && String(state.active.status || "") === "running"));
      var rootEndValid = rootLastEnd >= rootLastStart;
      var rootEnded = !rootRunningNow || (rootEndValid && rootLastEnd > 0);
      var rootEndAt = (rootEndValid ? rootLastEnd : 0) || rootLastAny || 0;
      var rootFinish = String(((rootEndValid && rootLastEndEv && rootLastEndEv.data) || {}).finishReason || "").toLowerCase();
      var rootAborted = rootEndValid && (rootLastEndType === "run.cancelled" || rootLastEndType === "run.error" || rootFinish.indexOf("cancel") >= 0 || rootFinish.indexOf("error") >= 0 || rootFinish.indexOf("fail") >= 0);
      if (rootEnded) {
        Object.keys(agents).forEach(function (aid) {
          var a = agents[aid];
          if (!a || String(a.status || "") !== "running") return;
          var stale = !rootEndAt || !a.endedAt || a.endedAt <= rootEndAt + 0.5;
          if (stale) {
            a.status = rootAborted ? "aborted" : "idle";
            a.staleRunning = true;
          }
        });
      }
      state.teamAgents = agents;
      var eventTasks = Object.keys(taskMap).map(function (key) { return taskMap[key]; });
      eventTasks.sort(function (a, b) { return a.id < b.id ? -1 : a.id > b.id ? 1 : 0; });
      state.teamTasks = eventTasks.length ? eventTasks : tasks;
      orderTeamAgents();
      var rootId = String((state.active && state.active.id) || "");
      var totals = computeTeamTokenTotals(agents, rootId);
      var descendantTokens = 0;
      Object.keys(agents).forEach(function (id) {
        var t = totals[id] || { own: 0, cumulative: 0, descendants: 0 };
        agents[id].tokensOwn = t.own;
        agents[id].tokensCumulative = t.cumulative;
        agents[id].descendants = t.descendants;
        descendantTokens += t.own;
      });
      state.teamDescendantTokens = descendantTokens;
    }

    function orderTeamAgents() {
      var agents = state.teamAgents || {};
      var rootId = String((state.active && state.active.id) || "");
      var ids = Object.keys(agents);
      var children = {};
      var roots = [];
      ids.forEach(function (id) {
        var a = agents[id] || {};
        var pid = String(a.parentId || "");
        if (!pid || pid === rootId || pid === id || !agents[pid]) roots.push(id);
        else (children[pid] = children[pid] || []).push(id);
      });
      function byStartAndName(a, b) {
        var aa = agents[a] || {}, bb = agents[b] || {};
        var at = Number(aa.startedAt || aa.endedAt || 0), bt = Number(bb.startedAt || bb.endedAt || 0);
        if (at !== bt) return at - bt;
        var an = String(aa.name || aa.label || a), bn = String(bb.name || bb.label || b);
        return an < bn ? -1 : an > bn ? 1 : 0;
      }
      var order = [];
      var seen = {};
      function walk(id, depth) {
        if (seen[id] || !agents[id]) return;
        seen[id] = true;
        agents[id].depth = depth;
        order.push(id);
        (children[id] || []).slice().sort(byStartAndName).forEach(function (childId) {
          walk(childId, depth + 1);
        });
      }
      roots.sort(byStartAndName).forEach(function (id) { walk(id, 1); });
      ids.filter(function (id) { return !seen[id]; }).sort(byStartAndName).forEach(function (id) {
        walk(id, 1);
      });
      state.teamAgentOrder = order;
    }

    function renderTeam() {
      if (state.autoLoading) {
        if (els.teamCount) { els.teamCount.textContent = "…"; els.teamCount.hidden = false; }
        if (els.teamBody) {
          A.clear(els.teamBody);
          els.teamBody.appendChild(A.el("div", "team-empty", "正在补齐全量事件以加载全部子代理与团队任务（已加载 " + (state.events || []).length + " / 共 " + (Number(state.eventsTotal) || "…") + " 条）…"));
        }
        return;
      }
      collectTeam();
      var ids = Object.keys(state.teamAgents || {});
      var order = (state.teamAgentOrder && state.teamAgentOrder.length) ? state.teamAgentOrder : ids;
      var tasks = state.teamTasks || [];
      var count = ids.length + tasks.length;
      if (els.teamCount) {
        els.teamCount.textContent = String(count);
        els.teamCount.hidden = count === 0;
      }
      if (!els.teamBody) return;
      A.clear(els.teamBody);
      if (!count) {
        els.teamBody.appendChild(A.el("div", "team-empty", "还没有子代理或团队任务。开启“团队模式”后，模型可以调用 subagent 派生协作者，或通过 team_task_* 工具创建团队任务板；活动会出现在这里和主时间线。"));
        return;
      }
      order.forEach(function (id) {
        var a = state.teamAgents[id];
        var depth = Math.max(1, Number(a.depth) || 1);
        var card = A.el("div", "agent-card is-clickable");
        card.setAttribute("data-agent-id", id);
        card.setAttribute("data-depth", String(depth));
        if (depth > 1) {
          card.classList.add("is-child");
          card.style.setProperty("--agent-depth", String(depth - 1));
        }
        var cumTok = Number(a.tokensCumulative !== undefined && a.tokensCumulative !== null ? a.tokensCumulative : (a.tokensTotal || 0)) || 0;
        var ownTok = Number(a.tokensOwn !== undefined && a.tokensOwn !== null ? a.tokensOwn : (a.tokensTotal || 0)) || 0;
        var descTok = Math.max(0, cumTok - ownTok);
        card.title = "点击查看子代理会话 · 累计 " + fmtTokenExact(cumTok) + " tok（自身 " + fmtTokenExact(ownTok) + (descTok > 0 ? " + 后代 " + fmtTokenExact(descTok) : "") + "）";
        card.addEventListener("click", function () { openAgentView(id); });
        var head = A.el("div", "agent-card-head");
        var name = A.el("div", "agent-card-name");
        name.appendChild(A.el("span", "agent-dot"));
        name.appendChild(A.el("span", "", (a.name || "子代理") + (a.label ? " · " + a.label : "")));
        head.appendChild(name);
        var statusText = a.status === "running" ? "运行中" : a.status === "error" ? "出错" : a.status === "aborted" ? "已中止" : "空闲";
        var tag = A.el("span", "mini-tag" + (a.status === "error" || a.status === "aborted" ? " is-error" : ""), statusText);
        head.appendChild(tag);
        var chev = A.el("span", "agent-card-chevron");
        chev.appendChild(A.icon("chevron-right", ""));
        head.appendChild(chev);
        card.appendChild(head);
        card.appendChild(A.el("div", "agent-card-meta", "id " + shortId(a.id) + " · " + agentModeText(a.mode) + " · 消息 " + a.messages.length + " · 工具 " + a.tools.length + " · 累计 " + compactNum(cumTok) + " tok" + (a.descendants ? "（含 " + a.descendants + " 后代）" : "") + " · 点击查看会话"));
        if (a.messages.length) card.appendChild(A.el("div", "agent-card-msg", a.messages.slice(-2).join("\n\n").slice(0, 900)));
        if (a.tools.length) {
          var tools = A.el("div", "agent-tools");
          a.tools.slice(-8).forEach(function (t) {
            var tg = A.el("span", "mini-tag" + (t.isError ? " is-error" : ""), t.name + (t.isError ? "（错误）" : ""));
            tools.appendChild(tg);
          });
          card.appendChild(tools);
        }
        els.teamBody.appendChild(card);
      });
      if (tasks.length) {
        var box = A.el("div", "team-tasks");
        box.appendChild(A.el("div", "team-tasks-title", "团队任务板"));
        tasks.forEach(function (task) {
          var row = A.el("div", "task-row");
          var head = A.el("div", "task-row-head");
          var tagText = task.fromEvent
            ? String(task.id || "task") + (task.status ? " · " + task.status : "")
            : String(task.name || "").replace("team_task_", "");
          head.appendChild(A.el("span", "mini-tag" + (task.isError ? " is-error" : ""), tagText));
          head.appendChild(A.el("span", "", task.subject || "（任务）"));
          row.appendChild(head);
          var detail = task.fromEvent
            ? ("负责人 " + (task.owner || "—") + " · rev " + (task.revision || 0) + (task.description ? " · " + task.description : ""))
            : (task.result || task.detail);
          if (detail) row.appendChild(A.el("div", "task-row-detail", String(detail).slice(0, 240)));
          box.appendChild(row);
        });
        els.teamBody.appendChild(box);
      }
    }

    function setTeam(open) {
      if (!els.teamPanel) return;
      if (open) closeLongrunDrawer();
      els.teamPanel.hidden = !open;
      if (els.teamScrim) els.teamScrim.hidden = !open;
      if (els.teamToggle) els.teamToggle.classList.toggle("is-active", !!open);
      if (open) renderTeam();
    }

    // ---------- long-run task (0.17): status / waits / checkpoints / budget / governance ----------
    function longrunClip(value, limit) {
      var s = String(value === undefined || value === null ? "" : value).replace(/\s+/g, " ").trim();
      limit = limit || 120;
      return s.length > limit ? s.slice(0, limit - 1) + "…" : s;
    }
    function longrunStatusMeta(status) {
      var s = String(status || "").toLowerCase();
      var map = {
        active: { key: "active", label: "运行中", tone: "active" },
        waiting: { key: "waiting", label: "等待中", tone: "waiting" },
        paused: { key: "paused", label: "已暂停", tone: "paused" },
        needs_approval: { key: "needs_approval", label: "待确认", tone: "approval" },
        stalled: { key: "stalled", label: "停滞", tone: "stalled" },
        completed: { key: "completed", label: "已完成", tone: "done" },
        cancelled: { key: "cancelled", label: "已取消", tone: "cancelled" }
      };
      return map[s] || { key: s || "idle", label: "空闲", tone: "idle" };
    }
    function longrunLiveStatus(status) { return ["active", "waiting", "paused", "needs_approval", "stalled"].indexOf(String(status || "").toLowerCase()) >= 0; }
    function longrunNum(v) { var n = Number(v); return isFinite(n) ? n : 0; }
    function longrunSeconds(v) { var n = Number(v); if (!isFinite(n) || n <= 0) return 0; return n > 1e12 ? n / 1000 : n; }
    function longrunPad(n) { return (n < 10 ? "0" : "") + n; }
    function longrunNow() {
      var d = state.longrun.data;
      if (d && d.server_now) {
        var base = longrunSeconds(d.server_now);
        if (base) return base + Math.max(0, (Date.now() - (state.longrun.fetchedAt || Date.now())) / 1000);
      }
      return Date.now() / 1000;
    }
    function longrunFmtAbs(value, withSeconds) {
      var sec = longrunSeconds(value);
      if (!sec) return "—";
      var d = new Date(sec * 1000);
      var now = new Date();
      var hm = longrunPad(d.getHours()) + ":" + longrunPad(d.getMinutes()) + (withSeconds ? ":" + longrunPad(d.getSeconds()) : "");
      var sameDay = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
      if (sameDay) return hm;
      return longrunPad(d.getMonth() + 1) + "-" + longrunPad(d.getDate()) + " " + hm;
    }
    function longrunFmtFull(value) {
      var sec = longrunSeconds(value);
      if (!sec) return "—";
      var d = new Date(sec * 1000);
      return d.getFullYear() + "-" + longrunPad(d.getMonth() + 1) + "-" + longrunPad(d.getDate()) + " " +
        longrunPad(d.getHours()) + ":" + longrunPad(d.getMinutes()) + ":" + longrunPad(d.getSeconds());
    }
    function longrunFmtDur(value) {
      var sec = Math.max(0, Math.round(longrunNum(value)));
      if (sec < 60) return sec + " 秒";
      var days = Math.floor(sec / 86400);
      var hours = Math.floor((sec % 86400) / 3600);
      var mins = Math.floor((sec % 3600) / 60);
      var secs = sec % 60;
      if (days > 0) return days + " 天" + (hours ? " " + hours + " 小时" : "");
      if (hours > 0) return hours + " 小时" + (mins ? " " + mins + " 分" : "");
      return mins + " 分" + (secs ? " " + secs + " 秒" : "");
    }
    function longrunFmtRemainCompact(value) {
      var sec = Math.max(0, Math.round(longrunNum(value)));
      if (sec < 60) return sec + "s";
      if (sec < 3600) return Math.floor(sec / 60) + "m" + (sec % 60 ? (sec % 60) + "s" : "");
      if (sec < 86400) return Math.floor(sec / 3600) + "h" + Math.floor((sec % 3600) / 60) + "m";
      return Math.floor(sec / 86400) + "d" + Math.floor((sec % 86400) / 3600) + "h";
    }
    function longrunParseJson(value, fallback) {
      if (value && typeof value === "object") return value;
      if (typeof value === "string" && value) {
        try { return JSON.parse(value); } catch (err) { return fallback; }
      }
      return fallback;
    }
    function normalizeLongrunWait(w) {
      var out = {};
      Object.keys(w || {}).forEach(function (k) { out[k] = w[k]; });
      out.id = String(out.id || out.wait_id || "");
      out.kind = String(out.kind || out.wait_kind || "").toLowerCase();
      out.status = String(out.status || "waiting").toLowerCase();
      out.reason = String(out.reason || out.message || "");
      out.spec = longrunParseJson(out.spec, {}) || {};
      out.result = longrunParseJson(out.result, {}) || {};
      out.error = String(out.error || "");
      out.agent_id = String(out.agent_id || "");
      out.created_at = longrunSeconds(out.created_at) || 0;
      out.wake_at = longrunSeconds(out.wake_at) || 0;
      out.timeout_at = longrunSeconds(out.timeout_at) || 0;
      out.woken_at = longrunSeconds(out.woken_at) || 0;
      return out;
    }
    function normalizeLongrunCheckpoint(cp) {
      var out = {};
      Object.keys(cp || {}).forEach(function (k) { out[k] = cp[k]; });
      out.id = String(out.id || out.checkpoint_id || "");
      out.name = String(out.name || out.title || "");
      out.content = String(out.content !== undefined ? out.content : (out.text !== undefined ? out.text : ""));
      out.created_at = longrunSeconds(out.created_at) || 0;
      out.updated_at = longrunSeconds(out.updated_at) || 0;
      return out;
    }
    function normalizeLongrunTodo(raw) {
      var list = Array.isArray(raw) ? raw : (raw && Array.isArray(raw.todos) ? raw.todos : []);
      return list.map(function (item) {
        if (typeof item === "string") return { content: item, status: "pending" };
        var o = item || {};
        return {
          content: String(o.content || o.text || o.title || o.name || o.subject || ""),
          status: String(o.status || "pending").toLowerCase(),
          activeForm: String(o.activeForm || "")
        };
      }).filter(function (item) { return !!item.content; });
    }
    function normalizeLongrunPayload(data, sid) {
      var d = data && typeof data === "object" ? data : {};
      var waits = Array.isArray(d.waits) ? d.waits.map(normalizeLongrunWait) : [];
      var cps = Array.isArray(d.checkpoints) ? d.checkpoints.map(normalizeLongrunCheckpoint) : [];
      return {
        ok: d.ok !== false,
        session_id: String(d.session_id || sid || ""),
        task: d.task && typeof d.task === "object" ? d.task : null,
        waits: waits,
        checkpoints: cps,
        goal: d.goal && typeof d.goal === "object" ? d.goal : (d.goal ? { objective: String(d.goal) } : null),
        todo: normalizeLongrunTodo(d.todo !== undefined ? d.todo : d.todos),
        config: d.config && typeof d.config === "object" ? d.config : {},
        server_now: longrunSeconds(d.server_now) || (Date.now() / 1000)
      };
    }
    function longrunWaitKindLabel(kind) {
      var map = { time: "时间", job: "后台任务", subagent: "子代理", file: "文件", event: "事件", confirm: "人工确认" };
      return map[String(kind || "").toLowerCase()] || (kind ? String(kind) : "条件");
    }
    function longrunWaitStatusLabel(status) {
      var map = { waiting: "等待中", woken: "已唤醒", cancelled: "已取消", expired: "已超时", superseded: "被新等待替换" };
      return map[String(status || "").toLowerCase()] || (status ? String(status) : "未知");
    }
    function longrunWaitStatusTone(status) {
      var s = String(status || "").toLowerCase();
      if (s === "waiting") return "is-waiting";
      if (s === "woken") return "is-ok";
      if (s === "expired") return "is-danger";
      return "";
    }
    function longrunWaitNextAt(w) {
      var t = longrunSeconds(w && w.wake_at);
      if (t) return t;
      var spec = (w && w.spec) || {};
      var until = longrunSeconds(spec.until);
      if (until) return until;
      if (spec.seconds && w && w.created_at) return w.created_at + longrunNum(spec.seconds);
      return 0;
    }
    function longrunWaitCondition(w) {
      var spec = (w && w.spec) || {};
      var kind = String((w && w.kind) || "").toLowerCase();
      var bits = [];
      var now = longrunNow();
      if (kind === "time") {
        var at = longrunWaitNextAt(w);
        if (at) bits.push((at > now ? "约 " + longrunFmtDur(at - now) + "后唤醒 · " + longrunFmtAbs(at) : "已到唤醒时间 " + longrunFmtAbs(at)));
        else bits.push("时间等待（未提供唤醒时间）");
      } else if (kind === "job") {
        bits.push("等待后台任务 " + String(spec.job || spec.job_id || spec.id || "?") + " 结算");
      } else if (kind === "subagent") {
        var subTxt = spec.all ? "全部" : (Array.isArray(spec.agent_ids) && spec.agent_ids.length ? spec.agent_ids.join(", ") : String(spec.subagent || spec.agent_id || spec.agent || "?"));
        bits.push("等待子代理 " + subTxt + " 结束");
      } else if (kind === "file") {
        var fm = String(spec.file_mode || spec.mode || "changed");
        var fmLabel = { changed: "变化", exists: "存在", created: "创建", deleted: "删除" }[fm] || fm;
        bits.push("等待文件 " + String(spec.file || spec.path || "?") + " " + fmLabel);
      } else if (kind === "event") {
        bits.push("等待外部事件 " + String(spec.event || spec.key || w.signal_key || "?") + "（signal 触发）");
      } else if (kind === "confirm") {
        bits.push("等待人工确认后继续（在下方点击“确认并唤醒”，或批准继续）");
      } else if (Object.keys(spec).length) {
        bits.push(longrunClip(JSON.stringify(spec), 160));
      } else {
        bits.push("条件等待");
      }
      var tmo = longrunSeconds(w && w.timeout_at) || (spec.timeout_seconds ? (longrunSeconds(w && w.created_at) || now) + longrunNum(spec.timeout_seconds) : 0);
      if (tmo && !(kind === "time" && longrunWaitNextAt(w))) bits.push((tmo > now ? "兜底超时约 " + longrunFmtDur(tmo - now) + "后 · " + longrunFmtAbs(tmo) : "兜底超时 " + longrunFmtAbs(tmo)));
      return bits.join(" · ");
    }
    function longrunBudgetChip(task, now) {
      if (!task) return "";
      var deadline = longrunSeconds(task.deadline_at);
      if (deadline) {
        var rem = deadline - now;
        return rem > 0 ? "预算剩 " + longrunFmtRemainCompact(rem) : "预算已到";
      }
      if (longrunNum(task.token_limit) > 0) {
        var used = longrunNum(task.tokens_used);
        var limit = longrunNum(task.token_limit);
        return used >= limit ? "Token 已达上限" : "Token " + compactNum(used) + "/" + compactNum(limit);
      }
      return "";
    }
    function longrunSummary(data, now) {
      now = now || longrunNow();
      data = data || {};
      var task = data.task || null;
      var waits = data.waits || [];
      var cps = data.checkpoints || [];
      var waiting = waits.filter(function (w) { return w && w.status === "waiting"; });
      if (!task) {
        return { hasTask: false, statusKey: "idle", status: "空闲", tone: "idle", detail: "无进行中任务", waitingCount: 0, checkpoints: cps.length, nextWakeAt: 0, budgetText: "", tip: "当前会话暂无长任务；点击查看说明与配置" };
      }
      var meta = longrunStatusMeta(task.status);
      var st = String(task.status || "").toLowerCase();
      var nextWakeAt = 0;
      var nextTimeoutAt = 0;
      waiting.forEach(function (w) {
        var t = longrunWaitNextAt(w);
        if (t && (!nextWakeAt || t < nextWakeAt)) nextWakeAt = t;
        var tmo = longrunSeconds(w.timeout_at);
        if (tmo && (!nextTimeoutAt || tmo < nextTimeoutAt)) nextTimeoutAt = tmo;
      });
      var parts = [];
      var cpCount = cps.length;
      var budgetTxt = longrunBudgetChip(task, now);
      if (st === "waiting") {
        if (nextWakeAt) parts.push("下次唤醒 " + longrunFmtAbs(nextWakeAt));
        else if (nextTimeoutAt) parts.push("超时 " + longrunFmtAbs(nextTimeoutAt));
        else parts.push("条件等待");
        if (cpCount) parts.push("检查点 " + cpCount);
        if (budgetTxt) parts.push(budgetTxt);
      } else if (st === "needs_approval") {
        parts.push("需批准");
        if (cpCount) parts.push("检查点 " + cpCount);
      } else if (st === "stalled") {
        parts.push("无进展 " + longrunNum(task.no_progress) + "/" + (longrunNum(task.no_progress_limit) || "∞"));
        if (cpCount) parts.push("检查点 " + cpCount);
      } else if (st === "paused") {
        if (task.pause_reason) parts.push("原因：" + longrunClip(task.pause_reason, 14));
        if (cpCount) parts.push("检查点 " + cpCount);
      } else if (st === "active") {
        if (budgetTxt) parts.push(budgetTxt);
        if (cpCount) parts.push("检查点 " + cpCount);
        if (!budgetTxt && !cpCount && longrunNum(task.max_wakes)) parts.push("唤醒 " + longrunNum(task.wake_count) + "/" + longrunNum(task.max_wakes));
      } else {
        if (cpCount) parts.push("检查点 " + cpCount);
        if (longrunNum(task.token_limit)) parts.push("Token " + compactNum(longrunNum(task.tokens_used)) + "/" + compactNum(longrunNum(task.token_limit)));
      }
      var tip = "状态：" + meta.label + (task.objective ? "；目标：" + longrunClip(task.objective, 120) : "") +
        (nextWakeAt ? "；下次唤醒：" + longrunFmtAbs(nextWakeAt) : "") +
        "；检查点 " + cpCount + (waiting.length ? "；等待条件 " + waiting.length + " 个" : "");
      return { hasTask: true, statusKey: st, status: meta.label, tone: meta.tone, detail: parts.join(" · "), waitingCount: waiting.length, checkpoints: cpCount, nextWakeAt: nextWakeAt, nextTimeoutAt: nextTimeoutAt, budgetText: budgetTxt, tip: tip };
    }
    function longrunEventsMaxSeq(events) {
      var max = 0;
      (events || []).forEach(function (ev) {
        if (ev && String(ev.type || "").indexOf("longrun.") === 0) max = Math.max(max, Number(ev.seq) || 0);
      });
      return max;
    }
    function longrunEventIcon(type) {
      var t = String(type || "");
      if (t === "longrun.completed") return "check-circle";
      if (t === "longrun.needs_approval" || t === "longrun.stalled" || t === "longrun.watchdog" || t === "longrun.request_error" || t === "longrun.cancelled") return "alert-circle";
      if (t === "longrun.wait" || t === "longrun.wake") return "clock";
      if (t === "longrun.checkpoint" || t === "longrun.checkpoint.deleted") return "save";
      if (t === "longrun.paused") return "pause";
      if (t === "longrun.resumed" || t === "longrun.signal") return "play";
      if (t === "longrun.extend" || t === "longrun.budget") return "gauge";
      if (t === "longrun.confirm") return "shield-check";
      return "flag";
    }
    function longrunEventTone(type) {
      var t = String(type || "");
      if (t === "longrun.needs_approval" || t === "longrun.stalled" || t === "longrun.watchdog") return "warning";
      if (t === "longrun.request_error") return "error";
      if (t === "longrun.completed") return "success";
      return "";
    }
    function longrunEventText(ev) {
      var t = String((ev && ev.type) || "");
      var d = (ev && ev.data) || {};
      var reason = d.reason || d.message || "";
      var summary = d.summary || d.text || "";
      var at = d.wake_at || d.wakeAt || d.timeout_at || d.timeoutAt || "";
      if (t === "longrun.started") return "长任务已开始" + (d.objective ? "：" + longrunClip(d.objective, 160) : (reason ? "：" + longrunClip(reason) : ""));
      if (t === "longrun.task") {
        var tm = longrunStatusMeta(d.status || d.to_status || "");
        return "长任务状态：" + tm.label + (d.objective ? " · " + longrunClip(d.objective, 100) : (reason ? " · " + longrunClip(reason) : ""));
      }
      if (t === "longrun.wait") {
        var wt = "长任务等待中" + (d.kind || d.wait_kind ? " · " + longrunWaitKindLabel(d.kind || d.wait_kind) : "") + (reason ? "：" + longrunClip(reason) : "");
        if (at) wt += "（" + ((d.wake_at || d.wakeAt) ? "下次唤醒 " : "兜底超时 ") + longrunFmtAbs(at) + "）";
        else if (d.seconds || (d.spec && d.spec.seconds)) wt += "（约 " + longrunFmtDur(d.seconds || d.spec.seconds) + "）";
        return wt;
      }
      if (t === "longrun.wait.cancelled") return "已取消长任务等待" + (reason ? "：" + longrunClip(reason) : ((d.waitId || d.wait_id) ? " · " + (d.waitId || d.wait_id) : ""));
      if (t === "longrun.wake") {
        var ww = "长任务已唤醒" + (d.kind ? " · " + longrunWaitKindLabel(d.kind) : "") + (d.expired ? "（超时）" : "") + (reason ? "：" + longrunClip(reason) : ((d.waitId || d.wait_id) ? " · " + (d.waitId || d.wait_id) : ""));
        if (d.result) ww += " · " + longrunClip(typeof d.result === "string" ? d.result : JSON.stringify(d.result), 140);
        return ww;
      }
      if (t === "longrun.checkpoint") return "已保存检查点" + (d.name ? "：" + longrunClip(d.name, 100) : "") + ((d.text || d.content) ? " · " + longrunClip(d.text || d.content, 120) : "");
      if (t === "longrun.checkpoint.deleted") return "已删除检查点" + ((d.name || d.checkpointId || d.checkpoint_id) ? "：" + longrunClip(d.name || d.checkpointId || d.checkpoint_id, 100) : "");
      if (t === "longrun.budget") {
        var bb = [];
        if (d.base_seconds !== undefined) bb.push("时间预算 " + (longrunNum(d.base_seconds) > 0 ? longrunFmtDur(d.base_seconds) : "未启用"));
        if (d.token_limit !== undefined) bb.push("Token 上限 " + (longrunNum(d.token_limit) > 0 ? String(d.token_limit) : "不限"));
        if (d.max_extend_seconds !== undefined) bb.push("最大加时 " + longrunFmtDur(d.max_extend_seconds));
        if (d.message) bb.push(longrunClip(d.message, 100));
        return "长任务预算更新" + (bb.length ? "：" + bb.join(" · ") : "");
      }
      if (t === "longrun.extend") {
        var gift = d.seconds !== undefined ? d.seconds : (d.granted_seconds !== undefined ? d.granted_seconds : d.requested_seconds);
        return "长任务加时" + (gift !== undefined ? " +" + longrunFmtDur(gift) : "") + (d.unlimited ? "（不限时）" : "") + (reason ? "：" + longrunClip(reason) : "") + (d.capped ? "（已达上限）" : "") + (d.extended_seconds !== undefined ? "（已加时 " + longrunFmtDur(d.extended_seconds) + "）" : "");
      }
      if (t === "longrun.needs_approval") {
        var why = d.approval_reason || "";
        if (!why) {
          if (d.reason === "token_limit") why = "Token 预算已达上限（" + (d.tokens_used !== undefined ? d.tokens_used : "?") + "/" + (d.token_limit !== undefined ? d.token_limit : "?") + "）";
          else if (d.reason === "deadline") why = "时间预算到期" + (d.message ? "（" + d.message + "）" : "");
          else if (d.reason === "max_wakes") why = "唤醒次数已达上限（" + (d.limit !== undefined ? d.limit : "?") + "）";
          else why = d.message || d.reason || "需要人工确认后继续";
        }
        return "长任务需要你的确认：" + longrunClip(why, 180);
      }
      if (t === "longrun.stalled") {
        var np = d.no_progress !== undefined ? d.no_progress : d.noProgress;
        var nl = d.no_progress_limit !== undefined ? d.no_progress_limit : d.limit;
        return "长任务停滞" + (np !== undefined ? " · 无进展 " + longrunNum(np) + "/" + (longrunNum(nl) || "?") : "") + (reason || d.message ? "：" + longrunClip(reason || d.message) : "");
      }
      if (t === "longrun.watchdog") {
        var jn = Array.isArray(d.jobs) ? d.jobs.length : 0;
        return "长任务看门狗" + (d.watchdog_count !== undefined ? " · 第 " + longrunNum(d.watchdog_count) + " 次" : "") + (jn ? " · 后台任务 " + jn + " 个" : "") + (reason ? "：" + longrunClip(reason) : "");
      }
      if (t === "longrun.notify") return "长任务提醒" + (d.title ? "：" + longrunClip(d.title, 100) : "") + (d.detail ? " · " + longrunClip(d.detail, 120) : "");
      if (t === "longrun.confirm") return "长任务已确认" + (reason ? "：" + longrunClip(reason) : "") + (d.seconds !== undefined ? "（加时 " + longrunFmtDur(d.seconds) + "）" : "");
      if (t === "longrun.completed") return "长任务已完成" + (summary || reason ? "：" + longrunClip(summary || reason, 200) : "");
      if (t === "longrun.request_error") return "长任务请求失败" + (d.error || d.message || reason ? "：" + longrunClip(d.error || d.message || reason, 180) : "");
      if (t === "longrun.cancelled") return "长任务已取消" + (reason ? "：" + longrunClip(reason) : "");
      if (t === "longrun.paused") return "长任务已暂停" + (reason ? "：" + longrunClip(reason) : "");
      if (t === "longrun.resumed") return "长任务已恢复" + (reason ? "：" + longrunClip(reason) : "");
      if (t === "longrun.signal") return "长任务收到信号" + (d.key ? "：" + longrunClip(d.key, 80) : "") + (d.payload && Object.keys(d.payload).length ? " · " + longrunClip(typeof d.payload === "string" ? d.payload : JSON.stringify(d.payload), 100) : "");
      return "长任务事件：" + t.replace(/^longrun\./, "") + (reason ? " · " + longrunClip(reason) : "");
    }
    function stopLongrunPolling() {
      if (state.longrun.timer) { window.clearTimeout(state.longrun.timer); state.longrun.timer = null; }
      if (state.longrun.eventTimer) { window.clearTimeout(state.longrun.eventTimer); state.longrun.eventTimer = null; }
    }
    function resetLongrunForSession() {
      stopLongrunPolling();
      state.longrun.data = null;
      state.longrun.loading = false;
      state.longrun.error = "";
      state.longrun.open = false;
      state.longrun.reqSeq = (state.longrun.reqSeq || 0) + 1;
      state.longrun.busy = false;
      state.longrun.actionError = "";
      state.longrun.renderedSig = "";
      state.longrun.openCps = {};
      state.longrun.openHistory = false;
      state.longrun.fetchedAt = 0;
      state.longrun.eventsSeq = 0;
      state.longrun.pendingRender = false;
      if (els.longrunPanel) els.longrunPanel.hidden = true;
      if (els.longrunScrim) els.longrunScrim.hidden = true;
      if (els.longrunChip) { els.longrunChip.hidden = true; els.longrunChip.setAttribute("aria-expanded", "false"); }
      if (els.longrunBody) A.clear(els.longrunBody);
    }
    function startLongrunForSession(id) {
      resetLongrunForSession();
      if (!state.active || state.active.id !== id) return;
      state.longrun.eventsSeq = longrunEventsMaxSeq(state.events);
      loadLongrun({ initial: true });
    }
    function noteLongrunEvents() {
      var max = longrunEventsMaxSeq(state.events);
      if (max <= (state.longrun.eventsSeq || 0)) return;
      state.longrun.eventsSeq = max;
      if (state.longrun.eventTimer) window.clearTimeout(state.longrun.eventTimer);
      state.longrun.eventTimer = window.setTimeout(function () {
        state.longrun.eventTimer = null;
        if (state.active) loadLongrun({ background: true });
      }, 120);
    }
    function longrunPollDelay(data) {
      var st = data && data.task ? String(data.task.status || "").toLowerCase() : "";
      if (st === "waiting" || st === "needs_approval" || st === "stalled") return 4000;
      if (st === "active" || st === "paused") return 4500;
      if (!st) return 12000;
      return 15000;
    }
    function scheduleLongrunPoll(delay) {
      if (state.longrun.timer) { window.clearTimeout(state.longrun.timer); state.longrun.timer = null; }
      if (!state.active) return;
      var wait = Math.max(1000, Number(delay) || 4000);
      state.longrun.timer = window.setTimeout(function () {
        state.longrun.timer = null;
        if (!state.active) return;
        if (document.hidden) { scheduleLongrunPoll(5000); return; }
        loadLongrun({ background: true });
      }, wait);
    }
    async function refreshLongrunSessionEvents() {
      // 长任务在等待/唤醒/完成时也会追加会话事件；轻量拉取一次增量，不重排整页、不打断抽屉展开与草稿。
      if (!state.active || state.running) return;
      var id = state.active.id;
      var gen = state.openSeq;
      try {
        var data = await A.get("/api/sessions?id=" + encodeURIComponent(id) + "&after=" + state.lastSeq);
        if (gen !== state.openSeq || !state.active || state.active.id !== id) return;
        var added = appendEvents(data.events);
        if (data.session && data.session.status === "running") {
          applySnapshot(data, added > 0);
          setBusy(true);
          schedulePoll(220);
          return;
        }
        if (added > 0) {
          collectOpenTools();
          applySnapshot(data, true);
        }
      } catch (err) { /* event sync is best-effort; longrun polling continues */ }
    }
    async function loadLongrun(opts) {
      opts = opts || {};
      if (!state.active || !state.active.id) return null;
      var id = state.active.id;
      var gen = state.openSeq;
      var req = ++state.longrun.reqSeq;
      var hadData = !!state.longrun.data;
      state.longrun.loading = true;
      if (!hadData) { updateLongrunChip(); if (state.longrun.open) renderLongrunBody(true); }
      try {
        var data = await A.get("/api/longrun?session_id=" + encodeURIComponent(id));
        if (state.openSeq !== gen || !state.active || state.active.id !== id || req !== state.longrun.reqSeq) return null;
        state.longrun.loading = false;
        state.longrun.error = "";
        state.longrun.actionError = "";
        state.longrun.data = normalizeLongrunPayload(data, id);
        state.longrun.fetchedAt = Date.now();
        state.longrun.renderedSig = "";
        var maxEv = longrunEventsMaxSeq(state.events);
        if (maxEv > (state.longrun.eventsSeq || 0)) state.longrun.eventsSeq = maxEv;
        updateLongrunChip();
        updateLongrunHead();
        if (state.longrun.open) {
          if (isLongrunEditing() && !opts.forceRender) state.longrun.pendingRender = true;
          else renderLongrunBody(!!opts.forceRender);
        }
        scheduleLongrunPoll(longrunPollDelay(state.longrun.data));
        if (!opts.initial && !state.running) refreshLongrunSessionEvents();
        return state.longrun.data;
      } catch (err) {
        if (state.openSeq !== gen || !state.active || state.active.id !== id || req !== state.longrun.reqSeq) return null;
        state.longrun.loading = false;
        state.longrun.error = (err && err.message) ? err.message : String(err || "读取长任务失败");
        updateLongrunChip();
        updateLongrunHead();
        if (state.longrun.open) renderLongrunBody(true);
        scheduleLongrunPoll(8000);
        return null;
      }
    }
    function updateLongrunHead() {
      if (!els.longrunHeadSub) return;
      if (!state.active) { els.longrunHeadSub.textContent = "等待 / 唤醒 / 检查点 / 预算"; return; }
      if (state.longrun.error && !state.longrun.data) { els.longrunHeadSub.textContent = "读取失败"; return; }
      var data = state.longrun.data;
      if (!data) { els.longrunHeadSub.textContent = state.longrun.loading ? "正在加载…" : "等待 / 唤醒 / 检查点 / 预算"; return; }
      if (!data.task) { els.longrunHeadSub.textContent = "当前会话暂无长任务"; return; }
      var meta = longrunStatusMeta(data.task.status);
      els.longrunHeadSub.textContent = meta.label + (data.task.objective ? " · " + longrunClip(data.task.objective, 38) : "");
    }
    function updateLongrunChip() {
      var chip = els.longrunChip;
      if (!chip) return;
      if (!state.active) { chip.hidden = true; return; }
      var data = state.longrun.data;
      var loading = !!state.longrun.loading;
      var err = state.longrun.error || "";
      chip.hidden = false;
      var sum;
      if (!data && loading) sum = { hasTask: false, statusKey: "", status: "加载中…", tone: "loading", detail: "读取长任务…", waitingCount: 0, checkpoints: 0, nextWakeAt: 0, budgetText: "", tip: "正在读取长任务状态…" };
      else if (!data && err) sum = { hasTask: false, statusKey: "", status: "不可用", tone: "error", detail: "点击查看错误", waitingCount: 0, checkpoints: 0, nextWakeAt: 0, budgetText: "", tip: "读取长任务失败：" + err };
      else sum = longrunSummary(data || {}, longrunNow());
      chip.className = "chat-count-chip longrun-chip" + (sum.tone ? " is-" + sum.tone : "");
      chip.setAttribute("data-h2a-longrun-state", sum.tone || "idle");
      chip.setAttribute("data-h2a-longrun-task-status", sum.statusKey || "");
      chip.setAttribute("data-h2a-longrun-has-task", sum.hasTask ? "1" : "0");
      chip.setAttribute("data-h2a-longrun-waits", String(sum.waitingCount || 0));
      chip.setAttribute("data-h2a-longrun-checkpoints", String(sum.checkpoints || 0));
      chip.setAttribute("data-h2a-longrun-next-wake", sum.nextWakeAt ? String(Math.round(sum.nextWakeAt)) : "");
      chip.setAttribute("data-h2a-longrun-budget", sum.budgetText || "");
      chip.setAttribute("data-h2a-longrun-loading", loading ? "1" : "0");
      chip.setAttribute("aria-expanded", state.longrun.open ? "true" : "false");
      if (els.longrunLabel) els.longrunLabel.textContent = "长任务";
      if (els.longrunStatus) { els.longrunStatus.hidden = !sum.status; els.longrunStatus.textContent = sum.status || ""; }
      if (els.longrunDetail) { els.longrunDetail.hidden = !sum.detail; els.longrunDetail.textContent = sum.detail || ""; }
      applyTip(chip, "长任务 · " + (sum.status || "空闲"), sum.tip || sum.detail || "当前会话暂无长任务；点击查看说明", sum.hasTask ? "来自 /api/longrun；点击打开面板" : "长任务由智能体通过 h2longrun 创建");
    }
    function isLongrunEditing() {
      var ae = document.activeElement;
      if (!ae || !els.longrunBody || !els.longrunBody.contains(ae)) return false;
      var tag = String(ae.tagName || "").toUpperCase();
      return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    }
    function openLongrunDrawer() {
      if (!els.longrunPanel || !state.active) return;
      closePopovers();
      setTeam(false);
      closeStatDialog();
      closeTurnUsage();
      state.longrun.open = true;
      els.longrunPanel.hidden = false;
      if (els.longrunScrim) els.longrunScrim.hidden = false;
      if (els.longrunChip) els.longrunChip.setAttribute("aria-expanded", "true");
      updateLongrunHead();
      if (state.longrun.data) renderLongrunBody(true);
      else renderLongrunBody(true);
      if (!state.longrun.data || Date.now() - (state.longrun.fetchedAt || 0) > 1800) loadLongrun({ forceRender: true, background: true });
    }
    function closeLongrunDrawer() {
      if (!els.longrunPanel) return;
      state.longrun.open = false;
      els.longrunPanel.hidden = true;
      if (els.longrunScrim) els.longrunScrim.hidden = true;
      if (els.longrunChip) els.longrunChip.setAttribute("aria-expanded", "false");
      state.longrun.pendingRender = false;
    }
    function toggleLongrunDrawer() {
      if (state.longrun.open) closeLongrunDrawer();
      else openLongrunDrawer();
    }
    function lrTag(text, cls) { return A.el("span", "lr-tag" + (cls ? " " + cls : ""), text); }
    function lrBtn(text, attrs, variant, iconName) {
      var b = A.el("button", "lr-btn" + (variant ? " is-" + variant : ""));
      b.type = "button";
      if (iconName) b.appendChild(A.icon(iconName, ""));
      b.appendChild(A.el("span", "", text));
      if (attrs) Object.keys(attrs).forEach(function (k) { if (attrs[k] !== undefined && attrs[k] !== null) b.setAttribute(k, String(attrs[k])); });
      if (state.longrun.busy) b.disabled = true;
      return b;
    }
    function lrInput(name, type, value, attrs) {
      var i = document.createElement("input");
      i.className = "lr-input";
      i.type = type || "text";
      i.name = name;
      if (value !== undefined && value !== null) i.value = String(value);
      if (attrs) Object.keys(attrs).forEach(function (k) { i.setAttribute(k, String(attrs[k])); });
      if (state.longrun.busy) i.disabled = true;
      return i;
    }
    function lrTextarea(name, value, placeholder, rows) {
      var t = document.createElement("textarea");
      t.className = "lr-textarea";
      t.name = name;
      t.rows = rows || 3;
      t.placeholder = placeholder || "";
      if (value !== undefined && value !== null) t.value = String(value);
      if (state.longrun.busy) t.disabled = true;
      return t;
    }
    function lrField(label, control, hint) {
      var f = A.el("label", "lr-field");
      f.appendChild(A.el("span", "lr-field-label", label));
      f.appendChild(control);
      if (hint) f.appendChild(A.el("span", "lr-field-hint", hint));
      return f;
    }
    function lrCard(title, iconName, subText) {
      var card = A.el("section", "lr-card");
      var head = A.el("div", "lr-card-head");
      if (title) {
        var t = A.el("span", "lr-card-title");
        if (iconName) t.appendChild(A.icon(iconName, ""));
        t.appendChild(A.el("span", "", title));
        head.appendChild(t);
      }
      var sub = null;
      if (subText) { sub = A.el("span", "lr-card-sub", subText); head.appendChild(sub); }
      if (title || subText) card.appendChild(head);
      var body = A.el("div", "lr-card-body");
      card.appendChild(body);
      return { card: card, head: head, body: body, sub: sub };
    }
    function lrBanner(tone, title, desc, iconName) {
      var b = A.el("div", "lr-banner" + (tone ? " is-" + tone : ""));
      b.appendChild(A.icon(iconName || "info", ""));
      var copy = A.el("div", "lr-banner-copy");
      copy.appendChild(A.el("div", "lr-banner-title", title));
      if (desc) copy.appendChild(A.el("div", "lr-banner-desc", desc));
      b.appendChild(copy);
      return b;
    }
    function lrKvRow(k, v) {
      var row = A.el("div", "lr-kv-row");
      row.appendChild(A.el("span", "lr-kv-k", k));
      row.appendChild(A.el("span", "lr-kv-v", v));
      return row;
    }
    function lrMetric(label, value, sub, tone) {
      var m = A.el("div", "lr-metric" + (tone ? " is-" + tone : ""));
      m.appendChild(A.el("div", "lr-metric-label", label));
      m.appendChild(A.el("div", "lr-metric-value", value));
      if (sub) m.appendChild(A.el("div", "lr-metric-sub", sub));
      return m;
    }
    function longrunDefaultExtend(task, data) {
      var v = Number(task && task.extend_seconds) || Number(data && data.config && data.config.extend_seconds) || 600;
      return v > 0 ? Math.round(v) : 600;
    }
    function longrunExtendRemaining(task) {
      var max = Number(task && task.max_extend_seconds);
      if (!(max > 0)) return null;
      return Math.max(0, max - (Number(task && task.extended_seconds) || 0));
    }
    function longrunAppendConfigGrid(parent, config) {
      var items = [
        ["最长等待", config.max_wait_seconds ? longrunFmtDur(config.max_wait_seconds) : "—"],
        ["默认加时", config.extend_seconds ? longrunFmtDur(config.extend_seconds) : "—"],
        ["最大加时", config.max_extend_seconds !== undefined ? longrunFmtDur(config.max_extend_seconds) : "—"],
        ["最大唤醒", config.max_wakes !== undefined ? String(config.max_wakes) : "—"],
        ["无进展阈值", config.no_progress_limit !== undefined ? String(config.no_progress_limit) : "—"],
        ["看门狗上限", config.watchdog_max !== undefined ? String(config.watchdog_max) : "—"]
      ];
      var grid = A.el("div", "lr-config-grid");
      items.forEach(function (it) {
        var cell = A.el("div", "lr-config-item");
        cell.appendChild(A.el("div", "lr-config-k", it[0]));
        cell.appendChild(A.el("div", "lr-config-v", it[1]));
        grid.appendChild(cell);
      });
      parent.appendChild(grid);
    }
    function longrunAppendEmpty(parent, data) {
      var box = A.el("div", "lr-empty");
      var ico = A.el("span", "lr-empty-ico");
      ico.appendChild(A.icon("clock", ""));
      box.appendChild(ico);
      box.appendChild(A.el("div", "lr-empty-title", "当前会话没有长任务"));
      box.appendChild(A.el("div", "lr-empty-desc", "长任务用于跨轮次、跨重启的等待、检查点与预算控制：等待后台任务、子代理、文件变化、外部事件或人工确认，条件满足后自动唤醒，不必空跑轮询。"));
      var list = A.el("ul", "lr-empty-list");
      [
        "智能体在需要长时间等待时会通过 bin/h2longrun wait 登记等待（--seconds/--job/--subagent/--file/--event/--confirm），然后结束本轮；条件满足或超时后自动唤醒。",
        "里程碑处保存检查点：bin/h2longrun checkpoint --name … --text …，唤醒后据此恢复上下文。",
        "本面板支持：唤醒现在、取消等待、确认/批准、暂停/恢复、加时、预算设置、检查点增删、完成/取消。",
        "对话中会出现 longrun.* 系统提示；等待/待确认状态每 4 秒自动刷新（刷新不打断输入与展开）。"
      ].forEach(function (line) { list.appendChild(A.el("li", "", line)); });
      box.appendChild(list);
      if (data && data.config && Object.keys(data.config).length) {
        box.appendChild(A.el("div", "lr-section-label", "长任务运行时默认配置"));
        longrunAppendConfigGrid(box, data.config);
      }
      box.appendChild(A.el("div", "lr-note", "无需手动创建：直接在输入框说明需要长期等待/定时/确认，智能体会按协议登记；也可运行 bin/h2longrun status 查看当前状态。"));
      parent.appendChild(box);
    }
    function longrunAppendApproveForm(parent, data, task) {
      var def = longrunDefaultExtend(task, data);
      var remain = longrunExtendRemaining(task);
      var form = A.el("form", "lr-form");
      form.setAttribute("data-lr-form", "approve");
      var row = A.el("div", "lr-form-row");
      row.appendChild(lrField("本次批准加时（秒）", lrInput("seconds", "number", def, { min: "1", step: "1", "aria-label": "批准加时秒数" })));
      row.appendChild(lrField("当前加时额度", lrInput("max_hint", "text", remain === null ? "未设上限" : "剩余 " + longrunFmtDur(remain), { readonly: "readonly", tabindex: "-1" })));
      form.appendChild(row);
      var approvalHint = "批准后会增加时间预算并恢复长任务；可在下方“预算与设置”中调整 max_extend_seconds 或延长更多。";
      if (/token/i.test(String(task.approval_reason || ""))) approvalHint += " 当前待确认原因包含 Token 预算：批准加时不会提高 token_limit，请在“预算与设置”中提高 token_limit 后保存。";
      if (/唤醒次数/.test(String(task.approval_reason || ""))) approvalHint += " 当前待确认原因包含唤醒次数上限：可在“预算与设置”中提高 max_wakes 后保存。";
      form.appendChild(A.el("div", "lr-field-hint", approvalHint));
      var actions = A.el("div", "lr-actions");
      var btn = lrBtn("批准并继续", null, "primary", "shield-check");
      btn.type = "submit";
      btn.setAttribute("data-lr-submit", "approve");
      actions.appendChild(btn);
      form.appendChild(actions);
      parent.appendChild(form);
    }
    function longrunAppendTaskCard(parent, data, task, now) {
      var meta = longrunStatusMeta(task.status);
      var card = A.el("section", "lr-card");
      var head = A.el("div", "lr-card-head");
      var tags = A.el("div", "lr-tags");
      var tagCls = meta.tone === "active" || meta.tone === "done" ? "is-ok" : meta.tone === "approval" ? "is-approval" : meta.tone === "stalled" ? "is-stalled" : meta.tone === "waiting" ? "is-waiting" : "";
      tags.appendChild(lrTag(meta.label, tagCls));
      tags.appendChild(lrTag(String(task.mode || "normal") === "automation" ? "自动化" : "普通会话", "is-kind"));
      if (task.budget_enabled || longrunNum(task.token_limit) > 0) tags.appendChild(lrTag("预算", "is-kind"));
      if (longrunNum(task.wake_count) > 0) tags.appendChild(lrTag("已唤醒 " + longrunNum(task.wake_count), "is-kind"));
      head.appendChild(tags);
      card.appendChild(head);
      card.appendChild(A.el("div", "lr-objective", task.objective || "（未设置目标）"));
      var bits = [];
      if (task.started_at) bits.push("开始 " + longrunFmtFull(task.started_at));
      if (task.updated_at) bits.push("更新 " + longrunFmtFull(task.updated_at));
      if (task.started_at) bits.push("已持续 " + longrunFmtDur(now - longrunSeconds(task.started_at)));
      if (task.completed_at) bits.push("结束 " + longrunFmtFull(task.completed_at));
      if (bits.length) card.appendChild(A.el("div", "lr-meta-line", bits.join(" · ")));
      var actions = A.el("div", "lr-actions");
      var st = String(task.status || "").toLowerCase();
      if (st === "paused") {
        actions.appendChild(lrBtn("恢复", { "data-lr-action": "resume" }, "primary", "play"));
      } else if (st === "stalled") {
        actions.appendChild(lrBtn("恢复", { "data-lr-action": "resume" }, "primary", "play"));
        actions.appendChild(lrBtn("批准并继续", { "data-lr-action": "scroll-approve" }, "", "shield-check"));
      } else if (st === "needs_approval") {
        actions.appendChild(lrBtn("批准并继续", { "data-lr-action": "scroll-approve" }, "primary", "shield-check"));
      } else if (longrunLiveStatus(st)) {
        actions.appendChild(lrBtn("暂停", { "data-lr-action": "pause" }, "", "pause"));
      }
      if (longrunLiveStatus(st)) {
        actions.appendChild(lrBtn("完成", { "data-lr-action": "done" }, "", "check-circle"));
        actions.appendChild(lrBtn("取消长任务", { "data-lr-action": "cancel" }, "danger", "close"));
      }
      if (actions.childNodes.length) card.appendChild(actions);
      parent.appendChild(card);
    }
    function longrunAppendBanners(parent, data, task, now) {
      var st = String(task.status || "").toLowerCase();
      if (state.longrun.actionError) {
        var errBox = A.el("div", "lr-error");
        errBox.setAttribute("data-lr-action-error", "");
        errBox.textContent = state.longrun.actionError;
        parent.appendChild(errBox);
      }
      if (state.longrun.error) parent.appendChild(lrBanner("warning", "刷新长任务失败", "当前显示上次数据：" + state.longrun.error + "；后台会自动重试，也可点击右上角刷新。", "alert-circle"));
      if (st === "needs_approval") {
        var ban = lrBanner("warning", "长任务等待你的批准", task.approval_reason || task.pause_reason || "预算已到上限或需要人工确认后继续；批准会加时并恢复运行。", "shield-check");
        longrunAppendApproveForm(ban.querySelector(".lr-banner-copy"), data, task);
        parent.appendChild(ban);
      } else if (st === "stalled") {
        var limit = longrunNum(task.no_progress_limit) || 0;
        var desc = "连续无进展 " + longrunNum(task.no_progress) + (limit ? " / " + limit : "") + " 次" + (task.pause_reason ? "：" + task.pause_reason : "") + "。可恢复/批准继续、申请加时，或完成/取消任务。";
        var sban = lrBanner("warning", "长任务停滞", desc, "alert-circle");
        longrunAppendApproveForm(sban.querySelector(".lr-banner-copy"), data, task);
        parent.appendChild(sban);
      } else if (st === "paused") {
        parent.appendChild(lrBanner("warning", "长任务已暂停", task.pause_reason || "唤醒已暂停；点击“恢复”继续等待/运行。", "pause"));
      } else if (st === "completed") {
        var doneDesc = (task.metadata && task.metadata.summary) || task.summary || task.result || "长任务已完成；未完成的等待已取消。";
        parent.appendChild(lrBanner("success", "长任务已完成", doneDesc, "check-circle"));
      } else if (st === "cancelled") {
        parent.appendChild(lrBanner("", "长任务已取消", task.metadata && task.metadata.summary ? task.metadata.summary : "等待与唤醒已停止；如需继续可发起新的长任务。", "close"));
      } else if (st === "waiting") {
        var waiting = (data.waits || []).filter(function (w) { return w && w.status === "waiting"; });
        if (waiting.length) {
          var first = waiting[0];
          var fNext = longrunWaitNextAt(first);
          var leadTxt = fNext ? "下次唤醒 " + longrunFmtAbs(fNext, true) + (fNext > now ? "（约 " + longrunFmtDur(fNext - now) + "后）" : "（已到时间）") + " · " : "";
          var wdesc = leadTxt + longrunWaitCondition(first) + "；可在「等待条件」中唤醒现在、确认或取消。";
          parent.appendChild(lrBanner("", "长任务等待中", first.reason ? first.reason + " · " + wdesc : wdesc, "clock"));
        } else {
          parent.appendChild(lrBanner("", "长任务等待中", "等待条件满足或超时后自动唤醒。", "clock"));
        }
      }
    }
    function longrunWaitNode(wait, isHistory) {
      var row = A.el("div", "lr-wait" + (wait.status === "waiting" ? " is-active" : ""));
      row.setAttribute("data-wait-id", wait.id || "");
      row.setAttribute("data-wait-kind", wait.kind || "");
      row.setAttribute("data-wait-status", wait.status || "");
      var head = A.el("div", "lr-wait-head");
      var tags = A.el("div", "lr-tags");
      tags.appendChild(lrTag(longrunWaitKindLabel(wait.kind), "is-kind"));
      tags.appendChild(lrTag(longrunWaitStatusLabel(wait.status), longrunWaitStatusTone(wait.status)));
      if (wait.agent_id && wait.agent_id !== (state.active && state.active.id)) tags.appendChild(lrTag("子代理 " + longrunClip(wait.agent_id, 12), ""));
      head.appendChild(tags);
      row.appendChild(head);
      if (wait.reason) row.appendChild(A.el("div", "lr-wait-reason", wait.reason));
      row.appendChild(A.el("div", "lr-wait-cond", longrunWaitCondition(wait)));
      var metaBits = [];
      var nextAt = longrunWaitNextAt(wait);
      if (nextAt) metaBits.push("唤醒 " + longrunFmtAbs(nextAt, true));
      if (wait.timeout_at) metaBits.push("超时 " + longrunFmtAbs(wait.timeout_at, true));
      if (wait.created_at) metaBits.push("创建 " + longrunFmtAbs(wait.created_at));
      if (wait.woken_at) metaBits.push("已唤醒 " + longrunFmtAbs(wait.woken_at));
      if (wait.attempts) metaBits.push("尝试 " + longrunNum(wait.attempts) + " 次");
      if (metaBits.length) row.appendChild(A.el("div", "lr-wait-meta", metaBits.join(" · ")));
      if (wait.error) {
        var errEl = A.el("div", "lr-error", "错误：" + wait.error);
        row.appendChild(errEl);
      } else if (wait.result && Object.keys(wait.result).length) {
        row.appendChild(A.el("div", "lr-wait-meta", "结果：" + longrunClip(JSON.stringify(wait.result), 160)));
      }
      if (!isHistory && wait.status === "waiting") {
        var acts = A.el("div", "lr-wait-actions");
        if (wait.kind === "event") acts.appendChild(lrBtn("发送信号", { "data-lr-action": "signal", "data-wait-id": wait.id }, "", "send"));
        if (wait.kind === "confirm") acts.appendChild(lrBtn("确认继续", { "data-lr-action": "signal", "data-wait-id": wait.id }, "primary", "check-circle"));
        else acts.appendChild(lrBtn("唤醒现在", { "data-lr-action": "wake_now", "data-wait-id": wait.id }, "", "play"));
        acts.appendChild(lrBtn("取消等待", { "data-lr-action": "cancel_wait", "data-wait-id": wait.id }, "", "close"));
        row.appendChild(acts);
      }
      return row;
    }
    function longrunAppendWaits(parent, data) {
      var waits = data.waits || [];
      var active = waits.filter(function (w) { return w.status === "waiting"; });
      var history = waits.filter(function (w) { return w.status !== "waiting"; });
      var c = lrCard("等待条件", "clock", active.length ? active.length + " 个等待中 · 共 " + waits.length + " 条" : (waits.length ? "无等待中 · 历史 " + history.length : "暂无"));
      if (!waits.length) {
        c.body.appendChild(A.el("div", "lr-note", "当前没有登记等待条件。智能体可通过 bin/h2longrun wait 等待时间、后台任务、子代理、文件、外部事件或人工确认。"));
      } else {
        if (active.length) {
          var wrap = A.el("div", "lr-waits");
          active.forEach(function (w) { wrap.appendChild(longrunWaitNode(w, false)); });
          c.body.appendChild(wrap);
        } else {
          c.body.appendChild(A.el("div", "lr-note", "没有进行中的等待条件。"));
        }
        if (history.length) {
          var hist = document.createElement("details");
          hist.className = "lr-cp lr-waits-history";
          hist.setAttribute("data-key", "waits-history");
          if (state.longrun.openHistory) hist.open = true;
          var hsum = document.createElement("summary");
          hsum.appendChild(A.icon("clock", ""));
          hsum.appendChild(A.el("span", "lr-cp-name", "历史等待（" + history.length + "）"));
          hsum.appendChild(A.el("span", "lr-cp-meta", "最近 " + longrunClip(history[0].status || "", 18)));
          hist.appendChild(hsum);
          var hbody = A.el("div", "lr-cp-body");
          var hwrap = A.el("div", "lr-waits");
          history.forEach(function (w) { hwrap.appendChild(longrunWaitNode(w, true)); });
          hbody.appendChild(hwrap);
          hist.appendChild(hbody);
          c.body.appendChild(hist);
        }
      }
      parent.appendChild(c.card);
    }
    function longrunAppendGoalTodo(parent, data) {
      var goal = data.goal;
      var todos = data.todo || [];
      if (!goal && !todos.length) {
        var c0 = lrCard("目标 / TODO", "flag", "暂无");
        c0.body.appendChild(A.el("div", "lr-note", "当前会话未设置目标或 TODO。目标由 goal 工具/事件产生，TODO 由 todo 写入事件产生，与长任务一起帮助跨轮次恢复上下文。"));
        parent.appendChild(c0.card);
        return;
      }
      var c = lrCard("目标 / TODO", "flag", (goal ? "有目标" : "") + (goal && todos.length ? " · " : "") + (todos.length ? todos.filter(function (t) { return t.status === "completed"; }).length + "/" + todos.length + " 完成" : ""));
      if (goal) {
        var gb = A.el("div", "lr-goal-block");
        gb.appendChild(A.el("div", "lr-goal-label", "目标"));
        var gtext = goal.objective || goal.title || goal.text || goal.name || goal.description;
        if (!gtext) gtext = longrunClip(JSON.stringify(goal), 500);
        if (goal.blockedMessage || goal.blockedCode) gtext += "\n（" + (goal.blockedCode ? goal.blockedCode + ": " : "") + (goal.blockedMessage || "") + "）";
        gb.appendChild(A.el("div", "lr-goal-text", gtext));
        var gm = A.el("div", "lr-goal-meta");
        var phaseMap = { active: "进行中", paused: "已暂停", blocked: "受阻", complete: "已完成", completed: "已完成" };
        var ph = String(goal.phase || goal.status || "").toLowerCase();
        if (ph) gm.appendChild(lrTag(phaseMap[ph] || ph, ph === "complete" || ph === "completed" ? "is-ok" : (ph === "active" ? "is-kind" : "is-waiting")));
        var rounds = goal.roundsStarted !== undefined ? goal.roundsStarted : (goal.rounds_started !== undefined ? goal.rounds_started : null);
        var maxRounds = goal.maxGoalRounds !== undefined ? goal.maxGoalRounds : goal.max_goal_rounds;
        if (rounds !== null) gm.appendChild(lrTag("轮次 " + rounds + (maxRounds ? "/" + maxRounds : ""), "is-kind"));
        if (gm.childNodes.length) gb.appendChild(gm);
        c.body.appendChild(gb);
      }
      if (todos.length) {
        var blk = A.el("div", "lr-goal-block");
        blk.appendChild(A.el("div", "lr-goal-label", "TODO"));
        var ul = A.el("ul", "lr-checks");
        todos.forEach(function (item) {
          var st = String(item.status || "pending").toLowerCase();
          var stCls = st === "completed" ? "is-completed" : st === "in_progress" ? "is-in-progress" : "is-pending";
          var li = A.el("li", "lr-check " + stCls);
          var glyph = A.el("span", "lr-check-glyph");
          if (st === "completed") glyph.appendChild(A.icon("check", ""));
          li.appendChild(glyph);
          li.appendChild(A.el("span", "lr-check-text", item.content + (item.activeForm && st === "in_progress" ? " · " + item.activeForm : "")));
          ul.appendChild(li);
        });
        blk.appendChild(ul);
        c.body.appendChild(blk);
      }
      parent.appendChild(c.card);
    }
    function longrunAppendCheckpoints(parent, data) {
      var cps = data.checkpoints || [];
      var c = lrCard("检查点", "save", cps.length ? cps.length + " 个 · 用于唤醒恢复" : "暂无");
      if (!cps.length) {
        c.body.appendChild(A.el("div", "lr-note", "尚无检查点。建议在每个里程碑记录“已完成 / 下一步 / 阻塞”，等待前至少写一条，唤醒后据此继续。"));
      } else {
        var list = A.el("div", "lr-cps");
        cps.forEach(function (cp) {
          var d = document.createElement("details");
          d.className = "lr-cp";
          d.setAttribute("data-cp-id", cp.id);
          if (state.longrun.openCps[cp.id]) d.open = true;
          var s = document.createElement("summary");
          s.appendChild(A.icon("flag", ""));
          s.appendChild(A.el("span", "lr-cp-name", cp.name || "未命名检查点"));
          s.appendChild(A.el("span", "lr-cp-meta", longrunFmtAbs(cp.updated_at || cp.created_at)));
          d.appendChild(s);
          var body = A.el("div", "lr-cp-body");
          body.appendChild(A.el("pre", "lr-cp-content", cp.content || "（无正文）"));
          var acts = A.el("div", "lr-cp-actions");
          acts.appendChild(lrBtn("删除检查点", { "data-lr-action": "delete_checkpoint", "data-cp-id": cp.id, "data-cp-name": cp.name || cp.id }, "danger", "close"));
          acts.appendChild(A.el("span", "lr-field-hint", "创建 " + longrunFmtFull(cp.created_at) + (cp.updated_at && cp.updated_at !== cp.created_at ? " · 更新 " + longrunFmtFull(cp.updated_at) : "")));
          body.appendChild(acts);
          d.appendChild(body);
          list.appendChild(d);
        });
        c.body.appendChild(list);
      }
      var form = A.el("form", "lr-form");
      form.setAttribute("data-lr-form", "checkpoint");
      form.appendChild(lrField("检查点名称（可留空）", lrInput("name", "text", "", { placeholder: "如：step7 渲染完成", maxlength: "200" })));
      form.appendChild(lrField("检查点内容（必填：已完成 / 下一步 / 阻塞）", lrTextarea("text", "", "例如：已完成 X；下一步 Y；阻塞 Z…", 3)));
      var fActs = A.el("div", "lr-actions");
      var addBtn = lrBtn("保存检查点", null, "primary", "save");
      addBtn.type = "submit";
      addBtn.setAttribute("data-lr-submit", "checkpoint");
      fActs.appendChild(addBtn);
      fActs.appendChild(A.el("span", "lr-field-hint", "仅保存在当前会话；等待前建议先写检查点。"));
      form.appendChild(fActs);
      c.body.appendChild(form);
      parent.appendChild(c.card);
    }
    function longrunAppendBudget(parent, data, task, now) {
      var config = data.config || {};
      var st = String(task.status || "").toLowerCase();
      var live = longrunLiveStatus(st);
      var deadline = longrunSeconds(task.deadline_at);
      var rem = deadline ? deadline - now : 0;
      var used = longrunNum(task.tokens_used);
      var limit = longrunNum(task.token_limit);
      var maxExt = longrunNum(task.max_extend_seconds);
      var extUsed = longrunNum(task.extended_seconds);
      var remainExt = longrunExtendRemaining(task);
      var c = lrCard("预算与设置", "gauge", task.budget_enabled || deadline || limit > 0 ? "已启用" : "未启用时间/Token 预算");
      var grid = A.el("div", "lr-metrics");
      if (deadline) {
        var tTone = rem <= 0 ? "danger" : rem < 120 ? "warn" : "";
        grid.appendChild(lrMetric("时间预算", rem > 0 ? "剩 " + longrunFmtDur(rem) : "已到期", "截止 " + longrunFmtFull(deadline), tTone));
      } else {
        grid.appendChild(lrMetric("时间预算", "未启用", "base_seconds=" + longrunNum(task.base_seconds) + " · 不设截止", ""));
      }
      grid.appendChild(lrMetric("加时额度", extUsed + " / " + (maxExt > 0 ? longrunFmtDur(maxExt) : "不限"), remainExt === null ? "未设上限" : "剩余 " + longrunFmtDur(remainExt) + " · 默认 +" + longrunFmtDur(longrunDefaultExtend(task, data)), remainExt === 0 ? "warn" : ""));
      if (limit > 0) {
        var pct = Math.round(used / limit * 100);
        grid.appendChild(lrMetric("Token", compactNum(used) + " / " + compactNum(limit), "已用 " + pct + "% · 剩 " + compactNum(Math.max(0, limit - used)), used >= limit ? "danger" : (pct >= 80 ? "warn" : "")));
      } else {
        grid.appendChild(lrMetric("Token", "未限额", "已用 " + compactNum(used) + " tok", ""));
      }
      grid.appendChild(lrMetric("唤醒次数", longrunNum(task.wake_count) + " / " + (longrunNum(task.max_wakes) || "不限"), "上次唤醒 " + (task.last_wake_at ? longrunFmtFull(task.last_wake_at) : "—"), ""));
      grid.appendChild(lrMetric("无进展", longrunNum(task.no_progress) + " / " + (longrunNum(task.no_progress_limit) || "∞"), "连续无进展计数 · 达阈值转停滞", longrunNum(task.no_progress_limit) && longrunNum(task.no_progress) >= longrunNum(task.no_progress_limit) ? "warn" : ""));
      grid.appendChild(lrMetric("看门狗", longrunNum(task.watchdog_count) + " / " + (longrunNum(task.watchdog_max) || "—"), "后台工作续跑次数", ""));
      c.body.appendChild(grid);
      if (limit > 0) {
        var bar = A.el("div", "lr-bar");
        var fill = A.el("div", "lr-bar-fill" + (used >= limit ? " is-danger" : (used / limit >= 0.8 ? " is-warn" : "")));
        fill.style.width = Math.max(0, Math.min(100, Math.round(used / limit * 100))) + "%";
        bar.appendChild(fill);
        c.body.appendChild(bar);
      }
      if (live) {
        var extForm = A.el("form", "lr-form");
        extForm.setAttribute("data-lr-form", "extend");
        var extRow = A.el("div", "lr-form-row");
        extRow.appendChild(lrField("申请加时（秒）", lrInput("seconds", "number", longrunDefaultExtend(task, data), { min: "1", step: "1", "aria-label": "加时秒数" })));
        extRow.appendChild(lrField("原因（可选）", lrInput("reason", "text", "", { placeholder: "如：正在渲染视频", maxlength: "300" })));
        extForm.appendChild(extRow);
        var extHint = remainExt === null ? "未设置最大加时上限；加时后截止时间顺延。" : "最多还可加时 " + longrunFmtDur(remainExt) + "；默认加时 " + longrunFmtDur(longrunDefaultExtend(task, data)) + "。";
        var extActs = A.el("div", "lr-actions");
        var extBtn = lrBtn("申请加时", null, "", "clock");
        extBtn.type = "submit";
        extBtn.setAttribute("data-lr-submit", "extend");
        if (remainExt === 0) extBtn.disabled = true;
        extActs.appendChild(extBtn);
        extActs.appendChild(A.el("span", "lr-field-hint", extHint));
        extForm.appendChild(extActs);
        c.body.appendChild(extForm);
      }
      var canSetBudget = ["active", "waiting", "needs_approval", "stalled"].indexOf(st) >= 0;
      if (!canSetBudget) {
        c.body.appendChild(A.el("div", "lr-note", "当前状态（" + longrunStatusMeta(st).label + "）不能修改预算" + (st === "paused" ? "；请先恢复长任务。" : "。")));
        parent.appendChild(c.card);
        return;
      }
      var bd = document.createElement("details");
      bd.className = "lr-cp";
      bd.setAttribute("data-key", "budget-settings");
      if (state.longrun.openCps["budget-settings"]) bd.open = true;
      var bs = document.createElement("summary");
      bs.appendChild(A.icon("sliders", ""));
      bs.appendChild(A.el("span", "lr-cp-name", "预算设置（时间 / Token / 最大加时）"));
      bs.appendChild(A.el("span", "lr-cp-meta", "谨慎修改"));
      bd.appendChild(bs);
      var bbody = A.el("div", "lr-cp-body");
      var bform = A.el("form", "lr-form");
      bform.setAttribute("data-lr-form", "budget");
      var brow = A.el("div", "lr-form-row");
      brow.appendChild(lrField("base_seconds", lrInput("base_seconds", "number", longrunNum(task.base_seconds), { min: "0", step: "1" }), "0=不启用时间预算"));
      brow.appendChild(lrField("token_limit", lrInput("token_limit", "number", limit, { min: "0", step: "1" }), "0=不限 Token"));
      brow.appendChild(lrField("max_extend_seconds", lrInput("max_extend_seconds", "number", maxExt, { min: "0", step: "1" }), "最大累计加时"));
      brow.appendChild(lrField("max_wakes", lrInput("max_wakes", "number", longrunNum(task.max_wakes), { min: "1", step: "1" }), "最大唤醒次数"));
      bform.appendChild(brow);
      var bActs = A.el("div", "lr-actions");
      var bBtn = lrBtn("保存预算", null, "", "save");
      bBtn.type = "submit";
      bBtn.setAttribute("data-lr-submit", "budget");
      bActs.appendChild(bBtn);
      var cfgHint = "只提交发生变化的字段。修改 base_seconds 会按当前时刻重算截止时间并清零已加时；base_seconds=0 关闭时间预算；token_limit=0 不限 Token。默认：最长等待 " + (config.max_wait_seconds ? longrunFmtDur(config.max_wait_seconds) : "—") + " · 默认加时 " + (config.extend_seconds ? longrunFmtDur(config.extend_seconds) : "—") + " · 最大加时 " + (config.max_extend_seconds !== undefined ? longrunFmtDur(config.max_extend_seconds) : "—") + "。";
      bActs.appendChild(A.el("span", "lr-field-hint", cfgHint));
      bform.appendChild(bActs);
      bbody.appendChild(bform);
      bd.appendChild(bbody);
      c.body.appendChild(bd);
      parent.appendChild(c.card);
    }
    function renderLongrunBody(force) {
      var body = els.longrunBody;
      if (!body) return;
      updateLongrunHead();
      var data = state.longrun.data;
      var editing = isLongrunEditing();
      if (!force && editing) { state.longrun.pendingRender = true; return; }
      var sigData = data ? { task: data.task, waits: data.waits, checkpoints: data.checkpoints, goal: data.goal, todo: data.todo, config: data.config } : null;
      var sig = JSON.stringify({ d: sigData, busy: state.longrun.busy, err: state.longrun.error, loading: state.longrun.loading });
      if (!force && state.longrun.renderedSig === sig && body.childNodes.length) { state.longrun.pendingRender = false; return; }
      state.longrun.renderedSig = sig;
      state.longrun.pendingRender = false;
      var scrollTop = body.scrollTop || 0;
      A.clear(body);
      if (!data && state.longrun.loading) {
        body.appendChild(A.el("div", "lr-loading", "正在加载长任务状态…"));
        body.scrollTop = scrollTop;
        return;
      }
      if (!data && state.longrun.error) {
        var e = A.el("div", "lr-error", "读取长任务失败：" + state.longrun.error);
        body.appendChild(e);
        var acts0 = A.el("div", "lr-actions");
        acts0.appendChild(lrBtn("重试", { "data-lr-action": "retry" }, "", "refresh"));
        body.appendChild(acts0);
        body.scrollTop = scrollTop;
        return;
      }
      data = data || normalizeLongrunPayload({}, state.active && state.active.id);
      if (!data.task) {
        longrunAppendEmpty(body, data);
        if (data.goal || (data.todo && data.todo.length)) longrunAppendGoalTodo(body, data);
        body.scrollTop = scrollTop;
        return;
      }
      var task = data.task;
      var now = longrunNow();
      longrunAppendBanners(body, data, task, now);
      longrunAppendTaskCard(body, data, task, now);
      longrunAppendWaits(body, data);
      longrunAppendGoalTodo(body, data);
      longrunAppendCheckpoints(body, data);
      longrunAppendBudget(body, data, task, now);
      body.scrollTop = scrollTop;
    }
    function setLongrunControlsDisabled(disabled) {
      if (!els.longrunBody) return;
      A.qsa("button,input,textarea,select", els.longrunBody).forEach(function (node) { if (node) node.disabled = !!disabled; });
      if (els.longrunPanel) els.longrunPanel.classList.toggle("is-busy", !!disabled);
    }
    function longrunAction(action, payload, opts) {
      opts = opts || {};
      if (!state.active || !state.active.id || state.longrun.busy) return Promise.resolve();
      if (opts.confirm && !window.confirm(opts.confirmText || "确认执行该操作？")) return Promise.resolve();
      var id = state.active.id;
      var gen = state.openSeq;
      state.longrun.busy = true;
      state.longrun.actionError = "";
      setLongrunControlsDisabled(true);
      updateLongrunChip();
      var body = { action: action, session_id: id };
      Object.keys(payload || {}).forEach(function (k) { if (payload[k] !== undefined) body[k] = payload[k]; });
      return A.post("/api/longrun", body).then(function () {
        if (state.openSeq !== gen || !state.active || state.active.id !== id) return null;
        return loadLongrun({ forceRender: true, background: true }).then(function () {
          state.longrun.busy = false;
          if (state.openSeq !== gen || !state.active || state.active.id !== id) return;
          setLongrunControlsDisabled(false);
          updateLongrunChip();
          if (state.longrun.open) renderLongrunBody(true);
          A.toast(opts.toast || "操作已提交", "success");
        });
      }).catch(function (err) {
        if (state.openSeq !== gen || !state.active || state.active.id !== id) return;
        state.longrun.busy = false;
        var msg = "长任务操作失败：" + ((err && err.message) || err || "未知错误");
        state.longrun.actionError = msg;
        setLongrunControlsDisabled(false);
        updateLongrunChip();
        if (els.longrunBody) {
          var oldErr = els.longrunBody.querySelector("[data-lr-action-error]");
          if (oldErr && oldErr.parentNode) oldErr.parentNode.removeChild(oldErr);
          var box = A.el("div", "lr-error", msg);
          box.setAttribute("data-lr-action-error", "");
          els.longrunBody.insertBefore(box, els.longrunBody.firstChild);
        }
        A.toast(msg, "error");
      });
    }
    function handleLongrunBodyClick(event) {
      var target = event.target;
      var btn = target && target.closest ? target.closest("[data-lr-action]") : null;
      if (!btn || !els.longrunBody || !els.longrunBody.contains(btn)) return;
      event.preventDefault();
      if (btn.disabled || state.longrun.busy) return;
      var action = btn.getAttribute("data-lr-action") || "";
      var waitId = btn.getAttribute("data-wait-id") || "";
      var cpId = btn.getAttribute("data-cp-id") || "";
      var cpName = btn.getAttribute("data-cp-name") || cpId;
      if (action === "wake_now") longrunAction("wake_now", { wait_id: waitId }, { toast: "已唤醒等待" });
      else if (action === "cancel_wait") longrunAction("cancel_wait", { wait_id: waitId }, { toast: "已取消等待" });
      else if (action === "signal") longrunAction("signal", { wait_id: waitId }, { toast: "已发送信号" });
      else if (action === "pause") longrunAction("pause", {}, { toast: "长任务已暂停" });
      else if (action === "resume") longrunAction("resume", {}, { toast: "长任务已恢复" });
      else if (action === "done") longrunAction("done", {}, { confirm: true, confirmText: "标记长任务为已完成？未完成的等待会被取消。", toast: "长任务已完成" });
      else if (action === "cancel") longrunAction("cancel", {}, { confirm: true, confirmText: "取消长任务？等待与唤醒会停止，此操作不可撤销。", toast: "长任务已取消" });
      else if (action === "delete_checkpoint") longrunAction("delete_checkpoint", { checkpoint_id: cpId }, { confirm: true, confirmText: "删除检查点「" + cpName + "」？此操作不可撤销。", toast: "检查点已删除" });
      else if (action === "retry") loadLongrun({ forceRender: true, background: true });
      else if (action === "scroll-approve") {
        var form = els.longrunBody.querySelector('form[data-lr-form="approve"]');
        if (form && form.scrollIntoView) form.scrollIntoView({ block: "center" });
        var inp = form ? form.querySelector("input[name=seconds]") : null;
        if (inp) inp.focus();
      }
    }
    function handleLongrunBodySubmit(event) {
      var form = event.target;
      if (!form || !form.getAttribute || !form.getAttribute("data-lr-form")) return;
      if (!els.longrunBody || !els.longrunBody.contains(form)) return;
      event.preventDefault();
      if (state.longrun.busy) return;
      var kind = form.getAttribute("data-lr-form");
      function val(name) { var el = form.elements ? form.elements[name] : null; return el ? String(el.value || "").trim() : ""; }
      if (kind === "extend") {
        var seconds = Number(val("seconds"));
        if (!isFinite(seconds) || seconds <= 0) { A.toast("加时秒数必须大于 0", "error"); return; }
        var task = state.longrun.data && state.longrun.data.task;
        var remain = longrunExtendRemaining(task);
        if (remain !== null && seconds > remain + 0.001) { A.toast("加时超过当前剩余额度（最多 " + longrunFmtDur(remain) + "）", "error"); return; }
        longrunAction("extend", { seconds: seconds, reason: val("reason") }, { toast: "已申请加时 +" + longrunFmtDur(seconds) });
      } else if (kind === "approve") {
        var sec = Number(val("seconds"));
        if (!isFinite(sec) || sec <= 0) { A.toast("批准加时秒数必须大于 0", "error"); return; }
        longrunAction("approve", { seconds: sec }, { toast: "已批准并继续（加时 +" + longrunFmtDur(sec) + "）" });
      } else if (kind === "budget") {
        var base = Number(val("base_seconds"));
        var tok = Number(val("token_limit"));
        var mex = Number(val("max_extend_seconds"));
        var mw = Number(val("max_wakes"));
        if (!isFinite(base) || !isFinite(tok) || !isFinite(mex) || !isFinite(mw) || base < 0 || tok < 0 || mex < 0 || mw < 1) { A.toast("预算数值无效（base/token/max_extend 需 ≥0，max_wakes 需 ≥1）", "error"); return; }
        var bTask = (state.longrun.data && state.longrun.data.task) || {};
        var bPayload = {};
        if (Math.abs(base - longrunNum(bTask.base_seconds)) > 1e-6) bPayload.base_seconds = base;
        if (Math.round(tok) !== Math.round(longrunNum(bTask.token_limit))) bPayload.token_limit = Math.round(tok);
        if (Math.abs(mex - longrunNum(bTask.max_extend_seconds)) > 1e-6) bPayload.max_extend_seconds = mex;
        if (Math.round(mw) !== Math.round(longrunNum(bTask.max_wakes))) bPayload.max_wakes = Math.round(mw);
        if (!Object.keys(bPayload).length) { A.toast("预算未修改", "error"); return; }
        longrunAction("set_budget", bPayload, { toast: "预算已更新" });
      } else if (kind === "checkpoint") {
        var name = val("name");
        var text = val("text");
        if (!text) { A.toast("请填写检查点内容", "error"); return; }
        longrunAction("checkpoint", { name: name, text: text }, { toast: "检查点已保存" });
      }
    }
    function handleLongrunBodyToggle(event) {
      var d = event.target;
      if (!d || !d.classList || !d.classList.contains("lr-cp")) return;
      var key = d.getAttribute("data-key") || d.getAttribute("data-cp-id") || "";
      if (!key) return;
      if (key === "waits-history") state.longrun.openHistory = !!d.open;
      else state.longrun.openCps[key] = !!d.open;
    }

    function findCallArgs(callId, agentId) {
      for (var i = state.events.length - 1; i >= 0; i--) {
        var ev = state.events[i];
        var d = ev.data || {};
        if (ev.type === "tool.call" && d.callId === callId) return d;
        if (ev.type === "subagent.tool.call" && d.callId === callId && (!agentId || d.agentSessionId === agentId)) return d;
      }
      return null;
    }

    function approvalFriendlyText(ap) {
      var reason = String(ap.reason || "");
      var idx = reason.indexOf("requires approval:");
      if (idx >= 0) {
        var tail = reason.slice(idx + "requires approval:".length).trim();
        var head = reason.slice(0, idx);
        if (head.indexOf("core path write") >= 0) return "允许本次操作写入核心路径：" + tail;
        if (head.indexOf("core path delete") >= 0) return "允许本次操作删除核心路径：" + tail;
        if (head.indexOf("write") >= 0) return "允许本次操作写入：" + tail;
        if (head.indexOf("delete") >= 0) return "允许本次操作删除：" + tail;
        return "允许本次操作：" + tail;
      }
      if (reason.indexOf("unrecognized tool") >= 0) return "允许本次操作执行未识别的工具：" + String(ap.tool_name || "");
      if (reason.indexOf("plugin_manager") >= 0) return "允许本次操作管理插件：" + reason;
      if (reason.indexOf("plugin_market") >= 0) return "允许本次操作访问插件市场：" + reason;
      if (reason.indexOf("worktree") >= 0) return "允许本次操作变更会话工作区：" + reason;
      return reason || "允许本次操作执行？";
    }

    function renderApprovals() {
      syncPendingDock();
      if (!els.approvals) return;
      var apSig = (state.approvals || []).map(function (ap) { return String(ap.id || "") + ":" + String(ap.tool_name || "") + ":" + String(ap.scope || ""); }).join("|");
      if (apSig === state.approvalsSig) return;
      state.approvalsSig = apSig;
      A.clear(els.approvals);
      (state.approvals || []).forEach(function (ap) {
        var card = A.el("div", "approval-card");
        card.setAttribute("data-h2a-approval", String(ap.id || ""));
        var head = A.el("div", "approval-head");
        head.appendChild(A.el("span", "approval-dot"));
        head.appendChild(A.el("span", "approval-head-title", "等待审批"));
        var meta = (ap.tool_name || "操作") + (ap.agent_session_id ? " · 子代理" : "") + (ap.scope === "core" ? " · 核心保护" : "");
        head.appendChild(A.el("span", "approval-head-meta", meta));
        card.appendChild(head);
        card.appendChild(A.el("div", "approval-main", approvalFriendlyText(ap)));
        var call = findCallArgs(ap.call_id, ap.agent_session_id);
        if (ap.reason || call) {
          var details = document.createElement("details");
          details.className = "approval-tech";
          var summary = document.createElement("summary");
          summary.textContent = "查看审批原因与调用参数";
          details.appendChild(summary);
          if (ap.reason) details.appendChild(A.el("pre", "tool-pre", String(ap.reason)));
          if (call) details.appendChild(A.el("pre", "tool-pre", prettyArgs(call.arguments)));
          card.appendChild(details);
        }
        var actions = A.el("div", "approval-actions");
        function decisionButton(label, cls, iconName, decision, scope) {
          var btn = A.el("button", "btn btn-sm " + cls);
          btn.type = "button";
          btn.appendChild(A.icon(iconName, ""));
          btn.appendChild(A.el("span", "", label));
          btn.addEventListener("click", function () {
            btn.disabled = true;
            A.post("/api/approvals", { id: ap.id, decision: decision, scope: scope }).then(function () {
              return refreshActive(true);
            }).catch(function (error) { btn.disabled = false; fail(error); });
          });
          return btn;
        }
        actions.appendChild(decisionButton("拒绝", "btn-danger", "close", "reject", "once"));
        if (ap.scope === "core") actions.appendChild(decisionButton("本会话内允许", "btn-warn", "shield-check", "allow", "session"));
        actions.appendChild(decisionButton("允许一次", "btn-ok", "check", "allow", "once"));
        card.appendChild(actions);
        els.approvals.appendChild(card);
      });
    }

    function renderQueue() {
      if (!els.queue) return;
      var items = state.queue || [];
      A.clear(els.queue);
      els.queue.hidden = !items.length;
      if (!items.length) return;
      els.queue.appendChild(A.el("span", "queue-label", "排队中 " + items.length));
      items.forEach(function (item) {
        var row = A.el("div", "queue-item");
        row.appendChild(A.el("span", "queue-text", String(item.text || "").slice(0, 140) || "（文件）"));
        var up = A.el("button", "queue-steer");
        up.type = "button";
        up.title = "补充插队：不停止当前轮，把这条消息交给模型在下一步调整";
        up.appendChild(A.el("span", "", "↑"));
        up.appendChild(A.el("span", "", "插队"));
        up.addEventListener("click", function () { steerQueued(item.queue_id); });
        row.appendChild(up);
        var rm = A.el("button", "queue-remove");
        rm.type = "button";
        rm.title = "移出队列";
        rm.appendChild(A.icon("close", ""));
        rm.addEventListener("click", function () {
          if (!state.active) return;
          A.post("/api/sessions", { action: "queue_remove", id: state.active.id, queue_id: item.queue_id })
            .then(function () { return refreshActive(true); }).catch(fail);
        });
        row.appendChild(rm);
        els.queue.appendChild(row);
      });
    }

    async function steerQueued(queueId) {
      if (!state.active || !queueId) return;
      try {
        var res = await A.post("/api/sessions", { action: "queue_steer", id: state.active.id, queue_id: queueId });
        await refreshActive(true);
        if (res && res.steered) A.toast("已补充插队：当前轮继续，模型将在下一步结合新指令调整", "success");
        else if (res && res.fallback === "queue") A.toast("实时补充不可用，已移到队首，当前轮结束后处理", "success");
        else A.toast("已处理排队消息", "success");
      } catch (error) { fail(error); }
    }

    function syncPendingDock() {
      var dock = document.querySelector(".chat-dock");
      if (!dock) return;
      var pending = !!((state.approvals || []).length || (state.questions || []).length);
      dock.classList.toggle("has-pending", pending);
      if (pending) { closeStatDialog(); closeTurnUsage(); }
    }

    function questionKindLabel(q) {
      var options = q.options || q.choices || [];
      var multi = !!(q.multiSelect || q.multi_select || q.multiple || q.multi);
      if (!options.length) return "自定义输入";
      return multi ? "多选题" : "单选题";
    }

    function questionSummaryNode(ev, qRequests) {
      var d = ev.data || {};
      if (d.cancelled) return null;
      if (!Array.isArray(d.answers)) return null;
      var qs = qRequests[String(d.id || "")] || [];
      var byId = {};
      d.answers.forEach(function (ans) {
        if (ans && ans.id !== undefined) byId[String(ans.id)] = ans;
      });
      var wrap = A.el("div", "qa-summary-wrap");
      var card = A.el("div", "qa-summary-card");
      card.setAttribute("data-h2a-qa-summary", String(d.id || ""));
      if (qs.length) {
        qs.forEach(function (q, index) {
          var ans = byId[String(q.id || ("q" + index))] || {};
          var selected = Array.isArray(ans.selected) ? ans.selected : [];
          var custom = String(ans.custom || "").trim();
          var values = selected.slice();
          if (custom && values.indexOf(custom) < 0) values.push(custom);
          var item = A.el("div", "qa-summary-item");
          item.appendChild(A.el("div", "qa-summary-kind", questionKindLabel(q)));
          item.appendChild(A.el("div", "qa-summary-q", String(q.question || q.prompt || q.text || "问题")));
          item.appendChild(A.el("div", "qa-summary-a" + (values.length ? "" : " is-skipped"), values.length ? values.join("、") : "（已跳过）"));
          card.appendChild(item);
        });
      } else {
        card.appendChild(A.el("div", "qa-summary-item", "已提交 " + d.answers.length + " 个问题的回答"));
      }
      wrap.appendChild(card);
      return wrap;
    }

    function renderQuestions() {
      syncPendingDock();
      if (!els.questions) return;
      var qSig = (state.questions || []).map(function (pending) { return String(pending.id || "") + ":" + JSON.stringify(pending.payload || {}); }).join("|");
      if (qSig === state.questionsSig) return;
      state.questionsSig = qSig;
      A.clear(els.questions);
      (state.questions || []).forEach(function (pending) {
        var questions = (pending.payload && pending.payload.questions) || [];
        if (!questions.length) return;
        var answers = {};
        var step = 0;
        var collapsed = false;
        var busy = false;
        var card = A.el("div", "question-card q-modal");
        card.setAttribute("data-h2a-q-modal", String(pending.id || ""));
        var head = A.el("div", "q-modal-head");
        var kindEl = A.el("span", "q-modal-kind");
        var tools = A.el("div", "q-modal-tools");
        var collapseBtn = A.el("button", "q-modal-tool");
        collapseBtn.type = "button";
        collapseBtn.title = "收起";
        collapseBtn.setAttribute("data-q-collapse", "");
        collapseBtn.appendChild(A.icon("chevron-down", ""));
        tools.appendChild(collapseBtn);
        var closeBtn = A.el("button", "q-modal-tool");
        closeBtn.type = "button";
        closeBtn.title = "取消回答";
        closeBtn.setAttribute("data-q-close", "");
        closeBtn.appendChild(A.icon("close", ""));
        tools.appendChild(closeBtn);
        head.appendChild(kindEl);
        head.appendChild(tools);
        card.appendChild(head);
        var bodyHost = A.el("div", "q-modal-body");
        card.appendChild(bodyHost);
        var foot = A.el("div", "q-modal-foot");
        card.appendChild(foot);

        function qMulti(q) {
          return !!(q.multiSelect || q.multi_select || q.multiple || q.multi);
        }
        function qOptions(q) {
          return q.options || q.choices || [];
        }
        function qEntry(qid) {
          if (!answers[qid]) answers[qid] = { selected: [], custom: "", skipped: false };
          return answers[qid];
        }
        function currentQ() {
          return questions[step];
        }
        function currentId() {
          return String(currentQ().id || ("q" + step));
        }
        function saveInput() {
          var input = bodyHost.querySelector(".q-custom-input");
          if (!input) return;
          var entry = qEntry(currentId());
          entry.custom = input.value;
          if (!qMulti(currentQ()) && entry.custom.trim()) entry.selected = [];
        }
        function advance(skip) {
          if (busy) return;
          var q = currentQ();
          var qid = currentId();
          var entry = qEntry(qid);
          var input = bodyHost.querySelector(".q-custom-input");
          if (input) entry.custom = input.value;
          if (skip) {
            entry.selected = [];
            entry.custom = "";
            entry.skipped = true;
          } else {
            entry.skipped = false;
            if (!qMulti(q) && entry.custom.trim()) entry.selected = [];
          }
          if (step >= questions.length - 1) {
            submit();
            return;
          }
          step += 1;
          paint();
        }
        function submit() {
          if (busy) return;
          busy = true;
          var items = questions.map(function (q, index) {
            var qid = String(q.id || ("q" + index));
            var entry = qEntry(qid);
            var multi = qMulti(q);
            var customText = entry.skipped ? "" : String(entry.custom || "").trim();
            var selected = entry.skipped ? [] : entry.selected.slice();
            if (!multi && customText) selected = [];
            var item = { id: qid, selected: selected };
            if (customText) item.custom = customText;
            return item;
          });
          var nextBtn = foot.querySelector("[data-q-next]");
          if (nextBtn) nextBtn.disabled = true;
          A.post("/api/questions", { id: pending.id, answer: { answers: items } }).then(function () {
            return refreshActive(true);
          }).catch(function (error) {
            busy = false;
            if (nextBtn) nextBtn.disabled = false;
            fail(error);
          });
        }
        function paint() {
          var q = currentQ();
          var qid = currentId();
          var entry = qEntry(qid);
          var options = qOptions(q);
          var multi = qMulti(q);
          var kind = questionKindLabel(q) + (q.header ? " · " + String(q.header) : "");
          kindEl.textContent = kind + (questions.length > 1 ? "（" + (step + 1) + "/" + questions.length + "）" : "");
          A.clear(bodyHost);
          A.clear(foot);
          bodyHost.appendChild(A.el("div", "q-modal-title", String(q.question || q.prompt || q.text || "请回答")));
          if (q.detail) bodyHost.appendChild(A.el("pre", "q-modal-detail", String(q.detail)));
          var list = null;
          if (options.length) {
            list = A.el("div", "q-modal-options");
            options.forEach(function (opt, idx) {
              var label = typeof opt === "string" ? opt : (opt.label || opt.text || opt.value || String(opt));
              var desc = opt && opt.description ? String(opt.description) : "";
              var on = entry.selected.indexOf(label) >= 0;
              var row = A.el("button", "q-option" + (on ? " is-selected" : "") + (multi ? " is-multi" : " is-single"));
              row.type = "button";
              row.setAttribute("data-q-option", label);
              if (multi) {
                var box = A.el("span", "q-check" + (on ? " is-checked" : ""));
                box.appendChild(A.icon("check", ""));
                row.appendChild(box);
              } else {
                row.appendChild(A.el("span", "q-num", String(idx + 1)));
              }
              var copy = A.el("span", "q-option-copy");
              copy.appendChild(A.el("span", "q-option-label", label));
              if (desc) copy.appendChild(A.el("span", "q-option-desc", desc));
              row.appendChild(copy);
              row.addEventListener("click", function () {
                var input = bodyHost.querySelector(".q-custom-input");
                if (multi) {
                  var at = entry.selected.indexOf(label);
                  if (at >= 0) entry.selected.splice(at, 1); else entry.selected.push(label);
                  var enabled = entry.selected.indexOf(label) >= 0;
                  row.classList.toggle("is-selected", enabled);
                  var cb = row.querySelector(".q-check");
                  if (cb) cb.classList.toggle("is-checked", enabled);
                } else {
                  entry.selected.splice(0, entry.selected.length, label);
                  entry.custom = "";
                  if (input) input.value = "";
                  A.qsa(".q-option", list).forEach(function (b) { b.classList.remove("is-selected"); });
                  row.classList.add("is-selected");
                  var customRow = bodyHost.querySelector(".q-custom");
                  if (customRow) customRow.classList.remove("is-active");
                }
              });
              list.appendChild(row);
            });
            bodyHost.appendChild(list);
          }
          var customRow = A.el("div", "q-custom" + (String(entry.custom || "").trim() ? " is-active" : ""));
          customRow.appendChild(A.icon("edit", ""));
          var input = A.el("input", "q-custom-input");
          input.type = "text";
          input.placeholder = "输入你的答案";
          input.value = entry.custom || "";
          if (options.length && !multi) input.title = "填写自定义答案会覆盖已选选项";
          input.addEventListener("input", function () {
            entry.custom = input.value;
            customRow.classList.toggle("is-active", !!input.value.trim());
            if (!multi && options.length && input.value.trim()) {
              entry.selected.splice(0, entry.selected.length);
              A.qsa(".q-option", list).forEach(function (b) { b.classList.remove("is-selected"); });
            }
          });
          input.addEventListener("keydown", function (event) {
            if (event.key === "Enter" && !event.isComposing) {
              event.preventDefault();
              advance(false);
            }
          });
          customRow.appendChild(input);
          bodyHost.appendChild(customRow);

          var prog = A.el("div", "q-progress");
          var prevBtn = A.el("button", "q-arrow");
          prevBtn.type = "button";
          prevBtn.title = "上一题";
          prevBtn.setAttribute("data-q-prev", "");
          prevBtn.disabled = step <= 0;
          prevBtn.appendChild(A.icon("chevron-left", ""));
          prevBtn.addEventListener("click", function () {
            if (busy || step <= 0) return;
            saveInput();
            step -= 1;
            paint();
          });
          prog.appendChild(prevBtn);
          prog.appendChild(A.el("span", "q-progress-text", (step + 1) + "/" + questions.length));
          var arrowNext = A.el("button", "q-arrow");
          arrowNext.type = "button";
          arrowNext.title = "下一题";
          arrowNext.setAttribute("data-q-arrow-next", "");
          arrowNext.appendChild(A.icon("chevron-right", ""));
          arrowNext.addEventListener("click", function () { advance(false); });
          prog.appendChild(arrowNext);
          foot.appendChild(prog);

          var actions = A.el("div", "q-foot-actions");
          var skipBtn = A.el("button", "q-btn q-btn-ghost", "跳过");
          skipBtn.type = "button";
          skipBtn.setAttribute("data-q-skip", "");
          skipBtn.addEventListener("click", function () { advance(true); });
          actions.appendChild(skipBtn);
          var nextBtn = A.el("button", "q-btn q-btn-primary", step >= questions.length - 1 ? "提交" : "下一题");
          nextBtn.type = "button";
          nextBtn.setAttribute("data-q-next", "");
          nextBtn.addEventListener("click", function () { advance(false); });
          actions.appendChild(nextBtn);
          foot.appendChild(actions);
        }
        collapseBtn.addEventListener("click", function () {
          collapsed = !collapsed;
          card.classList.toggle("is-collapsed", collapsed);
          collapseBtn.title = collapsed ? "展开" : "收起";
          collapseBtn.classList.toggle("is-open", collapsed);
        });
        closeBtn.addEventListener("click", function () {
          if (busy) return;
          busy = true;
          A.post("/api/questions", { id: pending.id, answer: { cancelled: true } }).then(function () {
            return refreshActive(true);
          }).catch(function (error) {
            busy = false;
            fail(error);
          });
        });
        paint();
        els.questions.appendChild(card);
      });
    }

    function normalizeTodoList(list) {
      var out = [];
      var allowed = { pending: true, in_progress: true, completed: true };
      if (!Array.isArray(list)) return out;
      list.slice(0, 200).forEach(function (item) {
        if (!item || typeof item !== "object") return;
        var content = String(item.content == null ? "" : item.content).trim();
        var status = String(item.status || "");
        if (!content || !allowed[status]) return;
        out.push({ content: content.slice(0, 1000), status: status });
      });
      return out;
    }

    function todoProgressText(todos) {
      var done = 0;
      var active = 0;
      var pending = 0;
      todos.forEach(function (item) {
        if (item.status === "completed") done += 1;
        else if (item.status === "in_progress") active += 1;
        else pending += 1;
      });
      var parts = [];
      if (done) parts.push(done + "已完成");
      if (active) parts.push(active + "进行中");
      if (pending) parts.push(pending + "待处理");
      return parts.join(" · ");
    }

    function syncTodosFromEvents() {
      var events = state.events || [];
      var firstSeq = events.length ? (events[0].seq || 0) : 0;
      var lastSeq = events.length ? (events[events.length - 1].seq || 0) : 0;
      var sig = (state.active && state.active.id ? state.active.id : "") + ":" + events.length + ":" + firstSeq + ":" + lastSeq;
      if (sig === state.todoEventsSig) return false;
      state.todoEventsSig = sig;
      var todos = [];
      events.forEach(function (ev) {
        if (!ev) return;
        if ((ev.type === "todo.write" || ev.type === "todo/write") && ev.data) todos = normalizeTodoList(ev.data.todos);
      });
      state.todos = todos;
      state.todoSig = "";
      return true;
    }

    function normalizeGoalFromEvent(raw) {
      if (!raw || typeof raw !== "object") return null;
      var change = raw.change && typeof raw.change === "object" ? raw.change : raw;
      if (String(change.operation || raw.operation || "") === "clear") return null;
      var snap = change.goal && typeof change.goal === "object" ? change.goal : (raw.goal && typeof raw.goal === "object" ? raw.goal : null);
      if (!snap) return null;
      var objective = String(snap.objective || "").trim();
      if (!objective) return null;
      var blocked = snap.blockedReason && typeof snap.blockedReason === "object" ? snap.blockedReason : null;
      return {
        id: String(snap.id || ""),
        revision: Number(snap.revision || 0),
        objective: objective.slice(0, 2000),
        phase: String(snap.phase || "active"),
        maxGoalRounds: Number(snap.maxGoalRounds || 0),
        roundsStarted: Number(change.roundsStarted || snap.roundsStarted || 0),
        blockedCode: blocked ? String(blocked.code || "") : "",
        blockedMessage: blocked ? String(blocked.message || "") : "",
        activation: ""
      };
    }

    function goalEventPayload(ev) {
      var data = ev && ev.data && typeof ev.data === "object" ? ev.data : {};
      var raw = data.raw && typeof data.raw === "object" ? data.raw : data;
      if (raw.raw && typeof raw.raw === "object" && !raw.goal) raw = raw.raw;
      return raw && typeof raw === "object" ? raw : {};
    }

    function syncGoalFromEvents() {
      var events = state.events || [];
      var firstSeq = events.length ? (events[0].seq || 0) : 0;
      var lastSeq = events.length ? (events[events.length - 1].seq || 0) : 0;
      var sig = (state.active && state.active.id ? state.active.id : "") + ":" + events.length + ":" + firstSeq + ":" + lastSeq;
      if (sig === state.goalEventsSig) return false;
      state.goalEventsSig = sig;
      var goal = null;
      events.forEach(function (ev) {
        if (!ev || !ev.type) return;
        var kind = String(ev.type).replace("/", ".");
        if (kind.indexOf("goal.") !== 0) return;
        var raw = goalEventPayload(ev);
        if (kind === "goal.change" || kind === "goal.changed") {
          var change = raw.change && typeof raw.change === "object" ? raw.change : raw;
          if (String(change.operation || raw.operation || "") === "clear") {
            goal = null;
            return;
          }
          var parsed = normalizeGoalFromEvent(raw);
          if (parsed) goal = parsed;
        } else if (kind === "goal.activation-changed" && goal) {
          var act = raw.goal && typeof raw.goal === "object" ? raw.goal : null;
          if (!act) goal.activation = "";
          else if (String(act.id || "") === goal.id && Number(act.revision || 0) === goal.revision) {
            goal.activation = String(act.activation || "");
          }
        }
      });
      state.goal = goal;
      state.goalSig = "";
      return true;
    }

    function goalPhaseLabel(phase) {
      var labels = { active: "进行中", paused: "已暂停", blocked: "已阻塞", complete: "已完成" };
      return labels[phase] || String(phase || "");
    }

    function goalRoundsLabel(goal) {
      var rounds = Number(goal.roundsStarted || 0);
      var maxRounds = Number(goal.maxGoalRounds || 0);
      if (goal.phase === "complete") return rounds ? ("共 " + rounds + " 轮") : "已完成";
      if (rounds > 0 && maxRounds > 0) return "第 " + rounds + " / " + maxRounds + " 轮";
      if (maxRounds > 0) return "上限 " + maxRounds + " 轮";
      if (rounds > 0) return "已 " + rounds + " 轮";
      return "";
    }

    function renderGoalDock() {
      syncGoalFromEvents();
      if (!els.goalDock) return;
      var goal = state.goal || null;
      var sig = (state.goalCollapsed ? "1" : "0") + "|" + JSON.stringify(goal);
      if (sig === state.goalSig) return;
      state.goalSig = sig;
      A.clear(els.goalDock);
      if (!goal) {
        els.goalDock.hidden = true;
        return;
      }
      els.goalDock.hidden = false;
      var body = A.el("div", "h2a-goal-body");
      var head = A.el("button", "h2a-goal-head");
      head.type = "button";
      head.setAttribute("data-h2a-goal-head", "");
      head.setAttribute("aria-expanded", state.goalCollapsed ? "false" : "true");
      head.title = state.goalCollapsed ? "展开目标" : "收起目标";
      head.appendChild(A.icon("target", "h2a-goal-lead"));
      head.appendChild(A.el("span", "h2a-goal-title", "目标"));
      head.appendChild(A.el("span", "h2a-goal-state is-" + (goal.phase || "active"), goalPhaseLabel(goal.phase)));
      var rounds = goalRoundsLabel(goal);
      if (rounds) head.appendChild(A.el("span", "h2a-goal-progress", rounds));
      head.appendChild(A.icon("chevron-down", "h2a-goal-chev"));
      head.addEventListener("click", function () {
        state.goalCollapsed = !state.goalCollapsed;
        state.goalSig = "";
        renderGoalDock();
      });
      body.appendChild(head);
      if (!state.goalCollapsed) {
        var objective = A.el("div", "h2a-goal-objective", goal.objective);
        objective.setAttribute("data-h2a-goal-objective", "");
        body.appendChild(objective);
        if (goal.blockedMessage || goal.blockedCode) {
          var blocked = A.el(
            "div",
            "h2a-goal-blocked",
            (goal.blockedCode ? goal.blockedCode + ": " : "") + (goal.blockedMessage || "")
          );
          blocked.setAttribute("data-h2a-goal-blocked", "");
          body.appendChild(blocked);
        }
      }
      els.goalDock.appendChild(body);
    }

    function renderTodoDock() {
      syncTodosFromEvents();
      renderGoalDock();
      if (!els.todoDock) return;
      var todos = state.todos || [];
      var sig = (state.todoCollapsed ? "1" : "0") + "|" + JSON.stringify(todos);
      if (sig === state.todoSig) return;
      state.todoSig = sig;
      A.clear(els.todoDock);
      if (!todos.length) {
        els.todoDock.hidden = true;
        return;
      }
      els.todoDock.hidden = false;
      var body = A.el("div", "h2a-todo-body");
      var head = A.el("button", "h2a-todo-head");
      head.type = "button";
      head.setAttribute("data-h2a-todo-head", "");
      head.setAttribute("aria-expanded", state.todoCollapsed ? "false" : "true");
      head.title = state.todoCollapsed ? "展开任务清单" : "收起任务清单";
      head.appendChild(A.icon("list", "h2a-todo-lead"));
      head.appendChild(A.el("span", "h2a-todo-title", "任务"));
      head.appendChild(A.el("span", "h2a-todo-progress", todoProgressText(todos)));
      head.appendChild(A.icon("chevron-down", "h2a-todo-chev"));
      head.addEventListener("click", function () {
        state.todoCollapsed = !state.todoCollapsed;
        state.todoSig = "";
        renderTodoDock();
      });
      body.appendChild(head);
      if (!state.todoCollapsed) {
        var labels = { pending: "待处理", in_progress: "进行中", completed: "已完成" };
        var list = A.el("ul", "h2a-todo-list");
        list.setAttribute("data-h2a-todo-list", "");
        todos.forEach(function (item) {
          var row = A.el("li", "h2a-todo-item");
          row.setAttribute("data-h2a-todo-status", item.status);
          var glyph = A.el("span", "h2a-todo-glyph is-" + item.status);
          glyph.setAttribute("role", "img");
          glyph.setAttribute("aria-label", labels[item.status] || item.status);
          row.appendChild(glyph);
          row.appendChild(A.el("span", "h2a-todo-text", item.content));
          list.appendChild(row);
        });
        body.appendChild(list);
      }
      els.todoDock.appendChild(body);
    }

    function appendEvents(events) {
      var added = 0;
      var longrunHit = false;
      var titleUpdate = "";
      (events || []).forEach(function (ev) {
        if (!ev || (Number(ev.seq) || 0) <= (Number(state.lastSeq) || 0)) return;
        state.events.push(ev);
        if (ev.seq > state.lastSeq) state.lastSeq = ev.seq;
        added += 1;
        if (String(ev.type || "").indexOf("longrun.") === 0) longrunHit = true;
        if (ev.type === "user.message" && state.pendingUser) state.pendingUser = null;
        if (ev.type === "session.title" && ev.data && ev.data.title) titleUpdate = String(ev.data.title);
      });
      if (state.events.length) {
        if (!state.eventsFirstSeq) state.eventsFirstSeq = state.events[0].seq || 0;
        if (!state.eventsTotal || state.eventsTotal < state.events.length) state.eventsTotal = state.events.length;
        if (state.eventsTruncated && state.eventsTotal < state.events.length) state.eventsTruncated = false;
      }
      if (titleUpdate && state.active && state.active.title !== titleUpdate) {
        state.active.title = titleUpdate;
        (state.sessions || []).forEach(function (sess) { if (sess.id === state.active.id) sess.title = titleUpdate; });
        renderHeader();
        renderSessions();
      }
      if (added) mergeTurnsFromEvents();
      if (added) renderTodoDock();
      if (added && longrunHit) noteLongrunEvents();
      return added;
    }

    function applyRunTiming(data) {
      // 后端权威计时：以 run_timing.elapsed 为锚点，刷新/轮询/切会话都不再按页面加载时刻归零。
      var t = data && data.run_timing;
      if (!t || !isFinite(Number(t.elapsed))) return false;
      var elapsedMs = Math.max(0, Number(t.elapsed) * 1000);
      state.runTiming = t;
      if (t.status === "finished") {
        state.runEndTs = Date.now();
        state.runStartTs = state.runEndTs - elapsedMs;
      } else {
        state.runStartTs = Date.now() - elapsedMs;
        state.runEndTs = 0;
      }
      return true;
    }

    function applySnapshot(data, rerender) {
      applyRunTiming(data);
      if (data && Object.prototype.hasOwnProperty.call(data, "context")) {
        state.contextMeta = data.context && typeof data.context === "object" ? data.context : null;
      }
      var liveData = data && data.live && typeof data.live === "object" ? data.live : null;
      var liveSessionStatus = String((data && data.session && data.session.status) || "");
      state.live = liveData && liveSessionStatus === "running" ? liveData : null;
      state.active = activeConfigOverlay(data.session);
      state.approvals = data.pending_approvals || [];
      state.questions = data.pending_questions || [];
      state.queue = data.queued_messages || [];
      setActiveControls(state.active);
      renderHeader();
      if (rerender) renderMessages(false);
      renderLiveAssistant();
      renderApprovals();
      renderQuestions();
      renderTeam();
      updateStats();
      syncTurnRail();
      if (state.sideOpen && state.sideTab === "diagnostics") renderSideDiagnostics();
      updateTerminalAccess();
    }

    function renderHeader() {
      if (state.active) {
        if (els.title) els.title.textContent = state.active.title || "会话";
        if (els.meta) {
          var statusText = state.active.status === "running" ? "运行中 · 正在生成…" : state.active.status === "error" ? "上次运行出错" : "已完成";
          var wObj = (state.workspaces || []).filter(function (w) { return w.id === state.active.workspace_id; })[0] || {};
          var wName = wObj.name || (wObj.display_path ? String(wObj.display_path).split("/").pop() : "") || "工作区";
          var wDisplay = wObj.display_path || wObj.name || wName;
          var modeText = PRESET_META[state.active.preset] || presetShort(state.active.preset);
          var activeEntry = state.active.model ? modelEntryFor(state.active.model) : null;
          var modelText = activeEntry ? (activeEntry.name || activeEntry.id) : (state.active.model || "");
          els.meta.textContent = statusText + " · " + wName + " · " + modeText + (modelText ? " · " + modelText : "");
          applyTip(els.meta, "会话信息", "状态：" + statusText + "；工作区：" + wDisplay + "；模式：" + modeText + "；模型：" + (activeEntry ? (activeEntry.name || activeEntry.id) + "（" + activeEntry.id + "） · " + modelCapabilityNote(activeEntry) : (state.active.model || "—")), "完整路径仅供悬停查看");
        }
      } else {
        if (els.title) els.title.textContent = "新会话";
        if (els.meta) {
          els.meta.textContent = state.settings && state.settings.llm && !state.settings.llm.has_key
            ? "尚未配置模型密钥，请先到设置填写" : "选择工作区与模式后发送消息；发送时会创建会话";
        }
      }
      updateConfigSummary();
    }

    function setBusy(running) {
      var next = !!running;
      var changed = state.busy !== next;
      state.busy = next;
      state.running = next;
      if (next && changed) {
        // 已有后端计时锚点（刷新恢复/切换会话）时不重置；仅全新一轮用当前时刻兜底。
        if (!state.runStartTs || state.runEndTs) state.runStartTs = Date.now();
        state.runEndTs = 0;
        if (state.statusTimer) window.clearInterval(state.statusTimer);
        state.statusTimer = window.setInterval(updateStatus, 500);
      } else if (!next && changed) {
        // 后端 finished 计时已给出真实结束时刻时保留；否则用当前时刻兜底。
        if (!state.runEndTs) state.runEndTs = Date.now();
        if (state.statusTimer) { window.clearInterval(state.statusTimer); state.statusTimer = null; }
      }
      if (els.send) {
        els.send.disabled = false;
        els.send.classList.toggle("is-queueing", next);
        els.send.title = next ? "排队发送（Enter）" : "发送（Enter）";
      }
      if (els.stop) els.stop.hidden = !next;
      if (els.steer) els.steer.hidden = !next;
      if (els.composer) els.composer.classList.toggle("is-running", next);
      renderQueue();
      if (state.active) {
        state.active.status = next ? "running" : "idle";
        state.sessions.forEach(function (s) { if (s.id === state.active.id) s.status = state.active.status; });
      }
      updateStats();
      renderHeader();
      if (changed) renderSessions();
      // 刷新/切换会话恢复运行态时也要立即渲染运行中行（此前仅停稳时重渲染，导致刷新后行缺失或延迟出现）。
      if (changed && state.active && els.messages) renderMessages(false);
    }

    function clearMessages() { renderHero(); }

    function resetActive() {
      state.openSeq += 1;
      state.openingSessionId = "";
      closeAgentView(true);
      state.queue = [];
      renderQueue();
      stopPolling();
      state.active = null;
      state.contextMeta = null;
      state.live = null;
      state.liveSig = "";
      state.events = [];
      renderTodoDock();
      state.lastSeq = 0;
      state.runStartTs = 0;
      state.runEndTs = 0;
      state.runTiming = null;
      closeStatDialog();
      closeTurnUsage();
      closeArtifactPreview();
      var statusBarReset2 = document.querySelector("[data-h2a-status]");
      if (statusBarReset2) statusBarReset2.scrollLeft = 0;
      state.approvals = [];
      state.questions = [];
      state.approvalsSig = "";
      state.questionsSig = "";
      state.openTools = {};
      state.pendingUser = null;
      state.changes = null;
      state.changesSig = "";
      state.changesOpen = false;
      state.diffCache = {};
      state.diffOpenPath = "";
      closeDiffDrawer();
      state.eventsFirstSeq = 0;
      state.hasEarlier = false;
      state.eventsTotal = 0;
      state.eventsTruncated = false;
      state.loadingEarlier = false;
      state.loadingAll = false;
      state.autoLoading = false;
      state.autoCapped = false;
      state.turns = [];
      state.turnTotal = 0;
      state.activeTurn = null;
      state.pinnedTurn = null;
      state.busyTurn = null;
      state.railPreviewTurn = null;
      state._railSig = "";
      state.teamAgents = {};
      state.teamTasks = [];
      activateSessionView("__new__");
      resetLongrunForSession();
      setBusy(false);
      if (els.preset) els.preset.disabled = false;
      if (els.workspace) els.workspace.disabled = false;
      if (els.title) els.title.textContent = "新会话";
      setTeam(false);
      renderHero();
      renderApprovals();
      renderQuestions();
      renderQueue();
      renderTeam();
      renderWorkspaces();
      renderSessions();
      renderHeader();
      updateStats();
      updateEarlierBar();
      state.followTail = true;
      state.hasNewAway = false;
      syncTurnRail();
      updateToBottom();
      restoreDraftFor("__new__");
      autoGrow();
      scheduleLaneWarm(300);
      if (state.sideOpen && state.sideTab === "diagnostics") renderSideDiagnostics(true);
      resetTerminalUi();
    }

    function newSession() {
      saveDraftNow();
      resetActive();
      state.activeTab = "chat";
      writeStore("h2a.activeSession", "");
      syncRoute();
      updateTabsUI();
      updateToBottom();
      if (state.settings) {
        fillSelect(els.preset, state.settings.presets || [], PRESET_LABELS, state.settings.prefs.default_preset || "standard");
        fillSelect(els.permission, state.settings.permissions || [], PERM_LABELS, state.settings.prefs.default_permission || "workspace-write");
        fillModels(modelDirectory(), state.settings.llm.model);
        fillSelect(els.reasoning, state.settings.llm.reasoning_levels || ["off", "low", "high", "max"], REASON_LABELS, state.settings.llm.reasoning || "off");
        if (els.team) els.team.checked = !!(state.settings.prefs && state.settings.prefs.default_team);
      }
      updateConfigSummary();
      setConfig(false);
      if (els.input) els.input.focus();
      scrollBottom(false);
    }

    function setActiveControls(sess) {
      if (els.preset) {
        fillSelect(els.preset, state.settings ? (state.settings.presets || []) : [sess.preset], PRESET_LABELS, sess.preset);
        els.preset.disabled = true;
      }
      if (els.permission) fillSelect(els.permission, ["read-only", "workspace-write", "danger-full-access", "auto"], PERM_LABELS, sess.permission);
      fillModels(state.settings ? modelDirectory() : [sess.model], sess.model);
      fillSelect(els.reasoning, ["off", "low", "high", "max"], REASON_LABELS, sess.reasoning || "off");
      if (els.team) els.team.checked = !!sess.team;
      if (els.workspace) {
        els.workspace.value = sess.workspace_id;
        els.workspace.disabled = true;
      }
      updateConfigSummary();
    }

    function composerDefaultsSnapshot() {
      var snap = {
        action: "composer_defaults",
        default_permission: els.permission ? els.permission.value : undefined,
        default_team: !!(els.team && els.team.checked),
        model: els.model ? els.model.value : undefined,
        reasoning: els.reasoning ? els.reasoning.value : undefined
      };
      if (!state.active) {
        if (els.preset) snap.default_preset = els.preset.value;
        if (els.workspace) snap.default_workspace_id = els.workspace.value;
      }
      return snap;
    }

    function applyComposerDefaultsLocally(snap) {
      if (!state.settings) return;
      var prefs = state.settings.prefs || (state.settings.prefs = {});
      if (snap.default_preset !== undefined) prefs.default_preset = snap.default_preset;
      if (snap.default_permission !== undefined) prefs.default_permission = snap.default_permission;
      if (snap.default_team !== undefined) prefs.default_team = snap.default_team;
      if (snap.default_workspace_id !== undefined) {
        prefs.default_workspace_id = snap.default_workspace_id;
        (state.workspaces || []).forEach(function (w) { w.default = w.id === snap.default_workspace_id; });
      }
      var llm = state.settings.llm || (state.settings.llm = {});
      if (snap.model) llm.model = snap.model;
      if (snap.reasoning) llm.reasoning = snap.reasoning;
    }

    function flushComposerDefaults() {
      if (!state.composerDefaultsReady || state.composerDefaultsHydrating) return;
      if (!state.composerDefaultsDirty || state.composerDefaultsBusy) return;
      state.composerDefaultsBusy = true;
      state.composerDefaultsDirty = false;
      var snap = composerDefaultsSnapshot();
      applyComposerDefaultsLocally(snap);
      A.post("/api/settings", snap).then(function (res) {
        if (!state.settings || !res) return;
        if (res.prefs) state.settings.prefs = res.prefs;
        if (res.llm) state.settings.llm = res.llm;
        var wanted = res.prefs && res.prefs.default_workspace_id;
        if (wanted) (state.workspaces || []).forEach(function (w) { w.default = w.id === wanted; });
        state.composerDefaultsErrorShown = false;
        updateConfigSummary();
      }).catch(function (error) {
        state.composerDefaultsDirty = true;
        if (!state.composerDefaultsErrorShown) {
          state.composerDefaultsErrorShown = true;
          if (A.toast) A.toast("保存默认选择失败：" + (error && error.message ? error.message : error), "error");
        }
      }).finally(function () {
        state.composerDefaultsBusy = false;
        if (state.composerDefaultsDirty) flushComposerDefaults();
      });
    }

    function rememberComposerDefaults() {
      if (!state.composerDefaultsReady || state.composerDefaultsHydrating) return;
      state.composerDefaultsDirty = true;
      applyComposerDefaultsLocally(composerDefaultsSnapshot());
      flushComposerDefaults();
    }

    function flushComposerDefaultsOnHide() {
      if (!state.composerDefaultsReady) return;
      if (!state.composerDefaultsDirty && !state.composerDefaultsBusy) return;
      try {
        fetch("/api/settings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(composerDefaultsSnapshot()),
          credentials: "same-origin",
          keepalive: true
        });
      } catch (error) { /* best effort */ }
    }

    function activeConfigPatch() {
      if (!state.active) return null;
      return {
        id: state.active.id,
        permission: els.permission ? els.permission.value : state.active.permission,
        model: els.model ? els.model.value : state.active.model,
        reasoning: els.reasoning ? els.reasoning.value : state.active.reasoning,
        team: !!(els.team && els.team.checked)
      };
    }

    function activeConfigOverlay(sess) {
      var overlay = state.configOverlay;
      if (!sess || !overlay || overlay.id !== sess.id) return sess;
      if (!state.configBusy &&
          String(sess.permission || "") === String(overlay.permission || "") &&
          String(sess.model || "") === String(overlay.model || "") &&
          String(sess.reasoning || "") === String(overlay.reasoning || "") &&
          !!sess.team === !!overlay.team) {
        state.configOverlay = null;
        return sess;
      }
      var merged = Object.assign({}, sess);
      merged.permission = overlay.permission;
      merged.model = overlay.model;
      merged.reasoning = overlay.reasoning;
      merged.team = overlay.team ? 1 : 0;
      return merged;
    }

    function sameConfigOverlay(a, b) {
      return !!(a && b) && a.id === b.id && a.permission === b.permission &&
        a.model === b.model && a.reasoning === b.reasoning && a.team === b.team;
    }

    function syncActiveConfig() {
      if (!state.active) return;
      var patch = activeConfigPatch();
      if (!patch) return;
      state.configOverlay = patch;
      state.active = activeConfigOverlay(state.active);
      updateConfigSummary();
      flushActiveConfig();
    }

    async function flushActiveConfig() {
      if (state.configBusy || !state.configOverlay) return;
      var sent = state.configOverlay;
      state.configBusy = true;
      try {
        var data = await A.post("/api/sessions", {
          action: "update", id: sent.id, remember: false,
          permission: sent.permission, model: sent.model,
          reasoning: sent.reasoning, team: sent.team
        });
        var saved = data && data.session;
        if (saved && state.active && state.active.id === saved.id) {
          state.active = Object.assign({}, state.active, {
            permission: saved.permission,
            model: saved.model,
            reasoning: saved.reasoning,
            team: saved.team,
            updated_at: saved.updated_at
          });
        }
        updateConfigSummary();
      } catch (error) {
        if (state.configOverlay && sameConfigOverlay(state.configOverlay, sent)) {
          state.configOverlay = null;
          if (A.toast) A.toast("同步会话设置失败：" + (error && error.message ? error.message : error), "error");
          if (state.active && state.active.id === sent.id) {
            try { await refreshActive(true); } catch (err) { /* ignore */ }
          }
        }
      } finally {
        state.configBusy = false;
        updateConfigSummary();
        if (state.configOverlay) flushActiveConfig();
      }
    }

    async function refreshChanges(force) {
      if (!state.active || !state.active.id) { state.changes = null; state.changesSig = ""; return; }
      var id = state.active.id;
      var sig = id + ":" + state.lastSeq + ":" + (state.active.updated_at || "");
      if (!force && sig === state.changesSig) return;
      state.changesSig = sig;
      try {
        var data = await A.get("/api/changes?session_id=" + encodeURIComponent(id));
        if (!state.active || state.active.id !== id) return;
        state.changes = data && data.available ? data : null;
        if (state.activeTab === "chat" && els.messages) renderMessages(false);
      } catch (error) { /* 改动卡片非关键路径 */ }
    }

    async function branchSession(seq) {
      if (!state.active || !state.active.id) { A.toast("请先打开一个会话再分支", "error"); return; }
      if (state.running) { A.toast("请等待当前回复结束再分支", "error"); return; }
      try {
        var payload = { action: "branch", id: state.active.id };
        if (seq !== undefined && seq !== null && seq !== "") payload.until_seq = seq;
        A.toast("正在创建分支会话…", "success");
        var res = await A.post("/api/sessions", payload);
        var sid = res && res.session && res.session.id;
        if (!sid) throw new Error("分支创建失败");
        window.location.href = "/?session=" + encodeURIComponent(sid);
      } catch (error) { fail(error); }
    }

    async function refreshActive(force) {
      if (!state.active) return;
      var id = state.active.id;
      var data = await A.get("/api/sessions?id=" + encodeURIComponent(id) + "&after=" + state.lastSeq);
      if (!state.active || state.active.id !== id) return;
      var added = appendEvents(data.events);
      collectOpenTools();
      applySnapshot(data, added > 0 || !!force);
      if (data.session.status === "running") {
        setBusy(true);
        schedulePoll(220);
      } else {
        stopPolling();
        setBusy(false);
        await loadSessions();
        await refreshChanges(true);
      }
    }

    function stopPolling() {
      if (state.pollTimer) { window.clearTimeout(state.pollTimer); state.pollTimer = null; }
    }

    function schedulePoll(delay) {
      stopPolling();
      state.pollTimer = window.setTimeout(function () { pollActive().catch(function () {}); }, delay || 220);
    }

    async function pollActive() {
      if (!state.active || !state.running) return;
      var id = state.active.id;
      try {
        var data = await A.get("/api/sessions?id=" + encodeURIComponent(id) + "&after=" + state.lastSeq);
        if (!state.active || state.active.id !== id) return;
        var added = appendEvents(data.events);
        collectOpenTools();
        applySnapshot(data, added > 0);
        if (data.session.status === "running") {
          state.trailingPolls = 3;
          schedulePoll(220);
        } else {
          stopPolling();
          setBusy(false);
          await loadSessions();
          await refreshChanges(true);
          // 自动化在 run.end 之后还会补写最终 todo/长任务事件；结束后追加 3 次尾随拉取，
          // 避免页面在 idle 后立即停止轮询而漏掉末尾事件（无需手动刷新）。
          if (state.trailingPolls > 0) scheduleTrailingPoll(id, 500);
        }
      } catch (error) {
        stopPolling();
        setBusy(false);
        fail(error);
      }
    }

    function scheduleTrailingPoll(id, delay) {
      window.setTimeout(function () { trailingPoll(id).catch(function () {}); }, delay || 500);
    }

    async function trailingPoll(id) {
      if (!state.active || state.active.id !== id) return;
      try {
        var data = await A.get("/api/sessions?id=" + encodeURIComponent(id) + "&after=" + state.lastSeq);
        if (!state.active || state.active.id !== id) return;
        var added = appendEvents(data.events);
        if (added > 0) { collectOpenTools(); applySnapshot(data, true); }
      } catch (error) {
        return;
      }
      if (state.trailingPolls > 0) {
        state.trailingPolls -= 1;
        scheduleTrailingPoll(id, 650);
      }
    }

    function sideTime(value) {
      var n = Number(value);
      if (!isFinite(n) || n <= 0) return "—";
      if (n > 1e12) n = n / 1000;
      try {
        return new Date(n * 1000).toLocaleString();
      } catch (err) {
        return String(value);
      }
    }

    function sideStatusLabel(value) {
      var labels = { running: "运行中", error: "出错", idle: "已完成", queued: "排队中" };
      return labels[value] || value || "—";
    }

    function sideWorkspaceText(sess) {
      var ws = (state.workspaces || []).filter(function (w) { return w.id === sess.workspace_id; })[0] || {};
      var name = ws.name || "";
      var path = sess.workspace_path || ws.display_path || "";
      if (name && path && name !== path) return name + " · " + path;
      return path || name || sess.workspace_id || "—";
    }

    function sideRunElapsed() {
      var timing = state.runTiming;
      if (timing && isFinite(Number(timing.elapsed))) {
        return Math.max(0, Number(timing.elapsed)).toFixed(1) + "s";
      }
      if (state.runStartTs) {
        var end = state.runEndTs || Date.now();
        return Math.max(0, (end - state.runStartTs) / 1000).toFixed(1) + "s";
      }
      return "—";
    }

    function sideDiagSection(root, title, rows) {
      var section = A.el("section", "side-diag-section");
      section.appendChild(A.el("h3", "side-diag-section-title", title));
      rows.forEach(function (row) {
        var line = A.el("div", "side-diag-row");
        line.appendChild(A.el("span", "side-diag-key", row[0]));
        line.appendChild(A.el("span", "side-diag-val" + (row[2] ? " is-code" : ""), row[1]));
        section.appendChild(line);
      });
      root.appendChild(section);
    }

    function renderSideDiagnostics(force) {
      if (!els.sideDiag) return;
      var sess = state.active;
      var signature = sess ? JSON.stringify([
        sess.id, sess.title, sess.status, sess.workspace_id, sess.workspace_path, sess.preset,
        sess.permission, sess.model, sess.reasoning, sess.provider, sess.team, sess.created_at,
        sess.updated_at, sess.archived, state.events.length, state.eventsTotal, state.turns.length,
        state.turnTotal, state.queue.length, state.approvals.length, state.questions.length,
        sideRunElapsed()
      ]) : "none";
      if (!force && signature === state.sideDiagSig) return;
      state.sideDiagSig = signature;
      A.clear(els.sideDiag);
      if (!sess) {
        els.sideDiag.appendChild(A.el("div", "chat-side-diag-empty", "尚未创建会话。发送第一条消息后，这里会显示会话 ID、工作区、模式、权限、模型、运行状态与事件统计。"));
        return;
      }
      sideDiagSection(els.sideDiag, "会话", [
        ["标题", sess.title || "—"],
        ["会话 ID", sess.id || "—", true],
        ["状态", sideStatusLabel(sess.status)],
        ["工作区", sideWorkspaceText(sess)],
        ["模式", PRESET_LABELS[sess.preset] || sess.preset || "—"],
        ["权限", PERM_LABELS[sess.permission] || sess.permission || "—"],
        ["模型", sess.model || "—"],
        ["推理", sess.reasoning || "—"],
        ["提供方", sess.provider || "—"],
        ["团队", sess.team ? "开启" : "关闭"],
        ["创建", sideTime(sess.created_at)],
        ["更新", sideTime(sess.updated_at)]
      ]);
      sideDiagSection(els.sideDiag, "运行状态", [
        ["运行耗时", sideRunElapsed()],
        ["轮次", state.turns.length + " / " + (state.turnTotal || state.turns.length)],
        ["事件", state.events.length + " / " + (state.eventsTotal || state.events.length)],
        ["队列", String(state.queue.length)],
        ["待审批", String((state.approvals || []).length)],
        ["待回答", String((state.questions || []).length)]
      ]);
    }

    function terminalAllowed() {
      var tab = document.getElementById("h2a-side-tab-terminal");
      return !!(tab && !tab.hidden && state.active && state.active.permission === "danger-full-access");
    }

    function updateTerminalAccess() {
      if (!els.terminalLocked && !els.terminalConsole) return;
      var allowed = terminalAllowed();
      var sess = state.active;
      if (els.terminalLocked) {
        els.terminalLocked.hidden = allowed;
        if (!allowed) {
          if (!sess) {
            els.terminalLocked.textContent = "先创建或打开会话，再在侧栏使用终端。";
          } else {
            var perm = PERM_META[sess.permission] || sess.permission || "—";
            els.terminalLocked.textContent = "当前会话权限为「" + perm + "」。终端仅支持 danger-full-access；命令会以 h2agent 运行账户的系统权限直接执行，不受会话审批约束。请先在输入区切换为完全权限。";
          }
        }
      }
      if (els.terminalConsole) els.terminalConsole.hidden = !allowed;
      var disabled = !allowed || !!state.terminalBusy;
      if (els.terminalInput) els.terminalInput.disabled = disabled;
      if (els.terminalRun) {
        els.terminalRun.disabled = disabled;
        els.terminalRun.textContent = state.terminalBusy ? "运行中…" : "运行";
      }
      if (els.terminalClear) els.terminalClear.disabled = disabled;
      if (els.terminalCwd) els.terminalCwd.textContent = allowed && sess ? (sess.workspace_path || sess.workspace_id || "") : "";
    }

    function terminalWrite(text) {
      if (!els.terminalOutput) return;
      var node = els.terminalOutput;
      node.textContent += String(text || "");
      if (node.textContent.length > 600000) node.textContent = node.textContent.slice(-400000);
      node.scrollTop = node.scrollHeight;
    }

    function terminalDuration(ms) {
      var n = Number(ms);
      if (!isFinite(n) || n < 0) return "—";
      if (n < 1000) return Math.round(n) + " ms";
      return (n / 1000).toFixed(2) + " s";
    }

    function resetTerminalUi() {
      state.terminalSeq += 1;
      state.terminalBusy = false;
      if (els.terminalOutput) els.terminalOutput.textContent = "";
      if (els.terminalStatus) {
        els.terminalStatus.textContent = "";
        els.terminalStatus.classList.remove("is-error");
      }
      if (els.terminalInput) els.terminalInput.value = "";
      updateTerminalAccess();
    }

    function clearTerminal() {
      if (state.terminalBusy) return;
      if (els.terminalOutput) els.terminalOutput.textContent = "";
      if (els.terminalStatus) {
        els.terminalStatus.textContent = "";
        els.terminalStatus.classList.remove("is-error");
      }
      if (els.terminalInput && terminalAllowed()) {
        try { els.terminalInput.focus(); } catch (err) { /* ignore */ }
      }
    }

    function runTerminalCommand() {
      if (!terminalAllowed() || state.terminalBusy) {
        updateTerminalAccess();
        return;
      }
      var input = els.terminalInput;
      var command = input ? String(input.value || "").trim() : "";
      if (!command) {
        if (input && !input.disabled) input.focus();
        return;
      }
      var sess = state.active;
      if (!sess) return;
      var seq = state.terminalSeq + 1;
      state.terminalSeq = seq;
      state.terminalBusy = true;
      if (els.terminalOutput && els.terminalOutput.textContent && !/\n$/.test(els.terminalOutput.textContent)) {
        terminalWrite("\n");
      }
      terminalWrite("$ " + command + "\n");
      if (input) input.value = "";
      if (els.terminalStatus) {
        els.terminalStatus.textContent = "运行中…";
        els.terminalStatus.classList.remove("is-error");
      }
      updateTerminalAccess();
      var request;
      try {
        request = A.post("/api/terminal", { session_id: sess.id, command: command });
      } catch (err) {
        request = Promise.reject(err);
      }
      request.then(function (result) {
        if (seq !== state.terminalSeq) return;
        var output = result && typeof result.output === "string" ? result.output : "";
        if (output) {
          terminalWrite(output);
          if (!/\n$/.test(output)) terminalWrite("\n");
        }
        var ms = Number(result && result.duration_ms) || 0;
        var failed = !!(result && result.timed_out) || Number(result && result.exit_code) !== 0;
        if (els.terminalStatus) {
          if (result && result.timed_out) {
            els.terminalStatus.textContent = "已超时（" + (result.timeout_seconds || 60) + "s 上限）· " + terminalDuration(ms);
          } else {
            var code = result && typeof result.exit_code !== "undefined" && result.exit_code !== null ? result.exit_code : "—";
            els.terminalStatus.textContent = "退出码 " + code + " · " + terminalDuration(ms) + (result && result.truncated ? " · 输出已截断" : "");
          }
          els.terminalStatus.classList.toggle("is-error", failed);
        }
        state.terminalBusy = false;
        updateTerminalAccess();
        if (seq === state.terminalSeq && els.terminalInput && !els.terminalInput.disabled) {
          try { els.terminalInput.focus(); } catch (err) { /* ignore */ }
        }
      }).catch(function (error) {
        if (seq !== state.terminalSeq) return;
        terminalWrite("[错误] " + ((error && error.message) ? error.message : "终端请求失败") + "\n");
        if (els.terminalStatus) {
          els.terminalStatus.textContent = "执行失败";
          els.terminalStatus.classList.add("is-error");
        }
        state.terminalBusy = false;
        updateTerminalAccess();
        if (seq === state.terminalSeq && els.terminalInput && !els.terminalInput.disabled) {
          try { els.terminalInput.focus(); } catch (err) { /* ignore */ }
        }
      });
    }

    var SIDE_TABS = {};
    (els.sideTabs || []).forEach(function (btn) {
      var key = btn.getAttribute("data-h2a-side-tab");
      if (key) SIDE_TABS[key] = true;
    });

    function applySideState() {
      if (els.side) els.side.hidden = !state.sideOpen;
      if (els.sideToggle) {
        els.sideToggle.classList.toggle("is-active", !!state.sideOpen);
        els.sideToggle.setAttribute("aria-expanded", state.sideOpen ? "true" : "false");
        els.sideToggle.setAttribute("aria-pressed", state.sideOpen ? "true" : "false");
      }
      (els.sideTabs || []).forEach(function (btn) {
        var selected = btn.getAttribute("data-h2a-side-tab") === state.sideTab;
        btn.classList.toggle("is-active", selected);
        btn.setAttribute("aria-selected", selected ? "true" : "false");
        btn.tabIndex = selected ? 0 : -1;
      });
      (els.sidePanels || []).forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-h2a-side-panel") !== state.sideTab;
      });
    }

    function setSideTab(tab) {
      if (!SIDE_TABS[tab]) return;
      state.sideTab = tab;
      writeStore("h2a.sideTab", tab);
      applySideState();
      if (tab === "diagnostics") renderSideDiagnostics();
      updateTerminalAccess();
    }

    function openSidebar(tab) {
      if (tab && SIDE_TABS[tab]) {
        state.sideTab = tab;
        writeStore("h2a.sideTab", tab);
      }
      state.sideOpen = true;
      writeStore("h2a.sideOpen", "1");
      applySideState();
      if (state.sideTab === "diagnostics") renderSideDiagnostics();
      updateTerminalAccess();
    }

    function closeSidebar() {
      state.sideOpen = false;
      writeStore("h2a.sideOpen", "0");
      applySideState();
    }

    function toggleSidebar() {
      if (state.sideOpen) closeSidebar();
      else openSidebar();
    }

    function initSidebar() {
      if (!els.side) return;
      var storedTab = readStore("h2a.sideTab");
      state.sideTab = SIDE_TABS[storedTab] ? storedTab : "files";
      state.sideOpen = readStore("h2a.sideOpen") === "1";
      applySideState();
      updateTerminalAccess();
      if (state.sideOpen && state.sideTab === "diagnostics") renderSideDiagnostics();
    }

    function scheduleLaneWarm(delay) {
      if (!state.settings || !state.settings.llm || !state.settings.llm.has_key) return;
      if (state.laneWarmTimer) window.clearTimeout(state.laneWarmTimer);
      state.laneWarmTimer = window.setTimeout(function () {
        state.laneWarmTimer = null;
        if (document.hidden) return;
        var body = {
          action: "warm",
          preset: els.preset ? els.preset.value : "",
          workspace_id: els.workspace ? els.workspace.value : "",
          model: els.model ? els.model.value : "",
          reasoning: els.reasoning ? els.reasoning.value : "",
          team: !!(els.team && els.team.checked)
        };
        if (state.active && state.active.id) body.id = state.active.id;
        A.post("/api/sessions", body).catch(function () { /* prewarm is best-effort */ });
      }, typeof delay === "number" ? delay : 350);
    }

    async function openSession(id, opts) {
      if (!id) return;
      var openToken = ++state.openSeq;
      state.loadingAll = false;
      state.loadingEarlier = false;
      state.autoLoading = false;
      state.autoCapped = false;
      if (!state.active || state.active.id !== id) resetTerminalUi();
      state.openingSessionId = id;
      renderSessions();
      closeAgentView(true);
      stopPolling();
      resetLongrunForSession();
      if (state.active) saveDraftNow();
      if (state.configOverlay && state.configOverlay.id !== id) state.configOverlay = null;
      clearError();
      closeStatDialog();
      closeTurnUsage();
      closeArtifactPreview();
      var statusBarReset = document.querySelector("[data-h2a-status]");
      if (statusBarReset) statusBarReset.scrollLeft = 0;
      state.runStartTs = 0;
      state.runEndTs = 0;
      state.runTiming = null;
      var data;
      try {
        data = await A.get("/api/sessions?id=" + encodeURIComponent(id) + "&after=0&paging=turns");
      } catch (err) {
        if (openToken === state.openSeq) {
          state.openingSessionId = "";
          renderSessions();
        }
        throw err;
      }
      // 慢网络/Windows 磁盘下可能在加载期间又点了别的会话/新对话；旧请求返回后不要覆盖新状态与草稿。
      if (openToken !== state.openSeq) return;
      state.openingSessionId = "";
      var wantTab = opts && opts.tab ? normalizeTab(opts.tab) : normalizeTab(readStore(tabStoreKey(id)) || "chat");
      state.activeTab = wantTab;
      state.active = data.session;
      state.contextMeta = data.context && typeof data.context === "object" ? data.context : null;
      state.events = data.events || [];
      state.lastSeq = state.events.reduce(function (max, ev) { return Math.max(max, ev.seq || 0); }, 0);
      state.eventsFirstSeq = Number(data.events_first_seq) || (state.events[0] && state.events[0].seq) || 0;
      state.hasEarlier = !!data.has_earlier;
      state.eventsTotal = Number(data.events_total) || state.events.length;
      state.eventsTruncated = !!data.events_truncated;
      state.loadingEarlier = false;
      state.loadingAll = false;
      state.busyTurn = null;
      state.activeTurn = null;
      state.pinnedTurn = null;
      state._railSig = "";
      syncTurnsFromData(data);
      state.approvals = data.pending_approvals || [];
      state.questions = data.pending_questions || [];
      state.approvalsSig = "";
      state.questionsSig = "";
      state.queue = data.queued_messages || [];
      state.openTools = {};
      state.pendingUser = null;
      state.changes = null;
      state.changesSig = "";
      state.changesOpen = false;
      state.diffCache = {};
      state.diffOpenPath = "";
      closeDiffDrawer();
      state.hasNewAway = false;
      state.followTail = true;
      activateSessionView(id);
      setTeam(false);
      collectTeam();
      applySnapshot(data, true);
      startLongrunForSession(id);
      // 改动文件卡片不是主路径：不阻塞会话切换/草稿恢复；过期结果由 refreshChanges 内 active id 校验丢弃。
      refreshChanges(true).catch(function () { /* 改动卡片非关键路径 */ });
      renderSessions();
      setBusy(data.session.status === "running");
      updateEarlierBar();
      rememberSession(id, state.activeTab);
      restoreDraftFor(id);
      if (state.activeTab === "chat") scrollBottom(false);
      syncTurnRail(true);
      updateToBottom();
      if (data.session.status === "running") schedulePoll(200);
      scheduleLaneWarm(250);
      if (state.hasEarlier || state.eventsTruncated || (Number(state.eventsTotal) || 0) > state.events.length) {
        autoLoadFullEvents().catch(function () { /* auto full-event fill is best-effort; manual buttons remain */ });
      }
    }

    async function loadSessions() {
      var archived = els.archived && els.archived.checked ? "1" : "";
      var data = await A.get("/api/sessions" + (archived ? "?archived=1" : ""));
      state.sessions = data.sessions || [];
      state.sidebarSessSig = JSON.stringify(state.sessions);
      renderSessions();
    }

    async function loadWorkspaces() {
      var data = await A.get("/api/workspaces");
      state.workspaces = data.workspaces || [];
      state.sidebarWsSig = JSON.stringify(state.workspaces);
      if (state.settings) state.settings.workspaces = state.workspaces;
      renderWorkspaces();
    }

    async function refreshSidebarQuiet() {
      if (state.sidebarBusy || document.hidden) return;
      state.sidebarBusy = true;
      var archived = els.archived && els.archived.checked ? "1" : "";
      var seq = state.sidebarSeq || 0;
      try {
        var data = await Promise.all([
          A.get("/api/workspaces"),
          A.get("/api/sessions" + (archived ? "?archived=1" : ""))
        ]);
        if (archived !== (els.archived && els.archived.checked ? "1" : "")) return;
        if (seq !== (state.sidebarSeq || 0)) return;
        var workspaces = data[0].workspaces || [];
        var sessions = data[1].sessions || [];
        var wsSig = JSON.stringify(workspaces);
        var sessSig = JSON.stringify(sessions);
        if (wsSig !== state.sidebarWsSig) {
          var known = {};
          (state.workspaces || []).forEach(function (w) { known[w.id] = true; });
          workspaces.forEach(function (w) { if (!known[w.id]) state.wsOpen[w.id] = true; });
          state.workspaces = workspaces;
          state.sidebarWsSig = wsSig;
          if (state.settings) state.settings.workspaces = workspaces;
          renderWorkspaces(true);
        }
        if (sessSig !== state.sidebarSessSig) {
          state.sessions = sessions;
          state.sidebarSessSig = sessSig;
          renderSessions();
        }
      } catch (err) {
        /* background refresh is best-effort */
      } finally {
        state.sidebarBusy = false;
      }
    }

    async function restoreRoute() {
      if (window.location.pathname !== "/") return;
      var params = new URLSearchParams(window.location.search);
      var sid = params.get("session") || readStore("h2a.activeSession") || "";
      var tabParam = params.get("tab") || "";
      if (sid) {
        var storedTab = readStore(tabStoreKey(sid)) || "";
        try {
          await openSession(sid, { tab: normalizeTab(tabParam || storedTab || "chat") });
          return;
        } catch (err) {
          writeStore("h2a.activeSession", "");
          try { window.history.replaceState(null, "", "/"); } catch (e2) { /* ignore */ }
          state.active = null;
          state.contextMeta = null;
          state.events = [];
          renderTodoDock();
          state.activeTab = "chat";
          restoreDraftFor("__new__");
          updateTabsUI();
          updateToBottom();
          return;
        }
      }
      var wsParam = params.get("ws") || "";
      if (wsParam && els.workspace && (state.workspaces || []).some(function (w) { return w.id === wsParam; })) {
        els.workspace.value = wsParam;
        els.workspace.dispatchEvent(new Event("change", { bubbles: true }));
      }
      if (params.has("session") || params.has("tab") || params.has("ws")) {
        try { window.history.replaceState(null, "", "/"); } catch (e3) { /* ignore */ }
      }
      restoreDraftFor("__new__");
      updateTabsUI();
      updateToBottom();
    }

    async function loadInitial() {
      state.composerDefaultsHydrating = true;
      var data = await A.get("/api/settings");
      state.settings = data;
      state.workspaces = data.workspaces || [];
      fillSelect(els.preset, data.presets || [], PRESET_LABELS, data.prefs.default_preset || "standard");
      fillSelect(els.permission, data.permissions || [], PERM_LABELS, data.prefs.default_permission || "workspace-write");
      fillModels(modelDirectory(), data.llm.model);
      fillSelect(els.reasoning, data.llm.reasoning_levels || ["off", "low", "high", "max"], REASON_LABELS, data.llm.reasoning || "off");
      if (els.rm) els.rm.checked = data.prefs.rm_to_trash !== false;
      if (els.team) els.team.checked = !!data.prefs.default_team;
      renderWorkspaces();
      renderHeader();
      updateStats();
      renderHero();
      state.sidebarWsSig = JSON.stringify(state.workspaces || []);
      await loadSessions();
      await restoreRoute();
      state.composerDefaultsHydrating = false;
      state.composerDefaultsReady = true;
    }

    function isImageFile(file) {
      if (!file) return false;
      if (String(file.type || "").indexOf("image/") === 0) return true;
      return /\.(png|jpe?g|webp|gif|bmp|svg|avif|heic|heif)$/i.test(String(file.name || ""));
    }
    function imageGateMessage(modelId) {
      var entry = modelEntryFor(modelId || selectedComposerModel());
      var name = entry.name || entry.id;
      return "当前模型 " + name + "（" + entry.id + "）不支持图片输入；请切换到支持图片的模型（如 DeepSeek Flash），或在 设置 → 模型目录 勾选“图片”后再试";
    }
    function imageGateReject(modelId) {
      var msg = imageGateMessage(modelId);
      if (A.toast) A.toast(msg, "error");
      if (els.fileHint) {
        els.fileHint.textContent = msg;
        els.fileHint.setAttribute("data-h2a-image-gate", "1");
      }
      return msg;
    }

    function addFileList() {
      if (!els.files) return;
      A.clear(els.files);
      state.files.forEach(function (file, index) {
        var chip = A.el("span", "file-chip");
        chip.appendChild(A.icon("file", ""));
        chip.appendChild(A.el("span", "", file.name + " · " + A.fmtSize(file.size)));
        var remove = A.el("button", "");
        remove.type = "button";
        remove.title = "移除";
        remove.appendChild(A.icon("close", ""));
        remove.addEventListener("click", function () {
          state.files.splice(index, 1);
          addFileList();
        });
        chip.appendChild(remove);
        els.files.appendChild(chip);
      });
      if (els.fileHint) {
        els.fileHint.removeAttribute("data-h2a-image-gate");
        els.fileHint.textContent = state.files.length ? (state.files.length + " 个附件待发送") : "";
      }
    }

    function addFiles(list) {
      var incoming = Array.prototype.slice.call(list || []);
      if (!incoming.length) return;
      var modelId = selectedComposerModel();
      var supportsImage = modelSupportsImage(modelId);
      var rejected = [];
      incoming.forEach(function (file) {
        if (!file) return;
        if (file.size > 8 * 1024 * 1024) {
          A.toast("文件 " + file.name + " 超过 8MB 上限，已跳过", "error");
          return;
        }
        if (!supportsImage && isImageFile(file)) {
          rejected.push(file);
          return;
        }
        state.files.push(file);
      });
      addFileList();
      if (rejected.length) {
        var msg = imageGateReject(modelId);
        if (rejected.length > 1 && els.fileHint) {
          els.fileHint.textContent = msg + "（已拒绝 " + rejected.length + " 张图片：" + rejected.map(function (f) { return f.name; }).join("、") + "）";
        }
      }
    }

    function readBase64(file) {
      return new Promise(function (resolve, reject) {
        var reader = new FileReader();
        reader.onload = function () {
          var result = String(reader.result || "");
          var comma = result.indexOf(",");
          resolve(comma >= 0 ? result.slice(comma + 1) : result);
        };
        reader.onerror = function () { reject(new Error("读取文件失败：" + file.name)); };
        reader.readAsDataURL(file);
      });
    }

    async function ensureActive() {
      if (state.active) return state.active;
      var payload = {
        action: "create",
        workspace_id: els.workspace ? els.workspace.value : "",
        preset: els.preset ? els.preset.value : "standard",
        permission: els.permission ? els.permission.value : "workspace-write",
        model: els.model ? els.model.value : "",
        reasoning: els.reasoning ? els.reasoning.value : "off",
        team: !!(els.team && els.team.checked)
      };
      var data = await A.post("/api/sessions", payload);
      state.active = data.session;
      state.contextMeta = null;
      state.activeTab = "chat";
      state.hasNewAway = false;
      state.followTail = true;
      writeStore("h2a.activeSession", data.session.id);
      writeStore(tabStoreKey(data.session.id), "chat");
      var pendingDraft = els.input ? String(els.input.value || "") : "";
      if (pendingDraft) writeStore(draftKey(data.session.id), pendingDraft.slice(0, DRAFT_MAX));
      writeStore(draftKey("__new__"), "");
      syncRoute();
      state.events = [];
      renderTodoDock();
      state.lastSeq = 0;
      state.eventsFirstSeq = 0;
      state.hasEarlier = false;
      state.eventsTotal = 0;
      state.eventsTruncated = false;
      state.loadingEarlier = false;
      state.approvals = [];
      state.questions = [];
      activateSessionView(data.session.id);
      setActiveControls(data.session);
      renderHeader();
      updateEarlierBar();
      await loadSessions();
      return state.active;
    }

    async function submitBusy(steer) {
      if (!state.running) return send();
      clearError();
      var text = els.input ? els.input.value.trim() : "";
      var files = state.files.slice();
      if (!text && !files.length) {
        if (steer && state.queue.length) { await steerQueued(state.queue[0].queue_id); return; }
        fail(new Error(steer ? "请输入要插队的内容，或选择队列消息" : "请输入消息或选择文件"));
        return;
      }
      var originalText = els.input ? els.input.value : "";
      var sess = state.active;
      try {
        if (!sess) { await ensureActive(); sess = state.active; }
        var uploadIds = [];
        for (var i = 0; i < files.length; i++) {
          var b64 = await readBase64(files[i]);
          var up = await A.post("/api/uploads", {
            session_id: sess.id, filename: files[i].name,
            mime: files[i].type || "application/octet-stream", data: b64
          });
          uploadIds.push(up.upload.id);
        }
        var postRes = await A.post("/api/sessions", {
          action: steer ? "steer" : "message", id: sess.id, text: text, upload_ids: uploadIds,
          permission: els.permission ? els.permission.value : sess.permission,
          model: els.model ? els.model.value : sess.model,
          reasoning: els.reasoning ? els.reasoning.value : sess.reasoning,
          team: !!(els.team && els.team.checked)
        });
        if (els.input) els.input.value = "";
        clearDraftFor(sess.id);
        state.files = [];
        if (els.file) els.file.value = "";
        addFileList();
        autoGrow();
        updateSlash();
        updateAtMenu();
        await refreshActive(true);
        if (!steer) A.toast("已加入排队，当前轮结束后自动发送", "success");
        else if (postRes && postRes.steered) A.toast("已补充插队：当前轮继续，模型将在下一步结合新指令调整", "success");
        else if (postRes && postRes.fallback === "queue") A.toast("实时补充不可用，已加入排队（当前轮结束后处理）", "success");
        else A.toast("已发送", "success");
      } catch (error) {
        if (els.input && !els.input.value) { els.input.value = originalText; autoGrow(); }
        saveDraftNow();
        state.files = files.slice();
        addFileList();
        fail(error);
      }
    }

    async function send() {
      if (executeSlashFromText()) { saveDraftNow(); return; }
      if (state.running) { return submitBusy(false); }
      clearError();
      var text = els.input ? els.input.value.trim() : "";
      var files = state.files.slice();
      if (!text && !files.length) { fail(new Error("请输入消息或选择文件")); return; }
      var pendingImages = files.filter(isImageFile);
      if (pendingImages.length && !modelSupportsImage(selectedComposerModel())) {
        var gateMsg = imageGateMessage(selectedComposerModel());
        if (els.fileHint) {
          els.fileHint.textContent = gateMsg;
          els.fileHint.setAttribute("data-h2a-image-gate", "1");
        }
        fail(new Error(gateMsg));
        return;
      }
      var originalText = els.input ? els.input.value : "";
      var localFiles = files.map(function (f) { return { filename: f.name, size: f.size }; });
      state.pendingUser = { text: text, files: localFiles };
      setBusy(true);
      renderMessages(true);
      scrollBottom(false);
      try {
        var sess = await ensureActive();
        var uploadIds = [];
        for (var i = 0; i < files.length; i++) {
          var b64 = await readBase64(files[i]);
          var up = await A.post("/api/uploads", {
            session_id: sess.id, filename: files[i].name,
            mime: files[i].type || "application/octet-stream", data: b64
          });
          uploadIds.push(up.upload.id);
        }
        if (els.input) els.input.value = "";
        clearDraftFor(sess.id);
        writeStore(draftKey("__new__"), "");
        updateSlash();
        updateAtMenu();
        state.files = [];
        if (els.file) els.file.value = "";
        addFileList();
        autoGrow();
        await A.post("/api/sessions", {
          action: "message", id: sess.id, text: text, upload_ids: uploadIds,
          permission: els.permission ? els.permission.value : sess.permission,
          model: els.model ? els.model.value : sess.model,
          reasoning: els.reasoning ? els.reasoning.value : sess.reasoning,
          team: !!(els.team && els.team.checked)
        });
        setBusy(true);
        schedulePoll(120);
      } catch (error) {
        state.pendingUser = null;
        if (els.input && !els.input.value) { els.input.value = originalText; autoGrow(); }
        saveDraftNow();
        state.files = files.slice();
        addFileList();
        setBusy(false);
        renderMessages(true);
        fail(error);
      }
    }

    async function stopRun() {
      if (!state.active || !state.running) return;
      try {
        await A.post("/api/sessions", { action: "stop", id: state.active.id });
        await refreshActive(true);
      } catch (error) { fail(error); }
    }

    async function addWorkspace() {
      if (!window.H2AWorkspacePicker) {
        fail(new Error("工作区目录选择器未加载，请刷新页面重试"));
        return;
      }
      closeComposerMenus();
      window.H2AWorkspacePicker.open();
    }

    document.addEventListener("h2a:workspace-added", function (event) {
      var ws = event.detail && event.detail.workspace;
      loadWorkspaces().then(function () {
        if (ws && ws.id) state.wsOpen[ws.id] = true;
        if (ws && !state.active && els.workspace && ws.id) {
          els.workspace.value = ws.id;
          els.workspace.dispatchEvent(new Event("change", { bubbles: true }));
          updateConfigSummary();
        }
        renderSessions();
      }).catch(fail);
    });

    async function setDefaultWorkspace() {
      if (!els.workspace || !els.workspace.value) return;
      await A.post("/api/workspaces", { action: "set_default", id: els.workspace.value });
      if (state.settings && state.settings.prefs) state.settings.prefs.default_workspace_id = els.workspace.value;
      (state.workspaces || []).forEach(function (w) { w.default = w.id === els.workspace.value; });
      await loadWorkspaces();
      clearError();
    }

    function workspaceLabel(ws) {
      return (ws && (ws.name || ws.display_path)) || "工作区";
    }

    function isLockedWorkspace(ws) {
      if (!ws) return true;
      if (ws.removable === false || ws.deletable === false) return true;
      var display = String(ws.display_path || "").replace(/\\/g, "/");
      if (display === "/") return true;
      var owner = String(ws.owner || "");
      var ownSuffix = "/.h2/workspace/" + owner;
      return !!owner && display.length >= ownSuffix.length && display.slice(-ownSuffix.length) === ownSuffix;
    }

    function pickFallbackWorkspace() {
      var list = state.workspaces || [];
      var wanted = state.settings && state.settings.prefs ? state.settings.prefs.default_workspace_id : "";
      var preferred = wanted ? list.filter(function (w) { return w.id === wanted; })[0] : null;
      return preferred || list.filter(function (w) { return w.default; })[0] || list[0] || null;
    }

    function renderWorkspaceMoreMenu() {
      if (!els.workspaceMoreMenu) return;
      var host = els.workspaceMoreList || els.workspaceMoreMenu;
      A.clear(host);
      if (!els.workspaceMoreList) host.appendChild(A.el("div", "side-ws-more-title", "管理工作区"));
      var list = state.workspaces || [];
      if (!list.length) {
        host.appendChild(A.el("div", "side-ws-more-empty", "暂无工作区"));
        return;
      }
      list.forEach(function (ws) {
        var locked = isLockedWorkspace(ws);
        var row = A.el("div", "side-view-action side-ws-more-item");
        row.title = ws.display_path || workspaceLabel(ws);
        var copy = A.el("div", "side-ws-more-copy");
        copy.appendChild(A.el("div", "side-ws-more-name", workspaceLabel(ws)));
        copy.appendChild(A.el("div", "side-ws-more-path", ws.display_path || ws.name || "—"));
        row.appendChild(copy);
        var del = A.el("button", "side-ws-more-del");
        del.type = "button";
        del.disabled = locked;
        del.appendChild(A.icon("trash", ""));
        del.title = locked ? "默认自有工作区不可删除" : "删除工作区";
        del.setAttribute("aria-label", (locked ? "默认自有工作区不可删除：" : "删除工作区：") + workspaceLabel(ws));
        del.addEventListener("click", function (event) {
          event.preventDefault();
          event.stopPropagation();
          if (locked) return;
          removeWorkspace(ws).catch(function () { /* removeWorkspace 已 toast 错误 */ });
        });
        row.appendChild(del);
        host.appendChild(row);
      });
    }

    function closeWorkspaceMoreMenu() {
      if (els.workspaceMoreMenu) els.workspaceMoreMenu.hidden = true;
      if (els.workspaceMore) els.workspaceMore.setAttribute("aria-expanded", "false");
    }

    function toggleWorkspaceMoreMenu() {
      if (!els.workspaceMoreMenu) return;
      if (!els.workspaceMoreMenu.hidden) {
        closeWorkspaceMoreMenu();
        return;
      }
      if (els.viewMenu) els.viewMenu.hidden = true;
      renderWorkspaceMoreMenu();
      els.workspaceMoreMenu.hidden = false;
      if (els.workspaceMore) els.workspaceMore.setAttribute("aria-expanded", "true");
    }

    async function removeWorkspace(ws) {
      if (!ws || !ws.id || isLockedWorkspace(ws)) return;
      var label = workspaceLabel(ws);
      if (!window.confirm("删除工作区「" + label + "」？\n仅移除工作区注册项，不删除文件或会话。")) return;
      closeWorkspaceMoreMenu();
      try {
        await A.post("/api/workspaces", { action: "remove", id: ws.id });
      } catch (error) {
        if (A.toast) A.toast((error && error.message) || "删除工作区失败", "error");
        return;
      }
      state.sidebarSeq = (state.sidebarSeq || 0) + 1;
      var activeInRemoved = !!(state.active && state.active.workspace_id === ws.id);
      var selectedRemoved = !!(els.workspace && els.workspace.value === ws.id);
      state.workspaces = (state.workspaces || []).filter(function (w) { return w.id !== ws.id; });
      delete state.wsOpen[ws.id];
      if (state.settings) state.settings.workspaces = state.workspaces;
      if (state.settings && state.settings.prefs && state.settings.prefs.default_workspace_id === ws.id) {
        state.settings.prefs.default_workspace_id = "";
      }
      if (activeInRemoved) {
        resetActive();
        writeStore("h2a.activeSession", "");
        syncRoute();
        updateConfigSummary();
      } else {
        renderWorkspaces(selectedRemoved ? false : true);
        updateConfigSummary();
        renderSessions();
      }
      try {
        await loadWorkspaces();
        await loadSessions();
      } catch (error) {
        if (A.toast) A.toast((error && error.message) || "刷新工作区失败", "error");
      }
      if (els.workspace && !(state.workspaces || []).some(function (w) { return w.id === els.workspace.value; })) {
        var fallback = pickFallbackWorkspace();
        if (fallback) els.workspace.value = fallback.id;
        renderWorkspaces(true);
        updateConfigSummary();
        renderSessions();
      }
      if (els.workspaceMoreMenu && !els.workspaceMoreMenu.hidden) renderWorkspaceMoreMenu();
      if (A.toast) A.toast("已移除工作区「" + label + "」", "success");
    }

    async function toggleRm() {
      if (!els.rm) return;
      try {
        await A.post("/api/settings", { action: "prefs", rm_to_trash: els.rm.checked });
        if (state.settings) state.settings.prefs.rm_to_trash = els.rm.checked;
        clearError();
      } catch (error) {
        els.rm.checked = !els.rm.checked;
        fail(error);
      }
    }

    function positionConfigPop() {
      var pop = els.configPop;
      if (!pop || pop.hidden) return;
      var trigger = document.querySelector("[data-h2a-config-toggle]");
      if (!trigger) return;
      var tr = trigger.getBoundingClientRect();
      var width = Math.min(300, window.innerWidth - 24);
      pop.style.position = "fixed";
      pop.style.width = width + "px";
      pop.style.right = "auto";
      pop.style.bottom = "auto";
      pop.style.left = "0px";
      pop.style.top = "0px";
      var ph = pop.offsetHeight || 150;
      var left = Math.max(12, Math.min(window.innerWidth - width - 12, tr.right - width));
      var top = tr.top - ph - 10;
      if (top < 56) top = Math.min(window.innerHeight - ph - 12, tr.bottom + 10);
      pop.style.left = Math.round(left) + "px";
      pop.style.top = Math.round(Math.max(8, top)) + "px";
    }
    function setConfig(open) {
      if (!els.configPop) return;
      els.configPop.hidden = !open;
      A.qsa("[data-h2a-config-toggle]").forEach(function (b) { b.classList.toggle("is-active", !!open); });
      if (open) {
        closeComposerMenus();
        positionConfigPop();
        window.requestAnimationFrame(positionConfigPop);
      }
    }

    function isTouchLayout() {
      var coarse = false;
      try { coarse = !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches); } catch (e) { coarse = false; }
      return coarse || (window.innerWidth || 0) <= 900;
    }

    function syncInputHints() {
      var touch = isTouchLayout();
      if (els.input) {
        els.input.setAttribute(
          "placeholder",
          touch ? "发消息或创建任务，/ 调用指令，@ 引用会话，附件用 + 或拖拽" : "发消息或创建任务，/ 调用指令，@ 引用会话，附件用 + 或拖拽"
        );
      }
    }

    function compactNum(value) {
      var n = Number(value) || 0;
      if (n >= 1000000) return (n / 1000000).toFixed(1).replace(".0", "") + "M";
      if (n >= 1000) return (n / 1000).toFixed(1).replace(".0", "") + "k";
      return String(n);
    }

    function toggleTheme() {
      var btn = document.querySelector("[data-app-theme]");
      if (btn) btn.click();
    }

    function findSessionById(id) {
      if (state.active && state.active.id === id) return state.active;
      return (state.sessions || []).filter(function (s) { return s.id === id; })[0] || null;
    }

    function beginInlineRename(sess) {
      if (!sess || !sess.id) return false;
      if (sess.workspace_id) state.wsOpen[sess.workspace_id] = true;
      state.renaming = { id: sess.id, value: sess.title || "", original: sess.title || "" };
      renderSessions();
      var input = document.querySelector("[data-h2a-rename-input]");
      if (!input) {
        state.renaming = null;
        renderSessions();
        A.toast("该会话未在当前侧栏显示，请取消搜索/归档筛选后再重命名", "error");
        return false;
      }
      input.focus();
      try { input.select(); } catch (error) { /* ignore */ }
      return true;
    }

    function cancelRename() {
      if (!state.renaming) return;
      state.renaming = null;
      renderSessions();
    }

    function commitRename(save) {
      var rn = state.renaming;
      if (!rn) return Promise.resolve();
      state.renaming = null;
      var value = String(rn.value || "").trim();
      var original = String(rn.original || "").trim();
      if (!save || value === original) {
        renderSessions();
        return Promise.resolve();
      }
      if (!value) {
        renderSessions();
        A.toast("标题不能为空，已恢复原名称", "error");
        return Promise.resolve();
      }
      var target = findSessionById(rn.id);
      if (!target) { renderSessions(); return Promise.resolve(); }
      target.title = value;
      if (state.active && state.active.id === rn.id) {
        state.active.title = value;
        if (els.title) els.title.textContent = value;
      }
      renderSessions();
      return A.post("/api/sessions", { action: "update", id: rn.id, title: value }).then(function (data) {
        var next = (data && data.session && data.session.title) || value;
        (state.sessions || []).forEach(function (item) { if (item.id === rn.id) item.title = next; });
        if (state.active && state.active.id === rn.id) {
          state.active.title = next;
          if (els.title) els.title.textContent = next;
        }
        renderSessions();
        A.toast("已重命名会话", "success");
      }).catch(function (error) {
        if (target) target.title = rn.original;
        if (state.active && state.active.id === rn.id) {
          state.active.title = rn.original;
          if (els.title) els.title.textContent = rn.original;
        }
        renderSessions();
        fail(error);
      });
    }

    function renameSession(sess) {
      if (!sess) return Promise.resolve();
      if (state.renaming && state.renaming.id === sess.id) {
        var same = document.querySelector("[data-h2a-rename-input]");
        if (same) {
          same.focus();
          try { same.select(); } catch (error) { /* ignore */ }
        }
        return Promise.resolve();
      }
      if (state.renaming) commitRename(true);
      beginInlineRename(sess);
      return Promise.resolve();
    }

    function renameActive() {
      if (!state.active) { A.toast("当前没有打开的会话", "error"); return; }
      renameSession(state.active);
    }

    function exportMarkdown() {
      if (!state.active) { A.toast("当前没有打开的会话可导出", "error"); return; }
      var NL = String.fromCharCode(10);
      var FENCE = String.fromCharCode(96, 96, 96);
      var sess = state.active;
      var lines = ["# " + (sess.title || "新会话"), ""];
      lines.push("- 会话: " + (sess.id || ""));
      lines.push("- 模式: " + (sess.preset || "") + " · 安全级别: " + (sess.permission || "") + " · 模型: " + (sess.model || "") + " · 推理: " + (sess.reasoning || ""));
      lines.push("- 导出时间: " + new Date().toLocaleString());
      lines.push("", "---", "");
      state.events.forEach(function (ev) {
        var d = ev.data || {};
        var type = ev.type || "";
        if (type === "user.message") {
          lines.push("## 用户", "", String(d.text || "（仅附件）"), "");
          if (d.attachments && d.attachments.length) {
            lines.push("附件：" + d.attachments.map(function (f) { return f.filename || f.name || "附件"; }).join("、"), "");
          }
        } else if (type === "assistant.message") {
          if (d.agentSessionId) {
            var ag = (state.teamAgents || {})[d.agentSessionId] || {};
            lines.push("## 子代理 · " + (ag.name || d.agentSessionId), "", String(d.text || ""), "");
          } else {
            lines.push("## H2Agent", "", String(d.text || ""), "");
          }
        } else if (type === "thinking.message") {
          lines.push("> 思考：" + String(d.text || "").slice(0, 1200), "");
        } else if (type === "tool.call") {
          lines.push("### 工具调用 · " + String(d.name || "tool"), "", FENCE + "json");
          var args = d.arguments || "";
          try { args = JSON.stringify(typeof args === "string" ? JSON.parse(args) : args, null, 2); } catch (err) { args = String(args); }
          lines.push(String(args).slice(0, 4000), FENCE, "");
        } else if (type === "tool.result") {
          lines.push("### 工具结果 · " + String(d.name || "tool"), "", FENCE);
          lines.push(String(d.text || "").slice(0, 4000), FENCE, "");
        } else if (type === "run.error") {
          lines.push("> 运行失败：" + String(d.message || "未知错误"), "");
        } else if (type === "approval.decided") {
          lines.push("> 审批：" + String(d.outcome || "") + " · " + String(d.toolName || d.id || ""), "");
        } else if (type === "run.cancelled") {
          lines.push("> 已停止本轮运行", "");
        } else if (type === "turn.end" && d.reason && d.reason !== "completed") {
          lines.push("> 回合结束：" + String(d.reason), "");
        } else if (type.indexOf("plan.") === 0 || type.indexOf("goal.") === 0) {
          lines.push("> " + type + "：" + JSON.stringify(d).slice(0, 1200), "");
        }
      });
      var stamp = new Date().toISOString().slice(0, 16).replace(":", "").replace("T", "-");
      var filename = "h2agent-" + String(sess.id || "chat").slice(0, 8) + "-" + stamp + ".md";
      var blob = new Blob([lines.join(NL) + NL], { type: "text/markdown;charset=utf-8" });
      var url = URL.createObjectURL(blob);
      var link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
      A.toast("已导出 " + filename, "success");
    }

    function commandList() {
      return [
        { id: "new", label: "新会话", hint: "开始一个新的对话会话", icon: "plus", run: function () { newSession(); } },
        { id: "branch", label: "分支新对话", hint: "复制当前对话到新会话（保留上下文）", icon: "tree", run: function () { branchSession(null).catch(fail); } },
        { id: "export", label: "导出当前会话 Markdown", hint: "下载当前会话轨迹（消息/工具/审批）", icon: "download", run: exportMarkdown },
        { id: "settings", label: "打开会话设置", hint: "团队模式 / rm 回收站", icon: "sliders", run: function () { setConfig(true); } },
        { id: "team", label: "团队与子代理", hint: "查看子代理活动与 team_task 任务板", icon: "users", run: function () { setTeam(true); } },
        { id: "rename", label: "重命名当前会话", hint: "给当前会话起一个名字", icon: "edit", run: renameActive },
        { id: "theme", label: "切换亮 / 暗主题", hint: "界面主题切换", icon: "sun", run: toggleTheme },
        { id: "automations", label: "打开自动化", hint: "定时任务、运行历史与报告", icon: "clock", run: function () { window.location.href = "/automations"; } },
        { id: "usage", label: "打开用量与轨迹", hint: "Token、工具、会话与 DeepSeek 余额", icon: "bar-chart", run: function () { window.location.href = "/usage"; } },
        { id: "plugins", label: "打开插件管理", hint: "工具 / MCP / 技能 / DSH 市场插件", icon: "plugin", run: function () { window.location.href = "/plugins"; } },
        { id: "settings-page", label: "打开设置", hint: "模型密钥、默认偏好与工作区", icon: "settings", run: function () { window.location.href = "/settings"; } },
        { id: "help", label: "键盘快捷键", hint: "Ctrl+K 命令面板 · / 快捷命令 · Enter 发送", icon: "command", run: function () { A.toast("Ctrl+K 命令面板 · / 快捷命令 · Enter 发送 · Shift+Enter 换行", "success"); } }
      ];
    }

    function runCmdk(index) {
      var item = state.cmdkItems[index];
      if (!item) return;
      closeCmdk();
      item.run();
    }

    function renderCmdk(query) {
      if (!els.cmdkList) return;
      var q = String(query || "").trim().toLowerCase();
      var items = commandList().filter(function (cmd) {
        return !q || (cmd.label + " " + cmd.hint + " " + cmd.id).toLowerCase().indexOf(q) >= 0;
      });
      if (q && state.sessions && state.sessions.length) {
        state.sessions.filter(function (sess) {
          return (String(sess.title || "") + " " + String(sess.model || "") + " " + String(sess.preset || "") + " " + String(sess.id || "")).toLowerCase().indexOf(q) >= 0;
        }).slice(0, 6).forEach(function (sess) {
          items.push({
            id: "session:" + sess.id,
            label: sess.title || "新会话",
            hint: "会话 · " + (sess.preset || "") + " · " + (sess.model || ""),
            icon: "message",
            run: function () { openSession(sess.id).catch(fail); }
          });
        });
      }
      state.cmdkItems = items;
      if (state.cmdkIndex >= items.length) state.cmdkIndex = 0;
      A.clear(els.cmdkList);
      if (!items.length) {
        els.cmdkList.appendChild(A.el("div", "cmdk-empty", "没有匹配的命令或会话"));
        return;
      }
      items.forEach(function (item, idx) {
        var btn = A.el("button", "cmdk-item" + (idx === state.cmdkIndex ? " is-active" : ""));
        btn.type = "button";
        var ico = A.el("span", "cmdk-ico");
        ico.appendChild(A.icon(item.icon || "command", ""));
        btn.appendChild(ico);
        var copy = A.el("span", "cmdk-copy");
        copy.appendChild(A.el("span", "cmdk-label", item.label));
        copy.appendChild(A.el("span", "cmdk-hint", item.hint || ""));
        btn.appendChild(copy);
        btn.addEventListener("click", function () { runCmdk(idx); });
        els.cmdkList.appendChild(btn);
      });
    }

    function openCmdk() {
      if (!els.cmdk) return;
      setConfig(false);
      closeSlash();
      els.cmdk.hidden = false;
      if (els.cmdkScrim) els.cmdkScrim.hidden = false;
      if (els.cmdkInput) els.cmdkInput.value = "";
      state.cmdkIndex = 0;
      renderCmdk("");
      window.setTimeout(function () { if (els.cmdkInput) els.cmdkInput.focus(); }, 20);
    }

    function closeCmdk() {
      if (!els.cmdk) return;
      els.cmdk.hidden = true;
      if (els.cmdkScrim) els.cmdkScrim.hidden = true;
      if (els.input) els.input.focus();
    }

    function closeSlash() {
      state.slashOpen = false;
      state.slashItems = [];
      if (els.slashMenu) els.slashMenu.hidden = true;
    }

    function dshCatalog() {
      return [
        { group: "添加", cmd: "/file", alias: "file", label: "文件", desc: "上传文件或图片（也可拖拽/粘贴）", icon: "paperclip", run: function () { if (els.file) els.file.click(); } },
        { group: "添加", cmd: "/goal", alias: "goal", label: "目标", desc: "设置或查看长期任务目标（DSH 指令）", icon: "flag", insert: true },
        { group: "添加", cmd: "/plan", alias: "plan", label: "计划", desc: "进入或退出计划模式（DSH 指令）", icon: "compass", insert: true },
        { group: "添加", cmd: "/feedback", alias: "feedback", label: "反馈", desc: "发送关于当前会话的反馈（DSH 指令）", icon: "message", insert: true },
        { group: "指令", cmd: "/compact", alias: "compact", label: "压缩", desc: "压缩以上对话内容（DSH 指令）", icon: "archive", insert: true },
        { group: "指令", cmd: "/permission", alias: "permission", label: "权限", desc: "切换访问模式（沙箱与审批）", icon: "shield-check", run: function () { togglePermMenu(true); } },
        { group: "指令", cmd: "/model", alias: "model", label: "模型", desc: "选择本会话使用的模型与推理", icon: "cpu", run: function () { toggleModelMenu(true); } },
        { group: "指令", cmd: "/export", alias: "export", label: "下载日志", desc: "将当前会话导出为 Markdown", icon: "download", run: exportMarkdown },
        { group: "指令", cmd: "/find-plugin", alias: "find-plugin", label: "find-plugin", desc: "去插件市场搜索插件", icon: "search", run: function () { window.location.href = "/plugins#market"; } },
        { group: "会话", cmd: "/new", alias: "new", label: "新会话", desc: "开始新会话", icon: "plus", run: function () { newSession(); } },
        { group: "会话", cmd: "/branch", alias: "branch", label: "分支新对话", desc: "从当前对话创建分支新会话", icon: "tree", run: function () { branchSession(null).catch(fail); } },
        { group: "会话", cmd: "/settings", alias: "settings", label: "会话设置", desc: "团队模式 / rm 回收站", icon: "sliders", run: function () { setConfig(true); } },
        { group: "会话", cmd: "/team", alias: "team", label: "团队与子代理", desc: "打开团队抽屉", icon: "users", run: function () { setTeam(true); } },
        { group: "会话", cmd: "/rename", alias: "rename", label: "重命名会话", desc: "修改当前会话标题", icon: "edit", run: renameActive },
        { group: "会话", cmd: "/theme", alias: "theme", label: "切换主题", desc: "亮 / 暗主题", icon: "sun", run: toggleTheme },
        { group: "会话", cmd: "/stop", alias: "stop", label: "停止生成", desc: "停止当前运行", icon: "pause", run: function () { if (state.running) stopRun().catch(fail); else A.toast("当前没有运行中的生成", "error"); } },
        { group: "会话", cmd: "/help", alias: "help", label: "命令面板", desc: "打开全部命令与快捷键", icon: "command", run: function () { window.setTimeout(openCmdk, 30); } },
        { group: "会话", cmd: "/clear", alias: "clear", label: "清空输入", desc: "清空当前输入内容", icon: "close", run: function () { } }
      ];
    }

    function renderSlash(list) {
      if (!els.slashMenu) return;
      state.slashItems = list;
      state.slashIndex = 0;
      A.clear(els.slashMenu);
      if (!list.length) { closeSlash(); return; }
      var lastGroup = "";
      list.forEach(function (item, idx) {
        if (item.group !== lastGroup) {
          lastGroup = item.group;
          els.slashMenu.appendChild(A.el("div", "slash-section", item.group || "命令"));
        }
        var btn = A.el("button", "slash-item" + (idx === 0 ? " is-active" : ""));
        btn.type = "button";
        var ico = A.el("span", "slash-ico");
        ico.appendChild(A.icon(item.icon || "command", ""));
        btn.appendChild(ico);
        btn.appendChild(A.el("span", "slash-label", item.label));
        btn.appendChild(A.el("span", "slash-cmd", item.alias || item.cmd));
        btn.appendChild(A.el("span", "slash-hint", item.desc || ""));
        btn.addEventListener("click", function () { runSlash(item); });
        els.slashMenu.appendChild(btn);
      });
      state.slashOpen = true;
      els.slashMenu.hidden = false;
    }

    function updateSlash() {
      if (!els.input || !els.slashMenu) return;
      var value = els.input.value || "";
      if (!value || value.charAt(0) !== "/" || value.indexOf(" ") >= 0 || value.indexOf(String.fromCharCode(10)) >= 0 || value.length > 32) {
        closeSlash();
        return;
      }
      var q = value.slice(1).toLowerCase();
      var matches = dshCatalog().filter(function (item) {
        return !q || item.cmd.indexOf("/" + q) === 0 || (item.alias || "").indexOf(q) === 0 || (item.label || "").toLowerCase().indexOf(q) >= 0;
      });
      if (!matches.length) { closeSlash(); return; }
      renderSlash(matches);
    }

    function runSlash(item) {
      if (!item) return;
      closeSlash();
      closeComposerMenus();
      if (item.insert) {
        if (els.input) {
          els.input.value = item.cmd + " ";
          autoGrow();
          els.input.focus();
        }
        return;
      }
      if (els.input) {
        els.input.value = "";
        autoGrow();
        els.input.focus();
      }
      item.run();
    }

    function executeSlashFromText() {
      if (!els.input) return false;
      var value = String(els.input.value || "").trim().toLowerCase();
      if (!value || value.charAt(0) !== "/" || value.indexOf(" ") >= 0) return false;
      var match = dshCatalog().filter(function (item) {
        return item.cmd === value || ("/" + item.alias) === value;
      })[0];
      if (!match || match.insert) return false;
      runSlash(match);
      return true;
    }

    function moveSlash(delta) {
      if (!state.slashOpen || !state.slashItems.length) return;
      state.slashIndex = (state.slashIndex + delta + state.slashItems.length) % state.slashItems.length;
      A.qsa(".slash-item", els.slashMenu).forEach(function (node, idx) {
        node.classList.toggle("is-active", idx === state.slashIndex);
      });
      var active = A.qsa(".slash-item", els.slashMenu)[state.slashIndex];
      if (active && active.scrollIntoView) active.scrollIntoView({ block: "nearest" });
    }

    function closeComposerMenus(except) {
      A.qsa("[data-h2a-mode-toggle],[data-h2a-ws-toggle],[data-h2a-plus-toggle],[data-h2a-perm-toggle],[data-h2a-model-toggle]").forEach(function (b) { b.setAttribute("aria-expanded", "false"); });
      [["plusMenu", "plus"], ["permMenu", "perm"], ["modelMenu", "model"], ["atMenu", "at"], ["modeMenu", "mode"], ["wsMenu", "ws"]].forEach(function (pair) {
        if (except === pair[1]) return;
        var node = els[pair[0]];
        if (node) node.hidden = true;
      });
      if (except !== "at") { state.atOpen = false; state.atItems = []; }
    }

    function renderPermMenu() {
      if (!els.permMenu) return;
      var current = els.permission ? els.permission.value : "workspace-write";
      var opts = [
        { value: "read-only", label: "仅可查看", desc: "只读沙箱；禁止写入/删除", icon: "eye" },
        { value: "workspace-write", label: "工作区内修改", desc: "工作区内可改；越界与核心需审批", icon: "shield-check" },
        { value: "danger-full-access", label: "完全权限", desc: "沙箱放行，自动同意普通审批；核心写入仍需审批", icon: "lock" },
        { value: "auto", label: "自动审查", desc: "自动审查低风险操作（实验）", icon: "sparkles", badge: "EXP" }
      ];
      A.clear(els.permMenu);
      els.permMenu.appendChild(A.el("div", "menu-title", "访问模式"));
      opts.forEach(function (opt) {
        var btn = A.el("button", "menu-item" + (opt.value === current ? " is-active" : ""));
        btn.type = "button";
        var ico = A.el("span", "menu-ico");
        ico.appendChild(A.icon(opt.icon, ""));
        btn.appendChild(ico);
        var copy = A.el("span", "menu-copy");
        copy.appendChild(A.el("span", "menu-label", opt.label + (opt.badge ? " " + opt.badge : "")));
        copy.appendChild(A.el("span", "menu-desc", opt.desc));
        btn.appendChild(copy);
        if (opt.value === current) btn.appendChild(A.icon("check", "menu-check", 15));
        btn.addEventListener("click", function () {
          if (els.permission) { els.permission.value = opt.value; els.permission.dispatchEvent(new Event("change", { bubbles: true })); }
          closeComposerMenus();
          if (A.toast) A.toast("访问模式：" + opt.label, "success");
        });
        els.permMenu.appendChild(btn);
      });
    }

    function togglePermMenu(force) {
      if (!els.permMenu) return;
      var open = typeof force === "boolean" ? force : els.permMenu.hidden;
      closeComposerMenus(open ? "perm" : null);
      if (open) {
        renderPermMenu();
        els.permMenu.hidden = false;
        closeSlash();
      }
    }

    function renderModelMenu() {
      if (!els.modelMenu) return;
      var currentModel = els.model ? els.model.value : "";
      var currentReason = els.reasoning ? els.reasoning.value : "off";
      var entries = modelDirectory();
      if (!entries.length) entries = [modelEntryFor(currentModel || "deepseek-flash")];
      if (currentModel && !entries.some(function (entry) { return entry.id === currentModel; })) {
        entries.push(modelEntryFor(currentModel));
      }
      A.clear(els.modelMenu);
      els.modelMenu.appendChild(A.el("div", "menu-title", "模型"));
      entries.forEach(function (entry) {
        var mid = entry.id;
        var imageOk = (entry.input_types || []).indexOf("image") >= 0;
        var btn = A.el("button", "menu-item" + (mid === currentModel ? " is-active" : ""));
        btn.type = "button";
        btn.setAttribute("data-h2a-model-option", mid);
        btn.setAttribute("data-h2a-model-option-image", imageOk ? "1" : "0");
        btn.setAttribute("data-h2a-model-option-context", String(entry.context_window || ""));
        var ico = A.el("span", "menu-ico");
        ico.appendChild(A.icon("cpu", ""));
        btn.appendChild(ico);
        var mcopy = A.el("span", "menu-copy");
        mcopy.appendChild(A.el("span", "menu-label", entry.name || mid));
        var note = (entry.name && entry.name !== mid ? mid + " · " : "") + modelCapabilityNote(entry);
        mcopy.appendChild(A.el("span", "menu-desc", note));
        btn.appendChild(mcopy);
        if (mid === currentModel) btn.appendChild(A.icon("check", "menu-check", 15));
        btn.addEventListener("click", function () {
          if (els.model) { els.model.value = mid; els.model.dispatchEvent(new Event("change", { bubbles: true })); }
          updateComposerControls();
          closeComposerMenus();
        });
        els.modelMenu.appendChild(btn);
      });
      els.modelMenu.appendChild(A.el("div", "menu-title", "推理等级"));
      [["off", "关闭（off）"], ["low", "low"], ["high", "high"], ["max", "max"]].forEach(function (pair) {
        var btn = A.el("button", "menu-item" + (pair[0] === currentReason ? " is-active" : ""));
        btn.type = "button";
        var ico = A.el("span", "menu-ico");
        ico.appendChild(A.icon("sparkles", ""));
        btn.appendChild(ico);
        var copy = A.el("span", "menu-copy");
        copy.appendChild(A.el("span", "menu-label", pair[1]));
        btn.appendChild(copy);
        if (pair[0] === currentReason) btn.appendChild(A.icon("check", "menu-check", 15));
        btn.addEventListener("click", function () {
          if (els.reasoning) { els.reasoning.value = pair[0]; els.reasoning.dispatchEvent(new Event("change", { bubbles: true })); }
          closeComposerMenus();
        });
        els.modelMenu.appendChild(btn);
      });
      els.modelMenu.appendChild(A.el("div", "menu-note", "模型显示名、上下文窗口与图片能力在 设置 → 模型目录 中配置；不支持图片的模型会在上传时被拦截。"));
    }

    function toggleModelMenu(force) {
      if (!els.modelMenu) return;
      var open = typeof force === "boolean" ? force : els.modelMenu.hidden;
      closeComposerMenus(open ? "model" : null);
      if (open) {
        renderModelMenu();
        els.modelMenu.hidden = false;
        closeSlash();
      }
    }

    function modeMeta(value) {
      var meta = {
        standard: ["标准模式", "处理代码、文件和资料，适合大多数任务。Agent 会按需使用检索、编辑、终端等工具。"],
        ptc: ["PTC 模式（仅 system）", "请求头仅 run_code，SDK 内可调用全部 host 工具（含 h2code MCP、memory_search、ai_skill_index、bash、skill 等）；适合批量调用与结果加工。"],
        minimal: ["极简模式", "Agent 使用终端和图片读取工具，并支持上下文压缩，适合测试和对比基础表现。"],
        cordis: ["创造模式", "用对话定制 H2Agent / DSH：让 Agent 编写插件、添加新功能或界面；也能组合工具和提示词，创建自己的模式。"],
        chat: ["仅对话", "只进行纯对话，不调用工具；适合问答、草稿与纯文本任务。"]
      };
      if (meta[value]) return meta[value];
      var extra = (state.settings && state.settings.preset_meta) || {};
      if (extra[value]) return [String(extra[value].name || presetShort(value)), String(extra[value].description || "插件提供的模式")];
      return [presetShort(value), "插件提供的模式"];
    }

    function wireMenuA11y(menu, trigger, onClose) {
      if (!menu) return;
      menu.setAttribute("role", "menu");
      var items = Array.prototype.slice.call(menu.querySelectorAll(".menu-item"));
      items.forEach(function (item) {
        var active = item.classList.contains("is-active");
        item.setAttribute("role", "menuitemradio");
        item.setAttribute("aria-checked", active ? "true" : "false");
      });
      menu.onkeydown = function (ev) {
        var enabled = items.filter(function (item) { return !item.disabled; });
        if (!enabled.length) return;
        var idx = enabled.indexOf(document.activeElement);
        if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
          ev.preventDefault();
          var next = enabled[(idx + (ev.key === "ArrowDown" ? 1 : -1) + enabled.length) % enabled.length];
          if (next) next.focus();
        } else if (ev.key === "Home" || ev.key === "End") {
          ev.preventDefault();
          (ev.key === "Home" ? enabled[0] : enabled[enabled.length - 1]).focus();
        } else if (ev.key === "Escape") {
          ev.preventDefault();
          onClose();
          if (trigger) trigger.focus();
        }
      };
      if (trigger) trigger.setAttribute("aria-haspopup", "menu");
    }

    function focusMenuFirst(menu, trigger) {
      if (!menu) return;
      var target = menu.querySelector(".menu-item.is-active:not([disabled])") || menu.querySelector(".menu-item:not([disabled])");
      if (target && target.focus) target.focus();
    }

    function renderModeMenu() {
      if (!els.modeMenu) return;
      var current = els.preset ? els.preset.value : "standard";
      var locked = !!state.active;
      var values = (state.settings && state.settings.presets) || ["standard", "chat", "ptc", "minimal", "cordis"];
      A.clear(els.modeMenu);
      els.modeMenu.appendChild(A.el("div", "menu-title", "模式"));
      if (locked) els.modeMenu.appendChild(A.el("div", "menu-note", "当前会话的模式已固定；新会话可重新选择。"));
      values.forEach(function (val) {
        var m = modeMeta(val);
        var btn = A.el("button", "menu-item mode-item" + (val === current ? " is-active" : "") + (locked ? " is-disabled" : ""));
        btn.type = "button";
        if (locked) btn.disabled = true;
        var ico = A.el("span", "menu-ico");
        ico.appendChild(A.icon(val === "minimal" ? "minimize" : val === "ptc" || val.indexOf("ptc") >= 0 ? "code" : val === "cordis" ? "wrench" : val === "chat" ? "message" : "layers", ""));
        btn.appendChild(ico);
        var copy = A.el("span", "menu-copy");
        copy.appendChild(A.el("span", "menu-label", m[0]));
        copy.appendChild(A.el("span", "menu-desc", m[1]));
        btn.appendChild(copy);
        if (val === current) btn.appendChild(A.icon("check", "menu-check", 15));
        btn.addEventListener("click", function () {
          if (locked) return;
          if (els.preset) { els.preset.value = val; els.preset.dispatchEvent(new Event("change", { bubbles: true })); }
          closeComposerMenus();
          updateConfigSummary();
          if (A.toast) A.toast("模式：" + m[0], "success");
        });
        els.modeMenu.appendChild(btn);
      });
      wireMenuA11y(els.modeMenu, els.modeToggle, function () { closeComposerMenus(); });
    }

    function toggleModeMenu(force) {
      if (!els.modeMenu) return;
      var open = typeof force === "boolean" ? force : els.modeMenu.hidden;
      closeComposerMenus(open ? "mode" : null);
      if (open) {
        renderModeMenu();
        els.modeMenu.classList.toggle("is-below", !state.active);
        els.modeMenu.hidden = false;
        if (els.modeToggle) els.modeToggle.setAttribute("aria-expanded", "true");
        closeSlash();
        focusMenuFirst(els.modeMenu, els.modeToggle);
      }
    }

    function renderWorkspaceMenu() {
      if (!els.wsMenu) return;
      var current = els.workspace ? els.workspace.value : "";
      var locked = !!state.active;
      var list = state.workspaces || [];
      A.clear(els.wsMenu);
      els.wsMenu.appendChild(A.el("div", "menu-title", "工作区"));
      if (locked) els.wsMenu.appendChild(A.el("div", "menu-note", "当前会话的工作区已固定；新会话可重新选择。"));
      list.forEach(function (ws) {
        var btn = A.el("button", "menu-item ws-item" + (ws.id === current ? " is-active" : "") + (locked ? " is-disabled" : ""));
        btn.type = "button";
        if (locked) btn.disabled = true;
        var ico = A.el("span", "menu-ico");
        ico.appendChild(A.icon("folder", ""));
        btn.appendChild(ico);
        var copy = A.el("span", "menu-copy");
        copy.appendChild(A.el("span", "menu-label", ws.name || ws.display_path || "工作区"));
        copy.appendChild(A.el("span", "menu-desc", (ws.display_path || ws.name || "—") + (ws.scope === "global" ? " · 全局" : "") + (ws.writable === false ? " · 只读" : "")));
        btn.appendChild(copy);
        if (ws.id === current) btn.appendChild(A.icon("check", "menu-check", 15));
        btn.addEventListener("click", function () {
          if (locked) return;
          if (els.workspace) { els.workspace.value = ws.id; els.workspace.dispatchEvent(new Event("change", { bubbles: true })); }
          closeComposerMenus();
          updateConfigSummary();
          if (A.toast) A.toast("工作区：" + (ws.name || ws.display_path || "工作区"), "success");
        });
        els.wsMenu.appendChild(btn);
      });
      var addBtn = A.el("button", "menu-item ws-add");
      addBtn.type = "button";
      var addIco = A.el("span", "menu-ico");
      addIco.appendChild(A.icon("plus", ""));
      addBtn.appendChild(addIco);
      var addCopy = A.el("span", "menu-copy");
      addCopy.appendChild(A.el("span", "menu-label", "添加工作区…"));
      addCopy.appendChild(A.el("span", "menu-desc", "浏览并选择目录；角色允许范围内"));
      addBtn.appendChild(addCopy);
      addBtn.addEventListener("click", function () { closeComposerMenus(); addWorkspace().catch(fail); });
      els.wsMenu.appendChild(addBtn);
      wireMenuA11y(els.wsMenu, els.wsToggle, function () { closeComposerMenus(); });
    }

    function toggleWorkspaceMenu(force) {
      if (!els.wsMenu) return;
      var open = typeof force === "boolean" ? force : els.wsMenu.hidden;
      closeComposerMenus(open ? "ws" : null);
      if (open) {
        renderWorkspaceMenu();
        els.wsMenu.classList.toggle("is-below", !state.active);
        els.wsMenu.hidden = false;
        if (els.wsToggle) els.wsToggle.setAttribute("aria-expanded", "true");
        closeSlash();
        focusMenuFirst(els.wsMenu, els.wsToggle);
      }
    }

    function renderPlusMenu() {
      if (!els.plusMenu) return;
      A.clear(els.plusMenu);
      var lastGroup = "";
      dshCatalog().forEach(function (item) {
        if (item.group !== lastGroup) {
          lastGroup = item.group;
          els.plusMenu.appendChild(A.el("div", "menu-title", item.group));
        }
        var btn = A.el("button", "menu-item");
        btn.type = "button";
        var ico = A.el("span", "menu-ico");
        ico.appendChild(A.icon(item.icon || "command", ""));
        btn.appendChild(ico);
        var copy = A.el("span", "menu-copy");
        copy.appendChild(A.el("span", "menu-label", item.label));
        copy.appendChild(A.el("span", "menu-desc", item.desc || ""));
        btn.appendChild(copy);
        if (item.alias) btn.appendChild(A.el("span", "menu-alias", item.alias));
        btn.addEventListener("click", function () {
          closeComposerMenus();
          closeSlash();
          if (item.insert) {
            if (els.input) { els.input.value = item.cmd + " "; autoGrow(); els.input.focus(); }
          } else {
            if (item.alias === "file") { if (els.file) els.file.click(); return; }
            if (els.input) { els.input.value = ""; autoGrow(); }
            item.run();
          }
        });
        els.plusMenu.appendChild(btn);
      });
    }

    function togglePlusMenu() {
      if (!els.plusMenu) return;
      var open = els.plusMenu.hidden;
      closeComposerMenus(open ? "plus" : null);
      if (open) { renderPlusMenu(); els.plusMenu.hidden = false; closeSlash(); }
    }

    function atToken() {
      if (!els.input) return null;
      var value = els.input.value || "";
      var pos = value.lastIndexOf("@");
      if (pos < 0) return null;
      if (pos > 0 && " 	".indexOf(value.charAt(pos - 1)) < 0) return null;
      var q = value.slice(pos + 1);
      if (q.indexOf(" ") >= 0 || q.indexOf(String.fromCharCode(10)) >= 0) return null;
      return { pos: pos, q: q };
    }

    function closeAtMenu() {
      state.atOpen = false;
      state.atItems = [];
      if (els.atMenu) els.atMenu.hidden = true;
    }

    function renderAtMenu(tok) {
      if (!els.atMenu || !tok) return;
      var q = tok.q.toLowerCase();
      var items = [];
      (state.sessions || []).filter(function (sess) {
        return !q || String(sess.title || "").toLowerCase().indexOf(q) >= 0;
      }).slice(0, 8).forEach(function (sess) {
        items.push({ kind: "session", label: sess.title || "新会话", desc: "会话 · " + (sess.preset || "") + " · " + (sess.model || ""), id: sess.id });
      });
      items.push({ kind: "file", label: "上传文件", desc: "添加文件或图片作为附件", icon: "paperclip" });
      state.atItems = items;
      state.atIndex = 0;
      A.clear(els.atMenu);
      els.atMenu.appendChild(A.el("div", "menu-title", "提及对话或文件"));
      items.forEach(function (item, idx) {
        var btn = A.el("button", "at-item" + (idx === 0 ? " is-active" : ""));
        btn.type = "button";
        var ico = A.el("span", "menu-ico");
        ico.appendChild(A.icon(item.kind === "session" ? "message" : "paperclip", ""));
        btn.appendChild(ico);
        var copy = A.el("span", "menu-copy");
        copy.appendChild(A.el("span", "menu-label", item.label));
        copy.appendChild(A.el("span", "menu-desc", item.desc || ""));
        btn.appendChild(copy);
        btn.addEventListener("click", function () { runAtItem(item, tok); });
        els.atMenu.appendChild(btn);
      });
      state.atOpen = true;
      els.atMenu.hidden = false;
      closeSlash();
    }

    function runAtItem(item, tok) {
      closeAtMenu();
      if (!item) return;
      if (item.kind === "file") { if (els.file) els.file.click(); return; }
      if (!els.input) return;
      var value = els.input.value || "";
      var insert = "@" + (item.label || "会话") + " ";
      els.input.value = value.slice(0, tok.pos) + insert + value.slice(tok.pos + 1 + tok.q.length);
      autoGrow();
      els.input.focus();
    }

    function moveAt(delta) {
      if (!state.atOpen || !state.atItems.length) return;
      state.atIndex = (state.atIndex + delta + state.atItems.length) % state.atItems.length;
      A.qsa(".at-item", els.atMenu).forEach(function (node, idx) { node.classList.toggle("is-active", idx === state.atIndex); });
    }

    function updateAtMenu() {
      if (!els.input || !els.atMenu) return;
      var tok = atToken();
      if (!tok) { closeAtMenu(); return; }
      renderAtMenu(tok);
    }

    function updateComposerControls() {
      var perm = els.permission ? els.permission.value : "workspace-write";
      var body = document.body;
      if (els.permLabel) {
        var labels = { "read-only": "仅可查看", "workspace-write": "工作区内修改", "danger-full-access": "完全权限", auto: "自动审查 EXP" };
        els.permLabel.textContent = labels[perm] || perm;
      }
      if (body) {
        body.setAttribute("data-perm", perm);
      }
      var composerModelId = selectedComposerModel();
      var composerModel = modelEntryFor(composerModelId);
      var composerSupportsImage = (composerModel.input_types || []).indexOf("image") >= 0;
      if (els.modelLabel) {
        els.modelLabel.textContent = composerModel.name || composerModelId;
      }
      if (els.modelToggle) {
        els.modelToggle.setAttribute("data-h2a-model-id", composerModelId);
        els.modelToggle.setAttribute("data-h2a-model-image-support", composerSupportsImage ? "1" : "0");
        els.modelToggle.setAttribute("data-h2a-model-context-window", String(composerModel.context_window || ""));
      }
      if (els.composer) els.composer.setAttribute("data-h2a-image-support", composerSupportsImage ? "1" : "0");
      if (els.file) els.file.setAttribute("data-h2a-image-support", composerSupportsImage ? "1" : "0");
      if (els.fileHint && state.files && state.files.length) {
        var pendingImageCount = state.files.filter(isImageFile).length;
        if (pendingImageCount && !composerSupportsImage) {
          els.fileHint.textContent = "当前模型 " + (composerModel.name || composerModelId) + " 不支持图片输入：请移除图片或切换支持图片的模型";
          els.fileHint.setAttribute("data-h2a-image-gate", "1");
        } else if (els.fileHint.getAttribute("data-h2a-image-gate") === "1") {
          addFileList();
        }
      }
      if (els.modeChip && els.preset) {
        var pv = els.preset.value || "standard";
        els.modeChip.textContent = presetShort(pv);
        applyTip(els.modeChip, "模式 · " + presetShort(pv), PRESET_DESC[pv] || pv);
      }
      if (els.reasoningLabel) {
        var rr = els.reasoning ? els.reasoning.value : "off";
        els.reasoningLabel.textContent = rr === "off" ? "" : rr;
        els.reasoningLabel.hidden = !rr || rr === "off";
      }
      var permLabels2 = { "read-only": "仅可查看", "workspace-write": "工作区内修改", "danger-full-access": "完全权限", auto: "自动审查 EXP" };
      var permTips = {
        "read-only": "只读沙箱：禁止写入/删除，工具仅可读取",
        "workspace-write": "工作区内可修改；越界写入、核心路径与敏感读取需要审批",
        "danger-full-access": "沙箱放行，普通审批自动同意；h2code/核心写入仍需单次或本会话授权",
        auto: "自动审查低风险操作（实验性，EXP）"
      };
      if (els.permToggle) applyTip(els.permToggle, "访问模式：" + (permLabels2[perm] || perm), (permTips[perm] || "") + "；点击切换，修改后立即同步到当前会话。");
      if (els.modelToggle) applyTip(els.modelToggle, "模型与推理", "模型：" + (composerModel.name || composerModelId) + ((composerModel.name && composerModel.name !== composerModelId) ? "（" + composerModelId + "）" : "") + " · " + modelCapabilityNote(composerModel) + " · 推理：" + ((els.reasoning && els.reasoning.value) || "off") + "；点击选择模型与推理等级，修改后立即同步到当前会话。" + (composerSupportsImage ? "" : " 当前模型不支持图片输入。"));
      if (els.plusToggle) applyTip(els.plusToggle, "添加文件或指令", "文件 / 目标 / 计划 / 反馈 / 压缩 / 权限 / 模型 / 下载日志 / find-plugin / 会话操作；也可输入 / 打开指令菜单，@ 引用其他会话上下文，+ 或拖拽添加附件。");
      var sendBtn = document.querySelector("[data-h2a-send]");
      if (sendBtn) applyTip(sendBtn, "发送消息", "桌面端 Enter 发送、Shift+Enter 换行；运行中发送会排队；点 ↑ 或队列里的「插队」可把新指令作为补充插入当前轮（不停止当前轮），模型会在下一步结合调整。");
    }

    function statDialogRow(dl, label, value) {
      dl.appendChild(A.el("dt", "", label));
      dl.appendChild(A.el("dd", "", value));
    }

    function statDialogHead(dlg, iconName, title, value) {
      var head = A.el("div", "stat-dialog-head");
      var label = A.el("span", "stat-dialog-head-label");
      label.appendChild(A.icon(iconName, ""));
      label.appendChild(A.el("span", "", title));
      head.appendChild(label);
      if (value !== undefined) head.appendChild(A.el("span", "stat-dialog-head-value", value));
      dlg.appendChild(head);
      dlg.appendChild(A.el("div", "stat-dialog-rule"));
    }

    function renderStatDialog(kind, st) {
      var dlg = els.statDialog;
      if (!dlg || dlg.hidden) return;
      st = st || computeStats();
      A.clear(dlg);
      dlg.setAttribute("data-h2a-stat-dialog-kind", kind);
      if (state.autoLoading) {
        dlg.setAttribute("aria-label", "统计加载中");
        statDialogHead(dlg, "gauge", "统计加载中", "…");
        dlg.appendChild(A.el("div", "stat-dialog-note", "正在补齐全量事件用于统计（已加载 " + (state.events || []).length + " / 共 " + (Number(state.eventsTotal) || "…") + " 条）…"));
        return;
      }
      if (kind === "activity") {
        dlg.setAttribute("aria-label", "会话统计");
        statDialogHead(dlg, "gauge", "会话统计", st.turns + " 轮 " + st.steps + " 步");
        var list = A.el("dl", "stat-dialog-details");
        list.setAttribute("data-session-stats-details", "");
        var rows = 0;
        if (st.rootModelMs > 0) { statDialogRow(list, "模型用时", fmtStatDuration(st.rootModelMs)); rows += 1; }
        if (st.rootToolMs > 0) { statDialogRow(list, "工具调用用时", fmtStatDuration(st.rootToolMs)); rows += 1; }
        if (st.firstTokenAvg !== null && st.firstTokenAvg !== undefined) { statDialogRow(list, "首 token 平均（TTFT）", fmtStatDuration(st.firstTokenAvg)); rows += 1; }
        if (st.rootSpeed > 0) { statDialogRow(list, "输出速度（TPS）", Math.round(st.rootSpeed) + " tok/s"); rows += 1; }
        if (rows) dlg.appendChild(list);
        else dlg.appendChild(A.el("div", "stat-dialog-empty", "暂无会话统计数据"));
      } else if (kind === "usage") {
        dlg.setAttribute("aria-label", "Token 用量");
        var grandTotal = st.total || 0;
        var ownTotal = st.rootTotal || 0;
        var descTotal = st.childUsage ? (st.childUsage.total || 0) : 0;
        statDialogHead(dlg, "database", "Token 用量", fmtTokenExact(grandTotal) + " tok");
        var ul = A.el("dl", "stat-dialog-details");
        ul.setAttribute("data-session-stats-usage", "");
        var hit = st.rootHasCache ? fmtCacheHitPct(st.rootCacheHit) : null;
        if (hit !== null) statDialogRow(ul, "缓存命中", hit + "%");
        statDialogRow(ul, "主会话自身", fmtTokenExact(ownTotal) + " tok");
        if (descTotal > 0) statDialogRow(ul, "子智能体（含全部后代）", fmtTokenExact(descTotal) + " tok");
        try {
          collectTeam();
          rootDirectChildren().forEach(function (ch) {
            var cum = Number(ch.tokensCumulative !== undefined && ch.tokensCumulative !== null ? ch.tokensCumulative : (ch.tokensTotal || 0)) || 0;
            if (cum > 0) statDialogRow(ul, "子智能体 · " + (ch.label || ch.name || shortId(ch.id)) + "（含后代）", fmtTokenExact(cum) + " tok");
          });
        } catch (err) { /* detail rows are best-effort */ }
        statDialogRow(ul, "未缓存输入（主会话自身）", fmtTokenExact(st.rootInput || 0) + " tok");
        statDialogRow(ul, "缓存读取（主会话自身）", fmtTokenExact(st.rootCacheRead || 0) + " tok");
        if ((st.rootCacheWrite || 0) > 0) statDialogRow(ul, "缓存写入（主会话自身）", fmtTokenExact(st.rootCacheWrite) + " tok");
        statDialogRow(ul, "输出（主会话自身）", fmtTokenExact(st.rootOutput || 0) + " tok");
        dlg.appendChild(ul);
        var note = A.el("div", "stat-dialog-note", "合计 = 主会话自身 + 全部后代；子智能体累计含其下级；主会话自身的输入/缓存/输出明细见上。");
        dlg.appendChild(note);
      } else {
        dlg.setAttribute("aria-label", "上下文已用");
        var head2 = A.el("div", "stat-ctx-head");
        head2.appendChild(A.el("span", "stat-ctx-label", "上下文已用"));
        var pctTxt = fmtCtxPct(st.contextPct);
        var pct = st.contextPct !== null && st.contextPct !== undefined ? Math.round(st.contextPct) : null;
        if (pctTxt !== null) head2.appendChild(A.el("span", "stat-ctx-pct", pctTxt));
        var figs = st.lastCtx ? "~" + fmtTokenCompact(st.lastCtx) : "~—";
        if (st.ctxWindow) figs += " / " + fmtTokenCompact(st.ctxWindow);
        head2.appendChild(A.el("span", "stat-ctx-figs", figs));
        dlg.appendChild(head2);
        var bar = A.el("div", "stat-ctx-bar");
        var barPct = pct !== null ? Math.max(0, Math.min(100, pct)) : 0;
        if (st.contextBreakdown) {
          var bd = st.contextBreakdown;
          var bsum = bd.system + bd.tools + bd.messages;
          [["system", bd.system], ["tools", bd.tools], ["messages", bd.messages]].forEach(function (pair) {
            if (pair[1] <= 0 || !bsum) return;
            var seg = A.el("div", "stat-ctx-seg is-" + pair[0]);
            seg.style.width = ((barPct * pair[1]) / bsum) + "%";
            bar.appendChild(seg);
          });
        } else if (barPct > 0) {
          var segAll = A.el("div", "stat-ctx-seg is-total");
          segAll.style.width = barPct + "%";
          bar.appendChild(segAll);
        }
        dlg.appendChild(bar);
        if (st.lastCtx) {
          if (st.contextBreakdown) {
            var rowsBox = A.el("div", "stat-ctx-rows");
            rowsBox.setAttribute("data-session-context-details", "");
            [["system", "系统提示词"], ["tools", "工具定义"], ["messages", "对话消息"]].forEach(function (item) {
              var row = A.el("div", "stat-ctx-row");
              var dt = A.el("span", "stat-ctx-row-label");
              dt.appendChild(A.el("span", "stat-ctx-swatch is-" + item[0]));
              dt.appendChild(A.el("span", "", item[1]));
              row.appendChild(dt);
              row.appendChild(A.el("span", "stat-ctx-row-value", "~" + fmtTokenCompact(st.contextBreakdown[item[0]] || 0)));
              rowsBox.appendChild(row);
            });
            dlg.appendChild(rowsBox);
          }
        } else {
          dlg.appendChild(A.el("div", "stat-dialog-empty", "暂无上下文数据"));
        }
        if (st.ctxWindowSource === "config") {
          dlg.appendChild(A.el("div", "stat-dialog-note", "窗口按模型目录配置回退（未收到运行时 contextWindow）"));
        }
      }
      var trigger = document.querySelector('[data-h2a-stat="' + kind + '"]');
      if (trigger) positionStatDialog(trigger);
    }

    function positionDialogAbove(dlg, trigger) {
      if (!dlg || !trigger) return;
      var r = trigger.getBoundingClientRect();
      var dw = dlg.offsetWidth || 300;
      var dh = dlg.offsetHeight || 180;
      var vw = window.innerWidth || 1024;
      var vh = window.innerHeight || 768;
      var left = Math.max(12, Math.min(r.left, vw - dw - 12));
      var top = r.top - dh - 8;
      if (top < 12 || top + dh > vh - 12) top = Math.min(Math.max(12, r.bottom + 8), Math.max(12, vh - dh - 12));
      dlg.style.left = Math.round(left) + "px";
      dlg.style.top = Math.round(top) + "px";
    }

    function positionStatDialog(trigger) {
      positionDialogAbove(els.statDialog, trigger);
    }

    function closeTurnUsage() {
      var dlg = document.querySelector("[data-h2a-turn-usage-dialog]");
      if (dlg) dlg.remove();
      if (state.turnUsageTrigger) {
        state.turnUsageTrigger.setAttribute("aria-expanded", "false");
        state.turnUsageTrigger.classList.remove("is-open");
      }
      state.turnUsageTrigger = null;
    }

    function openTurnUsage(trigger, usage) {
      if (!trigger || !usage) return;
      closeTurnUsage();
      closeStatDialog();
      var dlg = A.el("div", "stat-dialog turn-usage-dialog");
      dlg.setAttribute("data-h2a-turn-usage-dialog", "");
      dlg.setAttribute("role", "dialog");
      dlg.setAttribute("aria-label", "本轮用量");
      statDialogHead(dlg, "database", "本轮用量", fmtTokenExact(usage.total || 0) + " tok");
      var dl = A.el("dl", "stat-dialog-details");
      dl.setAttribute("data-turn-usage-details", "");
      if (usage.route) statDialogRow(dl, "提供方 / 模型", usage.route);
      var prompt = Number(usage.prompt) || 0;
      if (usage.hasCache && prompt > 0) {
        var hit = fmtCacheHitPct((Number(usage.cacheRead) || 0) / prompt * 100, 1);
        if (hit !== null) statDialogRow(dl, "缓存命中", hit + "%");
      }
      statDialogRow(dl, "未缓存输入", fmtTokenExact(usage.input || 0) + " tok");
      if (usage.cacheReadDefined || (usage.cacheRead || 0) > 0) statDialogRow(dl, "缓存读取", fmtTokenExact(usage.cacheRead || 0) + " tok");
      if (usage.cacheWriteDefined) statDialogRow(dl, "缓存写入", fmtTokenExact(usage.cacheWrite || 0) + " tok");
      statDialogRow(dl, "输出", fmtTokenExact(usage.output || 0) + " tok");
      dlg.appendChild(dl);
      document.body.appendChild(dlg);
      state.turnUsageTrigger = trigger;
      trigger.setAttribute("aria-expanded", "true");
      trigger.classList.add("is-open");
      positionDialogAbove(dlg, trigger);
    }

    function openStatDialog(kind, trigger) {
      if (!els.statDialog) return;
      closeTurnUsage();
      state.statDialogKind = kind;
      els.statDialog.hidden = false;
      renderStatDialog(kind, computeStats());
      A.qsa("[data-h2a-stat]").forEach(function (btn) {
        var active = btn.getAttribute("data-h2a-stat") === kind;
        btn.setAttribute("aria-expanded", active ? "true" : "false");
        btn.classList.toggle("is-open", active);
      });
    }

    function closeStatDialog() {
      state.statDialogKind = "";
      if (els.statDialog) els.statDialog.hidden = true;
      A.qsa("[data-h2a-stat]").forEach(function (btn) {
        btn.setAttribute("aria-expanded", "false");
        btn.classList.remove("is-open");
      });
    }

    function syncStatusScroll() {
      var bar = document.querySelector("[data-h2a-status]");
      if (!bar) return;
      var max = bar.scrollWidth - bar.clientWidth;
      bar.classList.toggle("is-scrollable", max > 2);
      bar.classList.toggle("is-scroll-end", max <= 2 || bar.scrollLeft >= max - 2);
    }

    function updateStatus() {
      var evs = state.events || [];
      var st = computeStats();
      var step = "就绪", tone = "idle";
      if (state.running) {
        if (state.approvals.length || state.questions.length) { step = "等待你的确认（审批 " + state.approvals.length + " / 提问 " + state.questions.length + "）"; tone = "waiting"; }
        else {
          var last = null;
          for (var i = evs.length - 1; i >= 0; i--) { if (evs[i].type !== "run.start" && evs[i].type !== "turn.start") { last = evs[i]; break; } }
          if (!last) { step = "正在启动…"; tone = "running"; }
          else if (last.type === "auto.retry.scheduled") {
            var arData = last.data || {};
            var arLeft = Math.max(0, Math.ceil(Number(arData.nextAt || 0) - Date.now() / 1000));
            var arWhen = arLeft >= 60 ? (Math.ceil(arLeft / 60) + " 分钟后") : (arLeft + " 秒后");
            step = "等待自动重试（第 " + (arData.attempt || 1) + "/" + (arData.maxAttempts || 6) + " 次，约 " + arWhen + "）";
            tone = "waiting";
          }
          else if (last.type === "auto.resume.scheduled") {
            var rsData = last.data || {};
            var rsLeft = Math.max(0, Math.ceil(Number(rsData.nextAt || 0) - Date.now() / 1000));
            step = "重启恢复：约 " + (rsLeft >= 60 ? (Math.ceil(rsLeft / 60) + " 分钟") : (rsLeft + " 秒")) + "后自动继续";
            tone = "waiting";
          }
          else if (last.type === "auto.resume.started") { step = "正在自动继续…"; tone = "running"; }
          else if (last.type === "tool.call") { step = "正在运行工具：" + String((last.data && last.data.name) || "tool"); tone = "running"; }
          else if (last.type === "tool.result") { step = "正在处理工具结果…"; tone = "running"; }
          else if (last.type === "thinking.message") { step = "正在思考…"; tone = "running"; }
          else if (last.type === "assistant.message") { step = "正在生成回复…"; tone = "running"; }
          else if (last.type === "approval.request" || last.type === "question.request") { step = "等待你的确认…"; tone = "waiting"; }
          else { step = "H2吃白米饭中…"; tone = "running"; }
        }
      } else {
        var lastEnd = null;
        for (var k = evs.length - 1; k >= 0; k--) { if (["run.error", "run.end", "turn.end", "run.cancelled"].indexOf(evs[k].type) >= 0) { lastEnd = evs[k]; break; } }
        if (lastEnd && lastEnd.type === "run.error") { step = "运行失败"; tone = "error"; }
        else if (lastEnd && lastEnd.type === "run.cancelled") { step = "已停止"; tone = "idle"; }
        else if (lastEnd && lastEnd.type === "run.end") {
          var finish = String((lastEnd.data && lastEnd.data.finishReason) || "").toLowerCase();
          if (finish.indexOf("cancel") >= 0) { step = "已停止"; tone = "idle"; }
          else if (finish.indexOf("error") >= 0 || finish.indexOf("fail") >= 0) { step = "运行失败"; tone = "error"; }
          else { step = "已完成"; tone = "ok"; }
        }
        else if (lastEnd && lastEnd.type === "turn.end" && String((lastEnd.data && lastEnd.data.reason) || "").toLowerCase() === "error") { step = "运行失败"; tone = "error"; }
        else if (lastEnd) { step = "已完成"; tone = "ok"; }
        else if (evs.length) { step = "就绪"; tone = "idle"; }
      }
      var elapsedSec = 0;
      if (state.running && !state.runStartTs) {
        // 兜底（旧接口/异常）：用最近一次 run.start 的服务端事件时间锚定，避免刷新从 0 计时。
        for (var rr = evs.length - 1; rr >= 0; rr--) {
          if (evs[rr].type !== "run.start") continue;
          var rs = flowTime(evs[rr]);
          if (rs > 0) state.runStartTs = Date.now() - Math.max(0, (Date.now() / 1000 - rs) * 1000);
          break;
        }
      }
      if (state.running && state.runStartTs) elapsedSec = (Date.now() - state.runStartTs) / 1000;
      else if (state.runEndTs && state.runStartTs) elapsedSec = (state.runEndTs - state.runStartTs) / 1000;
      else if (evs.length) {
        var tt = evs.map(flowTime).filter(function (x) { return x > 0; });
        if (tt.length > 1) elapsedSec = Math.max(0, Math.max.apply(null, tt) - Math.min.apply(null, tt));
      }
      A.qsa("[data-h2a-running-elapsed]").forEach(function (n) { n.textContent = fmtDur(elapsedSec || 0); });
      if (els.statusStep) els.statusStep.textContent = step;
      if (els.statusDot) els.statusDot.className = "status-dot is-" + tone;
      var speedNow = st.rootSpeed || 0;
      if (els.statusProgressLabel) els.statusProgressLabel.textContent = state.autoLoading ? "统计加载中…" : (st.turns + " 轮 " + st.steps + " 步" + (speedNow > 0 ? " · " + Math.round(speedNow) + " tok/s" : ""));
      var grandTok = st.total || 0;
      var ownTok = st.rootTotal || 0;
      var descTok = st.childUsage ? (st.childUsage.total || 0) : 0;
      var usageTotalTxt = grandTok ? (fmtTokenCompact(grandTok) + " tok" + (descTok ? " · 自身 " + fmtTokenCompact(ownTok) + " tok" : "")) : "Token —";
      var cachePct = st.rootHasCache ? fmtCacheHitPct(st.rootCacheHit) : null;
      if (els.statusTokensLabel) els.statusTokensLabel.textContent = state.autoLoading ? "Token 加载中…" : (usageTotalTxt + (cachePct !== null ? " · 缓存命中 " + cachePct + "%" : ""));
      var ctxPctTxt = fmtCtxPct(st.contextPct);
      if (els.statusContextLabel) els.statusContextLabel.textContent = state.autoLoading ? "…" : (ctxPctTxt !== null ? ctxPctTxt : "—");
      if (els.statusContextRing) {
        var ringCirc = 2 * Math.PI * 5.5;
        var ringFill = state.autoLoading ? 0 : (st.contextPct !== null && st.contextPct !== undefined ? Math.max(0, Math.min(100, Number(st.contextPct) || 0)) : 0);
        els.statusContextRing.style.strokeDasharray = (ringCirc * ringFill / 100) + " " + ringCirc;
      }
      if (els.statusElapsed) {
        if (state.running && state.runStartTs) els.statusElapsed.textContent = "已运行 " + fmtDur(elapsedSec);
        else if (state.runEndTs && state.runStartTs) els.statusElapsed.textContent = "本轮 " + fmtDur(elapsedSec);
        else els.statusElapsed.textContent = "";
      }
      if (state.statDialogKind) renderStatDialog(state.statDialogKind, st);
      applyTip(els.statusStep && els.statusStep.parentNode, "当前阶段", step + (tone === "running" ? "；正在执行中，步骤与工具状态会实时更新。" : tone === "waiting" ? "；等待批准或回答后继续。" : ""), "状态：就绪 / H2吃白米饭中 / 运行工具 / 等待确认 / 已完成 / 已停止 / 运行失败");
      applyTip(els.statusElapsed, "本轮用时", "由后端 run_timing 记录起点/结束并锚定；刷新/重启后连续计时，不从 0 重新开始。", "状态栏右侧显示");
      syncStatusScroll();
    }


    function moveCmdk(delta) {
      if (!state.cmdkItems.length) return;
      state.cmdkIndex = (state.cmdkIndex + delta + state.cmdkItems.length) % state.cmdkItems.length;
      A.qsa(".cmdk-item", els.cmdkList).forEach(function (node, idx) {
        node.classList.toggle("is-active", idx === state.cmdkIndex);
      });
      var active = A.qsa(".cmdk-item", els.cmdkList)[state.cmdkIndex];
      if (active && active.scrollIntoView) active.scrollIntoView({ block: "nearest" });
    }

    // --- bindings ---
    if (els.archived) els.archived.addEventListener("change", function () { loadSessions().catch(fail); });
    if (els.search) els.search.addEventListener("input", function () { state.search = els.search.value || ""; renderSessions(); });
    if (els.workspace) els.workspace.addEventListener("change", function () { renderWorkspaces(true); updateConfigSummary(); });
    if (els.workspaceAdd) els.workspaceAdd.addEventListener("click", function () { addWorkspace().catch(fail); });
    if (els.workspaceDefault) els.workspaceDefault.addEventListener("click", function () { setDefaultWorkspace().catch(fail); });
    if (els.rm) els.rm.addEventListener("change", function () { toggleRm().catch(fail); });
    if (els.file) els.file.addEventListener("change", function () { addFiles(els.file.files); els.file.value = ""; });
    if (els.attach) els.attach.addEventListener("click", function () { if (els.file) els.file.click(); });
    if (els.send) els.send.addEventListener("click", function () { send().catch(fail); });
    if (els.stop) els.stop.addEventListener("click", function () { stopRun().catch(fail); });
    if (els.steer) els.steer.addEventListener("click", function () { submitBusy(true).catch(fail); });
    A.qsa("[data-h2a-tab]").forEach(function (btn) {
      btn.addEventListener("click", function () { setActiveTab(btn.getAttribute("data-h2a-tab") || "chat"); });
      btn.addEventListener("keydown", function (ev) {
        if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight" && ev.key !== "Home" && ev.key !== "End") return;
        ev.preventDefault();
        var tabs = A.qsa("[data-h2a-tab]");
        var i = tabs.indexOf(btn);
        var next = ev.key === "Home" ? tabs[0] : ev.key === "End" ? tabs[tabs.length - 1] : tabs[(i + (ev.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
        if (next) { next.click(); next.focus(); }
      });
    });
    if (els.subagentsChip) els.subagentsChip.addEventListener("click", function (event) { event.stopPropagation(); openPopover("subagents"); });
    if (els.jobsChip) els.jobsChip.addEventListener("click", function (event) { event.stopPropagation(); openPopover("jobs"); });
    if (els.lightbox) els.lightbox.addEventListener("click", closeLightbox);
    if (els.panelTrajectory) {
      els.panelTrajectory.addEventListener("input", function (event) {
        var t = event.target;
        if (t && t.getAttribute && t.getAttribute("data-h2a-traj-search")) {
          state.trajQuery = t.value || "";
          if (state.currentView) state.currentView.trajQuery = state.trajQuery;
          updateTrajList();
        }
      });
    }
    document.addEventListener("click", function (event) {
      var target = event.target;
      if (target && target.closest && !target.closest(".chat-popover,[data-h2a-subagents-chip],[data-h2a-jobs-chip],[data-h2a-agent-stat]")) closePopovers();
      if (target && target.closest) {
        var img = target.closest(".md-img,.flow-img");
        if (img) {
          ensureLocalImage(img, function (err, url) {
            if (!err && url) openLightbox(url);
          });
        }
      }
    });
    document.addEventListener("error", function (event) {
      var img = event.target;
      if (!img || img.tagName !== "IMG") return;
      if (!img.classList || !(img.classList.contains("md-img") || img.classList.contains("flow-img"))) return;
      if (!localArtifactPath(img.getAttribute("src") || "")) return;
      ensureLocalImage(img);
    }, true);
    if (els.workspace) els.workspace.addEventListener("change", function () { updateConfigSummary(); renderSessions(); });
    ["preset", "permission", "model", "reasoning"].forEach(function (key) {
      if (els[key]) els[key].addEventListener("change", updateConfigSummary);
    });
    if (els.searchToggle && els.searchWrap) els.searchToggle.addEventListener("click", function (event) {
      event.stopPropagation();
      var show = els.searchWrap.hidden;
      els.searchWrap.hidden = !show;
      if (show && els.search) els.search.focus();
    });
    if (els.viewToggle && els.viewMenu) els.viewToggle.addEventListener("click", function (event) {
      event.stopPropagation();
      closeWorkspaceMoreMenu();
      els.viewMenu.hidden = !els.viewMenu.hidden;
    });
    if (els.workspaceMore) els.workspaceMore.addEventListener("click", function (event) {
      event.stopPropagation();
      toggleWorkspaceMoreMenu();
    });
    document.addEventListener("click", function (event) {
      if (els.viewMenu && !els.viewMenu.hidden && event.target.closest && !event.target.closest("[data-h2a-view-menu],[data-h2a-view-toggle]")) els.viewMenu.hidden = true;
      if (els.workspaceMoreMenu && !els.workspaceMoreMenu.hidden && event.target.closest && !event.target.closest("[data-h2a-workspace-more-menu],[data-h2a-workspace-more]")) closeWorkspaceMoreMenu();
    });
    if (els.plusToggle) els.plusToggle.addEventListener("click", function (event) { event.stopPropagation(); togglePlusMenu(); });
    if (els.modeToggle) els.modeToggle.addEventListener("click", function (event) { event.stopPropagation(); toggleModeMenu(); });
    if (els.wsToggle) els.wsToggle.addEventListener("click", function (event) { event.stopPropagation(); toggleWorkspaceMenu(); });
    if (els.permToggle) els.permToggle.addEventListener("click", function (event) { event.stopPropagation(); togglePermMenu(); });
    if (els.modelToggle) els.modelToggle.addEventListener("click", function (event) { event.stopPropagation(); toggleModelMenu(); });
    window.addEventListener("scroll", function () { if (diffHover.node || diffHover.timer) hideDiffPop(); }, true);
    window.addEventListener("resize", hideDiffPop);
    if (els.branchBtn) els.branchBtn.addEventListener("click", function () { branchSession(null).catch(fail); });
    if (els.exportBtn) els.exportBtn.addEventListener("click", exportMarkdown);
    if (els.cmdkBtn) els.cmdkBtn.addEventListener("click", openCmdk);
    if (els.cmdkScrim) els.cmdkScrim.addEventListener("click", closeCmdk);
    if (els.cmdkInput) {
      els.cmdkInput.addEventListener("input", function () { state.cmdkIndex = 0; renderCmdk(els.cmdkInput.value); });
      els.cmdkInput.addEventListener("keydown", function (event) {
        if (event.key === "ArrowDown") { event.preventDefault(); moveCmdk(1); }
        else if (event.key === "ArrowUp") { event.preventDefault(); moveCmdk(-1); }
        else if (event.key === "Enter") { event.preventDefault(); runCmdk(state.cmdkIndex); }
        else if (event.key === "Escape") { event.preventDefault(); closeCmdk(); }
      });
    }
    A.qsa("[data-h2a-new]").forEach(function (btn) { btn.addEventListener("click", newSession); });
    A.qsa("[data-h2a-config-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function (event) {
        event.stopPropagation();
        setConfig(els.configPop ? els.configPop.hidden : false);
      });
    });
    if (els.configClose) els.configClose.addEventListener("click", function () { setConfig(false); });
    if (els.teamToggle) els.teamToggle.addEventListener("click", function () { setTeam(!(els.teamPanel && !els.teamPanel.hidden)); });
    if (els.teamClose) els.teamClose.addEventListener("click", function () { setTeam(false); });
    if (els.longrunChip) els.longrunChip.addEventListener("click", function (event) { event.stopPropagation(); toggleLongrunDrawer(); });
    if (els.longrunClose) els.longrunClose.addEventListener("click", closeLongrunDrawer);
    if (els.longrunScrim) els.longrunScrim.addEventListener("click", closeLongrunDrawer);
    if (els.longrunRefresh) els.longrunRefresh.addEventListener("click", function () { loadLongrun({ forceRender: true, background: true }); });
    if (els.longrunBody) {
      els.longrunBody.addEventListener("click", handleLongrunBodyClick);
      els.longrunBody.addEventListener("submit", handleLongrunBodySubmit);
      els.longrunBody.addEventListener("toggle", handleLongrunBodyToggle, true);
    }
    if (els.longrunPanel) {
      els.longrunPanel.addEventListener("focusout", function () {
        window.setTimeout(function () {
          if (state.longrun.open && !isLongrunEditing() && state.longrun.pendingRender) {
            state.longrun.pendingRender = false;
            renderLongrunBody(true);
          }
        }, 60);
      });
    }
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && state.active) loadLongrun({ background: true });
    });
    if (els.agentBack) els.agentBack.addEventListener("click", function () { closeAgentView(); });
    if (els.agentClose) els.agentClose.addEventListener("click", function () { closeAgentView(); });
    if (els.agentComposer) els.agentComposer.addEventListener("submit", function (event) {
      event.preventDefault();
      sendAgentMessage("queue").catch(fail);
    });
    if (els.agentSteer) els.agentSteer.addEventListener("click", function () { sendAgentMessage("steer").catch(fail); });
    if (els.agentInput) {
      els.agentInput.addEventListener("input", autoGrowAgentInput);
      els.agentInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
          event.preventDefault();
          sendAgentMessage(event.ctrlKey || event.metaKey ? "steer" : "queue").catch(fail);
        }
      });
    }
    if (els.agentItems) {
      els.agentItems.addEventListener("toggle", function (event) {
        var target = event.target;
        if (target && target.getAttribute && target.getAttribute("data-key")) {
          state.agentView.openKeys[target.getAttribute("data-key")] = target.open;
        }
      }, true);
    }
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape" || !els.agentView || els.agentView.hidden) return;
      if (document.querySelector("[data-h2a-wsp]:not([hidden])")) return;
      if (document.querySelector("[data-h2a-cmdk]:not([hidden])")) return;
      event.preventDefault();
      closeAgentView();
    });
    window.H2ALongrun = {
      open: openLongrunDrawer,
      close: closeLongrunDrawer,
      toggle: toggleLongrunDrawer,
      refresh: function () { return loadLongrun({ forceRender: true, background: true }); },
      isOpen: function () { return !!(els.longrunPanel && !els.longrunPanel.hidden); },
      _test: {
        longrunEventText: longrunEventText, longrunSummary: longrunSummary, longrunWaitCondition: longrunWaitCondition,
        longrunFmtRemainCompact: longrunFmtRemainCompact, longrunStatusMeta: longrunStatusMeta,
        normalizeLongrunPayload: normalizeLongrunPayload
      }
    };
    window.H2AAgentView = {
      open: openAgentView,
      close: function () { closeAgentView(); },
      showDetail: showAgentDetail,
      send: sendAgentMessage,
      isOpen: function () { return !!(els.agentView && !els.agentView.hidden); },
      _test: {
        agentHash32: agentHash32, agentItemKeys: agentItemKeys, agentItemSignature: agentItemSignature,
        agentEffectiveRunning: agentEffectiveRunning, agentTokenTotal: agentTokenTotal,
        computeTeamTokenTotals: computeTeamTokenTotals, reconcilePendingList: reconcilePendingList,
        agentJobIsRunning: agentJobIsRunning, scopeLabel: scopeLabel
      }
    };
    if (els.teamScrim) els.teamScrim.addEventListener("click", function () { setTeam(false); });
    document.addEventListener("pointerdown", function (event) {
      if (!state.renaming) return;
      var input = document.querySelector("[data-h2a-rename-input]");
      if (input && (event.target === input || input.contains(event.target))) return;
      commitRename(true);
    }, true);
    document.addEventListener("click", function (event) {
      if (els.configPop && !els.configPop.hidden) {
        var inside = els.configPop.contains(event.target);
        var trigger = event.target.closest ? event.target.closest("[data-h2a-config-toggle]") : null;
        if (!inside && !trigger) setConfig(false);
      }
      if (state.slashOpen && els.slashMenu && !els.slashMenu.contains(event.target) && event.target !== els.input) closeSlash();
      var inMenu = event.target.closest ? event.target.closest(".composer-menu") : null;
      var onTrigger = event.target.closest ? event.target.closest("[data-h2a-plus-toggle],[data-h2a-perm-toggle],[data-h2a-model-toggle],[data-h2a-mode-toggle],[data-h2a-ws-toggle],[data-h2a-config-toggle]") : null;
      if (!inMenu && !onTrigger) closeComposerMenus();
      if (state.atOpen && els.atMenu && !els.atMenu.contains(event.target) && event.target !== els.input) closeAtMenu();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        setConfig(false); setTeam(false); closeLongrunDrawer(); closeSlash(); closeAtMenu(); closeComposerMenus();
        closePopovers(); closeLightbox(); closeCmdk(); closeDiffDrawer(); closeWorkspaceMoreMenu();
      }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (els.cmdk && !els.cmdk.hidden) closeCmdk(); else openCmdk();
      } else if ((event.metaKey || event.ctrlKey) && event.shiftKey && event.key.toLowerCase() === "o") {
        event.preventDefault();
        newSession();
      }
    });
    if (els.input) {
      els.input.addEventListener("input", function () { autoGrow(); updateSlash(); updateAtMenu(); saveDraftNow(); });
      els.input.addEventListener("blur", saveDraftNow);
      els.input.addEventListener("keydown", function (event) {
        if (state.atOpen) {
          if (event.key === "ArrowDown") { event.preventDefault(); moveAt(1); return; }
          if (event.key === "ArrowUp") { event.preventDefault(); moveAt(-1); return; }
          if (event.key === "Tab" || (event.key === "Enter" && !event.shiftKey && !event.isComposing)) {
            event.preventDefault();
            var tok = atToken();
            if (tok) runAtItem(state.atItems[state.atIndex], tok);
            return;
          }
          if (event.key === "Escape") { event.preventDefault(); closeAtMenu(); return; }
        }
        if (state.slashOpen) {
          if (event.key === "ArrowDown") { event.preventDefault(); moveSlash(1); return; }
          if (event.key === "ArrowUp") { event.preventDefault(); moveSlash(-1); return; }
          if (event.key === "Tab" || (event.key === "Enter" && !event.shiftKey && !event.isComposing)) {
            event.preventDefault();
            var chosen = state.slashItems[state.slashIndex];
            if (chosen && chosen.insert) {
              closeSlash();
              els.input.value = chosen.cmd + " ";
              autoGrow();
              return;
            }
            runSlash(chosen);
            return;
          }
          if (event.key === "Escape") { event.preventDefault(); closeSlash(); return; }
        }
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
          if (isTouchLayout()) return;
          event.preventDefault();
          send().catch(fail);
        }
      });
      els.input.addEventListener("paste", function (event) {
        var data = event.clipboardData;
        if (!data) return;
        var files = [];
        var items = data.items || [];
        for (var i = 0; i < items.length; i++) {
          var item = items[i];
          if (!item || item.kind !== "file" || !item.getAsFile) continue;
          var file = item.getAsFile();
          if (file) files.push(file);
        }
        if (!files.length) files = Array.prototype.slice.call(data.files || []);
        if (!files.length) return;
        event.preventDefault();
        addFiles(files);
      });
    }
    [els.preset, els.permission, els.model, els.reasoning].forEach(function (sel) {
      if (sel) sel.addEventListener("change", updateConfigSummary);
    });
    if (els.team) els.team.addEventListener("change", updateConfigSummary);
    [els.preset, els.permission, els.model, els.reasoning, els.team, els.workspace].forEach(function (sel) {
      if (sel) sel.addEventListener("change", function () {
        rememberComposerDefaults();
        if (state.active && (sel === els.permission || sel === els.model || sel === els.reasoning || sel === els.team)) syncActiveConfig();
        if (sel !== els.permission) scheduleLaneWarm(450);
      });
    });
    if (els.messages) {
      els.messages.addEventListener("toggle", function (event) {
        var target = event.target;
        if (target && target.getAttribute && target.getAttribute("data-key")) {
          state.openTools[target.getAttribute("data-key")] = target.open;
        }
      }, true);
    }
    if (els.chatShell) {
      var dragDepth = 0;
      els.chatShell.addEventListener("dragenter", function (event) {
        event.preventDefault();
        dragDepth += 1;
        if (els.drop) els.drop.hidden = false;
      });
      els.chatShell.addEventListener("dragover", function (event) { event.preventDefault(); });
      els.chatShell.addEventListener("dragleave", function (event) {
        event.preventDefault();
        dragDepth = Math.max(0, dragDepth - 1);
        if (dragDepth === 0 && els.drop) els.drop.hidden = true;
      });
      els.chatShell.addEventListener("drop", function (event) {
        event.preventDefault();
        dragDepth = 0;
        if (els.drop) els.drop.hidden = true;
        if (event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files.length) addFiles(event.dataTransfer.files);
      });
      if (els.composer) els.composer.addEventListener("dragover", function () { if (els.composer) els.composer.classList.add("is-dragover"); });
      if (els.composer) els.composer.addEventListener("dragleave", function () { if (els.composer) els.composer.classList.remove("is-dragover"); });
      if (els.composer) els.composer.addEventListener("drop", function () { if (els.composer) els.composer.classList.remove("is-dragover"); });
    }

    A.qsa("[data-h2a-stat]").forEach(function (btn) {
      btn.addEventListener("click", function (event) {
        event.stopPropagation();
        var kind = btn.getAttribute("data-h2a-stat");
        if (state.statDialogKind === kind) { closeStatDialog(); return; }
        openStatDialog(kind, btn);
      });
    });
    document.addEventListener("pointerdown", function (event) {
      var turnDlg = document.querySelector("[data-h2a-turn-usage-dialog]");
      if (turnDlg && event.target && !turnDlg.contains(event.target) && !(event.target.closest && event.target.closest("[data-h2a-turn-usage]"))) closeTurnUsage();
      if (!state.statDialogKind) return;
      var dlg = els.statDialog;
      if (dlg && (event.target === dlg || dlg.contains(event.target))) return;
      if (event.target && event.target.closest && event.target.closest("[data-h2a-stat]")) return;
      closeStatDialog();
    }, true);
    document.addEventListener("click", function (event) {
      var turnDlg = document.querySelector("[data-h2a-turn-usage-dialog]");
      if (turnDlg && event.target && !turnDlg.contains(event.target) && !(event.target.closest && event.target.closest("[data-h2a-turn-usage]"))) closeTurnUsage();
      if (!state.statDialogKind) return;
      var dlg = els.statDialog;
      if (dlg && (event.target === dlg || dlg.contains(event.target))) return;
      if (event.target && event.target.closest && event.target.closest("[data-h2a-stat]")) return;
      closeStatDialog();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      if (state.turnUsageTrigger) closeTurnUsage();
      if (state.statDialogKind) closeStatDialog();
    });
    window.addEventListener("resize", function () {
      syncStatusScroll();
      var turnDlg = document.querySelector("[data-h2a-turn-usage-dialog]");
      if (turnDlg && state.turnUsageTrigger) positionDialogAbove(turnDlg, state.turnUsageTrigger);
      if (!state.statDialogKind) return;
      var btn = document.querySelector('[data-h2a-stat="' + state.statDialogKind + '"]');
      if (btn) positionStatDialog(btn);
    });
    (function () {
      var statusBar = document.querySelector("[data-h2a-status]");
      if (statusBar) statusBar.addEventListener("scroll", syncStatusScroll, { passive: true });
    })();
    document.addEventListener("click", function (event) {
      var a = event.target && event.target.closest ? event.target.closest("a[href]") : null;
      if (!a || !a.closest("[data-h2a-messages],[data-h2a-artifact-body]")) return;
      if (a.hasAttribute("download")) return;
      var local = localArtifactPath(a.getAttribute("href"));
      if (!local) return;
      event.preventDefault();
      event.stopPropagation();
      openSideArtifact(local, a);
    }, true);
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && state.artifactOpenPath) {
        event.preventDefault();
        event.stopPropagation();
        closeArtifactPreview();
      }
    }, true);
    setBusy(false);
    syncInputHints();
    window.addEventListener("resize", syncInputHints);
    window.addEventListener("resize", function () { if (els.configPop && !els.configPop.hidden) positionConfigPop(); });
    window.addEventListener("resize", function () { if (els.turnRail && !els.turnRail.hidden) { positionTurnRail(); syncTurnRailActive(false); } });
    window.addEventListener("pagehide", saveDraftNow);
    window.addEventListener("beforeunload", saveDraftNow);
    window.addEventListener("pagehide", flushComposerDefaultsOnHide);
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "hidden") flushComposerDefaultsOnHide();
    });
    if (els.scroll) {
      var bottomRaf = 0;
      els.scroll.addEventListener("scroll", function () {
        if (bottomRaf) return;
        bottomRaf = window.requestAnimationFrame(function () {
          bottomRaf = 0;
          var near = isNearBottom();
          state.followTail = near;
          if (near) state.hasNewAway = false;
          updateToBottom();
          syncTurnRailActive(false);
        });
      }, { passive: true });
      els.scroll.addEventListener("wheel", function (ev) {
        state.pinnedTurn = null;
        if ((state.activeTab || "chat") !== "chat" || ev.deltaY >= 0) return;
        if (els.scroll.scrollTop <= 80 && state.hasEarlier && !state.loadingEarlier && !state.loadingAll) {
          loadEarlierEvents({ preserve: true }).catch(fail);
        }
      }, { passive: true });
      els.scroll.addEventListener("touchmove", function () {
        state.pinnedTurn = null;
        if ((state.activeTab || "chat") !== "chat") return;
        if (els.scroll.scrollTop <= 60 && state.hasEarlier && !state.loadingEarlier && !state.loadingAll) {
          loadEarlierEvents({ preserve: true }).catch(fail);
        }
      }, { passive: true });
      els.scroll.addEventListener("pointerdown", function () { state.pinnedTurn = null; }, { passive: true });
      els.scroll.addEventListener("keydown", function () { state.pinnedTurn = null; });
    }
    if (els.toBottom) els.toBottom.addEventListener("click", function () {
      state.hasNewAway = false;
      scrollBottom(true);
      window.setTimeout(updateToBottom, 420);
    });
    window.addEventListener("popstate", function () {
      if (window.location.pathname !== "/") return;
      var params = new URLSearchParams(window.location.search);
      var sid = params.get("session") || "";
      var tab = normalizeTab(params.get("tab") || (sid ? (readStore(tabStoreKey(sid)) || "chat") : "chat"));
      if (!sid) {
        if (state.active) {
          resetActive();
          writeStore("h2a.activeSession", "");
          syncRoute();
        }
        return;
      }
      if (!state.active || state.active.id !== sid) openSession(sid, { tab: tab }).catch(fail);
      else if (state.activeTab !== tab) setActiveTab(tab);
    });
    if (els.sideToggle) els.sideToggle.addEventListener("click", toggleSidebar);
    if (els.sideClose) els.sideClose.addEventListener("click", closeSidebar);
    if (els.sideDiagRefresh) els.sideDiagRefresh.addEventListener("click", function () { renderSideDiagnostics(true); });
    if (els.terminalForm) els.terminalForm.addEventListener("submit", function (event) {
      event.preventDefault();
      runTerminalCommand();
    });
    if (els.terminalClear) els.terminalClear.addEventListener("click", clearTerminal);
    (els.sideTabs || []).forEach(function (btn) {
      btn.addEventListener("click", function () { setSideTab(btn.getAttribute("data-h2a-side-tab")); });
      btn.addEventListener("keydown", function (event) {
        if (["ArrowLeft", "ArrowRight", "Home", "End"].indexOf(event.key) < 0) return;
        event.preventDefault();
        var tabs = els.sideTabs || [];
        var index = tabs.indexOf(btn);
        if (index < 0) return;
        var next = index;
        if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
        else if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
        else if (event.key === "Home") next = 0;
        else if (event.key === "End") next = tabs.length - 1;
        var target = tabs[next];
        if (target) {
          setSideTab(target.getAttribute("data-h2a-side-tab"));
          target.focus();
        }
      });
    });
    initSidebar();
    fillStarters();
    renderHero();
    updateConfigSummary();
    updateHeader();
    loadInitial().catch(fail).finally(function () {
      if (!state.sidebarTimer) {
        state.sidebarTimer = window.setInterval(refreshSidebarQuiet, 3000);
      }
      refreshSidebarQuiet();
      scheduleLaneWarm(350);
      if (!state.laneKeepaliveTimer) {
        // 页面可见期间每 8 分钟续触当前配置的 DSH 泳道，避免 15 分钟空闲回收导致新对话冷启动。
        state.laneKeepaliveTimer = window.setInterval(function () {
          if (!document.hidden) scheduleLaneWarm(0);
        }, 480000);
      }
    });
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) {
        refreshSidebarQuiet();
        scheduleLaneWarm(200);
      }
    });
    window.addEventListener("focus", function () {
      refreshSidebarQuiet();
      scheduleLaneWarm(200);
    });
  });
})();

/* DSH-like resizable conversation width axis (active session drag handles; composer follows).
   Source of defaults: DSH ConversationWidthControls (min 640, edge budget 176, default 64% capped 680..920,
   composer card = content + 32px). Preference persisted in localStorage. */
(function () {
  "use strict";
  function ready(cb) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", cb);
    else cb();
  }
  ready(function () {
    var shell = document.querySelector(".chat-shell");
    if (!shell) return;
    var handles = Array.prototype.slice.call(document.querySelectorAll("[data-chat-width-handle]"));
    if (!handles.length) return;
    var KEY = "h2a.conversation.contentWidth";
    var MIN = 640;
    var EDGE_BUDGET = 176;
    var DEFAULT_MIN = 680;
    var DEFAULT_MAX = 880;
    function readPref() {
      try {
        var raw = window.localStorage.getItem(KEY);
        if (raw === null) return null;
        var value = Number(raw);
        return Number.isFinite(value) && value > 0 ? value : null;
      } catch (err) { return null; }
    }
    function storePref(width) {
      try { window.localStorage.setItem(KEY, String(Math.round(width))); } catch (err) { /* ignore */ }
    }
    function clearPref() {
      try { window.localStorage.removeItem(KEY); } catch (err) { /* ignore */ }
    }
    function columnWidth() { return shell.clientWidth || window.innerWidth || 1160; }
    function maxWidth(col) { return Math.max(MIN, col - EDGE_BUDGET); }
    function resolve(col, pref) {
      if (pref !== null && pref !== undefined) return Math.min(Math.max(pref, MIN), maxWidth(col));
      return Math.min(maxWidth(col), Math.max(DEFAULT_MIN, Math.min(col * 0.64, DEFAULT_MAX)));
    }
    function paint(width) {
      var col = columnWidth();
      var w = resolve(col, width);
      shell.style.setProperty("--h2a-chat-content-width", Math.round(w) + "px");
      handles.forEach(function (handle) {
        handle.setAttribute("aria-valuemin", String(MIN));
        handle.setAttribute("aria-valuemax", String(Math.round(maxWidth(col))));
        handle.setAttribute("aria-valuenow", String(Math.round(w)));
        handle.setAttribute("aria-valuetext", "会话宽度 " + Math.round(w) + " 像素（最小 " + MIN + "，最大 " + Math.round(maxWidth(col)) + "）");
      });
      return w;
    }
    function publish() { return paint(readPref()); }
    function commit(width) {
      var resolved = Math.round(resolve(columnWidth(), width));
      storePref(resolved);
      paint(resolved);
      return resolved;
    }
    handles.forEach(function (handle) {
      var side = handle.getAttribute("data-chat-width-handle") || "right";
      var dragging = false;
      var originX = 0;
      var latestX = 0;
      var base = 0;
      var raf = 0;
      function outwardWidth() {
        var dx = latestX - originX;
        var outward = side === "right" ? dx : -dx;
        return base + outward * 2;
      }
      function handleMove(ev) {
        if (!dragging) return;
        latestX = ev.clientX;
        var box = handle.getBoundingClientRect();
        var y = Math.max(0, Math.min(box.height, ev.clientY - box.top));
        handle.style.setProperty("--h2a-width-handle-y", Math.round(y) + "px");
        if (raf) return;
        raf = window.requestAnimationFrame(function () {
          raf = 0;
          if (dragging) paint(outwardWidth());
        });
      }
      function stop(commitValue) {
        if (!dragging) return;
        dragging = false;
        handle.removeAttribute("data-dragging");
        if (raf) { window.cancelAnimationFrame(raf); raf = 0; }
        window.removeEventListener("pointermove", handleMove);
        window.removeEventListener("pointerup", handleUp);
        window.removeEventListener("pointercancel", handleCancel);
        if (commitValue && latestX !== originX) commit(outwardWidth());
        else publish();
      }
      function handleUp() { stop(true); }
      function handleCancel() { stop(false); }
      handle.addEventListener("pointerdown", function (ev) {
        if (ev.button !== 0) return;
        ev.preventDefault();
        dragging = true;
        originX = latestX = ev.clientX;
        base = resolve(columnWidth(), readPref());
        handle.setAttribute("data-dragging", "");
        try { handle.setPointerCapture(ev.pointerId); } catch (err) { /* ignore */ }
        window.addEventListener("pointermove", handleMove);
        window.addEventListener("pointerup", handleUp);
        window.addEventListener("pointercancel", handleCancel);
      });
      handle.addEventListener("dblclick", function (ev) {
        ev.preventDefault();
        clearPref();
        publish();
      });
      handle.addEventListener("keydown", function (ev) {
        if (ev.key === "Home" || ev.key === "0") { ev.preventDefault(); clearPref(); publish(); return; }
        if (ev.key === "End") { ev.preventDefault(); commit(resolve(columnWidth(), null) === maxWidth(columnWidth()) ? maxWidth(columnWidth()) : maxWidth(columnWidth())); return; }
        var dir = ev.key === "ArrowRight" ? 1 : ev.key === "ArrowLeft" ? -1 : 0;
        if (!dir) return;
        ev.preventDefault();
        var current = resolve(columnWidth(), readPref());
        commit(current + dir * (ev.shiftKey ? 80 : 40));
      });
      function activeWheelTarget() {
        var chatScroll = document.querySelector("[data-h2a-scroll]");
        if (chatScroll && !chatScroll.hidden && chatScroll.offsetParent !== null) return chatScroll;
        var panels = document.querySelectorAll(".chat-panel:not([hidden])");
        for (var i = 0; i < panels.length; i++) {
          var panel = panels[i];
          if (panel && panel.offsetParent !== null && panel.scrollHeight > panel.clientHeight + 1) return panel;
        }
        return panels && panels.length ? panels[0] : null;
      }
      handle.addEventListener("wheel", function (ev) {
        if (ev.ctrlKey || !ev.deltaY) return;
        var scroller = activeWheelTarget();
        if (!scroller) return;
        ev.preventDefault();
        scroller.scrollBy({ top: ev.deltaY });
      }, { passive: false });
    });
    publish();
    if (window.ResizeObserver) {
      try { new ResizeObserver(function () { publish(); }).observe(shell); } catch (err) { /* ignore */ }
    }
    window.addEventListener("resize", function () { publish(); });
  });
})();

/* 会话右侧栏宽度：拖动 / 方向键 / 双击恢复默认，宽度写入 localStorage。 */
(function () {
  "use strict";

  function ready(cb) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", cb);
    else cb();
  }

  ready(function () {
    var side = document.querySelector(".chat-side");
    var handle = document.querySelector("[data-h2a-side-resizer]");
    if (!side || !handle) return;
    var layout = side.closest(".chat-layout") || side.parentElement;
    if (!layout) return;
    var KEY = "h2a.sideWidth";
    var MIN = 320;
    var MAX = 760;
    var CHAT_MIN = 420;
    var OVERLAY_MAX = 1100;

    function readPref() {
      try {
        var raw = window.localStorage.getItem(KEY);
        if (raw === null) return null;
        var value = Number(raw);
        return Number.isFinite(value) && value > 0 ? value : null;
      } catch (err) { return null; }
    }
    function writePref(width) {
      try { window.localStorage.setItem(KEY, String(Math.round(width))); } catch (err) { /* ignore */ }
    }
    function clearPref() {
      try { window.localStorage.removeItem(KEY); } catch (err) { /* ignore */ }
    }
    function bounds() {
      var max = MAX;
      if (window.innerWidth <= OVERLAY_MAX) {
        max = Math.min(MAX, Math.floor(window.innerWidth * 0.92));
      } else {
        var layoutWidth = layout.getBoundingClientRect().width || window.innerWidth || 1440;
        max = Math.min(MAX, Math.floor(layoutWidth - CHAT_MIN));
      }
      if (!Number.isFinite(max)) max = MIN;
      return { min: MIN, max: Math.max(MIN, max) };
    }
    function clamp(width, box) {
      return Math.min(box.max, Math.max(box.min, width));
    }
    function measure() {
      var width = side.getBoundingClientRect().width;
      if (width > 0) return width;
      var pref = readPref();
      if (pref !== null) return clamp(pref, bounds());
      try {
        width = parseFloat(window.getComputedStyle(side).width) || 0;
      } catch (err) {
        width = 0;
      }
      return width > 0 ? clamp(width, bounds()) : Math.min(bounds().max, 420);
    }
    function syncAria(width) {
      var box = bounds();
      var actual = width > 0 ? width : measure();
      handle.setAttribute("aria-valuemin", String(box.min));
      handle.setAttribute("aria-valuemax", String(Math.round(box.max)));
      handle.setAttribute("aria-valuenow", String(Math.round(actual)));
      handle.setAttribute("aria-valuetext", "侧栏宽度 " + Math.round(actual) + " 像素");
    }
    function setWidth(rawWidth) {
      var box = bounds();
      var width = rawWidth === null || rawWidth === undefined ? null : Math.round(clamp(rawWidth, box));
      if (width === null) layout.style.removeProperty("--h2a-side-width");
      else layout.style.setProperty("--h2a-side-width", width + "px");
      syncAria(width === null ? measure() : width);
      return width;
    }
    function publish() {
      var pref = readPref();
      return pref === null ? setWidth(null) : setWidth(pref);
    }
    function stepTo(width) {
      var next = setWidth(width);
      if (next !== null) writePref(next);
    }
    var dragging = false;
    var moved = false;
    var originX = 0;
    var baseWidth = 0;
    var latestWidth = 0;
    var raf = 0;

    function paintDrag() {
      raf = 0;
      if (!dragging) return;
      setWidth(latestWidth);
    }
    function handleMove(ev) {
      if (!dragging) return;
      var box = bounds();
      var next = clamp(baseWidth + (originX - ev.clientX), box);
      if (Math.abs(next - baseWidth) >= 1) moved = true;
      latestWidth = next;
      if (raf) return;
      raf = window.requestAnimationFrame(paintDrag);
    }
    function handleUp() { endDrag(true); }
    function handleCancel() { endDrag(false); }
    function endDrag(commit) {
      if (!dragging) return;
      dragging = false;
      if (raf) { window.cancelAnimationFrame(raf); raf = 0; }
      window.removeEventListener("pointermove", handleMove);
      window.removeEventListener("pointerup", handleUp);
      window.removeEventListener("pointercancel", handleCancel);
      document.body.classList.remove("is-resizing-side");
      handle.removeAttribute("data-dragging");
      if (commit && moved) {
        var width = clamp(latestWidth, bounds());
        writePref(width);
        setWidth(width);
      } else {
        publish();
      }
    }
    handle.addEventListener("pointerdown", function (ev) {
      if (dragging) return;
      if (typeof ev.button === "number" && ev.button !== 0) return;
      if (window.innerWidth <= 900) return;
      dragging = true;
      moved = false;
      originX = ev.clientX;
      baseWidth = measure();
      latestWidth = baseWidth;
      document.body.classList.add("is-resizing-side");
      handle.setAttribute("data-dragging", "1");
      window.addEventListener("pointermove", handleMove);
      window.addEventListener("pointerup", handleUp);
      window.addEventListener("pointercancel", handleCancel);
      if (ev.preventDefault) ev.preventDefault();
    });
    handle.addEventListener("dblclick", function () {
      clearPref();
      publish();
    });
    handle.addEventListener("keydown", function (ev) {
      var box = bounds();
      var current = clamp(measure(), box);
      var next = null;
      if (ev.key === "ArrowLeft") next = current + (ev.shiftKey ? 80 : 40);
      else if (ev.key === "ArrowRight") next = current - (ev.shiftKey ? 80 : 40);
      else if (ev.key === "Home") next = box.min;
      else if (ev.key === "End") next = box.max;
      if (next === null) return;
      ev.preventDefault();
      stepTo(next);
    });
    window.addEventListener("resize", function () {
      if (dragging) return;
      var pref = readPref();
      if (pref === null) {
        layout.style.removeProperty("--h2a-side-width");
        syncAria();
      } else {
        setWidth(pref);
      }
    });
    if (window.ResizeObserver) {
      try {
        new window.ResizeObserver(function () {
          if (dragging) return;
          var pref = readPref();
          if (pref === null) syncAria();
          else setWidth(pref);
        }).observe(layout);
      } catch (err) { /* ignore */ }
    }
    publish();
  });
})();
