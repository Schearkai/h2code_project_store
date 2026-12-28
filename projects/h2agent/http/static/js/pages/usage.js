/* h2agent usage page: summary cards, 14-day bars, session breakdown, balance query. */
(function () {
  "use strict";

  function ready(callback) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", callback);
    else callback();
  }

  ready(function () {
    var A = window.H2A;
    var els = {
      error: document.querySelector("[data-h2a-usage-error]"),
      status: document.querySelector("[data-h2a-usage-status]"),
      balance: document.querySelector("[data-h2a-usage-balance]"),
      balanceHint: document.querySelector("[data-h2a-usage-balance-hint]"),
      balanceBtn: document.querySelector("[data-h2a-usage-balance-btn]"),
      refresh: document.querySelector("[data-h2a-usage-refresh]"),
      summary: document.querySelector("[data-h2a-usage-summary]"),
      daily: document.querySelector("[data-h2a-usage-daily]"),
      sessions: document.querySelector("[data-h2a-usage-sessions]"),
      automations: document.querySelector("[data-h2a-usage-automations]")
    };
    if (!els.summary) return;

    function fail(error) { A.showError(els.error, error); }
    function ok(text) { A.hideError(els.error); if (els.status) els.status.textContent = text || ""; }

    function fmtPercent(value, max) {
      if (!max || max <= 0 || !value) return 0;
      return Math.max(1, Math.min(10, Math.round((Number(value) / Number(max)) * 10)));
    }

    function card(label, value, sub, tipTitle, tipDesc, tipMeta) {
      var node = A.el("div", "h2a-usage-card");
      node.appendChild(A.el("div", "h2a-usage-card-label", label));
      node.appendChild(A.el("div", "h2a-usage-card-value", value));
      if (sub) node.appendChild(A.el("div", "h2a-usage-card-sub", sub));
      if (tipTitle || tipDesc) {
        node.setAttribute("data-tip-title", tipTitle || label);
        if (tipDesc) node.setAttribute("data-tip-desc", tipDesc);
        if (tipMeta) node.setAttribute("data-tip-meta", tipMeta);
      }
      return node;
    }

    function renderSummary(data) {
      var t = data.totals || {};
      var orphanN = Number(t.orphan_sessions) || 0;
      var orphanTok = Number(t.orphan_total_tokens) || 0;
      var rootTok = Number(t.root_total_tokens) || 0;
      var subTok = Number(t.subagent_total_tokens) || 0;
      var orphanNote = orphanN ? " · 已删除 " + A.fmtNum(orphanN) + " 个（" + A.fmtNum(orphanTok) + " tok 仍计入）" : "";
      A.clear(els.summary);
      els.summary.appendChild(card("会话", A.fmtNum(t.sessions), "活跃 " + A.fmtNum(t.sessions_active) + " · 归档 " + A.fmtNum(t.sessions_archived) + orphanNote, "会话", "本人现存会话总数；归档会话不计入默认列表。已删除会话不重建、不伪造会话行，其遗留事件仍计入消息、工具、Token 与近 14 天统计。", "活跃 = 未归档"));
      els.summary.appendChild(card("消息", A.fmtNum(t.messages), "用户 " + A.fmtNum(t.user_messages) + " · 助手 " + A.fmtNum(t.assistant_messages) + " · 子代理 " + A.fmtNum(t.subagent_messages), "消息", "用户消息 + 助手消息 + 子代理消息总数；来自会话事件统计（含已删除会话遗留事件）。"));
      els.summary.appendChild(card("Token", A.fmtNum(t.total_tokens), "↑" + A.fmtNum(t.prompt_tokens || 0) + " · ↓" + A.fmtNum(t.output_tokens || 0) + "（含缓存） · 根 " + A.fmtNum(rootTok) + " / 子代理全树 " + A.fmtNum(subTok), "Token 统计（主会话含全部后代）", "总 = assistant.usage + subagent.usage 的 totalTokens 之和（含主会话自身与全部后代子代理；已删除会话按 deleted_sessions 归属计入）。旧会话/旧代理回退 assistant.message/subagent.message usage，并按 (session,turn,step,agentSessionId) 去重，不与 usage 事件双计。↑ prompt = totalTokens - outputTokens，包含缓存读取/写入；未缓存输入 " + A.fmtNum(t.input_tokens || 0) + "、缓存读 " + A.fmtNum(t.cache_read_tokens || 0) + "、缓存写 " + A.fmtNum(t.cache_write_tokens || 0) + "。"));
      els.summary.appendChild(card("缓存命中", (t.cache_hit_rate || 0) + "%", A.fmtNum(t.cache_read_tokens || 0) + " tok 命中 / " + A.fmtNum(t.prompt_tokens || 0) + " prompt", "缓存命中率（与 DSH 同口径）", "cacheReadTokens / promptTokens = cacheReadTokens / (totalTokens - outputTokens)；缓存写入不计命中；上限 100%；统计含全部子代理与已删除会话遗留事件。", "未缓存输入 " + A.fmtNum(t.input_tokens || 0) + " · 缓存写 " + A.fmtNum(t.cache_write_tokens || 0)));
      els.summary.appendChild(card("工具调用", A.fmtNum(t.tool_calls), "错误 " + A.fmtNum(t.tool_errors), "工具调用", "统计 tool.call 与子代理 tool.call 次数；错误按 tool.result.isError 计数（含已删除会话遗留事件）。"));
      els.summary.appendChild(card("审批", A.fmtNum((t.approvals_allowed || 0) + (t.approvals_rejected || 0) + (t.approvals_auto_rejected || 0)), "允许 " + A.fmtNum(t.approvals_allowed) + " · 拒绝 " + A.fmtNum(t.approvals_rejected) + " · 自动拒绝 " + A.fmtNum(t.approvals_auto_rejected) + " · 待决 " + A.fmtNum(t.approvals_pending)));
      els.summary.appendChild(card("子代理", A.fmtNum(t.subagents), "全树 " + A.fmtNum(subTok) + " tok · 提问 " + A.fmtNum(t.questions), "子代理", "按 subagent.* 事件的 agentSessionId 去重统计（含孙/曾孙等全部层级与已删除会话遗留事件）；子代理 Token = 全部子代理自身用量之和（主会话总 Token = 根自身 + 全部后代）。"));
      els.summary.appendChild(card("上传", A.fmtNum(t.uploads), A.fmtSize(t.upload_bytes)));
      els.summary.appendChild(card("自动化", A.fmtNum(t.automation_tasks) + " 任务", "运行 " + A.fmtNum(t.automation_runs) + " · 成功 " + A.fmtNum(t.automation_runs_ok) + " · 失败/超时/中断 " + A.fmtNum(t.automation_runs_failed)));
    }

    function renderDaily(data) {
      A.clear(els.daily);
      var rows = data.daily || [];
      if (!rows.length) { els.daily.appendChild(A.el("div", "h2a-usage-empty", "暂无活动数据")); return; }
      var activeRows = rows.filter(function (row) { return (Number(row.tokens) || 0) + (Number(row.tools) || 0) + (Number(row.messages) || 0) > 0; });
      if (!activeRows.length) {
        els.daily.appendChild(A.el("div", "h2a-usage-empty", "近 14 天暂无活动数据；发送消息或运行任务后，这里会显示每日 Token（柱长按最大值归一）、缓存命中、工具调用与消息趋势。"));
        return;
      }
      var legend = A.el("div", "h2a-usage-legend");
      legend.appendChild(A.el("span", "", "近 14 天中有活动的 " + activeRows.length + " 天 · Token 柱长按区间最大值归一 · 按北京时间自然日 · 含已删除会话遗留事件 · 悬停查看当日缓存命中与明细"));
      els.daily.appendChild(legend);
      var maxTok = 0, maxTools = 0, maxMsgs = 0;
      activeRows.forEach(function (row) {
        maxTok = Math.max(maxTok, Number(row.tokens) || 0);
        maxTools = Math.max(maxTools, Number(row.tools) || 0);
        maxMsgs = Math.max(maxMsgs, Number(row.messages) || 0);
      });
      activeRows.forEach(function (row) {
        var line = A.el("div", "h2a-usage-day");
        line.setAttribute("data-tip-title", String(row.date || "") + "（北京时间）");
        line.setAttribute("data-tip-desc", "Token " + A.fmtNum(row.tokens || 0) + "（计费口径：未缓存输入+缓存读+输出，与鲸鱼娘一致；缓存命中 " + (row.cache_hit_rate || 0) + "%；含缓存写总量 " + A.fmtNum(row.total_tokens || 0) + "）· 工具 " + A.fmtNum(row.tools || 0) + " · 消息 " + A.fmtNum(row.messages || 0));
        line.setAttribute("data-tip-meta", "缓存读 " + A.fmtNum(row.cache_read || 0) + " / prompt " + A.fmtNum(row.prompt || 0) + " / 缓存写 " + A.fmtNum(row.cache_write || 0));
        line.appendChild(A.el("div", "h2a-usage-day-label", row.date));
        var bars = A.el("div", "h2a-usage-bars");
        function bar(value, max, cls, title) {
          var track = A.el("div", "h2a-usage-bar-track");
          track.title = title;
          var fill = A.el("div", "h2a-usage-bar " + cls + " h2a-w-" + fmtPercent(value, max));
          track.appendChild(fill);
          return track;
        }
        bars.appendChild(bar(row.tokens, maxTok, "", "Token " + row.tokens));
        bars.appendChild(bar(row.tools, maxTools, "is-tools", "工具 " + row.tools));
        bars.appendChild(bar(row.messages, maxMsgs, "is-messages", "消息 " + row.messages));
        line.appendChild(bars);
        line.appendChild(A.el("div", "h2a-usage-day-vals", "T" + row.tokens + " · 缓存" + (row.cache_hit_rate || 0) + "% · " + row.tools + "工 · " + row.messages + "消"));
        els.daily.appendChild(line);
      });
    }

    function renderSessions(data) {
      A.clear(els.sessions);
      var rows = data.sessions || [];
      var t = data.totals || {};
      var orphanN = Number(t.orphan_sessions) || 0;
      if (orphanN > 0) {
        els.sessions.appendChild(A.el("div", "h2a-usage-legend", "另有 " + A.fmtNum(orphanN) + " 个已删除会话的遗留事件（" + A.fmtNum(t.orphan_total_tokens || 0) + " tok）已计入概览与近 14 天；不重建、不伪造会话行，故不在下方列表。"));
      }
      if (!rows.length) { els.sessions.appendChild(A.el("div", "h2a-usage-empty", "还没有会话")); return; }
      var wrap = A.el("div", "h2a-usage-table-wrap");
      var table = A.el("table", "h2a-usage-table");
      var thead = A.el("thead");
      var hr = A.el("tr");
      [
        ["会话", "会话标题、状态与短 id", "会话"],
        ["模式/安全级别", "会话创建时固定的模式与访问模式", "模式 / 访问模式"],
        ["模型", "会话使用的模型与推理等级", "模型"],
        ["消息", "用户 + 助手消息数 / 子代理消息数", "消息"],
        ["工具", "工具调用次数 / 错误次数", "工具"],
        ["Token", "主会话总 Token（自身+全部后代）；totalTokens 含缓存读取/写入", "Token 总量"],
        ["缓存", "缓存命中率 = cacheReadTokens / promptTokens；副行显示命中 tok / prompt tok", "缓存命中"],
        ["子代理", "会话内派生过的子智能体数量（含孙/曾孙等全部层级）", "子代理"],
        ["审批", "允许 + 拒绝次数 / 自动拒绝次数", "审批"],
        ["更新时间", "最近一次活动时间", "更新时间"]
      ].forEach(function (h) {
        var th = A.el("th", "", h[0]);
        th.setAttribute("data-tip-title", h[2]);
        th.setAttribute("data-tip-desc", h[1]);
        hr.appendChild(th);
      });
      thead.appendChild(hr); table.appendChild(thead);
      var tbody = A.el("tbody");
      rows.forEach(function (s) {
        var tr = A.el("tr");
        var title = A.el("td", "h2a-usage-title");
        title.appendChild(A.el("div", "", s.title || "新会话"));
        title.appendChild(A.el("div", "h2a-usage-sub", (s.archived ? "已归档 · " : "") + String(s.id).slice(0, 16) + " · " + (s.status || "idle")));
        tr.appendChild(title);
        tr.appendChild(A.el("td", "", (s.preset || "—") + " · " + (s.permission || "—")));
        tr.appendChild(A.el("td", "", (s.model || "—") + (s.reasoning && s.reasoning !== "off" ? " · " + s.reasoning : "")));
        tr.appendChild(A.el("td", "is-num", A.fmtNum((s.user_messages || 0) + (s.assistant_messages || 0)) + " / " + A.fmtNum(s.subagent_messages || 0)));
        tr.appendChild(A.el("td", "is-num", A.fmtNum(s.tool_calls || 0) + (s.tool_errors ? " / 错 " + s.tool_errors : "")));
        var tokCell = A.el("td", "is-num", A.fmtNum(s.total_tokens || 0) + " · ↑" + A.fmtNum(s.prompt_tokens || 0));
        tokCell.setAttribute("data-tip-title", "Token 明细（主会话 = 自身 + 全部后代）");
        tokCell.setAttribute("data-tip-desc", "主会话总 " + A.fmtNum(s.total_tokens || 0) + " = 根自身 " + A.fmtNum(s.root_total_tokens || 0) + " + 子代理全树 " + A.fmtNum(s.subagent_total_tokens || 0) + "；prompt " + A.fmtNum(s.prompt_tokens || 0) + " + output " + A.fmtNum(s.output_tokens || 0) + "；未缓存输入 " + A.fmtNum(s.input_tokens || 0) + " · 缓存读 " + A.fmtNum(s.cache_read_tokens || 0) + " · 缓存写 " + A.fmtNum(s.cache_write_tokens || 0));
        tr.appendChild(tokCell);
        var cacheCell = A.el("td", "is-num", (s.cache_hit_rate || 0) + "%");
        cacheCell.setAttribute("data-tip-title", "缓存命中率");
        cacheCell.setAttribute("data-tip-desc", "cacheReadTokens / promptTokens = " + A.fmtNum(s.cache_read_tokens || 0) + " / " + A.fmtNum(s.prompt_tokens || 0) + "；上限 100%，缓存写入不计命中。");
        tr.appendChild(cacheCell);
        tr.appendChild(A.el("td", "is-num", A.fmtNum(s.subagents || 0)));
        tr.appendChild(A.el("td", "is-num", A.fmtNum((s.approvals_allowed || 0) + (s.approvals_rejected || 0)) + (s.approvals_auto_rejected ? " / 自拒 " + s.approvals_auto_rejected : "")));
        tr.appendChild(A.el("td", "is-num", A.fmtDateTime(s.updated_at)));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody); wrap.appendChild(table); els.sessions.appendChild(wrap);
    }

    function renderAutomations(data) {
      var a = data.automations || {};
      A.clear(els.automations);
      var tasks = a.next || [];
      if (!tasks.length) { els.automations.appendChild(A.el("div", "h2a-usage-empty", "还没有自动化任务")); return; }
      var wrap = A.el("div", "h2a-usage-table-wrap");
      var table = A.el("table", "h2a-usage-table");
      var thead = A.el("thead"); var hr = A.el("tr");
      ["任务", "cron / 时区", "状态", "下次触发", "最近状态"].forEach(function (h) { hr.appendChild(A.el("th", "", h)); });
      thead.appendChild(hr); table.appendChild(thead);
      var tbody = A.el("tbody");
      tasks.forEach(function (t) {
        var tr = A.el("tr");
        tr.appendChild(A.el("td", "h2a-usage-title", t.name || t.id));
        tr.appendChild(A.el("td", "", (t.cron || "—") + " · " + (t.timezone || "—")));
        tr.appendChild(A.el("td", "", t.enabled ? "启用" : "停用"));
        tr.appendChild(A.el("td", "is-num", t.enabled ? A.fmtDateTime(t.next_run_at) : "—"));
        tr.appendChild(A.el("td", "", t.last_status || "—"));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody); wrap.appendChild(table); els.automations.appendChild(wrap);
    }

    function renderBalance(balance) {
      if (!els.balance) return;
      if (!balance) {
        els.balance.textContent = "点击右侧按钮查询当前用户 DeepSeek 余额（不会自动请求）";
        if (els.balanceHint) els.balanceHint.textContent = "";
        return;
      }
      if (balance.ok) {
        var parts = (balance.balances || []).map(function (b) { return (b.total || "—") + " " + (b.currency || ""); });
        els.balance.textContent = "可用余额：" + (parts.join(" / ") || "—") + (balance.available === false ? "（账户不可用）" : "");
        if (els.balanceHint) els.balanceHint.textContent = "查询时间 " + A.fmtDateTime((balance.checked_at || 0)) + (balance.cached ? "（缓存）" : "");
      } else {
        els.balance.textContent = balance.reason || "余额查询不可用";
        if (els.balanceHint) els.balanceHint.textContent = balance.supported === false ? "仅 DeepSeek API 支持" : "";
      }
    }

    function render(data) {
      renderSummary(data);
      renderDaily(data);
      renderSessions(data);
      renderAutomations(data);
      if (data.balance) renderBalance(data.balance);
      ok("统计生成于 " + A.fmtDateTime(data.generated_at));
    }

    async function load(includeBalance) {
      var data = await A.get("/api/usage" + (includeBalance ? "?balance=1" : ""));
      render(data);
      if (includeBalance && data.balance) renderBalance(data.balance);
      return data;
    }

    if (els.refresh) els.refresh.addEventListener("click", function () { load(false).catch(fail); });
    if (els.balanceBtn) {
      els.balanceBtn.addEventListener("click", function () {
        els.balanceBtn.disabled = true;
        els.balanceBtn.classList.add("is-loading");
        els.balance.textContent = "查询中…";
        if (els.balanceHint) els.balanceHint.textContent = "正在请求 DeepSeek /user/balance（6s 超时）…";
        load(true).then(function (data) {
          var bal = data && data.balance;
          if (bal && bal.ok) {
            if (A.toast) A.toast("余额：" + ((bal.balances || []).map(function (b) { return (b.total || "—") + " " + (b.currency || ""); }).join(" / ") || "—"), "success");
          } else if (bal && bal.reason) {
            if (A.toast) A.toast(bal.reason, "error");
          }
        }).catch(fail).then(function () {
          els.balanceBtn.disabled = false;
          els.balanceBtn.classList.remove("is-loading");
        });
      });
    }
    renderBalance(null);
    load(false).catch(fail);
  });
})();
