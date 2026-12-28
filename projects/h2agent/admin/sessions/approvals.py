"""
# h2agent 会话审批与用户提问 / h2agent session approvals and questions

ApprovalsMixin：待决审批/提问查询、审批决定（含核心审批本会话授权）、提问回答规范化与回传 Bridge。
ApprovalsMixin: pending approval/question queries, approval decisions (including core session
grant), question answer validation and delivery back to Bridge.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
from typing import Any

from .common import _pkg


def _clean_question_answer(raw_payload: Any, answer: Any) -> dict[str, Any]:
    """# 规范化/校验提问回答：id 与 pending 问题一一对应；空 custom 省略（SDK 拒绝 null）。Validate answer."""
    if not isinstance(answer, dict):
        raise ValueError("回答格式无效")
    if answer.get("cancelled"):
        return {"cancelled": True}
    entries = answer.get("answers")
    if not isinstance(entries, list) or not entries:
        raise ValueError("请至少回答一个问题")
    expected: set[str] = set()
    try:
        parsed = json.loads(raw_payload) if isinstance(raw_payload, str) else raw_payload
        for item in (parsed or {}).get("questions") or []:
            if isinstance(item, dict) and item.get("id"):
                expected.add(str(item["id"]))
    except Exception:  # noqa: BLE001 - best effort validation
        expected = set()
    seen: set[str] = set()
    cleaned: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("回答格式无效")
        qid = str(entry.get("id") or "").strip()
        if not qid or qid in seen:
            raise ValueError("回答的问题 id 无效或重复")
        if expected and qid not in expected:
            raise ValueError("回答包含未知问题 id")
        seen.add(qid)
        selected_raw = entry.get("selected")
        selected = (
            [str(item) for item in selected_raw if str(item).strip()]
            if isinstance(selected_raw, list)
            else []
        )
        cleaned_entry: dict[str, Any] = {"id": qid, "selected": selected}
        custom = entry.get("custom")
        if custom is not None:
            if not isinstance(custom, str):
                raise ValueError("自定义答案需为文本")
            if custom.strip():
                cleaned_entry["custom"] = custom.strip()
        cleaned.append(cleaned_entry)
    if expected and seen != expected:
        raise ValueError("请回答全部问题")
    return {"answers": cleaned}


class ApprovalsMixin:
    """# 会话审批与用户提问。Session approvals and questions."""

    # ---------- approvals / questions ----------
    def pending_approvals(
        self, ctx: Any, user: str, session_id: str | None = None
    ) -> list[dict[str, Any]]:
        """# 本人待决审批。Pending approvals for the owner."""
        if session_id:
            rows = (
                _pkg()
                ._store(ctx)
                .query(
                    ctx,
                    "SELECT * FROM approvals WHERE owner = ? AND session_id = ? "
                    "AND status = 'pending' ORDER BY created_at ASC",
                    (user, session_id),
                )
            )
        else:
            rows = (
                _pkg()
                ._store(ctx)
                .query(
                    ctx,
                    "SELECT * FROM approvals WHERE owner = ? AND status = 'pending' "
                    "ORDER BY created_at ASC",
                    (user,),
                )
            )
        return [self._approval_public(row) for row in rows]

    def _approval_public(self, row: dict[str, Any]) -> dict[str, Any]:
        """# 审批公开字段。Public approval fields."""
        return {
            "id": row["id"],
            "session_id": row["session_id"],
            "tool_name": row["tool_name"],
            "call_id": row["call_id"],
            "reason": row["reason"],
            "scope": row["scope"],
            "status": row["status"],
            "decision": row["decision"],
            "created_at": row["created_at"],
        }

    def decide_approval(
        self, ctx: Any, user: str, role: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """# 审批决定（allow/reject；allow 可带 scope=session 仅核心）。Decide an approval."""
        approval_id = str(payload.get("id") or "")
        decision = str(payload.get("decision") or "")
        scope = str(payload.get("scope") or "once")
        if decision not in {"allow", "reject"}:
            raise ValueError("invalid decision")
        if scope not in {"once", "session"}:
            raise ValueError("invalid scope")
        row = (
            _pkg()
            ._store(ctx)
            .query_one(ctx, "SELECT * FROM approvals WHERE id = ?", (approval_id,))
        )
        if row is None or row["owner"] != user:
            raise LookupError("approval not found")
        if row["status"] != "pending":
            raise ValueError("approval is no longer pending")
        is_core = row["scope"] == "core"
        if scope == "session" and not is_core:
            raise ValueError("仅核心保护审批支持本会话内允许")
        now = _pkg()._store(ctx).now()
        status = "allowed" if decision == "allow" else "rejected"
        outcome = "allowed-once" if decision == "allow" else "rejected"
        _pkg()._store(ctx).execute(
            ctx,
            "UPDATE approvals SET status = ?, decision = ?, scope = ?, decided_at = ?, "
            "decided_by = ? WHERE id = ?",
            (status, scope, "session" if scope == "session" else "once", now, user, approval_id),
        )
        if scope == "session":
            _pkg()._store(ctx).execute(
                ctx,
                "UPDATE sessions SET core_grant = 1, updated_at = ? WHERE id = ?",
                (now, row["session_id"]),
            )
        _pkg()._store(ctx).audit(
            ctx,
            user,
            role,
            "approval.decide",
            approval_id,
            session=row["session_id"],
            decision=decision,
            scope=scope,
            core=is_core,
        )
        self._bridge(ctx).resolve_approval(
            ctx, approval_id, outcome, session_grant=(scope == "session")
        )
        return {
            "ok": True,
            "id": approval_id,
            "decision": decision,
            "scope": scope,
            "status": status,
        }

    def pending_questions(
        self, ctx: Any, user: str, session_id: str | None = None
    ) -> list[dict[str, Any]]:
        """# 本人待回答提问。Pending questions for the owner."""
        if session_id:
            rows = (
                _pkg()
                ._store(ctx)
                .query(
                    ctx,
                    "SELECT * FROM questions WHERE owner = ? AND session_id = ? "
                    "AND status = 'pending' ORDER BY created_at ASC",
                    (user, session_id),
                )
            )
        else:
            rows = (
                _pkg()
                ._store(ctx)
                .query(
                    ctx,
                    "SELECT * FROM questions WHERE owner = ? AND status = 'pending' "
                    "ORDER BY created_at ASC",
                    (user,),
                )
            )
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                payload = json.loads(row["payload"] or "{}")
            except ValueError:
                payload = {}
            out.append(
                {
                    "id": row["id"],
                    "session_id": row["session_id"],
                    "payload": payload,
                    "created_at": row["created_at"],
                }
            )
        return out

    def answer_question(self, ctx: Any, user: str, payload: dict[str, Any]) -> dict[str, Any]:
        """# 回答用户提问（校验后经 bridge 回传 SDK；空 custom 不发送）。Answer a pending question."""
        qid = str(payload.get("id") or "")
        answer = payload.get("answer")
        row = _pkg()._store(ctx).query_one(ctx, "SELECT * FROM questions WHERE id = ?", (qid,))
        if row is None or row["owner"] != user:
            raise LookupError("question not found")
        if row["status"] != "pending":
            raise ValueError("question is no longer pending")
        cleaned = _pkg()._clean_question_answer(row.get("payload"), answer)
        _pkg()._store(ctx).execute(
            ctx,
            "UPDATE questions SET status = 'answered', answer = ?, decided_at = ? WHERE id = ?",
            (json.dumps(cleaned, ensure_ascii=False), _pkg()._store(ctx).now(), qid),
        )
        self._bridge(ctx).resolve_question(ctx, qid, cleaned)
        return {"ok": True, "id": qid}
