/* h2agent API config page: copy token/base, rotate/revoke, update/reset API session. */
(function () {
  "use strict";
  function ready(cb) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", cb);
    else cb();
  }
  ready(function () {
    var A = window.H2A;
    if (!A) return;
    var errorBox = document.querySelector("[data-api-error]");
    var okBox = document.querySelector("[data-api-ok]");
    function fail(error) {
      if (errorBox) A.showError(errorBox, error);
      if (error && error.message) A.toast(error.message, "error");
    }
    function ok(message) {
      if (okBox) { okBox.textContent = message; okBox.hidden = false; }
      if (errorBox) A.hideError(errorBox);
      A.toast(message, "success");
    }
    function post(payload) { return A.post("/api/api_config", payload); }
    function reloadSoon() { window.setTimeout(function () { window.location.reload(); }, 500); }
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
    async function copyValue(text) {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* fallback */ }
      }
      var ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", "");
      ta.style.position = "fixed"; ta.style.left = "-9999px";
      document.body.appendChild(ta); ta.select();
      var done = false;
      try { done = document.execCommand("copy"); } catch (e) { done = false; }
      document.body.removeChild(ta);
      return done;
    }
    A.qsa("[data-api-copy]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var target = btn.getAttribute("data-api-copy") || "";
        var field = document.getElementById(target);
        var value = field ? String(field.value || "") : "";
        if (!value) { fail(new Error("暂无可复制的内容")); return; }
        var done = await copyValue(value);
        if (done) ok("已复制到剪贴板");
        else fail(new Error("复制失败，请手动选中复制"));
      });
    });
    A.qsa("[data-api-action]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var action = btn.getAttribute("data-api-action") || "";
        var payload = { action: action };
        if (action === "rotate") {
          if (!window.confirm("轮换 Token 后旧 Token 立即失效，确定继续？")) return;
        } else if (action === "revoke") {
          if (!window.confirm("吊销 Token 后 API 立即无法调用（API 会话保留），确定继续？")) return;
        } else if (action === "update_session") {
          var modelEl = document.querySelector("[data-api-model]");
          var reasoningEl = document.querySelector("[data-api-reasoning]");
          var permissionEl = document.querySelector("[data-api-permission]");
          if (modelEl && modelEl.value) payload.model = modelEl.value;
          if (reasoningEl && reasoningEl.value) payload.reasoning = reasoningEl.value;
          if (permissionEl && permissionEl.value) payload.permission = permissionEl.value;
        } else if (action === "reset_session") {
          var presetEl = document.querySelector("[data-api-preset]");
          if (presetEl && presetEl.value) payload.preset = presetEl.value;
          if (!window.confirm("重建 API 会话将新建一个会话并让后续 API 调用复用它（旧会话保留在 Web 历史中），确定继续？")) return;
        }
        var label = action === "rotate" ? "轮换中…" : action === "revoke" ? "吊销中…" : "保存中…";
        setBusy(btn, true, label);
        try {
          var res = await post(payload);
          var data = res || {};
          if (action === "rotate") ok("Token 已轮换，旧 Token 已失效，正在刷新…");
          else if (action === "revoke") ok("Token 已吊销，正在刷新…");
          else if (action === "update_session") ok("API 会话设置已保存，正在刷新…");
          else ok((data.session && data.session.exists ? "API 会话已重建" : "API 会话已创建") + "，正在刷新…");
          reloadSoon();
        } catch (error) {
          fail(error);
          setBusy(btn, false);
        }
      });
    });
  });
})();
