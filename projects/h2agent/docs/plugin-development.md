# h2agent 插件与页面开发指南

> 面向要新增/修改 h2agent 功能、插件、MCP、技能或页面的开发者。升级 DSH SDK 前先读 [UPDATE_GUIDE.md](UPDATE_GUIDE.md)。
>
> 当前环境：系统 Python 3.14（不使用 `.venv`）；h2agent 工具位于 `./tools/`，从仓库根用 `python3 ./tools/<tool>.py` 运行。0.11.0 起插件以 **zip 标准包**随仓库发布（`./plugins/`），`.h2/plugins` 为解压后的工作副本；本指南 §3.0 为插件标准，§3.2 为市场插件加载与排障。0.12.0 起插件包统一承载工具 / MCP / Skill / 模型 / API 以及配置与依赖信息，内置包增至 9 个（h2code-dev、browser-control、browser-use、computer-use、h2agent-cot-translation；browser-use 使用插件私有 Python venv，默认关闭且不需要云端 API Key；computer-use 通过 DSH runtime 内置 cua-mcp 提供 system-only CUA，默认关闭）。

## 1. 设计原则

1. 应用模块（./**）只允许 stdlib、h2code，以及包内相对导入；不做跨包相对导入。第三方依赖只允许两个适配点：DSH SDK（`admin/bridge/lanes.py`）与本地向量模型（`admin/memory/embedding.py`）。
2. 热加载：页面/模块通过 ctx.module 加载（ModuleLoader 支持目录包；包内任一文件变化整包重载）；不要把跨模块可变状态放全局，共享状态放 ctx/store/DB。
3. 所有外部输入（HTTP/会话/文件/上传 zip）在 API 层校验；写操作必须 same_origin；用户数据按 owner 隔离。
4. 非 system 不泄露真实工作区绝对路径、内部插件/命令/MCP 参数等；publicize 在 API/页面层做。
5. UI 用自有组件库 admin/ui；不加载 sys CSS/JS（图标 sprite 可复用 sys 图标目录）。

## 2. 后端模块化约定

- 大模块使用目录包：`admin/<domain>/__init__.py` 统一再导出历史公开/私有名称；内部按职责拆子模块。
- 类跨模块用 mixin 组合；私有辅助函数若被测试 monkeypatch，保留在包入口可 patch 的位置。
- 共享列表/常量集中 constants.py；需要另一领域能力时在函数内 `ctx.module.load_module("h2agent/admin/<domain>")`。
- 模块 docstring 第一行含 "中文 / English"，文件头 Author/Email；每行 ≤100 字符（HTML 密集页面在 test_docs 白名单）；函数内不要 import；测试由 test_docs.py 强制。

## 3. 插件标准（0.11.0 起）

### 3.0 zip 标准包、格式、初始化与工作流

**仓库只保留 zip**：`./plugins/` 下 9 个内置包 + `index.json`；不再有 `dsh/plugins/*` 源码目录、`admin/whale.py` 或硬编码鲸鱼娘静态文件。0.11.2 起记忆模型也随 memory zip 发布（仓库 `./models/` 删除）。内置包：

| 包 | 版本 | 格式 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| h2agent-guard | 0.12.4 | DSH | 强制启用 | 核心安全守卫；不可停用/卸载；随 .h2 解压并刷新进 profile；含通用插件工具路径策略、显式学习工具白名单与本人技能目录只读/执行例外 |
| h2code-dev | 0.12.0 | h2agent 原生 | 仅 system 默认开 | 内含 h2codedev MCP（7 工具）+ h2code-dev Skill；通过 `ctx` 管理的 MCP/技能列为可逐项开关的插件资源 |
| browser-control | 0.12.0 | h2agent 原生 | 每用户默认开 | 内含 browser-control Skill、自动启动中继配置；外部依赖 `@opencode-ai/browser-control`（MIT）记录在依赖中 |
| browser-use | 0.1.1 | h2agent 原生 | 每用户关 | 本地 browser-use 1.0.12 Python CLI + Skill；无云 API Key；`h2agent.python` 声明 requirements，首次启用安装到 `.h2/venvs/browser-use` 并注入 PATH；`h2agent.env` 注入短 BH_RUNTIME_DIR；包内含 UPSTREAM.json、UPGRADING.md 与 MIT 许可 |
| computer-use | 0.1.1 | h2agent 原生 | 仅 system | 通过 DSH runtime 内置 `cua-mcp` profile 提供 Computer Use；MCP 工具 + computer-use Skill；默认关闭、system-only；内置 macOS/Windows 同版本原生 helper；guard 对 cua_run_code 要求 system 审批，非 system 拒绝；插件页自动按系统检测权限与管理员条件（cua_status） |
| h2agent-cot-translation | 0.1.0 | h2agent 原生 | 每用户关 | 思考过程机器翻译 UI；默认 Bing、可选 Google；只翻译展开的思考并可在原文/译文间切换；无 server hook；核心 `/api/cot-translation` 按用户配置调用外部翻译；译文仅当前页面内存缓存 |
| h2agent-learning | 0.14.1 | DSH | 每用户关 | 官网官方插件市场分发（不再内置）；统一记忆与技能学习（两个独立开关）+ 显式 remember/learn 排队工具；zip 内含 BGE 模型 models/bge-small-zh-v1.5/ |
| h2agent-whale | 0.12.4 | h2agent 原生 | 每用户关 | 鲸鱼娘余额挂件；UI + server hook + 头像资源；每用户开关 |

**分发说明**：`h2agent-learning`、`browser-use`、`computer-use`、`h2agent-whale` 已迁至官网官方插件市场，不再出现在 `./plugins/index.json`；全新安装需从官方插件页安装。

**共同要求**：`package.json` 合法 `name`、SemVer `version`、`license`（任意开源 SPDX 标识，如 Apache-2.0/MIT）与包根 `LICENSE` 文件；推荐 README/NOTICE；zip 单根目录、无软链/越界路径、文件数 ≤20000；不限制 zip/解压体积（HTTP JSON base64 请求体上限 512MB）；入口文件必须在包内存在。使用第三方依赖时在 `dependencies`（npm）或 `h2agent.dependencies`（`{name,version,license}`）中记录，UI 会显示依赖与开源协议。Python 依赖用 `h2agent.python.requirements` 声明（见 §3.0.1），由插件私有 venv 安装。

**DSH 格式**：`package.json` 含 `dsh.bundle.patch`（指向 cordis.patch.yml）、`main`/exports。由 DSH profile 装载；支持工具/技能/MCP/预设（受 DSH 与 guard 策略约束）。可选 `h2agent` 元数据（title/builtin/core/defaultEnabled/detail/roles/resources/config）。第三方 DSH 包若未声明 `h2agent.resources`，其工具/MCP/技能仍由 DSH runtime 提供，但 h2agent 插件页无法逐项列出/开关；需要托管与展示时请按本文声明资源。

**h2agent 原生格式**：`package.json` 的 `h2agent.format=1`，例如 whales：
```json
{
  "name": "h2agent-whale",
  "version": "0.11.1",
  "license": "Apache-2.0",
  "h2agent": {
    "format": 1, "kind": "ui", "title": "鲸鱼娘余额挂件", "icon": "sparkles",
    "defaultEnabled": false, "core": false, "featureKey": "whale",
    "entry": {"ui": ["ui/h2a-whale.js"], "css": ["ui/h2a-whale.css"], "server": "server/whale.py"},
    "assets": ["assets/whale-girl.png"], "hooks": ["usage"]
  }
}
```
- `ui/css/assets/server` 路径必须在清单声明；`server` 仅 `.py`；`hooks` 当前支持 `usage`。
- server hook：`usage_extra(ctx, user, sessions, session_events, now=None) -> dict`，返回值合并进 `/api/usage`（如 `{"whale": {...}}`）；仅在用户启用该插件时调用；异常 best-effort 不阻断。
- UI 注入：shell 只对已启用插件注入 CSS/JS，地址 `/api/plugin-assets?id=<id>&path=<urlencoded rel>`；该 API 仅登录可读，且只允许清单声明文件（无清单 → 404）。
- 前端 JS 应从自身脚本 URL 解析插件 id 并用同一 API 加载资源（见 h2agent-whale 的 `pluginAssetUrl()`）；不要写死仓库静态路径。
- 原生插件可同时带 `dsh` 字段（双格式）：DSH 半随 profile 装载，原生半按用户开关控制 UI/hook；仅 DSH 的包不会出现在原生插件开关列表中。

#### 3.0.1 插件包资源、配置、角色与默认启停（0.12.0 起）

`h2agent` 元数据支持声明包内资源、配置与适用角色。示例（节选）：

```json
{
  "name": "my-plugin",
  "version": "0.1.0",
  "license": "MIT",
  "dependencies": {"left-pad": "1.3.0"},
  "h2agent": {
    "format": 1,
    "title": "我的插件",
    "defaultEnabled": false,
    "roles": ["system"],
    "resources": {
      "tools": [{"name": "my_tool", "label": "工具", "description": "..."}],
      "mcp": [{"server_name": "my-mcp", "transport": "stdio", "command": "{python}", "args": ["{plugin_dir}/mcp/server.py"]}],
      "skills": [{"name": "my-skill", "path": "skills/my-skill"}],
      "models": [{"id": "my-model", "label": "模型"}],
      "apis": [{"id": "my-api", "label": "API"}]
    },
    "config": [
      {"key": "api_key", "label": "第三方 Key", "type": "secret", "required": false, "env": "MY_PLUGIN_API_KEY"},
      {"key": "region", "label": "区域", "type": "select", "default": "cn", "options": ["cn", "us"]},
      {"key": "enabled", "label": "启用扩展", "type": "boolean", "default": true, "env": "MY_PLUGIN_ENABLED"}
    ],
    "env": {"MY_PLUGIN_HOME": "{user_home}/.my-plugin"},
    "dependencies": [{"name": "some-lib", "version": "1.2.3", "license": "MIT"}]
  }
}
```

- `resources.tools` 名称会在守卫中作为 `disabledTools` 开关；`resources.mcp` 支持 stdio / streamable-http，命令与参数支持占位符 `{python}`、`{dsh}`、`{plugin_dir}`、`{repo_root}`、`{project_dir}`、`{user_home}`、`{workspace}`、`{runtime_dir}` 与 `{config:key}`；`{dsh}` 指向 h2agent 当前的 DSH runtime 可执行文件。stdio 资源还支持 `env`（值也会展开占位符）、`startup_timeout_ms`、`tool_call_timeout_ms`、`tool_loading`（`eager`/`on-demand`），由桥接透传给 DSH MCP client；`resources.skills.path` 必须指向包内含 `SKILL.md` 的目录。
- `config` 按用户保存在该用户 `h2agent/plugin-config.json`（0600）。`secret` 只写不回显；字段的 `env` 会在 DSH 泳道启动时注入环境变量（保留前缀 `H2AGENT_` 与 PATH/HOME 等不会注入）。布尔、数字、下拉、文本和密钥均由 API 持久化与校验。
- `h2agent.env` 声明插件默认环境变量（对象，键为合法变量名，值为字符串），启用时按用户展开注入 DSH 泳道；`{runtime_dir}` 是按用户+插件生成的短临时目录（用于 browser-use 的 BH_RUNTIME_DIR，避免 macOS AF_UNIX 103 字节限制）。PATH/HOME/H2AGENT_* 等保留变量会被忽略；用户 config 显式 env 优先于清单 env；不要把密钥写进清单，密钥请使用 `config` + `secret`。
- `h2agent.python.requirements` 声明包内 requirements 文件（相对路径，须存在且在包内）。原生插件首次启用时，`plugin_packages.ensure_plugin_python` 用 h2agent 当前 Python 创建 `.h2/venvs/<id>`、执行 `pip install -r`，成功后写入 `.h2agent-python.json`（requirements SHA-256 与 Python 版本）。requirements 或 Python 版本变化后再次启用会重建 venv；启用该插件的用户泳道会把 `.h2/venvs/<id>/bin`（Windows `Scripts`）前置 PATH。上传插件卸载时同步删除该 venv。该机制只做本机安装，不提供云 API。
- `roles` 为空表示所有角色；例如 `["system"]` 的插件只在 system 的插件列表可见，其声明的 MCP/Skill 运行注入也只对 system 生效。
- 默认规则：`core` 与 system 默认包（如 guard、h2code-dev、browser-control）在对应角色默认开启；其余插件和上传/市场包默认关闭，**其他用户必须手动启用**。系统上传者也不自动启用上传/市场包，需在插件页点击启用。直接通过 shell 运行本地 CLI 的插件（如 browser-use）仍受 h2agent-guard 约束：非 system 的未知命令默认拒绝；若要全员实际执行，应提供受限浏览器工具层，不能简单放宽 guard。
- 上传/安装/删除仅 system 可操作；各用户可启停自己的插件、逐项开关工具/MCP/Skill、保存自己的配置。删除插件会清理所有用户的 profile 副本、共享清单、功能开关、配置本条目、生成补丁与插件私有 Python venv。
- 插件页（`/plugins`）只有「插件」「插件市场」两个标签：每个插件包可展开查看所含工具/MCP/Skill/模型/API、依赖、许可证与文件、配置；资源复选框和配置表单按用户生效并关闭当前运行泳道。旧 MCP/工具/技能顶级标签已移除。

**初始化/升级/迁移**（`admin/plugin_packages.py`）：
1. 启动/初始化时 `ensure_bundled(project_dir, h2_dir)`：校验 index.json `sha256` → 解压 zip → 校验清单/License/入口 → 写入 `.h2/plugins/<id>/` 与 `.h2/plugins/registry.json`（version/formats/source/file/zip_sha256/tree_sha256/默认开关/入口/hooks/featureKey 等）。
2. 旧 `.h2/plugins` 无 registry 的目录首次先备份到 `.h2/backups/plugins-legacy-<时间>/`，再按内置 zip 重建；不认识目录保留。
3. 已安装：比较 tree_sha256 判断是否被修改；仅当内置版本更高且未修改时升级；用户修改过的保留并在 summary 的 updates 提示；内置插件因同级版本 sha 变化不会自动覆盖（需提升版本；维护 DSH 内置包时加版本）。
4. `.h2` 删除后由仓库 zip 全量重建；用户修改只有在重新打包进 zip 后才能在重建后保留。
5. **改内置插件 → 重打包**（原生格式直接；DSH 维护用 `--allow-dsh`；0.11.1 已将 4 个插件全部重打包为 0.11.2）：
   ```bash
   # 1) 修改 .h2/plugins/<id>（如 h2agent-whale），提升 package.json version（必须 > 当前内置版本）
   # 2) 交互确认（输入 y）重新打包；--yes 跳过；--list 查看已安装/内置
   python3 ./tools/repackage_plugin.py h2agent-whale
   ```
   会生成 `./plugins/<id>-<version>.zip`、更新 index.json（sha256/version/file）、移除旧版本同 id zip；版本未提升直接拒绝。DSH 内置包维护用 `--allow-dsh --yes`（0.11.2 的 guard/memory/skill-learn 即如此重打包；常规第三方 DSH 插件请走 DSH 标准发布/上传流程）。
6. **修改未重打包的后果**：`.h2` 修改保留但不随仓库发布；内置版本升级遇到已修改副本会保留用户副本并提示。重打包前确认 `version` 已提升，否则拒绝。

**上传（仅 system）**：`/plugins → 插件 → 上传本地插件（zip）` 或 `POST /api/plugins {action:"upload_plugin", filename, data_base64}`。不限制插件大小（仅文件数 ≤20000 与 HTTP 512MB 请求体）；校验失败返回 400（许可/格式/zip-slip/软链/入口缺失/内置 id 冲突）；DSH 格式解压后离线装入共享 profile（`file:` 依赖，纯目录复制，无需 pnpm）并同步所有用户 + 关闭全部泳道；原生格式登记后默认关闭、每用户可开；这两种格式上传后均默认停用（system 上传者可在插件页启用；其他用户同样默认停用、手动启用）。`remove_plugin`（system）清理所有用户 node_modules/deps/bundles、shared、plugins_disabled/tools_disabled、compatibility.json、生成的 patch/preset 缓存、用户插件配置、`.h2/plugins` 与功能开关；内置插件不允许卸载（可停用，guard 除外）。2026-12-23 起 upload_plugin 等下载/安装/初始化慢动作改为后台任务并返回 job id；上传内容为空等前置校验仍 400，其余校验/安装错误在 job.error；插件页自动轮询，接口细节见 `docs/API.md` §12.5。

### 3.1 DSH 运行时插件开发要点（guard/memory/skill-learn 模板）

- 源码开发：在`.h2/plugins/<id>`（解压后的工作副本）修改；或从零构造 zip。不要再把源码直接放进仓库；完成后按 §3.0 重打包。
- 结构：`package.json`（name/version/license/type=module/main/exports/dsh.bundle.patch）+ `cordis.patch.yml` + `lib/index.js`（ESM：export name/inject/apply）。
- 不 import `@deepseek-ai/*`（只用 node 内置与 ctx 服务）；inject 只声明确定存在服务（如 ["tools"]）；其它服务用 `ctx.get(...)` 可选获取。
- 提示注入：`ctx.get("systemPrompt").section({name, order, text})`；用 `ctx.effect` 清理。
- 工具：`ctx.get("tools").register({...})`；**guard 默认对未知工具 fail-closed**：system 需审批、非 system 拒绝。只读/文件类第三方工具需在 guard 中显式覆盖：
  - 当前已支持 `ops_*`（dsh-ops 文件工具：读/写分类走路径守卫；`ops_bash`/`ops_remove`/`ops_batch` 仍未知工具策略）；
  - 只读命名启发式（工具名含 read/get/list/search/find/info/inspect/show/query/status/check/guide/docs/describe/view 且不属于已知写/执行族）会按 read 校验路径后放行（如 `epub_status`、`epub_inspect`、`list_mcp_resources`）；写类工具（如 `epub_import`）仍需 system 审批；
  - 自研无文件工具（memory_search/ai_skill_index/memory_remember/learning_learn_now 等）加入 guard JS 与 Python 镜像的 SAFE_TOOLS 并补 parity 用例；后两者只提交排队意图，实际写入/提炼由 h2agent 在本轮结束时处理，仍不得绕过 guard/API。
- 工具兼容（0.11.2 起，JS/Python 一致）：只读命名工具与 `ops_*` 读/写文件工具按路径守卫放行；其他写类插件工具若带路径参数（path/input/output/src/dst 等）按写路径守卫（工作区内允许、越界拒绝、核心 system 审批），如 `epub_import`/`epub_build`；`ops_remove` 按写路径守卫；无路径非只读未知工具仍 system 审批 / 非 system 拒绝（如 `ops_bash`）。
- 预设（可选）：插件包提供 `presets/<id>.patch.yml` 时，h2agent 通用发现并在启用后加入 **system** 可用模式；非 system 不使用插件模式；停用/卸载自动消失（dsh-ops 的 ops-ptc 即此机制）。
- 技能/MCP：插件可通过 DSH 的 `ctx.skills.registerProvider`/技能根目录、`@deepseek-ai/dsh-mcp-client` 行或 `dsh-mcp-manager` 提供；h2agent 现在支持在 `h2agent.resources` 中声明 MCP/Skill 并由插件页逐项开关（资源声明会由 h2agent 注入/同步，所有插件之间请避免同名冲突）。未在清单声明的 DSH 动态资源仍由 runtime 直接提供，插件页不会列出或逐项停用。仅 system 可安装、需实测兼容。
- 数据与安全：`process.env.DSH_HOME` 指该用户 `.h2/users/<user>`；数据放 `$DSH_HOME/h2agent/...`；不读其他用户目录、不联网（除业务需要）、不自动安装/改 guard/绕过 h2agent API。
- 本地功能插件（memory/skill-learn）继续使用 `feature_plugins.FEATURE_PLUGINS/FEATURE_META` + 工作区 `.h2agent/features.json`（默认 false）；`sync_profile` 从 `.h2/plugins/<name>` 纯复制进 profile（`file:` 依赖 + node_modules + bundles）；关闭只移出 bundle，数据保留。

### 3.2 共享/市场插件与「装上没效果」排障

安装路径：h2agent 市场（npm spec，`market_search`/`install_market`）与本机 DSH 市场导入（`_market_plugins`/`toggle_market`，仅 system）。共享插件清单：`bootstrap/shared/plugins.json`（默认空）→ 运行期 `.h2/shared/plugins.json`。

0.11.0 修复与现状：
- **跨用户同步**：安装/上传/切换后调用 `_sync_all_users`：为所有用户播种/同步 profile（`deps` + `bundles` + **复制 node_modules**），随后 `_reload_all_users` 关闭所有泳道；新消息/新会话按新配置启动。旧版只更新依赖/ bundles 不复制包、只重载当前用户 → 其他用户「装了没效果」。
- **guard**：见 §3.1；只读命名工具、`ops_*` 与带路径参数的写类插件工具已按路径守卫放行；无路径执行/写类未知工具仍受限制（system 审批、非 system 拒绝）。system 安装插件即信任其代码，但仍按工具能力分类管控。
- **兼容预检**：h2agent 市场安装前查 `engines.dsh` 与 `peerDependencies` 中的 `@deepseek-ai/dsh`/`@deepseek-ai/dsh-*`（如 MCP 插件 peer `dsh-mcp-client ~0.3.0-rc.4` 直接 400，不再装上后运行时加载失败）；本机 DSH 市场按宿主插件 `engines.dsh` 拦截 0.2.x 插件；不提供 allow-version 绕过。
- **Agent 分类**：不再只看 category；描述/关键词含 tool/MCP/skill/agent/preset/工具/技能/智能体 的 web 分类插件也可安装（仍会校验 dsh.bundle/engines/peer）。纯 Web UI（dsh.client）仍拒绝；provider-only 插件（如 dsh-volcengine）安装后需用户选用该 provider 才有意义。
- **卸载清理**：`remove_plugin`（system）清理所有用户 profile node_modules/deps/bundles、shared、`plugins_disabled`/`tools_disabled`、`compatibility.json`、生成 `patch-*.json`/`*.patch.yml`、`.h2/plugins`（上传件）、原生 features 映射；DSH `dsh plugin add/remove` 仍用于 npm 安装/移除；本机 DSH 市场源文件（`~/.dsh/profiles/web/...`）只移除依赖不改源目录。
- **动态技能/MCP**：未在 `h2agent.resources` 声明的 DSH 动态技能/MCP 仍由 runtime 直接注入（如 dsh-stack 29 技能、opengis 45 技能、MCP 插件工具），h2agent 无法逐项列出/停用；声明了的工具/MCP/Skill 会出现在插件包卡片中并按用户启停；MCP resource 类只读工具按只读启发式放行（名称含 list/read 等）。
- **排障顺序**：① 看 /plugins → profile 插件（内置 4 行置顶）/市场是否显示已安装且已启用；② 查当前用户 profile `dependencies`、`dsh.profile.bundles`、`node_modules/<pkg>`；③ 查其他用户是否已同步（安装会自动同步，新用户首次登录播种）；④ 查 guard 是否拦截（未知工具/写类工具）：system 弹审批、非 system 拒绝；⑤ 查 DSH 运行时日志/临时 runtime 的 bundle 加载错误（语法/服务缺失/engines/peer）；⑥ 查是否 Web-only / 纯 provider / 仅插件预设（仅 system） → 属预期边界。
- 市场实测（2026-12-21，报告 ./tmp/h2a-reports/market-recon.md）：dsh-ops@0.5.8 加载成功且注册 ops_*，旧 guard 全部拦截（已修）；dsh-tool-epub@1.0.0 4 个 epub_* 工具，旧 guard 拦截（只读类已放行、写类需审批）；opengis 技能可加载但不在目录；MCP 插件 peer ~rc.4 被 runtime 拒绝（现安装前 400）；dsh-volcengine provider-only 无效果（预期）；Web-only 不适用；本机市场 dsh-ops@0.5.7 因 engines 0.2.x 拒绝导入。

## 4. 新功能插件/页面的完整清单（以记忆/技能学习为模板）

1. 数据与常量包：`admin/<domain>/{__init__,constants,store,service,...}.py`；每用户目录在 `home.user_home(ctx,user)/h2agent/<domain>/`；不跨用户。
2. 后台 LLM：复用 `admin/memory/llm_client.chat_json`（用户自己的 provider/key/model；失败写 last_error，不阻塞会话）；敏感信息 redact；输出严格 JSON；同会话内容指纹去重。
3. 异步与钩子：ThreadPoolExecutor；on_session_end 在结束/停止时捕获转录后入队；删除会话时不入队，登记 deleted_sessions 墓碑、取消该会话未完成任务并清理由此会话派生的记忆（跨会话事实只移除该来源）；bridge 运行前 prepare_recall；finally 调 feature_hooks.on_session_end；on_stop 调 shutdown。
4. DSH 插件：按 §3.1 以 zip 发布（改 .h2 工作副本 → 升 version → repackage_plugin.py）；读取每用户文件（recall 文件/active-index.json 等），注入提示/注册只读工具（guard 允许）。
5. 开关与 profile：feature_plugins 登记、features.json、sync_profile、plugins 保护集合；plugins/constants.py 的 FEATURE_PROFILE_INFO 补说明；_profile_plugins 把插件作为行加入 /plugins「插件」tab；toggle_plugin 识别功能插件名后转 feature_plugins.toggle。
6. 页面与 API：`http/<name>.py`（薄路由 + PAGE + feature 403）→ `admin/web/<name>.py`（ui 组件）→ `http/api/<name>.py`（GET/POST action、same_origin、owner、错误 translate、非 system 剥离路径）；JS/CSS 放静态目录或插件资产。
7. 导航：`admin/ui/shell.py` NAV_ITEMS 增加带 feature 字段项；NAV_TIPS 补提示；active 用 nav id。
8. 测试：单测（backend、隔离、开关、清理、profile 同步、zip 初始化/上传/重打包）、test_docs、UI/CDP、真实临时 runtime/冒烟；同步 README/UPDATE_GUIDE/intro/API 文档。

## 5. 页面与 UI 开发

- 路由：`http/<page>.py` 只保留 PAGE 元数据、方法校验、鉴权、数据装载与 `admin/web/<page>.render`；页面 HTML 在 `admin/web/<page>.py`。
- 组件：ui.page_head / ui.card / ui.stack / ui.grid / ui.row / ui.button / ui.input / ui.textarea / ui.select / ui.field / ui.note / ui.badge / ui.text / ui.icon / ui.error_line / ui.kv；外层用 ui.page(ctx,request,active=...,title=...,content=...,extra_css=...,extra_js=...)。
- CSS 变量：--bg / --surface / --surface-2 / --border / --text / --text-2 / --text-3 / --primary / --danger 等；插件样式随插件 zip 发布，经 /api/plugin-assets 注入。
- JS：页面脚本用 window.H2A/H2API；写操作 POST JSON，按钮带 data-*；成功后 reload 或局部刷新；无框架/构建；不要 eval/innerHTML 拼接未转义输入。
- 表格/卡片/空态/错误条/加载态/移动端（≤760px）与暗/亮主题都要覆盖。
- 非启用页面：直接访问返回 403 说明页（ui.page status=403）+ 引导到 /plugins；不要只靠隐藏菜单。

## 6. h2agent 与 DSH SDK 兼容性

- 固定版本：requirements.txt deepseek-harness-sdk==0.3.0rc2；DSH runtime 与 SDK 配套；升级步骤见 docs/UPDATE_GUIDE.md。
- 隔离层：只有 admin/bridge/lanes.py import deepseek_harness；其余通过 Bridge 暴露的方法/事件；事件投影白名单在 bridge/events.py。
- profile patch：bridge/patches.py 生成 cordis patch（provider/模型/权限/团队/MCP/插件/skill 目录）；兼容新 DSH 配置字段时优先改 patches/config 与 guard，保持旧 profile 可加载。
- 本地插件只依赖 ctx 服务与 node 内置；DSH 升级后必测：插件加载（systemPrompt.section/tools.register 签名）、pre-step/工具事件形状、DSH_HOME 环境、guard 规则与 JS/Python 镜像一致（tests/unit/test_h2agent_guard.py）。
- 学习插件 embedding：BGE 模型随官方插件市场 h2agent-learning 条目 zip 打包（models/bge-small-zh-v1.5/），安装后解压到 .h2/plugins/h2agent-learning/models/；DSH profile 同步不复制 models；升级用 tools/update_scan.py 更新 .h2 模型后提升 h2agent-learning 版本并用 repackage_plugin.py 重打包。
- 插件包与 registry/API/页面契约尽量稳定；重构保留旧模块引用与测试覆盖。

## 6.5 余额挂件（h2agent-whale 插件）与 DSH Web 插件

- 上游 dsh-whale-widget 是 DSH Web 界面插件（宿主注入客户端脚本、依赖 webServer/credentials），h2agent 不使用 DSH Web，不能直接加载；0.11.0 起鲸鱼娘为 h2agent 原生格式内置插件（`./plugins/h2agent-whale-0.12.4.zip`；UI + `server/whale.py` + `assets/whale-girl.png`），默认关闭、每用户开启；旧 `admin/whale.py` / 静态 CSS/JS / 图片已移除。
- 数据：`/api/usage` 经插件 hook 返回 whale（峰谷、价目、今日 token 估算）；`?balance=1` 由服务端并发对冲刺查余额（60 秒缓存保护期；失败回退上次余额；不保存余额账本、不回传 key）。
- 实时消耗：h2agent.js 的 `h2a:usage` 事件携带 running；挂件按本轮 usage 与模型峰谷单价估算并显示红色消耗泡泡，约 5s 自动收起。
- 素材与许可：代码 Apache-2.0；上游 MIT 经典云朵轮廓/交互思路归属保留；未使用上游音频/动图/头像；角色头像由用户提供 `鲸鱼娘.png`（见 zip 内 NOTICE.md）；菜单「关于与致谢」与 NOTICE 说明范围。
- 后续接入更多上游功能（角色库/音效/气泡编辑/预算提醒）建议继续在插件 zip 内实现并走重打包；不要依赖 DSH Web DOM。

## 7. 常见问题

- 插件没生效：按 §3.2 排障；特别检查当前/其他用户 profile 的 node_modules/deps/bundles、泳道是否已关闭重开、guard 是否拦截工具（只读/ops 已放行；写类未知工具 system 审批、非 system 拒绝）、是否 Web-only/provider-only/预设仅 system。
- 旧 .h2 插件目录被覆盖：首次迁移已备份到 `.h2/backups/plugins-legacy-*`；从备份恢复后请自行提升 version 并重打包，否则内置升级可能保留/冲突。
- 改了 .h2 插件没生效/没进仓库：仅改 .h2 不会更新 zip；按 §3.0 重打包；.h2 删除后会回到仓库 zip 版本。
- 上传失败：检查 400 信息（Apache-2.0 LICENSE/格式/入口/zip-slip/软链/8MB/内置 id）；仅 system 可上传。
- 市场安装 400 peer/engines：该插件声明与 runtime 0.3.0-rc.2 不兼容（如 MCP peer ~0.3.0-rc.4）；无 allow-version 绕过，等待兼容版本。
- 页面 404：文件路由按文件名映射（`/api/plugin-assets` 对应 `http/api/plugin-assets.py`）；新增路由需 reload 项目。
- test_docs 失败：先看行宽 >100、docstring 首行缺 " / "、函数内 import、跨包相对导入、第三方 import；`importlib`/`runpy` 在应用模块被禁止（原生插件 server 用受控 compile+exec 载入，工具 CLI 用 stdlib subprocess 转发）。
- 余额获取失败：看 `.h2/logs/balance-diag.log`；检查用户 llm.json 的 key/base_url；服务端并发对冲刺 + 失败回退上次余额。
- 数据迁移/清理：删 .h2 后由仓库 zip + bootstrap 重建；功能开关在工作区 .h2agent/features.json；自动技能回收站在 .h2/trash/<user>/；不要手动删除用户记忆数据库之外的用户目录。
