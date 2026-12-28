/* h2agent CodeMirror 5 + Monokai helper (namespaced; does not load sys assets). */
(function () {
  "use strict";

  var MODE_BY_LANGUAGE = {
    python: "python",
    javascript: "javascript",
    json: "json",
    css: "css",
    htmlmixed: "htmlmixed",
    xml: "xml",
    markdown: "markdown",
    yaml: "yaml",
    shell: "shell",
    text: null
  };

  function modeFor(language) {
    if (Object.prototype.hasOwnProperty.call(MODE_BY_LANGUAGE, language)) {
      return MODE_BY_LANGUAGE[language];
    }
    return null;
  }

  function create(textarea, options) {
    if (!window.CodeMirror || !textarea) return null;
    var opts = options || {};
    var onSave = typeof opts.onSave === "function" ? opts.onSave : null;
    var extraKeys = {};
    if (onSave) {
      extraKeys["Ctrl-S"] = function (cm) { onSave(cm.getValue()); };
      extraKeys["Cmd-S"] = function (cm) { onSave(cm.getValue()); };
    }
    var cm = window.CodeMirror.fromTextArea(textarea, {
      mode: modeFor(opts.language || "text"),
      theme: "monokai",
      lineNumbers: true,
      lineWrapping: false,
      indentUnit: 4,
      tabSize: 4,
      indentWithTabs: false,
      matchBrackets: true,
      autoCloseBrackets: true,
      styleActiveLine: true,
      readOnly: opts.readOnly ? "nocursor" : false,
      extraKeys: extraKeys,
      viewportMargin: 40
    });
    if (typeof opts.value === "string") {
      cm.setValue(opts.value);
      cm.clearHistory();
      cm.markClean();
    }
    return {
      cm: cm,
      getValue: function () { return cm.getValue(); },
      setValue: function (value, language) {
        if (language !== undefined) cm.setOption("mode", modeFor(language));
        cm.setValue(value || "");
        cm.clearHistory();
        cm.markClean();
        cm.refresh();
      },
      setLanguage: function (language) { cm.setOption("mode", modeFor(language)); },
      setReadOnly: function (readOnly) { cm.setOption("readOnly", readOnly ? "nocursor" : false); },
      markClean: function () { cm.clearHistory(); cm.markClean(); },
      isDirty: function () { return !cm.isClean(); },
      refresh: function () { cm.refresh(); },
      focus: function () { cm.focus(); }
    };
  }

  window.H2AEditor = { create: create, modeFor: modeFor };
})();
