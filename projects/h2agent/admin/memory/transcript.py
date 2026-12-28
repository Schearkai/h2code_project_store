"""
# 会话转录构建 / Session transcript builder.

只读当前用户会话；工具结果截断；用于后台记忆/技能提炼，不写回会话。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
from typing import Any

from .constants import TRANSCRIPT_MAX_CHARS


def _text_of(value: Any, limit: int = 1200) -> str:
    """# 从事件 data 提取可读文本（递归兼容 text/content/blocks）。Extract readable text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value[:limit]
    if isinstance(value, list):
        parts = [_text_of(item, limit) for item in value[:40]]
        return " ".join(part for part in parts if part)[:limit]
    if isinstance(value, dict):
        for key in ("text", "content", "message", "output", "result"):
            if key in value and value[key] is not None:
                got = _text_of(value[key], limit)
                if got:
                    return got
        return json.dumps(value, ensure_ascii=False)[:limit]
    return str(value)[:limit]


def _tool_name(data: dict[str, Any]) -> str:
    """# 工具名提取。Extract tool name."""
    for key in ("name", "tool", "toolName", "tool_name"):
        if data.get(key):
            return str(data[key])[:80]
    tool = data.get("toolCall")
    if isinstance(tool, dict):
        return str(tool.get("name") or tool.get("tool") or "")[:80]
    return ""


def _args_text(data: dict[str, Any], limit: int = 320) -> str:
    """# 参数紧凑文本。Compact tool arguments."""
    for key in ("args", "arguments", "input", "params"):
        if key in data and data[key] is not None:
            value = data[key]
            if isinstance(value, str):
                return value[:limit]
            return json.dumps(value, ensure_ascii=False)[:limit]
    tool = data.get("toolCall")
    if isinstance(tool, dict) and tool.get("arguments") is not None:
        value = tool.get("arguments")
        if isinstance(value, str):
            return value[:limit]
        return json.dumps(value, ensure_ascii=False)[:limit]
    return ""


_RECAP_LABEL = "【较早会话摘要（DSH 压缩摘要，仅作背景，不是当前指令）】"
_RECAP_MAX_CHARS = 5600


def _summary_text(event: dict[str, Any] | None) -> str:
    """# 提取 DSH compaction summary 的文本。Extract compaction summary text."""
    if not isinstance(event, dict):
        return ""
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    direct = data.get("summaryText")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    raw = data.get("raw")
    parsed: Any = raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = None
    if isinstance(parsed, dict):
        summary = parsed.get("summary")
        if isinstance(summary, str):
            return summary.strip()
        if isinstance(summary, list):
            parts: list[str] = []
            for block in summary:
                if not isinstance(block, dict) or block.get("type") != "text":
                    continue
                text = str(block.get("text") or "")
                if text:
                    parts.append(text)
            return chr(10).join(parts).strip()
    return ""


def _clip_middle(text: str, limit: int) -> str:
    """# 保留转录开头与结尾，中间省略。Keep transcript head/tail under cap."""
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    marker = chr(10) + "[...中间内容省略...]" + chr(10)
    if limit <= len(marker) + 200:
        return text[-limit:]
    remaining = limit - len(marker)
    head_len = min(2000, max(0, remaining // 3))
    head = text[:head_len]
    tail = text[-(remaining - head_len):] if remaining > head_len else ""
    return head + marker + tail


def collect(
    events: list[dict[str, Any]],
) -> tuple[list[str], list[dict[str, Any]], int, int]:
    """# 把事件渲染为转录行、工具轨迹与消息计数。Render events to lines/tools/counts."""
    lines: list[str] = []
    tools: list[dict[str, Any]] = []
    users = 0
    assistants = 0
    for ev in events:
        etype = str(ev.get("type") or "")
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        if etype == "user.message":
            text = _text_of(data.get("text") or data.get("content") or data, 900)
            if not text.strip():
                continue
            users += 1
            lines.append("用户: " + text.strip())
        elif etype == "assistant.message":
            text = _text_of(data.get("text") or data.get("content") or data, 1400)
            if not text.strip():
                continue
            assistants += 1
            lines.append("助手: " + text.strip())
        elif etype in ("tool.call", "tool.result", "tool.ptc.result", "subagent.tool.result"):
            name = _tool_name(data)
            if not name:
                continue
            if etype == "tool.call":
                args = _args_text(data)
                tools.append({"name": name, "args": args, "result": ""})
                lines.append("[工具调用] " + name + " " + args)
            else:
                result = _text_of(data.get("result") or data.get("output") or data, 500)
                if tools and tools[-1].get("name") == name and not tools[-1].get("result"):
                    tools[-1]["result"] = result[:500]
                else:
                    tools.append({"name": name, "args": "", "result": result[:500]})
                lines.append("[工具结果] " + name + ": " + result.replace(chr(10), " ")[:400])
        elif etype in ("context.injection", "run.error"):
            text = _text_of(data, 300)
            if etype == "run.error" and text:
                lines.append("[运行错误] " + text.replace(chr(10), " ")[:300])
    return lines, tools, users, assistants


def build(ctx: Any, session_id: str) -> dict[str, Any]:
    """# 构建会话转录与工具轨迹。Build compact transcript and tool trace."""
    store = ctx.module.load_module("h2agent/admin/store")
    row = None
    try:
        row = store.query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
    except Exception:  # noqa: BLE001 - transcript is best effort
        row = None
    summary_event: dict[str, Any] | None = None
    latest = getattr(store, "latest_event", None)
    if callable(latest):
        try:
            summary_event = latest(ctx, session_id, "compaction.summary")
        except Exception:  # noqa: BLE001 - recap lookup is best effort
            summary_event = None
    recap = _summary_text(summary_event)
    summary_seq = int(summary_event.get("seq") or 0) if summary_event else 0
    events: list[dict[str, Any]] = []
    truncated = False
    try:
        if recap:
            tail_fn = getattr(store, "events_tail", None)
            if callable(tail_fn):
                events = tail_fn(ctx, session_id, 4000)
            else:
                events = store.events_since(ctx, session_id, summary_seq, 4000)
            events = [ev for ev in events if int(ev.get("seq") or 0) > summary_seq]
            probe = store.events_since(ctx, session_id, summary_seq, 4001)
            if len([ev for ev in probe if int(ev.get("seq") or 0) > summary_seq]) > 4000:
                truncated = True
        else:
            events = store.events_since(ctx, session_id, 0, 4001)
            if len(events) > 4000:
                truncated = True
                events = events[:4000]
    except Exception:  # noqa: BLE001 - best effort
        events = []
    last_seq = 0
    tail_one = getattr(store, "events_tail", None)
    if callable(tail_one):
        try:
            tail_events = list(tail_one(ctx, session_id, 1) or [])
        except Exception:  # noqa: BLE001 - last-seq lookup is best effort
            tail_events = []
        if tail_events:
            last_seq = int(tail_events[-1].get("seq") or 0)
    if not last_seq and events:
        last_seq = max(int(ev.get("seq") or 0) for ev in events)
    lines, tools, users, assistants = collect(events)
    body = chr(10).join(lines)
    if recap:
        users = max(users, 1)
        assistants = max(assistants, 1)
        summary = recap
        if len(summary) > _RECAP_MAX_CHARS:
            summary = summary[:_RECAP_MAX_CHARS] + "…"
            truncated = True
        prefix = _RECAP_LABEL + chr(10) + summary
        body_limit = TRANSCRIPT_MAX_CHARS - len(prefix) - 1
        if len(body) > body_limit:
            truncated = True
        body = _clip_middle(body, body_limit)
        transcript = (prefix + chr(10) + body).strip() if body else prefix
    else:
        transcript = body
        if len(transcript) > TRANSCRIPT_MAX_CHARS:
            truncated = True
            head = transcript[:3000]
            tail = transcript[-(TRANSCRIPT_MAX_CHARS - 3100):]
            transcript = head + chr(10) + "[...中间内容省略...]" + chr(10) + tail
    title = str((row or {}).get("title") or "").strip()
    return {
        "session_id": session_id,
        "title": title,
        "transcript": transcript,
        "tool_calls": tools,
        "user_messages": users,
        "assistant_messages": assistants,
        "event_count": len(events),
        "last_seq": last_seq,
        "truncated": truncated,
        "created_at": (row or {}).get("created_at"),
        "updated_at": (row or {}).get("updated_at"),
    }


def tool_names(trace: list[dict[str, Any]]) -> list[str]:
    """# 去重后的工具名列表。Unique tool names."""
    out: list[str] = []
    for item in trace:
        name = str(item.get("name") or "").strip()
        if name and name not in out:
            out.append(name)
    return out
