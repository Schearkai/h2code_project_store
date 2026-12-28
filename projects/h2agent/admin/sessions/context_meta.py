"""
# h2agent 上下文构成汇总 / h2agent context composition summary

输入为完整会话中的上下文元事件（system.message / request.header / request.context），汇总系统提示词、
工具定义与运行时 contextWindow 的估算值。用于避免按轮次/事件尾部加载时丢失会话最初的上下文元数据。

Summarizes system prompt, tool definitions and runtime contextWindow from the full session's context
meta events, so turn/event-tail pagination never hides the session's original context metadata.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

CONTEXT_EVENT_TYPES = ("system.message", "request.header", "request.context")


def _int(value: Any) -> int:
    """# 安全转换非负整数。Safely convert a non-negative integer."""
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def context_meta_from_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    """# 汇总上下文元事件；用量为字符启发式估算，缺失字段降级处理。Summarize context metadata."""
    system_tokens = 0
    seen_system: set[str] = set()
    tools_tokens = 0
    context_window = 0
    provider = ""
    model = ""
    last_seq = 0
    ordered = sorted(events, key=lambda ev: _int(ev.get("seq")))
    for event in ordered:
        seq = _int(event.get("seq"))
        last_seq = max(last_seq, seq)
        etype = str(event.get("type") or "")
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        if etype == "system.message":
            tokens = _int(data.get("heuristicTokens"))
            if tokens <= 0:
                tokens = max(1, round(_int(data.get("textChars")) / 4))
            if tokens <= 0 and data.get("raw"):
                raw = data["raw"]
                text = raw if isinstance(raw, str) else str(raw)
                tokens = max(1, round(len(text) / 4))
            key = str(data.get("textHash") or "") or "seq:" + str(seq)
            if tokens > 0 and key not in seen_system:
                seen_system.add(key)
                system_tokens += tokens
        elif etype == "request.header":
            tokens = _int(data.get("heuristicToolsTokens"))
            if tokens <= 0:
                tokens = max(1, round(_int(data.get("toolsChars")) / 4))
            if tokens <= 0 and data.get("raw"):
                raw = data["raw"]
                text = raw if isinstance(raw, str) else str(raw)
                pos = text.find('"tools"')
                if pos >= 0:
                    tokens = max(1, round((len(text) - pos) / 4))
            tools_tokens = tokens
            if not provider and data.get("provider"):
                provider = str(data.get("provider") or "")
            if not model and data.get("model"):
                model = str(data.get("model") or "")
        elif etype == "request.context":
            context_window = _int(data.get("contextWindow"))
            if data.get("provider"):
                provider = str(data.get("provider") or "")
            if data.get("model"):
                model = str(data.get("model") or "")
    return {
        "system_tokens": system_tokens,
        "tools_tokens": tools_tokens,
        "context_window": context_window,
        "provider": provider,
        "model": model,
        "seq": last_seq,
    }
