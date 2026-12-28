/* h2agent 自托管副本：同步自 project/sys/http/static/js/api.js；h2agent 登录/账户页用同源脚本，避免依赖 sys 管理端口（公网不暴露 5888）。改动请同步两边并由 tests 校验。 */
/* Same-origin JSON API helper; errors carry code/status/message. */
(function () {
  "use strict";

  function buildError(message, code, status, payload) {
    var error = new Error(message || "请求失败");
    error.name = "H2ApiError";
    error.code = code || "";
    error.status = status || 0;
    error.payload = payload || null;
    return error;
  }

  async function request(path, options) {
    var opts = options || {};
    var headers = { accept: "application/json" };
    if (opts.headers) {
      for (var key in opts.headers) {
        if (Object.prototype.hasOwnProperty.call(opts.headers, key)) headers[key] = opts.headers[key];
      }
    }
    var init = { method: opts.method || "GET", headers: headers, credentials: "same-origin" };
    if (opts.body !== undefined && opts.body !== null) {
      if (typeof opts.body === "string") {
        init.body = opts.body;
      } else {
        headers["content-type"] = "application/json";
        init.body = JSON.stringify(opts.body);
      }
    }
    var response;
    try {
      response = await fetch(path, init);
    } catch (error) {
      throw buildError("网络请求失败，请检查服务是否运行", "NETWORK", 0, null);
    }
    var payload = null;
    try {
      payload = await response.json();
    } catch (error) {
      payload = null;
    }
    if (!response.ok || (payload && payload.ok === false)) {
      var message = (payload && (payload.message || payload.detail)) || "HTTP " + response.status;
      var code = (payload && payload.code) || "HTTP_" + response.status;
      throw buildError(message, code, response.status, payload);
    }
    return payload;
  }

  function get(path, query) {
    var url = path;
    if (query) {
      var params = new URLSearchParams();
      for (var key in query) {
        if (Object.prototype.hasOwnProperty.call(query, key) && query[key] !== undefined && query[key] !== null) {
          params.set(key, String(query[key]));
        }
      }
      var text = params.toString();
      if (text) url += (url.indexOf("?") >= 0 ? "&" : "?") + text;
    }
    return request(url, { method: "GET" });
  }

  function post(path, body) {
    return request(path, { method: "POST", body: body || {} });
  }

  window.H2API = { request: request, get: get, post: post };
})();
