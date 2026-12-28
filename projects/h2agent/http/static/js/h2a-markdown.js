/* h2agent safe markdown renderer: DOM-only (no innerHTML), code highlight, copy buttons, tables, lists. */
(function () {
  "use strict";
  var BT = String.fromCharCode(96);
  var FENCE = BT + BT + BT;
  var TILDE_FENCE = "~~~";

  var KEYWORDS = {
    js: "const let var function return if else for while do switch case break continue new class extends import export from default async await try catch finally throw typeof instanceof in of this null undefined true false yield static get set delete void",
    ts: "const let var function return if else for while do switch case break continue new class extends import export from default async await try catch finally throw typeof instanceof in of this null undefined true false interface type enum implements public private protected readonly as",
    json: "true false null",
    py: "def class return if elif else for while in not and or is None True False import from as with try except finally raise pass break continue lambda yield async await global nonlocal assert del",
    python: "def class return if elif else for while in not and or is None True False import from as with try except finally raise pass break continue lambda yield async await global nonlocal assert del",
    bash: "if then else elif fi for in do done case esac function while until export local readonly return exit echo cd source set unset",
    sh: "if then else elif fi for in do done case esac function while until export local readonly return exit echo cd source set unset",
    sql: "select from where insert into values update set delete create table alter drop index join left right inner outer on group by order limit offset as and or not null distinct",
    css: "important media keyframes root import supports",
    html: "",
  };

  function appendText(node, text) { if (text) node.appendChild(document.createTextNode(text)); }

  function keywordPattern(lang) {
    var words = KEYWORDS[lang];
    if (!words) return "";
    return words.split(" ").join("|");
  }

  var BT_CH = String.fromCharCode(96);
  var BS_CH = String.fromCharCode(92);
  var NL_CH = String.fromCharCode(10);
  var LANG_ALIASES = {
    typescript: "ts", tsx: "ts", javascript: "js", jsx: "js", mjs: "js", cjs: "js", node: "js",
    python: "py", py3: "py", shell: "bash", sh: "bash", zsh: "bash", console: "bash",
    jsonc: "json", json5: "json", htm: "html", svg: "xml", md: "markdown", yml: "yaml",
    golang: "go", rs: "rust", kt: "kotlin", h: "c", hpp: "cpp", "c++": "cpp", cs: "csharp",
    rb: "ruby", ps1: "powershell", ps: "powershell", patch: "diff", dockerfile: "docker"
  };

  function wordSet(text) {
    var out = {};
    String(text || "").split(" ").forEach(function (w) { if (w) out[w] = 1; });
    return out;
  }

  var CONSTS_JS = wordSet("true false null undefined NaN Infinity");
  var BUILTINS_JS = wordSet("console window document process Promise Array Object String Number Boolean Map Set WeakMap WeakSet Date JSON Math RegExp Error Symbol BigInt setTimeout setInterval clearTimeout clearInterval fetch require module exports globalThis");
  var TYPES_TS = wordSet("string number boolean any unknown never void object symbol bigint");
  var SPEC_COMMON = {
    kw: wordSet("if else for while do switch case default break continue return function class extends new this super import export from as async await try catch finally throw typeof instanceof in of void delete yield static get set"),
    constants: CONSTS_JS, builtins: BUILTINS_JS, lineComment: "//", blockComment: true
  };
  var SPECS = {
    js: {
      kw: wordSet("const let var function return if else for while do switch case default break continue new class extends import export from as async await try catch finally throw typeof instanceof in of void delete yield static get set"),
      constants: CONSTS_JS, builtins: BUILTINS_JS, lineComment: "//", blockComment: true
    },
    ts: {
      kw: wordSet("const let var function return if else for while do switch case default break continue new class extends import export from as async try catch finally throw typeof instanceof in of void delete yield static get set interface type enum implements public private protected readonly abstract declare namespace module keyof infer is asserts satisfies override"),
      constants: CONSTS_JS, builtins: BUILTINS_JS, types: TYPES_TS, lineComment: "//", blockComment: true
    },
    py: {
      kw: wordSet("def class return if elif else for while in not and or is None True False import from as with try except finally raise pass break continue lambda yield async await global nonlocal assert del match case"),
      constants: wordSet("True False None"),
      builtins: wordSet("print len range str int float list dict set tuple bool open self cls super enumerate zip map filter sorted sum min max any all isinstance type object Exception ValueError TypeError KeyError FileNotFoundError"),
      lineComment: "#", blockComment: false
    },
    bash: {
      kw: wordSet("if then else elif fi for in do done case esac function while until export local readonly return exit echo cd source set unset test alias unalias trap shift"),
      constants: wordSet("true false"),
      builtins: wordSet("ls cat grep sed awk find xargs curl wget git npm pnpm node python python3 pip uv ffmpeg mkdir rm cp mv touch chmod chown tar zip unzip head tail sort uniq wc cut tr sleep kill pkill ps jq printf read eval exec"),
      lineComment: "#", blockComment: false
    },
    go: {
      kw: wordSet("package import func var const type struct interface map chan go defer return if else for range switch case default break continue select goto"),
      constants: wordSet("true false nil iota"),
      builtins: wordSet("make new len cap append copy delete panic recover print println error string int int64 float64 bool byte rune"),
      lineComment: "//", blockComment: true
    },
    rust: {
      kw: wordSet("fn let mut pub use mod struct enum trait impl match if else for while loop return break continue const static unsafe async await move ref where crate self super as dyn type in"),
      constants: wordSet("true false None Some Ok Err"),
      builtins: wordSet("println print format vec String Vec Option Result Box Rc Arc"),
      lineComment: "//", blockComment: true
    },
    java: {
      kw: wordSet("public private protected class interface extends implements static final abstract synchronized volatile transient native return if else for while do switch case default break continue new this super throw throws try catch finally import package void int long double float boolean char byte short"),
      constants: wordSet("true false null"),
      builtins: wordSet("String System Integer Long Double Boolean Object List Map Set ArrayList HashMap"),
      lineComment: "//", blockComment: true
    },
    c: {
      kw: wordSet("int char float double void long short unsigned signed struct union enum typedef static const extern volatile register auto if else for while do switch case default break continue return sizeof goto"),
      constants: wordSet("true false NULL"),
      builtins: wordSet("printf scanf malloc free memcpy memset strlen size_t FILE"),
      lineComment: "//", blockComment: true
    },
    cpp: {
      kw: wordSet("int char float double void long short unsigned signed struct union enum typedef static const extern volatile register auto if else for while do switch case default break continue return sizeof goto class public private protected virtual namespace template typename using new delete try catch throw bool true false nullptr constexpr explicit mutable override final friend operator this"),
      constants: wordSet("true false nullptr NULL"),
      builtins: wordSet("std string vector map set cout cin endl printf size_t"),
      lineComment: "//", blockComment: true
    },
    csharp: {
      kw: wordSet("using namespace class struct interface public private protected internal static readonly const void int string bool var new return if else for foreach while do switch case default break continue try catch finally throw async await override virtual abstract sealed record in out ref params this base"),
      constants: wordSet("true false null"),
      builtins: wordSet("Console Math String List Dictionary Task DateTime Guid"),
      lineComment: "//", blockComment: true
    },
    php: {
      kw: wordSet("function class public private protected static return if else elseif for foreach while do switch case default break continue new echo print try catch finally throw use namespace extends implements interface const var"),
      constants: wordSet("true false null"),
      builtins: wordSet("array_merge count strlen strpos json_encode json_decode"),
      lineComment: "//", blockComment: true
    },
    ruby: {
      kw: wordSet("def class module end if elsif else unless for while until do return yield new self super begin rescue ensure raise require include extend attr_accessor"),
      constants: wordSet("true false nil"),
      builtins: wordSet("puts print p require_relative"),
      lineComment: "#", blockComment: false
    },
    swift: {
      kw: wordSet("func let var class struct enum protocol extension import return if else guard for while repeat switch case default break continue throw throws try catch async await init deinit self super public private internal fileprivate static final override"),
      constants: wordSet("true false nil"),
      builtins: wordSet("print String Int Double Bool Array Dictionary Set"),
      lineComment: "//", blockComment: true
    },
    kotlin: {
      kw: wordSet("fun val var class object interface enum data sealed return if else when for while do break continue import package try catch finally throw new this super override open private public protected internal companion suspend"),
      constants: wordSet("true false null"),
      builtins: wordSet("println listOf mapOf setOf String Int Long Double Boolean"),
      lineComment: "//", blockComment: true
    },
    sql: {
      kw: wordSet("select from where insert into values update set delete create table alter drop index join left right inner outer on group by order limit offset as and or not null distinct having union all case when then else end"),
      constants: wordSet("true false null"),
      builtins: wordSet("count sum avg min max coalesce cast lower upper now"),
      lineComment: "--", blockComment: true
    },
    css: {
      kw: wordSet("important media keyframes root import supports font-face layer"),
      constants: wordSet("none auto inherit initial unset transparent"),
      builtins: wordSet("var calc rgb rgba hsl hsla url"),
      lineComment: "//", blockComment: true
    },
    json: {
      kw: wordSet(""), constants: wordSet("true false null"), builtins: wordSet(""), lineComment: "", blockComment: false
    },
    yaml: {
      kw: wordSet(""), constants: wordSet("true false null yes no on off"), builtins: wordSet(""), lineComment: "#", blockComment: false
    },
    toml: {
      kw: wordSet(""), constants: wordSet("true false"), builtins: wordSet(""), lineComment: "#", blockComment: false
    },
    ini: {
      kw: wordSet(""), constants: wordSet("true false"), builtins: wordSet(""), lineComment: "#", blockComment: false
    },
    docker: {
      kw: wordSet("FROM RUN CMD COPY ADD ENV ARG WORKDIR EXPOSE ENTRYPOINT VOLUME USER LABEL HEALTHCHECK SHELL ONBUILD STOPSIGNAL"),
      constants: wordSet(""), builtins: wordSet(""), lineComment: "#", blockComment: false
    },
    mermaid: {
      kw: wordSet("graph flowchart mindmap subgraph end TD TB BT LR RL"),
      constants: wordSet(""), builtins: wordSet(""), lineComment: "%%", blockComment: false
    },
    powershell: {
      kw: wordSet("param function if elseif else foreach for while do switch return try catch finally throw begin process end"),
      constants: wordSet("true false null"),
      builtins: wordSet("Write-Host Get-ChildItem Get-Content Set-Content New-Item Remove-Item"),
      lineComment: "#", blockComment: false
    }
  };

  function normalizeLang(raw) {
    var text = String(raw || "").trim().toLowerCase().replace(/[^a-z0-9+#_-]+/g, " ").trim();
    var token = text.split(" ")[0] || "";
    return LANG_ALIASES[token] || token;
  }

  function isSpaceChar(ch) {
    return ch === " " || ch === NL_CH || ch === "\t" || ch === "\r";
  }

  function isDigitChar(ch) {
    var c = ch.charCodeAt(0);
    return c >= 48 && c <= 57;
  }

  function isIdentStart(ch) {
    var c = ch.charCodeAt(0);
    return (c >= 65 && c <= 90) || (c >= 97 && c <= 122) || ch === "_" || ch === "$" || c > 127;
  }

  function isIdentPart(ch) {
    return isIdentStart(ch) || isDigitChar(ch);
  }

  function highlightDiff(code, frag) {
    var lines = code.split(NL_CH);
    lines.forEach(function (line, idx) {
      var cls = "";
      if (line.indexOf("+++") === 0 || line.indexOf("---") === 0 || line.indexOf("@@") === 0) cls = "tok-meta";
      else if (line.charAt(0) === "+") cls = "tok-insert";
      else if (line.charAt(0) === "-") cls = "tok-delete";
      if (cls) {
        var span = document.createElement("span");
        span.className = cls;
        span.textContent = line;
        frag.appendChild(span);
      } else {
        appendText(frag, line);
      }
      if (idx < lines.length - 1) appendText(frag, NL_CH);
    });
  }

  function highlightMarkdown(code, frag) {
    var F = BT_CH + BT_CH + BT_CH;
    var lines = code.split(NL_CH);
    lines.forEach(function (line, idx) {
      var trimmed = line.trim();
      var cls = "";
      if (trimmed.indexOf("#") === 0) cls = "tok-kw";
      else if (trimmed.indexOf(F) === 0) cls = "tok-str";
      else if (trimmed.indexOf("- ") === 0 || trimmed.indexOf("* ") === 0 || trimmed.indexOf("> ") === 0) cls = "tok-punct";
      if (cls) {
        var span = document.createElement("span");
        span.className = cls;
        span.textContent = line;
        frag.appendChild(span);
      } else {
        appendText(frag, line);
      }
      if (idx < lines.length - 1) appendText(frag, NL_CH);
    });
  }

  function highlightMarkup(code, frag) {
    var i = 0;
    var n = code.length;
    function add(cls, text) {
      if (!text) return;
      if (cls) {
        var span = document.createElement("span");
        span.className = cls;
        span.textContent = text;
        frag.appendChild(span);
      } else {
        appendText(frag, text);
      }
    }
    while (i < n) {
      var lt = code.indexOf("<", i);
      if (lt < 0) { add("", code.slice(i)); break; }
      if (lt > i) add("", code.slice(i, lt));
      if (code.slice(lt, lt + 4) === "<!--") {
        var ce = code.indexOf("-->", lt + 4);
        ce = ce < 0 ? n : ce + 3;
        add("tok-com", code.slice(lt, ce));
        i = ce;
        continue;
      }
      var j = lt + 1;
      var closing = false;
      if (code.charAt(j) === "/") { closing = true; j += 1; }
      var ts = j;
      while (j < n && (isIdentPart(code.charAt(j)) || code.charAt(j) === ":" || code.charAt(j) === "-")) j += 1;
      if (j === ts) { add("", "<"); i = lt + 1; continue; }
      add("tok-punct", "<" + (closing ? "/" : ""));
      add("tok-tag", code.slice(ts, j));
      while (j < n) {
        var c = code.charAt(j);
        if (c === ">") { add("tok-punct", ">"); j += 1; break; }
        if (c === "/" && code.charAt(j + 1) === ">") { add("tok-punct", "/>"); j += 2; break; }
        if (c === '"' || c === "'") {
          var q = c;
          var k = j + 1;
          while (k < n) {
            var cc = code.charAt(k);
            if (cc === BS_CH) { k += 2; continue; }
            if (cc === q) { k += 1; break; }
            k += 1;
          }
          add("tok-str", code.slice(j, k));
          j = k;
          continue;
        }
        if (isSpaceChar(c) || c === "=") { add("", c); j += 1; continue; }
        var as = j;
        while (j < n && !isSpaceChar(code.charAt(j)) && code.charAt(j) !== "=" && code.charAt(j) !== ">" && code.charAt(j) !== "/") j += 1;
        if (j > as) add("tok-attr", code.slice(as, j));
        else { add("", c); j += 1; }
      }
      i = j;
    }
  }

  function highlight(code, langRaw) {
    var lang = normalizeLang(langRaw);
    var frag = document.createDocumentFragment();
    var text = String(code || "");
    if (lang === "diff") { highlightDiff(text, frag); return frag; }
    if (lang === "markdown") { highlightMarkdown(text, frag); return frag; }
    if (lang === "html" || lang === "xml") { highlightMarkup(text, frag); return frag; }
    if (lang === "text" || lang === "txt" || lang === "plain" || lang === "out") { appendText(frag, text); return frag; }
    var spec = SPECS[lang] || SPEC_COMMON;
    var kw = spec.kw || {};
    var constants = spec.constants || CONSTS_JS;
    var builtins = spec.builtins || {};
    var types = spec.types || {};
    var lineComment = spec.lineComment === undefined ? "//" : spec.lineComment;
    var blockComment = spec.blockComment === true;
    var buf = "";
    function flush() {
      if (buf) { appendText(frag, buf); buf = ""; }
    }
    function tok(cls, value) {
      flush();
      if (!value) return;
      var span = document.createElement("span");
      span.className = cls;
      span.textContent = value;
      frag.appendChild(span);
    }
    var i = 0;
    var n = text.length;
    while (i < n) {
      var ch = text.charAt(i);
      var next = text.charAt(i + 1);
      if (isSpaceChar(ch)) { buf += ch; i += 1; continue; }
      if (lineComment === "//" && ch === "/" && next === "/") {
        var eol = text.indexOf(NL_CH, i);
        eol = eol < 0 ? n : eol;
        tok("tok-com", text.slice(i, eol));
        i = eol;
        continue;
      }
      if (lineComment === "#" && ch === "#") {
        var eol2 = text.indexOf(NL_CH, i);
        eol2 = eol2 < 0 ? n : eol2;
        tok("tok-com", text.slice(i, eol2));
        i = eol2;
        continue;
      }
      if (lineComment === "--" && ch === "-" && next === "-") {
        var eol3 = text.indexOf(NL_CH, i);
        eol3 = eol3 < 0 ? n : eol3;
        tok("tok-com", text.slice(i, eol3));
        i = eol3;
        continue;
      }
      if (lineComment === "%%" && ch === "%" && next === "%") {
        var eol4 = text.indexOf(NL_CH, i);
        eol4 = eol4 < 0 ? n : eol4;
        tok("tok-com", text.slice(i, eol4));
        i = eol4;
        continue;
      }
      if (blockComment && ch === "/" && next === "*") {
        var be = text.indexOf("*/", i + 2);
        be = be < 0 ? n : be + 2;
        tok("tok-com", text.slice(i, be));
        i = be;
        continue;
      }
      if (ch === '"' || ch === "'" || ((lang === "js" || lang === "ts" || lang === "bash" || lang === "mermaid" || lang === "docker") && ch === BT_CH)) {
        var quote = ch;
        if (lang === "py" && text.slice(i, i + 3) === quote + quote + quote) {
          var tripleEnd = text.indexOf(quote + quote + quote, i + 3);
          tripleEnd = tripleEnd < 0 ? n : tripleEnd + 3;
          tok("tok-str", text.slice(i, tripleEnd));
          i = tripleEnd;
          continue;
        }
        var j = i + 1;
        while (j < n) {
          var sc = text.charAt(j);
          if (sc === BS_CH) { j += 2; continue; }
          if (sc === quote) { j += 1; break; }
          if ((quote === '"' || quote === "'") && sc === NL_CH && lang !== "py" && lang !== "mermaid") break;
          j += 1;
        }
        var after = j;
        while (after < n && isSpaceChar(text.charAt(after))) after += 1;
        var strCls = "tok-str";
        if ((lang === "json" || lang === "yaml" || lang === "toml" || lang === "ini") && text.charAt(after) === ":") strCls = "tok-prop";
        tok(strCls, text.slice(i, j));
        i = j;
        continue;
      }
      if ((lang === "bash" || lang === "powershell" || lang === "mermaid") && ch === "$") {
        var vj = i + 1;
        if (text.charAt(vj) === "{") {
          var ve = text.indexOf("}", vj);
          vj = ve < 0 ? n : ve + 1;
        } else {
          while (vj < n && isIdentPart(text.charAt(vj))) vj += 1;
        }
        if (vj > i + 1) { tok("tok-var", text.slice(i, vj)); i = vj; continue; }
      }
      if (isDigitChar(ch) || (ch === "." && isDigitChar(next))) {
        var nj = i;
        if (ch === "0" && (next === "x" || next === "X")) {
          nj += 2;
          while (nj < n && /[0-9a-fA-F_]/.test(text.charAt(nj))) nj += 1;
        } else if (ch === "0" && (next === "b" || next === "B" || next === "o" || next === "O")) {
          nj += 2;
          while (nj < n && /[0-9_]/.test(text.charAt(nj))) nj += 1;
        } else {
          while (nj < n && (isDigitChar(text.charAt(nj)) || text.charAt(nj) === "_")) nj += 1;
          if (text.charAt(nj) === "." && isDigitChar(text.charAt(nj + 1))) {
            nj += 1;
            while (nj < n && (isDigitChar(text.charAt(nj)) || text.charAt(nj) === "_")) nj += 1;
          }
          if ((text.charAt(nj) === "e" || text.charAt(nj) === "E") && (isDigitChar(text.charAt(nj + 1)) || text.charAt(nj + 1) === "+" || text.charAt(nj + 1) === "-")) {
            nj += 2;
            while (nj < n && isDigitChar(text.charAt(nj))) nj += 1;
          }
        }
        if (text.charAt(nj) === "n") nj += 1;
        tok("tok-num", text.slice(i, nj));
        i = nj;
        continue;
      }
      if (ch === "@" && isIdentStart(next)) {
        var aj = i + 1;
        while (aj < n && (isIdentPart(text.charAt(aj)) || text.charAt(aj) === "." || text.charAt(aj) === "-")) aj += 1;
        tok(lang === "css" ? "tok-kw" : "tok-fn", text.slice(i, aj));
        i = aj;
        continue;
      }
      if (isIdentStart(ch)) {
        var wj = i + 1;
        while (wj < n && isIdentPart(text.charAt(wj))) wj += 1;
        var word = text.slice(i, wj);
        var prev = i > 0 ? text.charAt(i - 1) : "";
        var afterIdx = wj;
        while (afterIdx < n && isSpaceChar(text.charAt(afterIdx))) afterIdx += 1;
        var afterCh = text.charAt(afterIdx);
        var beforeIdx = i - 1;
        while (beforeIdx >= 0 && isSpaceChar(text.charAt(beforeIdx))) beforeIdx -= 1;
        var beforeCh = beforeIdx >= 0 ? text.charAt(beforeIdx) : "";
        var cls = "";
        if (constants[word]) cls = "tok-const";
        else if (types[word]) cls = "tok-type";
        else if (kw[word]) cls = "tok-kw";
        else if (builtins[word]) cls = "tok-fn";
        else if (afterCh === "(") cls = "tok-fn";
        else if (prev === ".") cls = "tok-prop";
        else if (afterCh === ":" && (lang === "json" || lang === "yaml" || lang === "toml" || lang === "ini" || beforeCh === "{" || beforeCh === ",")) cls = "tok-prop";
        else if (/^[A-Z][A-Za-z0-9_]*$/.test(word) && word.length > 1 && !/^[A-Z0-9_]+$/.test(word)) cls = "tok-type";
        if (cls) tok(cls, word); else buf += word;
        i = wj;
        continue;
      }
      var punct = "{}[]();,.:";
      if (punct.indexOf(ch) >= 0) { tok("tok-punct", ch); i += 1; continue; }
      var ops = ["===", "!==", ">>>", "=>", "==", "!=", "<=", ">=", "&&", "||", "??", "::", "->", "-->", "+=", "-=", "*=", "/=", "**", "++", "--"];
      var opHit = "";
      for (var oi = 0; oi < ops.length; oi++) {
        if (text.substr(i, ops[oi].length) === ops[oi]) { opHit = ops[oi]; break; }
      }
      if (opHit) { tok("tok-op", opHit); i += opHit.length; continue; }
      if ("+-*/%=<>!&|^~?".indexOf(ch) >= 0) { tok("tok-op", ch); i += 1; continue; }
      buf += ch;
      i += 1;
    }
    flush();
    return frag;
  }

  function codeBlock(lang, code) {
    var wrap = document.createElement("div");
    wrap.className = "code-block";
    var head = document.createElement("div");
    head.className = "code-head";
    var label = document.createElement("span");
    label.className = "code-lang";
    label.textContent = lang || "text";
    head.appendChild(label);
    var copy = document.createElement("button");
    copy.type = "button";
    copy.className = "code-copy";
    copy.setAttribute("data-copy-code", "1");
    copy.textContent = "复制";
    copy.addEventListener("click", function () {
      if (window.H2A && window.H2A.copy) {
        window.H2A.copy(code).then(function () {
          if (window.H2A.toast) window.H2A.toast("代码已复制", "success");
          copy.textContent = "已复制";
          window.setTimeout(function () { copy.textContent = "复制"; }, 1200);
        });
      }
    });
    head.appendChild(copy);
    var pre = document.createElement("pre");
    var codeEl = document.createElement("code");
    codeEl.appendChild(highlight(code, String(lang || "").trim().toLowerCase()));
    pre.appendChild(codeEl);
    wrap.appendChild(head);
    wrap.appendChild(pre);
    return wrap;
  }

  // 允许 POSIX 绝对路径、Windows 盘符（C:\ / C:/）、UNC（\\server\share）与 file: 链接。
  var LINK_RE = /^https?:\/\/|^mailto:|^file:|^\/|^[A-Za-z]:[\\/]|^\\\\/;
  var LOCAL_FILE_RE = /^(?:\/(?:Users|home|private|tmp|var|Volumes|opt|srv|root|mnt|media|etc|usr|bin|sbin|lib|run|data)\/|[A-Za-z]:[\\/]|\\\\|\/\/[^/])/;

  // 兼容尖括号包裹的链接目标（例如 [文件](</abs/path>)、带空格路径）与可选 title。
  function linkDest(raw) {
    var s = String(raw || "").trim();
    if (s.length >= 2 && s.charAt(0) === "<" && s.charAt(s.length - 1) === ">") {
      return s.slice(1, -1).trim();
    }
    var cut = s.search(/\s/);
    if (cut > 0) s = s.slice(0, cut);
    return s;
  }

  function inline(parent, text) {
    var i = 0;
    var n = text.length;
    var buffer = "";
    function flush() { if (buffer) { appendText(parent, buffer); buffer = ""; } }
    while (i < n) {
      var ch = text.charAt(i);
      if (ch === BT) {
        var end = text.indexOf(BT, i + 1);
        if (end > i) {
          flush();
          var code = document.createElement("code");
          code.textContent = text.slice(i + 1, end);
          parent.appendChild(code);
          i = end + 1;
          continue;
        }
      }
      if (ch === "!" && text.charAt(i + 1) === "[") {
        var iclose = text.indexOf("](", i + 2);
        if (iclose > i + 1) {
          var ipclose = text.indexOf(")", iclose + 2);
          if (ipclose > iclose) {
            var ialt = text.slice(i + 2, iclose);
            var isrc = linkDest(text.slice(iclose + 2, ipclose));
            if (/^(https?:\/\/|\/)/i.test(isrc)) {
              flush();
              var img = document.createElement("img");
              img.className = "md-img";
              img.loading = "lazy";
              img.alt = ialt || "";
              img.src = isrc;
              parent.appendChild(img);
              i = ipclose + 1;
              continue;
            }
          }
        }
      }
      if (ch === "[" ) {
        var close = text.indexOf("](", i + 1);
        if (close > i) {
          var pclose = text.indexOf(")", close + 2);
          if (pclose > close) {
            var label = text.slice(i + 1, close);
            var url = linkDest(text.slice(close + 2, pclose));
            if (LINK_RE.test(url)) {
              flush();
              var a = document.createElement("a");
              a.href = url;
              if (/^https?:/i.test(url)) { a.target = "_blank"; a.rel = "noopener noreferrer"; }
              if (LOCAL_FILE_RE.test(url) || /^file:/i.test(url)) {
                a.setAttribute("data-h2a-local-link", "1");
                a.title = "点击预览文件：" + url;
              }
              inline(a, label);
              parent.appendChild(a);
              i = pclose + 1;
              continue;
            }
          }
        }
      }
      if (text.substr(i, 2) === "**" || text.substr(i, 2) === "__") {
        var mark = text.substr(i, 2);
        var bend = text.indexOf(mark, i + 2);
        var strongOk = bend > i + 2;
        if (strongOk && mark === "__") {
          // 词内双下划线不当作加粗（如 foo__bar__baz / dunder 名称）；词边界才生效。
          var before2 = i > 0 ? text.charAt(i - 1) : "";
          var after2 = text.charAt(i + 2);
          strongOk = !/[A-Za-z0-9]/.test(before2) && !/[A-Za-z0-9]/.test(after2);
        }
        if (strongOk) {
          flush();
          var strong = document.createElement("strong");
          inline(strong, text.slice(i + 2, bend));
          parent.appendChild(strong);
          i = bend + 2;
          continue;
        }
      }
      if (text.substr(i, 2) === "~~") {
        var dend = text.indexOf("~~", i + 2);
        if (dend > i + 2) {
          flush();
          var del = document.createElement("del");
          inline(del, text.slice(i + 2, dend));
          parent.appendChild(del);
          i = dend + 2;
          continue;
        }
      }
      if (ch === "*" || ch === "_") {
        var iend = text.indexOf(ch, i + 1);
        var emOk = iend > i + 1 && text.charAt(i + 1) !== " " && text.charAt(iend - 1) !== " ";
        if (emOk && ch === "_") {
          // 词内单下划线保持字面量（tool 名如 team_task_list / h2code_project_control）；词边界才斜体。
          var before1 = i > 0 ? text.charAt(i - 1) : "";
          var after1 = text.charAt(i + 1);
          var closeAfter = text.charAt(iend + 1);
          emOk = !/[A-Za-z0-9]/.test(before1) && !/[A-Za-z0-9]/.test(after1) && !/[A-Za-z0-9]/.test(closeAfter);
        }
        if (emOk) {
          flush();
          var em = document.createElement("em");
          inline(em, text.slice(i + 1, iend));
          parent.appendChild(em);
          i = iend + 1;
          continue;
        }
      }
      if (ch === "\n") {
        flush();
        parent.appendChild(document.createElement("br"));
        i += 1;
        continue;
      }
      buffer += ch;
      i += 1;
    }
    flush();
  }

  function inlineInto(tag, text) {
    var el = document.createElement(tag);
    inline(el, text);
    return el;
  }

  function isFence(line) {
    var t = line.trim();
    return t.indexOf(FENCE) === 0 || t.indexOf(TILDE_FENCE) === 0;
  }

  function tableSep(line) {
    return /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);
  }

  function splitRow(line) {
    var t = line.trim();
    if (t.charAt(0) === "|") t = t.slice(1);
    if (t.charAt(t.length - 1) === "|") t = t.slice(0, -1);
    return t.split("|").map(function (c) { return c.trim(); });
  }

  function listMatch(line) {
    var m = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(line);
    if (!m) return null;
    return { indent: m[1].replace(/\t/g, "  ").length, ordered: /^\d/.test(m[2]), text: m[3] };
  }

  function startsBlock(lines, i) {
    var line = lines[i];
    if (line.trim() === "") return true;
    if (isFence(line)) return true;
    if (/^\s{0,3}#{1,6}\s+/.test(line)) return true;
    if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(line)) return true;
    if (/^\s{0,3}>/.test(line)) return true;
    if (listMatch(line)) return true;
    if (line.indexOf("|") >= 0 && i + 1 < lines.length && tableSep(lines[i + 1])) return true;
    if (/^\s*<svg[\s>]/i.test(line)) return true;
    if (rawTreeStart(lines, i)) return true;
    return false;
  }

  // ===== 0.7.0 自动图形：SVG / 树形图（ASCII 树、Mermaid mindmap）/ Mermaid 流程图 =====
  var MD_NS = "http://www.w3.org/2000/svg";
  var mdDiagramSeq = 0;

  function mdEl(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = String(text);
    return node;
  }

  function wireCopyButton(btn, source, idleLabel) {
    btn.addEventListener("click", function () {
      if (!(window.H2A && window.H2A.copy)) return;
      window.H2A.copy(source).then(function () {
        if (window.H2A.toast) window.H2A.toast("代码已复制", "success");
        btn.textContent = "已复制";
        window.setTimeout(function () { btn.textContent = idleLabel; }, 1200);
      });
    });
  }

  function diagramBlock(kind, kindLabel, source, viewNode, codeLang) {
    var wrap = mdEl("div", "md-diagram");
    wrap.setAttribute("data-md-diagram", kind);
    var bar = mdEl("div", "md-diagram-bar");
    var label = mdEl("span", "md-diagram-kind");
    label.appendChild(mdEl("span", "md-diagram-dot"));
    label.appendChild(document.createTextNode(kindLabel + (codeLang ? " · " + codeLang : "")));
    bar.appendChild(label);
    var tools = mdEl("span", "md-diagram-tools");
    var copy = mdEl("button", "code-copy md-diagram-btn", "复制代码");
    copy.type = "button";
    copy.setAttribute("data-copy-code", "1");
    copy.setAttribute("data-copy-diagram", kind);
    wireCopyButton(copy, source, "复制代码");
    tools.appendChild(copy);
    var toggle = mdEl("button", "code-copy md-diagram-btn", "查看代码");
    toggle.type = "button";
    toggle.setAttribute("data-diagram-code-toggle", kind);
    var codePre = mdEl("pre", "md-diagram-code");
    codePre.hidden = true;
    var codeEl = mdEl("code");
    if (codeLang) codeEl.appendChild(highlight(source, codeLang === "svg" ? "xml" : codeLang));
    else codeEl.textContent = source;
    codePre.appendChild(codeEl);
    toggle.addEventListener("click", function () {
      codePre.hidden = !codePre.hidden;
      toggle.textContent = codePre.hidden ? "查看代码" : "收起代码";
    });
    tools.appendChild(toggle);
    bar.appendChild(tools);
    wrap.appendChild(bar);
    var view = mdEl("div", "md-diagram-view");
    view.setAttribute("data-diagram-view", kind);
    view.appendChild(viewNode);
    wrap.appendChild(view);
    wrap.appendChild(codePre);
    return wrap;
  }

  function svgForSource(source) {
    var text = String(source || "").trim();
    if (!/^<svg[\s>]/i.test(text) || text.length > 700000) return null;
    if (text.toLowerCase().indexOf("</svg>") < 0) return null;
    var img = mdEl("img", "md-svg-img md-img");
    img.alt = "SVG 图形";
    img.loading = "lazy";
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(text);
    img.addEventListener("error", function () {
      var note = mdEl("div", "md-diagram-fallback", "SVG 无法渲染，已保留源码（可点「查看代码」或复制代码）");
      if (img.parentNode) img.parentNode.replaceChild(note, img);
    });
    return img;
  }

  function svgDiagram(source) {
    var img = svgForSource(source);
    if (!img) return null;
    return diagramBlock("svg", "SVG 图形", String(source || "").trim(), img, "svg");
  }

  var TREE_CONNECTORS = ["├── ", "└── ", "├──", "└──", "├─ ", "└─ ", "├─", "└─", "|-- ", BT + "-- ", "|--", BT + "--", "+-- ", "+--"];

  function hasTreeGlyph(line) {
    return /[├└│┬┴┼]/.test(line) || line.indexOf("|--") >= 0 || line.indexOf(BT + "--") >= 0 || line.indexOf("+--") >= 0;
  }

  function treeConnectorAt(line) {
    var raw = String(line || "");
    for (var k = 0; k < TREE_CONNECTORS.length; k++) {
      var conn = TREE_CONNECTORS[k];
      var pos = raw.indexOf(conn);
      if (pos < 0) continue;
      var prefix = raw.slice(0, pos);
      if (/^[ │|]*$/.test(prefix)) return { pos: pos, conn: conn };
    }
    return null;
  }

  function parseAsciiTree(source, allowIndent) {
    var lines = String(source || "").replace(/\r\n/g, "\n").split("\n");
    var roots = [];
    var stack = [];
    lines.forEach(function (raw) {
      if (!raw.trim()) return;
      var line = raw.replace(/\t/g, "    ");
      var conn = treeConnectorAt(line);
      var depth = 0;
      var label = "";
      if (conn) {
        var prefix = line.slice(0, conn.pos).replace(/\|/g, " ");
        depth = 1 + Math.floor(prefix.length / 4);
        label = line.slice(conn.pos + conn.conn.length).trim();
      } else if (allowIndent) {
        var lead = line.length - line.replace(/^ +/, "").length;
        depth = Math.floor(lead / 2);
        label = line.trim();
      } else {
        depth = 0;
        label = line.trim();
      }
      if (!label) return;
      var node = { label: label, children: [] };
      while (stack.length && stack[stack.length - 1].depth >= depth) stack.pop();
      if (stack.length) stack[stack.length - 1].node.children.push(node);
      else roots.push(node);
      stack.push({ depth: depth, node: node });
    });
    return roots;
  }

  function looksLikeAsciiTree(source) {
    var lines = String(source || "").split("\n").filter(function (l) { return !!l.trim(); });
    if (lines.length < 2) return false;
    var conn = 0;
    lines.forEach(function (l) { if (treeConnectorAt(l)) conn += 1; });
    return conn >= 2;
  }

  function addTreeNode(parent, node) {
    var li = mdEl("li");
    var span = mdEl("span", "md-tree-node");
    inline(span, node.label || "");
    li.appendChild(span);
    if (node.children && node.children.length) {
      var sub = mdEl("ul");
      node.children.forEach(function (child) { addTreeNode(sub, child); });
      li.appendChild(sub);
    }
    parent.appendChild(li);
  }

  function treeDom(roots) {
    if (!roots || !roots.length) return null;
    var top = mdEl("ul", "md-tree");
    roots.forEach(function (root) { addTreeNode(top, root); });
    return top;
  }

  function asciiTreeDiagram(source, allowIndent) {
    if (!looksLikeAsciiTree(source) && !allowIndent) return null;
    var roots = parseAsciiTree(source, allowIndent);
    if (!roots.length) return null;
    var dom = treeDom(roots);
    if (!dom) return null;
    return diagramBlock("tree", "树形图", String(source || "").trim(), dom, "");
  }

  function cleanMermaidLabel(value) {
    var s = String(value || "").trim();
    for (var k = 0; k < 4; k++) {
      if (/^\(\(([\s\S]*)\)\)$/.test(s)) s = s.slice(2, -2);
      else if (/^\[\[([\s\S]*)\]\]$/.test(s)) s = s.slice(2, -2);
      else if (/^\[\(([\s\S]*)\)\]$/.test(s)) s = s.slice(2, -2);
      else if (/^\[([\s\S]*)\]$/.test(s)) s = s.slice(1, -1);
      else if (/^\(([\s\S]*)\)$/.test(s)) s = s.slice(1, -1);
      else if (/^\{([\s\S]*)\}$/.test(s)) s = s.slice(1, -1);
      else if (/^>([\s\S]*)\]$/.test(s)) s = s.slice(1, -1);
      else break;
    }
    s = s.replace(/^"+|"+$/g, "");
    s = s.replace(/<br\s*\/?>/gi, String.fromCharCode(10));
    return s.trim() || "节点";
  }

  function mermaidNode(raw) {
    var t = String(raw || "").trim();
    if (!t) return null;
    var m = /^([A-Za-z0-9_.\-]+)\s*([\s\S]*)$/.exec(t);
    var id = m ? m[1] : "";
    var rest = m ? m[2].trim() : "";
    if (!id) { id = t; rest = ""; }
    var label = rest ? cleanMermaidLabel(rest) : id;
    return { id: id, label: label };
  }

  function parseMindmap(lines) {
    var roots = [];
    var stack = [];
    lines.forEach(function (raw) {
      if (!raw.trim() || raw.trim().indexOf("%%") === 0) return;
      var expanded = raw.replace(/\t/g, "  ");
      var lead = expanded.length - expanded.replace(/^ +/, "").length;
      var text = expanded.trim();
      var nodeMatch = /^([A-Za-z0-9_.\-]+)\s*(\(\([\s\S]*\)\)|\[[\s\S]*\]|\([\s\S]*\)|\{[\s\S]*\})?$/.exec(text);
      var label = cleanMermaidLabel(nodeMatch && nodeMatch[2] ? nodeMatch[2] : text);
      if (label.indexOf("::icon") >= 0) label = label.split("::icon")[0].trim();
      if (!label) return;
      var depth = Math.floor(lead / 2);
      var node = { label: label, children: [] };
      while (stack.length && stack[stack.length - 1].depth >= depth) stack.pop();
      if (stack.length) stack[stack.length - 1].node.children.push(node);
      else roots.push(node);
      stack.push({ depth: depth, node: node });
    });
    return roots;
  }

  function parseFlowchart(lines, dir) {
    var nodes = {};
    var order = [];
    var edges = [];
    function ensure(node) {
      if (!node) return "";
      if (!nodes[node.id]) {
        nodes[node.id] = { id: node.id, label: node.label };
        order.push(node.id);
      } else if (node.label && node.label !== node.id) {
        nodes[node.id].label = node.label;
      }
      return node.id;
    }
    lines.forEach(function (raw) {
      var line = String(raw || "").trim();
      if (!line || line.indexOf("%%") === 0) return;
      if (/^(classDef|class|style|linkStyle|click|direction|title|accTitle|accDescr|subgraph|end)\b/.test(line)) return;
      line = line.replace(/\s+--\s+([^->]+?)\s+-->\s+/g, " -->|$1| ");
      var parts = line.split(/\s*(-->|---|==>|-\.->|-\.-)\s*/);
      if (parts.length === 1) {
        ensure(mermaidNode(line));
        return;
      }
      var prev = "";
      for (var i = 0; i < parts.length; i++) {
        if (i % 2 === 1) continue;
        var token = String(parts[i] || "").trim();
        var label = "";
        var pm = /^\|([^|]*)\|\s*([\s\S]*)$/.exec(token);
        if (pm) {
          label = pm[1].trim();
          token = pm[2].trim();
        }
        if (!token) continue;
        var id = ensure(mermaidNode(token));
        if (!id) continue;
        if (prev && prev !== id) edges.push({ from: prev, to: id, label: label });
        prev = id;
      }
    });
    return { dir: dir || "TD", ids: order, nodes: nodes, edges: edges };
  }

  function isWideChar(ch) {
    return ch.charCodeAt(0) > 0x2e7f;
  }

  function textUnits(s) {
    var u = 0;
    for (var i = 0; i < s.length; i++) u += isWideChar(s.charAt(i)) ? 2 : 1;
    return u;
  }

  function wrapMermaidLabel(label, maxUnits) {
    var lines = [];
    String(label || "").split(/\r?\n/).forEach(function (part) {
      part = part.trim();
      if (!part) return;
      var cur = "";
      var units = 0;
      for (var i = 0; i < part.length; i++) {
        var ch = part.charAt(i);
        var w = isWideChar(ch) ? 2 : 1;
        if (cur && units + w > maxUnits) {
          lines.push(cur);
          cur = "";
          units = 0;
        }
        cur += ch;
        units += w;
      }
      if (cur) lines.push(cur);
    });
    if (!lines.length) lines = ["节点"];
    if (lines.length > 6) {
      lines = lines.slice(0, 6);
      lines[5] = lines[5].slice(0, Math.max(1, lines[5].length - 1)) + "…";
    }
    return lines;
  }

  function mermaidSvg(parsed) {
    var ids = parsed.ids;
    var edges = parsed.edges;
    if (!ids.length || ids.length > 80 || edges.length > 160) return null;
    var depth = {};
    ids.forEach(function (id) { depth[id] = 0; });
    for (var it = 0; it < Math.min(ids.length, 12); it++) {
      var changed = false;
      edges.forEach(function (e) {
        if (depth[e.from] + 1 > depth[e.to] && depth[e.to] < 10) {
          depth[e.to] = depth[e.from] + 1;
          changed = true;
        }
      });
      if (!changed) break;
    }
    var maxDepth = 0;
    ids.forEach(function (id) {
      if (depth[id] > 10) depth[id] = 10;
      if (depth[id] > maxDepth) maxDepth = depth[id];
    });
    var layers = [];
    for (var d = 0; d <= maxDepth; d++) layers.push([]);
    ids.forEach(function (id) { layers[depth[id]].push(id); });
    var boxes = {};
    var gap = 22;
    var gapY = 44;
    var margin = 16;
    ids.forEach(function (id) {
      var wrapped = wrapMermaidLabel(parsed.nodes[id].label || id, 24);
      var maxU = 0;
      wrapped.forEach(function (l) { maxU = Math.max(maxU, textUnits(l)); });
      var w = Math.max(76, Math.min(250, Math.round(maxU * 6.6) + 28));
      var h = 22 + wrapped.length * 18;
      boxes[id] = { id: id, lines: wrapped, w: w, h: h };
    });
    var LR = parsed.dir === "LR" || parsed.dir === "RL";
    var totalW = 0;
    var totalH = 0;
    if (LR) {
      var layerW = layers.map(function (layer) {
        var mw = 0;
        layer.forEach(function (id) { mw = Math.max(mw, boxes[id].w); });
        return mw;
      });
      layers.forEach(function (layer) {
        var lh = 0;
        layer.forEach(function (id) { lh += boxes[id].h; });
        lh += gap * Math.max(0, layer.length - 1);
        totalH = Math.max(totalH, lh);
      });
      var lx = margin;
      layers.forEach(function (layer, li) {
        var lh = 0;
        layer.forEach(function (id) { lh += boxes[id].h; });
        lh += gap * Math.max(0, layer.length - 1);
        var ly = margin + Math.max(0, (totalH - lh) / 2);
        layer.forEach(function (id) {
          var b = boxes[id];
          b.x = lx + (layerW[li] - b.w) / 2;
          b.y = ly;
          ly += b.h + gap;
        });
        lx += layerW[li] + (li < layers.length - 1 ? gapY : 0);
      });
      totalW = lx + margin;
      totalH = totalH + margin * 2;
    } else {
      var layerH = layers.map(function (layer) {
        var mh = 0;
        layer.forEach(function (id) { mh = Math.max(mh, boxes[id].h); });
        return mh;
      });
      layers.forEach(function (layer) {
        var lw = 0;
        layer.forEach(function (id) { lw += boxes[id].w; });
        lw += gap * Math.max(0, layer.length - 1);
        totalW = Math.max(totalW, lw);
      });
      var ty = margin;
      layers.forEach(function (layer, li) {
        var lw = 0;
        layer.forEach(function (id) { lw += boxes[id].w; });
        lw += gap * Math.max(0, layer.length - 1);
        var tx = margin + Math.max(0, (totalW - lw) / 2);
        layer.forEach(function (id) {
          var b = boxes[id];
          b.x = tx;
          b.y = ty + (layerH[li] - b.h) / 2;
          tx += b.w + gap;
        });
        ty += layerH[li] + (li < layers.length - 1 ? gapY : 0);
      });
      totalH = ty + margin;
      totalW = totalW + margin * 2;
    }
    var svg = document.createElementNS(MD_NS, "svg");
    svg.setAttribute("class", "md-mermaid-svg");
    svg.setAttribute("viewBox", "0 0 " + Math.ceil(totalW) + " " + Math.ceil(totalH));
    svg.setAttribute("width", Math.ceil(totalW));
    svg.setAttribute("height", Math.ceil(totalH));
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Mermaid 图表");
    var markerId = "md-arrow-" + (++mdDiagramSeq);
    var defs = document.createElementNS(MD_NS, "defs");
    var marker = document.createElementNS(MD_NS, "marker");
    marker.setAttribute("id", markerId);
    marker.setAttribute("viewBox", "0 0 8 8");
    marker.setAttribute("refX", "7");
    marker.setAttribute("refY", "4");
    marker.setAttribute("markerWidth", "7");
    marker.setAttribute("markerHeight", "7");
    marker.setAttribute("orient", "auto");
    var arrow = document.createElementNS(MD_NS, "path");
    arrow.setAttribute("class", "md-mermaid-arrow");
    arrow.setAttribute("d", "M0,0 L8,4 L0,8 z");
    marker.appendChild(arrow);
    defs.appendChild(marker);
    svg.appendChild(defs);
    edges.forEach(function (e) {
      var a = boxes[e.from];
      var b = boxes[e.to];
      if (!a || !b) return;
      var x1, y1, x2, y2, c1x, c1y, c2x, c2y;
      if (LR) {
        x1 = a.x + a.w; y1 = a.y + a.h / 2; x2 = b.x; y2 = b.y + b.h / 2;
        var dx = Math.max(26, (x2 - x1) / 2);
        c1x = x1 + dx; c1y = y1; c2x = x2 - dx; c2y = y2;
      } else {
        x1 = a.x + a.w / 2; y1 = a.y + a.h; x2 = b.x + b.w / 2; y2 = b.y;
        var dy = Math.max(24, (y2 - y1) / 2);
        c1x = x1; c1y = y1 + dy; c2x = x2; c2y = y2 - dy;
      }
      var path = document.createElementNS(MD_NS, "path");
      path.setAttribute("class", "md-mermaid-edge");
      path.setAttribute("d", "M" + x1 + "," + y1 + " C" + c1x + "," + c1y + " " + c2x + "," + c2y + " " + x2 + "," + y2);
      path.setAttribute("marker-end", "url(#" + markerId + ")");
      svg.appendChild(path);
      if (e.label) {
        var et = document.createElementNS(MD_NS, "text");
        et.setAttribute("class", "md-mermaid-edge-label");
        et.setAttribute("x", (x1 + x2) / 2);
        et.setAttribute("y", (y1 + y2) / 2 - 4);
        et.setAttribute("text-anchor", "middle");
        et.textContent = e.label;
        svg.appendChild(et);
      }
    });
    ids.forEach(function (id) {
      var b = boxes[id];
      var g = document.createElementNS(MD_NS, "g");
      g.setAttribute("class", "md-mermaid-node");
      var rect = document.createElementNS(MD_NS, "rect");
      rect.setAttribute("x", b.x);
      rect.setAttribute("y", b.y);
      rect.setAttribute("width", b.w);
      rect.setAttribute("height", b.h);
      rect.setAttribute("rx", "8");
      g.appendChild(rect);
      var text = document.createElementNS(MD_NS, "text");
      text.setAttribute("x", b.x + b.w / 2);
      text.setAttribute("y", b.y + 21);
      text.setAttribute("text-anchor", "middle");
      b.lines.forEach(function (line, idx) {
        var ts = document.createElementNS(MD_NS, "tspan");
        ts.setAttribute("x", b.x + b.w / 2);
        if (idx > 0) ts.setAttribute("dy", "18");
        ts.textContent = line;
        text.appendChild(ts);
      });
      g.appendChild(text);
      svg.appendChild(g);
    });
    return { node: svg, dir: parsed.dir };
  }

  function parseMermaid(source) {
    var lines = String(source || "").replace(/\r\n/g, "\n").split("\n");
    var i = 0;
    while (i < lines.length && !lines[i].trim()) i += 1;
    if (i >= lines.length) return null;
    var first = lines[i].trim();
    if (/^mindmap\b/i.test(first)) {
      var roots = parseMindmap(lines.slice(i + 1));
      return roots.length ? { type: "tree", roots: roots } : null;
    }
    var m = /^(graph|flowchart)\s+(TD|TB|BT|LR|RL)?\b/i.exec(first);
    if (!m) return null;
    var parsed = parseFlowchart(lines.slice(i + 1), (m[2] || "TD").toUpperCase());
    return parsed.ids.length ? { type: "flow", parsed: parsed } : null;
  }

  function mermaidDiagram(source) {
    var parsed = parseMermaid(source);
    if (!parsed) return null;
    if (parsed.type === "tree") {
      var dom = treeDom(parsed.roots);
      if (!dom) return null;
      return diagramBlock("mermaid", "Mermaid 树形图", String(source || "").trim(), dom, "mermaid");
    }
    var out = mermaidSvg(parsed.parsed);
    if (!out) return null;
    return diagramBlock("mermaid", "Mermaid 图表", String(source || "").trim(), out.node, "mermaid");
  }

  function diagramForFence(langRaw, source) {
    var lang = String(langRaw || "").trim().split(/\s+/)[0].toLowerCase();
    var body = String(source || "");
    if (lang === "svg") return svgDiagram(body);
    if ((lang === "xml" || lang === "html") && /^\s*<svg[\s>]/i.test(body)) return svgDiagram(body);
    if (lang === "mermaid" || lang === "mmd") return mermaidDiagram(body);
    if (lang === "tree" || lang === "filetree" || lang === "ascii-tree" || lang === "directory") return asciiTreeDiagram(body, true);
    if (looksLikeAsciiTree(body)) return asciiTreeDiagram(body, false);
    return null;
  }

  function rawTreeStart(lines, i) {
    var line = lines[i] || "";
    if (hasTreeGlyph(line)) return true;
    if (i + 1 < lines.length && hasTreeGlyph(lines[i + 1]) && line.trim() && line.trim().length <= 80 && !/^\s{0,3}(#{1,6}\s|>)/.test(line)) return true;
    return false;
  }

  function rawTreeAt(lines, start) {
    var idx = start;
    if (!hasTreeGlyph(lines[idx])) {
      if (!(idx + 1 < lines.length && hasTreeGlyph(lines[idx + 1]))) return null;
      if (/[:：]$/.test(lines[idx].trim())) idx += 1;
    }
    var buf = [];
    var j = idx;
    while (j < lines.length && lines[j].trim() !== "") {
      if (j === idx || hasTreeGlyph(lines[j]) || /^[│| +]/.test(lines[j]) || lines[j].charAt(0) === BT) {
        buf.push(lines[j]);
        j += 1;
        continue;
      }
      break;
    }
    var text = buf.join("\n");
    if (!looksLikeAsciiTree(text)) return null;
    return { source: text, next: j };
  }

  function rawSvgAt(lines, start) {
    var buf = [];
    var j = start;
    while (j < lines.length) {
      buf.push(lines[j]);
      if (/<\/svg>/i.test(lines[j])) return { source: buf.join("\n"), next: j + 1 };
      j += 1;
      if (buf.length > 400) break;
    }
    return null;
  }

  function renderBlocks(container, text, depth) {
    var lines = String(text || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
    var i = 0;
    while (i < lines.length) {
      var line = lines[i];
      if (line.trim() === "") { i += 1; continue; }
      if (isFence(line)) {
        var fence = line.trim().indexOf(TILDE_FENCE) === 0 ? TILDE_FENCE : FENCE;
        var lang = line.trim().slice(fence.length).trim();
        var buf = [];
        i += 1;
        while (i < lines.length && lines[i].trim().indexOf(fence) !== 0) { buf.push(lines[i]); i += 1; }
        if (i < lines.length) i += 1;
        var blockSource = buf.join(String.fromCharCode(10));
        container.appendChild(diagramForFence(lang, blockSource) || codeBlock(lang, blockSource));
        continue;
      }
      var hm = /^\s{0,3}(#{1,6})\s+(.*)$/.exec(line);
      if (hm) {
        container.appendChild(inlineInto("h" + Math.min(6, hm[1].length), hm[2].trim()));
        i += 1;
        continue;
      }
      if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(line)) {
        container.appendChild(document.createElement("hr"));
        i += 1;
        continue;
      }
      if (/^\s{0,3}>/.test(line)) {
        var qbuf = [];
        while (i < lines.length && /^\s{0,3}>/.test(lines[i])) {
          qbuf.push(lines[i].replace(/^\s{0,3}>\s?/, ""));
          i += 1;
        }
        var bq = document.createElement("blockquote");
        renderBlocks(bq, qbuf.join("\n"), (depth || 0) + 1);
        container.appendChild(bq);
        continue;
      }
      if (/^\s*<svg[\s>]/i.test(line)) {
        var rawSvg = rawSvgAt(lines, i);
        if (rawSvg) {
          var svgBlock = svgDiagram(rawSvg.source);
          if (svgBlock) {
            container.appendChild(svgBlock);
            i = rawSvg.next;
            continue;
          }
        }
      }
      if (rawTreeStart(lines, i)) {
        var rawTree = rawTreeAt(lines, i);
        if (rawTree) {
          var treeBlock = asciiTreeDiagram(rawTree.source, false);
          if (treeBlock) {
            container.appendChild(treeBlock);
            i = rawTree.next;
            continue;
          }
        }
      }
      if (line.indexOf("|") >= 0 && i + 1 < lines.length && tableSep(lines[i + 1])) {
        var head = splitRow(lines[i]);
        i += 2;
        var rows = [];
        while (i < lines.length && lines[i].trim() !== "" && lines[i].indexOf("|") >= 0) {
          rows.push(splitRow(lines[i]));
          i += 1;
        }
        var table = document.createElement("table");
        var thead = document.createElement("thead");
        var htr = document.createElement("tr");
        head.forEach(function (cell) { var th = document.createElement("th"); inline(th, cell); htr.appendChild(th); });
        thead.appendChild(htr); table.appendChild(thead);
        var tbody = document.createElement("tbody");
        rows.forEach(function (row) {
          var tr = document.createElement("tr");
          head.forEach(function (_h, idx) { var td = document.createElement("td"); inline(td, row[idx] || ""); tr.appendChild(td); });
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        container.appendChild(table);
        continue;
      }
      var lm = listMatch(line);
      if (lm) {
        var tag = lm.ordered ? "ol" : "ul";
        var list = document.createElement(tag);
        while (i < lines.length) {
          var item = listMatch(lines[i]);
          if (!item || item.ordered !== lm.ordered) break;
          var li = document.createElement("li");
          inline(li, item.text);
          i += 1;
          // nested items (indent > current)
          var nested = [];
          while (i < lines.length && listMatch(lines[i]) && listMatch(lines[i]).indent > item.indent) {
            nested.push(lines[i]); i += 1;
          }
          if (nested.length) {
            var depthBase = Math.min.apply(null, nested.map(function (l) { return listMatch(l).indent; }));
            var sub = document.createElement("div");
            sub.className = "md-nested";
            renderBlocks(sub, nested.map(function (l) { return l.slice(Math.min(l.length, depthBase)); }).join("\n"), (depth || 0) + 1);
            li.appendChild(sub);
          }
          list.appendChild(li);
        }
        container.appendChild(list);
        continue;
      }
      var pbuf = [];
      while (i < lines.length && lines[i].trim() !== "" && !startsBlock(lines, i)) {
        pbuf.push(lines[i].trim());
        i += 1;
      }
      if (pbuf.length) {
        var p = document.createElement("p");
        inline(p, pbuf.join("\n"));
        container.appendChild(p);
      } else {
        i += 1;
      }
    }
  }

  function markdown(container, text) {
    if (!container) return;
    window.H2A.clear(container);
    var body = document.createElement("div");
    body.className = "md";
    renderBlocks(body, text || "", 0);
    if (!body.firstChild) body.appendChild(document.createTextNode(String(text || "")));
    container.appendChild(body);
  }

  window.H2A.markdown = markdown;
})();
