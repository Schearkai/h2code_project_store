/* h2agent memory page: extract/add/delete/clear/filter. */
(function () {
  "use strict";
  function ready(cb) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", cb);
    else cb();
  }
  ready(function () {
    var A = window.H2A;
    if (!A) return;
    var errorBox = document.querySelector("[data-memory-error]");
    var okBox = document.querySelector("[data-memory-ok]");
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
      return A.post("/api/memory", payload);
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

    function readBase64(file) {
      return new Promise(function (resolve, reject) {
        var reader = new FileReader();
        reader.onload = function () {
          var value = String(reader.result || "");
          var index = value.indexOf(",");
          resolve(index >= 0 ? value.slice(index + 1) : value);
        };
        reader.onerror = function () { reject(new Error("读取备份文件失败")); };
        reader.readAsDataURL(file);
      });
    }
    function downloadBase64(filename, encoded) {
      var binary = window.atob(String(encoded || ""));
      var bytes = new Uint8Array(binary.length);
      for (var i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
      var blob = new Blob([bytes], { type: "application/zip" });
      var url = URL.createObjectURL(blob);
      var link = document.createElement("a");
      link.href = url;
      link.download = filename || "h2agent-memory.zip";
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    }
    A.qsa("[data-memory-export]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        setBusy(btn, true, "打包中…");
        try {
          var res = await post({ action: "export" });
          var data = res || {};
          if (!data.data_base64) throw new Error("打包结果为空");
          downloadBase64(data.filename, data.data_base64);
          ok("已打包当前记忆：" + String(data.documents || 0) + " 篇快照 / " + String(data.chunks || 0) + " 块 / 共 " + String((data.counts || {}).total || 0) + " 条记忆");
        } catch (error) {
          fail(error);
        } finally {
          setBusy(btn, false);
        }
      });
    });
    A.qsa("[data-memory-import]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var input = document.createElement("input");
        input.type = "file";
        input.accept = ".zip,application/zip";
        input.style.display = "none";
        document.body.appendChild(input);
        input.addEventListener("change", async function () {
          var file = input.files && input.files[0];
          document.body.removeChild(input);
          if (!file) return;
          if (!window.confirm("恢复会用备份覆盖当前用户的全部记忆（快照、全文分块、要点、会话摘要）；恢复前会自动保留当前记忆备份。是否继续？")) return;
          setBusy(btn, true, "恢复中…");
          try {
            var encoded = await readBase64(file);
            var res = await post({ action: "restore", data_base64: encoded });
            var data = res || {};
            ok("已恢复记忆：" + String(data.documents || 0) + " 篇快照 / " + String(data.chunks || 0) + " 块 / 共 " + String((data.counts || {}).total || 0) + " 条，正在刷新…");
            window.setTimeout(function () { window.location.reload(); }, 900);
          } catch (error) {
            fail(error);
            setBusy(btn, false);
          }
        });
        input.click();
      });
    });

    A.qsa("[data-memory-extract]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var sid = btn.getAttribute("data-memory-extract") || "";
        setBusy(btn, true, "整理中…");
        try {
          var res = await post({ action: "extract", session_id: sid });
          var data = res || {};
          ok("已整理：新增 " + Number(data.facts_inserted || 0) + " 条，合并 " + Number(data.facts_merged || 0) + " 条，正在刷新…");
          reloadSoon();
        } catch (error) {
          fail(error);
          setBusy(btn, false);
        }
      });
    });

    var addBtn = document.querySelector("[data-memory-add]");
    if (addBtn) {
      addBtn.addEventListener("click", async function () {
        var textEl = document.querySelector("[data-memory-text]");
        var kindEl = document.querySelector("[data-memory-kind]");
        var text = textEl ? String(textEl.value || "").trim() : "";
        if (!text) {
          if (textEl) textEl.focus();
          fail(new Error("请先填写要记住的内容"));
          return;
        }
        setBusy(addBtn, true, "保存中…");
        try {
          await post({ action: "add", text: text, kind: kindEl ? kindEl.value : "fact" });
          ok("已添加记忆，正在刷新…");
          reloadSoon();
        } catch (error) {
          fail(error);
          setBusy(addBtn, false);
        }
      });
    }

    A.qsa("[data-memory-doc-delete]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var id = btn.getAttribute("data-memory-doc-delete") || "";
        if (!window.confirm("删除这篇文档的入库快照（全文分块 + 要点）？只删除记忆，不影响源文件。")) return;
        setBusy(btn, true);
        try {
          await post({ action: "delete_document", id: id });
          ok("已删除文档快照，正在返回记忆页…");
          window.setTimeout(function () { window.location.href = "/learning"; }, 450);
        } catch (error) {
          fail(error);
          setBusy(btn, false);
        }
      });
    });

    A.qsa("[data-memory-delete]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var id = btn.getAttribute("data-memory-delete") || "";
        if (!window.confirm("删除这条记忆？删除后不可恢复。")) return;
        setBusy(btn, true);
        try {
          await post({ action: "delete", id: id });
          ok("已删除，正在刷新…");
          reloadSoon();
        } catch (error) {
          fail(error);
          setBusy(btn, false);
        }
      });
    });

    var clearBtn = document.querySelector("[data-memory-clear]");
    if (clearBtn) {
      clearBtn.addEventListener("click", async function () {
        if (!window.confirm("清空当前用户的全部记忆、摘要与召回记录？此操作不可恢复，不影响其他用户。")) return;
        setBusy(clearBtn, true, "清空中…");
        try {
          await post({ action: "clear" });
          ok("已清空全部记忆，正在刷新…");
          reloadSoon();
        } catch (error) {
          fail(error);
          setBusy(clearBtn, false);
        }
      });
    }

    var filters = A.qsa("[data-memory-filter]");
    filters.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var kind = btn.getAttribute("data-memory-filter") || "all";
        filters.forEach(function (item) { item.classList.toggle("is-active", item === btn); });
        A.qsa("[data-memory-item]").forEach(function (row) {
          row.hidden = kind !== "all" && row.getAttribute("data-memory-kind") !== kind;
        });
        var empty = document.querySelector("[data-memory-filter-empty]");
        if (empty) {
          var visible = A.qsa("[data-memory-item]").filter(function (row) { return !row.hidden; }).length;
          empty.hidden = visible !== 0;
        }
      });
    });
  });
})();
