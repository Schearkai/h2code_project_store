/* h2agent shared helpers: API, DOM, formatting, safe text rendering. */
(function () {
  "use strict";

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function setText(node, value) {
    if (!node) return;
    node.textContent = value === null || value === undefined || value === "" ? "—" : String(value);
  }

  function showError(node, error) {
    if (!node) return;
    var msg = (error && (error.message || error.code)) || "请求失败";
    if (error && error.code && msg.indexOf(error.code) < 0) msg += " (" + error.code + ")";
    node.textContent = msg;
    node.hidden = false;
  }

  function hideError(node) {
    if (!node) return;
    node.textContent = "";
    node.hidden = true;
  }

  function parseError(status, data) {
    var err = new Error((data && (data.message || data.code)) || ("请求失败（HTTP " + status + "）"));
    err.status = status;
    err.code = (data && data.code) || "";
    return err;
  }

  async function request(method, url, body) {
    var options = {
      method: method,
      credentials: "same-origin",
      headers: { Accept: "application/json" }
    };
    if (body !== undefined && body !== null) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    var resp;
    try {
      resp = await fetch(url, options);
    } catch (networkError) {
      var netErr = new Error("网络请求失败，请检查服务是否运行");
      netErr.cause = networkError;
      throw netErr;
    }
    var data = null;
    try {
      data = await resp.json();
    } catch (parseFailure) {
      data = null;
    }
    if (!resp.ok || (data && data.ok === false)) {
      var err = parseError(resp.status, data);
      if (resp.status === 401) {
        window.location.href = "/login?next=" + encodeURIComponent(window.location.pathname + window.location.search);
      }
      throw err;
    }
    if (data === null) {
      throw parseError(resp.status, { message: "服务端返回了无法解析的数据" });
    }
    return data;
  }

  function get(url) {
    return request("GET", url, null);
  }

  function post(url, body) {
    return request("POST", url, body || {});
  }

  function pad2(value) {
    return value < 10 ? "0" + value : String(value);
  }

  function fmtTime(epoch) {
    if (!epoch) return "—";
    var date = new Date(Number(epoch) * 1000);
    if (isNaN(date.getTime())) return "—";
    return pad2(date.getHours()) + ":" + pad2(date.getMinutes()) + ":" + pad2(date.getSeconds());
  }

  function fmtDateTime(epoch) {
    if (!epoch) return "—";
    var date = new Date(Number(epoch) * 1000);
    if (isNaN(date.getTime())) return "—";
    return date.getFullYear() + "-" + pad2(date.getMonth() + 1) + "-" + pad2(date.getDate()) + " " +
      pad2(date.getHours()) + ":" + pad2(date.getMinutes()) + ":" + pad2(date.getSeconds());
  }

  function fmtNum(value) {
    if (value === null || value === undefined || isNaN(Number(value))) return "—";
    return Number(value).toLocaleString();
  }

  function fmtSize(bytes) {
    if (bytes === null || bytes === undefined || isNaN(Number(bytes))) return "—";
    var n = Number(bytes);
    if (n >= 1048576) return (n / 1048576).toFixed(1) + " MB";
    if (n >= 1024) return Math.round(n / 1024) + " KB";
    return n + " B";
  }

  function renderText(container, text) {
    var lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
    var inCode = false;
    var buffer = [];
    var codeLines = [];
    function flushParagraph() {
      if (!buffer.length) return;
      var p = el("p", "", buffer.join("\n"));
      container.appendChild(p);
      buffer = [];
    }
    function flushCode() {
      if (!codeLines.length) return;
      var pre = el("pre");
      var code = el("code", "", codeLines.join("\n"));
      pre.appendChild(code);
      container.appendChild(pre);
      codeLines = [];
    }
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (line.trim().indexOf("\u0060\u0060\u0060") === 0) {
        if (inCode) {
          flushCode();
          inCode = false;
        } else {
          flushParagraph();
          inCode = true;
        }
        continue;
      }
      if (inCode) {
        codeLines.push(line);
      } else if (line.trim() === "") {
        flushParagraph();
      } else {
        buffer.push(line);
      }
    }
    if (inCode) flushCode();
    flushParagraph();
    if (!container.firstChild) {
      container.appendChild(el("p", "", String(text || "")));
    }
  }

  function badge(text, tone) {
    return el("span", "badge badge-" + (tone || "neutral"), text);
  }

  function icon(name, className) {
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "ico" + (className ? " " + className : ""));
    svg.setAttribute("width", "18");
    svg.setAttribute("height", "18");
    svg.setAttribute("aria-hidden", "true");
    var use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#i-" + String(name || "file"));
    svg.appendChild(use);
    return svg;
  }

  function fmtShort(epoch) {
    if (!epoch) return "";
    var date = new Date(Number(epoch) * 1000);
    if (isNaN(date.getTime())) return "";
    var now = new Date();
    var sameDay = date.toDateString() === now.toDateString();
    if (sameDay) return pad2(date.getHours()) + ":" + pad2(date.getMinutes());
    return (date.getMonth() + 1) + "-" + pad2(date.getDate());
  }

  function copy(text) {
    var value = String(text || "");
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(value).catch(function () { return fallbackCopy(value); });
    }
    return Promise.resolve(fallbackCopy(value));
  }

  function fallbackCopy(value) {
    var area = document.createElement("textarea");
    area.value = value;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try { document.execCommand("copy"); } catch (err) { /* ignore */ }
    document.body.removeChild(area);
  }

  function toast(message, tone) {
    var host = document.querySelector("[data-toasts]");
    if (!host) return;
    var node = el("div", "toast" + (tone ? " is-" + tone : ""), message);
    host.appendChild(node);
    window.setTimeout(function () {
      if (node.parentNode) node.parentNode.removeChild(node);
    }, 2600);
  }

  function cacheHitRate(cacheRead, prompt) {
    var p = Number(prompt) || 0;
    if (p <= 0) return null;
    var r = (Number(cacheRead) || 0) / p * 100;
    if (!isFinite(r)) return null;
    return Math.max(0, Math.min(100, Math.round(r * 10) / 10));
  }

  function fmtPct(rate) {
    if (rate === null || rate === undefined) return "—";
    return (Math.round(rate * 10) / 10).toFixed(1).replace(/\.0$/, "") + "%";
  }

  window.H2A = {
    icon: icon,
    copy: copy,
    toast: toast,
    fmtShort: fmtShort,
    qs: function (sel, root) { return (root || document).querySelector(sel); },
    qsa: function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); },
    el: el,
    clear: clear,
    setText: setText,
    showError: showError,
    hideError: hideError,
    get: get,
    post: post,
    fmtTime: fmtTime,
    fmtDateTime: fmtDateTime,
    fmtNum: fmtNum,
    fmtSize: fmtSize,
    cacheHitRate: cacheHitRate,
    fmtPct: fmtPct,
    renderText: renderText,
    badge: badge
  };
})();
