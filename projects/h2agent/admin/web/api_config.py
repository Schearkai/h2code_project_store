"""
# h2agent API 配置页渲染实现 / h2agent API config page renderer

由 http/api_config.py 加载：展示每用户 API Base URL / Token（复制/轮换/吊销）、API 专用会话
（查看/打开/调整模型/推理/权限/重建）、流式与非流式 curl/Python 教程、字段与错误说明、
图片/音频等附件上传用法。Token 与配置只属于当前用户（.h2/users/<user>/h2agent/api.json）。

Renderer for /api_config: token, dedicated API session controls, model/reasoning adjustment,
curl/Python examples, fields/errors and upload usage.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import time
from typing import Any

ROLE_LABEL = {
    "read-only": "只读（read-only）",
    "workspace-write": "工作区可写（workspace-write）",
    "danger-full-access": "完全访问（danger-full-access）",
    "auto": "自动审批（auto）",
}
REASON_LABEL = {"off": "关闭（off）", "low": "低（low）", "high": "高（high）", "max": "最大（max）"}


def _fmt_time(stamp: Any) -> str:
    """# 时间戳转本地时间。Format epoch seconds."""
    try:
        value = float(stamp or 0)
    except (TypeError, ValueError):
        return "—"
    if value <= 0:
        return "—"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(value))


def _selected(value: str, current: str) -> str:
    """# select selected 属性。Selected attribute."""
    return " selected" if value == current else ""


def _code(text: str, esc: Any) -> str:
    """# 代码块。Code block."""
    return '<pre class="api-code"><code>' + esc(text) + "</code></pre>"


def _table(headers: list[str], rows: list[list[str]], esc: Any) -> str:
    """# 表格。API table."""
    head = "".join("<th>" + esc(item) + "</th>" for item in headers)
    body = "".join(
        "<tr>" + "".join("<td>" + cell + "</td>" for cell in row) + "</tr>" for row in rows
    )
    return '<div class="api-table-wrap"><table class="api-table"><thead><tr>' + head + "</tr></thead><tbody>" + body + "</tbody></table></div>"


def _endpoint(ui: Any, method: str, path: str, desc: str) -> str:
    """# 端点行。Endpoint row."""
    esc = ui.esc
    return (
        '<div class="api-endpoint"><span class="api-method api-method-' + esc(method.lower()) + '">'
        + esc(method) + '</span><code class="api-path">' + esc(path) + "</code>"
        + '<span class="api-endpoint-desc">' + esc(desc) + "</span></div>"
    )


def _token_card(data: dict[str, Any], esc: Any, ui: Any) -> str:
    """# Token 与接入信息卡片。Token card."""
    token = str(data.get("token") or "")
    base = str(data.get("base_url") or "")
    configured = bool(token)
    actions = (
        '<div class="api-actions">'
        + '<button class="btn btn-secondary btn-sm" type="button" data-api-copy="api-token-field">'
        + '<span class="api-btn-ico">' + ui.icon("copy", "", 14) + "</span>复制 Token</button>"
        + '<button class="btn btn-secondary btn-sm" type="button" data-api-action="rotate">'
        + ("轮换 Token" if configured else "生成 Token") + "</button>"
        + '<button class="btn btn-danger btn-sm" type="button" data-api-action="revoke"'
        + ("" if configured else " disabled") + ">吊销 Token</button></div>"
    )
    meta = (
        '<div class="api-meta">'
        + '<span>状态：' + ('<b class="api-on">已启用</b>' if configured else '<b class="api-off">未启用</b>') + "</span>"
        + '<span>创建：' + esc(_fmt_time(data.get("created_at"))) + "</span>"
        + '<span>最近使用：' + esc(_fmt_time(data.get("last_used_at"))) + "</span>"
        + '<span>Token 文件：<code>.h2/users/' + esc(str(data.get("user") or "<user>")) + "/h2agent/api.json</code>（0600）</span>"
        + "</div>"
    )
    return (
        '<section class="api-card" data-api-token-card>'
        + '<div class="api-card-head"><h2>接入信息</h2><span class="api-tag">Owner only</span></div>'
        + '<p class="api-hint">每用户独立 Token；所有 API 调用都复用该用户的唯一 API 专用会话（固定创建在 .h2/workspace/&lt;user&gt;/，不随当前打开的工作区变化）。'
        + "Token 只在本页展示与复制，请勿泄露；发现泄露请立即轮换或吊销。</p>"
        + '<div class="api-field"><label class="api-label" for="api-base-field">Base URL</label>'
        + '<div class="api-input-row"><input class="input api-input" id="api-base-field" type="text" readonly value="'
        + esc(base) + '"><button class="btn btn-secondary btn-sm" type="button" data-api-copy="api-base-field">复制</button></div></div>'
        + '<div class="api-field"><label class="api-label" for="api-token-field">API Token</label>'
        + '<div class="api-input-row"><input class="input api-input api-token-input" id="api-token-field" type="text" readonly value="'
        + esc(token) + '" placeholder="尚未生成，点击右侧「生成 Token」" autocomplete="off" spellcheck="false">'
        + '<button class="btn btn-secondary btn-sm" type="button" data-api-copy="api-token-field">复制</button></div></div>'
        + '<div class="api-inline-actions">' + actions + "</div>"
        + meta
        + '<div class="api-auth-note">请求头二选一：<code>Authorization: Bearer &lt;token&gt;</code> 或 <code>X-API-Key: &lt;token&gt;</code>；'
        + "API 不使用 Web Cookie，也不受同源限制（请勿在浏览器前端直接暴露 Token）。</div>"
        + "</section>"
    )


def _model_options(directory: list[dict[str, Any]], current: str, esc: Any) -> str:
    """# 模型下拉选项。Model options."""
    parts: list[str] = []
    seen: set[str] = set()
    for item in directory:
        model_id = str(item.get("id") or "")
        if not model_id:
            continue
        seen.add(model_id)
        label = model_id
        name = str(item.get("name") or "").strip()
        if name and name != model_id:
            label += " — " + name
        inputs = item.get("input_types") or []
        if "image" in inputs:
            label += " [图片]"
        parts.append('<option value="' + esc(model_id) + '"' + _selected(model_id, current) + ">" + esc(label) + "</option>")
    if current and current not in seen:
        parts.insert(0, '<option value="' + esc(current) + '" selected>' + esc(current) + "（当前）</option>")
    return "".join(parts)


def _session_card(session: dict[str, Any], defaults: dict[str, Any], esc: Any, ui: Any) -> str:
    """# API 会话卡片（查看/调整/重建）。API session card."""
    exists = bool(session.get("exists"))
    sid = str(session.get("session_id") or "")
    current_model = str(session.get("model") or "")
    current_reasoning = str(session.get("reasoning") or "")
    current_permission = str(session.get("permission") or "")
    default_model = str(defaults.get("model") or "")
    default_reasoning = str(defaults.get("reasoning") or "off")
    presets = [str(item) for item in (defaults.get("presets") or [])]
    current_preset = str(session.get("preset") or defaults.get("preset") or "standard")
    permissions = [str(item) for item in (defaults.get("permissions") or [])]
    reasoning_levels = [str(item) for item in (defaults.get("reasoning_levels") or [])]
    title = str(session.get("title") or "API 会话")
    if exists:
        state = (
            '<div class="api-session-head"><div><div class="api-session-title">' + esc(title)
            + ' <span class="api-tag"># ' + esc(sid) + "</span></div>"
            + '<div class="api-meta"><span>模式：<code>' + esc(str(session.get("preset") or "")) + "</code></span>"
            + "<span>状态：" + esc(str(session.get("status") or "idle")) + "</span>"
            + "<span>待审批：" + esc(str(session.get("pending_approvals") or 0)) + "</span>"
            + "<span>待回答：" + esc(str(session.get("pending_questions") or 0)) + "</span></div></div>"
            + '<a class="btn btn-secondary btn-sm" href="' + esc(str(session.get("url") or "/")) + '" target="_blank" rel="noopener">'
            + ui.icon("external", "", 14) + " 在对话页打开</a></div>"
        )
        last = str(session.get("last_reply") or "").strip()
        if last:
            state += '<div class="api-last"><span class="api-label">最近回复</span><div class="api-last-text">' + esc(last[:600]) + "</div></div>"
        controls = (
            '<div class="api-form-grid">'
            + '<label class="api-field"><span class="api-label">模型（仅 API 会话）</span><select class="input api-input" data-api-model>'
            + _model_options(list(defaults.get("model_directory") or []), current_model, esc)
            + "</select></label>"
            + '<label class="api-field"><span class="api-label">思考模式（reasoning）</span><select class="input api-input" data-api-reasoning>'
            + "".join('<option value="' + esc(item) + '"' + _selected(item, current_reasoning) + ">" + esc(REASON_LABEL.get(item, item)) + "</option>" for item in reasoning_levels)
            + "</select></label>"
            + '<label class="api-field"><span class="api-label">权限</span><select class="input api-input" data-api-permission>'
            + "".join('<option value="' + esc(item) + '"' + _selected(item, current_permission) + ">" + esc(ROLE_LABEL.get(item, item)) + "</option>" for item in permissions)
            + "</select></label>"
            + "</div>"
            + '<div class="api-inline-actions"><button class="btn btn-primary btn-sm" type="button" data-api-action="update_session">'
            + ui.icon("save", "", 14) + " 保存会话设置</button>"
            + '<span class="api-hint">只修改 API 会话，不改 Web 新会话默认值；不传 model/reasoning 时沿用这里的当前值。</span></div>'
        )
        rebuild = (
            '<details class="api-rebuild"><summary>重建 API 会话（切换模式 / 重置上下文）</summary>'
            + '<p class="api-hint">模式（preset）在会话创建时固定，运行中不能切换；重建会新建一个 API 会话并让后续 API 调用复用它，'
            + "旧会话仍保留在 Web 历史中。当前会话的模型/推理设置可继续用上方表单调整。</p>"
            + '<div class="api-inline-actions"><label class="api-field api-inline-field"><span class="api-label">新模式</span>'
            + '<select class="input api-input" data-api-preset>'
            + "".join('<option value="' + esc(item) + '"' + _selected(item, current_preset) + ">" + esc(item) + "</option>" for item in presets)
            + "</select></label>"
            + '<button class="btn btn-secondary btn-sm" type="button" data-api-action="reset_session">重建 API 会话</button></div></details>'
        )
        return (
            '<section class="api-card"><div class="api-card-head"><h2>API 专用会话</h2>'
            + '<span class="api-tag">Web 可见 · 模型可调</span></div>'
            + '<p class="api-hint">所有 API 调用共享这一会话的上下文与历史；可在对话页像普通会话一样查看、继续、审批或停止。</p>'
            + state + controls + rebuild + "</section>"
        )
    create = (
        '<div class="api-empty">尚未创建 API 会话：首次调用 <code>POST /api/v1/chat</code> 时会自动创建，'
        + "也可以在这里先创建并指定模式。</div>"
        + '<div class="api-inline-actions"><label class="api-field api-inline-field"><span class="api-label">模式（preset）</span>'
        + '<select class="input api-input" data-api-preset>'
        + "".join('<option value="' + esc(item) + '"' + _selected(item, current_preset) + ">" + esc(item) + "</option>" for item in presets)
        + "</select></label>"
        + '<button class="btn btn-primary btn-sm" type="button" data-api-action="reset_session">创建 API 会话</button>'
        + '<span class="api-hint">Web 新会话默认模型：<code>' + esc(default_model) + "</code>；默认思考模式：<code>"
        + esc(default_reasoning) + "</code>；默认权限：<code>" + esc(str(defaults.get("permission") or "")) + "</code>。</span></div>"
    )
    return (
        '<section class="api-card"><div class="api-card-head"><h2>API 专用会话</h2>'
        + '<span class="api-tag">Web 可见 · 模型可调</span></div>'
        + '<p class="api-hint">所有 API 调用复用同一会话；模式在创建时固定，模型/推理/权限可在下方或对话页调整。</p>'
        + create + "</section>"
    )


def _docs(ui: Any, base: str, esc: Any) -> str:
    """# 接口教程与用法。API tutorial docs."""
    endpoints = (
        _endpoint(ui, "POST", "/api/v1/chat", "发起一轮对话；stream=true 返回 SSE，否则返回 JSON")
        + _endpoint(ui, "GET", "/api/v1/session", "查看 API 会话、默认模型/模式与当前状态")
        + _endpoint(ui, "POST", "/api/v1/session", "action=reset|update|stop：重建 / 调整模型推理权限 / 停止")
        + _endpoint(ui, "GET", "/api/v1/models", "默认模型、模型目录、推理等级、模式与权限选项")
        + _endpoint(ui, "POST", "/api/v1/upload", "先上传附件（multipart 或 JSON），返回 upload_ids")
        + _endpoint(ui, "GET", "/api/v1/approvals", "查询本人待审批（交互式审批；等价 Web 审批弹窗）")
        + _endpoint(ui, "POST", "/api/v1/approvals", "{id, decision: allow|reject, scope: once|session}，运行继续")
        + _endpoint(ui, "GET", "/api/v1/questions", "查询本人待回答提问（问题/选项/多选）")
        + _endpoint(ui, "POST", "/api/v1/questions", "回答提问 {id, answer:{answers:[...]}}，运行继续")
        + _endpoint(ui, "GET", "/api/v1/run", "run_id 继续等待/取最终结果（wait=1；再次 pending 则继续处理）")
    )
    nl = chr(10)
    bs = chr(92)
    curl_sync = nl.join(
        [
            "curl -sS " + base + "/api/v1/chat " + bs,
            '  -H "Authorization: Bearer <YOUR_TOKEN>" ' + bs,
            '  -H "Content-Type: application/json" ' + bs,
            "  -d '" + json.dumps({"message": "你好，简单介绍一下你自己", "stream": False}, ensure_ascii=False) + "'",
        ]
    )
    curl_stream = nl.join(
        [
            "curl -N -sS " + base + "/api/v1/chat " + bs,
            '  -H "Authorization: Bearer <YOUR_TOKEN>" ' + bs,
            '  -H "Content-Type: application/json" ' + bs,
            "  -d '" + json.dumps({"message": "用三句话介绍 h2agent", "stream": True}, ensure_ascii=False) + "'",
        ]
    )
    curl_upload = nl.join(
        [
            "curl -sS " + base + "/api/v1/chat " + bs,
            '  -H "Authorization: Bearer <YOUR_TOKEN>" ' + bs,
            '  -F "message=请看这个文件并总结重点" ' + bs,
            '  -F "file=@/path/to/example.png" ' + bs,
            '  -F "stream=false"',
        ]
    )
    curl_model = nl.join(
        [
            "curl -sS " + base + "/api/v1/chat " + bs,
            '  -H "Authorization: Bearer <YOUR_TOKEN>" ' + bs,
            '  -H "Content-Type: application/json" ' + bs,
            "  -d '" + json.dumps(
                {
                    "message": "分析这个需求",
                    "model": "deepseek-flash",
                    "reasoning": "high",
                    "preset": "standard",
                    "permission": "workspace-write",
                    "timeout": 300,
                },
                ensure_ascii=False,
            ) + "'",
        ]
    )
    curl_session = nl.join(
        [
            "curl -sS " + base + "/api/v1/session -H 'Authorization: Bearer <YOUR_TOKEN>'",
            "curl -sS " + base + "/api/v1/session " + bs,
            '  -H "Authorization: Bearer <YOUR_TOKEN>" -H "Content-Type: application/json" ' + bs,
            "  -d '" + json.dumps({"action": "reset", "preset": "chat"}) + "'",
        ]
    )
    curl_interactive = nl.join(
        [
            "# 1) 发起（非流式默认 defer）：需审批时立即返回 status=pending、run_id、pending_approvals",
            "curl -sS " + base + "/api/v1/chat " + bs,
            '  -H "Authorization: Bearer <YOUR_TOKEN>" -H "Content-Type: application/json" ' + bs,
            "  -d '" + json.dumps({"message": "用 bash 写入 /abs/project/sys/demo.txt", "stream": False, "approval_mode": "defer"}, ensure_ascii=False) + "'",
            "",
            "# 2) 允许一次（本会话内允许 scope=session；拒绝 decision=reject）",
            "curl -sS " + base + "/api/v1/approvals " + bs,
            '  -H "Authorization: Bearer <YOUR_TOKEN>" -H "Content-Type: application/json" ' + bs,
            "  -d '" + json.dumps({"id": "ap-...", "decision": "allow", "scope": "once"}) + "'",
            "",
            "# 3) 继续等待最终结果；若再次 pending（如沙箱提升审批）重复 2-3",
            "curl -sS '" + base + "/api/v1/run?run_id=run-...&wait=1&timeout=120' " + bs,
            '  -H "Authorization: Bearer <YOUR_TOKEN>"',
            "",
            "# 提问：GET /api/v1/questions -> POST /api/v1/questions -> GET /api/v1/run?wait=1",
            "# SSE：收到 pending/approval.request 后同样调用 approvals/questions，运行继续到 done",
        ]
    )
    py = nl.join(
        [
            "import requests",
            'BASE = "' + base + '"',
            'HEADERS = {"Authorization": "Bearer <YOUR_TOKEN>"}',
            "",
            "# 非流式：一次返回完整 JSON（reply / usage / finish_reason / session_id）",
            'r = requests.post(BASE + "/api/v1/chat", headers=HEADERS,',
            '                  json={"message": "你好", "stream": False}, timeout=200)',
            'print(r.json().get("reply"))',
            "",
            "# 流式：SSE（event: meta/assistant.message/tool.call/.../done）",
            'r = requests.post(BASE + "/api/v1/chat", headers=HEADERS,',
            '                  json={"message": "写一首短诗", "stream": True}, stream=True, timeout=300)',
            "for line in r.iter_lines(decode_unicode=True):",
            "    if line:",
            "        print(line)",
        ]
    )
    upload_json = nl.join(
        [
            "POST " + base + "/api/v1/chat  (multipart)",
            "  fields: message=...  file=@image.png（可多个 file）  stream=false",
            "",
            "POST " + base + "/api/v1/chat  (JSON + base64)",
            "  " + json.dumps(
                {
                    "message": "听听这段录音并转写要点",
                    "attachments": [
                        {"filename": "voice.m4a", "mime": "audio/mp4", "data": "<base64>"}
                    ],
                },
                ensure_ascii=False,
            ),
            "",
            "POST " + base + "/api/v1/upload  (先传后引用)",
            "  curl -sS ... -H 'Authorization: Bearer <YOUR_TOKEN>' -F 'file=@a.png'",
            '  -> {"ok":true,"upload_ids":["up_..."]}',
            '  再 POST /api/v1/chat  {"message":"看图","upload_ids":["up_..."]}',
        ]
    )
    fields = _table(
        ["字段", "类型", "说明"],
        [
            ["message", "string", "用户输入；为空时至少带一个附件或 upload_ids。也兼容 messages（只取最后一条 user 文本）"],
            ["stream", "bool", "true 返回 SSE；false/省略返回 JSON。Accept: text/event-stream 也可触发流式"],
            ["model", "string", "可选；省略时用 API 会话当前模型（默认=用户默认模型）；显式传入只更新 API 会话"],
            ["reasoning", "string", "可选；off/low/high/max；省略时用会话当前值（默认=用户默认思考模式）"],
            ["preset", "string", "可选；基础模式 standard/chat/ptc/minimal/cordis；已启用插件提供的模式（插件包 presets/<id>.patch.yml）也会自动加入 system 可用 presets；"
             "仅首次调用或重建会话时生效，已固定后不同值返回 409。ptc 与插件模式仅 system；其他角色仅 standard/chat/minimal/cordis"],
            ["permission", "string", "可选；read-only/workspace-write/danger-full-access/auto；省略用创建时默认，可更新 API 会话"],
            ["approval_mode", "string", "非流式：defer（默认；遇审批/提问立即返回 pending，再用 /api/v1/run 继续）或 wait（保持到结束/超时，审批可并发处理）；流式忽略"],
            ["timeout", "number", "非流式等待/流式总时长上限，5–600 秒，默认 180；超时返回 504 或 error 事件"],
            ["attachments", "array", "JSON base64 附件：[{filename,mime,data}]（data 可为纯 base64 或 data URL）；≤10 个、单文件 ≤8MB"],
            ["files", "multipart", "multipart 文件字段（file/files/image/audio 等），可同时带 message 等文本字段"],
            ["upload_ids", "array", "引用 /api/v1/upload 返回的 upload id；与 attachments 合计 ≤20 个"],
            ["context_refs", "array", "引用该用户其他会话作为上下文（session id 或标题列表，最多 3 个）；Web 会话框可用 @<会话标题> 触发同样注入"],
        ],
        esc,
    )
    events = _table(
        ["SSE event", "说明"],
        [
            ["meta", "开始：session_id/title/preset/model/reasoning/run_id/web_url"],
            ["assistant.message / thinking.message", "助手回复文本 / 思考文本（各步骤到达时推送）"],
            ["tool.call / tool.result / tool.ptc.*", "工具调用与结果（过大结果会标记 truncated）"],
            ["assistant.usage", "Token 用量与步骤用时"],
            ["context.injection / approval.* 等", "上下文注入（运行时/计划模式/@引用会话）、审批/提问等会话事件；pending 事件含完整 approvals/questions 与 hint"],
            ["compaction.start / compaction.summary / compaction.end", "上下文压缩（手动 /compact 或自动压力触发）；summary 可能较大，data 超过 48KB 时会标记 truncated"],
            ["pending", "存在待审批/待回答时推送：approvals/questions/approval_count/question_count/hint；可调用 POST /api/v1/approvals 或 /api/v1/questions 继续"],
            ["done", "成功结束：reply/finish_reason/usage/tool_calls/compactions/session_id 等完整结果"],
            ["error", "失败/超时：{ok:false, code, message, session_id, run_id, pending_*, web_url}"],
        ],
        esc,
    )
    errors = _table(
        ["HTTP", "code", "含义/处理"],
        [
            ["401", "unauthorized / invalid_token", "缺少或无效 Token；在 更多→API配置 复制或重新生成"],
            ["400", "invalid_request / invalid_option / invalid_attachment", "参数、模型/模式/权限或附件不合法"],
            ["404", "approval_not_found / question_not_found / run_not_found / session_missing", "待办不存在或属于他人 / run_id 不存在 / 会话不存在"],
            ["409", "preset_fixed / session_busy / no_api_session / approval_resolved / question_resolved", "模式已固定 / 会话运行中 / 尚未创建会话 / 待办已处理"],
            ["413", "payload_too_large", "请求体超过 12MB；单文件最多 8MB"],
            ["415", "unsupported_media_type", "仅支持 JSON / multipart / urlencoded"],
            ["500", "run_failed / internal_error", "模型或运行失败；查看 error 字段与 Web 会话"],
            ["504", "timeout", "等待超时；用 /api/v1/run?wait=1 继续，或处理待审批/提问；也可打开 Web 会话"],
        ],
        esc,
    )
    return (
        '<section class="api-card"><div class="api-card-head"><h2>接口教程与用法</h2>'
        + '<span class="api-tag">Bearer Token · 流式/非流式</span></div>'
        + '<p class="api-hint">把 <code>&lt;YOUR_TOKEN&gt;</code> 替换为本页上方的 Token；Base URL 已按当前访问地址生成。'
        + "接口与字段可能随版本演进，以本页与 <code>docs/API.md</code> 为准。</p>"
        + '<div class="api-sub"><h3>接口列表</h3>' + endpoints + "</div>"
        + '<div class="api-doc-grid">'
        + '<div><h3>非流式（JSON）</h3>' + _code(curl_sync, esc) + "</div>"
        + '<div><h3>流式（SSE）</h3>' + _code(curl_stream, esc) + "</div>"
        + "</div>"
        + '<div class="api-doc-grid">'
        + '<div><h3>模型 / 思考模式 / 模式 / 权限</h3>' + _code(curl_model, esc) + "</div>"
        + '<div><h3>会话查询与重建（切换模式）</h3>' + _code(curl_session, esc) + "</div>"
        + "</div>"
        + '<h3>交互式审批/提问（defer 流程，等价 Web 弹窗确认）</h3>' + _code(curl_interactive, esc)
        + '<div class="api-doc-grid">'
        + '<div><h3>multipart 直接上传并对话</h3>' + _code(curl_upload, esc) + "</div>"
        + '<div><h3>先上传再引用 / JSON base64</h3>' + _code(upload_json, esc) + "</div>"
        + "</div>"
        + "<h3>Python 示例</h3>" + _code(py, esc)
        + "<h3>请求字段</h3>" + fields
        + "<h3>流式事件（SSE）</h3>" + events
        + "<h3>错误与限制</h3>" + errors
        + '<ul class="api-notes">'
        + "<li><b>专用会话复用：</b>每个用户只有一个 API 会话；首次调用自动创建（标题「API 会话」），之后所有 API 请求共享同一上下文与历史；"
        + "Web 对话页/会话列表可见，可用链接 <code>/?session=&lt;id&gt;</code> 打开并调整模型、推理、权限、审批或停止。</li>"
        + "<li><b>模型与思考模式：</b>不传 <code>model</code>/<code>reasoning</code> 时沿用 API 会话当前值（创建时取自用户默认模型与默认思考模式）；"
        + "显式传入只更新 API 会话，不改变 Web 新会话默认值；也可在 API 配置页或对话页修改。</li>"
        + "<li><b>模式（preset）：</b>DSH 会话创建时固定模式；首次调用传 <code>preset</code> 或先 <code>POST /api/v1/session {action:reset}</code> 选模式；"
        + "之后传不同 preset 返回 409；重建会新建会话并保留旧历史。</li>"
        + "<li><b>图片与音频：</b>图片附件在模型声明支持图片时作为视觉输入（模型目录需勾选“图片”，否则 400）；"
        + "音频及其他文件会安全落盘并把文件路径作为附件说明交给模型（DSH 0.3.0-rc2 桥接当前无原生音频输入块），"
        + "模型可读取文件/转写工具处理；附件仅属于当前用户与 API 会话，单文件 ≤8MB、单次 ≤10 个。</li>"
        + "<li><b>交互式审批与提问（0.8.0）：</b>运行等待确认时可直接用 API 处理，等价于 Web 弹窗："
        + "非流式默认 <code>approval_mode=defer</code> 立即返回 <code>status=pending</code> 与 <code>pending_approvals</code>/<code>pending_questions</code>、<code>run_id</code>；"
        + "调用 <code>POST /api/v1/approvals</code>（allow/reject，core 可 scope=session）或 <code>POST /api/v1/questions</code> 后，"
        + "用 <code>GET /api/v1/run?run_id=...&amp;wait=1</code> 取最终结果；若再次 pending（如 core 审批后沙箱提升审批）继续循环。"
        + "流式 SSE 同样在收到 pending/approval.request 后调用上述 API，运行继续到 done；<code>approval_mode=wait</code> 保持请求但不阻塞服务，可由另一请求并发审批。"
        + "非 system 越界写仍被守卫直接拒绝；无人值守可用 <code>permission=&quot;auto&quot;</code> 或自动化任务。</li>"
        + "<li><b>安全：</b>Token 仅本人可见，文件 0600；请通过 HTTPS 或可信内网调用；轮换/吊销后旧 Token 立即失效；"
        + "服务未启用浏览器 CORS，推荐在服务端调用，不要在前端页面直接嵌入 Token。</li>"
        + "<li><b>模式与角色提示：</b>基础模式 standard/chat/ptc/minimal/cordis；已启用插件提供的模式（插件包 presets/<id>.patch.yml）会自动加入 system 可用 presets（停用/卸载即消失）；"
        + "ptc 与插件模式仅 system（非 system 的 run_code 被 workspace-only 护栏拒绝；API/settings/create 已按角色过滤，非 system 仅 standard/chat/minimal/cordis，默认回退 standard）。"
        + "内置 h2code-dev MCP（7 工具）仅 system 挂载：standard/cordis/minimal/chat 直接可见；ptc 在 run_code 内全部 host 绑定可用。</li>"
        + "<li><b>上下文与压缩：</b>API 会话与 Web 会话使用同一 DSH 会话与上下文管理（注入/压缩/工具目录更新等由 h2agent 与 DSH 统一处理）；"
        + "API 不需要也不应重复发送历史消息。消息以 <code>/</code> 开头时按 DSH 指令处理，例如 <code>/compact</code>（手动压缩上下文，返回 compactions 与命令结果文本）、"
        + "<code>/plan</code>（计划模式，通常无 assistant 文本，以 plan.mode/context.injection 事件为准）、<code>/goal</code>（目标）、<code>/feedback</code>；以事件/字段为准。</li>"
        + "<li><b>上下文注入：</b>Web 会话框输入 <code>@&lt;会话标题&gt;</code> 可引用该用户其他会话的近期上下文（最多 3 个，作为只读参考块注入并记录 context.injection 事件，不改变原始消息）；"
        + "API 可在请求中传 <code>context_refs</code>（session id 或标题列表）实现同样效果。附件图片/文件也会进入上下文。</li>"
        + "</ul></section>"
    )


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染 API 配置页。Render API config page."""
    esc = ui.esc
    actor = ui.actor(ctx, request)
    user = str(actor[0] if actor else "")
    profile = actor[1] if actor and len(actor) > 1 else {}
    role = str((profile or {}).get("role") or "user")
    home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
    home.ensure_user(ctx, user, role)
    access = ctx.module.load_module("h2agent/admin/api_access")
    data = access.status(ctx, user, role, request)
    data["user"] = user
    defaults = data.get("defaults") or {}
    session = data.get("session") or {}
    base = str(data.get("base_url") or "")
    header = ui.page_head(
        "API配置",
        "每用户独立 API 接口与 Token：专用会话复用全部上下文，支持流式 SSE 与非流式 JSON、模型与思考模式默认/覆盖、模式与权限选择、图片/音频等附件上传；API 会话在 Web 端可见并可调整模型。",
        [
            ui.button("打开 API 会话", variant="secondary", size="sm", icon_name="message", href=str(session.get("url") or "/")),
            ui.button("对话首页", variant="secondary", size="sm", icon_name="send", href="/"),
            ui.button("刷新", variant="secondary", size="sm", icon_name="refresh", href="/api_config"),
        ],
        icon_name="key",
    )
    note = ui.note(
        "API 与 Web 共用同一账号体系与会话运行时：API 会话就是用户区里的一个普通 DSH 会话（标题「API 会话」），"
        "可在对话页查看、继续、审批与停止。Token 属于敏感凭据，只在本页展示；请勿提交到仓库或分享给他人。",
        tone="info",
    )
    error = ui.error_line(attrs="data-api-error")
    ok_line = ui.text("", size="sm", tone="success", attrs="data-api-ok")
    content = ui.stack(
        header,
        note,
        error,
        ok_line,
        _token_card(data, esc, ui),
        _session_card(session, defaults, esc, ui),
        _docs(ui, base, esc),
        gap="lg",
        class_name="ui-page api-page",
    )
    return ui.page(
        ctx,
        request,
        active="api_config",
        title="API配置",
        content=content,
        extra_css=[
            "/static/css/h2agent.css",
            "/static/css/h2a-pages.css",
            "/static/css/h2a-api.css",
        ],
        extra_js=["/static/js/pages/api-config.js"],
    )
