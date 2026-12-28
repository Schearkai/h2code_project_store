# h2agent 长任务运行时（Long-Run）协议与使用指南

> 适用版本：**h2agent 0.17.0**（2026-12-27）。代码：`admin/longrun/`、`bin/h2longrun`、`http/api/longrun.py`；变更记录见 [README.md §87](../README.md#87-长任务运行时持久等待唤醒检查点预算与自加时后台-watchdog2026-12-27h2agent-0170)。
>
> 长任务运行时让 agent 可以**登记持久等待并结束本轮**（不再在 bash 里 `sleep`/轮询），由后台调度器在条件满足或超时后通过 Bridge **唤醒**会话/子代理继续；等待、检查点、预算、确认与任务状态全部落 SQLite，重启后可恢复。系统指引由 `admin/longrun/guidance.py` 生成，经 `admin/bridge/patches.py` 的 `h2agent-subagent-guidance` 注入**每个根会话与子代理**的系统提示，因此 agent 无需手工记忆协议。
>
> 相关文档：[README.md §86](../README.md#86-子代理递归统计运行中输入嵌套与自动化加时2026-12-27h2agent-0167guard-0124cot-translation-011)（自动化超时/加时、子代理）、[docs/API.md](API.md)（通用 API）、[docs/LEARNING.md](LEARNING.md)（学习插件）。

## 1. 设计目标与非目标

**目标**
- **持久等待**：按时间、后台 job、子代理、文件、外部事件、人工确认等待；条件、截止时间与结果都在 SQLite，进程重启不丢。
- **可恢复唤醒**：等待满足/超时后由调度器构造中文唤醒提示（任务目标、等待结果、最新检查点、goal/todo 摘要、预算余量），通过 Bridge 启动根会话或给子代理投递消息；等待期间不占用模型/不产生 token。
- **里程碑与恢复基准**：检查点（checkpoint）持久保存进度/下一步/阻塞点，唤醒时作为恢复基准；受数量上限保护。
- **预算与治理**：默认**不限制墙钟时间与 token**（可 UI/API 配置时间预算、token 上限、加时步长/上限、最大唤醒次数、无进展阈值）；到点仍有活跃工作时自动加时，耗尽上限进入人工批准；agent 可自助 `extend`，也可请求 `wait --confirm` 人工确认。
- **防失控**：最大等待时长（默认 7 天）、条件等待默认 24h 超时、唤醒次数上限、连续无进展停滞、后台工作 watchdog、请求大小/检查点数量上限、审计与可选 webhook 通知。
- **与自动化兼容**：自动化会话的 `extend` 自动路由到既有 automation extensions 协议；自动化 runner 的超时/加时逻辑不变。

**非目标**
- 不是分布式任务队列/跨机调度：单 h2agent 进程内单例调度线程；不做工作流编排或任意命令执行。
- 不替代 DSH/guard 的工具审批：`wait --confirm` 是任务级人工确认，不绕过工具/文件/命令审批。
- 不保证模型一定按指引行动：指引要求等待前写检查点并结束本轮；服务端记录进度并做无进展/唤醒上限保护，但不会替模型生成业务产出。

## 2. 核心概念与生命周期

| 概念 | 说明 |
|---|---|
| **长任务（task）** | 每个根 DSH 会话至多一条 `longrun_tasks` 记录（`session_id` 主键）；包含 owner/role、mode（`normal`/`automation`）、status、objective、预算字段、wake_count、no_progress、last_wake_*、metadata、hook_token、时间戳。子代理不单独建任务，归入根会话任务。 |
| **等待（wait）** | `longrun_waits`：一个代理（根 `agent_id=""` 或子代理 `agent_id=<child DSH session id>`）同一时刻只保留一个活跃等待；新等待会把同代理的旧活跃等待置为 `superseded`。kind：`time/job/subagent/file/event/confirm`；状态：`waiting/woken/cancelled/expired/superseded`。 |
| **检查点（checkpoint）** | `longrun_checkpoints`：name、content（≤20000 字符）、data、agent_id、created_at；默认保留最近 100 个（超出裁剪最旧）。 |
| **请求（request）** | CLI 向 `.h2/longrun/requests/<DSH_SESSION_ID>/<lr-id>.json` 原子写入的动作文件（wait/checkpoint/done/extend/cancel/signal/pause/resume）；调度器消费并登记到 `longrun_requests`（按请求 id 幂等去重），处理后删除文件。 |
| **信号（signal）** | `longrun_signals`：key → payload；`wait --event <key>`、`wait --confirm`（key=`confirm:<wait_id>`）与外部 `signal`/API `signal` 通过它触发；匹配会话且被等待评估时**消费（删除）**。 |
| **请求收件箱** | `.h2/longrun/requests/`，按 DSH session id 分目录；调度器每 tick 扫描 `*/*.json`，跳过点文件。 |

**任务状态（`longrun_tasks.status`）**

| 状态 | 含义 | 进入条件 / 后续 |
|---|---|---|
| `active` | 运行中/无活跃等待 | 任务创建；等待取消且无其他等待；`resume`/`approve`；唤醒开始新轮次 |
| `waiting` | 等待中（等条件/确认/超时） | 登记等待；`resume`/`approve` 时有活跃等待；等待被取消后若仍有其他等待保持 waiting |
| `needs_approval` | 需人工批准 | 时间预算到期且无活跃工作或加时上限耗尽；token 预算达上限；唤醒次数达 `max_wakes`；人工审批通过（`approve`：`seconds` 或 `unlimited`）后回到 `waiting/active` 并重置 `wake_count=0` |
| `stalled` | 连续唤醒无进展 | 连续 `no_progress_limit` 次唤醒没有新检查点/目标变化/新进度；人工 `approve`/`resume` 或新 checkpoint 可恢复 |
| `paused` | 人工/agent 暂停唤醒 | `pause`；`resume` 恢复；暂停期间不评估/唤醒等待 |
| `completed` | 任务完成 | 根代理/人工 `done`；或 DSH goal `phase=complete` 时调度器自动收尾（`source="goal"`）；取消未完成等待；发 `longrun.completed` |
| `cancelled` | 任务取消 | 人工/agent `cancel` 或 API `cancel`；取消等待；发 `longrun.cancelled` |

**一次典型长任务**
1. 根代理（或子代理）运行里程碑：`h2longrun checkpoint --name "step-1" --text "..."`（调度器写检查点、刷新 `last_progress_at`、清 `no_progress`）。
2. 需要等待（时间/job/子代理/文件/事件/确认）：`h2longrun wait ... --reason "..."` 写请求文件，然后**结束本轮**（不 sleep/不轮询）。调度器消费请求 → 写等待记录 + `longrun.wait` 事件 + 任务状态 `waiting`；当前轮结束后 Bridge 空闲，等待不消耗模型。
3. 条件满足/超时：调度器写 `longrun.wake`，唤醒根会话（或给子代理队列投递），等待置 `woken`、任务 `active`、`wake_count+1`，唤醒提示包含目标、等待结果、最新检查点、goal/todo 摘要与预算提示。
4. 代理从检查点继续；需要时可 `extend`/再次 `wait`；全部完成后 `h2longrun done --summary "..."`（根 done 结束任务并取消未完成等待）。
5. 人工可在 UI/API 查看状态、立即唤醒、取消等待、暂停/恢复、加时、批准、写检查点、设置预算/目标或直接 done/cancel；删除会话会清理该会话的长任务数据与请求目录。

> 子代理 `done` **不会**结束根任务：仅记录一次“子代理完成”检查点事件（见 §11、§14）。

## 3. 快速上手

**代理侧（注入指引已给出路径，`DSH_SESSION_ID` 自动识别）**

```bash
CLI=./bin/h2longrun
# 里程碑
python3 "$CLI" checkpoint --name "render" --text "已完成 A/B；下一步渲染 C；阻塞：等待队列"
# 等待 1 小时；写完后直接结束本轮
python3 "$CLI" wait --seconds 3600 --reason "等待渲染队列完成"
# 被唤醒后继续…最后：
python3 "$CLI" done --summary "全部完成：产物在 out/final.mp4"
```

**人工/脚本侧（真实 HTTP API，见 §15）**

```bash
# 登录（sys 账号；E2E 默认 auto/<password>）
curl -c ./tmp/h2.cookie -H "Content-Type: application/json" -H "Origin: http://127.0.0.1:5890" \
  -d "{\"username\":\"auto\",\"password\":\"<password>\"}" http://127.0.0.1:5890/api/login
# 查看某会话长任务
curl -b ./tmp/h2.cookie "http://127.0.0.1:5890/api/longrun?session_id=session-xxxx"
# 人工确认（wait --confirm 的等待）
curl -b ./tmp/h2.cookie -H "Content-Type: application/json" -H "Origin: http://127.0.0.1:5890" \
  -d "{\"action\":\"signal\",\"session_id\":\"session-xxxx\",\"wait_id\":\"wait-xxxx\"}" \
  http://127.0.0.1:5890/api/longrun
```

## 4. CLI 参考（`bin/h2longrun`）

- 启动器：`./bin/h2longrun` → `admin/longrun/cli.py`。推荐用 `python3 <project>/bin/h2longrun` 调用（Windows 同理）。
- **会话识别**：默认读环境变量 `DSH_SESSION_ID`（DSH 注入 bash；根或子代理的 DSH session id 均可）；也可全局传 `--session-id <sid>` 或设置 `DSH_SESSION_ID`。外部脚本建议 `--session-id`。
- **.h2 定位**：默认脚本所在项目（`./.h2`）；`--home <project 或 .h2 目录>` 或 `H2AGENT_HOME` 可覆盖。
- **写请求**：除 `status` 外，CLI 只向 `.h2/longrun/requests/<DSH_SESSION_ID>/lr-<16hex>.json` 原子写入 `{"id","session_id","agent_id","action","payload","created_at","source":"cli"}`，不直接改数据库；`--dry-run` 只打印请求内容。调度器消费后返回结果记录在 `longrun_requests`（错误写 `longrun.request_error` 事件）。
- **退出码**：成功写请求/status 输出为 0；参数错误/IO 错误为 2（stderr JSON `{"ok":false,"error":"..."}`）。
- **status**：只读打开 `h2agent.sqlite3`（`mode=ro`），输出 JSON `{ok,session_id,task,waits(最近30),checkpoints(最近20),server_now}`；不消费请求、不改状态。

| 子命令 | 关键参数 | 行为 |
|---|---|---|
| `wait` | 七选一：`--seconds N` / `--until ISO或epoch` / `--job ID或all` / `--subagent ID[,ID]或all` / `--file PATH [--file-mode changed/exists/created/deleted]` / `--event KEY` / `--confirm`；必填 `--reason`；可选 `--timeout N`、`--objective "..."`、`--dry-run` | 登记持久等待；一次只能选一个条件；新等待取代同一代理的旧活跃等待。写完后 agent 应结束本轮。 |
| `checkpoint` | `--name`；`--text "..."` 或 `--file PATH`（`--text -` 读 stdin）；`--data <json>` | 写检查点（正文 ≤20000 字符）、裁剪到最近 100 个、刷新进度；等待前/每个里程碑应写。 |
| `done` | `--summary "..."` | 根代理：取消未完成等待、任务 completed、发 `longrun.completed`；子代理：记录“子代理完成”检查点事件，不结束根任务。 |
| `extend` | `--seconds N`（默认 600）、`--reason "..."` | 申请加时：有运行中的自动化 run → 写入 `.h2/automations/extensions/<run_id>.json`（60–3600s）；否则按长任务预算加时（受 `max_extend_seconds` 上限约束；未启用预算时返回“无上限/无需加时”）。 |
| `cancel` | `--wait-id ID`（可省略） | 取消当前代理的活跃等待（不结束任务）；取消后无其他活跃等待则任务回 active。 |
| `signal` | `--key KEY`；`--payload <json>` | 写入外部信号，满足 `--event KEY` 的等待（信号被消费一次）。 |
| `pause` / `resume` | `--reason "..."` | 暂停/恢复任务唤醒（等待保留；paused 时不唤醒）。 |
| `status` | `--json`（默认即 JSON） | 只读查看当前会话任务/等待/检查点快照。 |

> CLI 只做基础参数校验；等待上限/路径/条件是否有效由调度器 `_build_wait` 与 `waits` 校验；非法请求记入 `longrun_requests`（error）并写 `longrun.request_error` 事件，agent 可用 `status` 或事件排查。

## 5. 等待条件（wait kinds）

| kind | CLI | 触发条件 | 默认超时 | 备注 |
|---|---|---|---|---|
| `time` | `--seconds N` 或 `--until ISO/epoch` | `wake_at <= now`（秒数从请求处理时算；`--until` 过去时间按 now+0.5s） | 即 `wake_at` | 上限 7 天（超过被夹取并标 `spec.clamped`）；`--seconds` 需 >0。 |
| `job` | `--job <jobId>` 或 `--job all` | 该等待所属代理作用域内匹配的 `job.registered` 都出现 `job.settled`（指定 id 全部结算；`all` 为当前已登记 job 全结算） | 24h（可用 `--timeout`） | 从会话事件 `job.registered/job.settled` 计算；按 `agentSessionId` 对齐等待代理；结果含 job 状态/输出摘要；找不到 job 不会触发，最终超时唤醒。 |
| `subagent` | `--subagent <agentSessionId[,..]>` 或 `--subagent all` | 目标子代理全部到达终态（`subagent.status` 非 running 或 `subagent.turn.end`），且目标及其子树没有活跃 longrun 等待 | 24h（可用 `--timeout`） | `all` = 当前代理的所有后代（按 `subagent.start.parentSessionId` 链）；等待器为根时 `all` 覆盖所有后代，为子代理时只覆盖其后代。 |
| `file` | `--file PATH [--file-mode changed/exists/created/deleted]` | 仅 stat 元数据（不读内容）：`exists` 存在；`changed` 与登记时基线比较（大小/mtime_ns/ino/is_dir/存在性变化）；`created` 登记时不存在→现在存在；`deleted` 登记时存在→现在不存在 | 24h（可用 `--timeout`） | 相对路径基于会话 `workspace_path`（缺失回退用户工作区/cwd）；绝对路径按原样；路径错误会一直不触发直至超时。 |
| `event` | `--event KEY` | 存在匹配会话（`session_id` 为空或相同）的信号 `KEY`，评估时命中并**消费** | 24h（可用 `--timeout`） | 外部进程用 `signal --key KEY [--payload JSON]` 或 API signal 触发；payload 进入唤醒提示/结果。 |
| `confirm` | `--confirm` | 人工确认：信号 key `confirm:<wait_id>`（或 `spec.key`）命中并消费 | 24h（可用 `--timeout`） | 人工在 UI 或 API 用 `{"action":"signal","session_id":SID,"wait_id":WAIT_ID}`（可带 `payload`）；`wait.human=true`。**不要用 `approve`**（`approve` 用于预算 `needs_approval`）。 |

**通用规则**
- **一个代理一个活跃等待**：新 `wait` 会把同 `agent_id`（根为 `""`、子代理为其 DSH session id）的旧活跃等待置 `superseded` 并写 `longrun.wait.cancelled`（reason=`superseded`）。不同代理（根与各子代理）的等待可并存。
- **超时兜底**：条件等待未命中且到 `timeout_at` → 仍会唤醒（`expired=true`，结果含 `timeout:true`/原因），让 agent 判断继续等待、改条件或放弃。time 等待没有额外 `timeout`，`wake_at` 即超时。
- **强制唤醒**：API `wake_now`（需 `wait_id`）设置 `spec.force_wake=true`，下一 tick 立即触发（任务处于 paused/needs_approval/stalled 时应先 `resume`/`approve`；否则不会唤醒）。
- **等待/唤醒的前提**：会话行存在、任务未结束/未暂停/未需批准/未停滞、Bridge 当前不在运行（`bridge.is_running(root)` 为 false）、调度线程运行中。若 agent 还在同一轮中（等待请求刚被消费但桥仍在跑），调度器会等本轮结束再唤醒。
- **唤醒失败重试**：根唤醒 `bridge.start_run` 失败最多重试 3 次；子代理 `AgentService.message` 失败最多 3 次；超过后等待取消并写 `longrun.request_error`。
- **等待上限**：`max_wait_seconds` 默认 7 天；条件等待默认 24h 超时。`--timeout` 会按 7 天上限夹取。
- **取消**：`cancel --wait-id` 或 API `cancel_wait` 把等待置 `cancelled`；`done`/`cancel`（任务级）会把未完成等待置 `superseded`/`cancelled`。
- **等待类型优先级**：一次只能选一个条件；`--job`/`--subagent`/`--file`/`--event`/`--confirm` 都可配 `--timeout`；`--seconds` 与 `--until` 互斥。

## 6. 检查点（checkpoint）

- 用途：记录“已完成/下一步/阻塞点/关键产物路径”，作为唤醒后的恢复基准；指引要求**等待前和每个里程碑都写**。
- 写入方式：CLI `checkpoint --name ... --text ...`（`--text -` 读 stdin，`--file` 读文件，`--data` 附 JSON）；人工可 API `checkpoint`；`delete_checkpoint` 删除指定检查点。
- 限制：正文最多 20000 字符；name 200；默认保留最近 100 个（`checkpoints_prune` 删最旧）；超长截断。
- 效果：写检查点会刷新任务 `last_progress_at` 并清 `no_progress`；子代理写检查点时记录 `agent_id`。唤醒提示会带**最新检查点**（截断 3000 字符）以及 goal/todo 摘要。
- 服务端不强制“wait 前必须有检查点”（指引约束）；无检查点也可等待，但无进展判定会把“连续唤醒无新检查点/目标变化/新进度”计为无进展（见 §9）。

## 7. 唤醒与继续

- **谁唤醒**：后台单例 `LongRunScheduler`（h2agent 启动时 `get_scheduler(ctx).start(ctx)`，停止时 `stop(ctx)`；tick 默认 0.5s）每 tick 依次处理：消费请求文件 → 预算检查 → 评估活跃等待 → 后台 watchdog。
- **根会话唤醒**：写入 `longrun.wake` 事件 → `Bridge.start_run(ctx, owner, role, session_id, {"text": wake_prompt, "unattended": True})` → 等待置 `woken`（记录 result/woken_at）→ 任务 `active`、`wake_count+1`、`last_wake_at`、`last_wake_checkpoint_at`、`last_wake_goal_rev`、`no_progress=0`、清 pause/approval reason。唤醒是新的系统轮次（不是用户消息）。
- **子代理唤醒**：等待记录带 `agent_id` 时，调度器通过 `AgentService.message(..., delivery="queue")` 向子代理续聊并写 `longrun.wake`（`source:"child"`、`agentId`）；不唤醒根会话。
- **唤醒提示内容**（`waits.build_wake_prompt` / 调度器兜底）：任务目标、等待原因与类型、等待结果或超时标记、最新检查点（恢复基准）、当前 goal（objective/phase/blockers）与 todo 列表（最多 12 条）、预算/唤醒次数余量、继续步骤（先核对检查点/产物/后台 job/子代理，不重复工作；继续未完成步骤；还需等待则先 checkpoint 再 wait，不要轮询/长 sleep；需要预算用 extend；需要人确认用 wait --confirm；完成后 done）、CLI 路径与协议提示。
- **唤醒前限制**（`_check_wake_limits`）：见 §9（max_wakes、无进展）；任务处于 paused/needs_approval/stalled/completed/cancelled 时跳过等待唤醒。
- **状态同步**：等待被唤醒后任务为 `active`；当新等待登记/取消时，`_sync_status_after_waits` 在无其他活跃等待时回 `active`（不覆盖 paused/needs_approval/stalled）。
- **恢复输入**：agent 被唤醒后仍可继续用普通工具/CLI；如需再次等待，必须重新 `checkpoint` + `wait`（每次等待只触发一次）。
- **DSH goal 自动轮与 wait 并存（重要）**：若会话同时有 DSH goal，目标轮可能在 wait 尚未到期时被 DSH 自动启动一轮（实测 15s wait 期间目标轮约 5.7s 启动、12.9s 结束，wait 于 20.6s 才唤醒）；**不要把“目标轮自动启动”当成 wait 到期或唤醒**。若目标轮把 goal 置 `phase=complete`，调度器下一 tick 会取消未完成等待（`superseded`，reason=`目标已完成`）、把长任务置 `completed` 并写 `longrun.completed{summary:"DSH goal 已完成；长任务自动收尾",source:"goal"}`，不再重复唤醒。长等待建议：先写检查点/objective；必要时先 `pause` 长任务或暂停/结束 goal；或改用较短等待分段。

## 8. 预算、自动加时与人工批准

**默认：不限制墙钟时间与 token**（任务创建时 `budget_enabled=0`、`base_seconds=0`、`deadline_at=0`、`token_limit=0`；`extend_seconds` 默认 600、`max_extend_seconds` 默认 86400、`max_wakes` 200、`no_progress_limit` 3；均可由环境变量改默认，见 §16）。

**设置（UI 或 API `set_budget`）**
- 字段：`base_seconds`（>0 启用时间预算，`deadline_at=now+base`、`extended_seconds=0`；0 关闭时间预算）、`extend_seconds`（自动/自助加时步长，1–604800，默认 600）、`max_extend_seconds`（总加时上限，0–30 天；**0 表示不设总上限**）、`token_limit`（>0 启用 token 预算；0 不限制）、`max_wakes`、`no_progress_limit`。
- 不能修改已 `paused/completed/cancelled` 任务的预算；`set_budget` 会清 `approval_reason`/`no_progress` 并按活跃等待把状态置 `waiting/active`。写入 `longrun.budget` 事件与审计 `longrun.budget`。
- UI（长任务抽屉/设置）与 API 均可设置；自动化会话也可用同一 API（但 `extend` 路由见 §14）。

**到期行为（调度器每 tick 的预算检查，先于等待评估）**
1. **token 预算**：若 `token_limit>0` 且任务开始后 `assistant.usage`+`subagent.usage` 的 `totalTokens` 累计 ≥ 上限 → 任务 `needs_approval`（reason=`token_limit`），写 `longrun.needs_approval` 与通知事件，暂停唤醒。
2. **时间预算**：`deadline_at` 到期：
   - 若仍有**活跃工作**（Bridge 正在运行 / 存在活跃等待 / 会话事件中仍有未结算 `job.registered`）且剩余总加时 > 0 → **自动加时**：增加 `min(extend_seconds, remaining)` 到 deadline 与 `extended_seconds`，写入 `longrun.extend`（`source:"auto"`）与 `longrun.budget`；任务继续。活跃等待（如等待后台 job/时间）本身就算活跃工作，因此“到点还在等”会先自动加时。
   - 否则（无活跃工作，或总加时已耗尽）→ 任务 `needs_approval`（`approval_reason` 说明“到点无活跃工作/总加时已达上限”），写 `longrun.needs_approval`（reason=`deadline`）与 `longrun.notify`；暂停唤醒，直到人工批准/加时/调预算。
   - 若 `max_extend_seconds=0`（总加时无上限）且仍有活跃工作，则按 `extend_seconds` 持续自动加时。
3. **人工批准（`approve`）**：`{"action":"approve","session_id":SID,"seconds":N}` 或 `{"unlimited":true}`：
   - `seconds`：`_apply_extend(source="human_approval", approve=True, human_cap_override=True)`；**deadline 从批准时刻起算**（`deadline = now + seconds`，避免旧 deadline 已过期导致批准后立刻再次到期），且**人工批准不受总加时上限限制**（必要时抬高 `max_extend_seconds`）；状态回 `waiting`（有活跃等待）或 `active`，清 `approval_reason`/`no_progress`，并重置 `wake_count=0`（开启新的唤醒额度周期）；写 `longrun.extend`（`source:"human_approval"`、`approved:true`）、`longrun.resumed`、审计 `longrun.approve`。
   - `unlimited`：关闭时间预算（`budget_enabled=0`、`base_seconds=0`、`deadline_at=0`），状态回 waiting/active 并重置 `wake_count=0`；写 `longrun.extend{unlimited:true}`。
   - 审批后若等待已到期，下一 tick 会唤醒；若仍在等待期内，到点再唤醒。
4. **自助/人工加时（`extend`）**：
   - agent `h2longrun extend --seconds N --reason ...`：有运行中的自动化 run → 路由到 automation extensions（见 §14）；普通任务未启用时间预算 → 返回“无上限/无需加时”（`granted_seconds:0`）；启用预算 → 在上限内追加（受 `max_extend_seconds - extended_seconds` 限制；超上限部分裁剪并标记 `capped`；若 `granted<=0` 返回“已达总加时上限”）。若申请被拒（`granted<=0`/已达总上限），记录 `longrun.extend{rejected:true,capped:true}`，任务非 needs_approval/paused/stalled 时转 `needs_approval`（reason=`agent_extend_cap`），等待人工批准或提高上限。
   - 人工 API `{"action":"extend","session_id":SID,"seconds":N,"reason":"..."}`：默认也受上限约束（`granted` 可被裁剪；`capped` 时若完全无额度返回 400）；`override:true` 可绕过总上限（审计 `longrun.extend`）。
   - 每次成功加时写 `longrun.extend` + `longrun.budget` 事件与审计；失败/裁剪有对应返回/事件。
5. **唤醒次数上限与重置**：`wake_count >= max_wakes` 时在下一唤醒尝试进入 `needs_approval`（reason=`max_wakes`，写 `longrun.needs_approval` + 通知）。恢复方式：`approve`（`seconds` 或 `unlimited`）会重置 `wake_count=0` 并清 `no_progress`；`resume` 在 `wake_count >= max_wakes` 时也重置为 0；`set_budget` 同样重置 `wake_count=0`；也可用 `set_budget` 提高 `max_wakes` 上限。人工批准/恢复后下一 tick 会重新评估等待并在满足时唤醒。

> 预算与 token 数字均为任务运行时基于本地事件的估算/治理口径，不是账单；token 统计与 `/api/usage` 同源（`assistant.usage`+`subagent.usage` 的 `totalTokens`，任务开始时间之后）。

## 9. 无进展、唤醒上限与停滞

- **进度判定**（每次根唤醒前，若 `wake_count>0`）：比较本次与上次唤醒基准——最新检查点时间 `> last_wake_checkpoint_at`、或 goal/todo 联合 `revision` 变化、或 `last_progress_at > last_wake_at`，任一成立即“有进展”，重置 `no_progress=0`；否则 `no_progress+1`。
- **停滞**：`no_progress >= no_progress_limit`（默认 3）→ 任务 `stalled`、写 `longrun.stalled` + `longrun.notify`，不再自动唤醒；人工 `approve`/`resume` 可恢复（清 `no_progress`，按活跃等待回 waiting/active）；或在恢复后写新检查点。
- **唤醒上限**：`max_wakes`（默认 200）触发 `needs_approval`（见 §8）；`approve`、`resume`（`wake_count>=max_wakes` 时）、`set_budget` 会重置 `wake_count=0`。
- **唤醒失败**：根 `start_run`/子代理 `message` 失败最多重试 3 次（记录 `attempts/error`）；第 3 次失败取消等待并写 `longrun.request_error`；下一次等待/人工可再次尝试。
- **通知**：`_notify` 写 `longrun.notify` 事件（title/detail/hookToken/at）；若设置 `H2AGENT_LONGRUN_NOTIFY_WEBHOOK`，另外 POST JSON `{session_id,title,detail,hook_token,at}`（2.5s 超时，失败不影响调度）。`hook_token` 是任务创建时的随机串，用于通知关联（不是会话鉴权凭证；仍按敏感元数据处理）。

## 10. 人工确认（wait --confirm）

- 代理执行 `h2longrun wait --confirm --reason "需要人工确认发布/扣费/删除" --timeout 86400` 后结束本轮；等待 `kind=confirm`、`human=true`、`signal_key=confirm:<wait_id>`。
- 人工在 UI 或 API 确认：`POST /api/longrun {"action":"signal","session_id":SID,"wait_id":WAIT_ID,"payload":{"decision":"approved","note":"..."}}`（等价于向 `confirm:<wait_id>` 写信号；也支持 `key` 直接指定）。API `signal` 写 `longrun.signal{source:"human"}`；下一 tick 评估消费信号 → 唤醒（`longrun.wake`），结果含 `confirmed:true`、`decision`、`payload` 与摘要“人工确认已收到（decision）”。
- 拒绝/改期：可在 payload 里传 `decision:"rejected"` 或任意文本，由 agent 在唤醒提示中读取并决定；也可直接取消等待（`cancel_wait`）或任务（`cancel`）。
- 超时未确认：到 `timeout_at` 后按超时唤醒（`expired=true`，结果摘要“等待超时”），agent 自行决定；不会无限挂起。
- **与工具审批的区别**：`wait --confirm` 不触发 guard 审批流，也不授予任何文件/命令权限；工具调用仍受 `h2agent-guard` 与权限模式约束。

## 11. 后台工作 watchdog

- 目的：非自动化会话的一轮 `run` 正常结束（`run.end`）时，若事件里仍有未结算的后台 job 或运行中的子代理（常见于工具超时转后台/子代理仍在跑），不要让任务静默结束——watchdog 会补发继续提示。
- 触发（`admin/longrun/watchdog.py`；调度器仍保留模块缺失兜底）：每 tick 扫描最近 40 个 `idle` 会话；要求：最后事件为 `run.end`（其后无 `run.start`），结束时间在 `watchdog_lookback_seconds`（默认 1800s）内且距今 ≥ `watchdog_delay_seconds`（默认 3s）；Bridge 空闲、**无活跃 longrun 等待**、无 `auto_resumes`；非自动化模式且该会话无 `automation_runs` 记录（有自动化运行历史即跳过）；存在未结算 `job.registered` 或 running 子代理；`watchdog_count < watchdog_max`（默认 2，0 关闭）；同一“job/子代理集合”引用去重（`watchdog_ref`）。
- 动作：`Bridge.start_run(unattended=True)` 发送 watchdog 继续提示（列出未结算 job/运行中子代理：有 job 时建议 `job_output(wait:true)` 或先 checkpoint 再 `wait --job <id>`；仅子代理时建议 `wait --subagent <id|all>`，检查产物后推进，完成则 checkpoint/done）；写 `longrun.watchdog{jobs,reason}` 事件；`mark_watchdog_sent` 增加 `watchdog_count`、记录 `watchdog_ref`、刷新 `last_progress_at`（无 longrun 任务时按会话创建 normal 任务）；超过 `watchdog_max` 或已有等待/自动续跑时不再补发。
- 与等待配合：只要登记了等待（如 `wait --job`/`wait --subagent`），watchdog 不再补发；等待唤醒是首选路径。watchdog 是“忘记登记等待”的兜底，不应作为常态轮询手段；`H2AGENT_LONGRUN_WATCHDOG_MAX=0` 可关闭。

## 12. 暂停、恢复、取消、完成与删除

- **暂停/恢复**：CLI `pause`/`resume --reason ...` 或 API `pause`/`resume`。paused 期间不评估/唤醒等待（等待保持 active/waiting 状态）；恢复时若有活跃等待回 `waiting`，否则 `active`；写 `longrun.paused`/`longrun.resumed` 事件（带 reason）；不取消等待。
- **取消等待**：CLI `cancel [--wait-id]` 或 API `cancel_wait {wait_id?, reason?}`：取消该代理（或指定 wait）的活跃等待，写 `longrun.wait.cancelled`；无其他活跃等待则任务回 active；不结束任务。
- **完成**：根代理/人工 `done {summary}`：取消所有未完成等待（superseded）、任务 `completed`、写 `longrun.completed{summary,source}`、审计 `longrun.done`；**子代理 `done`** 仅写一条名为“子代理完成”的 `longrun.checkpoint` 事件，不结束根任务。API `done` 与 CLI 同效；完成后仍可读状态/检查点。**DSH goal 自动收尾**：当会话 goal 达到 `phase=complete` 时，调度器下一 tick 取消未完成等待（superseded，reason=`目标已完成`）、任务 `completed`、写 `longrun.completed{summary:"DSH goal 已完成；长任务自动收尾",source:"goal"}`（不再唤醒）；见 §7。
- **取消任务**：API `cancel {reason?}`（或子代理 CLI `cancel` 仅取消等待）；任务 `cancelled`、取消等待、写 `longrun.cancelled{reason}`、审计 `longrun.cancel`。
- **删除会话**：`POST /api/sessions {action:"delete", id}` 会 `bridge.stop_session`、清理 auto_resumes、`longrun.store.purge_session`（删除该 session 的 tasks/waits/checkpoints/requests 行）并删除 `.h2/longrun/requests/<sid>/` 目录，随后删除会话事件/会话行；因此删除临时会话后长任务数据与请求目录一并清除（E2E 会核对）。

## 13. 重启恢复与持久化

- **持久化位置**：任务/等待/检查点/请求/信号在 `h2agent.sqlite3` 的 `longrun_*` 表（`store.ensure_schema` 幂等建表）；请求文件在 `.h2/longrun/requests/<sid>/`；事件在 `session_events`（`longrun.*`）。
- **审批语义（长任务唤醒）**：长任务唤醒的 Bridge run 使用 `unattended=False`（常规审批）：`danger-full-access` 下非核心操作自动允许（无需人工点击；含 Computer Use 桌面动作、内联脚本、插件/终端类守卫问询——0.17.2 起只有真正命中 h2code/h2agent 核心才按核心处理）；`h2code`/`h2agent` 核心路径、核心文件与其他安全级别/越界操作会写 `approval.request` 并暂停等待人工审批（不会像自动化无人值守 run 那样自动拒绝）；自动化 runner 自身仍按原无人值守策略（完全权限非核心自动同意、核心自动拒绝；工作区内修改等非完全权限的 CUA/越界问询仍自动拒绝）；子代理核心写入仍为 DSH 委派 fail-closed。`--confirm` 与预算 `approve` 是显式人工确认，不受本条影响。实机验证（2026-12-27）：完全权限非核心写 `/tmp` 无审批事件即可完成；核心路径写生成 pending `write/core` 审批、不自动拒绝、不写文件；删除会话后取消清理。
- **启动/停止**：`H2Agent.on_start` 启动 `LongRunScheduler`（在 bridge/自动化/learning 启动附近，异常不阻塞 UI），`on_stop` 先停自动化调度器再停长任务调度器（等待/任务保留，不丢数据）。`init.py reload h2agent` 会走 stop→start。
- **重启后行为**：
  - 活跃等待仍在 `longrun_waits`：重启后调度器继续按 `wake_at/timeout_at` 评估；若等待在停机期间已到期，恢复后下一 tick 会立即唤醒（`expired=true` 或正常触发），任务状态/检查点/唤醒计数从 DB 恢复。
  - 重启前正在运行的一轮（模型/工具进程）不会续跑：Bridge 已结束；DSH 会话在下次唤醒/发消息时冷恢复/续聊；重启期间正在执行的 bash/工具进程是否保留取决于 DSH/后台 job（长任务等待优先用 job/时间条件，不假设进程跨重启存活）。
  - 重启前已写入但未消费的请求文件仍在收件箱，启动后会被消费（`longrun_requests` 按 id 幂等去重）。
  - 计划中但尚未满足的条件（file 基线、job 事件、signal）按持久状态继续评估；file 基线在请求处理时写入 `spec.baseline`，重启不丢。
- **E2E 重启验证**：`tests/tools/h2agent_longrun_e2e.py --cases restart` 在等待已登记、会话 idle 时执行 `python3 init.py reload h2agent`，等待服务恢复后验证检查点/等待仍在、收到 `longrun.wake`、继续 done；运行前检查自动化 runs 与其他活跃长任务为空（`--force-restart` 可跳过该保护；脚本启动前也会检查其他活跃长任务）。

## 14. 父子代理与自动化

**父子代理**
- 指引注入到所有根会话与子代理；子代理 bash 里 `DSH_SESSION_ID` 是子代理自己的 DSH session id，CLI 据此写请求。调度器 `_resolve_root`：若 session id 是 `sessions.id`（根）直接命中；否则从 `subagent.start`/`subagent.catalog` 事件反查根会话行。根会话任务唯一（`longrun_tasks.session_id`），子代理不单独建任务。
- `agent_id`：请求 raw sid 等于 root → `agent_id=""`；否则 `agent_id=<子代理 DSH id>`。等待、检查点、完成事件都带 `agentId`。
- 等待/唤醒：根等待 `agent_id=""`，子代理等待 `agent_id=child`；两者可并存；同代理新等待取代旧等待。子代理等待满足时通过 `AgentService.message(..., delivery="queue")` 唤醒子代理，不唤醒根会话；根等待唤醒根会话。`wait --subagent <id|all>` 可从根/子代理等待后代完成（`all` 按 parentSessionId 链判断后代，排除目标子树中仍有活跃 longrun 等待的）；`wait --job` 按 `agentSessionId` 对齐等待代理。
- 检查点按根会话保存（带 `agent_id`）；唤醒提示取根会话最新检查点；子代理完成只记“子代理完成”检查点，不改变根任务状态；根任务 `done` 才 completed。
- **限制/注意**：一个代理同一时刻一个等待；子代理被唤醒后仍需按指引检查点/等待/完成；父代理不要用轮询等待子代理，用 `wait --subagent`。

**自动化会话**
- 创建任务时若该会话存在 `automation_runs.status="running"`，任务 `mode="automation"`；状态/唤醒提示会提示自动化模式。
- **加时路由**：自动化会话内 agent 执行 `h2longrun extend` 或 scheduler `_extend` 检测到运行中的自动化 run → 写 `.h2/automations/extensions/<run_id>.json`（`{"seconds":60..3600,"reason","source":"agent","session_id","requested_at"}`，与 automation runner 的扩展协议共用），写 `longrun.extend{source:"automation",automation_run_id,...}` 与审计；不直接改长任务时间预算。自动化 runner 的 1800s 超时/自动加时/总上限仍由 `admin/automation` 控制（见 README §86）。
- 自动化会话仍可登记长任务等待/检查点/确认/预算（与普通会话同一套表/API/CLI）；但自动化 run 自身的超时可能先到，建议自动化内长等待与自动化扩展协议配合（或根据任务需要设置合理预算/等待上限）。
- 自动化终态/清理：run 结束/取消/会话删除时由 cleanup/runner 负责；长任务数据随会话删除清理。

## 15. API 参考（`/api/longrun`）

认证与同源校验复用 `/api/sessions`：需登录 Cookie（sys 账号/本机 SSO）或 API Token；POST 需同源 `Origin`；`system` 角色可读写任意会话，普通用户仅自己的会话（服务层 `_session_row` 校验 owner；无权 403、会话不存在 404、参数错误 400）。跨站 POST 返回 403。

**GET `/api/longrun`**
- 无 `session_id`：返回 `{ok, sessions:null, scheduler:<status>, config:<cfg>}`（调度器状态：running/started_at/last_tick_at/last_error/tick_seconds/active_waits/live_tasks/processed_requests/wakes/errors/version）。
- `?session_id=<sid>[&all=1]`：返回 `{ok, session_id, user, role, server_now, task, waits, checkpoints, goal, todo, revision, running, automation_running, config, hook}`。
  - `task`：`longrun_tasks` 字段 + `metadata`、`budget_enabled`、`remaining_seconds`、`tokens_used`、`token_remaining`、`live`；无任务时为 `null`。
  - `waits`：默认「活跃等待 + 最近 12 条非活跃」；`all=1` 返回全部；每条含字段 + `spec`、`result`、`human`、`active`、`signal_key`（event/confirm）。
  - `checkpoints`：最近 30 条（最新在前）；`goal/todo/revision`：从事件摘要（goal.* 与 todo.write）；`running`：Bridge 是否运行；`automation_running`：是否有运行中自动化 run；`config`：当前配置快照；`hook`：`{endpoint:"/api/longrun", action:"signal", note}`。
- 缺失/非法 `session_id` 返回 404/400（不存在的会话 404）。

**POST `/api/longrun`**（`{action, session_id, ...}`；返回 `get_state` + `action`；多数动作在任务不存在时会自动建任务，除 `set_budget` 需任务已存在——先 checkpoint/wait/extend 或先建任务）

| action | 参数 | 说明 |
|---|---|---|
| `wake_now` | `wait_id` | 对活跃等待设置 `force_wake`，下一 tick 立即唤醒（任务 paused/needs_approval/stalled 时需先恢复）。 |
| `cancel_wait` | `wait_id?`, `reason?` | 取消指定或全部活跃等待，写 `longrun.wait.cancelled`，同步任务状态。 |
| `signal` | `wait_id?`, `key?`, `payload?` | 写外部信号；confirm 等待优先用 `wait_id`（映射 `confirm:<wait_id>`）；event 等待用 `key`（或自定义 key）；写 `longrun.signal{source:"human"}`。 |
| `pause` / `resume` | `reason?` | 暂停/恢复唤醒；resume 按活跃等待回 waiting/active；若 `wake_count>=max_wakes` 同时重置 `wake_count=0`；写 paused/resumed 事件。 |
| `extend` | `seconds`, `reason?`, `override?` | 人工加时；默认受 `max_extend_seconds` 约束，`override:true` 绕过；未启用预算时仅记录 extend/budget 不改变 deadline。 |
| `approve` | `seconds?` 或 `unlimited:true` | 批准 `needs_approval`/`stalled`（预算/唤醒上限/停滞）；`seconds` 默认 `max(extend_seconds,600)`、从批准时刻顺延且不受总加时上限限制；`unlimited` 关闭时间预算；恢复 waiting/active、清 `no_progress` 并重置 `wake_count=0`。 |
| `done` | `summary?` | 人工完成根任务：取消等待、completed、`longrun.completed{source:"human"}`。 |
| `cancel` | `reason?` | 取消任务：取消等待、cancelled、`longrun.cancelled`。 |
| `set_budget` | `base_seconds? extend_seconds? max_extend_seconds? token_limit? max_wakes? no_progress_limit?` | 更新预算/治理参数；`base_seconds>0` 启用时间预算并重设 deadline/extended=0；`base_seconds=0` 关闭；`token_limit>0` 会启用 budget_enabled；重置 `wake_count=0`、清 `no_progress`/`approval_reason`；写 `longrun.budget{source:"human"}`。 |
| `set_objective` | `objective` | 设置任务目标并写 `longrun.task{source:"human"}`。 |
| `checkpoint` | `name?`, `text`, `data?` | 人工写检查点；裁剪/进度/事件同 CLI（`source:"human"`）。 |
| `delete_checkpoint` | `checkpoint_id`（或 `id`） | 删除检查点并写 `longrun.checkpoint.deleted`。 |

错误：未登录 401；跨站/无权 403；会话/等待/检查点不存在 404；非法参数 400；内部异常 500（`{"ok":false,"code","message"}`，同其他 h2agent API）。

## 16. 配置项（环境变量；默认见 `admin/longrun/constants.py`）

> 默认值在模块导入时读取环境变量，修改后需重启/重载 h2agent 生效；单任务可用 `set_budget` 覆盖。

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `H2AGENT_LONGRUN_MAX_WAIT_SECONDS` | `604800`（7 天） | 单次等待/加时上限（1–60 天）。 |
| `H2AGENT_LONGRUN_EXTEND_SECONDS` | `600` | 默认自动/自助加时步长。 |
| `H2AGENT_LONGRUN_MAX_EXTEND_SECONDS` | `86400` | 默认任务总加时上限（0=不设上限；30 天上限）。 |
| `H2AGENT_LONGRUN_BUDGET_SECONDS` | `0` | 新任务默认时间预算；0=不限（>0 时任务默认启用并设 deadline）。 |
| `H2AGENT_LONGRUN_TOKEN_LIMIT` | `0` | 新任务默认 token 上限；0=不限。 |
| `H2AGENT_LONGRUN_MAX_WAKES` | `200` | 任务最大唤醒次数。 |
| `H2AGENT_LONGRUN_NO_PROGRESS_LIMIT` | `3` | 连续无进展唤醒次数阈值。 |
| `H2AGENT_LONGRUN_WATCHDOG_MAX` | `2` | 每任务 watchdog 最多补发次数。 |
| `H2AGENT_LONGRUN_MAX_CHECKPOINTS` | `100` | 每会话保留检查点数。 |
| `H2AGENT_LONGRUN_TICK_SECONDS` | `0.5` | 调度器 tick 间隔（0.1–30s）。 |
| `H2AGENT_LONGRUN_WAKE_GRACE_SECONDS` | `5` | 唤醒后宽限（配置项；调度器当前未使用，保留给后续/扩展）。 |
| `H2AGENT_LONGRUN_WATCHDOG_DELAY_SECONDS` | `3` | 轮次结束后多久允许 watchdog 补发。 |
| `H2AGENT_LONGRUN_WATCHDOG_LOOKBACK_SECONDS` | `1800` | watchdog 只回看最近多少秒内结束的 run（30s–7 天）。 |
| `H2AGENT_LONGRUN_HOOK_TTL_SECONDS` | `604800` | hook/通知相关 TTL（配置项，调度器当前未使用）。 |
| `H2AGENT_LONGRUN_NOTIFY_WEBHOOK` | 空 | 可选：需要人工批准/停滞等通知时 POST 的 webhook（含 session_id/title/detail/hook_token/at）。 |

**硬上限**：等待/检查点/摘要文本 ≤20000 字符；reason ≤2000；spec JSON ≤20000（校验用）；事件扫描最近 4000 条；`--seconds`/`--until` 夹取至 `max_wait_seconds`；条件等待默认 24h 超时（`--timeout` 可改，受 7 天上限）；检查点默认 100 个。

## 17. 事件参考（`session_events`，`type` 以 `longrun.` 开头）

| 事件 | 触发 | 主要字段（data） |
|---|---|---|
| `longrun.started` | 首次请求创建任务 | `objective`, `mode` |
| `longrun.wait` | 等待登记 / 人工 force_wake 标记 | `waitId`, `kind`, `reason`, `wakeAt`, `timeoutAt`, `spec`, `agentId`, `createdAt`（force 时含 `force:true`） |
| `longrun.wait.cancelled` | 等待被取代/取消/完成/goal 自动收尾 | `waitId`, `kind`, `reason`（`superseded`/`目标已完成` 等）, `agentId` |
| `longrun.wake` | 根/子代理唤醒 | `waitId`, `kind`, `reason`, `expired`, `result`（≤800 字）；子代理含 `agentId`, `source:"child"`；根唤醒在 `bridge.start_run` 前写入 |
| `longrun.checkpoint` | CLI/API 检查点；子代理 done 的“子代理完成” | `checkpointId`, `name`, `content`（≤2000 字）, `agentId`, `source`, `ts` |
| `longrun.checkpoint.deleted` | 删除检查点 | `checkpointId`, `source` |
| `longrun.signal` | CLI/API 写信号 | `key`, `waitId`, `source`（`agent`/`human`） |
| `longrun.extend` | 加时（自动/自助/人工/批准/自动化路由） | `requested_seconds`, `granted_seconds`, `source`, `reason`, `capped`, `rejected?`, `deadline_at`, `extended_seconds`, `unlimited?`, `message?`, `automation_run_id?`, `agentId?` |
| `longrun.budget` | 预算设置/加时 | `budget_enabled`, `base_seconds`, `extended_seconds`, `max_extend_seconds`, `deadline_at`, `token_limit?`, `source`, `approved?` |
| `longrun.task` | `set_objective` | `objective`, `source` |
| `longrun.paused` / `longrun.resumed` | 暂停/恢复 | `reason` |
| `longrun.completed` | 根任务完成 | `summary`, `source`（`agent`/`human`/`goal`；goal 自动收尾时 summary="DSH goal 已完成；长任务自动收尾"） |
| `longrun.cancelled` | 任务取消 | `reason` |
| `longrun.needs_approval` | 预算到期/加时耗尽/token 上限/唤醒上限/agent 申请加时达上限 | `reason`（`deadline`/`token_limit`/`max_wakes`/`agent_extend_cap` 等）及对应上限/用量字段 |
| `longrun.stalled` | 连续无进展 | `waitId`, `noProgress`, `limit`, `message` |
| `longrun.watchdog` | watchdog 补发继续提示 | `jobs`, `reason` |
| `longrun.request_error` | 请求处理/唤醒失败 | `requestId`, `message`, `waitId?` |
| `longrun.notify` | 需人工关注（预算/停滞/唤醒上限） | `title`, `detail`, `hookToken`, `at` |
| `longrun.confirm` | 预留（当前确认走 `longrun.signal`/`longrun.wake`，未单独发该事件） | — |

审计表（`audit`）动作：`longrun.extend`、`longrun.budget`、`longrun.done`、`longrun.cancel`、`longrun.pause`、`longrun.resume`、`longrun.approve`、`longrun.checkpoint`。

## 18. UI（长任务入口与操作）

- 对话页状态区提供**长任务 chip**（`[data-h2a-longrun-chip]`，显示状态/等待/检查点/预算摘要；无任务时也可打开状态与说明）与**长任务抽屉**（`data-h2a-longrun-panel`，`admin/ui/chat.py` + `h2agent.js`）：展示任务状态/目标/模式/预算剩余/token 用量/唤醒次数、活跃等待（时间/条件/确认，含 `signal_key`）、检查点列表与历史等待；提供刷新、立即唤醒（`wake_now`）、取消等待（`cancel_wait`）、人工确认（`signal`）、暂停/恢复、加时（`extend`）、预算批准（`approve`）、设置预算（`set_budget`）、写检查点、完成/取消（`done`/`cancel`）等操作。
- `longrun.*` 事件在对话流中渲染为“长任务”事件行（开始/等待/唤醒/检查点/预算/确认/停滞/看门狗/完成/失败等）；等待、唤醒、完成等状态变化会触发轻量增量拉取与抽屉刷新；可从长任务 chip 或事件行打开抽屉。
- 人工操作最终都调用 §15 的 `/api/longrun`；UI 不可用时可直接用 API/CLI。E2E 脚本按 API 验证后端协议；UI 细节以页面实际实现为准（见 README §87 验收记录）。
- 顶栏在长任务 chip 后仅保留侧栏切换按钮（文件/变更/终端/诊断 4 个功能；移动端也保留，390px 单行无溢出）；分支/导出/命令面板/新会话图标组移除，改由侧栏 `.side-new`、Ctrl/Cmd+K 命令面板与 `/export`、`/branch` 提供。长任务 chip 空闲/无进行中任务同级左对齐；状态色 active 绿、waiting 蓝青、idle 灰、needs_approval 橙、stalled 红；390px 手机无横向溢出。

## 19. 安全、权限与隐私

- **认证/授权**：API 复用 h2agent 登录（`require_actor`）；`system` 可操作任意会话，普通用户仅自己的会话；POST 同源校验；跨用户访问返回 404/403（不泄露存在性）。
- **CLI 边界**：CLI 只写 `.h2/longrun/requests/<DSH_SESSION_ID>/` 下的 JSON 请求文件，不直接改 DB/不执行服务端命令；调度器校验 session 存在并把请求映射到根会话/owner/role；请求 id 幂等去重；处理完删除文件。请求文件内容（path/reason/objective/summary）长度受限；`--data`/payload 仅存 JSON，不作为代码执行。
- **等待文件仅 stat**：`file` 等待只读取元数据（存在性/大小/mtime/ino/is_dir），不读文件内容；路径相对会话工作区或绝对路径。
- **检查点/摘要**：按数据保存（内容在 `longrun_checkpoints` 与会话事件中，事件截断前 2000 字；唤醒提示截断 3000 字）；不要把密钥/口令写入检查点/等待原因/摘要（会进入事件与 UI）。
- **通知 webhook**：若配置 `H2AGENT_LONGRUN_NOTIFY_WEBHOOK`，事件含 session_id/title/detail/hook_token；`hook_token` 为任务随机串，不是登录凭证；webhook 目标由运维配置，避免外泄。
- **不绕过 guard**：长任务只影响唤醒/预算/等待，不改变工具权限/guard 审批/文件与命令策略；自动化无人值守规则仍适用；`confirm` 只是任务级信号。
- **清理**：删除会话会 purge 长任务表行与请求目录；其他清理（用户清理、会话孤儿清理）沿用既有机制。
- **本地信任模型**：同一 OS 用户可写 `.h2`；请求收件箱目录权限依赖部署（多用户共享主机时建议保护 `.h2` 权限/按系统账号隔离）。当前不提供跨主机远程 CLI 签名；外部控制请走带认证的 HTTP API。
- **资源保护**：单代理一个等待；每 tick 扫描事件上限 4000 条（`MAX_EVENTS_SCAN`）；请求/等待/检查点/唤醒次数/总加时均有上限；调度器异常不影响主服务（try/except + last_error）。

## 20. 已知限制与排障

- **不是实时/秒级精确**：调度器 tick 默认 0.5s（可配 0.1–30s）；唤醒要求 Bridge 空闲（当前轮结束）且任务状态可唤醒；等待精度约 tick 级别，模型启动/恢复还需时间。
- **重启会丢弃正在执行的一轮**：重启只恢复持久等待/任务/检查点/请求；正在跑的模型轮次与前台工具进程不续跑；依赖外部进程/后台 job 的任务应把关键产物落盘并用 `--job`/`--file` 等待。
- **预算默认不限**：需要墙钟/token 上限时必须在创建任务后通过 `set_budget`（或 UI/环境变量默认）显式配置；自动化 run 超时与长任务预算相互独立，注意两者配合。
- **无进展判定偏保守**：仅看最新检查点时间 / goal-todo revision / last_progress_at；只改代码不写检查点、不改 goal/todo 的唤醒会被计为无进展，连续 3 次后 `stalled`，需 `approve`/`resume`/新检查点恢复。
- **与 DSH goal 自动轮并存**：goal 目标轮可能在 wait 到期前自动启动一轮；不要把目标轮自动启动当成 wait 到期/唤醒。目标轮若把 goal 置 `phase=complete`，长任务会被自动收尾（等待取消、`longrun.completed{source:"goal"}`），不再唤醒；需要 wait 控制节奏时先写检查点/objective、必要时暂停 goal 或拆短等待（见 §7）。
- **开发/部署注意**：运行中修改 `admin/longrun/*` 会触发 h2code 目录包按指纹整包重载；已启动的调度线程仍在旧模块实例中运行，而 API 加载新模块实例，`GET /api/longrun` 可能显示 `scheduler.running=false`（或新旧实例短暂并存）。修改后执行 `python3 init.py reload h2agent` 使调度器与 API 重新落到同一实例。
- **子代理 `done` 不结束根任务**：根代理需自己 `done`；可用 `wait --subagent all` 等后代完成。
- **自动化会话**：`extend` 被路由到 automation extensions 而非长期预算；自动化超时/上限仍由自动化控制；长等待与自动化超时可能冲突，按需调大自动化超时或拆分任务。
- **文件等待需要正确路径**：相对路径基于会话工作区；路径错误/无权限会一直不触发直至超时；file 条件不读内容，内容变化但 size/mtime_ns/ino 不变（极端概率）不会触发。
- **job/subagent 等待依赖事件**：需要会话事件中存在对应 `job.registered/settled` 或 `subagent.start/status/turn.end`；不存在的 id 不会触发，最终按超时唤醒。
- **确认/信号是一次性消费**：信号在评估命中时删除；超时前未命中则不会保留；重复确认需再次等待。
- **CLI 依赖 `DSH_SESSION_ID` 或 `--session-id`**：在 h2agent 会话 bash 内自动可用；外部脚本手工传 `--session-id` 并确保 `--home` 指向运行实例的 `.h2`（默认脚本所在项目）。在错误项目/副本运行 CLI 会写到错误 `.h2`。
- **UI 与 API 可能异步**：点击/操作后下一 tick 才生效；以 `GET /api/longrun` 或 `status` 为准；`wake_now` 也需等 tick 且 Bridge 空闲。
- **文档/验证范围**：E2E 使用真实模型/真实 5890 验证 basic/confirm/budget/restart（见 §21）；file/job/subagent 等待由单测与 `waits.py` 覆盖，未全部放入实机 E2E。

## 21. 测试与验收

- **单元测试**（`tests/unit/`）：`test_h2agent_longrun_*.py` 覆盖 store/waits/budget/watchdog/CLI/API/service/scheduler 与 `/api/longrun` 路由等（当前已有 `test_h2agent_longrun_waits.py`、`test_h2agent_longrun_runtime.py`，其余以实际落盘测试文件为准）；`test_docs.py` 校验 docs 清单（现为 6 个文件，含本文件）。
- **端到端脚本** `tests/tools/h2agent_longrun_e2e.py`（对真实运行实例；默认 `http://127.0.0.1:5890`，auto/<password>）：

```bash
python3 tests/tools/h2agent_longrun_e2e.py \
    --base http://127.0.0.1:5890 --user auto --password <password> \
    --cases basic,confirm,budget,restart --json-out ./tmp/h2a-longrun-e2e.json
```

  - 每个用例：创建临时会话 → 发提示词让真实 agent 按 Long-Run 指引 `checkpoint → wait → 被唤醒 → checkpoint → done`；轮询 `GET /api/longrun` 与 `/api/sessions` 断言事件（`longrun.wait/wake/completed`）、检查点、等待 woken、任务 completed、最终回复标记。
  - `confirm`：`wait --confirm` + API `signal {wait_id}`；`budget`：`set_budget`（base/extend/max_extend 使自动加时耗尽）→ `needs_approval` → `approve` → 唤醒完成；`restart`：等待中 `python3 init.py reload h2agent`，服务恢复后检查等待/检查点保留并继续完成；运行前会检查无运行中自动化 run 且无其他活跃长任务（`--force-restart` 可跳过）。脚本启动前也会检查其他活跃长任务（`--force-concurrent` 可跳过）以免并发污染基线。
  - 结束删除全部临时会话；核对 auto 既有会话仍存在且 token/消息/工具计数不变、`/api/usage` 会话数与 token 总量恢复基线；清理残留请求目录。
  - 参数：`--cases basic|confirm|budget|restart`、`--wait-seconds`、`--model-timeout`、`--keep-session`、`--force-restart`、`--force-concurrent`、`--verbose`、`--json-out`；默认只跑 `basic`。
- **实机验收记录（2026-12-27 20:45，真实 5890 / auto）**：`basic,confirm,budget,restart` **54 passed / 0 failed（117.6s）**；basic 时间等待 20s 唤醒完成、confirm `signal {wait_id}`、budget 自动加时耗尽→`needs_approval`→`approve(120s)` 顺延、restart reload 恢复 4.1s 后等待/检查点保留并完成；auto 基线 sessions=1、total_tokens=27,270,681 前后一致；`longrun_*` 表清零、请求目录无残留。证据：`./tmp/h2a-longrun-e2e.json`、`./tmp/h2a-longrun-e2e-run2.log`；详见 README §87。

## 22. 文件与模块索引

| 路径 | 作用 |
|---|---|
| `admin/longrun/constants.py` | 状态/等待/事件/动作/默认值/上限（env 覆盖） |
| `admin/longrun/store.py` | `longrun_tasks/waits/checkpoints/requests/signals` 表、CRUD、请求收件箱、purge |
| `admin/longrun/cli.py` + `bin/h2longrun` | 代理/外部 CLI（只写请求文件；status 只读） |
| `admin/longrun/guidance.py` | 注入所有代理的系统指引文本 |
| `admin/longrun/waits.py` | 六类等待条件评估、文件 stat、goal/todo 摘要、唤醒提示 |
| `admin/longrun/service.py` | 状态读取与人工/API 动作、预算/加时/批准、审计/事件 |
| `admin/longrun/scheduler.py` | 单例后台线程：消费请求、评估等待、预算/无进展、watchdog、重启恢复 |
| `admin/longrun/budget.py` / `watchdog.py` | 预算截止处理（自动加时/needs_approval/token 上限/自助加时）与后台工作 watchdog（调度器仍保留模块缺失兜底） |
| `http/api/longrun.py` | `GET/POST /api/longrun` 薄路由（同源/权限/错误映射） |
| `admin/sessions/cleanup.py` | 删除会话时 purge 长任务表与请求目录 |
| `h2agent.py` | 启动/停止长任务调度器 |
| `admin/bridge/patches.py` | 把长任务指引注入 `h2agent-subagent-guidance` 系统提示 |
| `tests/tools/h2agent_longrun_e2e.py` | 真实实例 E2E（basic/confirm/budget/restart/基线核对） |
