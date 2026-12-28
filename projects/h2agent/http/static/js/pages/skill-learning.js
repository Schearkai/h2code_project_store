/* h2agent skill-learning page: extract/activate/archive/restore/delete/prune/set_policy. */
(function () {
  "use strict";
  function ready(cb) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", cb);
    else cb();
  }
  ready(function () {
    var A = window.H2A;
    if (!A) return;
    var errorBox = document.querySelector("[data-skill-error]");
    var okBox = document.querySelector("[data-skill-ok]");
    function fail(error) {
      if (errorBox) A.showError(errorBox, error);
      if (error && error.message) A.toast(error.message, "error");
    }
    function ok(message) {
      if (okBox) { okBox.textContent = message; okBox.hidden = false; }
      if (errorBox) A.hideError(errorBox);
      A.toast(message, "success");
    }
    function post(payload) {
      return A.post("/api/skill_learning", payload);
    }
    function reloadSoon() {
      window.setTimeout(function () { window.location.reload(); }, 450);
    }
    function setBusy(btn, busy, busyText) {
      if (!btn) return;
      btn.disabled = busy;
      btn.classList.toggle("is-loading", busy);
      if (busyText) {
        if (!btn.getAttribute("data-label")) btn.setAttribute("data-label", btn.textContent || "");
        btn.textContent = busyText;
      } else if (btn.getAttribute("data-label")) {
        btn.textContent = btn.getAttribute("data-label");
      }
    }

    A.qsa("[data-skill-extract]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var sid = btn.getAttribute("data-skill-extract") || "";
        setBusy(btn, true, "提炼中…");
        try {
          var res = await post({ action: "extract", session_id: sid });
          var data = res || {};
          if (data.eligible) {
            var skillStatus = data.status === "active"
              ? "已启用"
              : (data.status === "quarantined" ? "已隔离" : "待启用");
            ok("已处理技能：" + String(data.name || "") + "（" + skillStatus + "），正在刷新…");
            reloadSoon();
          } else {
            ok(String(data.reason || "该会话暂未生成技能"));
            setBusy(btn, false);
          }
        } catch (error) {
          fail(error);
          setBusy(btn, false);
        }
      });
    });

    A.qsa("[data-skill-action]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var action = btn.getAttribute("data-skill-action") || "";
        var name = btn.getAttribute("data-skill-name") || "";
        var risk = btn.getAttribute("data-skill-risk") || "";
        var labels = {
          activate: "启用技能「" + name + "」？启用后会进入 agent 技能目录。",
          archive: "让「" + name + "」进入休眠？休眠后可唤醒为草稿。",
          restore: "唤醒「" + name + "」为草稿（不会自动启用）？",
          "delete": "永久删除技能「" + name + "」？此操作不可恢复；如需保留请先休眠。"
        };
        if (risk === "high" && action === "activate") {
          labels.activate =
            "解除隔离并启用高风险技能「" + name + "」？它可能包含 bash、删除等步骤，确认可信后再继续。";
        }
        if (labels[action] && !window.confirm(labels[action])) return;
        setBusy(btn, true);
        try {
          await post({ action: action, name: name });
          ok("操作成功，正在刷新…");
          reloadSoon();
        } catch (error) {
          fail(error);
          setBusy(btn, false);
        }
      });
    });

    var pruneBtn = document.querySelector("[data-skill-prune]");
    if (pruneBtn) {
      pruneBtn.addEventListener("click", async function () {
        setBusy(pruneBtn, true, "清理中…");
        try {
          var res = await post({ action: "prune" });
          var data = res || {};
          ok(
            "清理完成：休眠 " + ((data.archived || []).length) +
            " 个，移入回收站 " + ((data.trashed || []).length) +
            " 个，正在刷新…"
          );
          reloadSoon();
        } catch (error) {
          fail(error);
          setBusy(pruneBtn, false);
        }
      });
    }

    var riskBtn = document.querySelector("[data-skill-auto-high-risk]");
    if (riskBtn) {
      riskBtn.addEventListener("click", async function () {
        var enabled = riskBtn.getAttribute("data-skill-risk-enabled") === "true";
        var next = !enabled;
        var message = next
          ? "允许高风险技能满足跨会话证据后自动启用？现有隔离项仍需手动解除。"
          : "关闭高风险自动放行？后续新的高风险技能将重新进入隔离区。";
        if (!window.confirm(message)) return;
        setBusy(riskBtn, true);
        try {
          await post({ action: "set_policy", auto_enable_high_risk: next });
          ok((next ? "已允许" : "已关闭") + "高风险自动放行，正在刷新…");
          reloadSoon();
        } catch (error) {
          fail(error);
          setBusy(riskBtn, false);
        }
      });
    }
  });
})();
