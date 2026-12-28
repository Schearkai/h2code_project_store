# 统一学习插件 h2agent-learning

> 状态：**h2agent 0.17.0** / **h2agent-learning 0.14.2**（2026-12-26；自动化运行选择性学习见 §3；学习功能实现自 h2agent 0.14.0）。
> 分发：自 2026-12-26 起由**官网官方插件市场**分发（`h2agent-learning` 0.14.2，约 53MB，含 BGE 模型），不再随
> h2agent 内置 zip；全新安装需先安装插件，见 §0。
> 本插件合并原 `h2agent-memory` 与 `h2agent-skill-learn`：保留 `memory` 与 `skill_learning` 两个独立开关，
> 统一后台流水线、管理页面、运行时插件和迁移路径。

## 0. 安装与启用前置（2026-12-26 起）

- 获取：`h2code_website` 官方插件市场条目 `h2agent-learning` 0.14.1；h2agent 官方插件页可查看 README、已安装状态与更新提醒。
- 全新安装：system 登录 → `/plugins` →「官方插件」→ 安装 `h2agent-learning`；安装后源码位于 `.h2/plugins/h2agent-learning`。
- 启用：回到「插件」标签页，在「记忆与技能学习」行开启 `memory` / `skill_learning`；未安装时启用按钮置灰，后端拒绝并提示先安装。
- 旧安装：`.h2/plugins/h2agent-learning` 已存在则继续生效；官方插件页按 registry 识别已安装；更新走官方下载、校验与重装流程。
- 包内容：`models/bge-small-zh-v1.5/` 随插件 zip 打包；h2agent 项目内置 zip 不再包含该插件。

## 1. 开关与运行时

- 用户开关仍保存于工作区 `.h2/workspace/<user>/.h2agent/features.json`，键为 `memory` 与 `skill_learning`，默认均为关闭。
- 安装插件后，`/plugins` 的「插件」标签页显示一行 `h2agent-learning`，行内提供两个独立开关。
  任一开关开启时把同一个 DSH 插件同步进该用户 profile，两个都关闭时把该插件移出 bundle。
- h2agent 把两个开关写到用户目录的 `.h2/users/<user>/h2agent/learning-features.json`，DSH 插件
  `h2agent-learning` 读取该文件后分别注册：
  - `h2agent-learning:memory`（order 85）召回块、`memory_search` 与 `memory_remember` 工具；
  - `h2agent-learning:skills`（order 86）已启用技能索引与 `ai_skill_index` 工具；
  - `h2agent-learning:explicit`（order 87）显式学习提示。
- 两个能力共享插件包，但数据和开关互不影响；关闭任一开关不会卸载或清除另一项数据。
- `memory_remember` 仅在 `memory` 开启时注册，`learning_learn_now` 在任一开关开启时注册；两者只在对话结束时提交意图，不会绕过 h2agent 写入记忆或技能。
- BGE 模型为 `bge-small-zh-v1.5`（ONNX，512 维），位于 `.h2/plugins/h2agent-learning/models/bge-small-zh-v1.5/`。
  BGE 用于向量召回与技能语义相似度；会话摘要、技能提炼与合并、以及记忆候选精排均由用户当前配置的模型完成。
  旧路径 `.h2/plugins/h2agent-memory/models/` 仅作迁移兜底；运行时不会联网下载模型。

## 2. 管理页面

- `/learning` 是唯一统一入口，左侧导航只有一个「学习」项；任一开关开启即可见。
  两个开关都关闭时该路径返回 403 说明页，导航不显示学习项。
- 页面只装配已开启的功能面板：只开记忆时只出现记忆面板；只开技能时只出现技能面板；双开时同时出现。
- 旧的 `/memory` 与 `/skill_learning` 保留为兼容直达子页，但不再是左侧菜单项；其刷新按钮指向 `/learning`。
- 技能面板包含四个状态区块：
  - 「已启用」：按激活度排序；
  - 「待启用草稿」；
  - 「隔离中（高风险）」；
  - 「休眠中」。
- 技能卡片显示置信度激活度、权重、使用次数、最近使用、风险徽标与风险原因；隔离技能可手动解除隔离并启用；附带脚本时显示脚本数量，并可展开查看各文件路径与内容预览。
- 管理员（system/admin）可在技能面板看到「高风险自动放行」开关；普通用户不可见，API 也会二次校验权限。

## 3. 统一学习流水线

- 会话结束/停止时，`admin/feature_hooks.py` 把任务写入持久队列 `.h2/learning.sqlite3`；
  同一用户、同一会话、同一转录摘要只入队一次，避免重复提炼。
- 会话删除时不入队：登记 `deleted_sessions` 墓碑并拒绝再次入队，取消该会话的 queued/running 任务；记忆侧清理
  该会话摘要与仅由它产生的事实/召回，跨会话合并事实只移除该会话来源，手动记忆保留。自动技能不随会话删除而删除。
- 队列表为 `learning_jobs`，状态为 queued / running / done / failed；工作线程按记忆→技能顺序执行两个组件，
  记录每个组件进度。失败按 15 秒、60 秒、180 秒退避，最多 4 次尝试；启动时会把中断的 running 任务重新接管。
  已结束任务默认保留 14 天用于排查。
- 后台处理不阻塞会话运行、停止和删除；记忆或技能组件失败只记录错误并在队列层重试，不会破坏其他组件的结果。
- 长会话（分层 + 增量）：bridge 为 DSH `compaction/summary` 保存完整摘要文本（`summaryText`，最多 12000 字符）；常规转录有最新压缩摘要时用“较早会话摘要 + 摘要后事件”，否则取前 4000 事件与 12000 字符预算。只要该转录因事件窗口或字符预算被截断，提炼前会读取完整事件序列，按 24k 字符分块用当前用户模型生成累计滚动摘要；每块成功后写入 `.h2/users/<user>/h2agent/memory/recaps/`。追加事件时复用未变化前缀，只重算变化块及其后摘要；最终记忆/技能提炼与手动整理使用“全量累计摘要 + 最近原文”。自动任务在滚动摘要失败时按队列退避重试（不标记完成），手动整理失败时回退常规窗口。会话删除清掉缓存；超长会话的模型调用随新增内容增长，缓存只降低重复计算。
- 去重指纹加入 `last_seq`：常规窗口之外追加的事件也会触发新任务；DSH 压缩摘要变化仍进入转录指纹。
- 自动化运行学习策略：自动化会话默认不走常规“整场会话摘要 + 自动技能”链路——正常成功执行不写长期记忆、不生成会话摘要和自动技能（避免几百次正常执行堆积无用记录）；只有运行失败，或转录中出现工具报错/运行错误等“遇到坑”信号时，才提炼最多 3 条可复用的避坑/修复经验作为长期事实（不写会话摘要、不自动生成技能，仍参与事实去重与总量限制）。纯靠模型自省修复、没有任何报错/失败信号的运行不保证被记录；需要沉淀时可在自动化任务提示中显式调用 `memory_remember` 或使用 `/remember`，技能可用显式 `learning_learn_now`/手动整理。自动化会话的显式 `memory_remember` / 文档 ingest 仍生效；自动化会话仍可在学习页手动“整理记忆/技能”。
- 显式触发：h2agent 只扫描本轮 `run.start` 之后的 `memory_remember` / `learning_learn_now` 工具调用，旧轮次不会重复执行。`memory_remember` 在会话结束时写入长期记忆（插件限制 240 字符）；`learning_learn_now` 以 manual 源强制记忆/技能入队（绕过自动技能的 2 次有效工具门槛），但技能风险分级、隔离与自动启用阈值不变。manual 来源写入任务 `features.manual`，队列恢复后仍保持 manual 语义。
- 记忆组件：整理会话摘要与长期事实（偏好/画像/项目/事实），维护 `.h2/users/<user>/h2agent/memory/memory.sqlite3`；
  FTS5 与 BGE 向量混合召回。向量/模型不可用时自动降级为关键词/FTS，不阻断用户操作。
- 自动记忆召回：先用 BGE-small + FTS5/关键词取最多 12 条候选，再由当前用户配置的线上模型精排选 top 6；
  复用同一 provider/base_url/key/model，不另设 Key。候选超过 6 条才触发；约 5 秒超时或调用异常时退回 BGE 排序，不阻塞运行。
  技能提取时的记忆上下文仍走 BGE 混合召回，不额外调用模型。
- 技能组件：
  - 从会话工具轨迹、完成结果与用户长期记忆背景中提炼可复用技能；
  - 使用 BGE 向量寻找相似技能（默认阈值 0.78，最多 3 个候选）；
  - 交给合并模型选择 create / update / skip，保留跨会话证据；
  - 同一会话的转录指纹去重；敏感凭据会在生成前脱敏（含附带脚本内容）。
  - 可附带最多 6 个脚本文件（`.py` / `.js` / `.mjs` / `.cjs`）；只接受技能目录内的相对路径（拒绝绝对路径、`..`、隐藏文件名和
    其他扩展名），每个文件上限 16000 字符、总计 32000 字符。
  - 技能更新时按「已有脚本 → 候选脚本 → 合并模型脚本」覆盖合并；未再引用的旧脚本会在写入时清理。
- AI 技能保存在 `.h2/users/<user>/h2agent/auto-skills/<name>/`；休眠项在 `auto-skills-archive/`；
  已启用项把 `SKILL.md` 与附带脚本整目录镜像到 `.h2/users/<user>/skills/<name>/` 供 DSH 原生 skill 目录发现，
  `SKILL.md` 内的脚本使用 Markdown 相对链接引用，DSH skill 工具按显式资源引用解析；休眠或删除会移除镜像。
- 技能卡片展示附带脚本数量与内容预览；`active-index.json` / 插件索引也会记录脚本路径，供 h2agent-learning 透传。

## 4. 安全分级与自动启用

- 每份自动技能会做确定性的风险分级（`low` / `high`）。工具名、命令/步骤文本、凭据/发布/系统配置等模式，或附带 Python/Node 脚本，
  都会命中高风险；结果和原因写入技能元数据并展示在页面上。附带脚本的技能默认按高风险处理。
- 默认安全策略：
  - 低风险技能：至少来自 2 个不同会话且置信度不低于 0.7 时自动启用；否则保持待启用；
  - 高风险技能：自动进入隔离区，不写入用户 DSH 技能目录；
  - 已隔离技能不会因为重新提炼而自动解除；必须在页面手动解除或由管理员开启放行。
- 管理员高风险自动放行：
  - 仅 system/admin 可设置，按用户保存于 `.h2/users/<user>/h2agent/policy.json`；
  - 开关位置在技能面板，接口为 `POST /api/skill_learning` 的 `set_policy` 动作；
  - 开启后只影响后续新提炼/更新的高风险技能；现有隔离项仍需手动解除。
- 自动启用永远不会覆盖用户手写技能或共享技能，也不会自动修改 guard/插件/权限；附带脚本的技能默认高风险，需管理员放行或人工解除隔离后才会启用。
- 可执行脚本访问边界（guard 0.12.3+）：h2agent-guard 在 workspace-only 之上，额外允许 admin、developer、user 读取并执行本人 `.h2/users/<user>/skills/<name>/` 下经过静态安全审查的 Python/Node 脚本。技能根目录本身不得是符号链接，技能目录内指向允许范围（workspace 或该技能根）之外的符号链接、越界绝对路径、动态执行、子进程、内联/模块模式等仍被拒绝；写入仍仅限 workspace，其它 `.h2/users` 数据与其他用户的技能目录仍拒绝，system 范围保持不变。脚本型技能仍按高风险门槛启用/放行。

## 5. 权重、休眠与回收站

- 技能权重 `skill_weight`（0–1）：
  `0.4 × 置信度 + 0.25 × 证据充分度 + 0.2 × 使用充分度 + 0.15 × 最近使用 + 置顶 0.1 − 高风险 0.2`，
  其中证据充分度为不重复来源会话数 / 5（封顶 5），使用充分度为使用次数 / 10（封顶 10），
  最近使用按 30 天半衰期指数衰减。权重写入技能元数据，页面卡片展示并参与低权重提前休眠判断。
- 清理规则：
  - 置顶技能永不自动休眠、永不自动回收；
  - 普通/隔离技能超过 30 天未使用会进入休眠（`archived`）；
  - 仅待启用或已启用技能，在权重低于 0.35 且超过 14 天未使用时可以提前休眠；
  - 休眠满 90 天后移入 `.h2/trash/<user>/` 回收站，可通过文件管理恢复或清空；
  - 后台清理节流约 6 小时一次，可在技能面板手动触发。
- 激活度分数（与权重分开）仍用于已启用技能的展示排序：近 7 天使用、近 30 天使用、最近使用衰减、置顶和总次数。
- 用户自写技能、共享技能和系统技能永远不会被自动清理；只处理自动提炼技能目录。

## 6. 开关同步与迁移

- 启动时 `admin/feature_plugins.migrate` 会同步所有用户的 profile：两个开关都关时移除插件，任一开启时安装同一个
  `h2agent-learning` 包；旧 `h2agent-memory` / `h2agent-skill-learn` 的 profile 依赖与 node_modules 会被移除。
- 一旦新的插件目录可用，旧 `.h2/plugins/h2agent-memory`、`.h2/plugins/h2agent-skill-learn` 目录以及
  `.h2/plugins/registry.json` 中对应旧条目会被清理；此清理不删除记忆/技能用户数据。
- 2026-12-25 合并时项目内置插件 zip 只包含 `h2agent-learning` 并删除旧 memory / skill-learn zip；2026-12-26 起该 zip 已迁至官网官方插件市场（见 §0），`plugins/index.json` 不再包含它。
- 迁移前完整备份位于 `.backups/h2agent-learning-premerge-20261225-185956.tar.gz`（120,496,611 bytes；
  SHA-256 `f32c9b5f89239847ace589ba168fd8b7cbd1a9c602ed7c4895e215343718dcc5`，同目录有对应 `.sha256`），
  包含旧插件 zip/安装副本、BGE 模型、`memory.sqlite3`、21 个 SKILL.md、9 个旧草稿以及用户功能开关与回收站数据。
- 9 个旧草稿已于迁移验证后删除；备份保留用于回溯。手写/共享技能与会话数据未在迁移中被自动删除。
- 2026-12-26 迁移：学习插件 zip 迁至官网官方插件市场后，`.h2/plugins/h2agent-learning` 由官方安装流程放置；已有安装保留；启动迁移只同步 profile，不自动下载插件；旧内置 registry 记录仍被官方插件页识别。

## 7. API 摘要

- `GET /api/memory`、`POST /api/memory`：记忆列表/状态/抽取/添加/删除/清空（仍受 `memory` 开关门禁）。
- `GET /api/skill_learning`：自动技能、计数、阈值、最近会话、`auto_high_risk`；每个技能含脚本路径、语言与内容预览；非 system 不返回内部路径。
- `POST /api/skill_learning`：`extract`、`activate`、`archive`、`restore`、`delete`、`prune`、`set_policy`。
  `archive` 即休眠；`set_policy` 仅 system/admin，请求体包含 `auto_enable_high_risk`。
- 写操作要求同源校验、当前用户隔离、no-store；功能开关关闭时返回 403 或说明。

## 8. 验证

- 单元/集成：`python3 -m pytest tests/unit -q`。覆盖开关与 profile 同步、插件门控、统一队列顺序/重试、
  记忆上下文、BGE 语义去重、安全分级/隔离、管理员放行策略、权重与 30/14/90 天生命周期、统一页面装配、
  技能脚本路径/脱敏/合并/同步、会话删除墓碑与记忆级联、记忆 LLM 精排与失败回退。
- 本次新增覆盖：`compaction.summary` 摘要捕获与长会话转录替换、完整事件分块滚动摘要与缓存增量复用、4000 事件窗口标记、`last_seq` 指纹、滚动摘要失败重排、手动整理滚动摘要、缓存随会话删除清理、显式 `memory_remember` / `learning_learn_now`、旧轮次工具调用去重、manual 任务来源与队列恢复、guard 白名单 parity、自有技能目录读取/执行与 JS parity（guard 0.12.3）；另用 Node mock 校验插件 0.14.1 的工具注册与显式提示节。
- 浏览器验收脚本：`node tests/tools/h2agent_features_ui_check.mjs --base <url> --user <user> --password <password>`
  - 验证插件页单行双开关、`/learning` 三态（仅记忆/双开/仅技能）、403 与导航显隐、四个技能区块、桌面与 390px 移动端；
  - 1920px 下 `/learning` 与 `/plugins` 内容宽度/位置一致；「整理最近会话」操作按钮在长标题下保持单行不收缩；
  - 截图输出到 `--shot-dir`（默认临时目录）。
- 运行依赖：h2agent 内置插件需同步到用户 profile；页面与 API 的开关判断直接读取工作区 `features.json`。
- 输入框目标/任务回归：`node tests/tools/h2agent_goal_todo_ui_check.mjs --base <url> --user admin --password <password>`；
  使用合成 `goal.change`/`todo.write` 事件验证输入框可见、目标条（含完成态）、任务清单在后续 `turn.start` 后保留、折叠交互与无 JS 错误；脚本会创建并删除临时会话。
