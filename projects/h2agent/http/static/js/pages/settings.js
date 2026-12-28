/* h2agent settings page: per-user model directory/key, defaults, workspaces. */
(function () {
  "use strict";

  function ready(callback) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", callback);
    else callback();
  }

  ready(function () {
    var A = window.H2A;
    // 与后端 LlmService.provider_defaults 对齐的兜底（旧接口/加载失败时仍可编辑）。
    var FALLBACK_PROVIDER_DEFAULTS = {
      deepseek: {
        context_window: 1048576,
        max_output_tokens: 256000,
        input_types: ["text"],
        models: [
          { id: "deepseek-flash", name: "DeepSeek Flash", context_window: 1048576, max_output_tokens: 256000, input_types: ["text", "image"] },
          { id: "deepseek-v4-pro", name: "DeepSeek V4 Pro", context_window: 1048576, max_output_tokens: 256000, input_types: ["text"] }
        ]
      },
      openai: {
        context_window: 1000000,
        max_output_tokens: 128000,
        input_types: ["text"],
        models: []
      }
    };
    var state = {
      settings: null,
      workspaces: [],
      defaultId: "",
      models: [],
      providerDefaults: {}
    };
    var errorEl = document.querySelector("[data-h2a-settings-error]");
    var okEl = document.querySelector("[data-h2a-settings-ok]");
    var providerEl = document.querySelector("[data-h2a-provider]");
    var baseEl = document.querySelector("[data-h2a-base]");
    var keyEl = document.querySelector("[data-h2a-key]");
    var keyHintEl = document.querySelector("[data-h2a-key-hint]");
    var modelEl = document.querySelector("[data-h2a-model]");
    var manualEl = document.querySelector("[data-h2a-model-manual]");
    var reasoningEl = document.querySelector("[data-h2a-reasoning]");
    var retryEl = document.querySelector("[data-h2a-retry-policy]");
    var discoverStatusEl = document.querySelector("[data-h2a-discover-status]");
    var modelDirEl = document.querySelector("[data-h2a-model-dir]");
    var modelAddBtn = document.querySelector("[data-h2a-model-add]");
    var modelsResetBtn = document.querySelector("[data-h2a-models-reset]");
    var presetEl = document.querySelector("[data-h2a-default-preset]");
    var permissionEl = document.querySelector("[data-h2a-default-permission]");
    var rmEl = document.querySelector("[data-h2a-rm]");
    var runtimeEls = Array.prototype.slice.call(document.querySelectorAll("[data-h2a-runtime]"));
    var wsListEl = document.querySelector("[data-h2a-workspaces]");
    var wsPathEl = document.querySelector("[data-h2a-ws-path]");
    var wsHintEl = document.querySelector("[data-h2a-ws-hint]");
    var wsManualEl = document.querySelector("[data-h2a-ws-manual]");
    var profileEl = document.querySelector("[data-h2a-profile]");
    var toolsEl = document.querySelector("[data-h2a-tools]");
    var systemLink = document.querySelector("[data-h2a-system-link]");

    function ok(message) {
      A.hideError(errorEl);
      if (okEl) {
        okEl.textContent = message;
        okEl.hidden = !message;
      }
    }

    function fail(error) {
      if (okEl) okEl.hidden = true;
      A.showError(errorEl, error);
    }

    // ---------- model directory helpers ----------
    function currentProvider() {
      return (providerEl && providerEl.value) || "deepseek";
    }

    function providerDefaults(provider) {
      var all = state.providerDefaults || {};
      if (all[provider] && Array.isArray(all[provider].models)) return all[provider];
      return FALLBACK_PROVIDER_DEFAULTS[provider] || FALLBACK_PROVIDER_DEFAULTS.deepseek;
    }

    function knownModelDefaults(provider, id) {
      var list = providerDefaults(provider).models || [];
      for (var i = 0; i < list.length; i++) {
        if (list[i] && list[i].id === id) return list[i];
      }
      return null;
    }

    function defaultMetaFor(provider, id) {
      var known = knownModelDefaults(provider, id);
      if (known) return known;
      var defs = providerDefaults(provider);
      return {
        id: id,
        name: id,
        context_window: defs.context_window,
        max_output_tokens: defs.max_output_tokens,
        input_types: defs.input_types || ["text"]
      };
    }

    function normalizeInputs(list) {
      var out = [];
      (list || []).forEach(function (item) {
        var v = String(item || "").toLowerCase();
        if (v === "text" && out.indexOf("text") < 0) out.push("text");
        if ((v === "image" || v === "vision") && out.indexOf("image") < 0) out.push("image");
      });
      if (!out.length) out = ["text"];
      if (out.indexOf("text") < 0) out.unshift("text");
      return ["text", "image"].filter(function (x) { return out.indexOf(x) >= 0; });
    }

    function formatCapacity(value) {
      if (value === null || value === undefined || value === "") return "";
      var n = Number(value);
      if (!isFinite(n) || n <= 0 || Math.floor(n) !== n) return String(value);
      if (n >= 1000000000) { var bv = Math.round(n / 10000000) / 100; return String(bv).replace(/\.0+$/, "") + "B"; }
      if (n >= 1000000) { var mv = Math.round(n / 100000) / 10; return String(mv).replace(/\.0+$/, "") + "M"; }
      if (n >= 1000) { return String(Math.round(n / 1000)) + "K"; }
      return String(n);
    }

    function parseCapacity(text) {
      var raw = String(text === null || text === undefined ? "" : text).trim().replace(/[, _]/g, "");
      if (!raw) return null;
      var match = /^(\d+(?:\.\d+)?)([kmb])?$/i.exec(raw);
      if (!match) return NaN;
      var scales = { k: 1000, m: 1000000, b: 1000000000 };
      var scale = scales[(match[2] || "").toLowerCase()] || 1;
      var scaled = Number(match[1]) * scale;
      var rounded = Math.round(scaled);
      return Math.abs(scaled - rounded) < 1e-6 ? rounded : NaN;
    }

    function blankRow() {
      return {
        id: "",
        name: "",
        context_text: "",
        context_window: null,
        max_text: "",
        max_output_tokens: null,
        input_types: ["text"],
        input_touched: false,
        reasoning_efforts: null
      };
    }

    function rowFromEntry(entry, provider) {
      var e = entry && typeof entry === "object" ? entry : { id: String(entry || "") };
      var id = String(e.id || "").trim();
      var fallback = defaultMetaFor(provider, id || "deepseek-flash");
      var ctxRaw = e.context_window !== undefined ? e.context_window : (e.contextWindow !== undefined ? e.contextWindow : null);
      var maxRaw = e.max_output_tokens !== undefined ? e.max_output_tokens : (e.maxTokens !== undefined ? e.maxTokens : null);
      var ctx = ctxRaw === null || ctxRaw === "" || ctxRaw === undefined ? Number(fallback.context_window) : Number(ctxRaw);
      var maxOut = maxRaw === null || maxRaw === "" || maxRaw === undefined ? Number(fallback.max_output_tokens) : Number(maxRaw);
      if (!isFinite(ctx) || ctx <= 0) ctx = Number(providerDefaults(provider).context_window);
      if (!isFinite(maxOut) || maxOut <= 0) maxOut = Math.min(Number(providerDefaults(provider).max_output_tokens), ctx);
      var rawInputs = e.input_types !== undefined ? e.input_types : (e.input !== undefined ? e.input : e.inputModalities);
      var efforts = e.reasoning_efforts || (e.reasoningEfforts && typeof e.reasoningEfforts === "object" ? Object.keys(e.reasoningEfforts) : null);
      return {
        id: id,
        name: String(e.name || ""),
        context_text: formatCapacity(Math.round(ctx)),
        context_window: Math.round(ctx),
        max_text: formatCapacity(Math.round(maxOut)),
        max_output_tokens: Math.round(maxOut),
        input_types: normalizeInputs(rawInputs),
        input_touched: false,
        reasoning_efforts: Array.isArray(efforts) ? efforts.slice() : null
      };
    }

    function ensureModelRow(id) {
      var mid = String(id || "").trim();
      if (!mid) return false;
      for (var i = 0; i < state.models.length; i++) {
        if (state.models[i].id === mid) return false;
      }
      state.models.push(rowFromEntry(defaultMetaFor(currentProvider(), mid), currentProvider()));
      return true;
    }

    function selectedModelId() {
      var manual = manualEl ? String(manualEl.value || "").trim() : "";
      if (manual) return manual;
      return (modelEl && modelEl.value) || "deepseek-flash";
    }

    function displayNameFor(id) {
      var mid = String(id || "").trim();
      for (var i = 0; i < state.models.length; i++) {
        if (state.models[i].id === mid) return String(state.models[i].name || "").trim() || mid;
      }
      return mid;
    }

    // ---------- model directory rendering ----------
    function makeField(labelText, className) {
      var wrap = A.el("div", "h2a-model-field" + (className ? " " + className : ""));
      wrap.appendChild(A.el("span", "h2a-model-field-label", labelText));
      return wrap;
    }

    function makeTextInput(index, hook, value, placeholder, ariaLabel, title) {
      var input = document.createElement("input");
      input.className = "input";
      input.type = "text";
      input.value = value === null || value === undefined ? "" : String(value);
      if (placeholder) input.placeholder = placeholder;
      input.setAttribute(hook, String(index));
      input.setAttribute("aria-label", ariaLabel);
      if (title) input.title = title;
      return input;
    }

    function makeCheck(labelText, hook, index, checked) {
      var wrap = document.createElement("label");
      wrap.className = "check-pill";
      var input = document.createElement("input");
      input.type = "checkbox";
      input.checked = !!checked;
      input.setAttribute(hook, String(index));
      input.setAttribute("aria-label", labelText);
      wrap.appendChild(input);
      wrap.appendChild(A.el("span", "", labelText));
      return { wrap: wrap, input: input };
    }

    function renderModelDirectory() {
      if (!modelDirEl) return;
      A.clear(modelDirEl);
      if (!state.models.length) {
        modelDirEl.appendChild(A.el("div", "h2a-empty", "暂无模型；点击“添加模型”，或填写模型 ID 后获取可用模型。"));
        return;
      }
      var provider = currentProvider();
      var defs = providerDefaults(provider);
      var ctxHint = formatCapacity(defs.context_window) || "1M";
      var maxHint = formatCapacity(Math.min(Number(defs.max_output_tokens), Number(defs.context_window))) || "128K";
      state.models.forEach(function (row, index) {
        var item = A.el("div", "h2a-model-row");
        item.setAttribute("data-h2a-model-row", String(index));
        item.setAttribute("data-h2a-model-row-id", row.id || "");
        var head = A.el("div", "h2a-model-row-head");
        var idField = makeField("模型 ID", "h2a-model-field-id");
        var idInput = makeTextInput(index, "data-h2a-model-id", row.id, "例如 deepseek-flash / gpt-4o", "模型 ID " + (index + 1), "模型 ID 是实际发送给 API 的模型名；同一目录内不可重复");
        idField.appendChild(idInput);
        head.appendChild(idField);
        var nameField = makeField("显示名称", "h2a-model-field-name");
        var nameInput = makeTextInput(index, "data-h2a-model-name", row.name, "留空使用模型 ID", "显示名称 " + (index + 1), "用于设置页默认模型下拉与对话页模型菜单的显示名");
        nameField.appendChild(nameInput);
        head.appendChild(nameField);
        var removeBtn = A.el("button", "h2a-mini-btn danger h2a-model-remove", "删除");
        removeBtn.type = "button";
        removeBtn.setAttribute("data-h2a-model-remove", String(index));
        removeBtn.setAttribute("aria-label", "删除模型 " + (row.id || (index + 1)));
        removeBtn.title = "从模型目录删除这一行（保存后生效）";
        head.appendChild(removeBtn);
        item.appendChild(head);

        var grid = A.el("div", "h2a-model-row-grid");
        var ctxField = makeField("上下文窗口", "h2a-model-field-ctx");
        var ctxInput = makeTextInput(index, "data-h2a-model-context", row.context_text, "默认 " + ctxHint, "上下文窗口 " + (index + 1), "上下文窗口（token 数）；支持 1M / 128K / 1B 或纯数字，保存为整数；用于对话页上下文占比与统计");
        ctxField.appendChild(ctxInput);
        grid.appendChild(ctxField);
        var maxField = makeField("最大输出 token 数", "h2a-model-field-max");
        var maxInput = makeTextInput(index, "data-h2a-model-maxtokens", row.max_text, "默认 " + maxHint, "最大输出 token 数 " + (index + 1), "单次回复最大输出 token 数；支持 1M / 128K / 1B 或纯数字，保存为整数");
        maxField.appendChild(maxInput);
        grid.appendChild(maxField);
        var inputsField = makeField("输入类型", "h2a-model-field-inputs");
        var checks = A.el("div", "h2a-model-checks");
        var textCheck = makeCheck("文本", "data-h2a-model-input-text", index, row.input_types.indexOf("text") >= 0);
        var imageCheck = makeCheck("图片", "data-h2a-model-input-image", index, row.input_types.indexOf("image") >= 0);
        checks.appendChild(textCheck.wrap);
        checks.appendChild(imageCheck.wrap);
        inputsField.appendChild(checks);
        grid.appendChild(inputsField);
        item.appendChild(grid);

        idInput.addEventListener("input", function () {
          row.id = idInput.value;
          item.setAttribute("data-h2a-model-row-id", row.id);
        });
        idInput.addEventListener("blur", function () {
          var previous = String(row.id || "").trim();
          var next = idInput.value.trim();
          row.id = next;
          idInput.value = next;
          if (next) {
            var known = knownModelDefaults(provider, next);
            if (!String(row.name || "").trim()) {
              if (known && known.name && known.name !== next) row.name = known.name;
            }
            if (row.context_window === null || row.context_text === "") {
              row.context_window = Number(known ? known.context_window : providerDefaults(provider).context_window);
              row.context_text = formatCapacity(row.context_window);
            }
            if (row.max_output_tokens === null || row.max_text === "") {
              var fallbackMax = known ? Number(known.max_output_tokens) : Number(providerDefaults(provider).max_output_tokens);
              row.max_output_tokens = Math.min(fallbackMax, Number(row.context_window) || fallbackMax);
              row.max_text = formatCapacity(row.max_output_tokens);
            }
            if (!row.input_touched) row.input_types = normalizeInputs(known ? known.input_types : providerDefaults(provider).input_types);
          }
          if (previous && previous !== next) {
            if (manualEl && manualEl.value.trim() === previous) manualEl.value = next;
          }
          renderModelDirectory();
          var selected = selectedModelId();
          if (previous && modelEl && modelEl.value === previous && (!manualEl || !manualEl.value.trim())) selected = next || selected;
          refreshModelOptions(selected);
        });
        nameInput.addEventListener("input", function () {
          row.name = nameInput.value;
          if (!modelEl || !row.id) return;
          for (var oi = 0; oi < modelEl.options.length; oi++) {
            if (modelEl.options[oi].value === row.id) {
              modelEl.options[oi].textContent = String(row.name || "").trim() || row.id;
              break;
            }
          }
        });
        ctxInput.addEventListener("input", function () {
          row.context_text = ctxInput.value;
          row.context_window = parseCapacity(ctxInput.value);
        });
        ctxInput.addEventListener("blur", function () {
          var parsed = parseCapacity(ctxInput.value);
          if (parsed !== null && isFinite(parsed) && parsed > 0 && Math.floor(parsed) === parsed) {
            row.context_window = parsed;
            row.context_text = formatCapacity(parsed);
            ctxInput.value = row.context_text;
          } else if (ctxInput.value.trim() === "") {
            row.context_window = null;
            row.context_text = "";
          }
        });
        maxInput.addEventListener("input", function () {
          row.max_text = maxInput.value;
          row.max_output_tokens = parseCapacity(maxInput.value);
        });
        maxInput.addEventListener("blur", function () {
          var parsed = parseCapacity(maxInput.value);
          if (parsed !== null && isFinite(parsed) && parsed > 0 && Math.floor(parsed) === parsed) {
            row.max_output_tokens = parsed;
            row.max_text = formatCapacity(parsed);
            maxInput.value = row.max_text;
          } else if (maxInput.value.trim() === "") {
            row.max_output_tokens = null;
            row.max_text = "";
          }
        });
        textCheck.input.addEventListener("change", function () {
          row.input_touched = true;
          var imageOn = imageCheck.input.checked;
          if (!textCheck.input.checked && !imageOn) textCheck.input.checked = true;
          row.input_types = normalizeInputs([textCheck.input.checked ? "text" : "", imageOn ? "image" : ""]);
        });
        imageCheck.input.addEventListener("change", function () {
          row.input_touched = true;
          var textOn = textCheck.input.checked;
          if (!textCheck.input.checked && !imageCheck.input.checked) {
            textCheck.input.checked = true;
            textOn = true;
          }
          row.input_types = normalizeInputs([textOn ? "text" : "", imageCheck.input.checked ? "image" : ""]);
        });
        removeBtn.addEventListener("click", function () {
          var removedId = String(row.id || "").trim();
          state.models.splice(index, 1);
          var selected = selectedModelId();
          if (removedId && selected === removedId) {
            if (manualEl && manualEl.value.trim() === removedId) manualEl.value = "";
            selected = state.models.length ? state.models[0].id : "";
          }
          renderModelDirectory();
          refreshModelOptions(selected);
        });
        modelDirEl.appendChild(item);
      });
    }

    function fillModelOptions(entries, selected) {
      if (!modelEl) return;
      A.clear(modelEl);
      var list = (entries || []).slice();
      var hasSelected = selected && list.some(function (entry) { return entry.id === selected; });
      if (selected && !hasSelected) {
        list.push(rowFromEntry(defaultMetaFor(currentProvider(), selected), currentProvider()));
      }
      if (!list.length) {
        var defs = providerDefaults(currentProvider());
        if (defs.models && defs.models.length) {
          list = defs.models.map(function (entry) { return rowFromEntry(entry, currentProvider()); });
        } else {
          list.push(rowFromEntry(defaultMetaFor(currentProvider(), "deepseek-flash"), currentProvider()));
        }
      }
      list.forEach(function (entry) {
        var opt = document.createElement("option");
        opt.value = entry.id;
        opt.textContent = String(entry.name || "").trim() || entry.id;
        opt.title = entry.id + (entry.name && entry.name !== entry.id ? " · " + entry.name : "");
        modelEl.appendChild(opt);
      });
      var target = selected && list.some(function (entry) { return entry.id === selected; }) ? selected : list[0].id;
      modelEl.value = target;
    }

    function refreshModelOptions(selected) {
      var target = selected !== undefined ? selected : selectedModelId();
      var added = ensureModelRow(target);
      if (added) renderModelDirectory();
      fillModelOptions(state.models, target);
    }

    function resetModels() {
      var provider = currentProvider();
      var defs = providerDefaults(provider);
      state.models = (defs.models || []).map(function (entry) { return rowFromEntry(entry, provider); });
      var selected = selectedModelId();
      if (!state.models.length && selected) ensureModelRow(selected);
      if (state.models.length && selected && !state.models.some(function (row) { return row.id === selected; })) {
        // 恢复默认目录：DeepSeek 默认选中内置模型并清掉手动覆盖；OpenAI 无内置目录时保留当前所选。
        if (defs.models && defs.models.length) {
          selected = state.models[0].id;
          if (manualEl) manualEl.value = "";
        } else {
          ensureModelRow(selected);
        }
      }
      renderModelDirectory();
      fillModelOptions(state.models, selected || (state.models[0] ? state.models[0].id : ""));
      var note = "已恢复默认模型目录（" + state.models.length + " 个模型，尚未保存）；点击“保存模型配置”后生效";
      if (discoverStatusEl) discoverStatusEl.textContent = note;
      if (A.toast) A.toast("已恢复默认模型目录，点击“保存模型配置”后生效", "info");
    }

    function switchProvider() {
      var provider = currentProvider();
      var defs = providerDefaults(provider);
      state.models = (defs.models || []).map(function (entry) { return rowFromEntry(entry, provider); });
      if (manualEl) manualEl.value = "";
      var target = state.models.length ? state.models[0].id : selectedModelId();
      if (target) ensureModelRow(target);
      renderModelDirectory();
      fillModelOptions(state.models, target);
      if (discoverStatusEl) discoverStatusEl.textContent = "已切换服务类型，模型目录已重置为 " + provider + " 默认值（尚未保存）";
    }

    function adoptManualModel() {
      if (!manualEl) return;
      var id = manualEl.value.trim();
      manualEl.value = id;
      if (!id) {
        refreshModelOptions();
        return;
      }
      var added = ensureModelRow(id);
      if (added) renderModelDirectory();
      fillModelOptions(state.models, id);
      if (modelEl) modelEl.value = id;
    }

    function collectModels() {
      var provider = currentProvider();
      var defs = providerDefaults(provider);
      var out = [];
      var seen = {};
      state.models.forEach(function (row) {
        var id = String(row.id || "").trim();
        if (!id) return;
        if (seen[id]) throw new Error("模型 ID 不能重复：" + id);
        seen[id] = true;
        var known = knownModelDefaults(provider, id) || {};
        var ctxText = row.context_text === null || row.context_text === undefined ? "" : String(row.context_text).trim();
        var keptCtx = Number(row.context_window) > 0 ? Math.round(Number(row.context_window)) : null;
        var ctx = ctxText === "" ? Number(known.context_window || defs.context_window)
          : (keptCtx !== null && ctxText === formatCapacity(keptCtx) ? keptCtx : parseCapacity(ctxText));
        if (ctx === null || !isFinite(ctx) || ctx <= 0 || Math.floor(ctx) !== ctx) {
          throw new Error("模型 " + id + " 的上下文窗口必须是正整数（支持 1M / 128K / 1B 或纯数字）");
        }
        var maxText = row.max_text === null || row.max_text === undefined ? "" : String(row.max_text).trim();
        var maxDefault = Number(known.max_output_tokens || defs.max_output_tokens);
        var keptMax = Number(row.max_output_tokens) > 0 ? Math.round(Number(row.max_output_tokens)) : null;
        var maxOut = maxText === "" ? Math.min(maxDefault, ctx)
          : (keptMax !== null && maxText === formatCapacity(keptMax) ? keptMax : parseCapacity(maxText));
        if (maxOut === null || !isFinite(maxOut) || maxOut <= 0 || Math.floor(maxOut) !== maxOut) {
          throw new Error("模型 " + id + " 的最大输出 token 数必须是正整数（支持 1M / 128K / 1B 或纯数字）");
        }
        var rawInputs = Array.isArray(row.input_types) ? row.input_types : [];
        if (!rawInputs.length) throw new Error("模型 " + id + " 的输入类型至少选择 文本 或 图片");
        var entry = {
          id: id,
          name: String(row.name || "").trim() || id,
          context_window: ctx,
          max_output_tokens: maxOut,
          input_types: normalizeInputs(rawInputs)
        };
        if (Array.isArray(row.reasoning_efforts) && row.reasoning_efforts.length) {
          entry.reasoning_efforts = row.reasoning_efforts.slice();
        }
        out.push(entry);
      });
      return out;
    }

    // ---------- other settings ----------
    function fillRuntime() {
      var data = state.settings || {};
      var runtime = data.runtime || (data.prefs && data.prefs.runtime_config) || {};
      runtimeEls.forEach(function (el) {
        var value = runtime[el.getAttribute("data-h2a-runtime")];
        if (typeof value === "number" && isFinite(value)) el.value = String(value);
      });
    }

    function collectRuntime() {
      var out = {};
      runtimeEls.forEach(function (el) {
        var key = el.getAttribute("data-h2a-runtime");
        var label = el.getAttribute("data-h2a-runtime-label") || key;
        var raw = String(el.value || "").trim();
        var value = Number(raw);
        var min = Number(el.getAttribute("data-h2a-runtime-min"));
        var max = Number(el.getAttribute("data-h2a-runtime-max"));
        if (!raw || !Number.isFinite(value) || Math.floor(value) !== value) {
          throw new Error(label + " 必须是整数");
        }
        if (value < min || value > max) {
          throw new Error(label + " 超出范围（" + min + "–" + max + "）");
        }
        out[key] = value;
      });
      return out;
    }

    function renderWorkspaces() {
      A.clear(wsListEl);
      if (!state.workspaces.length) {
        wsListEl.appendChild(A.el("div", "h2a-empty", "暂无工作区"));
      }
      state.workspaces.forEach(function (ws) {
        var row = A.el("div", "h2a-ws-item");
        var left = A.el("div");
        var title = A.el("div", "", ws.name + (ws.id === state.defaultId ? "（默认）" : ""));
        if (ws.scope === "global") title.appendChild(A.badge("全局", "info"));
        if (!ws.writable) title.appendChild(A.badge("只读", "warning"));
        left.appendChild(title);
        left.appendChild(A.el("div", "h2a-ws-path", ws.display_path || ws.name || ws.path || "—"));
        row.appendChild(left);
        var actions = A.el("div", "h2a-session-actions");
        var defaultBtn = A.el("button", "h2a-mini-btn", "设为默认");
        defaultBtn.type = "button";
        defaultBtn.addEventListener("click", function () {
          A.post("/api/workspaces", { action: "set_default", id: ws.id }).then(function () {
            return loadWorkspaces();
          }).then(function () { ok("已设为默认工作区"); }).catch(fail);
        });
        actions.appendChild(defaultBtn);
        if (ws.writable) {
          var removeBtn = A.el("button", "h2a-mini-btn danger", "移除");
          removeBtn.type = "button";
          removeBtn.addEventListener("click", function () {
            if (!window.confirm("仅移除工作区注册项，不删除文件/会话。继续？")) return;
            A.post("/api/workspaces", { action: "remove", id: ws.id }).then(function () {
              return loadWorkspaces();
            }).then(function () { ok("已移除工作区"); }).catch(fail);
          });
          actions.appendChild(removeBtn);
        }
        row.appendChild(actions);
        wsListEl.appendChild(row);
      });
      wsHintEl.textContent = state.settings
        ? "当前角色：" + state.settings.role + "；点击「浏览并添加工作区…」选择目录（system 可浏览/选择整个文件系统；admin 仅项目目录且只能选自有工作区；user/developer 仅虚拟工作区 /）。"
        : "";
    }

    function fillForm() {
      var data = state.settings;
      if (!data) return;
      var llm = data.llm;
      providerEl.value = llm.provider;
      baseEl.value = llm.base_url;
      keyEl.value = "";
      keyEl.placeholder = llm.has_key ? "已配置（" + llm.key_hint + "），留空保持不变" : "填写你的 API Key";
      keyHintEl.textContent = llm.has_key ? "已配置密钥 " + llm.key_hint + "；只写不读" : "尚未配置密钥";
      state.providerDefaults = llm.provider_defaults || {};
      var provider = llm.provider || "deepseek";
      var entries = llm.model_entries || llm.model_directory || [];
      state.models = entries.map(function (entry) { return rowFromEntry(entry, provider); });
      if (llm.model) ensureModelRow(llm.model);
      if (!state.models.length) ensureModelRow(llm.model || "deepseek-flash");
      renderModelDirectory();
      fillModelOptions(state.models, llm.model);
      if (manualEl) manualEl.value = "";
      reasoningEl.value = llm.reasoning;
      if (retryEl) retryEl.value = llm.retry_policy || "normal";
      presetEl.value = data.prefs.default_preset || "standard";
      permissionEl.value = data.prefs.default_permission || "workspace-write";
      rmEl.checked = data.prefs.rm_to_trash !== false;
      fillRuntime();
      if (systemLink) systemLink.hidden = data.role !== "system";
      if (wsManualEl) wsManualEl.hidden = data.role !== "system";
      var profile = data.profile || {};
      var publicView = data.role !== "system" || profile.public === true;
      profileEl.textContent = "登录：" + data.user + "（" + data.role + "） · 模型 " +
        (llm.has_key ? "已配置" : "未配置") + " · DSH profile " + (profile.installed ? "已初始化" : "首次运行时初始化") +
        (!publicView && profile.guard === false ? " · 守卫未安装" : "") +
        (profile.dsh_available === false ? " · 未找到 dsh 可执行文件" : "");
      var tools = profile.tools || {};
      var bc = tools.browser_control || {};
      var dev = tools.h2code_dev || {};
      if (toolsEl) {
        toolsEl.textContent = "Browser Control：" + (bc.available ? "CLI 已安装" : "未检测到 CLI") +
          (bc.skill ? "，skill 已同步" : "，skill 缺失") +
          (publicView ? "" : (" · h2code-dev：" + (dev.available ? "MCP 可用" : "MCP 未安装") + (dev.skill ? "，skill 已同步" : ""))) +
          " · 技能：" + ((tools.skills || []).join("、") || "—");
        var details = tools.skill_details || [];
        if (details.length && toolsEl.parentNode) {
          var old = toolsEl.parentNode.querySelector("[data-h2a-skill-details]");
          if (old) old.remove();
          var detailBox = A.el("div", "h2a-tool-details");
          detailBox.setAttribute("data-h2a-skill-details", "1");
          details.forEach(function (item) {
            var line = A.el("div", "h2a-tool-detail");
            line.appendChild(A.el("strong", "", item.name));
            line.appendChild(A.el("span", "", " — " + (item.description || "（无描述）")));
            detailBox.appendChild(line);
          });
          detailBox.appendChild(A.el("div", "h2a-tool-detail is-muted",
            publicView
              ? "系统共享技能由管理员同步；自定义技能放在工作区 .h2agent/skills/。"
              : "共享技能由仓库 project/h2agent/dsh/skills 同步；新增/修改技能请走仓库变更与核心审批（当前无独立技能管理 UI）。"));
          toolsEl.parentNode.appendChild(detailBox);
        }
      }
    }

    async function loadWorkspaces() {
      var data = await A.get("/api/workspaces");
      state.workspaces = data.workspaces || [];
      state.defaultId = (data.default && data.default.id) || "";
      renderWorkspaces();
    }

    async function load() {
      state.settings = await A.get("/api/settings");
      fillForm();
      await loadWorkspaces();
      var llm = state.settings.llm || {};
      if (llm.has_key) {
        var fetchedAt = Number(llm.models_at) > 0 ? new Date(Number(llm.models_at) * 1000).toLocaleString() : "";
        if (discoverStatusEl) {
          discoverStatusEl.textContent = "模型目录已加载（" + state.models.length + " 个模型）" +
            (fetchedAt ? "；上次获取：" + fetchedAt : "") +
            "；点击“获取可用模型”请求 /models 并合并（保留已有编辑）";
        }
      } else {
        await discover(true).catch(function () {});
      }
    }

    function draftLLM() {
      var provider = currentProvider();
      var payload = { provider: provider, base_url: baseEl.value.trim(), model: selectedModelId() };
      if (keyEl.value.trim()) payload.api_key = keyEl.value.trim();
      return payload;
    }

    function applyDiscovery(discovery) {
      var discEntries = discovery ? (discovery.model_entries || discovery.model_directory) : null;
      if (!discovery || discovery.source !== "api" || !Array.isArray(discEntries)) return;
      var provider = discovery.provider || currentProvider();
      var selected = selectedModelId();
      state.models = discEntries.map(function (entry) { return rowFromEntry(entry, provider); });
      if (selected) ensureModelRow(selected);
      renderModelDirectory();
      fillModelOptions(state.models, selected);
    }

    function discover(silent) {
      var btn = document.querySelector("[data-h2a-discover]");
      var oldLabel = btn ? btn.textContent : "";
      if (btn && !silent) { btn.disabled = true; btn.textContent = "获取中…"; }
      if (discoverStatusEl && !silent) discoverStatusEl.textContent = "正在请求 /models…";
      return A.post("/api/settings", { action: "discover", refresh: true, draft: draftLLM() }).then(function (data) {
        var discovery = data.discovery || {};
        if (!silent) applyDiscovery(discovery);
        var count = (discovery.model_entries || discovery.model_directory || []).length;
        var extra = discovery.error ? "；" + discovery.error
          : (discovery.source === "api" ? "；已获取 " + count + " 个模型" : "");
        if (discoverStatusEl) discoverStatusEl.textContent = "来源：" + (discovery.source || "—") + extra;
        if (discovery.error && String(discovery.error).indexOf("未配置 API Key") >= 0) {
          // Normal "not configured yet" state: show a neutral hint, not a red error banner.
          if (errorEl) A.hideError(errorEl);
          if (!silent && A.toast) A.toast("未配置 API Key：可先手动输入模型名，或保存 Key 后再获取模型列表", "info");
        } else if (discovery.error) {
          fail(new Error(discovery.error));
          if (!silent && A.toast) A.toast(discovery.error, "error");
        } else {
          if (discovery.source === "api") {
            ok("已获取 " + count + " 个模型（" + (discovery.source || "api") + "）；模型目录已合并，保存后生效");
            if (!silent && A.toast) A.toast("已获取 " + count + " 个模型", "success");
          }
        }
        return data;
      }).catch(function (error) {
        if (error && String(error.message || "").indexOf("未配置 API Key") >= 0) {
          if (errorEl) A.hideError(errorEl);
          if (discoverStatusEl) discoverStatusEl.textContent = error.message;
          if (!silent && A.toast) A.toast("未配置 API Key：可先手动输入模型名，或保存 Key 后再获取模型列表", "info");
        } else {
          fail(error);
          if (!silent && A.toast && error && error.message) A.toast(error.message, "error");
        }
        throw error;
      }).finally(function () {
        if (btn && !silent) { btn.disabled = false; btn.textContent = oldLabel || "获取可用模型"; }
      });
    }

    async function saveLLM() {
      var provider = currentProvider();
      var manual = manualEl ? manualEl.value.trim() : "";
      var selected = manual || (modelEl ? modelEl.value : "") || "deepseek-flash";
      if (ensureModelRow(selected)) renderModelDirectory();
      var models = collectModels();
      if (!models.some(function (entry) { return entry.id === selected; })) {
        throw new Error("默认模型 " + selected + " 不在模型目录中；请先添加该模型或改选目录中的模型");
      }
      var payload = {
        action: "save_llm",
        provider: provider,
        base_url: baseEl.value.trim(),
        model: selected,
        reasoning: reasoningEl.value,
        retry_policy: retryEl ? retryEl.value : "normal",
        models: models
      };
      if (keyEl.value.trim()) payload.api_key = keyEl.value.trim();
      var data = await A.post("/api/settings", payload);
      state.settings.llm = data.llm;
      fillForm();
      var display = displayNameFor(data.llm.model);
      ok("模型配置已保存；新会话默认使用 " + display + "（" + data.llm.model + "） / 推理 " + data.llm.reasoning +
        "；模型目录 " + (data.llm.model_entries || data.llm.model_directory || []).length + " 个");
    }

    async function savePrefs() {
      var data = await A.post("/api/settings", {
        action: "prefs",
        default_preset: presetEl.value,
        default_permission: permissionEl.value,
        rm_to_trash: rmEl.checked
      });
      state.settings.prefs = data.prefs;
      ok("默认偏好已保存");
    }

    async function saveRuntime() {
      var btn = document.querySelector("[data-h2a-save-runtime]");
      if (btn) btn.disabled = true;
      try {
        var data = await A.post("/api/settings", { action: "prefs", runtime: collectRuntime() });
        state.settings.runtime = data.runtime || {};
        if (data.prefs) state.settings.prefs = data.prefs;
        fillRuntime();
        ok("运行时配置已保存；下次新会话/新运行生效");
        if (A.toast) A.toast("运行时配置已保存", "success");
      } finally {
        if (btn) btn.disabled = false;
      }
    }

    async function clearKey() {
      if (!window.confirm("清除当前用户的模型 API Key？")) return;
      var data = await A.post("/api/settings", { action: "save_llm", clear_key: true });
      state.settings.llm = data.llm;
      fillForm();
      ok("已清除 API Key");
    }

    async function addWorkspace() {
      var raw = wsPathEl.value.trim();
      if (!raw) throw new Error("请输入工作区目录路径");
      await A.post("/api/workspaces", { action: "add", path: raw });
      wsPathEl.value = "";
      await loadWorkspaces();
      ok("已添加工作区");
    }

    var discoverBtn = document.querySelector("[data-h2a-discover]");
    var saveBtn = document.querySelector("[data-h2a-save-llm]");
    var prefsBtn = document.querySelector("[data-h2a-save-prefs]");
    var runtimeBtn = document.querySelector("[data-h2a-save-runtime]");
    var wsManualBtn = document.querySelector("[data-h2a-ws-add-manual]");
    var clearBtn = document.querySelector("[data-h2a-clear-key]");
    if (discoverBtn) discoverBtn.addEventListener("click", function () { discover().catch(function () {}); });
    if (saveBtn) saveBtn.addEventListener("click", function () { saveLLM().catch(fail); });
    if (prefsBtn) prefsBtn.addEventListener("click", function () { savePrefs().catch(fail); });
    if (runtimeBtn) runtimeBtn.addEventListener("click", function () { saveRuntime().catch(fail); });
    if (wsManualBtn) wsManualBtn.addEventListener("click", function () { addWorkspace().catch(fail); });
    document.addEventListener("h2a:workspace-added", function () {
      loadWorkspaces().then(function () { ok("已添加工作区"); }).catch(fail);
    });
    if (clearBtn) clearBtn.addEventListener("click", function () { clearKey().catch(fail); });
    if (providerEl) providerEl.addEventListener("change", switchProvider);
    if (modelsResetBtn) modelsResetBtn.addEventListener("click", resetModels);
    if (modelAddBtn) {
      modelAddBtn.addEventListener("click", function () {
        state.models.push(blankRow());
        renderModelDirectory();
        var rows = modelDirEl ? modelDirEl.querySelectorAll("[data-h2a-model-id]") : [];
        var last = rows[rows.length - 1];
        if (last && last.focus) last.focus();
      });
    }
    if (modelEl) {
      modelEl.addEventListener("change", function () {
        if (manualEl) manualEl.value = "";
        refreshModelOptions(modelEl.value);
      });
    }
    if (manualEl) {
      manualEl.addEventListener("change", adoptManualModel);
      manualEl.addEventListener("blur", adoptManualModel);
    }

    load().then(function () {
      if (providerEl.value === "openai" && !baseEl.value) {
        baseEl.focus();
      }
    }).catch(fail);
  });
})();
