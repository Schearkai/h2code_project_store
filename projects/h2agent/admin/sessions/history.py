"""
# h2agent 会话轮次索引与分页 / h2agent session turn history and paging

由轻量事件行构建全量轮次索引（提问/回复/错误/锚点），清理待决轮次，并实现按轮分页（HistoryMixin）。
Builds the full turn outline from lightweight event rows (prompt/response/error/anchor), finalizes
pending turns and implements turn-based paging (HistoryMixin).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from .common import _pkg
from .constants import TURN_PAGE_TURNS
from .context_meta import context_meta_from_events


def _preview_text(value: Any, limit: int) -> str:
    """# 归一化单行摘要。Normalize one-line preview text."""
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def build_turn_outline(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """# 由轻量事件行构建全量轮次索引（轮号/锚点 seq/提问/回复/错误）。Build turn outline."""
    turns: list[dict[str, Any]] = []
    pending: dict[str, Any] | None = None

    def next_no() -> int:
        return (int(turns[-1]["n"]) + 1) if turns else 1

    def finalize_pending() -> None:
        nonlocal pending
        if pending is None:
            return
        turns.append(
            {
                "n": next_no(),
                "seq": int(pending.get("seq") or 0),
                "time": pending.get("time"),
                "prompt": str(pending.get("text") or ""),
                "response": "",
                "has_error": False,
            }
        )
        pending = None

    for row in rows:
        typ = str(row.get("type") or "")
        seq = int(row.get("seq") or 0)
        at = row.get("time")
        value = row.get("v")
        if typ == "user.message":
            if pending is not None:
                finalize_pending()
            pending = {
                "seq": seq,
                "text": _pkg()._preview_text(value, _pkg()._TURN_PREVIEW_PROMPT),
                "time": at,
            }
            continue
        if typ == "turn.start":
            try:
                number = int(value)
            except (TypeError, ValueError):
                number = 0
            if number <= 0 or (turns and number <= int(turns[-1]["n"])):
                number = next_no()
            turns.append(
                {
                    "n": number,
                    "seq": int(pending.get("seq") or seq) if pending else seq,
                    "time": pending.get("time") if pending else at,
                    "prompt": str(pending.get("text") or "") if pending else "",
                    "response": "",
                    "has_error": False,
                }
            )
            pending = None
            continue
        if typ == "assistant.message":
            if turns and isinstance(value, str) and value.strip():
                turns[-1]["response"] = _pkg()._preview_text(value, _pkg()._TURN_PREVIEW_RESPONSE)
            continue
        if typ == "run.error":
            if turns:
                turns[-1]["has_error"] = True
                if not turns[-1]["response"] and isinstance(value, str) and value.strip():
                    turns[-1]["response"] = _pkg()._preview_text(
                        "错误：" + value, _pkg()._TURN_PREVIEW_RESPONSE
                    )
            continue
        if typ == "turn.end" and str(value or "") == "error" and turns:
            turns[-1]["has_error"] = True
    finalize_pending()
    return turns


class HistoryMixin:
    """# 会话轮次索引与按轮分页。Session turn outline and turn paging."""

    def context_summary(self, ctx: Any, user: str, session_id: str) -> dict[str, Any]:
        """# 从完整事件历史汇总系统提示词/工具定义/上下文窗口（不受轮次窗口限制）。"""
        self._row(ctx, user, session_id)
        store = _pkg()._store(ctx)
        rows = store.query(
            ctx,
            "SELECT seq, type, data, time FROM session_events WHERE session_id = ? "
            "AND type IN ('system.message', 'request.header', 'request.context') ORDER BY seq",
            (session_id,),
        )
        return context_meta_from_events(store._event_items(list(rows)))

    def turn_outline(self, ctx: Any, user: str, session_id: str) -> list[dict[str, Any]]:
        """# 全量轮次索引（带按事件总数失效的短缓存）。Full turn outline with tiny cache."""
        self._row(ctx, user, session_id)
        store = _pkg()._store(ctx)
        total = store.count_events(ctx, session_id)
        cache = getattr(self, "_outline_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self._outline_cache = cache
        key = (session_id, total)
        cached = cache.get(key)
        if isinstance(cached, list):
            return [dict(item) for item in cached]
        rows = store.event_outline_rows(ctx, session_id)
        outline = _pkg().build_turn_outline(rows)
        if len(cache) > 32:
            cache.clear()
        cache[key] = [dict(item) for item in outline]
        return outline

    def turn_page(
        self,
        ctx: Any,
        user: str,
        session_id: str,
        *,
        before: int | None = None,
        turns: int = TURN_PAGE_TURNS,
    ) -> dict[str, Any]:
        """# 按轮次分页：初始取最近 N 轮，before 向前取 N 轮。Turn-based page."""
        row = self._row(ctx, user, session_id)
        store = _pkg()._store(ctx)
        outline = self.turn_outline(ctx, user, session_id)
        total = store.count_events(ctx, session_id)
        page_turns = max(1, min(int(turns or _pkg().TURN_PAGE_TURNS), 40))
        if not outline:
            page = self.initial(ctx, user, session_id, limit=120, before=before)
            page["paging"] = "turns"
            page["turn_total"] = 0
            page["turn_from"] = 0
            page["turn_to"] = 0
            return page
        if before is None:
            end_idx = len(outline)
        else:
            end_idx = len(outline)
            for idx, item in enumerate(outline):
                if int(item.get("seq") or 0) >= int(before):
                    end_idx = idx
                    break
        start_idx = max(0, end_idx - page_turns)
        if start_idx < end_idx:
            start_seq = int(outline[start_idx].get("seq") or 1)
            if before is None:
                events = store.events_range(ctx, session_id, start_seq)
            else:
                events = store.events_range(ctx, session_id, start_seq, int(before))
            if len(events) > _pkg().TURN_PAGE_MAX_EVENTS:
                events = store.events_tail(
                    ctx,
                    session_id,
                    _pkg().TURN_PAGE_MAX_EVENTS,
                    before=None if before is None else int(before),
                )
        else:
            events = (
                store.events_tail(ctx, session_id, 120, before=int(before))
                if before is not None
                else []
            )
        first_seq = int(events[0]["seq"]) if events else (int(before) if before else 0)
        last_seq = int(events[-1]["seq"]) if events else 0
        has_earlier = bool(events) and first_seq > 1
        loaded = [
            idx
            for idx, item in enumerate(outline)
            if int(item.get("seq") or 0) >= first_seq
            and (before is None or int(item.get("seq") or 0) < int(before))
            and (not last_seq or int(item.get("seq") or 0) <= last_seq)
        ]
        return {
            "ok": True,
            "session": self.public(row),
            "events": events,
            "events_total": total,
            "events_truncated": total > len(events),
            "events_first_seq": first_seq,
            "has_earlier": has_earlier,
            "paging": "turns",
            "turns": outline,
            "turn_total": len(outline),
            "turn_from": (loaded[0] + 1) if loaded else 0,
            "turn_to": (loaded[-1] + 1) if loaded else 0,
            "pending_approvals": self.pending_approvals(ctx, user, session_id),
            "pending_questions": self.pending_questions(ctx, user, session_id),
        }
