/* h2agent plugins manager: tabs, profile plugins, market, MCP, tools, skills. */
(function () {
  "use strict";
  function ready(cb) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", cb);
    else cb();
  }
  ready(function () {
    var A = window.H2A;
    if (!A) return;
    var errorBox = document.querySelector("[data-h2a-plugin-error]");
    var okBox = document.querySelector("[data-h2a-plugin-ok]");
    function fail(error) {
      if (errorBox) A.showError(errorBox, error);
      if (error && error.message) A.toast(error.message, "error");
    }
    function ok(message) {
      if (okBox) { okBox.textContent = message; okBox.hidden = false; }
      if (errorBox) A.hideError(errorBox);
      A.toast(message, "success");
    }
    function pluginJobName(job) {
      var label = String((job && job.label) || "后台任务");
      var target = String((job && job.target) || "");
      if (target.length > 80) target = target.slice(0, 77) + "...";
      return target ? label + " " + target : label;
    }
    function waitForPluginJob(job, autoRefresh) {
      return new Promise(function (resolve, reject) {
        var started = Date.now();
        var name = pluginJobName(job);
        var tail = autoRefresh === false ? "" : "，完成后自动刷新…";
        if (errorBox) A.hideError(errorBox);
        if (okBox) {
          okBox.hidden = false;
          okBox.textContent = name + "已转入后台，页面可继续操作" + tail;
        }
        function step() {
          A.post("/api/plugins", { action: "job_status", id: job.id }).then(function (res) {
            var cur = res && res.job;
            if (!cur) {
              reject(new Error("后台任务状态丢失，请刷新页面查看结果"));
              return;
            }
            if (cur.status === "success") {
              resolve(cur);
              return;
            }
            if (cur.status === "error") {
              reject(new Error(cur.error || "后台任务失败"));
              return;
            }
            if (okBox) {
              okBox.hidden = false;
              okBox.textContent = name + (cur.status === "queued" ? "排队中" : "正在后台执行") +
                "，页面可继续操作" + tail;
            }
            if (Date.now() - started > 1800000) {
              reject(new Error("后台任务等待超时，请刷新页面查看结果"));
              return;
            }
            window.setTimeout(step, 1000);
          }).catch(reject);
        }
        step();
      });
    }
    function post(payload) {
      return A.post("/api/plugins", payload).then(function (res) {
        if (res && res.queued && res.job && res.job.id) return waitForPluginJob(res.job);
        return res;
      });
    }
    function setBusy(btn, busy) {
      if (!btn) return;
      btn.disabled = busy;
      btn.classList.toggle("is-loading", busy);
    }
    function reloadSoon() {
      window.setTimeout(function () { window.location.reload(); }, 300);
    }
    function resumeBackgroundJobs() {
      A.post("/api/plugins", { action: "job_list", active: true }).then(function (res) {
        var active = (res && res.jobs) || [];
        if (!active.length) return;
        var pending = active.length;
        var failed = null;
        function done(error) {
          if (error && !failed) failed = error;
          pending -= 1;
          if (pending > 0) return;
          if (failed) {
            fail(failed);
            return;
          }
          ok("后台插件任务已完成，请刷新页面查看最新插件列表。");
        }
        active.forEach(function (job) {
          waitForPluginJob(job, false).then(function () { done(null); }).catch(done);
        });
      }).catch(function () {});
    }

    // ---------- merged learning plugin: independent feature switches ----------
    A.qsa("[data-feature-toggle]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var feature = btn.getAttribute("data-feature-toggle") || "";
        var enabled = btn.getAttribute("data-feature-enabled") === "true";
        var next = !enabled;
        setBusy(btn, true);
        try {
          await post({ action: "toggle_feature", feature: feature, enabled: next });
          ok((next ? "已开启 " : "已关闭 ") + feature + "，正在刷新…");
          reloadSoon();
        } catch (error) {
          fail(error);
          setBusy(btn, false);
        }
      });
    });

    // ---------- official plugins: lazy list + update reminders + README + system-only install ----------
    var officialLoaded = false;
    var officialLoading = false;
    var README_BLOCKED_TAGS = { SCRIPT: 1, STYLE: 1, IFRAME: 1, OBJECT: 1, EMBED: 1, FORM: 1, INPUT: 1, BUTTON: 1, TEXTAREA: 1, SELECT: 1, SVG: 1, MATH: 1, VIDEO: 1, AUDIO: 1, CANVAS: 1, LINK: 1, META: 1 };
    var README_ALLOWED_TAGS = { H1: 1, H2: 1, H3: 1, H4: 1, H5: 1, H6: 1, P: 1, UL: 1, OL: 1, LI: 1, PRE: 1, CODE: 1, BLOCKQUOTE: 1, A: 1, STRONG: 1, EM: 1, B: 1, I: 1, DEL: 1, HR: 1, BR: 1, TABLE: 1, THEAD: 1, TBODY: 1, TR: 1, TH: 1, TD: 1, IMG: 1, SPAN: 1 };
    function officialEl(sel) { return document.querySelector(sel); }
    function officialStatus(text, tone) {
      var node = officialEl("[data-h2a-official-status]");
      if (!node) return;
      node.textContent = String(text || "");
      node.classList.toggle("ui-text-danger", tone === "danger");
      node.classList.toggle("ui-text-success", tone === "success");
      node.classList.toggle("ui-text-muted", tone !== "danger" && tone !== "success");
    }
    function officialSourceLabel(item) {
      var source = String((item && item.source) || "official");
      return source === "official" ? "官方" : source;
    }
    function officialUpdateCount(data) {
      if (data && typeof data.update_count === "number") return Math.max(0, data.update_count);
      var items = (data && data.items) || [];
      return items.filter(function (item) {
        return !!(item && item.update_available);
      }).length;
    }
    function syncOfficialTabBadge(count) {
      var tab = document.querySelector('[data-plugin-tab="official"]');
      if (!tab) return;
      var old = tab.querySelector("[data-h2a-official-update-badge]");
      if (old && old.parentNode) old.parentNode.removeChild(old);
      tab.setAttribute("data-h2a-official-update-count", String(count || 0));
      if (!count) return;
      var badge = A.el("span", "badge badge-warning", count + " 可更新");
      badge.setAttribute("data-h2a-official-update-badge", "1");
      badge.setAttribute("title", count + " 个官方插件可更新");
      tab.appendChild(badge);
    }
    function syncOfficialUpdateNotice(count, isSystem) {
      var notice = officialEl("[data-h2a-official-updates]");
      if (notice) {
        if (count > 0) {
          notice.textContent = "有 " + count + " 个官方插件可更新" +
            (isSystem ? "：点击「更新官方插件」逐个更新（沿用官方安装流程）。" : "；仅 system 可更新。");
          notice.hidden = false;
        } else {
          notice.textContent = "";
          notice.hidden = true;
        }
      }
      syncOfficialTabBadge(count);
    }
    function readmeSafeUrl(raw, allowMail) {
      var value = String(raw || "").trim();
      if (!value) return "";
      if (/^https?:\/\//i.test(value)) return value;
      if (allowMail && /^mailto:/i.test(value)) return value;
      return "";
    }
    function readmeDecorate(node) {
      var tag = node.tagName;
      if (tag === "H1") { node.style.fontSize = "19px"; node.style.margin = "14px 0 8px"; }
      else if (tag === "H2") { node.style.fontSize = "16.5px"; node.style.margin = "14px 0 7px"; }
      else if (tag === "H3" || tag === "H4" || tag === "H5" || tag === "H6") { node.style.fontSize = "14px"; node.style.margin = "12px 0 6px"; }
      else if (tag === "P") { node.style.margin = "0 0 9px"; node.style.lineHeight = "1.7"; }
      else if (tag === "UL" || tag === "OL") { node.style.margin = "4px 0 10px"; node.style.paddingLeft = "22px"; }
      else if (tag === "LI") { node.style.margin = "3px 0"; node.style.lineHeight = "1.65"; }
      else if (tag === "PRE") { node.style.cssText = "margin:8px 0;padding:10px 12px;border-radius:8px;background:var(--surface-2,#232325);border:1px solid var(--border);overflow:auto;font-family:var(--mono,monospace);font-size:12px;line-height:1.55;"; }
      else if (tag === "CODE") {
        if (!node.parentNode || node.parentNode.tagName !== "PRE") {
          node.style.cssText = "padding:1px 5px;border-radius:5px;background:rgba(255,255,255,0.07);font-family:var(--mono,monospace);font-size:0.9em;";
        }
      }
      else if (tag === "BLOCKQUOTE") { node.style.margin = "8px 0"; node.style.padding = "2px 12px"; node.style.borderLeft = "2px solid var(--border-strong,var(--border))"; node.style.color = "var(--muted)"; }
      else if (tag === "TABLE") { node.style.borderCollapse = "collapse"; node.style.margin = "8px 0 12px"; node.style.fontSize = "12.5px"; node.style.display = "block"; node.style.overflowX = "auto"; }
      else if (tag === "TH" || tag === "TD") {
        node.style.border = "1px solid var(--border)";
        node.style.padding = "6px 9px";
        node.style.textAlign = "left";
        if (tag === "TH") node.style.fontWeight = "600";
      }
      else if (tag === "IMG") { node.style.maxWidth = "100%"; node.style.borderRadius = "8px"; node.style.border = "1px solid var(--border)"; }
      else if (tag === "A") { node.style.color = "var(--accent-2,var(--accent))"; node.style.textDecoration = "underline"; }
      else if (tag === "HR") { node.style.border = "0"; node.style.borderTop = "1px solid var(--border)"; node.style.margin = "12px 0"; }
    }
    function appendReadmeNodes(parent, source) {
      if (!source) return;
      for (var child = source.firstChild; child; child = child.nextSibling) {
        if (child.nodeType === 3) {
          parent.appendChild(document.createTextNode(child.nodeValue || ""));
          continue;
        }
        if (child.nodeType !== 1) continue;
        var tag = String(child.tagName || "").toUpperCase();
        if (README_BLOCKED_TAGS[tag]) continue;
        if (!README_ALLOWED_TAGS[tag]) {
          appendReadmeNodes(parent, child);
          continue;
        }
        if (tag === "IMG") {
          var src = readmeSafeUrl(child.getAttribute("src"), false);
          if (!/^https?:\/\//i.test(src)) continue;
          var img = document.createElement("img");
          img.setAttribute("src", src);
          img.setAttribute("alt", String(child.getAttribute("alt") || ""));
          img.setAttribute("loading", "lazy");
          img.setAttribute("referrerpolicy", "no-referrer");
          readmeDecorate(img);
          parent.appendChild(img);
          continue;
        }
        if (tag === "A") {
          var href = readmeSafeUrl(child.getAttribute("href"), true);
          var link = document.createElement("a");
          if (href) {
            link.setAttribute("href", href);
            link.setAttribute("target", "_blank");
            link.setAttribute("rel", "noopener noreferrer");
          }
          readmeDecorate(link);
          parent.appendChild(link);
          appendReadmeNodes(link, child);
          continue;
        }
        var el = document.createElement(tag.toLowerCase());
        readmeDecorate(el);
        parent.appendChild(el);
        appendReadmeNodes(el, child);
      }
    }
    function renderReadmeContent(container, payload) {
      A.clear(container);
      var htmlText = (payload && typeof payload.html === "string") ? payload.html : "";
      if (htmlText && typeof window.DOMParser === "function") {
        try {
          var doc = new window.DOMParser().parseFromString(htmlText, "text/html");
          appendReadmeNodes(container, doc.body);
          if (container.firstChild) return;
        } catch (e) { /* fall back to markdown text below */ }
      }
      var markdown = (payload && typeof payload.markdown === "string") ? payload.markdown : "";
      if (markdown) {
        var pre = A.el("pre", "plugin-readme-plain", markdown);
        pre.style.cssText = "white-space:pre-wrap;word-break:break-word;margin:0;font-family:var(--mono,monospace);font-size:12px;line-height:1.6;";
        container.appendChild(pre);
        return;
      }
      container.appendChild(A.el("p", "plugin-empty-hint", "README 内容为空。"));
    }
    function officialReadmeDialog() { return officialEl("[data-h2a-official-readme-dialog]"); }
    function styleReadmeDialog(dialog) {
      if (!dialog || dialog.getAttribute("data-h2a-readme-styled") === "1") return;
      dialog.style.cssText = "width:min(900px,94vw);max-height:86vh;padding:0;border:1px solid var(--border);border-radius:14px;background:var(--surface,#1b1b1d);color:var(--text,#e8e8ea);box-shadow:0 24px 70px rgba(0,0,0,0.45);";
      var head = dialog.querySelector(".plugin-readme-head");
      if (head) head.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 16px;border-bottom:1px solid var(--border);";
      var body = dialog.querySelector("[data-h2a-official-readme-body]");
      if (body) body.style.cssText = "padding:14px 18px 18px;overflow:auto;max-height:calc(86vh - 64px);";
      dialog.setAttribute("data-h2a-readme-styled", "1");
    }
    function closeOfficialReadme() {
      var dialog = officialReadmeDialog();
      if (!dialog) return;
      if (typeof dialog.close === "function") dialog.close();
      else dialog.removeAttribute("open");
    }
    function openOfficialReadme(item, btn) {
      var id = String((item && item.id) || "").trim();
      var dialog = officialReadmeDialog();
      if (!id || !dialog) { fail(new Error("官方插件 README 不可用")); return; }
      styleReadmeDialog(dialog);
      var title = dialog.querySelector("[data-h2a-official-readme-title]");
      var meta = dialog.querySelector("[data-h2a-official-readme-meta]");
      var body = dialog.querySelector("[data-h2a-official-readme-body]");
      if (title) title.textContent = String((item && (item.name || item.plugin_id)) || id) + " · README";
      if (meta) meta.textContent = "v" + String((item && item.version) || "—");
      if (body) {
        A.clear(body);
        var loading = A.el("p", "plugin-readme-status", "正在加载 README…");
        loading.style.cssText = "margin:0;color:var(--muted);";
        body.appendChild(loading);
      }
      if (typeof dialog.showModal === "function") {
        if (!dialog.open) dialog.showModal();
      } else {
        dialog.setAttribute("open", "");
      }
      setBusy(btn, true);
      post({ action: "official_readme", id: id }).then(function (res) {
        setBusy(btn, false);
        if (title) title.textContent = String((res && res.name) || (item && (item.name || item.plugin_id)) || id) + " · README";
        if (meta) meta.textContent = "v" + String((res && res.version) || (item && item.version) || "—");
        if (body) renderReadmeContent(body, res);
      }).catch(function (e) {
        setBusy(btn, false);
        if (body) {
          A.clear(body);
          var msg = (e && e.message) ? e.message : "未知错误";
          var errorNode = A.el("p", "plugin-readme-error", "加载 README 失败：" + msg);
          errorNode.style.cssText = "margin:0;color:var(--red);";
          body.appendChild(errorNode);
        }
        fail(e);
      });
    }
    function renderOfficial(data) {
      var box = officialEl("[data-h2a-official-list]");
      if (!box) return;
      A.clear(box);
      var isSystem = box.getAttribute("data-h2a-official-role") === "system";
      var items = (data && data.items) || [];
      syncOfficialUpdateNotice(officialUpdateCount(data), isSystem);
      if (!items.length) {
        box.appendChild(A.el("div", "plugin-empty-hint", "官网暂无已审批通过的官方插件。"));
        return;
      }
      items.forEach(function (item) {
        var id = String((item && item.id) || "");
        var installed = !!(item && item.installed);
        var updateAvailable = installed && !!(item && item.update_available);
        var hasReadme = !!(item && item.has_readme);
        var row = A.el("div", "plugin-row plugin-market-row");
        row.setAttribute("data-h2a-official-row", id);
        var title = A.el("div", "plugin-row-title");
        title.appendChild(A.el("strong", "", item.name || item.plugin_id || id || "未命名插件"));
        title.appendChild(A.el("code", "plugin-tool-name", item.plugin_id || id));
        title.appendChild(A.el("span", "badge badge-info", "官方"));
        if (installed) {
          title.appendChild(A.el("span", "badge badge-success", "已安装"));
        } else if (item.version) {
          title.appendChild(A.el("span", "badge badge-neutral", "v" + item.version));
        }
        if (updateAvailable) {
          title.appendChild(A.el("span", "badge badge-warning", "可更新至 v" + (item.version || "—")));
        }
        row.appendChild(title);
        row.appendChild(A.el("p", "plugin-row-desc", item.description || "（无描述）"));
        var meta = A.el("div", "plugin-row-meta");
        meta.appendChild(A.el("span", "", "版本 " + (item.version || "—")));
        meta.appendChild(A.el("span", "", "plugin_id " + (item.plugin_id || "—")));
        meta.appendChild(A.el("span", "", "许可证 " + (item.license || "—")));
        meta.appendChild(A.el("span", "", "大小 " + (A.fmtSize ? A.fmtSize(item.size) : (item.size || "—"))));
        meta.appendChild(A.el("span", "", "来源 " + officialSourceLabel(item)));
        meta.appendChild(A.el("span", "", "已安装 " + (installed ? (item.installed_version || "是") : "否")));
        if (updateAvailable) meta.appendChild(A.el("span", "", "最新 " + (item.version || "—")));
        if (item.download_count) meta.appendChild(A.el("span", "", "下载 " + item.download_count + " 次"));
        row.appendChild(meta);
        var actions = A.el("div", "plugin-row-actions");
        if (hasReadme) {
          var readBtn = A.el("button", "btn btn-secondary btn-sm", "查看 README");
          readBtn.type = "button";
          readBtn.setAttribute("data-h2a-official-readme", id);
          readBtn.addEventListener("click", function () { openOfficialReadme(item, readBtn); });
          actions.appendChild(readBtn);
        }
        if (updateAvailable && isSystem) {
          var updateBtn = A.el("button", "btn btn-primary btn-sm", "更新官方插件");
          updateBtn.type = "button";
          updateBtn.setAttribute("data-h2a-official-install", id);
          updateBtn.setAttribute("data-h2a-official-update", "true");
          updateBtn.setAttribute("title", "更新至 v" + (item.version || ""));
          updateBtn.addEventListener("click", function () { installOfficial(item, updateBtn); });
          actions.appendChild(updateBtn);
        } else if (updateAvailable) {
          actions.appendChild(A.el("span", "ui-text ui-text-xs ui-text-muted", "仅 system 可更新"));
        } else if (installed) {
          actions.appendChild(A.el("span", "ui-text ui-text-xs ui-text-success",
            "已安装" + (item.installed_version ? " " + item.installed_version : "")));
        } else if (isSystem) {
          var btn = A.el("button", "btn btn-primary btn-sm", "安装官方插件");
          btn.type = "button";
          btn.setAttribute("data-h2a-official-install", id);
          btn.addEventListener("click", function () { installOfficial(item, btn); });
          actions.appendChild(btn);
        } else {
          actions.appendChild(A.el("span", "ui-text ui-text-xs ui-text-muted", "仅 system 可安装"));
        }
        row.appendChild(actions);
        box.appendChild(row);
      });
    }
    function installOfficial(item, btn) {
      var id = String((item && item.id) || "").trim();
      if (!id) { fail(new Error("官方插件缺少 id，无法安装")); return; }
      var name = String((item && (item.name || item.plugin_id)) || id);
      var isUpdate = !!(item && item.installed && item.update_available);
      if (isUpdate) {
        if (!window.confirm("更新官方插件 " + name + "（已安装 v" + (item.installed_version || "?") + " → 可更新至 v" + (item.version || "?") + "）？将重新拉取官方列表确认条目，从官网下载 zip 并核对 sha256，再复用现有插件上传安装流程（校验/解压/注册/关闭运行泳道）；插件代码将以运行时权限执行，请确认来源可信。")) return;
      } else if (!window.confirm("安装官方插件 " + name + "？将重新拉取官方列表确认条目，从官网下载 zip 并核对 sha256，再复用现有插件上传安装流程（校验/解压/注册/关闭运行泳道）；插件代码将以运行时权限执行，请确认来源可信。")) {
        return;
      }
      setBusy(btn, true);
      post({ action: "official_install", id: id }).then(function (res) {
        var installed = (res && res.installed) || {};
        var installedId = installed.id || item.plugin_id || id;
        var installedVersion = installed.version ? " v" + installed.version : "";
        A.toast("官方插件 " + name + (isUpdate ? " 已更新" : " 已安装") + "（" + installedId + installedVersion + "），正在刷新…", "success");
        reloadSoon();
      }).catch(function (e) {
        setBusy(btn, false);
        fail(e);
      });
    }
    function runOfficialLoad() {
      if (officialLoading) return Promise.resolve();
      var box = officialEl("[data-h2a-official-list]");
      if (!box) return Promise.resolve();
      officialLoading = true;
      var refreshBtn = officialEl("[data-h2a-official-refresh]");
      if (refreshBtn) setBusy(refreshBtn, true);
      officialStatus("正在加载官网官方插件列表…", "muted");
      return post({ action: "official_list" }).then(function (data) {
        renderOfficial(data);
        var items = (data && data.items) || [];
        var updateCount = officialUpdateCount(data);
        var base = (data && data.base_url) ? String(data.base_url) : "";
        officialStatus(
          "已加载 " + items.length + " 个官方插件" +
          (updateCount ? "，其中 " + updateCount + " 个可更新" : "") +
          (base ? " · 来源 " + base : ""),
          "muted"
        );
        var sourceNode = officialEl("[data-h2a-official-source]");
        if (sourceNode && base) {
          sourceNode.textContent = "来源：h2code 官网公开插件 API（" + base + "；仅审批通过条目；安装/更新前核对 sha256，最大 512MB）";
        }
        officialLoaded = true;
      }).catch(function (e) {
        var message = (e && e.message) ? e.message : "未知错误";
        officialStatus("加载官方插件失败：" + message, "danger");
        fail(e);
      }).finally(function () {
        officialLoading = false;
        if (refreshBtn) setBusy(refreshBtn, false);
      });
    }
    function maybeLoadOfficial() {
      if (officialLoaded || officialLoading) return;
      runOfficialLoad();
    }
    var officialRefreshBtn = officialEl("[data-h2a-official-refresh]");
    if (officialRefreshBtn) {
      officialRefreshBtn.addEventListener("click", function () { runOfficialLoad(); });
    }
    (function initOfficialReadmeDialog() {
      var dialog = officialReadmeDialog();
      if (!dialog) return;
      styleReadmeDialog(dialog);
      var closeBtn = dialog.querySelector("[data-h2a-official-readme-close]");
      if (closeBtn) closeBtn.addEventListener("click", closeOfficialReadme);
      dialog.addEventListener("click", function (ev) {
        if (ev.target === dialog) closeOfficialReadme();
      });
    })();

    // ---------- tabs (secondary menu) ----------
    var tabs = A.qsa("[data-plugin-tab]");
    var panels = A.qsa("[data-plugin-panel]");
    function activateTab(name, updateHash) {
      var found = false;
      tabs.forEach(function (tab) {
        var active = tab.getAttribute("data-plugin-tab") === name;
        tab.classList.toggle("is-active", active);
        tab.setAttribute("aria-selected", active ? "true" : "false");
        tab.tabIndex = active ? 0 : -1;
        if (active) found = true;
      });
      if (!found) { activateTab("plugins", false); return; }
      panels.forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-plugin-panel") !== name;
      });
      if (name === "market") maybeLoadMarket();
      if (name === "official") maybeLoadOfficial();
      if (updateHash) {
        try { window.history.replaceState(null, "", "#" + name); } catch (e) { /* ignore */ }
        try { window.dispatchEvent(new CustomEvent("h2a:hashchange", { detail: { hash: "#" + name } })); } catch (e) { /* ignore */ }
      }
    }
    tabs.forEach(function (tab) {
      tab.addEventListener("click", function () { activateTab(tab.getAttribute("data-plugin-tab"), true); });
      tab.addEventListener("keydown", function (ev) {
        if (["ArrowLeft", "ArrowRight", "Home", "End"].indexOf(ev.key) < 0) return;
        ev.preventDefault();
        var i = tabs.indexOf(tab);
        var next = ev.key === "Home" ? tabs[0] : ev.key === "End" ? tabs[tabs.length - 1] : tabs[(i + (ev.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
        if (next) { next.click(); next.focus(); }
      });
    });
    A.qsa("[data-plugin-goto]").forEach(function (btn) {
      btn.addEventListener("click", function () { activateTab(btn.getAttribute("data-plugin-goto"), true); });
    });
    var initialTab = (window.location.hash || "").replace("#", "") || "plugins";
    activateTab(initialTab, false);
    window.addEventListener("hashchange", function () {
      activateTab((window.location.hash || "").replace("#", "") || "plugins", false);
    });

    // ---------- helpers: filter rows ----------
    function bindFilter(inputSel, rowSel, countSel, noun) {
      var input = document.querySelector(inputSel);
      var rows = A.qsa(rowSel);
      var count = document.querySelector(countSel);
      if (!input || !rows.length) return;
      function apply() {
        var needle = String(input.value || "").trim().toLowerCase();
        var shown = 0;
        rows.forEach(function (row) {
          var hit = !needle || String(row.getAttribute("data-search") || "").toLowerCase().indexOf(needle) >= 0;
          row.hidden = !hit;
          if (hit) shown += 1;
        });
        if (count) count.textContent = needle ? ("匹配 " + shown + " / " + rows.length + " 个" + noun) : ("共 " + rows.length + " 个" + noun);
      }
      input.addEventListener("input", apply);
    }
    bindFilter("[data-h2a-plugin-profile-search]", "[data-profile-row]", null, "插件");
    bindFilter("[data-h2a-plugin-market-search]", "[data-market-row]", null, "市场插件");

    // ---------- system builtin/native plugins: upload zip + uninstall uploaded native ----------
    (function () {
      var pick = document.querySelector("[data-h2a-plugin-upload-pick]");
      var input = document.querySelector("[data-h2a-plugin-upload-input]");
      var nameEl = document.querySelector("[data-h2a-plugin-upload-name]");
      var uploadBtn = document.querySelector("[data-h2a-plugin-upload-btn]");
      var targetInput = input || (pick && pick.parentNode ? pick.parentNode.querySelector("input[type=file]") : null);
      if (pick && targetInput) {
        pick.addEventListener("click", function (ev) { ev.preventDefault(); targetInput.click(); });
        targetInput.addEventListener("change", function () {
          var f = targetInput.files && targetInput.files[0];
          if (nameEl) nameEl.textContent = f ? (f.name + " · " + Math.max(1, Math.round(f.size / 1024)) + "KB") : "未选择文件";
        });
      }
      if (uploadBtn) {
        uploadBtn.addEventListener("click", function () {
          var f = targetInput && targetInput.files ? targetInput.files[0] : null;
          if (!f) { fail(new Error("请先选择插件 zip 文件")); return; }
          if (!window.confirm("上传并安装插件 " + f.name + "？插件代码将以 h2agent/DSH 运行时权限执行；仅 system 可上传，请确认来源可信。安装/卸载会关闭相关运行泳道。不限制插件大小（服务请求体上限 512MB）。")) return;
          setBusy(uploadBtn, true);
          var reader = new FileReader();
          reader.onload = function () {
            var text = String(reader.result || "");
            var b64 = text.indexOf(",") >= 0 ? text.slice(text.indexOf(",") + 1) : text;
            post({ action: "upload_plugin", filename: f.name, data_base64: b64 }).then(function (res) {
              ok("插件已上传并安装（" + String((res && res.installed && res.installed.id) || f.name) + "），正在刷新…");
              reloadSoon();
            }).catch(function (e) { setBusy(uploadBtn, false); fail(e); });
          };
          reader.onerror = function () { setBusy(uploadBtn, false); fail(new Error("读取 zip 文件失败")); };
          reader.readAsDataURL(f);
        });
      }
      A.qsa("[data-h2a-native-remove]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var name = btn.getAttribute("data-name") || "";
          if (!window.confirm("移除插件 " + name + "？将清理 profile 依赖/bundles、.h2 插件目录（上传件）、共享清单与各用户开关（不可恢复；内置插件不受影响）。")) return;
          setBusy(btn, true);
          post({ action: "remove_plugin", name: name }).then(function () {
            ok("插件已卸载并清理，正在刷新…");
            reloadSoon();
          }).catch(function (e) { setBusy(btn, false); fail(e); });
        });
      });
    })();

    // ---------- profile plugins: add / toggle / remove ----------
    A.qsa("[data-h2a-plugin-add]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var input = document.querySelector("[data-h2a-plugin-spec]");
        var spec = String((input && input.value) || "").trim();
        if (!spec) { fail(new Error("请输入插件包 spec")); return; }
        if (!window.confirm("添加插件\n\n将执行 pnpm 安装 " + spec + " 并加载到你的 sdk-preset profile；插件代码会以运行时权限执行，请确认来源可信。会关闭当前运行泳道，进行中的生成将中断。")) return;
        setBusy(btn, true);
        post({ action: "add_plugin", spec: spec }).then(function () {
          ok("插件已添加，正在刷新…");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });
    A.qsa("[data-h2a-plugin-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var name = btn.getAttribute("data-name") || "";
        var enabled = btn.getAttribute("data-enabled") === "true";
        if (!window.confirm((enabled ? "停用" : "启用") + "插件 " + name + "？会关闭当前运行泳道，新消息/新会话生效。")) return;
        setBusy(btn, true);
        post({ action: "toggle_plugin", name: name, enabled: !enabled }).then(function () {
          ok("已" + (enabled ? "停用" : "启用") + "，正在刷新…");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });
    A.qsa("[data-h2a-plugin-remove]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var name = btn.getAttribute("data-name") || "";
        if (!window.confirm("移除插件 " + name + "？将从 profile 卸载该包并清理 bundles；不可恢复（可重新添加）。")) return;
        setBusy(btn, true);
        post({ action: "remove_plugin", name: name }).then(function () {
          ok("插件已移除，正在刷新…");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });

    // ---------- market plugins: import / remove + search ----------
    A.qsa("[data-h2a-market-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var enabled = btn.getAttribute("data-enabled") === "true";
        var name = btn.getAttribute("data-market") || "";
        if (!window.confirm((enabled ? "从 h2agent 移除" : "导入到 h2agent") + " DSH 市场插件 " + name + "？会安装/移除到你的 sdk-preset profile 并关闭当前运行泳道。")) return;
        setBusy(btn, true);
        post({ action: "toggle_market", name: name, enabled: !enabled }).then(function () {
          ok((enabled ? "已移除" : "已导入") + "，正在刷新…");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });

    // ---------- built-in MCP toggle + custom MCP ----------
    A.qsa("[data-h2a-mcp-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var enabled = btn.getAttribute("data-enabled") === "true";
        if (!window.confirm((enabled ? "停用" : "启用") + "内置 MCP 服务器 h2codedev？会关闭当前运行泳道，新消息/新会话生效。")) return;
        setBusy(btn, true);
        post({ action: "toggle_mcp", enabled: !enabled }).then(function () {
          ok("MCP 已" + (enabled ? "停用" : "启用") + "，正在刷新…");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });
    var transportSel = document.querySelector("[data-h2a-mcp-transport]");
    function syncMcpFields() {
      var http = transportSel && transportSel.value === "streamable-http";
      A.qsa(".mcp-stdio-fields").forEach(function (n) { n.hidden = !!http; });
      A.qsa(".mcp-http-fields").forEach(function (n) { n.hidden = !http; });
    }
    if (transportSel) { transportSel.addEventListener("change", syncMcpFields); syncMcpFields(); }
    A.qsa("[data-h2a-mcp-add]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var name = String((document.querySelector("[data-h2a-mcp-name]") || {}).value || "").trim();
        var transport = String((transportSel || {}).value || "stdio");
        var payload = { action: "add_mcp", name: name, transport: transport };
        if (transport === "streamable-http") {
          payload.url = String((document.querySelector("[data-h2a-mcp-url]") || {}).value || "").trim();
        } else {
          payload.command = String((document.querySelector("[data-h2a-mcp-command]") || {}).value || "").trim();
          var raw = String((document.querySelector("[data-h2a-mcp-args]") || {}).value || "");
          payload.args = raw.split(String.fromCharCode(10)).map(function (s) { return s.trim(); }).filter(function (s) { return s; });
        }
        if (!name) { fail(new Error("请输入 MCP 服务器名")); return; }
        if (!window.confirm("添加自定义 MCP 服务器 " + name + "？会关闭当前运行泳道，新消息/新会话生效。")) return;
        setBusy(btn, true);
        post(payload).then(function () {
          ok("MCP 服务器已添加，正在刷新…");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });
    A.qsa("[data-h2a-custom-mcp-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var name = btn.getAttribute("data-name") || "";
        var enabled = btn.getAttribute("data-enabled") === "true";
        setBusy(btn, true);
        post({ action: "toggle_mcp_custom", name: name, enabled: !enabled }).then(function () {
          ok("已" + (enabled ? "停用" : "启用") + "，正在刷新…");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });
    A.qsa("[data-h2a-custom-mcp-remove]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var name = btn.getAttribute("data-name") || "";
        if (!window.confirm("删除自定义 MCP 服务器 " + name + "？")) return;
        setBusy(btn, true);
        post({ action: "remove_mcp", name: name }).then(function () {
          ok("MCP 服务器已删除，正在刷新…");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });

    // ---------- tools: search + toggle ----------
    var search = document.querySelector("[data-h2a-plugin-search]");
    var rows = A.qsa("[data-tool-row]");
    var count = document.querySelector("[data-h2a-tool-count]");
    function filterTools() {
      var needle = String(search ? search.value : "").trim().toLowerCase();
      var shown = 0;
      rows.forEach(function (row) {
        var hit = !needle || String(row.getAttribute("data-tool-search") || "").toLowerCase().indexOf(needle) >= 0;
        row.hidden = !hit;
        if (hit) shown += 1;
      });
      if (count) {
        var base = count.getAttribute("data-base") || "";
        if (!base) { base = count.textContent || ""; count.setAttribute("data-base", base); }
        count.textContent = needle ? ("匹配 " + shown + " / " + rows.length + " 个工具") : base;
      }
    }
    if (search) search.addEventListener("input", filterTools);
    A.qsa("[data-h2a-tool-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var name = btn.getAttribute("data-name") || "";
        var enabled = btn.getAttribute("data-enabled") === "true";
        if (!window.confirm((enabled ? "停用" : "启用") + "工具 " + name + "？停用会写入守卫配置，模型仍可见工具定义但调用会被拒绝；会关闭运行泳道。")) return;
        setBusy(btn, true);
        post({ action: "toggle_tool", name: name, enabled: !enabled }).then(function () {
          ok("工具已" + (enabled ? "停用" : "启用") + "，正在刷新…");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });

    // ---------- inspect source / update / init profile ----------
    var specInputEl = document.querySelector("[data-h2a-plugin-spec]");
    var previewEl = document.querySelector("[data-h2a-plugin-preview]");
    function previewLine(label, value) {
      var row = A.el("div", "plugin-preview-row");
      row.appendChild(A.el("span", "plugin-preview-key", label));
      row.appendChild(A.el("span", "plugin-preview-val", value || "—"));
      return row;
    }
    A.qsa("[data-h2a-plugin-inspect]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var spec = String((specInputEl && specInputEl.value) || "").trim();
        if (!spec) { fail(new Error("请输入插件来源（仓库 URL / 本地路径 / npm 包）")); return; }
        if (!previewEl) return;
        previewEl.hidden = false;
        A.clear(previewEl);
        previewEl.appendChild(A.el("div", "plugin-preview-title", "正在读取来源…"));
        setBusy(btn, true);
        post({ action: "inspect_source", spec: spec }).then(function (info) {
          setBusy(btn, false);
          A.clear(previewEl);
          previewEl.appendChild(A.el("div", "plugin-preview-title", "来源信息 · " + (info.kind || "")));
          previewEl.appendChild(previewLine("名称", info.name));
          previewEl.appendChild(previewLine("版本", info.version));
          previewEl.appendChild(previewLine("描述", info.description));
          previewEl.appendChild(previewLine("DSH bundle", info.has_bundle ? "是（可安装）" : "否（不是 DSH bundle 插件，安装可能无效）"));
          previewEl.appendChild(previewLine("客户端", info.client_platform || "无/服务端"));
          previewEl.appendChild(previewLine("engines.dsh", info.engines_dsh || "未声明（需实测）"));
          if (info.peer && Object.keys(info.peer).length) previewEl.appendChild(previewLine("peerDependencies", Object.keys(info.peer).join(", ")));
          if (info.files && info.files.length) previewEl.appendChild(previewLine("目录（前 80 项）", info.files.join("  ")));
          if (info.readme) previewEl.appendChild(A.el("pre", "plugin-preview-readme", String(info.readme).slice(0, 1200)));
        }).catch(function (e) { setBusy(btn, false); A.clear(previewEl); previewEl.appendChild(A.el("div", "plugin-preview-title", "检查失败：" + (e && e.message ? e.message : "未知错误"))); fail(e); });
      });
    });
    A.qsa("[data-h2a-plugin-update]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var name = btn.getAttribute("data-name") || "";
if (!window.confirm("更新插件 " + name + "？ 仓库/link 来源会重新解析并拉取；npm 插件升级到 latest；会关闭运行泳道。")) return;
        setBusy(btn, true);
        post({ action: "update_plugin", name: name }).then(function () {
          A.toast("已更新 " + name + "，正在刷新…", "success");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });
    A.qsa("[data-h2a-init-profile]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (!window.confirm("初始化 profile？首次会安装 guard / auto-review（约 1 分钟）；任务在后台执行，页面可继续使用，完成后自动刷新并关闭运行泳道。")) return;
        setBusy(btn, true);
        post({ action: "init_profile" }).then(function () {
          A.toast("profile 已初始化，正在刷新…", "success");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });

    // ---------- market: sources, search, install ----------
    var marketLoaded = false;
    var marketPage = 1;
    var marketRows = [];
    function marketEl(sel) { return document.querySelector(sel); }
    function marketStatus(text) {
      var n = marketEl("[data-h2a-market-status]");
      if (n) n.textContent = text || "";
    }
    function marketPayload(page) {
      return {
        action: "market_search",
        q: String((marketEl("[data-h2a-market-q]") || {}).value || "").trim(),
        category: String((marketEl("[data-h2a-market-category]") || {}).value || ""),
        show_all: !!(marketEl("[data-h2a-market-showall]") || {}).checked,
        include_incompatible: !!(marketEl("[data-h2a-market-incompat]") || {}).checked,
        page: page || 1,
        limit: 30
      };
    }
    function marketBadge(text, tone) {
      return '<span class="badge badge-' + tone + '">' + String(text || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") + "</span>";
    }
    function renderMarket(data, append) {
      var box = marketEl("[data-h2a-market-results]");
      if (!box) return;
      if (!append) A.clear(box);
      var items = (data && data.items) || [];
      items.forEach(function (item) {
        var row = A.el("div", "plugin-row plugin-market-item");
        var title = A.el("div", "plugin-row-title");
        title.appendChild(A.el("strong", "", item.title || item.name));
        title.appendChild(A.el("code", "plugin-tool-name", item.name));
        title.appendChild(A.el("span", "badge badge-info", item.category_title || item.category || "插件"));
        title.appendChild(A.el("span", "badge badge-" + (item.compat === "compatible" ? "success" : item.compat === "unknown" ? "warning" : "danger"), item.compat === "compatible" ? "兼容" : item.compat === "unknown" ? "需实测" : "不兼容"));
        if (item.installed) title.appendChild(A.el("span", "badge badge-success", "已安装"));
        if (!item.agent_related) title.appendChild(A.el("span", "badge badge-neutral", "Web UI/非 Agent"));
        row.appendChild(title);
        if (item.description) row.appendChild(A.el("p", "plugin-row-desc", item.description));
        var meta = A.el("div", "plugin-row-meta");
        meta.appendChild(A.el("span", "", "版本 " + (item.version || "—")));
        meta.appendChild(A.el("span", "", "来源 " + (item.source_name || item.source_id || "")));
        if (item.engines_dsh) meta.appendChild(A.el("span", "", "engines.dsh: " + item.engines_dsh));
        meta.appendChild(A.el("span", "", item.compat_label || ""));
        row.appendChild(meta);
        var actions = A.el("div", "plugin-row-actions");
        if (item.homepage) {
          var link = A.el("a", "btn btn-secondary btn-sm", "主页");
          link.href = item.homepage;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          actions.appendChild(link);
        }
        if (item.installed) {
          var rm = A.el("button", "btn btn-secondary btn-sm", "移除");
          rm.type = "button";
          rm.setAttribute("data-h2a-market-uninstall", item.name);
          rm.addEventListener("click", function () {
            if (!window.confirm("移除插件 " + item.name + "？将卸载包并清理 bundles、关闭运行泳道。")) return;
            rm.disabled = true;
            post({ action: "remove_plugin", name: item.name }).then(function () {
              A.toast("已移除，正在刷新…", "success");
              reloadSoon();
            }).catch(function (e) { rm.disabled = false; fail(e); });
          });
          actions.appendChild(rm);
        } else if (item.installable) {
          var btn = A.el("button", "btn btn-primary btn-sm", "安装到 h2agent");
          btn.type = "button";
          btn.setAttribute("data-h2a-market-install", item.name);
          btn.addEventListener("click", function () {
            if (!window.confirm("从市场安装 " + item.name + "@" + item.version + "？会执行 pnpm 安装并加载其代码（运行时权限），将关闭当前运行泳道；请确认来源可信。")) return;
            btn.disabled = true;
            btn.classList.add("is-loading");
            post({ action: "install_market", name: item.name, version: item.version, source_id: item.source_id }).then(function () {
              A.toast("已安装 " + item.name + "，正在刷新…", "success");
              reloadSoon();
            }).catch(function (e) { btn.disabled = false; btn.classList.remove("is-loading"); fail(e); });
          });
          actions.appendChild(btn);
        } else if (item.compat === "incompatible") {
          actions.appendChild(A.el("span", "ui-text ui-text-xs ui-text-warning", "与当前 runtime 不兼容，已过滤"));
        } else if (!item.agent_related) {
          actions.appendChild(A.el("span", "ui-text ui-text-xs ui-text-muted", "Web UI/非 Agent 类不适用于 h2agent"));
        } else {
          actions.appendChild(A.el("span", "ui-text ui-text-xs ui-text-muted", "仅 system 可安装"));
        }
        row.appendChild(actions);
        box.appendChild(row);
      });
      if (append) marketRows = marketRows.concat(items); else marketRows = items;
      var more = marketEl("[data-h2a-market-more]");
      if (more) more.classList.toggle("is-hidden", !(data && data.page < data.pages));
      var count = marketEl("[data-h2a-market-count]");
      if (count && data) {
        var c = data.counts || {};
        count.textContent = "匹配 " + data.total + " 个（源内 " + (c.total || 0) + "；Agent " + (c.agent || 0) + " / Web " + (c.web_ui || 0) + "；兼容 " + (c.compatible || 0) + " / 需实测 " + (c.maybe || 0) + " / 不兼容 " + (c.incompatible || 0) + "）";
      }
      var bad = ((data && data.sources) || []).filter(function (s) { return !s.ok; });
      marketStatus(bad.length ? ("部分市场源失败：" + bad.map(function (s) { return s.name + " " + (s.error || ""); }).join("；")) : "");
      if (!items.length && !append) {
        box.appendChild(A.el("div", "plugin-empty-hint", "没有匹配的插件；可调整关键词/分类或勾选“包含 Web UI/不兼容”后重试。"));
      }
    }
    function runMarketSearch(reset) {
      if (reset) { marketPage = 1; marketRows = []; }
      marketStatus("正在加载市场索引（首次拉取可能需要较长时间，请稍候）…");
      var payload = marketPayload(marketPage);
      return post(payload).then(function (data) {
        renderMarket(data, !reset);
        marketLoaded = true;
      }).catch(function (e) {
        marketStatus("搜索失败：" + (e && e.message ? e.message : "未知错误"));
        fail(e);
      });
    }
    function maybeLoadMarket() {
      if (marketLoaded) return;
      var hasSource = !!marketEl("[data-h2a-market-sources]");
      if (!hasSource) return;
      runMarketSearch(true);
    }
    [["[data-h2a-market-search-btn]", true], ["[data-h2a-market-q]", true], ["[data-h2a-market-category]", true], ["[data-h2a-market-showall]", true], ["[data-h2a-market-incompat]", true]].forEach(function (pair) {
      var node = marketEl(pair[0]);
      if (!node) return;
      if (node.tagName === "BUTTON") node.addEventListener("click", function () { runMarketSearch(true); });
      else if (node.tagName === "INPUT" && node.type === "checkbox") node.addEventListener("change", function () { runMarketSearch(true); });
      else node.addEventListener("change", function () { runMarketSearch(true); });
    });
    var searchInput = marketEl("[data-h2a-market-q]");
    if (searchInput) {
      var qTimer = null;
      searchInput.addEventListener("input", function () {
        if (qTimer) window.clearTimeout(qTimer);
        qTimer = window.setTimeout(function () { runMarketSearch(true); }, 450);
      });
    }
    var moreBtn = marketEl("[data-h2a-market-more]");
    if (moreBtn) moreBtn.addEventListener("click", function () { marketPage += 1; runMarketSearch(false); });
    A.qsa("[data-h2a-market-source-add]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var name = String((marketEl("[data-h2a-market-source-name]") || {}).value || "").trim();
        var url = String((marketEl("[data-h2a-market-source-url]") || {}).value || "").trim();
        if (!url) { fail(new Error("请输入市场索引 URL")); return; }
        setBusy(btn, true);
        post({ action: "add_market_source", name: name, url: url }).then(function () {
          A.toast("市场源已添加，正在刷新…", "success");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });
    A.qsa("[data-h2a-market-source-remove]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var sid = btn.getAttribute("data-source") || "";
        if (!window.confirm("删除市场源 " + sid + "？")) return;
        setBusy(btn, true);
        post({ action: "remove_market_source", source_id: sid }).then(function () {
          A.toast("市场源已删除，正在刷新…", "success");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });
    A.qsa("[data-h2a-market-source-reset]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (!window.confirm("恢复默认市场源（移除自定义源）？")) return;
        setBusy(btn, true);
        post({ action: "reset_market_sources" }).then(function () {
          A.toast("已恢复默认市场源，正在刷新…", "success");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });

    // ---------- skills: toggle + copy ----------
    A.qsa("[data-h2a-skill-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var enabled = btn.getAttribute("data-enabled") === "true";
        var name = btn.getAttribute("data-skill") || "";
        if (!window.confirm((enabled ? "停用" : "启用") + "技能 " + name + "？会关闭当前运行泳道，新消息/新会话生效。")) return;
        setBusy(btn, true);
        post({ action: "toggle_skill", name: name, enabled: !enabled }).then(function () {
          ok("技能已" + (enabled ? "停用" : "启用") + "，正在刷新…");
          reloadSoon();
        }).catch(function (e) { setBusy(btn, false); fail(e); });
      });
    });
    A.qsa("[data-h2a-copy]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var text = btn.getAttribute("data-copy") || "";
        if (A.copy) A.copy(text).then(function () { A.toast("已复制路径", "success"); }).catch(function () { fail(new Error("复制失败")); });
      });
    });
    // ---------- expandable plugin packages: preserve open state ----------
    var OPEN_KEY = "h2a-plugin-open-v2";
    function readOpenPlugins() {
      try {
        var raw = window.sessionStorage.getItem(OPEN_KEY);
        var list = JSON.parse(raw || "[]");
        return Array.isArray(list) ? list : [];
      } catch (e) { return []; }
    }
    function writeOpenPlugins(list) {
      try { window.sessionStorage.setItem(OPEN_KEY, JSON.stringify(list)); } catch (e) { /* ignore */ }
    }
    var openPlugins = readOpenPlugins();
    A.qsa("details.plugin-package").forEach(function (details) {
      var name = details.getAttribute("data-plugin") || "";
      if (name && openPlugins.indexOf(name) >= 0) details.open = true;
      details.addEventListener("toggle", function () {
        var list = readOpenPlugins();
        if (details.open) {
          if (list.indexOf(name) < 0) list.push(name);
        } else {
          list = list.filter(function (item) { return item !== name; });
        }
        writeOpenPlugins(list);
      });
    });
    // ---------- plugin-contained resources: tools / MCP / skills ----------
    A.qsa("[data-h2a-plugin-resource]").forEach(function (box) {
      box.addEventListener("change", function () {
        var plugin = box.getAttribute("data-plugin") || "";
        var kind = box.getAttribute("data-kind") || "";
        var rid = box.getAttribute("data-id") || "";
        var enabled = !!box.checked;
        if (!window.confirm((enabled ? "启用" : "停用") + " " + plugin + " 的 " + kind + " " + rid + "？会关闭当前运行泳道，新消息/新会话生效。")) {
          box.checked = !box.checked;
          return;
        }
        box.disabled = true;
        post({ action: "toggle_plugin_resource", name: plugin, kind: kind, id: rid, enabled: enabled }).then(function () {
          ok("内部资源已" + (enabled ? "启用" : "停用") + "，正在刷新…");
          reloadSoon();
        }).catch(function (error) {
          box.checked = !box.checked;
          box.disabled = false;
          fail(error);
        });
      });
    });
    // ---------- per-user plugin config ----------
    A.qsa("[data-h2a-plugin-config-form]").forEach(function (form) {
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        var plugin = form.getAttribute("data-plugin") || "";
        var values = {};
        var clear = [];
        form.querySelectorAll("[data-h2a-plugin-config-field]").forEach(function (el) {
          var key = el.getAttribute("data-h2a-plugin-config-field") || "";
          if (!key) return;
          var kind = el.getAttribute("data-kind") || "text";
          if (kind === "boolean") values[key] = !!el.checked;
          else values[key] = String(el.value == null ? "" : el.value);
        });
        form.querySelectorAll("[data-h2a-plugin-config-clear]").forEach(function (el) {
          if (!el.checked) return;
          var key = el.getAttribute("data-h2a-plugin-config-clear") || "";
          if (key) clear.push(key);
        });
        var saveBtn = form.querySelector("button[type=submit]");
        setBusy(saveBtn, true);
        post({ action: "save_plugin_config", name: plugin, values: values, clear: clear }).then(function () {
          ok("插件配置已保存，正在刷新…");
          reloadSoon();
        }).catch(function (error) {
          setBusy(saveBtn, false);
          fail(error);
        });
      });
    });
    // ---------- CUA: system requirement / permission check ----------
    var CUA_STATE_TEXT = {
      ok: "已满足",
      missing: "未满足",
      warn: "需注意",
      pending: "未检测",
      unknown: "未知",
      info: "说明",
      unsupported: "不支持"
    };
    function cuaNode(tag, className, text) {
      var node = document.createElement(tag);
      if (className) node.className = className;
      if (text !== undefined && text !== null) node.textContent = String(text);
      return node;
    }
    function cuaClear(node) {
      while (node && node.firstChild) node.removeChild(node.firstChild);
    }
    function renderCuaStatus(box, data) {
      var body = box.querySelector("[data-cua-body]");
      var btn = box.querySelector("[data-cua-refresh]");
      if (!body) return;
      cuaClear(body);
      box.setAttribute("data-enabled", data && data.enabled ? "true" : "false");
      if (btn) btn.hidden = !(data && data.enabled);
      if (!data || data.installed === false) {
        body.appendChild(cuaNode("p", "plugin-cua-muted", (data && data.summary) || "未安装 Computer Use 插件。"));
        box.setAttribute("data-cua-ready", "1");
        return;
      }
      var summary = cuaNode("p", "plugin-cua-summary", data.summary || "");
      summary.setAttribute("data-cua-summary", "1");
      body.appendChild(summary);
      if (data.helper_path) {
        var helper = cuaNode("div", "plugin-cua-helper");
        helper.appendChild(cuaNode("span", "plugin-cua-helper-label", "helper 应用："));
        var path = cuaNode("code", "plugin-cua-path", data.helper_path);
        path.setAttribute("data-cua-helper", "1");
        helper.appendChild(path);
        body.appendChild(helper);
      }
      (data.items || []).forEach(function (item) {
        if (!item || typeof item !== "object") return;
        var state = String(item.state || "");
        var row = cuaNode("div", "plugin-cua-item");
        row.setAttribute("data-cua-item", String(item.id || ""));
        row.setAttribute("data-cua-state", state);
        var head = cuaNode("div", "plugin-cua-item-head");
        head.appendChild(cuaNode("span", "plugin-cua-dot", ""));
        head.appendChild(cuaNode("span", "plugin-cua-item-label", item.label || item.id || ""));
        if (item.required) head.appendChild(cuaNode("span", "plugin-cua-required", "必需"));
        head.appendChild(cuaNode("span", "plugin-cua-state", CUA_STATE_TEXT[state] || state || ""));
        row.appendChild(head);
        if (item.detail) row.appendChild(cuaNode("p", "plugin-cua-detail", item.detail));
        if (item.steps && item.steps.length) {
          var steps = cuaNode("ol", "plugin-cua-steps");
          item.steps.forEach(function (step) { steps.appendChild(cuaNode("li", "", step)); });
          row.appendChild(steps);
        }
        body.appendChild(row);
      });
      (data.notes || []).forEach(function (note) {
        var row = cuaNode("p", "plugin-cua-note", note);
        row.setAttribute("data-cua-note", "1");
        body.appendChild(row);
      });
      box.setAttribute("data-cua-ready", "1");
    }
    function checkCuaStatus(box) {
      var btn = box.querySelector("[data-cua-refresh]");
      var body = box.querySelector("[data-cua-body]");
      if (btn) btn.disabled = true;
      box.removeAttribute("data-cua-ready");
      if (body) {
        cuaClear(body);
        body.appendChild(cuaNode("p", "plugin-cua-muted", "正在检测系统权限与运行条件…"));
      }
      if (!window.H2A || typeof A.post !== "function") return;
      A.post("/api/plugins", { action: "cua_status" }).then(function (data) {
        renderCuaStatus(box, data);
      }).catch(function (error) {
        if (body) {
          cuaClear(body);
          body.appendChild(cuaNode(
            "p",
            "plugin-cua-error",
            "检测失败：" + (error && error.message ? error.message : "未知错误")
          ));
        }
      }).finally(function () {
        if (btn) btn.disabled = false;
      });
    }
    A.qsa("[data-cua-status]").forEach(function (box) {
      var btn = box.querySelector("[data-cua-refresh]");
      if (btn) btn.addEventListener("click", function () { checkCuaStatus(box); });
      checkCuaStatus(box);
    });
    resumeBackgroundJobs();
  });
})();
