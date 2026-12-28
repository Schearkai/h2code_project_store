/* h2agent workspace directory picker modal: role-scoped browse, mkdir, delete empty dirs, select. */
(function () {
  "use strict";
  function ready(cb) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", cb);
    else cb();
  }
  ready(function () {
    var A = window.H2A;
    var root = document.querySelector("[data-h2a-wsp]");
    if (!A || !root) return;
    if (window.__H2A_WSP_PICKER__) return;
    window.__H2A_WSP_PICKER__ = true;
    var els = {
      dialog: root.querySelector("[data-h2a-wsp-dialog]"),
      role: root.querySelector("[data-h2a-wsp-role]"),
      path: root.querySelector("[data-h2a-wsp-path]"),
      crumbs: root.querySelector("[data-h2a-wsp-breadcrumb]"),
      up: root.querySelector("[data-h2a-wsp-up]"),
      refresh: root.querySelector("[data-h2a-wsp-refresh]"),
      list: root.querySelector("[data-h2a-wsp-list]"),
      empty: root.querySelector("[data-h2a-wsp-empty]"),
      loading: root.querySelector("[data-h2a-wsp-loading]"),
      error: root.querySelector("[data-h2a-wsp-error]"),
      newBtn: root.querySelector("[data-h2a-wsp-new]"),
      newForm: root.querySelector("[data-h2a-wsp-new-form]"),
      newName: root.querySelector("[data-h2a-wsp-new-name]"),
      newOk: root.querySelector("[data-h2a-wsp-new-ok]"),
      newCancel: root.querySelector("[data-h2a-wsp-new-cancel]"),
      select: root.querySelector("[data-h2a-wsp-select]"),
      cancel: root.querySelector("[data-h2a-wsp-cancel]"),
      close: root.querySelector("[data-h2a-wsp-close]"),
      hint: root.querySelector("[data-h2a-wsp-hint]"),
      toolsHint: root.querySelector("[data-h2a-wsp-tools-hint]")
    };
    var state = {
      open: false, busy: false, loading: false, newOpen: false,
      browse: null, opener: null
    };

    function toast(message, tone) {
      if (A.toast) A.toast(message, tone || "success");
    }
    function showError(message) {
      if (!els.error) return;
      els.error.textContent = message || "";
      els.error.hidden = !message;
    }
    function setLoading(on) {
      state.loading = !!on;
      if (els.loading) els.loading.hidden = !on;
      root.classList.toggle("is-loading", !!on);
    }
    function hideNewForm() {
      state.newOpen = false;
      if (els.newForm) els.newForm.hidden = true;
      if (els.newBtn) els.newBtn.hidden = false;
      if (els.newName) els.newName.value = "";
    }
    function showNewForm() {
      if (state.busy || !state.browse || !state.browse.can_mkdir) return;
      state.newOpen = true;
      showError("");
      if (els.newForm) els.newForm.hidden = false;
      if (els.newBtn) els.newBtn.hidden = true;
      if (els.newName) { els.newName.value = ""; els.newName.focus(); }
    }
    function setDisabled() {
      var b = state.browse;
      if (els.up) els.up.disabled = !b || !b.parent;
      if (els.refresh) els.refresh.disabled = !b || state.loading;
      if (els.newBtn) els.newBtn.disabled = !b || !b.can_mkdir || state.busy || state.loading;
      if (els.select) els.select.disabled = !b || !b.selectable || state.busy || state.loading;
      if (els.select) els.select.title = b && b.selectable
        ? "将当前目录添加为工作区" : "当前目录不可选：仅可选择允许范围内的工作区目录";
      if (els.newBtn) {
        els.newBtn.title = b && b.can_mkdir ? "在当前目录下新建文件夹" : "当前目录不可新建文件夹";
      }
      if (els.hint) {
        els.hint.textContent = b && !b.selectable
          ? "当前目录不可添加为工作区：仅可选择自有工作区内的目录。" : "";
      }
      if (els.toolsHint) {
        els.toolsHint.textContent = b && !b.can_mkdir
          ? "当前目录不可新建文件夹：仅可在自有工作区内创建。" : "";
      }
    }

    function rowNode(dir) {
      var row = A.el("div", "wsp-row" + (dir.selectable ? "" : " is-locked"));
      row.setAttribute("role", "listitem");
      row.setAttribute("data-h2a-wsp-dir", dir.path || "");
      row.setAttribute("data-h2a-wsp-display", dir.display_path || "");
      row.setAttribute("data-selectable", dir.selectable ? "1" : "0");
      row.tabIndex = 0;
      var ico = A.el("span", "wsp-row-ico");
      ico.appendChild(A.icon("folder", ""));
      row.appendChild(ico);
      var copy = A.el("span", "wsp-row-copy");
      copy.appendChild(A.el("span", "wsp-row-name", dir.name || dir.display_path || "目录"));
      copy.appendChild(A.el("span", "wsp-row-path", dir.display_path || ""));
      row.appendChild(copy);
      row.appendChild(A.el("span", "wsp-tag" + (dir.selectable ? "" : " is-muted"), dir.selectable ? "可选" : "仅浏览"));
      var canDelete = !!dir.deletable && !!dir.empty;
      var del = A.el("button", "icon-btn xs wsp-del");
      del.type = "button";
      del.setAttribute("data-h2a-wsp-del", dir.path || "");
      del.setAttribute("aria-label", "删除空目录 " + (dir.name || ""));
      del.appendChild(A.icon("trash", ""));
      del.disabled = !canDelete;
      del.title = !dir.deletable ? "该目录不可删除" : (!dir.empty ? "仅空目录可删除" : "删除空目录");
      del.addEventListener("click", function (ev) {
        ev.stopPropagation();
        if (!del.disabled) deleteDir(dir);
      });
      row.appendChild(del);
      function enter() { hideNewForm(); load(dir.path); }
      row.addEventListener("click", enter);
      row.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); enter(); }
      });
      return row;
    }

    function render() {
      var b = state.browse;
      root.setAttribute("data-role", b ? String(b.role || "") : "");
      if (!b) {
        if (els.role) els.role.textContent = "";
        if (els.path) els.path.textContent = "—";
        A.clear(els.crumbs);
        A.clear(els.list);
        if (els.empty) { els.empty.hidden = false; els.empty.textContent = "尚未读取目录"; }
        setDisabled();
        return;
      }
      if (els.role) els.role.textContent = b.hint || b.role_label || "";
      if (els.path) {
        els.path.textContent = b.display_path || "/";
        els.path.title = "当前目录：" + (b.display_path || "/");
      }
      A.clear(els.crumbs);
      var crumbs = b.breadcrumb || [];
      crumbs.forEach(function (crumb, idx) {
        if (idx > 0) els.crumbs.appendChild(A.el("span", "wsp-crumb-sep", "/"));
        var btn = A.el("button", "wsp-crumb" + (idx === crumbs.length - 1 ? " is-current" : ""), crumb.label || crumb.display_path || "/");
        btn.type = "button";
        btn.setAttribute("data-h2a-wsp-crumb", crumb.path || "");
        btn.setAttribute("data-h2a-wsp-crumb-display", crumb.display_path || "");
        if (idx === crumbs.length - 1) btn.setAttribute("aria-current", "page");
        btn.addEventListener("click", function () {
          if (idx === crumbs.length - 1) return;
          hideNewForm();
          load(crumb.path);
        });
        els.crumbs.appendChild(btn);
      });
      A.clear(els.list);
      var dirs = b.dirs || [];
      if (els.empty) {
        els.empty.hidden = dirs.length > 0;
        els.empty.textContent = dirs.length
          ? ""
          : (b.can_mkdir ? "此目录下没有子目录；可新建文件夹。" : "此目录下没有可见的子目录。");
      }
      dirs.forEach(function (dir) { els.list.appendChild(rowNode(dir)); });
      if (b.truncated) {
        els.list.appendChild(A.el("div", "wsp-more", "仅显示前 " + dirs.length + " 个目录（共 " + b.total + " 个）"));
      }
      setDisabled();
    }

    async function load(path) {
      if (state.loading) return;
      setLoading(true);
      showError("");
      try {
        var data = await A.get("/api/workspaces?action=browse&path=" + encodeURIComponent(path || ""));
        state.browse = data;
      } catch (err) {
        showError((err && err.message) || "读取目录失败");
      } finally {
        setLoading(false);
        if (state.open) render();
      }
    }

    async function deleteDir(dir) {
      if (state.busy) return;
      var label = dir.display_path || dir.name || "目录";
      if (!window.confirm("删除空目录「" + label + "」？仅空目录可删除，删除后不可恢复。")) return;
      state.busy = true;
      render();
      try {
        await A.post("/api/workspaces", { action: "delete_dir", path: dir.path });
        showError("");
        toast("已删除目录：" + label);
        state.busy = false;
        await load((state.browse && state.browse.path) || "");
      } catch (err) {
        showError((err && err.message) || "删除目录失败");
      } finally {
        state.busy = false;
        if (state.open) render();
      }
    }

    async function submitNew() {
      if (state.busy || !state.browse) return;
      var name = String((els.newName && els.newName.value) || "").trim();
      if (!name) { showError("请输入新文件夹名称"); if (els.newName) els.newName.focus(); return; }
      state.busy = true;
      showError("");
      render();
      try {
        var res = await A.post("/api/workspaces", { action: "mkdir", parent: state.browse.path, name: name });
        var dir = res.dir || {};
        hideNewForm();
        toast("已创建目录：" + (dir.display_path || name));
        state.busy = false;
        await load((state.browse && state.browse.path) || "");
      } catch (err) {
        showError((err && err.message) || "创建文件夹失败");
      } finally {
        state.busy = false;
        if (state.open) render();
      }
    }

    async function selectCurrent() {
      var b = state.browse;
      if (!b || !b.selectable || state.busy) return;
      state.busy = true;
      showError("");
      render();
      try {
        var res = await A.post("/api/workspaces", { action: "add", path: b.path });
        var ws = res.workspace || {};
        state.busy = false;
        close();
        try {
          document.dispatchEvent(new CustomEvent("h2a:workspace-added", { detail: { workspace: ws } }));
        } catch (e) { /* ignore */ }
        toast("已添加工作区：" + (ws.display_path || ws.name || "工作区"));
      } catch (err) {
        showError((err && err.message) || "添加工作区失败");
      } finally {
        state.busy = false;
        if (state.open) render();
      }
    }

    function open(opts) {
      if (state.open) return;
      opts = opts || {};
      state.open = true;
      state.opener = document.activeElement;
      state.browse = null;
      state.busy = false;
      hideNewForm();
      showError("");
      root.hidden = false;
      root.classList.add("is-open");
      document.body.classList.add("wsp-open");
      render();
      load(typeof opts.path === "string" ? opts.path : "");
      window.setTimeout(function () {
        if (els.close && els.close.focus) els.close.focus();
      }, 30);
    }

    function close() {
      if (!state.open) return;
      state.open = false;
      hideNewForm();
      showError("");
      root.hidden = true;
      root.classList.remove("is-open");
      document.body.classList.remove("wsp-open");
      if (state.opener && state.opener.focus) {
        try { state.opener.focus(); } catch (e) { /* ignore */ }
      }
      state.opener = null;
    }

    if (els.close) els.close.addEventListener("click", close);
    if (els.cancel) els.cancel.addEventListener("click", close);
    var scrim = root.querySelector("[data-h2a-wsp-scrim]");
    if (scrim) scrim.addEventListener("click", close);
    root.addEventListener("click", function (ev) { if (ev.target === root) close(); });
    if (els.up) els.up.addEventListener("click", function () {
      if (state.browse && state.browse.parent) { hideNewForm(); load(state.browse.parent); }
    });
    if (els.refresh) els.refresh.addEventListener("click", function () {
      if (state.browse) load(state.browse.path);
    });
    if (els.select) els.select.addEventListener("click", selectCurrent);
    if (els.newBtn) els.newBtn.addEventListener("click", showNewForm);
    if (els.newCancel) els.newCancel.addEventListener("click", function () { hideNewForm(); showError(""); });
    if (els.newForm) els.newForm.addEventListener("submit", function (ev) { ev.preventDefault(); submitNew(); });
    if (els.newName) els.newName.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); hideNewForm(); showError(""); }
    });
    document.addEventListener("keydown", function (ev) {
      if (!state.open || ev.key !== "Escape") return;
      ev.preventDefault();
      if (state.newOpen) { hideNewForm(); showError(""); } else close();
    });
    root.addEventListener("keydown", function (ev) {
      if (ev.key !== "Tab") return;
      var nodes = Array.prototype.slice.call(
        root.querySelectorAll("button:not([disabled]):not([hidden]), input:not([disabled]):not([hidden]), [tabindex='0']")
      ).filter(function (node) { return node.offsetParent !== null; });
      if (!nodes.length) return;
      var first = nodes[0];
      var last = nodes[nodes.length - 1];
      if (ev.shiftKey && document.activeElement === first) { ev.preventDefault(); last.focus(); }
      else if (!ev.shiftKey && document.activeElement === last) { ev.preventDefault(); first.focus(); }
    });
    A.qsa("[data-h2a-wsp-open]").forEach(function (btn) {
      btn.addEventListener("click", function (ev) { ev.preventDefault(); open(); });
    });
    window.H2AWorkspacePicker = {
      open: open,
      close: close,
      isOpen: function () { return state.open; },
      refresh: function () { if (state.open && state.browse) load(state.browse.path); }
    };
  });
})();
