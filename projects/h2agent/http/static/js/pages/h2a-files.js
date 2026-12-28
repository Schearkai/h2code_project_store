/* h2agent file manager: workspace browser, Monokai editor, image preview, zip/download, trash. */
(function () {
  "use strict";

  function ready(fn) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", fn);
    else fn();
  }

  ready(function () {
    var app = document.querySelector("[data-fm-app], .h2a-files-page");
    if (!app) return;
    var editorFactory = window.H2AEditor || null;

    var sel = {
      tabs: Array.prototype.slice.call(document.querySelectorAll("[data-fm-tab]")),
      workspace: document.querySelector("[data-fm-workspace]"),
      up: document.querySelector("[data-fm-up]"),
      refresh: document.querySelector("[data-fm-refresh]"),
      newDir: document.querySelector("[data-fm-new-dir]"),
      newFile: document.querySelector("[data-fm-new-file]"),
      uploadBtn: document.querySelector("[data-fm-upload-btn]"),
      uploadInput: document.querySelector("[data-fm-upload-input]"),
      zip: document.querySelector("[data-fm-zip]"),
      cleanTmp: document.querySelector("[data-fm-clean-tmp]"),
      breadcrumb: document.querySelector("[data-fm-breadcrumb]"),
      list: document.querySelector("[data-fm-list]"),
      filesView: document.querySelector("[data-fm-files-view]"),
      trashView: document.querySelector("[data-fm-trash-view]"),
      trashList: document.querySelector("[data-fm-trash-list]"),
      trashEmpty: document.querySelector("[data-fm-trash-empty]"),
      trashCount: document.querySelector("[data-fm-trash-count]"),
      fileName: document.querySelector("[data-fm-file-name]"),
      fileMeta: document.querySelector("[data-fm-file-meta]"),
      dirty: document.querySelector("[data-fm-dirty]"),
      save: document.querySelector("[data-fm-save]"),
      download: document.querySelector("[data-fm-download]"),
      del: document.querySelector("[data-fm-delete]"),
      close: document.querySelector("[data-fm-close]"),
      empty: document.querySelector("[data-fm-empty]"),
      image: document.querySelector("[data-fm-image]"),
      imageEl: document.querySelector("[data-fm-img]"),
      imageMeta: document.querySelector("[data-fm-image-meta]"),
      downloadOnly: document.querySelector("[data-fm-downloadonly]"),
      downloadOnlyText: document.querySelector("[data-fm-downloadonly-text]"),
      downloadOnlyBtn: document.querySelector("[data-fm-downloadonly-btn]"),
      editorWrap: document.querySelector("[data-fm-editor-wrap]"),
      textarea: document.querySelector("[data-fm-textarea]"),
      status: document.querySelector("[data-fm-status]"),
      error: document.querySelector("[data-fm-error]"),
      ok: document.querySelector("[data-fm-ok]")
    };

    var state = {
      workspaces: [],
      workspaceId: "",
      defaultId: "",
      path: "",
      entries: [],
      tab: "files",
      rmToTrash: true,
      maxText: 1024 * 1024,
      maxUpload: 8 * 1024 * 1024,
      current: null,
      loadedContent: "",
      editor: null,
      dirty: false,
      busy: false,
      trashTotal: 0
    };

    function el(tag, cls, text) {
      var node = document.createElement(tag);
      if (cls) node.className = cls;
      if (text !== undefined && text !== null) node.textContent = String(text);
      return node;
    }

    function iconSvg(name, cls) {
      return '<svg class="ico ' + (cls || "") + '" width="16" height="16" aria-hidden="true">' +
        '<use href="#i-' + name + '"></use></svg>';
    }

    function iconSpan(name, cls) {
      var span = el("span", cls || "h2a-files-row-ico");
      span.innerHTML = iconSvg(name);
      return span;
    }

    function button(label, attrs, extra) {
      var btn = el("button", "btn btn-secondary btn-sm" + (extra ? " " + extra : ""), label);
      btn.type = "button";
      Object.keys(attrs || {}).forEach(function (key) { btn.setAttribute(key, attrs[key]); });
      return btn;
    }

    function fmtSize(bytes) {
      if (bytes === null || bytes === undefined) return "—";
      var n = Number(bytes);
      if (n < 1024) return n + " B";
      if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
      return (n / 1024 / 1024).toFixed(1) + " MB";
    }

    function fmtTime(epoch) {
      if (!epoch) return "";
      try { return new Date(epoch * 1000).toLocaleString(); } catch (e) { return ""; }
    }

    function setStatus(text) {
      if (sel.status) sel.status.textContent = text || "";
    }

    function notify(message, tone) {
      setStatus(message);
      var text = String(message || "");
      if (tone === "error") {
        if (sel.error) { sel.error.textContent = text; sel.error.hidden = false; }
        if (sel.ok) sel.ok.hidden = true;
      } else {
        if (sel.error) sel.error.hidden = true;
        if (sel.ok) {
          sel.ok.textContent = text;
          sel.ok.hidden = false;
          clearTimeout(notify._timer);
          notify._timer = setTimeout(function () { if (sel.ok) sel.ok.hidden = true; }, 6000);
        }
      }
    }

    function request(url, options) {
      return fetch(url, options).then(function (res) {
        return res.json().catch(function () { return { ok: false, message: "HTTP " + res.status }; }).then(function (data) {
          if (!res.ok || data.ok === false) {
            var err = new Error((data && data.message) || ("请求失败（HTTP " + res.status + "）"));
            err.code = data && data.code;
            throw err;
          }
          return data;
        });
      });
    }

    function getApi(action, params) {
      var q = ["action=" + encodeURIComponent(action)];
      Object.keys(params || {}).forEach(function (key) {
        if (params[key] !== undefined && params[key] !== null) {
          q.push(encodeURIComponent(key) + "=" + encodeURIComponent(params[key]));
        }
      });
      return request("/api/files?" + q.join("&"), { credentials: "same-origin" });
    }

    function postApi(body) {
      body.workspace_id = state.workspaceId;
      return request("/api/files", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
      });
    }

    function selectedWorkspace() {
      for (var i = 0; i < state.workspaces.length; i += 1) {
        if (state.workspaces[i].id === state.workspaceId) return state.workspaces[i];
      }
      return { display_path: "/", name: "" };
    }

    function setBusy(flag) {
      state.busy = !!flag;
      app.classList.toggle("h2a-files-loading", !!flag);
    }

    function confirmDiscard() {
      if (!state.dirty) return true;
      return window.confirm("当前文件有未保存修改，确定放弃并继续吗？");
    }

    function markDirty(value) {
      state.dirty = !!value;
      if (sel.dirty) sel.dirty.hidden = !state.dirty;
    }

    function closeFile() {
      state.current = null;
      state.loadedContent = "";
      markDirty(false);
      if (sel.fileName) sel.fileName.textContent = "未选择文件";
      if (sel.fileMeta) sel.fileMeta.textContent = "";
      if (sel.empty) sel.empty.hidden = false;
      if (sel.image) sel.image.hidden = true;
      if (sel.downloadOnly) sel.downloadOnly.hidden = true;
      if (sel.editorWrap) sel.editorWrap.hidden = true;
      if (sel.save) sel.save.disabled = true;
      if (sel.download) sel.download.disabled = true;
      if (sel.del) sel.del.disabled = true;
      if (sel.close) sel.close.disabled = true;
      document.querySelectorAll(".h2a-files-row.is-selected").forEach(function (row) {
        row.classList.remove("is-selected");
      });
    }

    function ensureEditor(language, value) {
      if (!state.editor && editorFactory && sel.textarea) {
        state.editor = editorFactory.create(sel.textarea, {
          language: language || "text",
          value: value || "",
          onSave: function () { saveFile(); }
        });
        if (state.editor && state.editor.cm) {
          state.editor.cm.on("change", function () {
            if (!state.current || state.current.kind !== "text") return;
            markDirty(state.editor.getValue() !== state.loadedContent);
          });
        }
      } else if (state.editor) {
        state.editor.setLanguage(language || "text");
        state.editor.setValue(value || "", language || "text");
        state.editor.setReadOnly(false);
      } else if (sel.textarea) {
        sel.textarea.value = value || "";
        sel.textarea.oninput = function () {
          if (state.current && state.current.kind === "text") {
            markDirty(sel.textarea.value !== state.loadedContent);
          }
        };
      }
      markDirty(false);
    }

    function editorValue() {
      if (state.editor) return state.editor.getValue();
      return sel.textarea ? sel.textarea.value : "";
    }

    function renderBreadcrumb(data) {
      if (!sel.breadcrumb) return;
      sel.breadcrumb.textContent = "";
      (data.breadcrumb || []).forEach(function (crumb, index) {
        if (index > 0) sel.breadcrumb.appendChild(el("span", "h2a-files-crumb-sep", "/"));
        var isLast = index === (data.breadcrumb || []).length - 1;
        var btn = el("button", "h2a-files-crumb-btn" + (isLast ? " is-current" : ""), crumb.name);
        btn.type = "button";
        btn.addEventListener("click", function () {
          if (crumb.path === state.path) return;
          if (!confirmDiscard()) return;
          loadDir(crumb.path);
        });
        sel.breadcrumb.appendChild(btn);
      });
    }

    function rowIconFor(entry) {
      if (entry.is_dir) return "folder";
      if (entry.kind === "image") return "image";
      if (entry.kind === "video") return "video";
      if (entry.kind === "text") return "file-text";
      return "file";
    }

    function renderEntries() {
      if (!sel.list) return;
      sel.list.textContent = "";
      if (!state.entries.length) {
        sel.list.appendChild(el("div", "h2a-files-empty", "这个目录是空的（隐藏 .git / .h2agent 等内部项）"));
        return;
      }
      state.entries.forEach(function (entry) {
        var row = el("div", "h2a-files-row" + (entry.is_tmp ? " is-tmp" : ""));
        row.setAttribute("data-fm-row", entry.path);
        row.appendChild(iconSpan(rowIconFor(entry)));
        var main = el("div", "h2a-files-row-main");
        var nameLine = el("div", "h2a-files-row-name");
        nameLine.appendChild(el("span", "", entry.name));
        if (entry.is_tmp) nameLine.appendChild(el("span", "badge badge-warning", "TMP"));
        if (entry.is_dir) nameLine.appendChild(el("span", "badge badge-neutral", "目录"));
        if (entry.kind === "image") nameLine.appendChild(el("span", "badge badge-neutral", "图片"));
        if (entry.kind === "video") nameLine.appendChild(el("span", "badge badge-neutral", "视频"));
        main.appendChild(nameLine);
        var sub = entry.is_dir
          ? "点击进入 · 可打包 / 删除"
          : fmtSize(entry.size) + " · " + fmtTime(entry.mtime) +
            (entry.editable ? " · 可编辑" : (entry.previewable ? " · 可预览" : " · 仅下载"));
        main.appendChild(el("div", "h2a-files-row-sub", sub));
        row.appendChild(main);
        var actions = el("div", "h2a-files-row-actions");
        if (entry.is_dir) {
          actions.appendChild(button("打包", { title: "打包此目录为 zip（30 分钟临时链接）" }, "h2a-files-zip-row"));
          actions.lastChild.addEventListener("click", function (ev) { ev.stopPropagation(); zipDir(entry.path); });
        } else {
          var dl = button("下载", { title: "下载（30 分钟临时链接）" });
          dl.addEventListener("click", function (ev) { ev.stopPropagation(); downloadPath(entry.path, entry.name); });
          actions.appendChild(dl);
        }
        var rm = button("删除", { title: "删除（默认移入回收站）" }, "h2a-files-danger");
        rm.addEventListener("click", function (ev) { ev.stopPropagation(); deletePath(entry.path, entry.name); });
        actions.appendChild(rm);
        row.appendChild(actions);
        row.addEventListener("click", function () {
          if (entry.is_dir) {
            if (!confirmDiscard()) return;
            loadDir(entry.path);
          } else {
            openFile(entry);
          }
        });
        sel.list.appendChild(row);
      });
    }

    function markSelected(path) {
      document.querySelectorAll(".h2a-files-row").forEach(function (row) {
        row.classList.toggle("is-selected", row.getAttribute("data-fm-row") === path);
      });
    }

    function loadDir(path) {
      setBusy(true);
      return getApi("list", { workspace_id: state.workspaceId, path: path || "" }).then(function (data) {
        state.path = data.path || "";
        state.entries = data.entries || [];
        renderBreadcrumb(data);
        renderEntries();
        if (sel.up) sel.up.disabled = !state.path;
        var ws = selectedWorkspace();
        setStatus("目录：" + (ws.display_path || "/") + (state.path ? "/" + state.path : "") +
          " · " + state.entries.length + " 项" + (data.truncated ? "（已截断）" : ""));
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function showStage(which) {
      if (sel.empty) sel.empty.hidden = which !== "empty";
      if (sel.image) sel.image.hidden = which !== "image";
      if (sel.downloadOnly) sel.downloadOnly.hidden = which !== "download";
      if (sel.editorWrap) sel.editorWrap.hidden = which !== "text";
    }

    function openFile(entry) {
      if (!confirmDiscard()) return;
      setBusy(true);
      closeFile();
      return postApi({ action: "read", path: entry.path }).then(function (data) {
        state.current = data;
        if (sel.fileName) sel.fileName.textContent = data.name;
        if (sel.fileMeta) {
          sel.fileMeta.textContent = fmtSize(data.size) + " · " + fmtTime(data.mtime) +
            (data.kind === "text" ? " · " + (data.language || "text") : "");
        }
        if (sel.download) sel.download.disabled = false;
        if (sel.del) sel.del.disabled = false;
        if (sel.close) sel.close.disabled = false;
        if (data.kind === "text") {
          state.loadedContent = data.content || "";
          ensureEditor(data.language || "text", state.loadedContent);
          showStage("text");
          if (sel.save) sel.save.disabled = false;
          if (state.editor && state.editor.refresh) setTimeout(function () { state.editor.refresh(); }, 30);
          setStatus("文本文件 · Monokai 编辑器 · Ctrl/Cmd+S 保存 · " + fmtSize(data.size));
        } else if (data.kind === "image") {
          showStage("image");
          if (sel.imageEl) sel.imageEl.src = data.url;
          if (sel.imageMeta) sel.imageMeta.textContent = "临时预览链接 30 分钟内有效（过期自动清理）；下载同样走临时链接。";
          if (sel.save) sel.save.disabled = true;
          setStatus("图片预览 · 临时链接 30 分钟有效");
        } else {
          showStage("download");
          if (sel.downloadOnlyText) sel.downloadOnlyText.textContent = data.reason || "该类型不支持在线预览，请下载查看。";
          if (sel.save) sel.save.disabled = true;
          setStatus(data.kind === "video" ? "视频文件 · 仅支持下载" : "二进制/大文件 · 仅支持下载");
        }
        markSelected(entry.path);
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function saveFile() {
      if (!state.current || state.current.kind !== "text" || state.busy) return;
      var content = editorValue();
      if (content === state.loadedContent) {
        markDirty(false);
        notify("没有修改需要保存", "ok");
        return;
      }
      setBusy(true);
      return postApi({ action: "write", path: state.current.path, content: content }).then(function (data) {
        state.loadedContent = content;
        state.current.size = data.size;
        state.current.mtime = data.mtime;
        markDirty(false);
        if (sel.fileMeta) {
          sel.fileMeta.textContent = fmtSize(data.size) + " · " + fmtTime(data.mtime) + " · " + (data.language || "text");
        }
        notify("已保存 " + state.current.name + (data.commit ? "（git 快照 " + data.commit + "）" : "（系统仓库根不自动提交）"), "ok");
        loadDir(state.path);
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function triggerDownload(data) {
      var link = document.createElement("a");
      link.href = data.url;
      link.download = data.filename || "download";
      document.body.appendChild(link);
      link.click();
      link.remove();
      var minutes = Math.round((data.ttl_seconds || 1800) / 60);
      notify("下载链接已生成（" + minutes + " 分钟内有效，过期自动清理）", "ok");
    }

    function downloadPath(path, name) {
      setBusy(true);
      return postApi({ action: "download", path: path }).then(function (data) {
        triggerDownload(data);
        setStatus("已生成下载链接：" + (name || ""));
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function zipDir(path) {
      setBusy(true);
      return postApi({ action: "zip", path: path }).then(function (data) {
        triggerDownload(data);
        setStatus("已打包 " + (data.files || 0) + " 个文件（" + fmtSize(data.size) + "）");
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function deletePath(path, name) {
      var msg = state.rmToTrash
        ? "删除 " + name + "？将移入你的回收站，可在「回收站」恢复或永久删除。"
        : "当前已关闭 rm 回收站，删除 " + name + " 将直接永久删除，确定继续？";
      if (!window.confirm(msg)) return;
      setBusy(true);
      return postApi({ action: "delete", path: path }).then(function (data) {
        if (state.current && state.current.path === path) closeFile();
        notify(data.trashed ? "已移入回收站" : "已直接删除", "ok");
        return Promise.all([loadDir(state.path), refreshTrashCount()]);
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function createEntry(kind) {
      var label = kind === "dir" ? "新目录名称" : "新文件名（例如 notes.md / main.py）";
      var name = window.prompt(label, "");
      if (name === null) return;
      name = name.trim();
      if (!name) { notify("名称不能为空", "error"); return; }
      setBusy(true);
      return postApi({ action: "create", dir: state.path, name: name, kind: kind, content: "" }).then(function (data) {
        notify((kind === "dir" ? "已创建目录 " : "已创建文件 ") + data.name, "ok");
        return loadDir(state.path).then(function () {
          if (kind === "file") {
            openFile({ path: data.path, name: data.name, is_dir: false, kind: "text", size: 0 });
          }
        });
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function uploadPicked(file) {
      if (!file) return;
      if (file.size > state.maxUpload) {
        notify("文件超过 " + Math.round(state.maxUpload / 1024 / 1024) + "MB 上传上限", "error");
        return;
      }
      setBusy(true);
      var reader = new FileReader();
      reader.onload = function () {
        var raw = String(reader.result || "");
        var base64 = raw.indexOf(",") >= 0 ? raw.split(",")[1] : raw;
        postApi({ action: "upload", dir: state.path, name: file.name, content_base64: base64 }).then(function (data) {
          notify("已上传 " + data.name + "（" + fmtSize(data.size) + "）", "ok");
          return loadDir(state.path);
        }).catch(function (err) {
          notify(err.message, "error");
        }).finally(function () { setBusy(false); });
      };
      reader.onerror = function () {
        setBusy(false);
        notify("读取本地文件失败", "error");
      };
      reader.readAsDataURL(file);
    }

    function cleanTmp() {
      var msg = state.rmToTrash
        ? "清理当前工作区的 .tmp？其中内容会移入你的回收站，可在回收站恢复。"
        : "当前已关闭 rm 回收站，清理 .tmp 将直接永久删除其中内容，确定继续？";
      if (!window.confirm(msg)) return;
      setBusy(true);
      return postApi({ action: "clean_tmp" }).then(function (data) {
        notify(
          data.removed
            ? ("已清理 .tmp：" + data.removed + " 项" + (data.trashed ? "（已移入回收站）" : "（已直接删除）"))
            : ".tmp 已经是空的",
          "ok"
        );
        return Promise.all([loadDir(state.path), refreshTrashCount()]);
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function refreshTrashCount() {
      return getApi("trash").then(function (data) {
        state.trashTotal = data.total || 0;
        if (sel.trashCount) sel.trashCount.textContent = String(state.trashTotal);
        if (sel.trashEmpty) sel.trashEmpty.disabled = !state.trashTotal;
        return data;
      }).catch(function () { return { runs: [], total: 0 }; });
    }

    function renderTrash(data) {
      if (!sel.trashList) return;
      sel.trashList.textContent = "";
      state.trashTotal = data.total || 0;
      if (sel.trashCount) sel.trashCount.textContent = String(state.trashTotal);
      if (sel.trashEmpty) sel.trashEmpty.disabled = !state.trashTotal;
      var runs = data.runs || [];
      if (!runs.length) {
        sel.trashList.appendChild(el("div", "h2a-files-empty", "回收站是空的（只显示当前用户的回收站）"));
        return;
      }
      runs.forEach(function (run) {
        var runEl = el("div", "h2a-files-trash-run");
        var head = el("div", "h2a-files-trash-run-head");
        head.appendChild(el("strong", "", run.run_id));
        if (run.created_at) head.appendChild(el("span", "", run.created_at));
        head.appendChild(el("span", "", "操作：" + ((run.argv || []).join(" ") || "—")));
        runEl.appendChild(head);
        (run.entries || []).forEach(function (entry) {
          var row = el("div", "h2a-files-trash-row");
          row.appendChild(iconSpan(entry.type === "dir" ? "folder" : (entry.type === "image" ? "image" : "file-text")));
          var main = el("div", "h2a-files-trash-main");
          main.appendChild(el("div", "h2a-files-trash-name", entry.name));
          var scope = entry.scope === "workspace" ? "工作区" : (entry.scope === "repo" ? "仓库根" : "工作区外");
          var sub = scope + " · 原路径：" + entry.original + " · " +
            (entry.type === "dir" ? "目录" : fmtSize(entry.size)) +
            (entry.removed_at ? " · 删除于 " + entry.removed_at : "") +
            (entry.restorable ? "" : " · 不可恢复");
          main.appendChild(el("div", "h2a-files-trash-sub", sub));
          row.appendChild(main);
          var actions = el("div", "h2a-files-trash-actions");
          var restore = button("恢复", { title: entry.restorable ? "恢复到原路径" : "无法恢复" }, "h2a-files-restore");
          restore.disabled = !entry.restorable;
          restore.addEventListener("click", function () { restoreEntry(run.run_id, entry.index); });
          actions.appendChild(restore);
          var del = button("永久删除", { title: "永久删除，不可恢复" }, "h2a-files-danger");
          del.addEventListener("click", function () {
            deleteTrashEntry(run.run_id, entry.index, entry.name);
          });
          actions.appendChild(del);
          row.appendChild(actions);
          runEl.appendChild(row);
        });
        sel.trashList.appendChild(runEl);
      });
    }

    function loadTrash() {
      setBusy(true);
      return getApi("trash").then(function (data) {
        renderTrash(data);
        setStatus("回收站：" + (data.total || 0) + " 项 · 仅当前用户");
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function restoreEntry(runId, index) {
      setBusy(true);
      return postApi({ action: "trash_restore", run_id: runId, index: index }).then(function (data) {
        notify("已恢复：" + data.restored + (data.commit ? "（git 快照 " + data.commit + "）" : ""), "ok");
        return Promise.all([loadTrash(), loadDir(state.path)]);
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function deleteTrashEntry(runId, index, name) {
      if (!window.confirm("永久删除回收站中的 " + name + "？此操作不可恢复。")) return;
      setBusy(true);
      return postApi({ action: "trash_delete", run_id: runId, index: index }).then(function () {
        notify("已永久删除", "ok");
        return loadTrash();
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function emptyTrash() {
      if (!window.confirm("清空当前用户的全部回收站内容？此操作不可恢复。")) return;
      setBusy(true);
      return postApi({ action: "trash_empty" }).then(function (data) {
        notify("回收站已清空（" + (data.entries || 0) + " 项）", "ok");
        return loadTrash();
      }).catch(function (err) {
        notify(err.message, "error");
      }).finally(function () { setBusy(false); });
    }

    function switchTab(tab) {
      if (tab === state.tab) return;
      if (tab === "trash" && !confirmDiscard()) return;
      state.tab = tab;
      sel.tabs.forEach(function (btn) {
        var active = btn.getAttribute("data-fm-tab") === tab;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-selected", active ? "true" : "false");
      });
      if (sel.filesView) sel.filesView.hidden = tab !== "files";
      if (sel.trashView) sel.trashView.hidden = tab !== "trash";
      if (tab === "trash") loadTrash(); else loadDir(state.path);
    }

    function bindEvents() {
      sel.tabs.forEach(function (btn) {
        btn.addEventListener("click", function () { switchTab(btn.getAttribute("data-fm-tab")); });
      });
      if (sel.workspace) {
        sel.workspace.addEventListener("change", function () {
          if (!confirmDiscard()) { sel.workspace.value = state.workspaceId; return; }
          state.workspaceId = sel.workspace.value;
          closeFile();
          loadDir("").then(function () { return refreshTrashCount(); });
        });
      }
      if (sel.up) sel.up.addEventListener("click", function () {
        if (!state.path) return;
        if (!confirmDiscard()) return;
        var parent = state.path.indexOf("/") >= 0 ? state.path.substring(0, state.path.lastIndexOf("/")) : "";
        loadDir(parent);
      });
      if (sel.refresh) sel.refresh.addEventListener("click", function () { loadDir(state.path); });
      if (sel.newDir) sel.newDir.addEventListener("click", function () { createEntry("dir"); });
      if (sel.newFile) sel.newFile.addEventListener("click", function () { createEntry("file"); });
      if (sel.uploadBtn && sel.uploadInput) {
        sel.uploadBtn.addEventListener("click", function () { sel.uploadInput.click(); });
        sel.uploadInput.addEventListener("change", function () {
          var file = sel.uploadInput.files && sel.uploadInput.files[0];
          sel.uploadInput.value = "";
          uploadPicked(file);
        });
      }
      if (sel.zip) sel.zip.addEventListener("click", function () { zipDir(state.path); });
      if (sel.cleanTmp) sel.cleanTmp.addEventListener("click", cleanTmp);
      if (sel.save) sel.save.addEventListener("click", saveFile);
      if (sel.download) sel.download.addEventListener("click", function () {
        if (state.current) downloadPath(state.current.path, state.current.name);
      });
      if (sel.del) sel.del.addEventListener("click", function () {
        if (state.current) deletePath(state.current.path, state.current.name);
      });
      if (sel.close) sel.close.addEventListener("click", function () {
        if (!confirmDiscard()) return;
        closeFile();
      });
      if (sel.downloadOnlyBtn) sel.downloadOnlyBtn.addEventListener("click", function () {
        if (state.current) downloadPath(state.current.path, state.current.name);
      });
      if (sel.trashEmpty) sel.trashEmpty.addEventListener("click", emptyTrash);
      window.addEventListener("beforeunload", function (ev) {
        if (!state.dirty) return;
        ev.preventDefault();
        ev.returnValue = "";
      });
      document.addEventListener("keydown", function (ev) {
        if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
          if (state.tab === "files" && state.current && state.current.kind === "text") {
            ev.preventDefault();
            saveFile();
          }
        }
      });
    }

    function init() {
      bindEvents();
      setBusy(true);
      getApi("init").then(function (data) {
        state.workspaces = data.workspaces || [];
        state.workspaceId = data.default_id || (state.workspaces[0] && state.workspaces[0].id) || "";
        state.defaultId = state.workspaceId;
        state.rmToTrash = data.rm_to_trash !== false;
        state.maxText = data.max_text_bytes || state.maxText;
        state.maxUpload = data.max_upload_bytes || state.maxUpload;
        state.trashTotal = data.trash_total || 0;
        if (sel.workspace) {
          if (!sel.workspace.options.length) {
            sel.workspace.textContent = "";
            state.workspaces.forEach(function (ws) {
              var opt = document.createElement("option");
              opt.value = ws.id;
              opt.textContent = (ws.display_path || ws.name || "/") + (ws.default ? "（默认）" : "");
              sel.workspace.appendChild(opt);
            });
          }
          sel.workspace.value = state.workspaceId;
        }
        if (sel.trashCount) sel.trashCount.textContent = String(state.trashTotal);
        if (sel.trashEmpty) sel.trashEmpty.disabled = !state.trashTotal;
        return loadDir("");
      }).catch(function (err) {
        notify(err.message || "加载失败", "error");
      }).finally(function () { setBusy(false); });
    }

    init();
  });
})();
