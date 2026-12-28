---
name: h2code-dev
description: Inspect, develop, and verify the h2code repository (projects under project/, pages/APIs built on sys/admin/ui, docs, tests). Use when asked to summarize projects/routes, read or search h2code source and docs, run allowlisted ruff/node/pytest checks, scaffold a project/page/API, or prepare a change that must respect ctx.module hot reload, h2agent-guard approvals, docs/tests gates, and privacy rules.
---

# h2code-dev

本 skill 教你在 h2code 仓库内做开发：先查现状与规则，再改代码，最后按门禁验证并更新文档。
只读查询优先用 h2code-dev MCP 工具；**写入一律走 DSH 的 fs 工具（write/edit）或 bash**，并接受
`h2agent-guard` 守卫与审批约束。MCP 工具本身不写文件、不执行任意命令。
**重启/重载/启停项目优先调用内部工具 h2code_project_control**（action=status/reload/start/stop；经
runtime 内部 run/control 通道，不执行 shell/init.py；system/admin 可用）；不要用 bash 调 init.py reload，
除非 runtime 未运行或工具不可用。重启 h2agent 自身请用 /system 系统维护页或设置页「项目控制」（内部异步重启）。

## 何时使用

- 需要了解仓库结构、项目列表、页面/API 路由、文档入口或 h2code 开发规范。
- 需要读取/搜索仓库源码、`docs/project`、`docs/h2code`（不要用 shell 的 `cat`/`grep` 绕过排除规则）。
- 需要运行 `ruff check` / `ruff format --check` / `node --check` / `pytest`（仅 allowlist）。
- 需要新建项目、页面或 API 骨架，或修改页面/服务/API/测试/文档。
- 涉及核心路径（`h2code/**`、`tests/**`、`docs/**`、`project/sys|example|h2agent`、根文件、`.git/**`）前，先确认角色与审批。

不要用它：读写密钥/用户数据、查看 `.h2` 会话、执行任意 shell/构建/安装命令、git 写操作或绕过审批。

## MCP 工具（只读）

h2agent 通过 `dsh-mcp-client` 在会话里挂载本工具集；工具名形如
`mcp__<serverName>__<tool>`（h2agent profile 默认 serverName 为 `h2codedev`，即
`mcp__h2codedev__h2code_overview` 等；以当前会话工具列表为准）。六个工具：

| 工具 | 用途 | 关键参数与限制 |
|---|---|---|
| `h2code_overview` | 仓库/项目/配置/页面/API/文档摘要 | 可选 `project`（如 `h2agent` 或 `./`）；配置只输出 allowlist 字段（name/enabled/entry/version/description），绝不出 settings 值；输出限长 |
| `h2code_read` | 读取允许的 UTF-8 文本文件 | `path`（repo-relative）；`start_line`、`line_count`（默认 400，最大 1000）、`with_line_numbers`；单文件 ≤200KB；输出 ≤60K 字符 |
| `h2code_search` | 安全文本搜索 | `query`（≤200 字符）、`path`（默认仓库根）、`case_sensitive`（默认 false）、`regex`（默认 false）、`include`（fnmatch 路径/文件名）、`max_results`（默认 50，最大 200）；单文件 ≤512KB，总预算 1500 文件/16MB/12s |
| `h2code_docs` | 列出/读取 `docs/project` 与 `docs/h2code` | `action`=`list`（默认）或 `read`；`path` 可用 `docs/project/README.md`、`project/README.md`、`UI_GUIDE.md` 简写；`area`=`all|project|h2code`；分页参数同 read |
| `h2code_check` | allowlist 检查 | `kind`=`ruff-check|ruff-format|node-check|pytest`；`paths`；`project`（ruff 目标/node-check 必填）；`expression`（仅 pytest 的 `-k`）；`timeout_seconds`（1–120，默认 120） |
| `h2code_scaffold` | 返回项目/页面/API 骨架**模板文本** | `kind`=`project|page|api`、`name`、`project`（page/api 必填）、`title`；不写文件 |

工具返回 `content[0].text`；失败时 `isError=true` 且文本形如 `Error [code]: message`。常见 code：
`invalid_argument`（参数/注入拒绝）、`path_escape`（绝对路径/.. 越界/符号链接）、`sensitive_path`（.h2/.env/密钥/配置/DB）、
`excluded_path`（data/logs/run/备份/截图/二进制/依赖缓存）、`not_found`、`not_a_file`、`too_large`、`binary_file`、
`invalid_regex`、`timeout`、`tool_unavailable`。错误不会终止 MCP 进程；修正参数重试即可。

### 检查工具用法（等价本地命令）

```text
h2code_check(kind="ruff-check", project="h2agent")          # ruff check --no-cache ./
h2code_check(kind="ruff-format", project="h2agent")         # ruff format --check --no-cache ./
h2code_check(kind="ruff-check", paths=["./admin/home/"])
h2code_check(kind="node-check", project="h2agent")          # 自动发现 ./http/static/**/*.js（≤40）
h2code_check(kind="node-check", project="h2agent", paths=["./http/static/js/h2a.js"])
h2code_check(kind="pytest", paths=["tests/unit/test_h2agent_mcp.py", "tests/unit/test_docs.py"])
h2code_check(kind="pytest", paths=["tests/unit/test_docs.py::test_source_style"], expression="style")
```

限制：
- **无 shell、无任意命令/参数**：只接受上表字段；未知参数、未知 kind、非 allowlist 路径、`-k`/shell 元字符会被拒绝。
- `pytest` 仅允许 `tests/unit` 下的文件/目录或 `file.py::node_id`；固定参数
  `python -m pytest -q --color=no -p no:cacheprovider`（不写 `.pytest_cache`/`__pycache__`），超时（默认/最大 120s）或输出过长会截断并明确报告。
- `node --check` 只接受 `project/<id>/http/static/` 下的 `.js`；`ruff` 可指定项目目录或项目内路径。
- 非零退出码是**检查结果**（`isError=false` + `Exit code: N`）；超时/工具缺失才是 `isError=true`。
- ruff 可执行文件按 `H2CODE_RUFF` → `<repo>/.venv/bin/ruff` → Python 基础环境 → `PATH` 查找。若报
  `pyproject.toml` 的 `py314` 无法解析，是本机 ruff 版本过旧（需 ruff ≥0.17）；不要为此改仓库配置，升级工具或在允许的环境运行。

## h2code 项目硬规则（必读）

1. **`ctx.module` 硬规则**：应用模块之间禁止直接 `import`（也不要用 `importlib`/`__import__`/`runpy`）。
   一律 `ctx.module.load_module("sys/admin/ui")`、`ctx.module.load("sys/admin/service", class_name="AdminService", singleton=True)`；
   允许直接 import 的只有标准库、`h2code` 公共 API（`h2code.error` / `h2code.server` 等）；`./admin/bridge/`
   是唯一 SDK 适配器例外。旧引用不会热加载——每次请求/操作时重新经 `ctx.module` 取；不要存模块级全局。
2. **页面与 UI**：业务页用 `sys/admin/ui` 分层组件（`ui.stack/row/grid/card/page_header/button/form/table/...`），
   **禁止手写布局 HTML/内联 style/内联事件**；样式放 `http/static/css/`，JS 放 `static/js/`。JS 禁
   `innerHTML`/`eval`/`new Function`/`sessionStorage`/CDN/`http://` 资源；文本用 `textContent` 或
   `H2A.renderText`；元素用 `data-h2a-*` 钩子。新项目标准骨架 = `config.json` + `<id>.py` +
   `http/{404,login,logout,account,index}.py` + `http/api/` + `http/static/`；复用 sys 壳/登录/账户/404，不复制头尾菜单。
3. **文档只读/固定**：`docs/project` 固定 4 份（`README.md`、`SYS.md`、`EXAMPLE.md`、`UI_GUIDE.md`），**不得新增**；
   业务/项目长期说明放 `project/<id>/README.md`；核心文档在 `docs/h2code/`；h2agent 文档在 `./*.md`。
   改行为/契约/API 时同步更新现有文档与测试计数（`./TESTING.md`、`SPIKE.md` 等），不要造新目录。
4. **热加载对照**：`http/**` 页面/API、`admin/**`、域模块、服务、UI 包改完**下一次请求生效**（前提是经
   `ctx.module`）；入口 `<id>.py` 或 `config.json` 改动由 watcher 重载项目或执行
   h2code_project_control(action="reload", project="<id>")（内部调用，等待新 PID/终态；仅工具不可用时才退回
   .venv/bin/python init.py reload <id>；h2agent 自身用系统维护页/项目控制按钮异步重启）；长生命周期线程/订阅不会自动换代码，
   需停止重建；守卫插件/DSH profile 变更需重装 profile 或提升 `GUARD_VERSION`；改 `admin/bridge/` 等运行中
   泳道代码需先停会话/重启 runtime。项目热加载不需要重启整个 runtime。
5. **核心修改需审批**：核心清单 = `h2code/**`、`init.py`、`tests/**`、`docs/**`、`LICENSE`、`NOTICE`、
   `pyproject.toml`、`README.md`、`.gitignore`、`project/sys/**`、`project/example/**`、`./**`
   （`.h2/**` 除外）、`.git/**`。只有 **system** 可写核心，且每次/每会话需审批（仅核心审批支持“本会话内允许”）；
   admin 对 sys/example/h2agent 硬禁止；user/developer 只能写自己的 `.h2/workspace/<user>`。git 写操作仅 system
   且需审批。不要尝试绕过、换路径或重试已拒绝的操作。
6. **测试/文档门禁**：改动后跑
   `.venv/bin/python -m pytest tests/unit -q`（或定向测试）、`ruff check` + `ruff format --check`、
   `node --check`（h2agent/示例静态 JS）、`tests/unit/test_docs.py`。源码/测试需：双语模块 docstring（首行含 `中文 / English`）、
   `Author: Schear.kai` + `Email: Schear.kai@gmail.com`、import 在文件顶层（禁止函数/类内 import）、行宽 ≤100。
   新增/修改测试放 `tests/unit/test_<name>.py`；不依赖真实 key/网络/pnpm；测试不得 `os.killpg`/`os.kill(`/`SIGKILL`（用 `tests/unit/procutil.py`）。
7. **隐私**：不读/不写其他用户会话、工作区、`.h2`、`llm.json`/`guard.json`/`profile.json`/`settings.json`、
   `.env*`、DB、日志、截图/备份；不把 key/token/上传内容写进日志/事件/响应/文档/测试；公开文本不写本机绝对家目录
   （用 `<repo>`、`~/auto/` 占位）。提交前 `git status --short`/`git ls-files` 检查不含 `.h2`、`data/`、`.env*`、密钥、截图、DB。

## 常见开发流程

1. **查现状**：`h2code_overview`（可带 `project`）→ 看项目配置、路由、页面、文档；`h2code_search` 找符号/文案/测试；
   `h2code_read` 精读目标文件（带行号）。不要先猜测文件存在。
2. **读文档/规则**：`h2code_docs`（list/read `docs/project/*`、`docs/h2code/*`）；改 UI 前读 `docs/project/UI_GUIDE.md`；
   改 h2agent 前读 `./DEVELOPMENT.md`、`SECURITY.md`（用 `h2code_read`，MCP 的 read 不限于 docs）。
3. **定位写边界**：确认当前角色与工作区（user/developer 只能写 `.h2/workspace/<user>`；admin 写非核心 `project/<other>`；
   system 写核心需审批）。越界/核心修改先向用户说明范围与审批需求，得到允许再写。
4. **改代码**：
   - 骨架：`h2code_scaffold(kind="project|page|api", ...)` 只返回模板；用 fs `write`/`edit` 或 bash 落盘（受守卫约束）。
   - 页面：UI 组件组装 + `page.render(ctx, request, PAGE, _content)`；API：JSON/no-store、同源校验、`sys/admin/access` 鉴权；
     服务/域逻辑独立模块经 `ctx.module` 调；不要直接 import 应用模块。
   - 核心改动（h2agent/核心框架/守卫）先小步改并保留现有行为与测试；守卫策略改 `admin/guard/` 与 `dsh/plugins/h2agent-guard/lib/index.js` 时保持镜像一致并补单测。
5. **热加载 / 重启验证**：页面/API/服务/UI 保存后直接刷新或发请求；入口/config 变更先调用内部工具
   h2code_project_control(action="reload", project="<id>")（不要用 bash 执行 init.py；h2agent 自身用系统维护页/项目控制按钮）；运行中泳道/bridge/守卫 profile 变更先停会话或重启 runtime（不要在有活动会话时直接改 profile 期待生效）。
   健康/状态可看 `init.py status`、`<H2CODE_ROOT>/run/status.json`、`<H2CODE_ROOT>/init.out`（日志/运行数据不要提交）。
6. **测试与检查**：先跑定向测试，再跑全量门禁：
   ```text
   .venv/bin/python -m pytest tests/unit/test_<area>.py -q
   .venv/bin/python -m pytest tests/unit/test_docs.py -q
   .venv/bin/python -m pytest tests/unit -q
   ```
   再跑 ruff check/format（或 `h2code_check`）、`node --check`；改 h2agent MCP/skill 时跑
   `tests/unit/test_h2agent_mcp.py`（含协议、安全边界与真实 DSH 握手，DSH 不可用自动 skip）。
7. **更新文档/计数**：行为/契约/API 变更更新对应文档（`docs/project` 只改现有 4 份；h2agent 更新 `./*.md`、
   `TESTING.md` 计数、`SPIKE.md` 新证据）；不要留“文档说未实现但代码已实现”的漂移。
8. **提交**：不自动 commit/push；用户/lead 授权后提交。提交前人工复核 `git diff` 与 `git status`；不提交
   `.h2/`、`data/`、`.env*`、密钥、截图、日志、DB、`*.bak`、缓存。提交信息用 `feat|fix|docs|test|chore(scope): ...`。

## 安全边界（MCP 与守卫）

- MCP 工具**只读**：读取/搜索严格限制在仓库内，拒绝绝对路径、`..`、符号链接逃逸；排除
  `.h2`、`.env*`、`llm.json/guard.json/profile.json/settings.json`、凭据/DB、`data/`（含 `project/**/data`）、`logs/`、`run/`、
  `.git`、`node_modules`、`__pycache__`、`.venv`、备份、截图/二进制、日志/缓存；`h2code_overview` 不输出项目 settings 值，
  不返回其他用户数据或密钥。
- 写操作**仍走 fs/bash + 守卫**：h2agent-guard 按角色/路径/命令/git/rm 判定；未知 MCP 工具参数不做路径解析，
  因此不能让 MCP 工具承担写入或执行职责；只读边界由 server 自身兜底。
- 审批：核心写入/危险命令/git 写等以守卫判定为准；拒绝后不要重试或换工具绕过；自动化/无人值守场景默认拒绝需审批动作。
- 不读用户 `~/.dsh`/其他用户 `.h2`/密钥；不把工具输出中的敏感内容转发到外部；不在文档/测试/日志写入真实 key 或私密地址。
- MCP 进程错误不会崩溃；遇到 `isError` 先读错误码与消息，修正路径/参数或改用允许入口，不要反复重试同一违规调用。

## 排错

- **MCP 工具未出现**：DSH 初始工具发现是异步的（启动后约 1–2s）；确认 profile patch 用 `insert` 形式挂载
  `@deepseek-ai/dsh-mcp-client`，`serverName` 与工具前缀一致（如 `h2codedev` → `mcp__h2codedev__*`），
  `failOnStartupError: true` 时启动错误会直接暴露；确认 `command` 为可执行 Python、`args` 指向
  `./dsh/mcp/h2code_dev.py`（可选 `--root <repo>`，否则用 `H2AGENT_REPO_ROOT`/脚本位置）。
- **读取/搜索被拒**：看 `Error [sensitive_path|excluded_path|path_escape]`；敏感/运行路径属于设计拒绝，不要用 bash 绕过；
  改用公开源码/文档或在用户工作区内操作。
- **热加载不生效**：检查是否直接 import 了应用模块（改用 `ctx.module`）、是否把模块/实例缓存成全局、是否改了入口/config
  （需 watcher 重载/重启）、是否改了长生命周期线程/bridge（需停会话/重启）、守卫/profile 是否重装或提升 `GUARD_VERSION`。
- **检查超时/输出截断**：缩小 `paths`/`-k` 表达式或拆成多个定向测试；超时是 `isError=true`，非零退出码是检查结果。
- **pytest 被拒**：只允许 `tests/unit` 下路径；不要用 `-k` 元字符、shell 片段或 `tests/` 外路径；用 `expression` 传过滤词。

## 参考

- `docs/project/README.md`（项目骨架、ctx/module、服务端约定）、`docs/project/UI_GUIDE.md`（统一 UI/样式）、`docs/project/EXAMPLE.md`、`docs/project/SYS.md`
- `docs/h2code/*`（MODULE/RUNTIME/SERVER/DATA/TESTING/ERROR_CODES 等）
- `./DEVELOPMENT.md`、`SECURITY.md`、`ARCHITECTURE.md`、`TESTING.md`、`README.md`
- `project/sys/admin/ui/README.md`（组件 API）
- 创建/修改完后，用 `h2code_check` 与 `tests/unit/test_docs.py` 自检；如规范不确定，以仓库现有测试与文档为准。
