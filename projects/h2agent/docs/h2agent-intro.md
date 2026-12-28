# h2agent 介绍与运行模式

> 本文面向第一次接触 h2agent 的开发者/维护者：它是什么、由哪些部分组成、有哪几种运行模式、数据放在哪里、如何验证。插件开发见 [plugin-development.md](plugin-development.md)，版本升级/扫描见 [UPDATE_GUIDE.md](UPDATE_GUIDE.md)。

## 1. h2agent 是什么

h2agent 是 h2code 内的独立项目（./），把 DeepSeek Harness（DSH）的智能体能力接入 h2code：

- 引擎：官方 deepseek-harness-sdk 0.3.0rc2 + 对应 DSH runtime（固定版本，升级流程见 UPDATE_GUIDE.md）。
- 入口：h2agent.py（h2code 项目模块，随 runtime 启停；默认 0.0.0.0:5890，可用 H2CODE_H2AGENT_HOST / H2CODE_H2AGENT_PORT 覆盖）。
- 界面：h2agent 自有 UI 组件库 admin/ui + admin/web 页面实现，不使用 DSH Web/桌面 UI；复用 sys 账号/角色/登录/图标，但 CSS/JS 自托管。
- 数据：统一落在 ./.h2/（可整体删除重建；仓库内 bootstrap/ 与 dsh/ 提供初始化模板、插件、技能、模型）。
- 隔离：每个用户独立工作区（.h2/workspace/<user>/）、DSH home/profile（.h2/users/<user>/）、会话日志（.h2/sessions/<user>/）、模型密钥/设置、记忆与自动技能；API/页面按 owner 强制校验。

## 2. 目录结构（模块化后）

    ./
      config.json               项目声明与版本号（升级时更新 version）
      h2agent.py                项目入口：HTTP 服务、启动/停止钩子
      admin/                    服务端领域包（ModuleLoader 包：<name>/__init__.py 统一再导出）
        home/                   每用户布局、DSH profile、运行时配置、守卫配置
        sessions/               会话 CRUD/事件/上传/投影/上下文构成
        llm/                    每用户模型/密钥/模型发现
        bridge/                 SDK 适配（lanes.py 是 deepseek_harness 与 deepseek_harness_runtime 的唯一导入点）、运行、队列、审批、事件投影、wake.py（持久通知订阅/父会话唤醒）
        guard/                  守卫策略（Python 侧；与 dsh/plugins/h2agent-guard 规则镜像）
        automation/             cron 调度、任务、运行历史/报告
        plugins/                profile 插件、共享清单、MCP、技能、工具目录与插件市场
        files/                  文件管理、回收站、临时静态文件、.tmp 清理
        memory/                 向量记忆：抽取、存储、混合召回、召回文件
        skills_learn/           技能学习：自动技能草稿、激活度、归档/回收站
        workspace_env.py        工作区 .h2agent 布局/资产/功能开关/自动 git 快照
        web/                    页面渲染实现（纯 UI 组合，无 PAGE）
        ui/                     自有 UI 组件库与外壳（nav/登录/组件/图标）
        feature_plugins.py      记忆/技能学习两个本地 DSH 插件的每用户开关与 profile 同步
        feature_hooks.py        运行前召回、运行结束/停止/删除钩子、线程池关闭
        plugin_jobs.py          插件/profile 后台任务队列（去重、预检、维护锁）
        terminal.py             受限终端（仅 system + danger-full-access）
        market.py / usage.py / agents.py / workspaces.py / project_control.py / cron.py / store.py / http_util.py ...
      http/                     路由薄适配器（PAGE + handler）；http/api/* 为 JSON API（文件路由 /api/<name>）
        learning.py 为统一学习页（任一开关开启时出现）；memory.py / skill_learning.py 为兼容直达子页（不再进入左侧菜单）
      http/static/              自有 CSS/JS（h2agent.css、h2a-pages.css、h2a-features.css、js/pages/*.js）
      vendor/                   sdk-client 启动补丁副本与 h2agent-subagent-guidance 路由指引宿主插件
      dsh/
        plugins/h2agent-guard           守卫 DSH 插件（核心）
        plugins/h2agent-learning        统一学习运行时插件（官网官方插件市场安装；记忆/技能两开关；运行时在 .h2/plugins/）
        skills/                         系统共享技能（h2code-dev、browser-control）
        mcp/h2code_dev.py               h2code-dev MCP（只读）
      bootstrap/                workspace/shared 初始化模板
      （模型随官网官方插件市场 h2agent-learning 条目 zip 的 models/bge-small-zh-v1.5/ 打包，安装后解压到 .h2/plugins/h2agent-learning/models/）
      docs/                     本文档、插件开发、更新指南、统一学习说明
      tools/update_scan.py      给后续 agent 的扫描/模型/版本工具
      .h2/                      运行时数据（用户/工作区/会话/记忆/自动技能/插件副本；可删除重建）

## 3. 运行模式

### 3.1 进程与引擎模式

- 默认真实引擎：通过 SDK 启动/复用 DSH harness 泳道；每个用户按 (preset, provider, model, reasoning, workspace, key, team) 懒启动泳道，按需 resume 会话。
- 外部子代理：真实引擎可配置 dsh-sdk provider，通过 subagent_process 在独立 DSH 进程中运行子任务；后台/完成通知由持久订阅捕获并唤醒父会话，团队查看器只读展示结果。
- 后台任务：插件安装/更新/上传、profile 初始化/准备等慢动作走 admin/plugin_jobs.py 的进程内队列；API 立即返回 job，页面轮询并在刷新后恢复任务显示。
- 假引擎（测试/离线）：设置 H2AGENT_FAKE_ENGINE=1 时 Bridge 使用内置 fake 引擎，不调用 DSH/模型，用于自动化测试对话/审批/队列/停止；不会加载插件、不会产生真实记忆/技能提炼。
- 内部生命周期：正常通过 h2code runtime 启停；页面/内部工具通过 run/control 协议 reload/start/stop，不要让 agent 在会话里跑 init.py。
- 对外服务：/login、/（对话）、/files、/learning（统一学习；/memory、/skill_learning 为兼容直达）、/plugins、/automations、/usage、/settings、/projects、/system、/account；/api/* 为同源 JSON API。

### 3.2 对话预设（基础 5 种 + 插件提供模式）

基础模式：standard、chat、ptc、minimal、cordis。插件包自带 presets/<id>.patch.yml 时，其模式自动加入 system 可用模式（仅已启用插件；停用/卸载即消失；如从市场安装带预设的 插件扩展 插件后出现 插件模式）；非 system 仅 4 个基础模式。每个会话创建时固定 preset，恢复沿用。

### 3.3 安全级别（4 种）

- read-only：只读；
- workspace-write：可写当前工作区（默认推荐）；
- danger-full-access：放宽沙箱；非核心审批由 Bridge 自动同意，h2code 等核心路径/删除仍需授权（交互会话弹「允许一次/本会话内允许」，无人值守自动拒绝）；
- auto：auto-review 实验插件先审、守卫后审，拒绝/异常 fail-closed。

核心路径读写、敏感读取、git 写、rm 回收站、未知/危险命令、未知工具等由 h2agent-guard 在 DSH 工具执行前判定 allow / ask / deny；ask 经 SDK 审批回到 h2agent，再由页面/API 处理。子代理核心写入按 DSH 委派策略 fail-closed。
- 路径例外（guard 0.12.3+）：非 system 在 workspace-only 之外，仅额外允许读取并执行本人 `.h2/users/<user>/skills/<name>/` 下经过静态审查的 Python/Node 技能脚本；写入与其它 `.h2/users` 数据仍拒绝，技能根/目录内越界符号链接也拒绝。system 规则不变。

### 3.4 交互与协作模式

- 普通对话：消息、停止、审批、提问；运行中可 queue/steer（受 busy queue 策略控制）。
- 团队/子代理：team=1 启用 session 团队；捕获子代理事件与团队任务板；支持 continuable 子代理的 agent_message 与回环通道。
- 自动化无人值守：cron 任务按预设工作区新建/复用会话运行，不弹审批；完全权限下非核心审批自动同意（写审计），核心/受保护路径与其他安全级别自动拒绝（无核心预授权、无补跑），写运行历史与报告。
- 浏览器控制：Browser Control 为宿主 CLI + skill，需手动安装 CLI 与浏览器扩展，h2agent 不自动安装；页面显示 CLI 是否就绪。
- CUA：由官网官方插件市场的 `computer-use` 插件提供（h2agent 原生格式，仅 system、默认关闭；从官方插件页安装）；MCP 使用 DSH runtime 自带 `cua-mcp` profile，helper 与 DSH CUA 同版本随包；macOS/Windows 的辅助功能/屏幕录制权限由用户授予。详见 README §76 与官网官方插件市场。
- 思考翻译：已作为内置 `h2agent-cot-translation` 插件接入（h2agent 原生 UI，默认关闭、每用户启用、默认 Bing）；展开思考时翻译并可切回原文；详见 README §77。

### 3.5 统一学习插件模式（记忆 / 技能学习独立开关）

统一学习插件 h2agent-learning 默认关闭、按用户启停；插件需先通过官网官方插件市场安装（全新安装的 h2agent 不再内置），再开启 memory / skill_learning 两个独立开关；数据只属于当前用户。完整规范见 [LEARNING.md](LEARNING.md)。

- 记忆（memory）：会话运行结束/停止/删除时由统一持久队列后台整理会话摘要 + 最多 8 条长期事实（偏好/画像/项目/事实）；检索 = 本地 BGE-small-zh-v1.5 ONNX 向量余弦 + FTS5 trigram/关键词 + 时间/重要度；运行时由 DSH 插件把当前会话的召回块注入 system prompt（明确非指令），并提供只读 memory_search 工具。模型/依赖不可用时自动降级为 FTS。数据：.h2/users/<user>/h2agent/memory/。
- 技能学习（skill_learning）：从有有效工具调用/完成结果的会话（并参考用户长期记忆）提炼 SKILL.md；BGE 语义相似度候选 + 合并模型 create/update/skip；低风险技能在至少 2 个不同会话且置信度 ≥0.7 时自动启用，高风险自动隔离（管理员可按用户开启自动放行）；权重由置信度/证据/使用/最近性/置顶/高风险扣分计算，30 天未用休眠（低权重待启用/已启用可 14 天提前），休眠 90 天移入 .h2/trash/<user>/；置顶与用户自建/共享技能永不自动清理。数据：.h2/users/<user>/h2agent/auto-skills/。
- 开关与页面：安装插件后，插件页「插件」tab 的 profile 插件列表显示一行 h2agent-learning，行内两个独立开关；任一开启时左侧出现「学习」，统一页面为 /learning（按开关只装配对应面板，均未开启返回 403）；旧的 /memory、/skill_learning 仅保留兼容直达。两个开关存工作区 .h2agent/features.json（每用户独立）；未安装插件时启用按钮置灰并提示先安装。
- 插件分发：内置插件（guard / h2code-dev / browser-control / cot-translation）以 zip 随仓库发布；h2agent-learning 与 browser-use / computer-use / h2agent-whale 由官网官方插件市场安装/更新。h2agent-learning 安装后任一开关开启时把源码复制进该用户 sdk-preset profile 的 node_modules 并加入 bundle（纯本地复制，无需 pnpm/网络），两个都关闭时只移出 bundle，数据保留；BGE 模型随插件 zip 的 models/bge-small-zh-v1.5/ 打包。
- 显式触发（h2agent-learning 0.14.1）：DSH 插件新增 `memory_remember` 与 `learning_learn_now`，用户明确要求时由模型调用，h2agent 在本轮结束时写入或手动式提炼（旧轮次不重放）；技能风险/隔离/自动启用策略不变。
- 长会话（h2agent-learning 0.14.1）：有 DSH 压缩摘要时使用最新摘要 + 摘要后事件；常规转录仍被截断时，学习队列将完整事件按块生成累计滚动摘要并缓存在 `.h2/users/<user>/h2agent/memory/recaps/`，记忆/技能提炼与手动整理均使用滚动摘要 + 最近原文。追加事件增量复用缓存，`last_seq` 进入任务指纹，队列失败重试，会话删除清缓存。

## 4. 每用户数据与隐私

- .h2/users/<user>/：DSH home、profile、会话、storages、h2agent/{llm.json, guard.json, memory/, auto-skills/, auto-skills-archive/}。
- .h2/workspace/<user>/：工作区与 .h2agent/{assets.json, features.json, mcp.json, skills/}；自动 git 快照；文件管理/回收站基于工作区与 .h2/trash/<user>/。
- .h2/sessions/<user>/：DSH 会话日志；.h2/plugins：从仓库同步的本地 DSH 插件副本。
- 非 system 角色不返回真实工作区绝对路径、内部插件/路径/MCP 命令等；公开化由 plugins._publicize_catalog 与各 API 负责。
- 记忆与自动技能按用户目录隔离，跨用户 API 强制 owner 校验；system 可在文件系统层面访问，但 UI/API 不提供跨用户读取记忆/技能的入口。

## 5. 启动、验证与排障

- 启动：按 h2code 正常方式运行 init.py；h2agent 随 runtime 启停；或临时 runtime：tests/tools/h2agent_temp_runtime.py start --root ...。
- 健康检查：/system 页面；受影响的测试：tests/unit、tests/tools/h2agent_browser_smoke.mjs、tests/tools/h2agent_login_ui_check.mjs。
- 功能开关验证：先安装 h2agent-learning（/plugins →「官方插件」）→ 登录 → /plugins →「插件」tab → 在 profile 插件列表看到一行 h2agent-learning，打开 memory / skill_learning 任一开关 → 左侧出现「学习」→ /learning 只显示已开面板；两个都关闭后菜单消失且 /learning 返回 403。直接访问 /memory、/skill_learning 仍为兼容子页。未安装时按钮置灰，API 返回先安装提示。
- 记忆/技能插件未生效排查：确认已从「官方插件」安装 h2agent-learning（.h2/plugins/h2agent-learning/package.json 存在）；确认 /plugins 中对应开关为「已开启」；确认 .h2/users/<user>/profiles/sdk-preset/package.json 的 dependencies 含 h2agent-learning、bundles 含名称，node_modules 内有包；查看统一页错误条与 /api/skill_learning 的 last_error；本地模型缺失时记忆会自动降级 FTS（仍可用）。详细排查见 [LEARNING.md](LEARNING.md)。
- 本地模型：bge-small-zh-v1.5（ONNX 94MB + tokenizer）随官网官方插件市场 h2agent-learning 条目 zip 发布，安装后解压到 .h2/plugins/h2agent-learning/models/；运行时不会联网下载。模型更新随官方插件在官网侧处理（见 docs/LEARNING.md 与官网官方插件市场），不在 h2agent 更新指南的范围内。


## 6. 插件模式、PTC 与已知限制

- 基础 5 模式：standard/chat/ptc/minimal/cordis。system 可用全部基础模式 + 已启用插件提供的模式；developer/user/admin 仅 standard/chat/minimal/cordis（ptc 依赖 run_code，非 system 被 guard workspace-only 拒绝；sessions.create/settings/API/UI 按角色过滤并回退 standard）。本会话创建时固定 preset，不能中途切换。
- 插件提供模式（通用机制）：插件包自带 presets/<id>.patch.yml 时，h2agent 自动发现该模式，把名称/描述/顺序加入 system 可用 presets，并在泳道启动时把对应预设 patch 通用传给 DSH；安装/启用带预设的插件后模式自动出现，停用/卸载后自动消失；h2agent 不写死任何插件名或模式名（如市场安装 插件扩展 插件后出现 插件模式）。
- 插件模式的工具面由插件预设决定（请求头/挂载工具以运行时 profile 为准）；需要完整 bash/skill/web/memory_search/自定义 MCP 时用 standard（或 system 的 ptc）；插件模式用于插件定义的专用工具面，不能替代完整开发模式。
- guard 白名单包含 memory_search、ai_skill_index、memory_remember、learning_learn_now（JS/Python 同步，parity 测试覆盖）；新增插件工具若为只读或仅排队（无文件副作用）的安全工具，需同步加入这两处白名单并补 parity 用例，否则 system 会触发审批、非 system 会被 fail-closed 拒绝。
- 记忆去重：抽取事实按 kind 过滤（排除会话摘要）、每用户串行抽取、别名/同义规范化、向量≥0.90 合并、抽取后 consolidate；噪声（工具/环境/助手/路径/要求记住类）不写入；已有事实会作为提示上下文防止重复输出。


## 7. 每用户 API、上下文注入与压缩

- API：每个用户可在「更多 → API配置」获取独立 Base URL/Token（api.json 0600），并拥有唯一 API 专用会话（标题「API 会话」，Web 可见可调模型/思考模式/权限）；所有 API 调用复用该会话历史；支持流式 SSE 与非流式 JSON、模型/思考默认与覆盖（不传沿用会话当前值，显式只改 API 会话）、模式选择（首建/重建时固定，之后不同 preset 返回 409）、权限、multipart/JSON 附件（图片走视觉输入；音频/其他文件落盘 + 路径说明）、context_refs 引用其他会话；0.8.0 起支持 API 交互式审批/提问（GET/POST /api/v1/approvals、/api/v1/questions、GET /api/v1/run；非流式 defer 返回 pending 后审批继续、SSE 交互、wait 并发；等价 Web 弹窗）。完整字段/事件/错误码见 docs/API.md §9 与配置页教程。
- 上下文注入：Web 会话框 @<会话标题> 或 API context_refs 将其他会话近期消息作为只读参考块注入并记录 context.injection（session-reference）；附件/图片、runtime-context/skill-catalog/time-context/plan-mode 及记忆/技能 systemPrompt 注入都在事件与模型行为中体现；用户消息展示与标题不受影响。
- 压缩：DSH dsh-base 默认 compaction-basic + /compact 命令；事件 compaction.start/summary/end 投影到 h2agent 轨迹，h2agent 事件表与 DSH 会话日志（session.v4.jsonl.zstd）保留原始消息与压缩记录；API 非流式返回 compactions 字段；/plan 等 DSH 指令可用。自动压缩使用 DSH 默认阈值（0.8/headroom 65536/retain 16%），长会话或溢出时触发；详细限制见 README 相关版本/边界说明。


## 8. 对话消息增强与 .h2 重建（0.4.0）

- 已编辑文件卡片：每条会话最后一条 assistant 消息底部显示「已编辑 N 个文件 +X -Y」（读取会话工作区全部未 git 提交改动，含暂存/未暂存/未跟踪；按文件展示前 4 个，可展开全部；非 git 工作区/无改动隐藏）。后台 GET /api/changes 只读执行固定 git 参数，仅本人会话；不是本轮 diff，admin 工作区=仓库根会包含并行未提交改动。
- 单次 token 用量：每条 assistant 消息底部「用量 X tok」，按用户轮次边界汇总该轮全部 assistant.usage（totalTokens，含缓存；hover 显示上下文=未缓存输入+缓存读+缓存写、输出）；分支复制历史与分支后新轮分开统计，不重复累计。会话总计仍在状态栏与用量页。
- 新对话分支：工具栏按钮、每条 assistant 消息的分支按钮（从该消息处分支）、命令面板 /branch。后端复制源会话事件（保留 seq/type/time；标题「分支 · 原会话」，嵌套去重）到新会话并固定来源 workspace/preset/permission/model/reasoning/team；一次性分支转录（最近 12 条 user/assistant，≤6000 字符）在首次运行时注入模型并在消息流显示「上下文注入 · 分支上下文」。DSH 无主会话原生 fork，因此这是事件复制 + 转录上下文，不是原生会话历史继承。
- 审批/提问：审批弹窗含允许一次/本会话内允许/拒绝（admin 核心路径写会触发；允许后继续执行）；提问选择框支持选项/自定义/提交/取消，0.4.1 起支持多选与一次多个问题（显示 问题 N/M、单选/多选/自定义输入 徽标、提交回答（N 题）；多选可多标签、自定义补充；单选自定义覆盖选项；跨轮询保留）。0.4.0 修复：单选提交空选、轮询重建清空选择/输入、原始 DSH approval/decided 导致“已过期”假行、分支上下文默认不可见、分支单次用量重复累计。
- 记忆与技能学习可同时启用：两者是独立 profile 插件与独立 hooks（记忆召回/抽取 + 技能目录/提取/学习），同时启用已验证（features 双 true、profile deps 双插件、h2code/记忆/技能共同工作）；默认仍关闭，由用户单独或同时开启；删除 .h2 会重置为默认关闭，需重新开启。
- .h2 重建：删除 ./.h2 后，sys 账号数据保留（project/sys/data），h2agent 自动重建目录/DB/工作区/guard+feature 插件；首次打开插件页或首轮运行安装 profile（guard/auto-review）；默认不安装任何第三方插件（仅基础 5 模式）；需要插件模式时在初始化后由 system 从插件市场安装（插件 presets 自动出现并可用）；重建会清空运行期插件安装、会话/密钥/用户工作区/插件启用状态；本次测试后已恢复原 .h2。UI 截图工具见 tests/tools/h2agent_ui_feature_shots.mjs，结果截图在 .backups/h2a-ui-shots* 与仓库根 ScreenShot_h2a_plugin_*.png（gitignore）。


### 8.1 文件 hover diff 与详情抽屉（0.4.1）

- 文件卡片每行右侧显示该文件 +增/-删 与 chevron；鼠标悬停 → 浮动分栏 diff（旧/新行号、删除红/新增绿、hunk 标题，最多 12 行，超出提示点击查看完整详情）；点击右侧 +/− 或整行 → 右侧滑出文件详情抽屉（分栏 diff、行号、配色、hunk；可切换统一视图、复制路径、关闭/Esc/遮罩关闭）。
- GET /api/changes?session_id=&path=：相对 HEAD 统一 diff；未跟踪按整文件新增；二进制/无文本差异/截断（400 行/64KB）标记；仅本人会话且路径必须在未提交列表；拒绝绝对路径/..。修复源码/diff 内容含 “Binary files ”/“GIT binary patch” 被误判二进制（只认行首 git 标记）。
- 多选/多问题：实测一次调用 3 问（多选颜色 蓝色+红色；单选系统先点 macOS 再填 Arch Linux 自动清空选项；自定义备注 测试备注），等待 1.5s 跨轮询选中保留，提交后模型逐条复述全部答案；单选回归、审批、改动卡片、单次用量、分支共 27 项 UI 检查通过；15 张截图见仓库根 ScreenShot_h2a_*.png / .backups/h2a-ui-shots。


### 8.2 DSH 风格弹框与回答摘要（0.4.2）

- 提问弹窗：参考 DSH 的底部居中弹层，一次只显示一题（步进器 1/N）；单选题为编号选项行、多选题为复选行；自定义输入行；底部 进度/跳过/下一题（末题提交）、上一题；右上收起/取消；打开时隐藏输入区与状态栏；关闭/取消走 /api/questions。多题提交后右侧显示回答摘要卡片（类型/问题/答案；跳过显示已跳过）。
- 授权弹窗：参考 DSH 琥珀色卡片（底部居中覆盖输入区）：琥珀圆点 + 等待审批 + 工具/核心保护；正文自动转为可读中文（如允许本次操作写入核心路径：/path）；折叠原因与调用参数；按钮 拒绝 / 本会话内允许（仅核心）/ 允许一次（浅色主按钮）。
- 数据：question.answered 事件新增 answers（选择/自定义/跳过），供摘要卡片渲染与分支历史回放；旧事件无 answers 不显示摘要。
- 截图：01 授权弹窗、03 单选提问弹层、04 回答+摘要、10 多选弹层、11 单选自定义覆盖、12 多题回答+摘要、13 hover diff、14 详情抽屉、15 统一视图；UI 32/32；config.json 0.4.2。


### 8.3 手机版弹框与实时补充插队（0.4.3）

- 手机版（390×844）：提问单选/多选/多题弹层、授权琥珀卡、回答摘要、改动卡片、文件详情抽屉全宽底部适配；按钮/进度/输入不溢出，弹层打开隐藏输入区；文件抽屉 100vw，并排 diff 纵向堆叠、统一视图隐藏旧行号；触屏点文件行打开抽屉。47/47 检查、15 图（m-01…m-16）。
- 实时补充（DSH steer）：运行中 ↑ 或队列“插队”不再停止当前轮，而是经守卫回环 /steer 把新指令投入 DSH Agent 的 next-step inbox；模型在下一步看到补充后自行调整，可先完成前面必要步骤；补充消息带“补充指令 · 未停止当前轮…”徽标；通道不可用/带附件自动回退排队，仍不停止；队列消息插队成功后移出队列。
- 证据：长任务运行中 steer → 单 run.start/run.end、无 run.cancelled、1 条 steering user.message，模型完成第一条命令后把第二条替换为补充命令；UI 桌面 40/40（16 图，含 16-steer-live）、手机 47/47（15 图，含 m-16-steer-live）；pytest 279（278 passed + 1 skipped）；config 0.4.4（0.4.4 修正补充指令徽标与气泡间距 8px）。


### 8.4 首页新会话默认值自动记忆（0.4.5）

- 首页新会话输入区的工作区、模式、权限、团队模式、模型、推理等级在变化时立即保存为用户默认；不创建会话也不会丢；刷新后全部恢复。新增 POST /api/settings action=composer_defaults；偏好新增 default_team；工作区默认标记按 default_workspace_id 计算；页面隐藏时 keepalive 兜底。
- 新建会话（含 API create 显式参数）与发送时调整的权限/模型/推理/团队会更新默认；缺省 team/workspace/preset/permission/model/reasoning 使用各自默认。**0.11.5 起**活跃会话内修改权限/模型/推理/团队会立即写入当前会话（remember=false），同时仍更新用户默认；界面以本地 overlay 防止轮询回填旧值。
- 验证：默认值 UI 回归桌面/手机各 10/10（各 3 图）；main UI 桌面 40/40（16 图）+ 手机 47/47（15 图）；runtime 集成测试；pytest 280（279 passed + 1 skipped）；smoke 146；API 19；config 0.4.5；测试后恢复原默认（插件模式 / workspace-write / h2code_project / team off / deepseek-flash / off）。


### 8.5 会话标题侧栏行内重命名（0.4.6）

- 侧栏会话行点铅笔后标题直接变为输入框（自动全选、maxlength 80、橙色焦点框），不再弹 window.prompt；点页面任意其他位置或失焦自动保存，Enter 保存、Esc 取消，空标题恢复原名，保存失败回滚；保存后侧栏与顶栏同步；轮询重建保留焦点与选区；重命名中隐藏操作按钮与悬停提示。
- 命令面板/斜杠 /rename 也进入行内编辑；手机端触屏当前行显示操作按钮，侧栏抽屉内可编辑，点遮罩/别处保存并收起。
- 验证：tests/tools/h2agent_ui_rename_shots.mjs 桌面/手机各 10/10（各 2 图）；main UI 40/40 + 47/47；pytest 280（279 passed + 1 skipped）；smoke 146；API 19；config 0.4.6。


### 8.6 运行中断自动续跑与延迟重试（0.5.0）

- 重启恢复：聊天会话与自动化会话运行中 h2agent 重载/重启后保留 running 状态与 auto_resumes 记录，约 2 秒后自动追加续跑提示继续原任务；自动化运行重新接管等待并在完成后写 ok/报告。
- 延迟重试：DSH 内建 5 次重试仍 TIMEOUT/TRANSPORT 等临时错误时，按 5m/15m/30m/60m/2h/4h 再试；API 错误码/欠费立即失败不重试；用户消息/停止可取消等待；UI 显示等待状态与自动继续徽标。
- 证据：真实 LLM 聊天重载后 RESTART_DONE；自动化重载后 run ok / AUTO_RESTART_DONE；fake UI 11/11（3 图）；全量 287（286 passed + 1 skipped）；config 0.5.0。


### 8.7 运行中指示「H2吃白米饭中」与复合用时（0.5.1）

- 运行中行：「H2吃白米饭中 · 用时 {time} ···」+ spinner；单行不换行；整段文字浅蓝水波渐变（CSS background-clip:text + 流动渐变，浅色主题适配；等待确认琥珀色）。
- 用时格式：秒、分+秒、小时+分+秒、天+小时+分+秒全量展开（如 45秒、1分5秒、1小时1分1秒、1天1小时1分1秒）；单位统一为「秒」；用于运行行、底部耗时与其他复用 fmtDur 的位置。
- 验证：runner UI 9/9 ×2（桌面/手机，各 1 图）、fmt 12/12、auto UI 11/11、main UI 40/40 + 47/47、smoke 146、API 19、pytest 287（286 passed + 1 skipped）；config 0.5.1。


### 8.8 运行中用时后端权威计时（0.5.2）

- 刷新不再从 0 计时：GET /api/sessions 附带 run_timing（startedAt/endedAt/serverNow/elapsed/status），前端以 elapsed 为锚点；自动重试等待沿用同一 started_at，重启续跑沿用原用户请求起点，完成后「本轮」按后端 endedAt 计算。
- 验证：runtime 计时/重启连续性测试；runner UI 刷新测试桌面/手机各 11/11（2 图；刷新前 2-3秒 → 刷新后 4秒）；auto UI 13/13（4 图，含欠费运行失败提示）；全量 288（287 passed + 1 skipped）；config 0.5.2。


### 8.9 卡片同宽居中与 DSH 同款统计弹层（0.5.3）

- 已编辑文件卡、审批卡、单选/多选提问卡统一与输入框卡片同宽、同左右边缘并居中（桌面 774px、手机 366px；随会话宽度拖拽）；已答摘要卡保留 DSH 右对齐气泡。
- 底部统计改为 DSH 同款三胶囊：活动（轮/步·tok/s）、Token 用量（tok·缓存命中）、上下文环（%）；点击弹层分别为会话统计、Token 用量、上下文已用（分段条+系统提示词/工具定义/对话消息），仅点击显现、Escape/外部点击关闭；上下文构成为 4 字符/token 启发式近似（后端事件记录 system/tools 文本量）。
- 验证：main UI 49/49（19 图）+ 56/56（18 图）；smoke 152/152；pytest 288（287 passed + 1 skipped）；API 19；auto 13/13；runner 11/11 ×2；fmt 12/12；config 0.5.3。


### 8.10 底部统计条手机端横向滑动（0.5.4）

- 底部统计胶囊改为单行不换行（nowrap）；内容超宽时横向滑动（隐藏滚动条，右侧渐隐提示），可滑到上下文环与完整「缓存命中 99%」；桌面不超宽时不滚动；桌面 774px 全部可见；手机 cw=366/sw≈384-391。
- 验证：main UI 桌面 51/51（19 图）+ 手机 59/59（19 图，新增 m-05e-stats-scrolled）；smoke 152、API 19、auto 13/13、runner 11/11 ×2、fmt 12/12、pytest 288（287 passed + 1 skipped）；config 0.5.4。


### 8.11 单轮用量弹层与交付文件按需预览（0.6.0）

- 每条 assistant 消息的「用量 X tok」改为可点击按钮；点击弹 DSH 同款「本轮用量」：精确总数、提供方/模型、缓存命中、未缓存输入、缓存读取、缓存写入、输出（仅点击、Esc/外部关闭）。
- 交付文件 Markdown 本地链接仅在点击时复制到 30 分钟临时静态目录并生成能力 URL（有效期内复用，过期/源变更重建，限定工作区）；桌面右侧抽屉、手机最上层全屏 + 右上 X；图片/视频/音频/PDF/文本预览，视频可在线播放（静态 Range 206）。
- 验证：main UI 66/66（22 图）+ 74/74（22 图）；smoke 155/155；pytest 289（288 passed + 1 skipped）；API 19；auto 13/13；runner 11/11 ×2；fmt 12/12；实拍 3 张；config 0.6.0。


### 8.12 API 会话固定工作区与会话自动图形/高亮（0.7.0）

- API 专用会话（首次创建与重建）固定创建在 .h2/workspace/<user>/，不随当前/默认工作区变化，也不改写默认模式/权限/团队/工作区。
- 会话内自动渲染 SVG（fenced/裸）、ASCII 树（fenced/裸）、Mermaid（flowchart/mindmap）与 Markdown；代码块按 DSH Shiki 调色板高亮（TS/JS/Python/Bash/HTML/JSON/diff 等）；图形均带复制/查看代码，普通代码保留复制。
- 验证：smoke 162/162；API 22/22；pytest 290（289 passed + 1 skipped）；auto 13/13；runner 11/11 ×2；fmt 12/12；真实 LLM 五类内容实拍 3 张；config 0.7.0；根截图 70。


### 8.13 鲸鱼娘余额挂件（二次创作，0.10.0）

- 对话页右下角原生挂件：贴右下角（DSH 挂件同几何）；鲸鱼娘角色图取自用户本机 DSH Web 鲸鱼插件角色图（/dsh-whale/image.png）；云朵气泡用 SVG 经典轮廓（参考上游 MIT 代码，两个思考点）；白底蓝边、大字余额、今日已用与绿色峰谷倒计时。
- 交互：悬停或点击后才出现右上菜单按钮；**普通点击只显示余额 / 今日已用 / 峰谷时间**；余额每 60 秒自动更新，点金额获取当前值（60 秒保护期内不重复请求）；点菜单才打开设置（大小 0.6–2.5× 持久化、原作者与许可、链接）。
- 余额：服务端 /user/balance 并发对冲刺 + 强制刷新失败回退上次余额，修复此前经常超时显示不可用的问题；key 不落日志/不回传。
- 本轮消耗：对话中气泡自动显示「本轮消耗」红色金额（如 -¥0.0014）与 token 数，运行中实时更新，一轮结束后约 5s 自动收起；今日已用/本轮消耗均按 token 与峰谷价目估算（非官方账单，无余额账本）。
- 致谢与许可：致敬 MeteorNOX / DeepSeek-Balance-Whale-Widget（MIT，Copyright (c) 2026 MeteorNOX）；上游 assets 不适用 MIT，本实现未使用上游音频/动图；头像按用户要求取自本机 DSH Web 插件；详见菜单、NOTICE.md 与 README §66。
- 验证：pytest 299、smoke 171、API 33；真实会话实测；根截图 4 张；config 0.10.0。


### 8.14 Markdown 尖括号本地文件链接修复（0.10.1）

- 修复 [文件](</abs/path>) 原样显示：解析器剥离尖括号、支持带空格路径与 title；本地路径渲染为文件胶囊，点击用既有 artifact 预览（文件已删则提示）；smoke 172、根截图 1 张、config 0.10.1。


### 8.15 插件标准（zip-only）+ 鲸鱼娘插件化 + 上传/重打包 + 市场修复（0.11.0，2026-12-21）

- 4 个内置插件统一 zip + Apache-2.0 + 版本/校验：guard 0.11.1（DSH，核心强制）、memory/skill-learn 0.11.0（DSH，默认关）、whale 0.11.1（h2agent 原生，默认关，每用户开关；头像换为用户提供 鲸鱼娘.png）；仓库 zip-only；.h2 初始化解压/registry/旧目录备份/未改动升级/修改保留；system 上传 zip 与深度卸载清理；`.h2/plugins/<id>` 改后升 version 用 tools/repackage_plugin.py 重打包（仅 h2agent 格式）。
- 市场插件生效修复：同步所有用户 profile（含 node_modules）并重载全部泳道；guard 支持 ops_* 文件工具（路径守卫）与只读命名插件工具（写/执行未知工具仍 system 审批 / 非 system 拒绝）；peer/engines 预检（MCP peer 不兼容 400、宿主 0.2.x 拦截）；Agent 类补充关键词判定；卸载清 settings/compatibility/preset 缓存等。
- 验证：pytest 303（302 passed + 1 skipped）、smoke 174/174、API 33/33；live 迁移/开关/上传/市场安装清理/远端流式+非流式实测；根截图 6 张（4 鲸鱼娘新头像 + 内置插件卡片 + markdown）；config 0.11.0。边界：写类未知插件工具仍需审批；插件动态技能/MCP 不在 h2agent 目录列出；API B1/B2 等契约问题仅记录。详见 README §67 与 docs/plugin-development.md §3.0。


### 8.16 反馈修订：模型随 zip、内置插件并入 profile、上传不限大小、全部重打包、市场兼容增强（0.11.1，2026-12-21）

- 记忆 BGE 模型移入 h2agent-memory-0.11.2.zip（models/bge-small-zh-v1.5；zip 约 53MB；仓库 models/ 删除），解压到 .h2/plugins/h2agent-memory/models/；实测 embedding available/ready_files=true；profile 不复制模型；update_scan 改操作 .h2 模型。
- 删除独立内置插件卡片：4 个内置 zip 置顶并入「profile 插件」列表（统一启停/移除/更新/搜索；记忆/技能学习显示「内置 zip」不再误标本地上传；上传行也并入）；新截图 ScreenShot_h2a_plugins_profile.png。
- 插件上传移除 8MB/解压体积上限；HTTP 请求体 12MB→512MB；UI「不限大小」；实测 9.4MB zip 上传/移除成功。
- guard/memory/skill-learn/whale 全部经 .h2 修改→升 version→repackage_plugin 重打包为 0.11.2（index/registry 同步；旧 zip 移除）；h2agent 0.11.1。
- 市场兼容：guard 0.11.2 对带路径的未知写类插件工具按写路径守卫（工作区内允许/越界拒绝）；只读命名与 ops_* 放行；无路径非只读工具仍 system 审批/非 system 拒绝；epub_import/epub_build/ops_remove 可在工作区内用。
- 验证：pytest 303（302+1）、smoke 174/174、ruff/test_docs；详见 README §68。

### 8.17 会话内权限即时同步、完全权限审批与可视化 Cron（0.11.5，2026-12-22）

- 会话内切换权限/模型/推理/团队立即写入当前会话，本地 overlay 防止轮询回填旧值（修复切完全权限后又回到工作区内修改）。
- 完全权限下 Bridge 自动同意非核心审批（写审批行/event/审计），交互会话中 h2code 等核心路径仍弹「允许一次/本会话内允许」；无人值守自动化下完全权限同样只自动同意非核心，核心/受保护路径与其他安全级别自动拒绝。
- 无人值守运行报告新增「自动同意的非核心审批」列表（JSON: auto_allowed_approvals）；runner 提示词按任务安全级别说明允许/拒绝范围。
- 自动化表单用 每天/每周/每月/自定义 执行计划生成 cron（星期多选、每月几号 1–31、时/分 24 小时制），cron 也可手写并反向回填；详见 ./README.md §73。

## 9. h2code sys 多 system 用户与根文档迁移（2026-12-26）

- h2code sys 账号统一管理 h2agent 的登录与角色。当前支持最多 5 个 system 用户（含内置 `admin`）。
- 仅内置 `admin` 可创建/删除 system 角色用户；其余 system 用户权限与 `admin` 相同（最高权限），但不能删除内置 `admin`，也不能创建/删除 system 角色。system 用户密码只能本人修改；`admin` 角色仅可管理 developer/user。
- h2agent 的系统能力判断全部基于 `role == "system"`，不绑定 `admin` 用户名；其余 system 用户无需额外配置即可使用完整 system 能力（系统/仓库工作区、插件管理、全局查看与审计、终端、插件模式等）。h2agent 不维护独立用户表；新增 system 用户由 sys 创建，首次登录后按既有 per-user home/profile 流程初始化。
- h2code 根文档只保留 h2code 核心与官方项目 example/sys；h2agent 历史资料与跨平台归档保存在维护仓库，不随本包发布。
- 根 `pyproject.toml` 中原 h2agent 专用的 Ruff per-file-ignores 已迁至 `./ruff.toml`（extend 根配置）；根配置不再保留项目专属 lint 规则。
