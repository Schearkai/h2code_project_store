# h2agent API 接入教程

> 入口：登录 H2Agent Web → 左侧「更多」→「API配置」。每个用户拥有独立 Token 与唯一 API 专用会话；
> 所有 API 调用复用该会话的上下文与历史；API 会话在 Web 会话列表中可见（标题「API 会话」），
> 可在对话页或 API 配置页调整模型、思考模式、权限，查看历史、审批、停止或继续。
> 0.8.0 起支持 **API 交互式审批/提问**：运行等待确认时，通过 API 查询并允许/拒绝/回答，运行继续；与 Web 弹窗确认等价，见 §9。

## 1. 快速开始

在「API配置」页复制 **Base URL** 与 **Token**（Token 文件位于 .h2/users/<user>/h2agent/api.json，权限 0600）。

### 1.1 curl 非流式

~~~bash
curl -sS http://127.0.0.1:5890/api/v1/chat \
  -H "Authorization: Bearer <YOUR_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"message":"你好，简单介绍一下你自己","stream":false}'
~~~

返回 JSON：ok、session_id、reply、finish_reason、model、reasoning、preset、permission、tool_calls、steps、usage、compactions、elapsed_ms 等。

### 1.2 curl 流式（SSE）

~~~bash
curl -N -sS http://127.0.0.1:5890/api/v1/chat \
  -H "Authorization: Bearer <YOUR_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"message":"用三句话介绍 h2agent","stream":true}'
~~~

SSE 事件：meta、user.message、run.start、assistant.usage、assistant.message、thinking.message、
tool.call、tool.result、context.injection、compaction.*、run.end、done；等待审批/回答时还有 pending；
失败或超时以 error 结束。data 均为 JSON；每个事件一行 event + 一行 data，事件之间空行；每 10 秒可能收到注释心跳 : ping。
过大的事件 data 会被裁剪并标记 truncated（preview/orig_bytes）。

### 1.3 Python

~~~python
import requests

BASE = "http://127.0.0.1:5890"
HEADERS = {"Authorization": "Bearer <YOUR_TOKEN>"}

# 非流式
r = requests.post(BASE + "/api/v1/chat", headers=HEADERS,
                  json={"message": "你好", "stream": False}, timeout=200)
print(r.json().get("reply"))

# 流式 SSE
r = requests.post(BASE + "/api/v1/chat", headers=HEADERS,
                  json={"message": "写一首短诗", "stream": True}, stream=True, timeout=300)
for line in r.iter_lines(decode_unicode=True):
    if line:
        print(line)
~~~

### 1.4 交互式审批（非流式 defer 流程）

非流式默认 approval_mode=defer：遇到审批/提问时立即返回 status=pending（不阻塞、不等到超时），处理后用 GET /api/v1/run 取最终结果。完整字段与多审批循环见 §9。

~~~bash
# 1) 发起；若需审批，返回 status=pending、run_id、pending_approvals[].id
curl -sS http://127.0.0.1:5890/api/v1/chat -H "Authorization: Bearer <YOUR_TOKEN>" -H "Content-Type: application/json" -d '{"message":"请用 bash 写入 /abs/project/sys/demo.txt","stream":false,"approval_mode":"defer","timeout":120}'

# 2) 查看待审批并允许一次（本会话内允许用 scope=session；拒绝用 decision=reject）
curl -sS "http://127.0.0.1:5890/api/v1/approvals?session_id=<SESSION_ID>" -H "Authorization: Bearer <YOUR_TOKEN>"
curl -sS http://127.0.0.1:5890/api/v1/approvals -H "Authorization: Bearer <YOUR_TOKEN>" -H "Content-Type: application/json" -d '{"id":"ap-...","decision":"allow","scope":"once"}'

# 3) 继续等待最终结果；若再次返回 status=pending（如 core 审批后又触发沙箱提升审批），重复 2-3
curl -sS "http://127.0.0.1:5890/api/v1/run?run_id=<RUN_ID>&wait=1&timeout=120" -H "Authorization: Bearer <YOUR_TOKEN>"
~~~

流式请求（stream=true）保持 SSE 连接，收到 pending / approval.request / question.request 后调用同一组 API，运行继续并最终收到 done；详见 §9。

## 2. 鉴权

- 请求头二选一：Authorization: Bearer <TOKEN> 或 X-API-Key: <TOKEN>。
- Token 仅本人可见；轮换后旧 Token 立即失效；吊销后 API 立即不可用（API 会话与历史保留）；再次轮换/生成即可恢复。
- API 不使用 Web Cookie，也不走同源校验；服务未启用浏览器 CORS，推荐在服务端调用，不要在前端页面直接暴露 Token。
- 未携带 Token → 401 unauthorized；Token 无效/已吊销 → 401 invalid_token。

## 3. 接口列表

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | /api/v1/chat | 发起一轮对话；stream=true 返回 SSE，否则返回 JSON；复用 API 专用会话 |
| GET | /api/v1/session | 查询 API 会话快照（preset/model/reasoning/permission/status/last_reply/待审批等）与默认项 |
| POST | /api/v1/session | action=reset（重建会话，可带 preset/permission）/ update（model/reasoning/permission）/ stop（停止运行） |
| GET | /api/v1/models | 默认模型、默认思考模式、模型目录、可用模式、权限与推理等级 |
| POST | /api/v1/upload | 先上传附件（multipart 或 JSON base64），返回 upload_ids；再在 chat 中引用 |
| GET | /api/v1/approvals | 查询本人待审批（交互式审批；可带 session_id 过滤） |
| POST | /api/v1/approvals | 决定审批 {id, decision: allow 或 reject, scope: once 或 session}，等待中的运行继续 |
| GET | /api/v1/questions | 查询本人待回答提问（问题/选项/多选标记） |
| POST | /api/v1/questions | 回答提问 {id, answer:{answers:[...]}}，等待中的运行继续 |
| GET | /api/v1/run | 等待/查询某轮运行结果（审批/回答后用 run_id 继续取最终结果；wait=0 取快照） |

所有响应带 cache-control: no-store。非流式成功返回 ok:true；错误返回 ok:false、code、message（部分带 details）。

## 4. POST /api/v1/chat

### 4.1 请求字段（JSON 或 multipart/form-data 或 urlencoded）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| message | string | 用户输入；为空时至少带附件或 upload_ids。也兼容 messages（只取最后一条 user 文本；历史由 API 会话保存，不要重复发送） |
| stream | bool | true 返回 SSE；false/省略返回 JSON；Accept: text/event-stream 也可触发流式 |
| model | string | 可选。不传沿用 API 会话当前模型（创建时=用户默认模型）；显式传入只更新 API 会话，不改 Web 新会话默认值 |
| reasoning | string | 可选。off/low/high/max；不传沿用会话当前值（创建时=用户默认思考模式）；显式传入只更新 API 会话 |
| preset | string | 可选。基础模式 standard/chat/ptc/minimal/cordis；若已启用提供模式的插件（插件包 presets/<id>.patch.yml），其模式（如 插件模式）也会自动加入 system 可用 presets。仅首次调用或重建会话时生效；会话固定后传不同值返回 409 preset_fixed；插件未安装/模式不可用返回 400 |
| permission | string | 可选。read-only/workspace-write/danger-full-access/auto；省略用创建时默认；可更新 API 会话权限 |
| approval_mode | string | 非流式：defer（默认，遇审批/提问立即返回 pending，再用 /api/v1/run 继续）或 wait（请求保持到结束/超时，审批可由 API 并发处理）；流式忽略 |
| timeout | number | 非流式等待/流式总时长上限，5–600 秒，默认 180；超时返回 504 或 error 事件（approval_mode=defer 时遇 pending 立即返回，不占满 timeout） |
| attachments | array | JSON base64 附件：[{filename,mime,data}]；data 可为纯 base64 或 data URL；≤10 个、单文件 ≤8MB |
| files | multipart | multipart 文件字段（file/files/image/audio 等），可同时带 message/stream 等文本字段 |
| upload_ids | array | 引用 /api/v1/upload 返回的 upload id；与 attachments 合计 ≤20 个 |
| context_refs | array | 引用该用户其他会话作为只读上下文（session id 或标题，最多 3 个）；Web 中用 @<会话标题> 触发同样注入 |

### 4.2 非流式响应字段

| 字段 | 说明 |
| --- | --- |
| ok | true；运行失败为 false（HTTP 500，code=run_failed） |
| status | done（成功完成）/ pending（等待审批或回答，见 §9）/ error（失败） |
| session_id / title | API 会话 id 与标题（保留「API 会话」） |
| preset / permission / model / reasoning | 本轮实际使用的会话设置 |
| reply | 助手回复文本；命令类请求可能为空或命令结果文本（如 /compact 的 Compacted N history items） |
| finish_reason | completed / error 等 |
| tool_calls / steps / usage | 本轮工具名列表、步骤数、最近一次 usage（inputTokens/outputTokens/cacheReadTokens/cacheWriteTokens/totalTokens） |
| compactions | 压缩记录列表（type=compaction.start/summary/end 等；含 compactionId/shadowedTokenCount 等） |
| run_id / session_url / elapsed_ms | 运行 id、Web 打开链接（/?session=<id>）、耗时 |
| pending_approvals / pending_questions | 仅 status=pending 时返回明细（approvals 含 id/tool_name/reason/core/supports_session_grant 等；questions 含问题/选项/多选标记）；另含 code=pending_approval/pending_question/pending 与 message（含 run_id 与后续调用提示） |

超时（approval_mode=wait、未处理审批或流式超时）返回 HTTP 504：{ok:false, code:"timeout", session_id, session_url, run_id, status, pending_approvals, pending_questions, pending:{approvals:[...],questions:[...]}}；
可用 POST /api/v1/approvals /questions 处理待办后调用 GET /api/v1/run?run_id=...&wait=1 继续取结果，也可打开 Web 会话。

### 4.3 流式事件

| 事件 | 说明 |
| --- | --- |
| meta | 开始：session_id/title/preset/model/reasoning/run_id/web_url |
| assistant.message / thinking.message | 助手回复/思考文本（各步骤到达时推送） |
| tool.call / tool.result / tool.ptc.* | 工具调用与结果；过大结果会截断标记 |
| assistant.usage | Token 用量与步骤用时 |
| context.injection | 上下文注入：runtime-context、skill-catalog、time-context、plan-mode、session-reference（@引用会话）等 |
| approval.* / question.* | 审批/提问事件；pending 事件含完整 approvals/questions 与 hint，可直接用 API 处理 |
| compaction.start / compaction.summary / compaction.end | 上下文压缩（手动 /compact 或自动压力触发）；summary 可能较大 |
| run.end | 运行结束（finishReason/finalResponse） |
| done | 成功结束的完整结果（status=done；字段同非流式响应） |
| error | 失败/超时：{ok:false, code, message, session_id, run_id, pending_*, web_url} |

## 5. 会话管理

~~~bash
# 查看当前 API 会话与默认项
curl -sS http://127.0.0.1:5890/api/v1/session -H "Authorization: Bearer <YOUR_TOKEN>"

# 重建 API 会话并切换模式（旧会话保留在 Web 历史中）
curl -sS http://127.0.0.1:5890/api/v1/session \
  -H "Authorization: Bearer <YOUR_TOKEN>" -H "Content-Type: application/json" \
  -d '{"action":"reset","preset":"standard"}'

# 调整 API 会话模型/推理/权限（不改 Web 新会话默认值）
curl -sS http://127.0.0.1:5890/api/v1/session \
  -H "Authorization: Bearer <YOUR_TOKEN>" -H "Content-Type: application/json" \
  -d '{"action":"update","model":"deepseek-flash","reasoning":"high","permission":"workspace-write"}'

# 停止当前运行
curl -sS http://127.0.0.1:5890/api/v1/session \
  -H "Authorization: Bearer <YOUR_TOKEN>" -H "Content-Type: application/json" \
  -d '{"action":"stop"}'
~~~

- 专用会话复用：每个用户只有一个 API 会话（.h2/users/<user>/h2agent/api.json 的 api_session_id）；首次 /api/v1/chat 自动创建（标题「API 会话」，auto-title 不会覆盖它）；之后所有 API 请求共享上下文与历史。
- 若 API 会话在 Web 被删除或归档，下次调用会自动新建；重建（reset）会新建一个会话并让后续 API 复用，旧会话仍可在 Web 查看。
- 并发：同一 API 会话同时只允许一轮运行；运行中再次请求会等待最多 15 秒，仍忙返回 409 session_busy（可稍后重试或先 stop）。
- preset 在会话创建时固定（DSH 限制）；不同 preset 返回 409 preset_fixed（details 含当前模式与提示）；切换模式请 reset 或先创建会话时指定。

## 6. 模型、思考模式、模式与权限

- 默认值：GET /api/v1/models 返回 defaults（model/reasoning/preset/permission）、模型目录、presets、permissions、reasoning_levels。
- 不传 model/reasoning：沿用 API 会话当前值。会话创建时取自用户默认模型与默认思考模式；Web 在对话页调整会话模型/推理后，API 后续不传参数也会沿用该会话当前值。
- 显式传 model/reasoning：只更新 API 会话（remember=false），不改变用户默认值/Web 新会话默认；API 配置页的「保存会话设置」也是如此。
- Web 页面：API 会话作为普通会话出现在左侧；可打开 /?session=<id> 调整模型/推理/权限、审批、停止、继续对话；API 配置页也提供同样的模型/推理/权限下拉与重建按钮。
- 模式与角色：system 可用基础 5 模式 + 已启用插件提供的模式（如安装带预设的插件后出现的 插件模式；插件停用/卸载即消失）；developer/user/admin 仅 standard/chat/minimal/cordis（ptc 依赖 run_code，非 system 被 h2agent-guard workspace-only 拒绝，故 API/settings/create 按角色过滤并返回 400/默认回退 standard）。
- standard：通用工具面（文件/终端/检索等基础工具 + MCP；system 含 7 个 h2code MCP）；chat：纯对话 + web/MCP/资源；minimal：少量工具 + 7 个 h2code MCP；cordis：完整工具面 + 7 个 h2code MCP；ptc：请求头仅 run_code，SDK 内可调用全部 host 工具绑定（含 7 个 h2code MCP、memory_search、ai_skill_index、bash、skill 等）；插件提供模式（如 插件模式）：请求头/工具面由插件预设定义（仅 system），工具以运行时 profile 为准。代码默认 preset=standard，可在设置或新建会话/API session reset 切换。
- 权限：read-only / workspace-write / danger-full-access / auto。默认取用户设置（通常 workspace-write）。developer/user 角色受护栏 workspace-only 约束：越界写/未知工具直接拒绝；system 角色核心路径写/未知工具走审批。API 支持交互式审批与提问（0.8.0 起），见 §9。

## 7. 附件上传（图片/音频等）

### 7.1 multipart 直接随消息上传

~~~bash
curl -sS http://127.0.0.1:5890/api/v1/chat \
  -H "Authorization: Bearer <YOUR_TOKEN>" \
  -F "message=请看这个文件并总结重点" \
  -F "file=@/path/to/example.png" \
  -F "stream=false"
~~~

### 7.2 JSON base64 附件

~~~json
{
  "message": "听听这段录音并转写要点",
  "attachments": [
    {"filename": "voice.m4a", "mime": "audio/mp4", "data": "<base64>"}
  ],
  "stream": false
}
~~~

### 7.3 先上传再引用

~~~bash
curl -sS http://127.0.0.1:5890/api/v1/upload \
  -H "Authorization: Bearer <YOUR_TOKEN>" \
  -F "file=@/path/to/a.png"
# 返回 {"ok":true,"session_id":"...","upload_ids":["up-..."],"uploads":[...]}
curl -sS http://127.0.0.1:5890/api/v1/chat \
  -H "Authorization: Bearer <YOUR_TOKEN>" -H "Content-Type: application/json" \
  -d '{"message":"看图并描述","upload_ids":["up-..."],"stream":false}'
~~~

- 限制：单文件 ≤8MB、单次 ≤10 个、请求体 ≤512MB（0.11.1 起；附件业务限制不变）；附件仅属于当前用户与 API 会话，保存在 .h2/uploads/<user>/<session_id>/；事件 user.message.attachments 记录文件名/MIME/id。
- 图片：模型目录 input_types 含 image 时作为视觉输入（如 deepseek-flash 默认声明支持图片）；模型不支持图片时返回 400 并提示切换/勾选图片模型。
- 音频及其他文件：当前 DSH 0.3.0-rc2 桥接没有原生音频输入块，音频/PDF/文本等作为文件安全落盘，并把文件路径作为附件说明交给模型（模型可用工具读取/转写文件）；不会把二进制当作文本塞进提示词。需要原生音频理解时请等待 DSH 后续版本（见 README 相关版本/边界说明）。

## 8. 上下文注入、压缩与 DSH 指令

- Web 会话框：输入 @<会话标题>（@ 菜单选择）会把被引用会话的近期用户/助手消息作为只读参考块注入（最多 3 个、总长受限），并记录 context.injection 事件（kind=session-reference）；原始消息展示不变。@ 菜单里的「上传文件」打开文件选择器，作为附件进入上下文。API 可用 context_refs（id 或标题）实现同样注入。
- 运行时上下文注入：每轮会记录 runtime-context / skill-catalog / time-context / plan-mode 等 context.injection 事件（由 DSH / h2agent 生成）；记忆与技能插件开启时还有各自的 systemPrompt 注入；附件图片/文件随消息进入上下文。
- 上下文压缩：DSH 自动压缩（compaction-basic，默认压力阈值 0.8、headroom 65536、保留近期 16%）与手动 /compact 均可用。
  - 手动：消息传 "/compact"（Web 斜杠菜单「压缩」或 API message="/compact"）；产生 compaction.start/summary/end 事件；API 非流式响应 compactions 字段列出压缩记录；/compact 通常返回一条命令结果文本（如 Compacted N history items (~M tokens)）。
  - 数据保留：压缩只替换模型可见的旧上下文，不删除 h2agent 会话事件（原始 user/assistant/工具事件仍在事件表与 Web 轨迹中）和 DSH 会话日志（.h2/sessions/<user>/<workspace>/<session>/session.v4.jsonl.zstd 保留原始消息与压缩记录）；压缩后仍能回忆较早事实（摘要保留）。
  - 自动压缩：当上下文接近模型窗口阈值或请求溢出时由 DSH 自动触发；长会话在 Web 轨迹中会显示「压缩」事件。
- DSH 指令（消息以 / 开头时由 DSH 处理）：/compact（压缩）、/plan（计划模式，切换后显示 plan-mode 注入与 system.message 更新）、/goal（目标）、/feedback（反馈）、/permission（权限，通常由 h2agent 选择器处理）、/model 等；/plan 等模式切换指令通常无 assistant 文本，以事件/状态为准；Web 斜杠菜单另有本地指令（/new /rename /stop /export /file /find-plugin 等）。

## 9. 交互式审批与提问（API）

- 0.8.0 起，API 与 Web 弹窗确认等价：运行需要确认时，调用方直接通过 API 查询并 允许一次 / 本会话内允许 / 拒绝 / 回答提问，运行继续并返回最终结果，无需打开 Web。
- 适用场景：system 角色核心路径写/未知工具审批；read-only 沙箱写入时的权限提升审批（defer 时可能看到 core 审批与沙箱提升审批两次）；任何角色的 ask_user_question 提问。
- 非 system（admin/developer/user）的越界工作区写入、禁用工具仍由 h2agent-guard **直接拒绝**，不会产生审批（这是 workspace-only 边界）。
- 审批/提问在 DSH 侧最多等待 900 秒（与 Web 相同）；API 的 timeout（5–600 秒）只限制本次 HTTP 等待，不等于审批有效期。

### 9.1 端点

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | /api/v1/approvals?session_id= | 查询本人待审批；session_id 省略=全部本人待办。返回 {ok, session_id, approvals:[...]} |
| POST | /api/v1/approvals | {id, decision: allow 或 reject, scope: once 或 session}；仅 core=true 支持 scope=session（本会话后续核心审批自动通过）；返回 {ok, id, decision, scope, status} |
| GET | /api/v1/questions?session_id= | 查询本人待回答提问。返回 {ok, session_id, questions:[{id, session_id, questions:[{id, question, header?, options:[标签], multi_select}], created_at}]} |
| POST | /api/v1/questions | {id, answer:{answers:[{id, selected:[标签], custom?}]}}；也兼容顶层 answers 与 {cancelled:true}；返回 {ok, id} |
| GET | /api/v1/run?run_id=&session_id=&wait=1&timeout= | 等待/查询某轮结果；wait=1（默认）遇待审批/待回答立即返回 status=pending，运行结束返回 status=done，超时 504；wait=0 立即返回 running/pending/done 快照；run_id 来自 chat 或 pending 响应；session_id 省略=API 会话，也可传本人其他会话 |

- 审批公开字段：id、session_id、tool_name、call_id、reason、scope、core、supports_session_grant、status、created_at。只有 core=true 时 supports_session_grant=true（非 core 传 scope=session 返回 400）。
- 提问选项统一为标签字符串列表；answers 的 selected 使用这些标签。多选可传多个；单选可用 custom 覆盖；多个问题需全部回答（跳过传空 selected 且不传 custom）；也支持 {id, answers:[...]} 简写。
- 所有端点仅操作 Token 对应的本人待办；他人的审批/提问列表为空，决定/回答返回 404；未带 Token 返回 401。

### 9.2 非流式 defer（推荐）

请求 JSON 设 stream=false（默认）与 approval_mode=defer（默认）。流程：

1. POST /api/v1/chat → 正常完成时直接返回 status=done（与旧版一致）；遇到审批/回答时立即 HTTP 200 返回 pending：

~~~json
{
  "ok": true,
  "status": "pending",
  "code": "pending_approval",
  "message": "运行正在等待审批/回答：请调用 POST /api/v1/approvals 或 POST /api/v1/questions 处理，然后调用 GET /api/v1/run?run_id=run-...&wait=1 获取最终结果；若再次返回 pending 请继续处理；也可在 Web 打开该会话手动确认。",
  "session_id": "session-...",
  "run_id": "run-...",
  "pending_approvals": [
    {"id": "ap-...", "tool_name": "bash", "reason": "h2agent-guard:core: role=system core path write requires approval: ...", "scope": "core", "core": true, "supports_session_grant": true, "status": "pending"}
  ],
  "pending_questions": []
}
~~~

2. 处理待办：POST /api/v1/approvals 或 POST /api/v1/questions。
3. GET /api/v1/run?run_id=<run_id>&wait=1 → 运行结束返回 status=done + 最终字段；再次出现审批/提问则再次返回 status=pending，回到 2；直到 done 或超时（504，可继续用同一 run_id 等待/处理）。
- **可能需要多次审批**：真实 DSH 行为下，system 写仓库核心路径通常先出现 core 守卫审批；允许后沙箱仍拒绝工作区外写入，模型会申请提升为 danger-full-access，再出现一次非 core 审批。请写成循环，不要假定只审批一次。
- 运行在 pending 期间仍在继续等待；GET /api/v1/session 的 pending_approvals/pending_questions 数组与计数可随时查看。

### 9.3 流式 SSE

- 保持 SSE 连接；运行等待审批/回答时服务端推送 approval.* / question.* 事件与 pending 事件（含 approvals、questions、approval_count、question_count、hint），并在连接期间持续 ping；不会自动拒绝。
- 客户端收到 pending 或 approval.request 后调用 POST /api/v1/approvals（或 questions）；运行自动继续；再次 pending 时重复；最终收到 done（status=done）或 error。
- 客户端也可以不等待 pending 事件，直接轮询 GET /api/v1/approvals（适合多线程/异步客户端）；超时/断线后可用 meta 中的 run_id 调用 GET /api/v1/run?wait=1 继续取结果。

### 9.4 wait 模式（兼容旧客户端）

- approval_mode=wait：请求保持到运行结束或 timeout；服务端改为异步轮询等待（不阻塞事件循环），因此可以在另一个请求中查看/决定审批，运行继续后原请求返回最终结果；超时返回 504（含 pending 明细与 run_id），之后可用 /api/v1/run?run_id=...&wait=1 继续取结果。
- 若客户端无法并发发起审批请求，请使用 defer（§9.2）或 SSE（§9.3）；wait 模式需要另一个请求/线程调用审批 API。

### 9.5 完整 curl 示例（defer + 批准）

~~~bash
TOKEN="<YOUR_TOKEN>"; BASE="http://127.0.0.1:5890"

# 1) 发起：遇到审批立即返回 pending
RESP=$(curl -sS "$BASE/api/v1/chat" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"message":"请用 bash 写入 /abs/project/sys/demo.txt 并回复 OK","stream":false,"approval_mode":"defer","timeout":120}')
echo "$RESP"
SID=$(echo "$RESP" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("session_id",""))')
RID=$(echo "$RESP" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("run_id",""))')
AP=$(echo "$RESP" | python3 -c 'import json,sys; a=json.load(sys.stdin).get("pending_approvals") or []; print(a[0]["id"] if a else "")')

# 2) 允许一次；若希望本会话内后续核心审批自动通过，把 scope 改为 session
[ -n "$AP" ] && curl -sS "$BASE/api/v1/approvals" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d "{"id":"$AP","decision":"allow","scope":"once"}"

# 3) 继续等待结果；若仍为 pending（例如沙箱提升审批），重复 2-3
curl -sS "$BASE/api/v1/run?run_id=$RID&wait=1&timeout=120" -H "Authorization: Bearer $TOKEN"
~~~

提问示例：pending_questions[0] 形如 {"id":"q-...","questions":[{"id":"color","question":"...","options":["蓝色","绿色","红色"],"multi_select":false}]}；回答：

~~~bash
curl -sS "$BASE/api/v1/questions" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"id":"q-...","answer":{"answers":[{"id":"color","selected":["蓝色"]}]}}'
curl -sS "$BASE/api/v1/run?run_id=$RID&wait=1" -H "Authorization: Bearer $TOKEN"
~~~

### 9.6 错误与边界

| HTTP | code | 场景 |
| --- | --- | --- |
| 400 | invalid_request | 非法 decision/scope、空 answers、未知问题 id、非法 approval_mode 等 |
| 401 | unauthorized / invalid_token | 未带或错误 Token |
| 403 | forbidden | 无权操作（保留） |
| 404 | approval_not_found / question_not_found / run_not_found | 待办不存在、已过期待办或属于他人；run_id 不存在/不是本人会话 |
| 409 | approval_resolved / question_resolved | 待办已被处理（重复决定/回答；可能被 Web 或另一请求先处理） |
| 409 | session_busy | 同一 API 会话已有运行（用 /api/v1/run 等待或先 stop，不要再发新消息） |
| 504 | timeout | 本次等待超时；运行可能仍在进行，用 run_id 调 /api/v1/run?wait=1 继续 |

- 未实现 API 侧自动审批开关；无人值守场景请使用 permission=auto（auto-review）或自动化任务（完全权限下非核心审批自动同意、核心/其他自动拒绝；取消提问）。
- Web 与 API 可同时查看/处理同一待办；先处理者生效，后到者得到 409。Web 会话仍可在 /?session=<id> 打开。
- 仅本人待办；approval_mode=defer 是默认值，旧客户端不传该字段时：无需审批的请求行为不变；需审批时由旧的等待/超时变为立即返回 pending（更好用）。
- 运行错误仍返回 HTTP 500 + code=run_failed，字段含 reply/error/run_id。
- GET /api/v1/run 对无 run.start 的 fake/旧运行以最近一次 user.message 作为本轮边界（仅适用于当前/最近一轮）；真实 DSH 运行精确按 run.start 匹配 run_id。

### 9.7 会话分支与工作区改动（0.4.0）

- 会话分支：POST /api/sessions {action:"branch", id:"<源会话>", until_seq?: <事件序号>} → {ok, session, source_session_id, until_seq, copied_events}；复制源会话事件（至 until_seq 或全部）到新会话，标题「分支 · 原会话」；来源 workspace/preset/permission/model/reasoning/team 固定；写入一次性分支转录（最近 12 条 user/assistant、≤6000 字符），首次运行注入并在消息流显示 context.injection(kind=branch-context)；消费后删除；仅本人会话。分支不是 DSH 原生 fork；长对话超出转录上限的细节可能丢失。
- 工作区未提交改动：GET /api/changes?session_id=<id> → {available, files:[{path,status,adds,dels}], total, additions, deletions, truncated, reason}；只读固定 git 参数（无 shell、5s 超时），仅本人会话，统计工作区 git 仓库根全部未提交改动（暂存/未暂存/未跟踪；untracked 按行计 +；过滤 .ptc-repl-* 等）；非 git 工作区 available=false；供消息底部「已编辑 N 个文件 +X -Y」卡片。跨用户 404（H2-7111）。
- 单文件 diff（0.4.1）：GET /api/changes?session_id=<id>&path=<相对路径> → {available, path, status, adds, dels, diff, truncated, binary, reason}；diff 为相对 HEAD 的统一 diff（@@ -a,b +c,d @@ + 行内容；未跟踪文件按整文件新增生成 @@ -0,0 +1,N @@；二进制返回 binary=true/reason=binary；无文本差异 diff 为空）；最多 400 行/64KB（truncated）；只允许本人会话且路径必须在未提交改动列表中（拒绝绝对路径/..，否则 400 H2-7003）；用于文件行 hover 分栏预览与右侧详情抽屉。
- 单次 token 用量：聊天 UI 每条 assistant 消息底部按用户轮次（user.message 边界）汇总 assistant.usage 的 totalTokens；分支复制历史与新轮分开；会话总计仍在状态栏。不新增 API 字段。
- 审批/提问 UI：审批弹窗（允许一次/本会话内允许/拒绝）与提问选择框（单选/多选/自定义/提交/取消）；单选与轮询重建缺陷、重复 approval.decided 已在 0.4.0 修复（详见 README §49）；审批/提问已可通过 API 交互（0.8.0，见 §9）。
- 多选与多个问题（0.4.1+0.4.2）：questions 数组可一次多个问题；工具参数 multi_select 与请求项 multiSelect 均识别；多选 selected 可多个标签、自定义作为补充；单选填写 custom 时以 custom 覆盖（selected=[]）；无选项问题只提交 custom；应答需回传全部问题 id（跳过的题传空 selected 且不传 custom）。
- DSH 风格提问弹窗（0.4.2）：底部弹层一次只显示一题（步进器 1/N），单选题为编号选项行、多选为复选项行、自定义输入行；跳过/下一题/提交、上一题、收起与取消；打开时隐藏输入区；提交后聊天右侧显示回答摘要卡片。question.answered 事件现在携带 answers:[{id,selected,custom?}]（旧事件无 answers 不渲染摘要）；question.request 保留原 questions 供配对。
- 首页默认值自动记忆（0.4.5）：POST /api/settings {action:"composer_defaults", default_preset?, default_permission?, default_team?, default_workspace_id?, model?, reasoning?} → {ok, prefs, llm}；校验角色可用模式（基础 5 模式 + 已启用插件提供的模式）、权限、工作区归属、team、推理等级；LLM 校验保存先于 prefs 写入（非法值不部分写入）；不创建会话；写守卫配置。成功持久化 prefs.default_team/default_workspace_id 与 llm.model/reasoning；/api/settings 与 /api/workspaces 的 default 标记按 default_workspace_id 返回。前端首页输入区控件变化即保存（新会话含 preset/workspace；活跃会话含 permission/team/model/reasoning），刷新恢复；pagehide/visibilitychange keepalive 兜底；POST /api/sessions create 显式 preset/permission/team/workspace/model/reasoning 也会记忆默认，缺省 team 使用 default_team；缺省 workspace/preset/permission/model/reasoning 使用默认。
- 会话标题行内重命名（0.4.6）：Web 侧栏会话行铅笔 / 命令面板 / 斜杠 /rename 不再使用 window.prompt；直接在该会话行内输入标题，点击其他位置或失焦自动保存（POST /api/sessions {action:"update", id, title}，接口未变），Enter 保存、Esc 取消、空标题恢复、失败回滚；侧栏与顶栏标题同步；手机端侧栏当前行显示操作按钮并支持行内编辑；rename UI 桌面/手机各 10/10（2 图）；config 0.4.6。
- API 专用会话工作区（0.7.0）：首次创建与 reset 固定落在当前用户自有工作区根 .h2/workspace/<user>/（按 home.workspace_root 解析；未注册则自动注册），不跟随当前/默认工作区；创建会话内部使用 remember_defaults=false，不改写 default_preset/default_permission/default_team/default_workspace_id。
- 交付文件预览与单轮用量（0.6.0）：POST /api/files 新增 action=artifact（body: path 绝对/相对、workspace_id 可选）→ 校验当前用户可见工作区与隐藏路径后，按需复制到 http/static/files-tmp/<user>/<token>/，返回 {url,name,filename,size,mime,kind,language,expires_at,ttl_seconds,reused,workspace,display_path}；30 分钟内同源同 mtime/size 复用同 URL，源变更或过期重新复制；上限 2GB；不返回绝对路径。静态 /static/* 新增 Accept-Ranges: bytes 与单段 Range（206/416）支持，供视频播放/拖动。事件 request.header 新增 provider/model（来自完整 header.config）。
- 界面与事件补充（0.5.3，无新端点）：底部统计改为 DSH 风格三胶囊 + 点击弹层（会话统计 / Token 用量 / 上下文已用），仅 UI 行为；事件数据新增启发式上下文构成字段——system.message 增加 textChars/heuristicTokens/textHash（从截断前完整文本按 4 字符/token 估算），request.header 增加 toolCount/toolsChars/heuristicToolsTokens（从截断前完整 tools 定义估算），前端用于上下文构成条与三行近似值（带 ~，非计费）；旧事件回退截断 raw 估算。
- 运行中用时后端权威计时（0.5.2）：GET /api/sessions?id=（及初始/分页/轮询）附带 run_timing:{runId,status(running|pending_resume|finished),startedAt,endedAt,serverNow,elapsed,retrying,unattended}；运行中 startedAt 为后端运行起点（自动重试等待沿用同一 startedAt；重启续跑沿用最近非 autoResume/非 steering 的 user.message 起点），elapsed 由后端计算；刷新/切标签/轮询不再从 0 计时，重启后连续累计；已完成返回 endedAt 与总 elapsed；无活跃 state/缓存淘汰时用事件回退（_event_run_timing）。不改变已有字段。runner UI 刷新测试桌面/手机各 11/11（2 图）；全量 288（287 passed + 1 skipped）；config 0.5.2。
- 运行中断自动续跑与延迟重试（0.5.0）：GET /api/sessions?id= 在会话有 pending auto-resume 时附带 auto_resume:{reason,attempts,maxAttempts,started,nextAt,deadlineAt,lastError,errorCode,unattended,automationRunId,taskId,runId}；wait_session 返回 retrying/retry；自动续跑记录存 auto_resumes 表。重启恢复：h2agent 停止保留 running 会话，启动后约 2 秒（H2AGENT_RESTART_RESUME_DELAY）自动续跑；自动化运行挂起并在重启后重连等待/报告。延迟重试：DSH 内建重试耗尽后仅对 TIMEOUT/TRANSPORT/EMPTY_RESPONSE/STREAM_CLOSED 等临时错误按 5m/15m/30m/60m/2h/4h（H2AGENT_AUTO_RETRY_DELAYS 可覆盖）重试，最后仍失败 gave_up；API 错误码/欠费不重试（auto.retry.skipped）；事件 auto.resume.scheduled/started、auto.retry.scheduled/gave_up/skipped/cancelled、user.message(autoResume=true)。用户新消息/插队/停止/删除取消待重试；同步 API 调用不等待外层延迟重试（Web 与自动化为目标）；auto UI 11/11（3 图）；全量 287 项（286 passed + 1 skipped）；config.json 0.5.0。

## 10. 错误码与限制

| HTTP | code | 说明 |
| --- | --- | --- |
| 400 | invalid_request / invalid_option / empty_message / invalid_attachment / empty_upload | 参数、模型/模式/权限、附件或空消息错误 |
| 401 | unauthorized / invalid_token | 缺少或无效/已吊销 Token |
| 404 | approval_not_found / question_not_found / run_not_found / session_missing | 待办不存在或属于他人 / run_id 不存在 / 会话不存在或无权 |
| 409 | preset_fixed / session_busy / no_api_session / approval_resolved / question_resolved | 模式已固定 / 会话运行中 / 尚未创建会话 / 待办已处理 |
| 413 | payload_too_large | 请求体 >512MB（单文件最多 8MB） |
| 415 | unsupported_media_type | 仅支持 JSON / multipart / urlencoded |
| 500 | run_failed / internal_error | 模型/运行失败（error 字段给出原因）或服务端异常 |
| 504 | timeout | 等待超时；运行可能仍在进行，用 /api/v1/run?wait=1 继续，或处理待审批/提问 |

- 单条消息文本上限 20000 字符；附件单次 ≤20 个（含 upload_ids）；附件/上下文引用均限长。
- 服务未启用 CORS；不要在浏览器端嵌入 Token；推荐 HTTPS 或可信内网；Token 泄漏请立即在「API配置」轮换或吊销。
- 模式固定、ptc 与插件提供模式仅 system（非 system 请求返回 400）、音频无原生输入为当前已知限制；API 审批/提问已可交互（0.8.0，见 §9），未提供自动审批开关（用 permission=auto 或自动化任务）。详见 README 相关版本/边界说明。
- 会话分支为事件复制 + 首轮转录上下文而非 DSH 原生 fork；已编辑文件卡片读取工作区全部未提交 git 改动（非本轮 diff）；删除 .h2 会清空会话/密钥/用户工作区/插件启用状态（bootstrap 重建运行骨架）；详见 README 相关版本/边界说明。

## 11. 插件 API（Web 会话）与近期修订

### 11.1 插件管理（Cookie 会话；写操作同源）

> 2026-12-23 后台任务更新：POST 的下载/安装/更新/上传/初始化/切换等慢动作改为后台任务并立即返回 `queued/job`，用 `job_status`/`job_list` 轮询；`GET /api/plugins` 不再同步初始化 profile。详见 §12.5。

- `GET /api/plugins`：在原有 `plugins/profile_plugins/mcp/tools/skills/market/counts` 基础上新增：
  - `feature_plugins`：`{features, items}`，含 memory / skill_learning / whale 与上传的原生插件（feature 键为 `whale` 或 `plugin:<id>`；字段 enabled/installed/active/format/version/license/builtin/removable/toggleable/默认关闭）。
  - `h2agent_plugins`：已安装 h2agent 原生插件（含 source bundled/upload 与 enabled）。
  - `plugin_registry`：已安装插件注册表（仅 system；非 system 置空）；`plugins` 项中 guard 版本/路径来自 `.h2/plugins`。
- `POST /api/plugins` 新增/扩展 action（JSON；写操作 same_origin）：
  - `upload_plugin`（仅 system）：`{action, filename, data_base64}`；不限制 zip/解压体积（HTTP 512MB 请求体；文件数 ≤20000）；校验 name/SemVer/Apache-2.0/LICENSE/入口/zip-slip/软链/内置 id 冲突；成功返回 catalog + `installed:{id,name,version,format,formats,license}` + `lanes_closed`。DSH 格式离线进共享 profile 并同步全部用户；原生格式默认关闭（`features.plugins[id]=false`）。
  - `remove_plugin`（仅 system）：可卸载上传/市场/profile 插件；内置插件 400；清理所有用户 profile node_modules/deps/bundles、shared、停用列表、compatibility.json、生成 patch/preset、`.h2/plugins`、原生 features；返回 `removed` 与 `lanes_closed`。
  - `toggle_plugin`：兼容原生插件（whale 等）、DSH 功能插件与 profile 插件；`toggle_feature` 现支持 `whale` 与 `plugin:<id>`（`{action:"toggle_feature",feature:"whale",enabled:true}`）。
  - `cua_status`（仅 system）：返回 computer-use 插件页的运行条件，响应字段为 `{plugin,installed,platform,supported,enabled,probed,checked_at,probe_error,elevated,helper_path,summary,items,notes}`；`items` 每项 `{id,label,state,required,detail,steps}`，`state` 为 `ok|missing|warn|pending|unknown|info|unsupported`。未启用时只返回当前系统的启用建议（macOS 辅助功能/屏幕录制；Windows 管理员权限/桌面会话/系统隐私说明），不启动 cua-mcp。启用后，若 `cua` MCP 资源已加载，则启动同一 `cua-mcp` profile 并仅执行固定只读的 `cua.getCapabilities()`（不弹权限、不执行桌面操作、不改插件设置）；失败时 `probed=false` 并给出 `probe_error`。探测在进程内串行，初始化/调用各 30 秒超时，POSIX 会清理进程组；`elevated` 在 Windows 来自本地进程令牌，`helper_path` 仅 macOS 有值。该响应反映权限/运行条件探测结果，不等于具体应用的授权或桌面动作已成功。
  - `market_search`：`agent_related` 按 category 或描述/关键词（tool/mcp/skill/agent/preset/工具/技能/智能体/预设）判定；返回 `installable/installed/enabled/blocked_reason/compat`。
  - `install_market`：安装前校验 `engines.dsh` 与 `peerDependencies` 中 `@deepseek-ai/dsh`/`@deepseek-ai/dsh-*`（不兼容 400 并给出原因，如 `dsh-mcp-client ~0.3.0-rc.4（runtime 0.3.0-rc.2）`）；成功后写共享清单、同步所有用户 profile（含 node_modules）、关闭全部泳道；返回 `installed_market`。
- `GET /api/plugin-assets?id=<plugin>&path=<rel>`：仅登录用户；只服务原生插件清单声明的 ui/css/assets 文件（如 `ui/h2a-whale.js`、`assets/whale-girl.png`）；未声明或越界 404；`cache-control: no-cache`、`x-content-type-options: nosniff`；未登录 401。
- `POST /api/cot-translation`：思考过程机器翻译（内置 `h2agent-cot-translation` 插件）。JSON `{text}`；仅当当前用户已启用该插件时可用（否则 403）；读取该用户插件配置（`provider` 默认 bing，可选 google；`target_language` 默认 auto，按当前中文界面解析为 zh），只翻译文本，不修改会话。文本最多 12000 字符，按空白分段且每段不超过 4000 字符；返回 `{translation, provider, target_language}`。上游错误返回 502 且不回显原文本。详见 README §77。
- `GET /api/usage`：`whale` 字段改由已启用原生插件 `usage_extra` hook 合并（仅 `features.whale=true` 时出现）；`balance`/`refresh` 语义不变（60s 保护期；并发对冲刺；失败回退上次余额；不回传 key）。
- `GET /api/system?what=health`（system）：`guard.plugin` 改查 `.h2/plugins/h2agent-guard/cordis.patch.yml`（兼容旧路径）；guard 版本 0.11.2；不含密钥。

### 11.2 0.11.1 修订（2026-12-21）

- **插件上传不限制大小**：upload_plugin 不再限制 zip 体积/解压体积（仅校验 zip-slip/软链/路径/清单/License/入口/内置 id/文件数 ≤20000）；HTTP max_body_bytes 12MB → 512MB（JSON base64 传输，memory 插件 zip 53MB → 约 71MB body；附件上传单文件 8MB 业务限制不变，413 阈值改为 512MB）。
- **记忆模型随插件 zip**：h2agent-memory-0.11.2.zip 内含 models/bge-small-zh-v1.5/（model.onnx 94MB，zip 约 53MB），解压到 .h2/plugins/h2agent-memory/models/；GET /api/memory 的 status.embedding 显示 available:true, ready_files:true, path:.../.h2/plugins/h2agent-memory/models/bge-small-zh-v1.5；仓库 ./models/ 已删除。
- **插件页收口**：无独立「系统内置与 h2agent 插件」卡片；GET /api/plugins 的 profile_plugins 现含 4 个内置 zip 项（置顶：guard/向量记忆/技能学习/鲸鱼娘余额挂件；字段 builtin/format/license/label/feature），与 profile/上传/市场插件同表；上传行在 profile 卡片内；feature_plugins/h2agent_plugins/plugin_registry 仍保留供 API 使用。
- **全部插件 0.11.2**：guard/memory/skill-learn/whale 经 .h2 修改→提升 version→repackage_plugin.py（DSH 加 --allow-dsh）重打包；旧 zip 移除；index.json/.h2/plugins/registry.json 同步；h2agent config.json 0.11.1。
- **guard 0.11.2 通用插件工具策略**：只读命名工具与 ops_*/带路径参数的未知写类插件工具走读/写路径守卫（工作区内允许、越界拒绝、核心 system 审批）；ops_remove 按写路径守卫；无路径非只读未知工具仍 system 审批 / 非 system 拒绝；ops_bash 仍 system 审批 / 非 system 拒绝；JS/Python parity 测试覆盖 ops_glob/ops_write_file/ops_remove/epub_status/epub_import/epub_build/future_bundle_tool/list_mcp_resources。

### 11.3 后台插件任务与 profile 非阻塞初始化（2026-12-23）

- 慢动作 `install_market`、`add_plugin`、`update_plugin`、`upload_plugin`、`init_profile`、`toggle_plugin`、`toggle_feature`，以及目录自动触发的内部 `prepare_profile`，进入进程内后台线程；`POST /api/plugins` 立即返回 `{ok:true, queued:true, job:{id,label,target,status,...}}`。`remove_plugin` 与本地开关仍同步。
- 轮询：`POST /api/plugins {action:"job_status", id:"job-..."}` 返回 `{ok:true, job:{...}}`；`{action:"job_list", active:true}` 返回当前用户进行中任务。状态为 `queued|running|success|error`，错误在 `job.error`。任务不做跨进程持久化，h2agent 进程存活期间可跨页面刷新查询；上传的 base64 不进入任务记录。
- system-only 动作和 `add_plugin` spec 等快速校验仍在入队前执行，非法请求立即 400/403；其余安装/下载错误进入 `job.error`。成功后的最终插件列表以重新 `GET /api/plugins` 为准。
- `GET /api/plugins` 与 `/plugins` 页面只读：目录请求不再同步调用 `_sync_managed_plugins`；若 profile 未初始化，则在构建目录后启动后台 `prepare_profile`（ensure_profile + 同步托管插件）。显式「初始化 profile」也走后台任务；前端通过 `job_list` 恢复活动任务显示，完成后提示刷新。
- 新增 profile 维护全局 RLock：`ensure_profile`、后台任务的整个执行和 `_ensure_lane` 启动/复用泳道共享该锁；因此后台安装/初始化期间新会话会等待，完成后自动继续，插件动作结束时仍按原逻辑关闭相关泳道。
- 前端 `/plugins`：`post()` 遇到 `queued` 自动轮询 `job_status`，完成后按原动作刷新；页面重载后 `resumeBackgroundJobs()` 用 `job_list` 恢复活动任务状态。后台任务/安装的测试见 `tests/unit/test_h2agent_plugin_jobs.py`。
