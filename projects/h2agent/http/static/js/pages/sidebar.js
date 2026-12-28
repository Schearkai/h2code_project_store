/* h2agent non-chat sidebar: workspace/session tree shared by plugins, settings, automations, usage,
   projects, system and account pages. The chat page uses h2agent.js instead (this script self-disables). */
(function () {
  "use strict";
  function ready(cb) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", cb);
    else cb();
  }
  ready(function () {
    var A = window.H2A;
    if (!A) return;
    if (document.body.classList.contains("page-chat")) return;
    if (window.__H2A_SIDEBAR_JS__) return;
    var tree = document.querySelector("[data-h2a-sessions]");
    if (!tree) return;
    window.__H2A_SIDEBAR_JS__ = true;
    var state = {
      workspaces: [], sessions: [], archived: false, search: "", wsOpen: {},
      activeId: "", loading: false, error: "", loadingAll: false, ready: false, sig: "",
      wsSeq: 0, reloadQueued: false
    };
    try { state.activeId = window.localStorage.getItem("h2a.activeSession") || ""; } catch (e) { state.activeId = ""; }
    var els = {
      searchToggle: document.querySelector("[data-h2a-search-toggle]"),
      searchWrap: document.querySelector("[data-h2a-search-wrap]"),
      search: document.querySelector("[data-h2a-search]"),
      viewToggle: document.querySelector("[data-h2a-view-toggle]"),
      viewMenu: document.querySelector("[data-h2a-view-menu]"),
      archived: document.querySelector("[data-h2a-archived]"),
      defaultBtn: document.querySelector("[data-h2a-workspace-default]"),
      addBtn: document.querySelector("[data-h2a-workspace-add]"),
      workspaceMore: document.querySelector("[data-h2a-workspace-more]"),
      workspaceMoreMenu: document.querySelector("[data-h2a-workspace-more-menu]"),
      workspaceMoreList: document.querySelector("[data-h2a-workspace-more-list]")
    };
    function clearActive() {
      try { window.localStorage.removeItem("h2a.activeSession"); } catch (e) { /* ignore */ }
    }
    function toast(message, tone) { if (A.toast) A.toast(message, tone || "info"); }
    function wsName(ws) { return ws.name || ws.display_path || "工作区"; }
    function goNew(wsId) {
      clearActive();
      window.location.href = wsId ? ("/?ws=" + encodeURIComponent(wsId)) : "/";
    }
    function openSession(sess) {
      window.location.href = "/?session=" + encodeURIComponent(sess.id);
    }

    function sessionNode(sess, ws) {
      var item = A.el("div", "session-item" + (sess.id === state.activeId ? " is-active" : ""));
      item.setAttribute("role", "button");
      item.tabIndex = 0;
      item.setAttribute("data-h2a-session-id", sess.id || "");
      item.appendChild(A.icon("message", "session-ico"));
      var main = A.el("div", "session-main");
      main.appendChild(A.el("div", "session-title", sess.title || "新会话"));
      var meta = A.el("div", "session-meta");
      var dot = A.el("span", "dot" + (sess.status === "running" ? " is-running" : sess.status === "error" ? " is-error" : ""));
      meta.appendChild(dot);
      meta.appendChild(A.el("span", "", (sess.preset || "standard") + " · " + (sess.model || "")));
      if (A.fmtShort) meta.appendChild(A.el("span", "", A.fmtShort(sess.updated_at || sess.created_at)));
      main.appendChild(meta);
      item.appendChild(main);
      item.setAttribute("data-tip-title", sess.title || "新会话");
      item.setAttribute("data-tip-desc", "工作区：" + wsName(ws) + " · 状态：" + (sess.status || "—") + (sess.archived ? " · 已归档" : ""));
      item.addEventListener("click", function () { openSession(sess); });
      item.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); openSession(sess); }
      });
      return item;
    }

    function render() {
      if (els.workspaceMoreMenu && !els.workspaceMoreMenu.hidden) renderWorkspaceMoreMenu();
      A.clear(tree);
      if (state.loading && !state.workspaces.length) {
        tree.appendChild(A.el("div", "session-empty", "正在加载工作区…"));
        return;
      }
      if (state.error) {
        tree.appendChild(A.el("div", "session-empty", "加载工作区失败：" + state.error));
        return;
      }
      var workspaces = state.workspaces || [];
      if (!workspaces.length) {
        tree.appendChild(A.el("div", "session-empty", "还没有工作区；点击 + 添加工作区"));
        return;
      }
      var needle = String(state.search || "").trim().toLowerCase();
      var activeSess = null;
      (state.sessions || []).forEach(function (s) { if (s.id === state.activeId) activeSess = s; });
      var activeWs = activeSess && workspaces.some(function (w) { return w.id === activeSess.workspace_id; }) ? activeSess.workspace_id : "";
      var defaultWs = workspaces.filter(function (w) { return w.default; })[0] || workspaces[0];
      var currentWs = activeWs || (defaultWs ? defaultWs.id : "");
      var list = (state.sessions || []).filter(function (sess) {
        if (!needle) return true;
        return (String(sess.title || "") + " " + String(sess.model || "") + " " + String(sess.preset || "") + " " + String(sess.id || "")).toLowerCase().indexOf(needle) >= 0;
      });
      var byWs = {};
      list.forEach(function (sess) {
        var key = workspaces.some(function (w) { return w.id === sess.workspace_id; }) ? sess.workspace_id : "";
        if (!key) {
          var match = workspaces.filter(function (w) { return w.path && w.path === sess.workspace_path; })[0] || workspaces[0];
          key = match ? match.id : "";
        }
        (byWs[key] = byWs[key] || []).push(sess);
      });
      var rendered = 0;
      workspaces.forEach(function (ws) {
        var sessions = byWs[ws.id] || [];
        if (needle && !sessions.length) return;
        rendered += 1;
        var stored = state.wsOpen[ws.id];
        var open = needle ? true : (stored !== undefined ? !!stored : (ws.id === currentWs || ws.id === activeWs || !!ws.default));
        var node = A.el("div", "ws-node" + (open ? " is-open" : "") + (ws.id === currentWs ? " is-current" : ""));
        var head = A.el("div", "ws-node-head");
        head.setAttribute("role", "button");
        head.tabIndex = 0;
        head.appendChild(A.icon("chevron-right", "ws-chev"));
        head.appendChild(A.icon(open ? "folder-open" : "folder", "ws-ico"));
        head.appendChild(A.el("span", "ws-name", wsName(ws)));
        head.setAttribute("data-tip-title", wsName(ws));
        head.setAttribute("data-tip-desc", "路径：" + (ws.display_path || "—") + (ws.scope === "global" ? " · 全局" : "") + (ws.writable === false ? " · 只读" : ""));
        head.setAttribute("data-tip-meta", "会话 " + sessions.length + " 个" + (ws.default ? " · 默认工作区" : "") + (ws.id === currentWs ? " · 当前工作区" : ""));
        var addBtn = A.el("button", "ws-new");
        addBtn.type = "button";
        addBtn.title = "用此工作区新建会话";
        addBtn.setAttribute("aria-label", "用此工作区新建会话");
        addBtn.appendChild(A.icon("plus", ""));
        addBtn.addEventListener("click", function (ev) { ev.stopPropagation(); goNew(ws.id); });
        head.appendChild(addBtn);
        head.addEventListener("click", function () {
          state.wsOpen[ws.id] = !open;
          render();
        });
        head.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); head.click(); }
        });
        node.appendChild(head);
        if (open) {
          var kids = A.el("div", "ws-sessions");
          var newRow = A.el("button", "ws-session-new");
          newRow.type = "button";
          newRow.appendChild(A.icon("plus", ""));
          newRow.appendChild(A.el("span", "", "新会话"));
          newRow.addEventListener("click", function () { goNew(ws.id); });
          kids.appendChild(newRow);
          if (!sessions.length) kids.appendChild(A.el("div", "ws-empty", needle ? "没有匹配的会话" : "还没有会话"));
          sessions.forEach(function (sess) { kids.appendChild(sessionNode(sess, ws)); });
          node.appendChild(kids);
        }
        tree.appendChild(node);
      });
      if (needle && !rendered) {
        tree.appendChild(A.el("div", "session-empty", "没有匹配的会话；试试标题、模型、模式或会话 id"));
      }
    }

    async function loadAll(options) {
      var silent = !!(options && options.silent);
      if (state.loadingAll) {
        if (!silent) state.reloadQueued = true;
        return;
      }
      if (silent && document.hidden) return;
      state.loadingAll = true;
      var changed = false;
      var archived = !!state.archived;
      var seq = state.wsSeq || 0;
      if (!silent) {
        state.loading = true;
        render();
      }
      try {
        var data = await Promise.all([
          A.get("/api/workspaces"),
          A.get("/api/sessions" + (archived ? "?archived=1" : ""))
        ]);
        if (archived === !!state.archived && seq === (state.wsSeq || 0)) {
          var workspaces = data[0].workspaces || [];
          var sessions = data[1].sessions || [];
          var sig = JSON.stringify([workspaces, sessions]);
          if (!(silent && state.ready && sig === state.sig)) {
            if (state.ready) {
              var known = {};
              (state.workspaces || []).forEach(function (w) { known[w.id] = true; });
              workspaces.forEach(function (w) { if (!known[w.id]) state.wsOpen[w.id] = true; });
            }
            state.workspaces = workspaces;
            state.sessions = sessions;
            state.sig = sig;
            state.ready = true;
            changed = true;
          }
          state.error = "";
        }
      } catch (err) {
        if (!silent || !(state.workspaces || []).length) {
          state.error = (err && err.message) || "请求失败";
          changed = true;
        }
      } finally {
        state.loadingAll = false;
        state.loading = false;
        if (!silent || changed) render();
        if (state.reloadQueued) {
          state.reloadQueued = false;
          loadAll();
        }
      }
    }

    async function loadSessions() {
      try {
        var data = await A.get("/api/sessions" + (state.archived ? "?archived=1" : ""));
        state.sessions = data.sessions || [];
        state.sig = JSON.stringify([state.workspaces || [], state.sessions]);
        state.error = "";
      } catch (err) {
        state.error = (err && err.message) || "请求失败";
      }
      render();
    }

    async function setDefaultWs() {
      if (els.viewMenu) els.viewMenu.hidden = true;
      var sess = null;
      (state.sessions || []).forEach(function (s) { if (s.id === state.activeId) sess = s; });
      if (!sess || !sess.workspace_id) {
        toast("请先在对话页打开一个会话或在对话页选择工作区后再设为默认", "info");
        return;
      }
      try {
        await A.post("/api/workspaces", { action: "set_default", id: sess.workspace_id });
        await loadAll();
        toast("已设为默认工作区", "success");
      } catch (err) {
        toast((err && err.message) || "设置默认工作区失败", "error");
      }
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
        del.addEventListener("click", function (ev) {
          ev.preventDefault();
          ev.stopPropagation();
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
      } catch (err) {
        toast((err && err.message) || "删除工作区失败", "error");
        return;
      }
      state.wsSeq = (state.wsSeq || 0) + 1;
      delete state.wsOpen[ws.id];
      var activeSess = null;
      (state.sessions || []).forEach(function (s) { if (s.id === state.activeId) activeSess = s; });
      if (activeSess && activeSess.workspace_id === ws.id) {
        state.activeId = "";
        clearActive();
      }
      state.workspaces = (state.workspaces || []).filter(function (w) { return w.id !== ws.id; });
      render();
      await loadAll();
      toast("已移除工作区「" + label + "」", "success");
    }

    if (els.searchToggle && els.searchWrap) els.searchToggle.addEventListener("click", function (ev) {
      ev.stopPropagation();
      var show = els.searchWrap.hidden;
      els.searchWrap.hidden = !show;
      if (show && els.search) els.search.focus();
    });
    if (els.search) els.search.addEventListener("input", function () {
      state.search = els.search.value || "";
      render();
    });
    if (els.viewToggle && els.viewMenu) els.viewToggle.addEventListener("click", function (ev) {
      ev.stopPropagation();
      closeWorkspaceMoreMenu();
      els.viewMenu.hidden = !els.viewMenu.hidden;
    });
    if (els.workspaceMore) els.workspaceMore.addEventListener("click", function (ev) {
      ev.stopPropagation();
      toggleWorkspaceMoreMenu();
    });
    document.addEventListener("click", function (ev) {
      if (els.viewMenu && !els.viewMenu.hidden && ev.target.closest && !ev.target.closest("[data-h2a-view-menu],[data-h2a-view-toggle]")) {
        els.viewMenu.hidden = true;
      }
      if (els.workspaceMoreMenu && !els.workspaceMoreMenu.hidden && ev.target.closest && !ev.target.closest("[data-h2a-workspace-more-menu],[data-h2a-workspace-more]")) {
        closeWorkspaceMoreMenu();
      }
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Escape" && ev.key !== "Esc") return;
      if (!els.workspaceMoreMenu || els.workspaceMoreMenu.hidden) return;
      closeWorkspaceMoreMenu();
      if (els.workspaceMore) els.workspaceMore.focus();
    });
    if (els.archived) els.archived.addEventListener("change", function () {
      state.archived = !!els.archived.checked;
      loadSessions();
    });
    if (els.defaultBtn) els.defaultBtn.addEventListener("click", function () { setDefaultWs(); });
    if (els.addBtn) els.addBtn.addEventListener("click", function () {
      if (window.H2AWorkspacePicker) window.H2AWorkspacePicker.open();
      else toast("工作区目录选择器未加载，请刷新页面重试", "error");
    });
    A.qsa("[data-h2a-new]").forEach(function (btn) {
      btn.addEventListener("click", function () { goNew(""); });
    });
    document.addEventListener("h2a:workspace-added", function (ev) {
      var ws = ev.detail && ev.detail.workspace;
      if (ws && ws.id) state.wsOpen[ws.id] = true;
      loadAll();
    });
    loadAll();
    // DSH refreshes the sidebar on its own; poll quietly and only re-render when data changes.
    window.setInterval(function () { loadAll({ silent: true }); }, 3000);
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) loadAll({ silent: true });
    });
    window.addEventListener("focus", function () { loadAll({ silent: true }); });
  });
})();
