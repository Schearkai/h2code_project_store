/* h2agent project control page: internal run/control status + restart/start/stop. */
(function () {
  "use strict";

  function ready(callback) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", callback);
    else callback();
  }

  ready(function () {
    var A = window.H2A;
    var errorEl = document.querySelector("[data-h2a-system-error]");
    var statusEl = document.querySelector("[data-h2a-system-status]");
    var projectsEl = document.querySelector("[data-h2a-projects]");
    var projectsBtn = document.querySelector("[data-h2a-projects-refresh]");
    var projectsNote = document.querySelector("[data-h2a-projects-note]");
    if (!projectsEl) return;

    function fail(error) { A.showError(errorEl, error); }
    function status(text) { if (statusEl) statusEl.textContent = text || "—"; }

    var PROJECT_LABELS = { sys: "sys 系统管理", h2agent: "h2agent 智能体", example: "example 示例" };
    var STATE_LABELS = { RUNNING: "运行中", STARTING: "启动中", STOPPED: "已停止", STOPPING: "停止中", RESTARTING: "重启中", FAILED: "失败", DISABLED: "已禁用" };
    function label(id) { return PROJECT_LABELS[id] || id; }

    function render(data) {
      A.clear(projectsEl);
      var runtime = data.runtime || {};
      var projects = data.projects || [];
      var head = A.el("div", "h2a-project-runtime");
      head.appendChild(A.el("span", "h2a-project-rt-dot" + (runtime.running ? " is-up" : " is-down")));
      head.appendChild(A.el("span", "h2a-project-rt-text", "runtime " + (runtime.phase || "UNKNOWN") + (runtime.pid ? " · pid " + runtime.pid : "") + " · root " + (runtime.root || "—")));
      projectsEl.appendChild(head);
      if (!projects.length) {
        projectsEl.appendChild(A.el("div", "h2a-empty", "未发现项目"));
        return;
      }
      projects.forEach(function (p) {
        var row = A.el("div", "h2a-project-row");
        var main = A.el("div", "h2a-project-main");
        main.appendChild(A.el("strong", "h2a-project-name", label(p.id)));
        main.appendChild(A.el("span", "h2a-project-state is-" + String(p.state || "unknown").toLowerCase(), STATE_LABELS[p.state] || p.state || "未知"));
        main.appendChild(A.el("span", "h2a-project-pid", p.pid ? "pid " + p.pid : "无进程"));
        if (p.error && (p.error.message || p.error.code)) main.appendChild(A.el("span", "h2a-project-err", (p.error.code ? p.error.code + " " : "") + (p.error.message || "")));
        row.appendChild(main);
        var actions = A.el("div", "h2a-project-actions");
        function addBtn(text, action, tone) {
          var b = A.el("button", "ui-btn ui-btn-" + (tone || "secondary") + " ui-btn-sm", text);
          b.type = "button";
          b.setAttribute("data-h2a-project-action", action);
          b.setAttribute("data-h2a-project-id", p.id);
          b.addEventListener("click", function () { control(action, p).catch(fail); });
          actions.appendChild(b);
        }
        if (p.state !== "RUNNING") addBtn("启动", "start", "secondary");
        addBtn("重启", "reload", "secondary");
        if (p.id !== "h2agent") addBtn("停止", "stop", "danger");
        row.appendChild(actions);
        projectsEl.appendChild(row);
      });
    }

    async function load() {
      A.hideError(errorEl);
      if (projectsNote) projectsNote.textContent = "读取中…";
      var data = await A.get("/api/projects");
      render(data);
      if (projectsNote) projectsNote.textContent = "共 " + ((data.projects || []).length) + " 个项目 · 仅 system/admin 可见/可操作";
    }

    async function control(action, p) {
      A.hideError(errorEl);
      var name = label(p.id);
      var tips = {
        reload: "重启项目 " + name + "？" + (p.id === "h2agent" ? " 页面会短暂断开并自动重连。" : " 该项目服务会短暂中断后恢复。"),
        start: "启动项目 " + name + "？",
        stop: "停止项目 " + name + "？停止后该项目服务不可用，直到再次启动。"
      };
      if (!window.confirm(tips[action] || (action + " " + name + "？"))) return;
      if (projectsNote) projectsNote.textContent = "正在" + ({ reload: "重启", start: "启动", stop: "停止" }[action] || action) + " " + name + "…";
      var data = await A.post("/api/projects", { action: action, project: p.id });
      if (data.scheduled) {
        if (projectsNote) projectsNote.textContent = data.message || "已请求重启，稍后自动刷新…";
        window.setTimeout(function () { window.location.reload(); }, 2800);
        return;
      }
      var r = data.result || {};
      if (!r.ok) {
        fail(new Error((r.code ? r.code + " " : "") + (r.message || (action + " 失败"))));
        await load();
        return;
      }
      var msg = ({ reload: "已重启", start: "已启动", stop: "已停止" }[action] || action) + " " + name + " · 状态 " + (r.state || "?") + (r.pid_before || r.pid_after ? " · pid " + (r.pid_before || "—") + " → " + (r.pid_after || "—") : "") + " · " + (r.duration_ms || 0) + "ms";
      if (projectsNote) projectsNote.textContent = msg;
      status(msg);
      await load();
    }

    if (projectsBtn) projectsBtn.addEventListener("click", function () { load().catch(fail); });
    load().catch(fail);
  });
})();
