/* h2agent app shell behavior: theme, sidebar collapse, mobile drawer. */
(function () {
  "use strict";

  function ready(cb) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", cb);
    else cb();
  }

  ready(function () {
    var root = document.documentElement;

    function applyTheme(theme) {
      root.setAttribute("data-theme", theme === "light" ? "light" : "dark");
      try { localStorage.setItem("h2a-theme", theme === "light" ? "light" : "dark"); } catch (e) { /* ignore */ }
    }

    Array.prototype.forEach.call(document.querySelectorAll("[data-app-theme]"), function (btn) {
      btn.addEventListener("click", function () {
        applyTheme(root.getAttribute("data-theme") === "light" ? "dark" : "light");
      });
    });

    Array.prototype.forEach.call(document.querySelectorAll("[data-password-toggle]"), function (btn) {
      btn.addEventListener("click", function () {
        var target = document.querySelector(btn.getAttribute("data-password-toggle"));
        if (!target) return;
        var show = target.type === "password";
        target.type = show ? "text" : "password";
        btn.setAttribute("aria-pressed", show ? "true" : "false");
        btn.setAttribute("aria-label", show ? "隐藏密码" : "显示密码");
      });
    });

    var app = document.querySelector("[data-app]");
    if (!app) return;

    var collapsed = false;
    try { collapsed = localStorage.getItem("h2a-side-collapsed") === "1"; } catch (e) { /* ignore */ }
    if (collapsed) app.classList.add("is-collapsed");
    var collapseBtns = Array.prototype.slice.call(document.querySelectorAll("[data-app-collapse]"));
    function syncCollapseUi() {
      var isCollapsed = app.classList.contains("is-collapsed");
      var label = isCollapsed ? "展开侧栏" : "收起侧栏";
      collapseBtns.forEach(function (btn) {
        btn.title = label;
        btn.setAttribute("aria-label", label);
      });
    }
    syncCollapseUi();
    collapseBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var next = !app.classList.contains("is-collapsed");
        app.classList.toggle("is-collapsed", next);
        syncCollapseUi();
        try { localStorage.setItem("h2a-side-collapsed", next ? "1" : "0"); } catch (e) { /* ignore */ }
      });
    });

    function closeMobile() { app.classList.remove("is-mobile-open"); }
    var menu = document.querySelector("[data-app-menu]");
    if (menu) menu.addEventListener("click", function () { app.classList.toggle("is-mobile-open"); });
    var scrim = document.querySelector("[data-app-scrim]");
    if (scrim) scrim.addEventListener("click", closeMobile);
    function smallScreen() { return window.matchMedia && window.matchMedia("(max-width: 900px)").matches; }
    Array.prototype.forEach.call(document.querySelectorAll(".side-nav-item:not(.side-nav-more)"), function (item) {
      item.addEventListener("click", function () { if (smallScreen()) closeMobile(); });
    });
    Array.prototype.forEach.call(document.querySelectorAll(".side-more-item, [data-app-more-menu] a"), function (item) {
      item.addEventListener("click", function () { if (smallScreen()) closeMobile(); });
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") closeMobile();
    });
  });
})();

/* h2a global hover tooltip / info card (DSH-style): auto-enhances [title], [data-tip],
   [data-tip-title] on all app pages; rich cards use data-tip-title / data-tip-desc / data-tip-meta. */
(function () {
  var tip = null;
  var showTimer = null;
  var hideTimer = null;
  var active = null;

  function ensureTip() {
    if (tip) return tip;
    tip = document.createElement("div");
    tip.className = "h2a-tip";
    tip.setAttribute("role", "tooltip");
    tip.hidden = true;
    document.body.appendChild(tip);
    return tip;
  }

  function readTip(el) {
    var title = el.getAttribute("data-tip-title") || "";
    var desc = el.getAttribute("data-tip-desc") || el.getAttribute("data-tip") || "";
    var meta = el.getAttribute("data-tip-meta") || "";
    var nativeTitle = el.getAttribute("title") || "";
    if (!title && !desc && nativeTitle) desc = nativeTitle;
    if (!title && !desc) return null;
    return { title: title, desc: desc, meta: meta, nativeTitle: nativeTitle };
  }

  function position(el) {
    var t = ensureTip();
    var rect = el.getBoundingClientRect();
    var vw = window.innerWidth || 1280;
    var vh = window.innerHeight || 800;
    var tw = t.offsetWidth || 240;
    var th = t.offsetHeight || 40;
    var left = rect.left + rect.width / 2 - tw / 2;
    left = Math.max(8, Math.min(vw - tw - 8, left));
    var top = rect.bottom + 8;
    if (top + th > vh - 8) top = Math.max(8, rect.top - th - 8);
    t.style.left = Math.round(left) + "px";
    t.style.top = Math.round(top) + "px";
  }

  function showTip(el) {
    var data = readTip(el);
    if (!data) return;
    var t = ensureTip();
    t.textContent = "";
    if (data.title) {
      var h = document.createElement("div");
      h.className = "h2a-tip-title";
      h.textContent = data.title;
      t.appendChild(h);
    }
    if (data.desc) {
      var p = document.createElement("div");
      p.className = "h2a-tip-desc";
      p.textContent = data.desc;
      t.appendChild(p);
    }
    if (data.meta) {
      var m = document.createElement("div");
      m.className = "h2a-tip-meta";
      m.textContent = data.meta;
      t.appendChild(m);
    }
    if (data.nativeTitle && !el.hasAttribute("data-tip-keep-title")) {
      el.setAttribute("data-h2a-tip-saved", data.nativeTitle);
      el.removeAttribute("title");
    }
    t.classList.toggle("is-rich", !!(data.title || data.meta) || (data.desc || "").length > 90);
    t.hidden = false;
    position(el);
    void t.offsetWidth;
    t.classList.add("is-show");
    active = el;
  }

  function hideTip() {
    window.clearTimeout(showTimer);
    if (tip) {
      tip.classList.remove("is-show");
      hideTimer = window.setTimeout(function () {
        if (tip && !tip.classList.contains("is-show")) tip.hidden = true;
      }, 130);
    }
    if (active) {
      var saved = active.getAttribute("data-h2a-tip-saved");
      if (saved !== null) {
        if (!active.hasAttribute("title")) active.setAttribute("title", saved);
        active.removeAttribute("data-h2a-tip-saved");
      }
    }
    active = null;
  }

  function targetOf(event) {
    var target = event.target;
    if (!target || !target.closest) return null;
    var el = target.closest("[data-tip],[data-tip-title],[title],[data-h2a-tip-saved]");
    if (!el || el.closest(".h2a-tip")) return null;
    return el;
  }

  document.addEventListener("mouseover", function (event) {
    var el = targetOf(event);
    if (!el || el === active) return;
    window.clearTimeout(showTimer);
    window.clearTimeout(hideTimer);
    showTimer = window.setTimeout(function () {
      if (el.isConnected) showTip(el);
    }, 190);
  });

  document.addEventListener("mouseout", function (event) {
    var el = targetOf(event);
    // Native-title triggers lose their title while shown (saved as data-h2a-tip-saved); targetOf now
    // also matches that attr, but if the pointer leaves to a non-trigger element we still must hide.
    if (!el) {
      if (active && (!event.relatedTarget || !active.contains(event.relatedTarget))) hideTip();
      return;
    }
    if (event.relatedTarget && el.contains(event.relatedTarget)) return;
    if (active === el || (event.relatedTarget && active && active.contains(event.relatedTarget))) hideTip();
    else { window.clearTimeout(showTimer); if (active && el !== active) hideTip(); }
  });

  document.addEventListener("focusin", function (event) {
    var el = event.target && event.target.closest ? event.target.closest("[data-tip],[data-tip-title]") : null;
    if (!el) return;
    window.clearTimeout(showTimer);
    showTimer = window.setTimeout(function () { if (el.isConnected) showTip(el); }, 120);
  });
  document.addEventListener("focusout", hideTip);
  document.addEventListener("click", hideTip, true);
  document.addEventListener("scroll", hideTip, true);
  document.addEventListener("keydown", function (event) { if (event.key === "Escape") hideTip(); });
  window.addEventListener("blur", hideTip);
  window.addEventListener("resize", hideTip);
})();

/* DSH-like "更多" sidebar menu + parent nav active for in-page tabs (插件市场 / 自动化任务) */
(function () {
  var moreBtn = document.querySelector("[data-app-more]");
  var moreMenu = document.querySelector("[data-app-more-menu]");
  function closeMore() {
    if (moreMenu) moreMenu.hidden = true;
    if (moreBtn) moreBtn.setAttribute("aria-expanded", "false");
  }
  if (moreBtn && moreMenu) {
    moreBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      var open = moreMenu.hidden;
      closeMore();
      if (open) {
        moreMenu.hidden = false;
        moreBtn.setAttribute("aria-expanded", "true");
      }
    });
    document.addEventListener("click", function (event) {
      if (!event.target.closest || !event.target.closest("[data-app-more-wrap]")) closeMore();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") closeMore();
    });
    Array.prototype.forEach.call(moreMenu.querySelectorAll("a"), function (a) {
      a.addEventListener("click", closeMore);
    });
  }
  function setActive(id) {
    Array.prototype.forEach.call(document.querySelectorAll(".side-nav-item[data-nav], .side-more-item[data-nav]"), function (node) {
      node.classList.toggle("is-active", node.getAttribute("data-nav") === id);
    });
    var more = document.querySelector(".side-nav-more");
    if (more) {
      more.classList.toggle("is-active", ["usage", "settings", "projects", "system", "account"].indexOf(id) >= 0);
    }
  }
  function syncHashNav() {
    // 插件市场 / 自动化任务已并入「插件」「自动化」页内标签；hash 变化只保持父级高亮。
    if (window.location.pathname === "/plugins") setActive("plugins");
    if (window.location.pathname === "/automations") setActive("automations");
  }
  syncHashNav();
  window.addEventListener("hashchange", syncHashNav);
  window.addEventListener("popstate", syncHashNav);
  window.addEventListener("h2a:hashchange", syncHashNav);
})();

/* Generic info-card enhancer: plugin rows/skills, automation cards, stats cards/total, trajectory items.
   Existing tooltips win; only rows without data-tip-title get a summary card from their visible copy. */
(function () {
  function enhance() {
    var rows = document.querySelectorAll(
      ".plugin-row, .plugin-skill, .h2a-auto-item, .stats-card, .traj-item, .stats-total-row, .h2a-auto-runs .h2a-auto-run"
    );
    Array.prototype.forEach.call(rows, function (row) {
      if (row.getAttribute("data-tip-title") || row.getAttribute("data-tip")) return;
      var titleEl = row.querySelector(
        ".plugin-row-title strong, .plugin-skill-title strong, .h2a-auto-title > span:first-child, .h2a-auto-title strong, .stats-card-label, .traj-item-title, .traj-label, .traj-item-label"
      );
      var descEl = row.querySelector(".plugin-row-desc, .plugin-skill-desc, .h2a-auto-desc, .traj-item-desc");
      var metaEl = row.querySelector(".plugin-row-meta, .plugin-skill-meta, .h2a-auto-meta-line, .traj-item-meta");
      var title = titleEl ? String(titleEl.innerText || titleEl.textContent || "").trim() : "";
      if (!title) {
        var text = String(row.innerText || "").replace(/\s+/g, " ").trim();
        if (!text) return;
        title = text.slice(0, 36);
      }
      row.setAttribute("data-tip-title", title.slice(0, 80));
      var desc = descEl ? String(descEl.innerText || "").replace(/\s+/g, " ").trim() : "";
      if (!desc) {
        var all = String(row.innerText || "").replace(/\s+/g, " ").trim();
        if (all.length > title.length + 6) desc = all.slice(title.length).trim();
      }
      if (desc) row.setAttribute("data-tip-desc", desc.slice(0, 220));
      if (metaEl) {
        var meta = String(metaEl.innerText || "").replace(/\s+/g, " ").trim();
        if (meta) row.setAttribute("data-tip-meta", meta.slice(0, 140));
      }
    });
  }
  function boot() {
    window.setTimeout(enhance, 350);
    try {
      var timer = null;
      new MutationObserver(function () {
        window.clearTimeout(timer);
        timer = window.setTimeout(enhance, 240);
      }).observe(document.body, { childList: true, subtree: true });
    } catch (err) { /* ignore */ }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
