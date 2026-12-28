/* 401 session guard: API 返回 401（会话失效/服务重启）时放弃陈旧页面并回登录页。
 * 401 guard: leave a stale page for /login when an API call returns 401 (session gone),
 * except auth endpoints (/api/login|logout|state|setup); login page itself never loops. */
(function () {
  "use strict";
  if (window.__h2AuthGuardInstalled) return;
  window.__h2AuthGuardInstalled = true;

  function isLoginPage() {
    var path = (window.location && window.location.pathname) || "";
    return path === "/login" || path === "/logout" || path === "/setup" || path.indexOf("/login/") === 0;
  }

  function isAuthEndpoint(url) {
    var clean = String(url || "").split("#")[0].split("?")[0];
    return /\/api\/(?:login|logout|state|setup)\/?$/.test(clean);
  }

  function loginTarget() {
    var loc = window.location || {};
    var next = (loc.pathname || "/") + (loc.search || "");
    return "/login?next=" + encodeURIComponent(next);
  }

  function redirectToLogin() {
    if (window.__h2AuthRedirecting || isLoginPage()) return;
    window.__h2AuthRedirecting = true;
    try {
      document.documentElement.setAttribute("data-auth-expired", "1");
      var nodes = document.querySelectorAll("[data-auth-expired-note]");
      for (var i = 0; i < nodes.length; i++) nodes[i].hidden = false;
    } catch (e) { /* ignore */ }
    var target = loginTarget();
    try {
      window.location.replace(target);
    } catch (e) {
      window.location.href = target;
    }
  }

  function check401(response, url) {
    if (response && response.status === 401 && !isAuthEndpoint(url)) redirectToLogin();
    return response;
  }

  var originalFetch = window.fetch;
  if (typeof originalFetch === "function") {
    window.fetch = function (input, init) {
      var url = typeof input === "string" ? input : (input && input.url) || "";
      return originalFetch.call(this, input, init).then(function (response) {
        return check401(response, url);
      });
    };
  }

  if (window.XMLHttpRequest && window.XMLHttpRequest.prototype) {
    var xhrProto = window.XMLHttpRequest.prototype;
    var originalOpen = xhrProto.open;
    xhrProto.open = function (method, url) {
      this.__h2AuthUrl = url;
      return originalOpen.apply(this, arguments);
    };
    var originalSend = xhrProto.send;
    xhrProto.send = function () {
      var xhr = this;
      xhr.addEventListener("load", function () {
        if (xhr.status === 401 && !isAuthEndpoint(xhr.__h2AuthUrl)) redirectToLogin();
      });
      return originalSend.apply(this, arguments);
    };
  }

  window.H2AUTH = { redirectToLogin: redirectToLogin, loginTarget: loginTarget };
})();
