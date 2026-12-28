"""
# h2agent API 服务 / h2agent API service

提供 /api/v1/chat、/api/v1/session、/api/v1/models、/api/v1/upload 的业务实现：
- Token 鉴权（api_access）；JSON / multipart 请求解析；图片/音频等附件先落盘为 upload 再关联消息；
- 每用户唯一 API 会话复用（首次自动创建；显式 model/reasoning/permission 只更新该会话，不写入用户默认值）；
- 非流式等待 run 结束返回 JSON；流式返回 SSE（meta / 会话事件 / pending / done 或 error）；
- 交互式审批/提问：defer 立即返回 pending，approvals/questions/run 端点支持审批/回答后继续；wait 非阻塞等待。
- 兼容 OpenAI 风格 messages（只取最后一条 user 文本；历史由 API 会话自身保存，不重复传入）。

Business logic behind /api/v1/*: token auth, payload parsing (JSON + multipart), attachments,
dedicated reusable API session, non-stream wait and SSE streaming.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import mimetypes
import time
from email.parser import BytesParser
from email.policy import default as EMAIL_POLICY
from typing import Any
from urllib.parse import parse_qs

from h2code.server import Response

LOG = logging.getLogger("h2agent.api")
SSE_MEDIA = "text/event-stream; charset=utf-8"
MAX_BODY_BYTES = 12 * 1024 * 1024
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_FILES = 10
MAX_MESSAGE_CHARS = 20000
MAX_UPLOADS_PER_TURN = 20
DEFAULT_TIMEOUT = 180.0
MIN_TIMEOUT = 5.0
MAX_TIMEOUT = 600.0
BUSY_WAIT_SECONDS = 15.0
POLL_SECONDS = 0.2
APPROVAL_MODES = ("defer", "wait")
SSE_EVENT_MAX_BYTES = 48_000
SSE_MAX_EVENTS = 1500
NO_STORE = {"cache-control": "no-store"}
_SKIP_SSE_TYPES = {
    "request.header",
    "request.context",
    "system.message",
    "step.start",
    "step.end",
    "turn.start",
    "turn.end",
}


def _home(ctx: Any) -> Any:
    """# Home 单例。Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _sessions(ctx: Any) -> Any:
    """# SessionService 单例。SessionService singleton."""
    return ctx.module.load("h2agent/admin/sessions", class_name="SessionService", singleton=True)


def _bridge(ctx: Any) -> Any:
    """# Bridge 单例。Bridge singleton."""
    return ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)


def _access(ctx: Any) -> Any:
    """# api_access 模块。API access module."""
    return ctx.module.load_module("h2agent/admin/api_access")


def _api_error(
    ctx: Any, status: int, code: str, message: str, details: Any = None
) -> Any:
    """# 构造 ApiError（经 api_access 模块）。Build ApiError."""
    return _access(ctx).ApiError(
        status, code, message, details if isinstance(details, dict) else {}
    )


def _error_response(error: Any) -> Response:
    """# 统一 JSON 错误响应。Uniform JSON error response."""
    payload: dict[str, Any] = {"ok": False, "code": str(error.code), "message": str(error.message)}
    if getattr(error, "details", None):
        payload["details"] = error.details
    headers = dict(NO_STORE)
    if int(error.status) == 401:
        headers["www-authenticate"] = 'Bearer realm="h2agent"'
    return Response.json(payload, status=int(error.status), headers=headers)


def _as_bool(value: Any, default: bool = False) -> bool:
    """# 解析布尔值。Parse bool-ish value."""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _clean(value: Any, limit: int = 200) -> str:
    """# 单行字符串清洗。Clean single-line text."""
    if value is None or isinstance(value, (dict, list)):
        return ""
    return " ".join(str(value).split())[:limit]


def _message_text(value: Any, limit: int = MAX_MESSAGE_CHARS) -> str:
    """# 从字符串/内容块/消息列表提取用户文本。Extract user message text."""
    if isinstance(value, str):
        return value.strip()[:limit]
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if item.get("type") == "text" or "text" in item:
                    parts.append(str(item.get("text") or ""))
        return chr(10).join(part for part in parts if part).strip()[:limit]
    if isinstance(value, dict):
        return _message_text(value.get("content", ""), limit)
    return ""


def _messages_text(messages: Any) -> str:
    """# OpenAI 风格 messages：只取最后一条 user 文本（历史由 API 会话保存）。Last user message."""
    if not isinstance(messages, list):
        return ""
    for item in reversed(messages):
        if isinstance(item, dict) and str(item.get("role") or "") == "user":
            return _message_text(item.get("content"))
    return ""


def _content_type(request: Any) -> str:
    """# 请求媒体类型（小写，去参数）。Request media type."""
    return str(request.header("content-type", "") or "").split(";", 1)[0].strip().lower()


def _parse_multipart(request: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """# 解析 multipart/form-data（文件 + 文本字段）。Parse multipart request."""
    ctype = str(request.header("content-type", "") or "")
    if "boundary=" not in ctype:
        raise ValueError("multipart boundary missing")
    raw = (
        b"Content-Type: " + ctype.encode("latin-1", "replace") + b"\r\n"
        b"MIME-Version: 1.0" + b"\r\n\r\n" + (request.body or b"")
    )
    try:
        message = BytesParser(policy=EMAIL_POLICY).parsebytes(raw)
    except Exception as exc:  # noqa: BLE001 - parser boundary
        raise ValueError("invalid multipart body") from exc
    if not message.is_multipart():
        raise ValueError("invalid multipart body")
    fields: dict[str, Any] = {}
    files: list[dict[str, Any]] = []
    for part in message.iter_parts():
        name = str(part.get_param("name", header="content-disposition") or "")
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        is_file = bool(filename) or part.get_content_disposition() == "attachment"
        is_file = is_file or name in {"file", "files", "image", "audio", "upload", "attachment"}
        if is_file:
            if len(files) >= MAX_FILES:
                raise ValueError("too many files")
            mime = str(part.get_content_type() or "application/octet-stream")
            if mime == "application/octet-stream" and filename:
                mime = mimetypes.guess_type(filename)[0] or mime
            files.append({"filename": filename or name or "file", "mime": mime, "raw": payload})
            continue
        if name:
            fields[name] = payload.decode("utf-8", "replace")[:MAX_MESSAGE_CHARS]
    return fields, files


def _decode_attachment(item: dict[str, Any]) -> dict[str, Any]:
    """# 归一化单个 JSON/内存附件为 {filename,mime,raw}。Normalize one attachment."""
    filename = _clean(
        item.get("filename") or item.get("name") or item.get("file_name") or "file", 200
    ) or "file"
    mime = _clean(
        item.get("mime") or item.get("mime_type") or item.get("content_type") or "", 100
    )
    if not mime:
        mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    value = item.get("raw")
    if value is None:
        value = item.get("data")
    if value is None:
        value = item.get("base64")
    if value is None:
        value = item.get("content")
    if isinstance(value, bytes):
        raw = value
    elif isinstance(value, str):
        text = value.strip()
        if text.startswith("data:") and "," in text:
            text = text.split(",", 1)[1]
        try:
            raw = base64.b64decode(text, validate=True)
        except Exception as exc:  # noqa: BLE001 - user input
            raise ValueError("附件不是有效的 base64：" + filename) from exc
    else:
        raise ValueError("附件缺少 data/base64 字段：" + filename)
    if not raw:
        raise ValueError("附件为空：" + filename)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("附件超过 8MB 上限：" + filename)
    return {"filename": filename, "mime": mime, "raw": raw}


def _normalize_payload(
    raw: dict[str, Any], files: list[dict[str, Any]], request: Any
) -> dict[str, Any]:
    """# 归一化 chat/upload 请求字段。Normalize request payload."""
    message = ""
    for key in ("message", "text", "prompt", "content"):
        if key in raw and raw.get(key) not in (None, ""):
            message = _message_text(raw.get(key))
            break
    if not message and isinstance(raw.get("messages"), list):
        message = _messages_text(raw.get("messages"))
    if len(message) > MAX_MESSAGE_CHARS:
        message = message[:MAX_MESSAGE_CHARS] + chr(10) + "…（已截断）"
    accept = str(request.header("accept", "") or "").lower()
    if "stream" in raw:
        stream = _as_bool(raw.get("stream"))
    else:
        stream = "text/event-stream" in accept
    upload_ids: list[str] = []
    raw_ids = raw.get("upload_ids")
    if isinstance(raw_ids, str):
        stripped = raw_ids.strip()
        if stripped.startswith("["):
            try:
                raw_ids = json.loads(stripped)
            except ValueError:
                raw_ids = [item.strip() for item in stripped.split(",") if item.strip()]
        else:
            raw_ids = [item.strip() for item in stripped.split(",") if item.strip()]
    if isinstance(raw_ids, list):
        upload_ids = [str(item) for item in raw_ids if str(item)][:MAX_UPLOADS_PER_TURN]
    attachments: list[dict[str, Any]] = []
    for item in files:
        attachments.append(_decode_attachment(item))
    extra_raw = raw.get("attachments")
    if extra_raw is None:
        extra_raw = raw.get("files")
    if isinstance(extra_raw, list):
        for item in extra_raw:
            if not isinstance(item, dict):
                raise ValueError("附件项必须是对象（filename/mime/data）")
            attachments.append(_decode_attachment(item))
    if len(attachments) > MAX_FILES:
        raise ValueError("附件数量超过上限（最多 " + str(MAX_FILES) + " 个）")
    try:
        timeout = float(raw.get("timeout") or DEFAULT_TIMEOUT)
    except (TypeError, ValueError):
        timeout = DEFAULT_TIMEOUT
    timeout = max(MIN_TIMEOUT, min(MAX_TIMEOUT, timeout))
    approval_mode = str(raw.get("approval_mode") or "").strip().lower()
    if approval_mode not in ("", *APPROVAL_MODES):
        raise ValueError("approval_mode 仅支持 defer 或 wait")
    if not approval_mode:
        approval_mode = "defer"
    preset = _clean(raw.get("preset"), 40)
    permission = _clean(raw.get("permission"), 40)
    refs_raw = raw.get("context_refs")
    context_refs: list[Any] = []
    if isinstance(refs_raw, list):
        for item in refs_raw[:10]:
            if isinstance(item, dict):
                key = _clean(
                    item.get("id") or item.get("session_id") or item.get("title") or "", 120
                )
                if key:
                    context_refs.append(key)
            elif item:
                key = _clean(item, 120)
                if key:
                    context_refs.append(key)
    elif isinstance(refs_raw, str) and refs_raw.strip():
        context_refs = [refs_raw.strip()[:120]]
    return {
        "message": message,
        "stream": stream,
        "model": _clean(raw.get("model"), 120),
        "reasoning": _clean(raw.get("reasoning"), 20),
        "preset": preset,
        "permission": permission,
        "upload_ids": upload_ids,
        "attachments": attachments,
        "context_refs": context_refs,
        "timeout": timeout,
        "approval_mode": approval_mode,
        "messages": raw.get("messages"),
    }


def parse_request(ctx: Any, request: Any) -> dict[str, Any]:
    """# 解析 JSON/multipart/form 请求；失败抛 ApiError。Parse API request."""
    body = request.body or b""
    if len(body) > MAX_BODY_BYTES:
        raise _api_error(ctx, 413, "payload_too_large", "请求体超过 12MB 上限")
    media = _content_type(request)
    files: list[dict[str, Any]] = []
    raw: dict[str, Any] = {}
    try:
        if media == "application/json" or (not media and body.lstrip().startswith(b"{")):
            try:
                parsed = json.loads(body.decode("utf-8")) if body else {}
            except Exception as exc:  # noqa: BLE001 - user input
                raise ValueError("请求体不是有效的 JSON") from exc
            if not isinstance(parsed, dict):
                raise ValueError("JSON 请求体必须是对象")
            raw = parsed
        elif media == "multipart/form-data":
            raw, files = _parse_multipart(request)
        elif media == "application/x-www-form-urlencoded":
            try:
                form = parse_qs(body.decode("utf-8"), keep_blank_values=True)
            except Exception as exc:  # noqa: BLE001 - user input
                raise ValueError("表单请求体解析失败") from exc
            raw = {key: values[0] for key, values in form.items() if values}
        else:
            raise _api_error(
                ctx,
                415,
                "unsupported_media_type",
                "仅支持 application/json、multipart/form-data、application/x-www-form-urlencoded",
            )
        return _normalize_payload(raw, files, request)
    except Exception as exc:  # noqa: BLE001 - validation boundary
        if hasattr(exc, "status") and hasattr(exc, "code"):
            raise
        raise _api_error(ctx, 400, "invalid_request", str(exc) or "请求参数错误") from exc


def _store_attachments(
    ctx: Any, user: str, session_id: str, attachments: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """# 附件落盘为会话 upload 并返回公开信息（不含路径）。Store attachments as uploads."""
    sessions = _sessions(ctx)
    uploads: list[dict[str, Any]] = []
    for item in attachments:
        encoded = base64.b64encode(item["raw"]).decode("ascii")
        try:
            result = sessions.upload(
                ctx,
                user,
                {
                    "session_id": session_id,
                    "filename": item["filename"],
                    "mime": item["mime"],
                    "data": encoded,
                },
            )
        except ValueError as exc:
            raise _api_error(ctx, 400, "invalid_attachment", str(exc)) from exc
        upload = result.get("upload") if isinstance(result, dict) else None
        if isinstance(upload, dict):
            uploads.append(upload)
    return uploads


def _max_seq(ctx: Any, session_id: str) -> int:
    """# 会话当前最大事件序号。Current max event seq."""
    try:
        store = ctx.module.load_module("h2agent/admin/store")
        row = store.query_one(
            ctx,
            "SELECT COALESCE(MAX(seq), 0) AS seq FROM session_events WHERE session_id = ?",
            (session_id,),
        )
        return int((row or {}).get("seq") or 0)
    except Exception:  # noqa: BLE001 - baseline best effort
        return 0


def _session_row(ctx: Any, user: str, session_id: str) -> dict[str, Any]:
    """# 读取会话并转为公开字段。Load public session row."""
    sessions = _sessions(ctx)
    return sessions.public(sessions._row(ctx, user, session_id))


def _meta(row: dict[str, Any], run_id: str, stream: bool) -> dict[str, Any]:
    """# API 会话/运行元信息。Run metadata."""
    return {
        "session_id": str(row.get("id") or ""),
        "title": str(row.get("title") or ""),
        "preset": str(row.get("preset") or ""),
        "permission": str(row.get("permission") or ""),
        "model": str(row.get("model") or ""),
        "reasoning": str(row.get("reasoning") or ""),
        "run_id": run_id,
        "stream": bool(stream),
        "web_url": "/?session=" + str(row.get("id") or ""),
    }


def _api_approval(item: Any) -> dict[str, Any]:
    """# 审批公开字段（API 交互式审批用；不暴露内部路径/参数）。Public approval for API."""
    row = item if isinstance(item, dict) else {}
    scope = str(row.get("scope") or "")
    core = scope == "core"
    return {
        "id": str(row.get("id") or ""),
        "session_id": str(row.get("session_id") or ""),
        "tool_name": str(row.get("tool_name") or ""),
        "call_id": str(row.get("call_id") or ""),
        "reason": str(row.get("reason") or ""),
        "scope": scope,
        "core": core,
        "supports_session_grant": core,
        "status": str(row.get("status") or "pending"),
        "created_at": row.get("created_at") or 0,
    }


def _api_question(item: Any) -> dict[str, Any]:
    """# 提问公开字段（选项统一为标签列表，便于 API 选择/自定义回答）。Public question for API."""
    row = item if isinstance(item, dict) else {}
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    raw_questions = payload.get("questions") if isinstance(payload.get("questions"), list) else []
    questions: list[dict[str, Any]] = []
    for raw in raw_questions:
        if not isinstance(raw, dict):
            continue
        raw_options = raw.get("options")
        if not isinstance(raw_options, list):
            raw_options = raw.get("choices") if isinstance(raw.get("choices"), list) else []
        options: list[str] = []
        for option in raw_options:
            if isinstance(option, dict):
                label = str(
                    option.get("label") or option.get("text") or option.get("value") or ""
                ).strip()
            else:
                label = str(option).strip()
            if label:
                options.append(label)
        entry: dict[str, Any] = {
            "id": str(raw.get("id") or ""),
            "question": str(raw.get("question") or ""),
            "options": options,
            "multi_select": bool(
                raw.get("multiSelect")
                or raw.get("multi_select")
                or raw.get("multiple")
                or raw.get("multi")
            ),
        }
        if raw.get("header"):
            entry["header"] = str(raw.get("header"))
        questions.append(entry)
    return {
        "id": str(row.get("id") or ""),
        "session_id": str(row.get("session_id") or ""),
        "questions": questions,
        "created_at": row.get("created_at") or 0,
    }


def _pending_payload(
    row: dict[str, Any],
    run_id: str,
    approvals: list[dict[str, Any]],
    questions: list[dict[str, Any]],
    started: float,
) -> dict[str, Any]:
    """# 非流式待审批/待回答响应（HTTP 200，status=pending；运行保持等待）。Pending response payload."""
    session_id = str(row.get("id") or "")
    if approvals and questions:
        code = "pending"
    elif approvals:
        code = "pending_approval"
    else:
        code = "pending_question"
    return {
        "ok": True,
        "status": "pending",
        "code": code,
        "message": (
            "运行正在等待审批/回答：请调用 POST /api/v1/approvals 或 POST /api/v1/questions 处理，"
            "然后调用 GET /api/v1/run?run_id=" + run_id + "&wait=1 获取最终结果；"
            "若再次返回 pending 请继续处理；也可在 Web 打开该会话手动确认。"
        ),
        "session_id": session_id,
        "title": str(row.get("title") or ""),
        "preset": str(row.get("preset") or ""),
        "permission": str(row.get("permission") or ""),
        "model": str(row.get("model") or ""),
        "reasoning": str(row.get("reasoning") or ""),
        "run_id": run_id,
        "session_url": "/?session=" + session_id,
        "pending_approvals": approvals,
        "pending_questions": questions,
        "elapsed_ms": int((time.time() - started) * 1000),
    }


def _pending_response(
    ctx: Any,
    user: str,
    session_id: str,
    run_id: str,
    approvals: list[dict[str, Any]],
    questions: list[dict[str, Any]],
    started: float,
) -> Response:
    """# 构造待审批/待回答 JSON 响应。Pending JSON response."""
    row = _session_row(ctx, user, session_id)
    payload = _pending_payload(row, run_id, approvals, questions, started)
    return Response.json(payload, status=200, headers=NO_STORE)


def _timeout_response(
    ctx: Any, user: str, row: dict[str, Any], run_id: str
) -> Response:
    """# 等待超时响应（保留旧字段并补充 run_id/pending 明细）。Timeout response."""
    sessions = _sessions(ctx)
    session_id = str(row.get("id") or "")
    try:
        row = sessions.public(sessions._row(ctx, user, session_id))
    except Exception:  # noqa: BLE001 - best effort fresh row
        pass
    approvals = sessions.pending_approvals(ctx, user, session_id)
    questions = sessions.pending_questions(ctx, user, session_id)
    return Response.json(
        {
            "ok": False,
            "code": "timeout",
            "message": (
                "等待超时，运行可能仍在进行；可调用 GET /api/v1/run?wait=1 继续等待结果，"
                "或用 POST /api/v1/approvals、POST /api/v1/questions 处理待办，也可打开 Web 会话"
            ),
            "session_id": session_id,
            "session_url": "/?session=" + session_id,
            "run_id": run_id,
            "status": str(row.get("status") or "running"),
            "pending_approvals": len(approvals),
            "pending_questions": len(questions),
            "pending": {
                "approvals": [_api_approval(item) for item in approvals],
                "questions": [_api_question(item) for item in questions],
            },
        },
        status=504,
        headers=NO_STORE,
    )


def _find_run_start(
    ctx: Any, session_id: str, run_id: str = ""
) -> tuple[int, str] | None:
    """# 查找会话的 run.start 事件（返回 seq 与 runId；用于恢复/继续收集本轮事件）。Find run start."""
    try:
        store = ctx.module.load_module("h2agent/admin/store")
        rows = store.query(
            ctx,
            "SELECT seq, data FROM session_events WHERE session_id = ? AND type = 'run.start' "
            "ORDER BY seq DESC LIMIT 200",
            (session_id,),
        )
    except Exception:  # noqa: BLE001 - store best effort
        return None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        try:
            data = json.loads(row.get("data") or "{}")
        except (TypeError, ValueError):
            data = {}
        found = str((data or {}).get("runId") or (data or {}).get("run_id") or "")
        if not found:
            continue
        if not run_id or found == run_id:
            return int(row.get("seq") or 0), found
    # 兼容 fake/旧运行：无 run.start 事件时，用 bridge 运行态确认 run_id，
    # 以最近一次 user.message 作为本轮边界（仅用于当前/最近一轮）。
    try:
        bridge = _bridge(ctx)
        info = bridge.wait_session(ctx, session_id, timeout=0, run_id=run_id or None)
        found = str(info.get("run_id") or run_id or "")
        if not found or info.get("not_running"):
            return None
        store = ctx.module.load_module("h2agent/admin/store")
        row = store.query_one(
            ctx,
            "SELECT MAX(seq) AS seq FROM session_events WHERE session_id = ? "
            "AND type = 'user.message'",
            (session_id,),
        )
        seq = int((row or {}).get("seq") or 0)
        if seq <= 0:
            return None
        return seq, found
    except Exception:  # noqa: BLE001 - fallback best effort
        return None


_RUN_TERMINAL_TYPES = {"run.end", "run.error", "run.cancelled", "run.interrupted"}


def _truncate_run_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """# 只保留到本轮首个 run 终态事件（避免同会话后续轮次事件混入旧 run 查询）。Truncate at terminal."""
    out: list[dict[str, Any]] = []
    for item in events:
        out.append(item)
        if item.get("type") in _RUN_TERMINAL_TYPES:
            break
    return out


def _run_snapshot(
    ctx: Any, user: str, session_id: str, baseline: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """# 采集本轮事件与当前待审批/待回答（用于 defer/run 轮询）。Collect run events + pending."""
    sessions = _sessions(ctx)
    events: list[dict[str, Any]] = []
    seq = baseline
    for _ in range(40):
        data = sessions.events(ctx, user, session_id, after=seq, limit=500)
        batch = data.get("events") if isinstance(data, dict) else []
        batch = batch if isinstance(batch, list) else []
        if not batch:
            break
        events.extend(batch)
        seq = max(seq, max(int(item.get("seq") or 0) for item in batch))
        if any(item.get("type") in _RUN_TERMINAL_TYPES for item in batch):
            break
        if len(batch) < 500:
            break
    events = _truncate_run_events(events)
    approvals = [
        _api_approval(item) for item in sessions.pending_approvals(ctx, user, session_id)
    ]
    questions = [
        _api_question(item) for item in sessions.pending_questions(ctx, user, session_id)
    ]
    return events, approvals, questions


def _final_run_response(
    ctx: Any,
    user: str,
    session_id: str,
    events: list[dict[str, Any]],
    meta: dict[str, Any],
    started: float,
    *,
    wait_status: str = "",
    wait_error: str = "",
) -> Response:
    """# 构造最终运行结果（非流式/run 接口共用）。Final run result response."""
    row = _session_row(ctx, user, session_id)
    info = _summarize(events)
    payload = _result_payload(ctx, row, events, meta, started)
    if (
        info["error"]
        or wait_status == "failed"
        or payload.get("finish_reason") == "error"
    ):
        payload["ok"] = False
        payload["status"] = "error"
        payload["code"] = "run_failed"
        payload["error"] = info["error"] or wait_error or "运行失败"
        return Response.json(payload, status=500, headers=NO_STORE)
    payload["ok"] = True
    payload.pop("error", None)
    return Response.json(payload, status=200, headers=NO_STORE)


async def _defer_run_response(
    ctx: Any,
    user: str,
    session_id: str,
    run_id: str,
    baseline: int,
    meta: dict[str, Any],
    started: float,
    timeout: float,
) -> Response:
    """# defer/run-wait 轮询：遇待审批/待回答立即返回 pending；运行结束返回最终结果；超时 504。"""
    deadline = time.monotonic() + timeout
    while True:
        events, approvals, questions = _run_snapshot(ctx, user, session_id, baseline)
        if any(item.get("type") in ("run.end", "run.error") for item in events):
            all_events, _seq = _collect_events(ctx, user, session_id, baseline)
            return _final_run_response(ctx, user, session_id, all_events, meta, started)
        if approvals or questions:
            return _pending_response(
                ctx, user, session_id, run_id, approvals, questions, started
            )
        if time.monotonic() >= deadline:
            return _timeout_response(ctx, user, _session_row(ctx, user, session_id), run_id)
        await asyncio.sleep(POLL_SECONDS)


async def _wait_run_response(
    ctx: Any,
    user: str,
    session_id: str,
    run_id: str,
    baseline: int,
    meta: dict[str, Any],
    started: float,
    timeout: float,
) -> Response:
    """# wait 模式：异步等待运行结束（不阻塞事件循环，审批/提问可由 API 并发处理）；不中途返回 pending。"""
    deadline = time.monotonic() + timeout
    while True:
        events, _approvals, _questions = _run_snapshot(ctx, user, session_id, baseline)
        if any(item.get("type") in ("run.end", "run.error") for item in events):
            all_events, _seq = _collect_events(ctx, user, session_id, baseline)
            return _final_run_response(ctx, user, session_id, all_events, meta, started)
        if time.monotonic() >= deadline:
            return _timeout_response(ctx, user, _session_row(ctx, user, session_id), run_id)
        await asyncio.sleep(POLL_SECONDS)


def _api_row(ctx: Any, user: str, role: str, session_id: str = "") -> dict[str, Any]:
    """# 解析 API 会话行：显式 session_id（仅本人会话）或当前 API 专用会话。Resolve API session row."""
    sessions = _sessions(ctx)
    if session_id:
        try:
            row = sessions._row(ctx, user, session_id)
        except LookupError as exc:
            raise _api_error(ctx, 404, "session_missing", "会话不存在或无权访问") from exc
        return sessions.public(row) if hasattr(sessions, "public") else dict(row)
    row, _data = _access(ctx).ensure_session(ctx, user, role)
    return row


def _summarize(events: list[dict[str, Any]]) -> dict[str, Any]:
    """# 从本轮事件提取回复/工具/用量/结束原因。Summarize run events."""
    replies: list[str] = []
    tool_calls: list[str] = []
    usage: Any = None
    steps = 0
    finish = ""
    error = ""
    final_response = ""
    compactions: list[dict[str, Any]] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        etype = str(event.get("type") or "")
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        if etype == "assistant.message":
            text = str(data.get("text") or "").strip()
            if text:
                replies.append(text)
        elif etype == "tool.call":
            name = str(data.get("name") or "").strip()
            if name:
                tool_calls.append(name)
        elif etype == "assistant.usage":
            steps += 1
            if isinstance(data.get("usage"), dict):
                usage = data.get("usage")
        elif etype == "run.end":
            finish = str(data.get("finishReason") or finish or "")
            final_response = str(data.get("finalResponse") or final_response or "")
        elif etype == "run.error":
            error = str(data.get("message") or error or "run error")
        elif etype.startswith("compaction"):
            item: dict[str, Any] = {"type": etype}
            for key in ("compactionId", "tokensBefore", "tokensAfter", "shadowedTokenCount"):
                if data.get(key) is not None:
                    item[key] = data.get(key)
            compactions.append(item)
    reply = chr(10).join(replies).strip() or final_response.strip()
    return {
        "reply": reply,
        "tool_calls": tool_calls,
        "steps": steps,
        "usage": usage,
        "finish_reason": finish or ("error" if error else ""),
        "error": error,
        "compactions": compactions,
    }


def _collect_events(
    ctx: Any, user: str, session_id: str, baseline: int
) -> tuple[list[dict[str, Any]], int]:
    """# 收集 baseline 之后的全部事件（直到 run.end/run.error 或无更多）。Collect events."""
    sessions = _sessions(ctx)
    events: list[dict[str, Any]] = []
    seq = baseline
    for _ in range(40):
        data = sessions.events(ctx, user, session_id, after=seq, limit=500)
        batch = data.get("events") if isinstance(data, dict) else []
        batch = batch if isinstance(batch, list) else []
        if not batch:
            break
        events.extend(batch)
        seq = max(seq, max(int(item.get("seq") or 0) for item in batch))
        if any(item.get("type") in _RUN_TERMINAL_TYPES for item in batch):
            break
        if len(batch) < 500:
            break
    events = _truncate_run_events(events)
    if events:
        seq = max(seq, max(int(item.get("seq") or 0) for item in events))
    return events, seq


def _result_payload(
    ctx: Any,
    row: dict[str, Any],
    events: list[dict[str, Any]],
    meta: dict[str, Any],
    started: float,
) -> dict[str, Any]:
    """# 非流式成功/失败结果 JSON 载荷。Build result payload."""
    info = _summarize(events)
    payload: dict[str, Any] = {
        "ok": not info["error"],
        "status": "done",
        "session_id": str(row.get("id") or ""),
        "title": str(row.get("title") or ""),
        "preset": str(row.get("preset") or ""),
        "permission": str(row.get("permission") or ""),
        "model": str(row.get("model") or ""),
        "reasoning": str(row.get("reasoning") or ""),
        "reply": info["reply"],
        "finish_reason": info["finish_reason"],
        "tool_calls": info["tool_calls"],
        "steps": info["steps"],
        "usage": info["usage"],
        "run_id": meta.get("run_id") or "",
        "session_url": "/?session=" + str(row.get("id") or ""),
        "elapsed_ms": int((time.time() - started) * 1000),
    }
    if info.get("compactions"):
        payload["compactions"] = info["compactions"]
    if info["error"]:
        payload["error"] = info["error"]
        payload["code"] = "run_failed"
    return payload


async def _wait_idle(ctx: Any, bridge: Any, session_id: str) -> None:
    """# 等待 API 会话空闲（避免并发冲突）。Wait until API session is idle."""
    deadline = time.monotonic() + BUSY_WAIT_SECONDS
    while bridge.is_running(session_id):
        if time.monotonic() >= deadline:
            raise _api_error(
                ctx,
                409,
                "session_busy",
                "API 会话正在运行，请等待当前回复完成或停止后再试",
                {"session_id": session_id, "retry_after": 1},
            )
        await asyncio.sleep(0.25)


def _safe_event(event: dict[str, Any]) -> dict[str, Any]:
    """# 裁剪过大的 SSE 事件数据。Trim oversized SSE event data."""
    data = event.get("data")
    raw = json.dumps(data, ensure_ascii=False)
    if len(raw.encode("utf-8")) > SSE_EVENT_MAX_BYTES:
        data = {"truncated": True, "preview": raw[:4000], "orig_bytes": len(raw.encode("utf-8"))}
    return {
        "seq": int(event.get("seq") or 0),
        "type": str(event.get("type") or ""),
        "data": data,
    }


def _sse(event: str, data: dict[str, Any]) -> bytes:
    """# 编码一条 SSE 事件。Encode one SSE event."""
    safe = "".join(ch for ch in str(event) if ch.isalnum() or ch in "._-") or "message"
    body = json.dumps(data, ensure_ascii=False)
    return ("event: " + safe + chr(10) + "data: " + body + chr(10) + chr(10)).encode("utf-8")


async def _stream_run(
    ctx: Any,
    user: str,
    session_id: str,
    meta: dict[str, Any],
    baseline: int,
    started: float,
    timeout: float,
) -> Any:
    """# SSE 生成器：轮询事件并流式输出，直到 run 结束或超时。SSE generator."""
    sessions = _sessions(ctx)
    deadline = time.monotonic() + timeout
    seq = baseline
    events: list[dict[str, Any]] = []
    finished = False
    error = ""
    pending_sig = ""
    last_ping = time.monotonic()
    yield _sse("meta", meta)
    try:
        while time.monotonic() < deadline:
            data = sessions.events(ctx, user, session_id, after=seq, limit=300)
            batch = data.get("events") if isinstance(data, dict) else []
            batch = batch if isinstance(batch, list) else []
            for event in batch:
                seq = max(seq, int(event.get("seq") or 0))
                events.append(event)
                etype = str(event.get("type") or "")
                if etype == "run.error":
                    error = str((event.get("data") or {}).get("message") or "run error")
                if etype in ("run.end", "run.error"):
                    finished = True
                if etype in _SKIP_SSE_TYPES:
                    continue
                if len(events) > SSE_MAX_EVENTS and etype not in ("run.end", "run.error"):
                    continue
                yield _sse(etype, _safe_event(event))
            if finished:
                break
            approvals = data.get("pending_approvals") if isinstance(data, dict) else []
            questions = data.get("pending_questions") if isinstance(data, dict) else []
            if approvals or questions:
                pending = {
                    "approvals": [
                        _api_approval(item) for item in approvals if isinstance(item, dict)
                    ],
                    "questions": [
                        _api_question(item) for item in questions if isinstance(item, dict)
                    ],
                    "approval_count": len(approvals),
                    "question_count": len(questions),
                    "hint": (
                        "可调用 POST /api/v1/approvals 或 POST /api/v1/questions 处理后继续；"
                        "运行会自动恢复。也可打开 Web 会话手动处理。"
                    ),
                }
                sig = json.dumps(pending, ensure_ascii=False, sort_keys=True)
                if sig != pending_sig:
                    pending_sig = sig
                    yield _sse("pending", pending)
            now = time.monotonic()
            if now - last_ping > 10:
                last_ping = now
                yield b": ping" + chr(10) + chr(10)
            await asyncio.sleep(POLL_SECONDS)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - stream boundary
        LOG.exception("api stream failed")
        yield _sse(
            "error",
            {
                "ok": False,
                "code": "stream_error",
                "message": "流式输出异常：" + type(exc).__name__,
                "session_id": session_id,
            },
        )
        return
    if error or any(item.get("type") == "run.error" for item in events):
        yield _sse(
            "error",
            {
                "ok": False,
                "code": "run_failed",
                "message": error or "运行失败",
                "session_id": session_id,
            },
        )
        return
    if not finished:
        pending_a = sessions.pending_approvals(ctx, user, session_id)
        pending_q = sessions.pending_questions(ctx, user, session_id)
        yield _sse(
            "error",
            {
                "ok": False,
                "code": "timeout",
                "message": (
                    "流式等待超时，运行可能仍在进行；可调用 GET /api/v1/run?wait=1 继续等待，"
                    "或处理待审批/提问后重连查看，也可打开 Web 会话"
                ),
                "session_id": session_id,
                "run_id": meta.get("run_id") or "",
                "pending_approvals": len(pending_a),
                "pending_questions": len(pending_q),
                "web_url": "/?session=" + session_id,
            },
        )
        return
    row = _session_row(ctx, user, session_id)
    payload = _result_payload(ctx, row, events, meta, started)
    payload["ok"] = True
    payload.pop("error", None)
    payload["code"] = ""
    yield _sse("done", payload)


async def chat_handler(ctx: Any, request: Any) -> Response:
    """# 处理 POST /api/v1/chat。Handle API chat."""
    if request.method != "POST":
        return Response.json(
            {"ok": False, "code": "method_not_allowed", "message": "仅支持 POST"},
            status=405,
            headers={**NO_STORE, "allow": "POST"},
        )
    started = time.time()
    try:
        access = _access(ctx)
        auth = access.auth_from_request(ctx, request)
        user = str(auth["user"])
        role = str(auth["role"])
        parsed = parse_request(ctx, request)
        home = _home(ctx)
        home.ensure_user(ctx, user, role)
        sessions = _sessions(ctx)
        row, _data = access.ensure_session(
            ctx,
            user,
            role,
            preset=parsed["preset"] or None,
            permission=parsed["permission"] or None,
        )
        session_id = str(row.get("id") or "")
        patch: dict[str, Any] = {"id": session_id, "remember": False}
        for key in ("model", "reasoning", "permission"):
            if parsed.get(key):
                patch[key] = parsed[key]
        if len(patch) > 2:
            try:
                sessions.update(ctx, user, role, patch)
            except ValueError as exc:
                raise _api_error(ctx, 400, "invalid_option", str(exc)) from exc
            row = _session_row(ctx, user, session_id)
        upload_ids = list(parsed.get("upload_ids") or [])
        attachments = parsed.get("attachments") or []
        if attachments:
            if len(upload_ids) + len(attachments) > MAX_UPLOADS_PER_TURN:
                raise _api_error(ctx, 400, "too_many_uploads", "单次最多 20 个附件")
            stored = _store_attachments(ctx, user, session_id, attachments)
            upload_ids.extend(str(item.get("id") or "") for item in stored if item.get("id"))
        if not parsed["message"] and not upload_ids:
            raise _api_error(ctx, 400, "empty_message", "message 不能为空（或至少上传一个附件）")
        bridge = _bridge(ctx)
        await _wait_idle(ctx, bridge, session_id)
        baseline = _max_seq(ctx, session_id)
        try:
            run = bridge.start_run(
                ctx,
                user,
                role,
                session_id,
                {
                    "text": parsed["message"],
                    "upload_ids": upload_ids,
                    "context_refs": parsed.get("context_refs") or [],
                    "keep_lane": True,
                },
            )
        except ValueError as exc:
            if "正在运行" in str(exc):
                raise _api_error(ctx, 409, "session_busy", "API 会话正在运行，请稍后重试") from exc
            raise _api_error(ctx, 400, "invalid_request", str(exc)) from exc
        except LookupError as exc:
            raise _api_error(ctx, 410, "session_missing", "API 会话不存在，请重试") from exc
        run_id = str(run.get("run_id") or "")
        meta = _meta(row, run_id, bool(parsed["stream"]))
        if parsed["stream"]:
            return Response(
                media_type=SSE_MEDIA,
                headers={
                    "cache-control": "no-cache, no-transform",
                    "connection": "keep-alive",
                    "x-accel-buffering": "no",
                },
                stream=_stream_run(
                    ctx, user, session_id, meta, baseline, started, float(parsed["timeout"])
                ),
            )
        if parsed["approval_mode"] == "defer":
            return await _defer_run_response(
                ctx,
                user,
                session_id,
                run_id,
                baseline,
                meta,
                started,
                float(parsed["timeout"]),
            )
        return await _wait_run_response(
            ctx,
            user,
            session_id,
            run_id,
            baseline,
            meta,
            started,
            float(parsed["timeout"]),
        )
    except Exception as exc:  # noqa: BLE001 - API boundary
        access = ctx.module.load_module("h2agent/admin/api_access")
        if isinstance(exc, access.ApiError):
            return _error_response(exc)
        LOG.exception("api chat failed")
        return _error_response(
            _api_error(ctx, 500, "internal_error", "服务端处理失败：" + type(exc).__name__)
        )


async def session_handler(ctx: Any, request: Any) -> Response:
    """# 处理 /api/v1/session：查询/重置/更新/停止 API 会话。Handle API session."""
    if request.method not in {"GET", "HEAD", "POST"}:
        return Response.json(
            {"ok": False, "code": "method_not_allowed", "message": "仅支持 GET/POST"},
            status=405,
            headers={**NO_STORE, "allow": "GET, POST"},
        )
    try:
        access = _access(ctx)
        auth = access.auth_from_request(ctx, request)
        user = str(auth["user"])
        role = str(auth["role"])
        _home(ctx).ensure_user(ctx, user, role)
        if request.method in {"GET", "HEAD"}:
            snapshot = access.session_snapshot(ctx, user, role)
            sessions = _sessions(ctx)
            sid = str(snapshot.get("session_id") or "")
            pending_a: list[dict[str, Any]] = []
            pending_q: list[dict[str, Any]] = []
            if sid and snapshot.get("exists"):
                pending_a = [
                    _api_approval(item)
                    for item in sessions.pending_approvals(ctx, user, sid)
                ]
                pending_q = [
                    _api_question(item)
                    for item in sessions.pending_questions(ctx, user, sid)
                ]
            return Response.json(
                {
                    "ok": True,
                    "session": snapshot,
                    "defaults": access.defaults(ctx, user, role),
                    "pending_approvals": pending_a,
                    "pending_questions": pending_q,
                },
                status=200,
                headers=NO_STORE,
            )
        try:
            body = request.json()
        except Exception as exc:  # noqa: BLE001 - user input
            raise _api_error(ctx, 400, "invalid_json", "请求体必须是 JSON 对象") from exc
        if not isinstance(body, dict):
            raise _api_error(ctx, 400, "invalid_request", "请求体必须是 JSON 对象")
        action = str(body.get("action") or "update")
        if action == "reset":
            snapshot = access.reset_session(
                ctx,
                user,
                role,
                preset=body.get("preset") or None,
                permission=body.get("permission") or None,
            )
            return Response.json({"ok": True, "session": snapshot}, headers=NO_STORE)
        if action == "update":
            snapshot = access.update_session(ctx, user, role, body)
            return Response.json({"ok": True, "session": snapshot}, headers=NO_STORE)
        if action == "stop":
            snapshot = access.session_snapshot(ctx, user, role)
            session_id = str(snapshot.get("session_id") or "")
            result: dict[str, Any] = {"stopped": False}
            if session_id and snapshot.get("exists"):
                result = _bridge(ctx).stop_session(ctx, user, session_id, reason="api")
            return Response.json(
                {"ok": True, "stopped": bool(result.get("stopped")), "session_id": session_id},
                headers=NO_STORE,
            )
        raise _api_error(ctx, 400, "invalid_action", "action 仅支持 reset/update/stop")
    except Exception as exc:  # noqa: BLE001 - API boundary
        access = ctx.module.load_module("h2agent/admin/api_access")
        if isinstance(exc, access.ApiError):
            return _error_response(exc)
        LOG.exception("api session failed")
        return _error_response(
            _api_error(ctx, 500, "internal_error", "服务端处理失败：" + type(exc).__name__)
        )


async def models_handler(ctx: Any, request: Any) -> Response:
    """# 处理 GET /api/v1/models。Handle API defaults/models."""
    if request.method not in {"GET", "HEAD"}:
        return Response.json(
            {"ok": False, "code": "method_not_allowed", "message": "仅支持 GET"},
            status=405,
            headers={**NO_STORE, "allow": "GET"},
        )
    try:
        access = _access(ctx)
        auth = access.auth_from_request(ctx, request)
        user = str(auth["user"])
        role = str(auth["role"])
        _home(ctx).ensure_user(ctx, user, role)
        info = access.defaults(ctx, user, role)
        return Response.json(
            {
                "ok": True,
                "defaults": info,
                "session": access.session_snapshot(ctx, user, role),
            },
            status=200,
            headers=NO_STORE,
        )
    except Exception as exc:  # noqa: BLE001 - API boundary
        access = ctx.module.load_module("h2agent/admin/api_access")
        if isinstance(exc, access.ApiError):
            return _error_response(exc)
        LOG.exception("api models failed")
        return _error_response(
            _api_error(ctx, 500, "internal_error", "服务端处理失败：" + type(exc).__name__)
        )


async def upload_handler(ctx: Any, request: Any) -> Response:
    """# 处理 POST /api/v1/upload：先上传附件，再在 chat 里用 upload_ids 引用。Handle API upload."""
    if request.method != "POST":
        return Response.json(
            {"ok": False, "code": "method_not_allowed", "message": "仅支持 POST"},
            status=405,
            headers={**NO_STORE, "allow": "POST"},
        )
    try:
        access = _access(ctx)
        auth = access.auth_from_request(ctx, request)
        user = str(auth["user"])
        role = str(auth["role"])
        _home(ctx).ensure_user(ctx, user, role)
        parsed = parse_request(ctx, request)
        attachments = parsed.get("attachments") or []
        if not attachments:
            raise _api_error(
                ctx,
                400,
                "empty_upload",
                "请上传至少一个文件（multipart 的 file 字段或 JSON attachments）",
            )
        row, _data = access.ensure_session(ctx, user, role)
        session_id = str(row.get("id") or "")
        uploads = _store_attachments(ctx, user, session_id, attachments)
        if not uploads:
            raise _api_error(ctx, 400, "upload_failed", "附件保存失败")
        return Response.json(
            {
                "ok": True,
                "session_id": session_id,
                "uploads": uploads,
                "upload_ids": [str(item.get("id") or "") for item in uploads],
                "hint": "在 /api/v1/chat 请求中传 upload_ids 数组即可让模型读取这些附件",
            },
            headers=NO_STORE,
        )
    except Exception as exc:  # noqa: BLE001 - API boundary
        access = ctx.module.load_module("h2agent/admin/api_access")
        if isinstance(exc, access.ApiError):
            return _error_response(exc)
        LOG.exception("api upload failed")
        return _error_response(
            _api_error(ctx, 500, "internal_error", "服务端处理失败：" + type(exc).__name__)
        )

async def approvals_handler(ctx: Any, request: Any) -> Response:
    """# 处理 /api/v1/approvals：查询/决定待审批（交互式审批）。Handle API approvals."""
    if request.method not in {"GET", "HEAD", "POST"}:
        return Response.json(
            {"ok": False, "code": "method_not_allowed", "message": "仅支持 GET/POST"},
            status=405,
            headers={**NO_STORE, "allow": "GET, POST"},
        )
    try:
        access = _access(ctx)
        auth = access.auth_from_request(ctx, request)
        user = str(auth["user"])
        role = str(auth["role"])
        _home(ctx).ensure_user(ctx, user, role)
        sessions = _sessions(ctx)
        if request.method in {"GET", "HEAD"}:
            query = request.query if isinstance(request.query, dict) else {}
            sid = str(query.get("session_id") or "").strip()
            approvals = [
                _api_approval(item)
                for item in sessions.pending_approvals(ctx, user, sid or None)
            ]
            return Response.json(
                {"ok": True, "session_id": sid, "approvals": approvals},
                status=200,
                headers=NO_STORE,
            )
        try:
            body = request.json()
        except Exception as exc:  # noqa: BLE001 - user input
            raise _api_error(ctx, 400, "invalid_json", "请求体必须是 JSON 对象") from exc
        if not isinstance(body, dict):
            raise _api_error(ctx, 400, "invalid_request", "请求体必须是 JSON 对象")
        try:
            result = sessions.decide_approval(ctx, user, role, body)
        except LookupError as exc:
            raise _api_error(
                ctx, 404, "approval_not_found", "审批不存在或无权操作（可能已处理）"
            ) from exc
        except PermissionError as exc:
            raise _api_error(ctx, 403, "forbidden", str(exc) or "无权操作该审批") from exc
        except ValueError as exc:
            message = str(exc)
            if "no longer pending" in message:
                raise _api_error(
                    ctx, 409, "approval_resolved", "审批已处理，无需重复操作"
                ) from exc
            raise _api_error(ctx, 400, "invalid_request", message) from exc
        return Response.json(
            result if isinstance(result, dict) else {"ok": True},
            status=200,
            headers=NO_STORE,
        )
    except Exception as exc:  # noqa: BLE001 - API boundary
        access = ctx.module.load_module("h2agent/admin/api_access")
        if isinstance(exc, access.ApiError):
            return _error_response(exc)
        LOG.exception("api approvals failed")
        return _error_response(
            _api_error(ctx, 500, "internal_error", "服务端处理失败：" + type(exc).__name__)
        )


async def questions_handler(ctx: Any, request: Any) -> Response:
    """# 处理 /api/v1/questions：查询/回答待答提问（交互式提问）。Handle API questions."""
    if request.method not in {"GET", "HEAD", "POST"}:
        return Response.json(
            {"ok": False, "code": "method_not_allowed", "message": "仅支持 GET/POST"},
            status=405,
            headers={**NO_STORE, "allow": "GET, POST"},
        )
    try:
        access = _access(ctx)
        auth = access.auth_from_request(ctx, request)
        user = str(auth["user"])
        role = str(auth["role"])
        _home(ctx).ensure_user(ctx, user, role)
        sessions = _sessions(ctx)
        if request.method in {"GET", "HEAD"}:
            query = request.query if isinstance(request.query, dict) else {}
            sid = str(query.get("session_id") or "").strip()
            questions = [
                _api_question(item)
                for item in sessions.pending_questions(ctx, user, sid or None)
            ]
            return Response.json(
                {"ok": True, "session_id": sid, "questions": questions},
                status=200,
                headers=NO_STORE,
            )
        try:
            body = request.json()
        except Exception as exc:  # noqa: BLE001 - user input
            raise _api_error(ctx, 400, "invalid_json", "请求体必须是 JSON 对象") from exc
        if not isinstance(body, dict):
            raise _api_error(ctx, 400, "invalid_request", "请求体必须是 JSON 对象")
        payload = dict(body)
        if "answer" not in payload:
            if "answers" in payload:
                payload = {"id": payload.get("id"), "answer": {"answers": payload.get("answers")}}
            elif payload.get("cancelled"):
                payload = {"id": payload.get("id"), "answer": {"cancelled": True}}
        try:
            result = sessions.answer_question(ctx, user, payload)
        except LookupError as exc:
            raise _api_error(
                ctx, 404, "question_not_found", "提问不存在或无权操作（可能已处理）"
            ) from exc
        except PermissionError as exc:
            raise _api_error(ctx, 403, "forbidden", str(exc) or "无权回答该提问") from exc
        except ValueError as exc:
            message = str(exc)
            if "no longer pending" in message:
                raise _api_error(
                    ctx, 409, "question_resolved", "提问已处理，无需重复回答"
                ) from exc
            raise _api_error(ctx, 400, "invalid_request", message) from exc
        return Response.json(
            result if isinstance(result, dict) else {"ok": True},
            status=200,
            headers=NO_STORE,
        )
    except Exception as exc:  # noqa: BLE001 - API boundary
        access = ctx.module.load_module("h2agent/admin/api_access")
        if isinstance(exc, access.ApiError):
            return _error_response(exc)
        LOG.exception("api questions failed")
        return _error_response(
            _api_error(ctx, 500, "internal_error", "服务端处理失败：" + type(exc).__name__)
        )


async def run_handler(ctx: Any, request: Any) -> Response:
    """# 处理 GET /api/v1/run：等待/查询某轮运行结果（交互式审批后继续取结果）。Handle API run."""
    if request.method not in {"GET", "HEAD"}:
        return Response.json(
            {"ok": False, "code": "method_not_allowed", "message": "仅支持 GET"},
            status=405,
            headers={**NO_STORE, "allow": "GET"},
        )
    try:
        access = _access(ctx)
        auth = access.auth_from_request(ctx, request)
        user = str(auth["user"])
        role = str(auth["role"])
        _home(ctx).ensure_user(ctx, user, role)
        query = request.query if isinstance(request.query, dict) else {}
        sid = str(query.get("session_id") or "").strip()
        row = _api_row(ctx, user, role, sid)
        sid = str(row.get("id") or "")
        run_id = str(query.get("run_id") or "").strip()
        wait_raw = query.get("wait")
        wait = True if wait_raw in (None, "") else _as_bool(wait_raw, True)
        try:
            timeout = float(query.get("timeout") or DEFAULT_TIMEOUT)
        except (TypeError, ValueError):
            timeout = DEFAULT_TIMEOUT
        timeout = max(MIN_TIMEOUT, min(MAX_TIMEOUT, timeout))
        found = _find_run_start(ctx, sid, run_id)
        if found is None:
            raise _api_error(
                ctx,
                404,
                "run_not_found",
                "未找到该会话的运行记录；请传 /api/v1/chat 或 pending 响应返回的 run_id",
            )
        start_seq, run_id = found
        baseline = max(0, start_seq - 1)
        meta = _meta(row, run_id, False)
        started = time.time()
        if not wait:
            events, approvals, questions = _run_snapshot(ctx, user, sid, baseline)
            if any(item.get("type") in ("run.end", "run.error") for item in events):
                all_events, _seq = _collect_events(ctx, user, sid, baseline)
                return _final_run_response(ctx, user, sid, all_events, meta, started)
            if approvals or questions:
                return _pending_response(
                    ctx, user, sid, run_id, approvals, questions, started
                )
            return Response.json(
                {
                    "ok": True,
                    "status": "running",
                    "run_id": run_id,
                    "session_id": sid,
                    "session_url": "/?session=" + sid,
                    "pending_approvals": [],
                    "pending_questions": [],
                },
                status=200,
                headers=NO_STORE,
            )
        return await _defer_run_response(
            ctx, user, sid, run_id, baseline, meta, started, timeout
        )
    except Exception as exc:  # noqa: BLE001 - API boundary
        access = ctx.module.load_module("h2agent/admin/api_access")
        if isinstance(exc, access.ApiError):
            return _error_response(exc)
        LOG.exception("api run failed")
        return _error_response(
            _api_error(ctx, 500, "internal_error", "服务端处理失败：" + type(exc).__name__)
        )
