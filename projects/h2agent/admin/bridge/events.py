"""
# h2agent Bridge 事件投影 / h2agent Bridge event projection

把 DSH 根/子会话通知投影为 h2agent 事件表记录：步骤、请求上下文、会话标题、PTC、工具调用/结果、
助手消息/用量/思考、回合结束、子代理目录/状态/消息、任务/团队/计划/目标/待办事件与受控泛化根事件；
并包含消息块提取、事件时间、上下文注入与泛化载荷等模块级辅助。
Projects DSH root/child session notifications into h2agent event rows: steps, request context,
session title, PTC, tool calls/results, assistant messages/usage/thinking, turn end, subagent
catalog/status/messages, job/team/plan/goal/todo events and allowlisted generic root events; also
includes module-level helpers for content blocks, event timestamps, context injection and payloads.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from .helpers import _cap, _store

# 受控泛化投影白名单：仅这些根事件前缀/类型进入事件表；高频/已处理事件不在此列。
_GENERIC_ROOT_PREFIXES = (
    "compaction/",
    "context/",
    "request/",
    "system/",
    "model/",
    "approval/",
    "question/",
)
_GENERIC_ROOT_EXACT = {"compaction", "approval", "question"}
_GENERIC_EVENT_KEYS = (
    "compactionId",
    "sourceCommandId",
    "turn",
    "step",
    "error",
    "provider",
    "model",
    "shadowedTokenCount",
    "retry",
    "attempt",
    "status",
    "reason",
    "id",
    "toolName",
    "name",
    "preset",
    "mode",
    "cwd",
    "kind",
    "active",
)
_GENERIC_EVENT_RAW_LIMIT = 4000
_AGENT_MAX_DEPTH = 8


def _blocks_text(content: Any) -> str:
    """# 提取消息 content 的文本。Extract text from message content blocks."""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
    return "\n".join(part for part in parts if part)


def _blocks_images(content: Any) -> list[dict[str, str]]:
    """# 提取 content 中的图片块（data URL 预览用，限大小）。Extract image blocks for previews."""
    if not isinstance(content, list):
        return []
    out: list[dict[str, str]] = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "image":
            data = str(block.get("data") or "")
            mime = str(block.get("mimeType") or block.get("mime") or "image/png")
            if data and len(data) <= 2_600_000 and mime.startswith("image/"):
                out.append({"mimeType": mime, "data": data})
            if len(out) >= 4:
                break
    return out


def _thinking_text(content: Any) -> str:
    """# 提取思考块文本。Extract thinking/reasoning text."""
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in content:
        if isinstance(block, dict) and block.get("type") in {"thinking", "reasoning"}:
            parts.append(str(block.get("text") or block.get("thinking") or ""))
    return "\n".join(part for part in parts if part)


def _todo_items(data: dict[str, Any]) -> list[dict[str, str]]:
    """# 提取 todo/write 的整表快照，只保留 content/status。Extract the todo snapshot."""
    raw = data.get("todos") if isinstance(data, dict) else None
    out: list[dict[str, str]] = []
    if not isinstance(raw, list):
        return out
    allowed = {"pending", "in_progress", "completed"}
    for item in raw[:200]:
        if not isinstance(item, dict):
            continue
        content = str(item.get("content") or "").strip()
        status = str(item.get("status") or "")
        if not content or status not in allowed:
            continue
        out.append({"content": _cap(content, 400), "status": status})
    return out


def _event_at_ms(event: Any) -> int:
    """# 事件时间戳（epoch 毫秒），缺失时回退当前时间。Event timestamp in epoch ms."""
    raw = event.get("time") if isinstance(event, dict) else None
    if raw is None and isinstance(event, dict):
        raw = event.get("ts") or event.get("timestamp")
    try:
        value = float(raw)
    except TypeError, ValueError:
        return int(time.time() * 1000)
    if value <= 0:
        return int(time.time() * 1000)
    if value < 10_000_000_000:
        value *= 1000.0
    return int(value)


def _is_generic_root_event(etype: str) -> bool:
    """# 受控泛化投影白名单：compaction/context/request/system/model/retry/approval/question。"""
    if not etype or etype.startswith("session-log-"):
        return False
    if etype in _GENERIC_ROOT_EXACT:
        return True
    if etype.startswith(_GENERIC_ROOT_PREFIXES):
        return True
    return etype.startswith("llm/") and "retry" in etype


def _generic_event_payload(data: dict[str, Any], ev_at: int) -> dict[str, Any]:
    """# 通用根事件载荷：保留关键标量 + raw 截断（≤4000 字符）。Build capped generic payload."""
    payload: dict[str, Any] = {"at": ev_at}
    for key in _GENERIC_EVENT_KEYS:
        value = data.get(key)
        if value is None or isinstance(value, (dict, list)):
            continue
        payload[key] = _cap(value, 400) if isinstance(value, str) else value
    try:
        raw = json.dumps(data, ensure_ascii=False, default=str)
    except TypeError, ValueError:
        raw = str(data)
    if len(raw) <= _GENERIC_EVENT_RAW_LIMIT:
        payload["raw"] = data
    else:
        payload["raw"] = raw[:_GENERIC_EVENT_RAW_LIMIT] + "…"
    return payload


def _event_args(value: Any) -> str:
    """# PTC 参数统一为 JSON 字符串（与 tool.call 一致，便于前端 parseArgs）。Normalize args."""
    if isinstance(value, str):
        return _cap(value, 20000)
    try:
        return _cap(json.dumps(value or {}, ensure_ascii=False), 20000)
    except TypeError, ValueError:
        return ""


def _context_injection(data: dict[str, Any], ev_at: int) -> dict[str, Any] | None:
    """# 将非用户来源的 user/message 投影为上下文注入（skill/ops/时间/目标等）。Context injection."""
    source = data.get("source") if isinstance(data.get("source"), dict) else {}
    kind = str(source.get("kind") or "")
    if not kind or kind == "user" or kind == "compact-checkpoint":
        return None
    label = kind
    if kind == "skill-invocation":
        label = str(source.get("name") or kind)
    elif kind == "agent-instructions":
        parts = [
            str(change.get("path"))
            for change in (source.get("changes") or [])
            if isinstance(change, dict) and change.get("path")
        ]
        if parts:
            label = " · ".join(parts[:4])
    elif kind == "session-reference":
        parts = [
            str(ref.get("label"))
            for ref in (source.get("references") or [])
            if isinstance(ref, dict) and ref.get("label")
        ]
        if parts:
            label = " · ".join(parts[:4])
    content = data.get("content")
    text = _blocks_text(content)
    if not text and isinstance(content, str):
        text = content
    payload: dict[str, Any] = {
        "kind": kind,
        "label": _cap(label, 180),
        "text": _cap(text, 8000),
        "at": ev_at,
    }
    turn = source.get("turn", data.get("turn"))
    step = source.get("step", data.get("step"))
    if isinstance(turn, int) and not isinstance(turn, bool):
        payload["turn"] = turn
    if isinstance(step, int) and not isinstance(step, bool):
        payload["step"] = step
    return payload


def _closing_message(text: str) -> str:
    """# 从子代理完成通知中提取关闭消息。Extract the closing message from a completion notice."""
    for marker in ("Its closing message:", "closing message:"):
        index = text.find(marker)
        if index >= 0:
            return text[index + len(marker) :].strip()
    return text.strip()


def _external_agent_catalog(
    ctx: Any, session_id: str, agent_id: str
) -> dict[str, Any] | None:
    """# 查父会话中外部子代理的目录条目。Find an external subagent's parent catalog entry."""
    if not agent_id:
        return None
    try:
        store = _store(ctx)
        rows = store.query(
            ctx,
            "SELECT seq, type, data, time FROM session_events WHERE session_id = ? "
            "AND type = 'subagent.catalog' AND data LIKE ? ORDER BY seq DESC LIMIT 8",
            (session_id, "%" + agent_id + "%"),
        )
        for event in store._event_items(list(rows)):
            data = event.get("data") if isinstance(event.get("data"), dict) else {}
            if str(data.get("agentSessionId") or data.get("childId") or "") != agent_id:
                continue
            return data if str(data.get("mode") or "") == "external" else None
    except Exception:
        return None
    return None


def _stream_span(stream: Any) -> dict[str, int] | None:
    """# 从 assistant/message 的 stream 记录提取首/末 token 时间。Extract first/last token epochs."""
    if not isinstance(stream, list):
        return None
    first = 0
    last = 0
    for item in stream:
        if not isinstance(item, dict):
            continue
        raw = item.get("time")
        if raw is None:
            raw = item.get("time0")
        try:
            value = float(raw)
        except TypeError, ValueError:
            continue
        if value <= 0:
            continue
        ms = int(value * 1000.0) if value < 10_000_000_000 else int(value)
        if not first or ms < first:
            first = ms
        if ms > last:
            last = ms
    if not first:
        return None
    return {"firstAt": first, "lastAt": last or first}


class EventsMixin:
    """# 事件投影 mixin。Event projection mixin."""

    def _register_child(self, parent_id: str, child_id: str) -> str:
        """# 记录子会话→根会话映射并返回根会话；同时记录直接父级。Record child→root/parent."""
        with self._lock:
            root = self._child_roots.get(parent_id, parent_id)
            self._child_roots[child_id] = root
            if parent_id and parent_id != root:
                self._child_roots[parent_id] = root
            parents = getattr(self, "_child_parents", None)
            if not isinstance(parents, dict):
                parents = {}
                self._child_parents = parents
            if parent_id and child_id not in parents:
                parents[child_id] = parent_id
            known = getattr(self, "_known_children", None)
            if not isinstance(known, set):
                known = set()
                self._known_children = known
            known.add(child_id)
            return root

    def _root_of(self, session_id: str) -> str:
        """# 子会话映射到根会话；未知返回自身。Map a child session to its root."""
        with self._lock:
            return self._child_roots.get(session_id, session_id)

    def _agent_depth_of(self, child_id: str, root_id: str) -> int:
        """# 按已记录直接父链计算代理深度（根=0、直接子=1）。Agent depth from parent map."""
        with self._lock:
            parents = dict(getattr(self, "_child_parents", {}) or {})
        depth = 1
        seen = {child_id}
        parent = str(parents.get(child_id) or "")
        while parent and parent != root_id and parent not in seen and depth < _AGENT_MAX_DEPTH:
            seen.add(parent)
            depth += 1
            parent = str(parents.get(parent) or "")
        return depth

    def _root_alive(self, ctx: Any, session_id: str) -> bool:
        """# 根会话行是否仍存在；父会话已删除则丢弃迟到子事件。Whether root row exists."""
        store = _store(ctx)
        query_one = getattr(store, "query_one", None)
        if not callable(query_one):
            return True
        try:
            row = query_one(ctx, "SELECT id FROM sessions WHERE id = ?", (session_id,))
        except Exception:  # noqa: BLE001 - presence check never blocks projection
            return True
        return row is not None

    def _active_agents(self) -> dict[str, str]:
        """# 运行中代理→父会话（用于父 turn 中止时补终态）。Active agents map."""
        active = getattr(self, "_active_agent_map", None)
        if not isinstance(active, dict):
            active = {}
            self._active_agent_map = active
        return active

    def _project_agent_status(
        self, ctx: Any, session_id: str, agent_id: str, status: str, ev_at: int = 0
    ) -> None:
        """# 投影子代理状态（相同状态去重）。Project child status once per transition."""
        if not agent_id or not status:
            return
        statuses = getattr(self, "_child_status_map", None)
        if not isinstance(statuses, dict):
            statuses = {}
            self._child_status_map = statuses
        key = str(agent_id)
        if statuses.get(key) == status:
            return
        statuses[key] = status
        active = self._active_agents()
        if status == "running":
            active[key] = session_id
        else:
            active.pop(key, None)
        payload: dict[str, Any] = {"agentSessionId": agent_id, "status": status}
        if ev_at:
            payload["at"] = ev_at
        _store(ctx).append_event(ctx, session_id, "subagent.status", payload)

    def _finalize_active_children(
        self, ctx: Any, session_id: str, reason: str, ev_at: int = 0
    ) -> None:
        """# 父 turn 中止/失败时给运行中子代理补终态事件，避免 stale running。Finalize children."""
        active = self._active_agents()
        targets = [child for child, parent in list(active.items()) if parent == session_id]
        for child in targets:
            active.pop(child, None)
            payload: dict[str, Any] = {
                "agentSessionId": child,
                "reason": reason,
                "error": "",
            }
            if ev_at:
                payload["at"] = ev_at
            _store(ctx).append_event(ctx, session_id, "subagent.turn.end", payload)
            self._project_agent_status(
                ctx,
                session_id,
                child,
                "error" if reason == "error" else "idle",
                ev_at,
            )

    def _on_notification(
        self, ctx: Any, user: str, session_id: str, notification: Any
    ) -> dict[str, Any]:
        """# 把 DSH 根/子会话事件投影为 h2agent 事件；返回收尾标记。Project root/child events."""
        info: dict[str, Any] = {"turn_end": False, "error": "", "error_code": ""}
        try:
            method = str(getattr(notification, "method", ""))
            payload = getattr(notification, "payload", None) or {}
            if method == "subagent.started":
                parent = str(payload.get("parentSessionId") or "")
                child = str(payload.get("childSessionId") or "")
                if parent and child:
                    if not self._root_alive(ctx, session_id):
                        return info
                    known = getattr(self, "_known_children", None)
                    if not isinstance(known, set):
                        known = set()
                        self._known_children = known
                    is_new = child not in known
                    known.add(child)
                    parents = getattr(self, "_child_parents", None)
                    if not isinstance(parents, dict):
                        parents = {}
                        self._child_parents = parents
                    parents[child] = parent
                    root = self._register_child(parent, child)
                    if root == session_id and is_new:
                        _store(ctx).append_event(
                            ctx,
                            session_id,
                            "subagent.start",
                            {"agentSessionId": child, "parentSessionId": parent},
                        )
                    self._active_agents()[child] = session_id
                return info
            if method == "session.status":
                raw_sid = str(payload.get("sessionId") or "")
                if raw_sid and raw_sid != session_id:
                    if (
                        self._root_of(raw_sid) != session_id
                        or not self._root_alive(ctx, session_id)
                    ):
                        return info
                    self._project_agent_status(
                        ctx,
                        session_id,
                        raw_sid,
                        str(payload.get("status") or ""),
                    )
                return info
            if method != "session.event":
                if "error" in method and isinstance(payload, dict):
                    message = _cap(payload, 800)
                    err_code = str(payload.get("code") or "")
                    if not err_code and isinstance(payload.get("error"), dict):
                        err_code = str(payload["error"].get("code") or "")
                    data: dict[str, Any] = {"message": message}
                    if err_code:
                        data["code"] = err_code[:80]
                    _store(ctx).append_event(ctx, session_id, "run.error", data)
                    info["error"] = message
                    info["error_code"] = err_code[:80]
                return info
            raw_sid = str(payload.get("sessionId") or "")
            if raw_sid and raw_sid != session_id and self._root_of(raw_sid) != session_id:
                return info
            agent_id = raw_sid if raw_sid and raw_sid != session_id else ""
            event = payload.get("event")
            if not isinstance(event, dict):
                return info
            etype = str(event.get("type") or "")
            data = event.get("data") if isinstance(event.get("data"), dict) else {}
            ev_at = _event_at_ms(event)
            if agent_id:
                if not self._root_alive(ctx, session_id):
                    return info
                seq = event.get("seq")
                if isinstance(seq, int) and not isinstance(seq, bool):
                    seen = getattr(self, "_child_seq_map", None)
                    if not isinstance(seen, dict):
                        seen = {}
                        self._child_seq_map = seen
                    if seq <= int(seen.get(agent_id, 0)):
                        return info
                    seen[agent_id] = seq
                self._project_child_event(ctx, session_id, agent_id, etype, data, ev_at)
                return info
            if etype == "step/start":
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "step.start",
                    {"turn": data.get("turn"), "step": data.get("step"), "at": ev_at},
                )
                return info
            if etype == "step/end":
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "step.end",
                    {"turn": data.get("turn"), "step": data.get("step"), "at": ev_at},
                )
                return info
            if etype == "request/context":
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "request.context",
                    {
                        "provider": str(data.get("provider") or ""),
                        "model": str(data.get("model") or ""),
                        "contextWindow": int(data.get("contextWindow") or 0),
                        "at": ev_at,
                    },
                )
                return info
            if etype == "session/title":
                title = str(data.get("title") or "").strip()
                if title:
                    try:
                        row = _store(ctx).query_one(
                            ctx, "SELECT title FROM sessions WHERE id = ?", (session_id,)
                        )
                        current = str((row or {}).get("title") or "")
                        # 仅对未命名会话自动取标题；用户创建时显式指定的标题（以及 API/分支标题）不被首条消息覆盖。
                        if current not in {"", "新会话"}:
                            return info
                        if current != title:
                            _store(ctx).execute(
                                ctx,
                                "UPDATE sessions SET title = ? WHERE id = ?",
                                (title, session_id),
                            )
                            _store(ctx).append_event(
                                ctx,
                                session_id,
                                "session.title",
                                {"title": title, "source": data.get("source") or {}, "at": ev_at},
                            )
                    except Exception:  # noqa: BLE001 - title projection is best-effort
                        pass
                return info
            if etype == "tool/ptc-dispatch-start":
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "tool.ptc.start",
                    {
                        "rootCallId": str(data.get("rootCallId") or ""),
                        "parentCallId": str(data.get("parentCallId") or ""),
                        "subCallId": str(data.get("subCallId") or ""),
                        "name": str(data.get("name") or ""),
                        "arguments": _event_args(data.get("arguments")),
                        "at": ev_at,
                    },
                )
                return info
            if etype == "tool/ptc-dispatch":
                content = data.get("content")
                text = _blocks_text(content)
                if not text and isinstance(content, str):
                    text = content
                payload: dict[str, Any] = {
                    "rootCallId": str(data.get("rootCallId") or ""),
                    "parentCallId": str(data.get("parentCallId") or ""),
                    "subCallId": str(data.get("subCallId") or ""),
                    "name": str(data.get("name") or ""),
                    "arguments": _event_args(data.get("arguments")),
                    "isError": bool(data.get("isError")),
                    "text": _cap(text),
                    "at": ev_at,
                }
                if data.get("error"):
                    payload["error"] = _cap(data.get("error"), 1200)
                images = _blocks_images(content)
                if images:
                    payload["images"] = images
                _store(ctx).append_event(ctx, session_id, "tool.ptc.result", payload)
                return info
            if etype == "user/message":
                # 真实用户消息由 h2agent 在发送时投影为 user.message；这里只投影非用户来源的上下文注入。
                injected = _context_injection(data, ev_at)
                if injected is not None:
                    _store(ctx).append_event(ctx, session_id, "context.injection", injected)
                source = data.get("source") if isinstance(data.get("source"), dict) else {}
                if str(source.get("kind") or "") == "subagent-settled":
                    sender = str(source.get("senderSessionId") or "")
                    closing = _closing_message(str((injected or {}).get("text") or ""))
                    if sender:
                        catalog = _external_agent_catalog(ctx, session_id, sender)
                        if catalog is not None:
                            if closing:
                                _store(ctx).append_event(
                                    ctx,
                                    session_id,
                                    "subagent.message",
                                    {
                                        "agentSessionId": sender,
                                        "text": _cap(closing, 8000),
                                        "at": ev_at,
                                    },
                                )
                            reason = str(source.get("stopReason") or "completed")
                            status = "error" if reason == "error" else "idle"
                            _store(ctx).append_event(
                                ctx,
                                session_id,
                                "subagent.status",
                                {"agentSessionId": sender, "status": status, "at": ev_at},
                            )
                            turn_end: dict[str, Any] = {
                                "agentSessionId": sender,
                                "reason": reason,
                                "at": ev_at,
                            }
                            if reason == "error":
                                turn_end["error"] = _cap(
                                    str(source.get("summary") or closing or "子代理执行失败"),
                                    1200,
                                )
                            _store(ctx).append_event(
                                ctx, session_id, "subagent.turn.end", turn_end
                            )
                        mark = getattr(self, "_mark_external_agent", None)
                        if callable(mark):
                            mark(session_id, sender, False)
                return info
            if etype == "assistant/message":
                message = data.get("message") if isinstance(data.get("message"), dict) else {}
                content = message.get("content") if isinstance(message, dict) else []
                text = _blocks_text(content)
                thinking = _thinking_text(content)
                usage = data.get("usage") or {}
                timing = _stream_span(data.get("stream"))
                usage_payload: dict[str, Any] = {
                    "turn": data.get("turn"),
                    "step": data.get("step"),
                    "usage": usage,
                    "at": ev_at,
                }
                if timing:
                    usage_payload["timing"] = timing
                # Always project usage/timing: tool-call-only steps still consume tokens/steps.
                _store(ctx).append_event(ctx, session_id, "assistant.usage", usage_payload)
                if thinking:
                    _store(ctx).append_event(
                        ctx, session_id, "thinking.message", {"text": _cap(thinking), "at": ev_at}
                    )
                if text:
                    msg_payload: dict[str, Any] = {
                        "text": text,
                        "usage": usage,
                        "turn": data.get("turn"),
                        "step": data.get("step"),
                        "at": ev_at,
                    }
                    if timing:
                        msg_payload["timing"] = timing
                    _store(ctx).append_event(ctx, session_id, "assistant.message", msg_payload)
            elif etype == "tool/call":
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "tool.call",
                    {
                        "callId": data.get("callId"),
                        "name": data.get("name"),
                        "arguments": data.get("arguments") or "",
                        "turn": data.get("turn"),
                        "step": data.get("step"),
                        "at": ev_at,
                    },
                )
            elif etype == "tool/result":
                message = data.get("message") if isinstance(data.get("message"), dict) else {}
                content = message.get("content") if isinstance(message, dict) else ""
                text = _blocks_text(content)
                images = _blocks_images(content)
                payload = {
                    "callId": message.get("toolCallId") if isinstance(message, dict) else None,
                    "name": "",
                    "text": _cap(text),
                    "isError": bool(message.get("isError")) if isinstance(message, dict) else False,
                    "turn": data.get("turn"),
                    "step": data.get("step"),
                    "at": ev_at,
                }
                if images:
                    payload["images"] = images
                _store(ctx).append_event(ctx, session_id, "tool.result", payload)
            elif etype == "turn/start":
                _store(ctx).append_event(
                    ctx, session_id, "turn.start", {"turn": data.get("turn"), "at": ev_at}
                )
            elif etype == "turn/end":
                reason = data.get("reason")
                reason_kind = reason.get("kind") if isinstance(reason, dict) else reason
                err_obj = reason.get("error") if isinstance(reason, dict) else None
                message = ""
                err_code = ""
                if isinstance(err_obj, dict):
                    message = _cap(err_obj.get("message") or err_obj.get("code") or "", 1200)
                    err_code = str(err_obj.get("code") or "")
                elif err_obj:
                    message = _cap(err_obj, 1200)
                info["turn_end"] = True
                turn_payload = (
                    {"reason": reason_kind, "error": message}
                    if message
                    else {"reason": reason_kind}
                )
                if err_code:
                    turn_payload["code"] = err_code[:80]
                turn_payload["at"] = ev_at
                _store(ctx).append_event(ctx, session_id, "turn.end", turn_payload)
                if reason_kind == "error":
                    if not message:
                        message = "模型或运行时返回错误（无详细信息）"
                    info["error"] = message
                    info["error_code"] = err_code[:80]
                    err_data: dict[str, Any] = {"message": message}
                    if err_code:
                        err_data["code"] = err_code[:80]
                    _store(ctx).append_event(ctx, session_id, "run.error", err_data)
                if reason_kind in {"aborted", "cancelled", "error"}:
                    self._finalize_active_children(
                        ctx,
                        session_id,
                        "error" if reason_kind == "error" else "aborted",
                        ev_at,
                    )
            elif etype == "subagent/catalog":
                child = str(data.get("childId") or data.get("agentSessionId") or "")
                if child:
                    raw_parent = str(data.get("parentSessionId") or data.get("parentId") or "")
                    parent = raw_parent or session_id
                    if parent != session_id and parent not in self._child_roots:
                        parent = session_id
                    self._register_child(parent, child)
                    depth = 1 if parent == session_id else self._agent_depth_of(child, session_id)
                    _store(ctx).append_event(
                        ctx,
                        session_id,
                        "subagent.catalog",
                        {
                            "agentSessionId": child,
                            "name": str(data.get("name") or ""),
                            "label": str(data.get("label") or ""),
                            "mode": str(data.get("mode") or ""),
                            "createdAt": data.get("childCreatedAt") or data.get("createdAt") or 0,
                            "parentSessionId": parent,
                            "delegationDepth": depth,
                        },
                    )
                    if str(data.get("mode") or "") == "external":
                        self._active_agents()[child] = session_id
            elif etype in ("job/registered", "job/settled"):
                _store(ctx).append_event(ctx, session_id, etype.replace("/", "."), data)
            elif etype.startswith("team/"):
                _store(ctx).append_event(ctx, session_id, etype.replace("/", "."), {"raw": data})
            elif etype.startswith(("plan/", "goal/")):
                _store(ctx).append_event(ctx, session_id, etype.replace("/", "."), {"raw": data})
            elif etype == "todo/write":
                _store(ctx).append_event(
                    ctx, session_id, "todo.write", {"todos": _todo_items(data)}
                )
            elif etype in {"request/header", "system/message"}:
                # 上下文构成启发式（DSH token-meter 同口径 4 字符/token）：在截断 raw 前从完整载荷
                # 记录 system 文本量 / tools 定义量，供底部上下文面板按 DSH 样式展示构成占比。
                payload = _generic_event_payload(data, ev_at)
                if etype == "system/message":
                    msg = data.get("message") if isinstance(data.get("message"), dict) else {}
                    text = _blocks_text(msg.get("content")) if msg else ""
                    payload["textChars"] = len(text)
                    payload["heuristicTokens"] = max(1, round(len(text) / 4)) if text else 0
                    payload["textHash"] = (
                        hashlib.sha1(text.encode("utf-8")).hexdigest()[:12] if text else ""
                    )
                    out_type = "system.message"
                else:
                    header = data.get("header") if isinstance(data.get("header"), dict) else {}
                    tools = header.get("tools") if isinstance(header.get("tools"), list) else []
                    try:
                        raw_tools = json.dumps(tools, ensure_ascii=False, default=str)
                    except TypeError, ValueError:
                        raw_tools = ""
                    cfg = header.get("config") if isinstance(header.get("config"), dict) else {}
                    payload["provider"] = str(cfg.get("provider") or "")
                    payload["model"] = str(cfg.get("model") or "")
                    payload["toolCount"] = len(tools)
                    payload["toolsChars"] = len(raw_tools)
                    payload["heuristicToolsTokens"] = (
                        max(1, round(len(raw_tools) / 4)) if raw_tools else 0
                    )
                    out_type = "request.header"
                _store(ctx).append_event(ctx, session_id, out_type, payload)
            elif _is_generic_root_event(etype):
                # 原始 DSH approval/decided 与 h2agent 自己的 approval.decided 重复（且不带 outcome）；
                # 所有结果（允许/拒绝/过期/本会话授权）均由 h2agent 事件给出，这里不再投影原始确认。
                raw_ack = etype == "approval/decided"
                if not raw_ack:
                    payload = _generic_event_payload(data, ev_at)
                    if etype == "compaction/summary":
                        summary_text = _blocks_text(data.get("summary")).strip()
                        if not summary_text:
                            direct = data.get("summaryText")
                            summary_text = direct.strip() if isinstance(direct, str) else ""
                        if summary_text:
                            payload["summaryText"] = _cap(summary_text, 12000)
                    _store(ctx).append_event(
                        ctx,
                        session_id,
                        etype.replace("/", "."),
                        payload,
                    )
            if etype == "subagent/catalog":
                child = str(data.get("childId") or data.get("agentSessionId") or "")
                if child and str(data.get("mode") or "") == "external":
                    _store(ctx).append_event(
                        ctx,
                        session_id,
                        "subagent.status",
                        {"agentSessionId": child, "status": "running", "at": ev_at},
                    )
                    mark = getattr(self, "_mark_external_agent", None)
                    if callable(mark):
                        mark(session_id, child, True)
        except Exception:  # noqa: BLE001 - event projection best-effort
            pass
        return info

    def _project_child_event(
        self,
        ctx: Any,
        session_id: str,
        agent_id: str,
        etype: str,
        data: dict[str, Any],
        ev_at: int = 0,
    ) -> None:
        """# 把子代理事件投影为 subagent.* 根会话事件。Project child events as subagent.*."""
        if not ev_at:
            ev_at = int(time.time() * 1000)
        if not self._root_alive(ctx, session_id):
            return
        if etype == "assistant/message":
            message = data.get("message") if isinstance(data.get("message"), dict) else {}
            content = message.get("content") if isinstance(message, dict) else []
            text = _blocks_text(content)
            thinking = _thinking_text(content)
            usage = data.get("usage") or {}
            timing = _stream_span(data.get("stream"))
            usage_payload: dict[str, Any] = {
                "agentSessionId": agent_id,
                "turn": data.get("turn"),
                "step": data.get("step"),
                "usage": usage,
                "at": ev_at,
            }
            if timing:
                usage_payload["timing"] = timing
            _store(ctx).append_event(ctx, session_id, "subagent.usage", usage_payload)
            if thinking:
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "subagent.thinking",
                    {"agentSessionId": agent_id, "text": _cap(thinking), "at": ev_at},
                )
            if text:
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "subagent.message",
                    {
                        "agentSessionId": agent_id,
                        "text": text,
                        "usage": usage,
                        "turn": data.get("turn"),
                        "step": data.get("step"),
                        "at": ev_at,
                    },
                )
        elif etype == "tool/call":
            _store(ctx).append_event(
                ctx,
                session_id,
                "subagent.tool.call",
                {
                    "agentSessionId": agent_id,
                    "callId": data.get("callId"),
                    "name": data.get("name"),
                    "arguments": data.get("arguments") or "",
                    "turn": data.get("turn"),
                    "step": data.get("step"),
                    "at": ev_at,
                },
            )
        elif etype == "tool/result":
            message = data.get("message") if isinstance(data.get("message"), dict) else {}
            content = message.get("content") if isinstance(message, dict) else ""
            text = _blocks_text(content)
            images = _blocks_images(content)
            payload = {
                "agentSessionId": agent_id,
                "callId": message.get("toolCallId") if isinstance(message, dict) else None,
                "name": "",
                "text": _cap(text),
                "isError": bool(message.get("isError")) if isinstance(message, dict) else False,
                "turn": data.get("turn"),
                "step": data.get("step"),
                "at": ev_at,
            }
            if images:
                payload["images"] = images
            _store(ctx).append_event(ctx, session_id, "subagent.tool.result", payload)
        elif etype == "subagent/catalog":
            child = str(data.get("childId") or data.get("agentSessionId") or "")
            if child and child != agent_id:
                parent = agent_id
                self._register_child(parent, child)
                parents = getattr(self, "_child_parents", None)
                if not isinstance(parents, dict):
                    parents = {}
                    self._child_parents = parents
                parents[child] = parent
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "subagent.catalog",
                    {
                        "agentSessionId": child,
                        "name": str(data.get("name") or ""),
                        "label": str(data.get("label") or ""),
                        "mode": str(data.get("mode") or ""),
                        "createdAt": data.get("childCreatedAt") or data.get("createdAt") or 0,
                        "parentSessionId": parent,
                        "delegationDepth": self._agent_depth_of(child, session_id),
                    },
                )
        elif etype in ("job/registered", "job/settled"):
            payload = {"agentSessionId": agent_id, **data}
            _store(ctx).append_event(ctx, session_id, etype.replace("/", "."), payload)
        elif etype == "turn/end":
            reason = data.get("reason")
            reason_kind = reason.get("kind") if isinstance(reason, dict) else reason
            err_obj = reason.get("error") if isinstance(reason, dict) else None
            message = ""
            if isinstance(err_obj, dict):
                message = _cap(err_obj.get("message") or err_obj.get("code") or "", 1200)
            elif err_obj:
                message = _cap(err_obj, 1200)
            _store(ctx).append_event(
                ctx,
                session_id,
                "subagent.turn.end",
                {"agentSessionId": agent_id, "reason": reason_kind, "error": message, "at": ev_at},
            )
            self._active_agents().pop(agent_id, None)
            self._project_agent_status(
                ctx,
                session_id,
                agent_id,
                "error" if reason_kind == "error" else "idle",
                ev_at,
            )
