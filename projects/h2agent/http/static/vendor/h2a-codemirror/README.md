# CodeMirror 5.65.16 本地离线副本 / Local offline vendor copy

本目录是 [CodeMirror 5](https://codemirror.net/5/) **5.65.16** 的本地静态资源副本，供 h2agent 的
/files 工作区文件管理页（Monokai 文本读写/预览）按需加载；运行时不访问 CDN，也不需要构建步骤。
与 project/sys/http/static/vendor/codemirror 的内容相同（同版本、同源；升级时两处需同步更新）。

This directory is a local static copy of **CodeMirror 5.65.16**, loaded only by h2agent's /files
workspace file manager page. No CDN requests at runtime and no build step. It is identical in
content to project/sys/http/static/vendor/codemirror; keep both in sync when upgrading.

## 版本、来源与许可 / Version, provenance, license

- 版本 / Version: **5.65.16**（CodeMirror.version === "5.65.16"）
- 上游 / Upstream: https://github.com/codemirror/codemirror5/tree/5.65.16
- 下载源 / Source: https://cdnjs.cloudflare.com/ajax/libs/codemirror/5.65.16/<relative-path>（2026-12-19 抓取；18 个上游 JS/CSS 与 cdnjs SRI sha512 匹配、内容未改写）
- 许可 / License: **MIT**，见 [LICENSE](LICENSE)（Copyright (C) 2017 by Marijn Haverbeke and others）；副本见 ./THIRD_PARTY_LICENSES/CodeMirror-MIT.txt
- 完整性 / Integrity: 18 个上游 JS/CSS 与 cdnjs SRI 匹配（0 不匹配）；本目录不含 .map 文件或 sourceMappingURL 引用。
- 本地新增 / Local addition: **mode/json/json.min.js**（非上游内容）——上游 5.65.16 没有 mode/json 文件，也不注册模式名 json（JSON 高亮由 mode/javascript/javascript.min.js 提供）；h2agent /files 页面与 static/js/h2a-editor.js 使用 mode "json"，因此此垫片把 json 别名到内置 javascript JSON 模式，需同时加载 mode/javascript/javascript.min.js。

## 使用位置 / Usage

- admin/web/files.py（静态资源清单，_CM = /static/vendor/h2a-codemirror）
- http/files.py 页面（/files）：Monokai 文本编辑/预览（static/js/h2a-editor.js）
- 其他页面不引用本目录；不用于 /datamanager（h2agent 无该页面；sys 的同源副本才供 sys /files、/datamanager 使用）。

## 文件清单 / File list

共 21 个文件：codemirror.min.js/.css、mode/{css,htmlmixed,javascript,json(local shim),markdown,python,shell,xml,yaml}、addon/{dialog,edit,search,selection}、theme/monokai.min.css、README.md、LICENSE。
（18 个上游 JS/CSS + 1 个本地 JSON 垫片 + README + LICENSE）

## 升级/改动流程 / Upgrade & modification process

1. 升级时同步更新 project/sys 与 ./ 两处离线副本，并保留上游 LICENSE/README；
2. 更新本 README、./OPEN_SOURCE.md、./NOTICE、根 NOTICE 与文件指纹；
3. 运行 tests/unit/test_docs.py 及 h2agent 文件管理相关测试；若改写上游文件，注明文件、原因与日期。
