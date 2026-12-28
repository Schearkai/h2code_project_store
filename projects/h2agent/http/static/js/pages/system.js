/* h2agent system page: orphan scan/cleanup + audit viewer. */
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
    var orphansEl = document.querySelector("[data-h2a-orphans]");
    var auditEl = document.querySelector("[data-h2a-audit]");
    var scanBtn = document.querySelector("[data-h2a-scan]");
    var cleanBtn = document.querySelector("[data-h2a-clean]");
    var auditBtn = document.querySelector("[data-h2a-audit-refresh]");
    var healthEl = document.querySelector("[data-h2a-health]");
    var healthBtn = document.querySelector("[data-h2a-health-refresh]");
    var healthNote = document.querySelector("[data-h2a-health-note]");
    var projectsEl = document.querySelector("[data-h2a-projects]");
    var projectsBtn = document.querySelector("[data-h2a-projects-refresh]");
    var projectsNote = document.querySelector("[data-h2a-projects-note]");

    function fail(error) {
      A.showError(errorEl, error);
    }

    function status(text) {
      statusEl.textContent = text || "—";
    }

    function renderScan(scan) {
      A.clear(orphansEl);
      var items = []
        .concat((scan.orphan_dirs || []).map(function (x) { return { kind: "会话目录", path: x.path, user: x.user, session: x.session }; }))
        .concat((scan.orphan_caches || []).map(function (x) { return { kind: "投影缓存", path: x.path, user: x.user, session: x.session }; }))
        .concat((scan.missing_logs || []).map(function (x) { return { kind: "索引缺日志", path: "(无文件)", user: x.user, session: x.session }; }));
      if (!items.length) {
        orphansEl.appendChild(A.el("div", "h2a-empty", "未发现孤儿会话/缓存"));
        return;
      }
      items.forEach(function (item) {
        var row = A.el("div", "h2a-kv-row");
        row.appendChild(A.el("span", "h2a-kv-date", item.kind));
        var text = A.el("span", "h2a-kv-text", item.user + " / " + item.session + "  " + item.path);
        row.appendChild(text);
        orphansEl.appendChild(row);
      });
    }

    function kv(label, value) {
      var row = A.el("div", "h2a-health-row");
      row.appendChild(A.el("div", "h2a-health-key", label));
      row.appendChild(A.el("div", "h2a-health-val", value));
      return row;
    }

    function bytesText(bytes) {
      var value = Number(bytes) || 0;
      if (value >= 1073741824) return (value / 1073741824).toFixed(2) + " GB";
      if (value >= 1048576) return (value / 1048576).toFixed(1) + " MB";
      if (value >= 1024) return (value / 1024).toFixed(1) + " KB";
      return value + " B";
    }

    function renderHealth(h) {
      if (!healthEl) return;
      A.clear(healthEl);
      h = h || {};
      var rt = h.runtime || {};
      var sdk = h.sdk || {};
      var dsh = h.dsh || {};
      var guard = h.guard || {};
      var sch = h.scheduler || {};
      var bridge = h.bridge || {};
      var db = h.db || {};
      var counts = db.counts || {};
      var tools = h.tools || {};
      var profile = h.profile || {};
      var users = profile.users || [];
      var storage = h.storage || {};
      var cur = profile.current || {};
      healthEl.appendChild(kv("SDK / profile", "SDK " + (sdk.version || "—") + " · profile v" + (sdk.profile_version || 0) + " · 预期 dsh " + (sdk.expected_dsh || "—") + " · MCP " + (sdk.mcp_insert ? "已配置" : "未配置")));
      healthEl.appendChild(kv("dsh CLI", (dsh.version || "未检测到版本") + (dsh.path ? " · " + dsh.path : "")));
      healthEl.appendChild(kv("守卫 / profile", "guard " + (guard.version || "—") + " · 插件 " + (guard.plugin ? "存在" : "缺失") + " · rm shim " + (guard.rm_shim ? "存在" : "缺失") + " · 当前用户 profile " + (cur.guard ? "已安装" : "未安装")));
      healthEl.appendChild(kv("运行时", "pid " + (rt.pid || "—") + " · 已运行 " + (rt.uptime_seconds || 0) + "s · Python " + (rt.python || "—") + " · " + (rt.platform || "—")));
      healthEl.appendChild(kv("调度器", (sch.running ? "运行中" : "未运行") + " · pid " + (sch.pid || "—") + " · tick " + (sch.tick_seconds || "—") + "s · 并发 " + (sch.active_count || 0) + "/" + (sch.max_concurrency || "—")));
      healthEl.appendChild(kv("Bridge 泳道", "泳道 " + (bridge.lanes || 0) + " · 运行中 " + (bridge.running_sessions || 0) + " · 待决审批 " + (bridge.pending_approvals || 0) + " · 子会话 " + (bridge.child_sessions || 0)));
      healthEl.appendChild(kv("数据库", bytesText(db.bytes) + " · 会话 " + (counts.sessions || 0) + " · 事件 " + (counts.session_events || 0) + " · 审批 " + (counts.approvals || 0) + " · 自动化 " + (counts.automations || 0) + " / 运行 " + (counts.automation_runs || 0)));
      var stText = Object.keys(storage).map(function (k) { var v = storage[k] || {}; return k + " " + bytesText(v.bytes) + (v.truncated ? "+" : ""); }).join(" · ");
      healthEl.appendChild(kv("存储（.h2）", stText || "—"));
      healthEl.appendChild(kv("工具", "Browser CLI " + (tools.browser_control && tools.browser_control.cli ? "已安装" : "未检测") + " / skill " + (tools.browser_control && tools.browser_control.skill ? "有" : "无") + " · CUA 未启用 · h2code-dev MCP " + (tools.h2code_dev && tools.h2code_dev.server ? "有" : "无") + " / skill " + (tools.h2code_dev && tools.h2code_dev.skill ? "有" : "无")));
      healthEl.appendChild(kv("共享技能", (h.skills || []).join("、") || "—"));
      healthEl.appendChild(kv("用户 profile", users.length ? users.map(function (u) { return u.user + (u.installed ? "(sdk " + (u.sdk || "?") + ", guard " + (u.guard_version || "?") + ")" : "(未安装)"); }).join(" · ") : "尚无用户 profile"));
      if (healthNote) healthNote.textContent = "生成于 " + A.fmtDateTime(h.generated_at || 0);
    }

    async function loadHealth() {
      var data = await A.get("/api/system?what=health");
      renderHealth(data.health || {});
    }

    async function scan() {
      A.hideError(errorEl);
      status("扫描中…");
      var data = await A.get("/api/system?what=orphans");
      renderScan(data);
      status("扫描完成：孤儿目录 " + data.counts.orphan_dirs + "，缓存 " + data.counts.orphan_caches + "，索引缺日志 " + data.counts.missing_logs);
    }

    async function cleanup() {
      A.hideError(errorEl);
      if (!window.confirm("清理孤儿会话目录与投影缓存？不会删除工作区文件或有效会话。")) return;
      status("清理中…");
      var data = await A.post("/api/system", { action: "orphan_cleanup", apply: true });
      status("清理完成：移除 " + (data.removed || []).length + " 项" + ((data.warnings || []).length ? "，警告 " + data.warnings.length + " 项" : ""));
      await Promise.all([scan(), loadAudit()]);
    }

    async function loadAudit() {
      A.hideError(errorEl);
      var data = await A.get("/api/system?what=audit");
      A.clear(auditEl);
      var rows = data.audit || [];
      if (!rows.length) {
        auditEl.appendChild(A.el("div", "h2a-empty", "暂无审计记录"));
        return;
      }
      rows.slice(0, 80).forEach(function (row) {
        var line = A.el("div", "h2a-kv-row");
        line.appendChild(A.el("span", "h2a-kv-date", A.fmtDateTime(row.created_at)));
        var detail = row.detail && typeof row.detail === "object" ? JSON.stringify(row.detail) : "";
        line.appendChild(A.el("span", "h2a-kv-text", (row.actor || "?") + " [" + (row.role || "?") + "] " + row.action + " " + (row.target || "") + (detail ? " · " + detail.slice(0, 220) : "")));
        auditEl.appendChild(line);
      });
    }

    var PROJECT_LABELS = { sys: "sys 系统管理", h2agent: "h2agent 智能体", example: "example 示例" };
    var PROJECT_STATE_LABELS = { RUNNING: "运行中", STARTING: "启动中", STOPPED: "已停止", STOPPING: "停止中", RESTARTING: "重启中", FAILED: "失败", DISABLED: "已禁用" };

    function projectLabel(id) { return PROJECT_LABELS[id] || id; }

    function renderProjects(data) {
      if (!projectsEl) return;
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
        main.appendChild(A.el("strong", "h2a-project-name", projectLabel(p.id)));
        var badge = A.el("span", "h2a-project-state is-" + String(p.state || "unknown").toLowerCase(), PROJECT_STATE_LABELS[p.state] || p.state || "未知");
        main.appendChild(badge);
        main.appendChild(A.el("span", "h2a-project-pid", p.pid ? "pid " + p.pid : "无进程"));
        if (p.error && (p.error.message || p.error.code)) {
          main.appendChild(A.el("span", "h2a-project-err", (p.error.code ? p.error.code + " " : "") + (p.error.message || "")));
        }
        row.appendChild(main);
        var actions = A.el("div", "h2a-project-actions");
        function addBtn(label, action, tone) {
          var b = A.el("button", "ui-btn ui-btn-" + (tone || "secondary") + " ui-btn-sm", label);
          b.type = "button";
          b.setAttribute("data-h2a-project-action", action);
          b.setAttribute("data-h2a-project-id", p.id);
          b.addEventListener("click", function () { controlProject(action, p).catch(fail); });
          actions.appendChild(b);
        }
        if (p.state !== "RUNNING") addBtn("启动", "start", "secondary");
        addBtn("重启", "reload", "secondary");
        if (p.id !== "h2agent") addBtn("停止", "stop", "danger");
        row.appendChild(actions);
        projectsEl.appendChild(row);
      });
    }

    async function loadProjects() {
      A.hideError(errorEl);
      if (projectsNote) projectsNote.textContent = "读取中…";
      var data = await A.get("/api/projects");
      renderProjects(data);
      if (projectsNote) projectsNote.textContent = "共 " + ((data.projects || []).length) + " 个项目 · 仅 system/admin 可见/可操作";
    }

    async function controlProject(action, p) {
      A.hideError(errorEl);
      var label = projectLabel(p.id);
      var tips = {
        reload: "重启项目 " + label + "？" + (p.id === "h2agent" ? " 页面会短暂断开并自动重连。" : " 该项目服务会短暂中断后恢复。"),
        start: "启动项目 " + label + "？",
        stop: "停止项目 " + label + "？停止后该项目服务不可用，直到再次启动。",
      };
      if (!window.confirm(tips[action] || (action + " " + label + "？"))) return;
      if (projectsNote) projectsNote.textContent = "正在" + ({ reload: "重启", start: "启动", stop: "停止" }[action] || action) + " " + label + "…";
      var data = await A.post("/api/projects", { action: action, project: p.id });
      if (data.scheduled) {
        if (projectsNote) projectsNote.textContent = data.message || "已请求重启，稍后自动刷新…";
        window.setTimeout(function () { window.location.reload(); }, 2800);
        return;
      }
      var r = data.result || {};
      if (!r.ok) {
        fail(new Error((r.code ? r.code + " " : "") + (r.message || (action + " 失败"))));
        await loadProjects();
        return;
      }
      var msg = ({ reload: "已重启", start: "已启动", stop: "已停止" }[action] || action) + " " + label + " · 状态 " + (r.state || "?") + (r.pid_before || r.pid_after ? " · pid " + (r.pid_before || "—") + " → " + (r.pid_after || "—") : "") + " · " + (r.duration_ms || 0) + "ms";
      if (projectsNote) projectsNote.textContent = msg;
      status(msg);
      await Promise.all([loadProjects(), loadHealth().catch(function () {})]);
    }

    if (projectsBtn) projectsBtn.addEventListener("click", function () { loadProjects().catch(fail); });
    if (scanBtn) scanBtn.addEventListener("click", function () { scan().catch(fail); });
    if (cleanBtn) cleanBtn.addEventListener("click", function () { cleanup().catch(fail); });
    if (auditBtn) auditBtn.addEventListener("click", function () { loadAudit().catch(fail); });
    if (healthBtn) healthBtn.addEventListener("click", function () { loadHealth().catch(fail); });
    loadHealth().catch(fail);
    if (projectsEl) loadProjects().catch(fail);
    Promise.all([scan(), loadAudit()]).catch(fail);
  });
})();
