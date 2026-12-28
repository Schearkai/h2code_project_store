"""
# h2agent Bridge 审批与提问 / h2agent Bridge approvals and questions

ApprovalsMixin 处理 DSH approval/request 与 user-question/ask：无人值守审批策略（非完全权限或核心
自动拒绝；完全权限下非核心自动允许）、提问取消、核心路径识别（含子代理调用参数）、会话级 core_grant
自动允许、danger-full-access 下非核心审批自动允许、审批/提问等待器注册与 API 唤醒、取消会话待决项；
同时覆盖假引擎审批所需的自动拒绝与核心判定辅助。
ApprovalsMixin handles DSH approval/request and user-question/ask: unattended policy (auto-reject
unless danger-full-access and non-core, which are auto-allowed), question cancellation, core-path
classification (including subagent call arguments), session-wide core_grant auto-allow, auto-allow
of non-core approvals in danger-full-access, approval/question waiter registration and API
resolution, and cancellation of pending session requests; it also provides auto-reject and core
classification helpers used by the fake engine.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

from .helpers import (
    APPROVAL_TIMEOUT,
    QUESTION_TIMEOUT,
    _cap,
    _store,
    _uid,
    _within,
)
from .lanes import _Lane


class ApprovalsMixin:
    """# 审批/提问 mixin。Approvals and questions mixin."""

    def _auto_reject_approval(
        self,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        payload: dict[str, Any],
        *,
        core: bool,
    ) -> str:
        """# 无人值守自动拒绝审批：写审批行、事件与审计（不挂起）。Auto-reject an unattended approval."""
        approval_id = _uid("ap")
        reason = _cap(payload.get("reason") or "", 1000)
        tool_name = str(payload.get("toolName") or "")
        call_id = str(payload.get("callId") or payload.get("call_id") or "")
        ts = _store(ctx).now()
        _store(ctx).execute(
            ctx,
            "INSERT INTO approvals(id, session_id, owner, tool_name, call_id, reason, scope, "
            "status, decision, created_at, decided_at, decided_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                approval_id,
                session_id,
                user,
                tool_name,
                call_id,
                reason,
                "core" if core else "once",
                "rejected",
                "auto_rejected",
                ts,
                ts,
                "automation",
            ),
        )
        _store(ctx).append_event(
            ctx,
            session_id,
            "approval.auto_rejected",
            {
                "id": approval_id,
                "toolName": tool_name,
                "callId": call_id,
                "reason": reason,
                "core": core,
                "outcome": "rejected",
                "auto": True,
                "unattended": True,
            },
        )
        _store(ctx).audit(
            ctx,
            user,
            role,
            "approval.auto_rejected",
            session_id,
            tool=tool_name,
            callId=call_id,
            core=core,
            unattended=True,
        )
        return "rejected"

    def _auto_allow_approval(
        self,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        payload: dict[str, Any],
        *,
        permission: str,
        unattended: bool = False,
    ) -> str:
        """# 自动允许非核心审批（完全权限）：写审批行、事件与审计。Auto-allow non-core under full access."""
        approval_id = _uid("ap")
        reason = _cap(payload.get("reason") or "", 1000)
        tool_name = str(payload.get("toolName") or "")
        call_id = str(payload.get("callId") or payload.get("call_id") or "")
        ts = _store(ctx).now()
        _store(ctx).execute(
            ctx,
            "INSERT INTO approvals(id, session_id, owner, tool_name, call_id, reason, scope, "
            "status, decision, created_at, decided_at, decided_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                approval_id,
                session_id,
                user,
                tool_name,
                call_id,
                reason,
                "once",
                "allowed",
                "auto_allowed",
                ts,
                ts,
                "policy",
            ),
        )
        _store(ctx).append_event(
            ctx,
            session_id,
            "approval.auto",
            {
                "id": approval_id,
                "toolName": tool_name,
                "callId": call_id,
                "reason": reason[:300],
                "outcome": "allowed-once",
                "auto": True,
                "unattended": unattended,
                "core": False,
                "permission": permission,
                "policy": "danger-full-access",
            },
        )
        _store(ctx).audit(
            ctx,
            user,
            role,
            "approval.auto_allowed",
            session_id,
            tool=tool_name,
            callId=call_id,
            core=False,
            permission=permission,
            policy="danger-full-access",
            unattended=bool(unattended),
        )
        return "allowed-once"

    def _call_args(
        self, ctx: Any, session_id: str, call_id: str, agent_session_id: str = ""
    ) -> dict[str, Any]:
        """# 从事件表找 callId 参数（含子代理工具调用）。Find tool call args including subagents."""
        if not call_id:
            return {}
        rows = _store(ctx).query(
            ctx,
            "SELECT type, data FROM session_events WHERE session_id = ? AND type IN "
            "('tool.call', 'subagent.tool.call') ORDER BY seq DESC LIMIT 40",
            (session_id,),
        )
        for row in rows:
            try:
                data = json.loads(row["data"] or "{}")
            except ValueError:
                continue
            if data.get("callId") != call_id:
                continue
            if (
                row["type"] == "subagent.tool.call"
                and agent_session_id
                and data.get("agentSessionId") != agent_session_id
            ):
                continue
            raw = data.get("arguments")
            if isinstance(raw, str):
                try:
                    parsed = json.loads(raw)
                except ValueError:
                    return {}
                return parsed if isinstance(parsed, dict) else {}
            if isinstance(raw, dict):
                return raw
        return {}

    def _is_core_target(
        self, ctx: Any, user: str, session_id: str, call_id: str, agent_session_id: str = ""
    ) -> bool:
        """# 依据 tool/call 参数判断是否命中核心路径（支持子代理）。Classify call args."""
        args = self._call_args(ctx, session_id, call_id, agent_session_id)
        raw = (
            args.get("file_path") or args.get("path") or args.get("filePath") or args.get("target")
        )
        if not isinstance(raw, str) or not raw.strip():
            return False
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        row = _store(ctx).query_one(
            ctx, "SELECT workspace_path FROM sessions WHERE id = ?", (session_id,)
        )
        base = Path(row["workspace_path"]) if row else Path(".")
        target = Path(raw).expanduser()
        if not target.is_absolute():
            target = base / target
        try:
            resolved = target.resolve()
        except OSError:
            resolved = target
        h2 = home.h2(ctx).resolve()
        try:
            resolved.relative_to(h2)
            return False
        except ValueError:
            pass
        guard_core = home.core_paths(ctx)
        return any(_within(resolved, path) for path in guard_core)

    def _guard_args_mention_core(
        self, ctx: Any, user: str, session_id: str, call_id: str, agent_session_id: str = ""
    ) -> bool:
        """# 守卫未明确目标时，从工具参数中识别是否真的触及 h2code/h2agent 核心。

        只认实际核心路径/相对核心前缀；先剔除 .h2 目录（工作区/插件/运行时数据都在 .h2 下，
        不属于 h2code/h2agent 核心源码），避免把工作区内路径误判为核心。
        """
        args = self._call_args(ctx, session_id, call_id, agent_session_id)
        if not args:
            return False
        try:
            home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
            h2 = str(home.h2(ctx).resolve())
            repo = home.repo_root(ctx).resolve()
            core_paths = [str(p.resolve()) for p in home.core_paths(ctx)]
        except Exception:  # noqa: BLE001 - fallback regex below still checks relative core names
            h2 = ""
            repo = None
            core_paths = []
        texts: list[str] = []

        def walk(value: Any, depth: int = 0) -> None:
            if depth > 6 or len(texts) > 80:
                return
            if isinstance(value, str):
                texts.append(value[:40000])
            elif isinstance(value, dict):
                for val in value.values():
                    walk(val, depth + 1)
            elif isinstance(value, list):
                for val in value[:60]:
                    walk(val, depth + 1)

        walk(args)
        core_re = re.compile(
            r"(?:^|[\s'\"=(:,/])"
            r"(?:h2code|project/h2agent|project/sys|project/example)"
            r"(?:/|\b)"
        )
        for raw in texts:
            text = raw
            if h2:
                text = text.replace(h2, " ")
            # 相对/其他绝对前缀的 .h2/plugins、.h2/workspace 路径也不属于核心源码。
            text = text.replace("project/h2agent/.h2", ".h2")
            if repo is not None:
                for path in core_paths:
                    if path and path in text:
                        return True
            if core_re.search(text):
                return True
        return False

    def _guard_reason_is_core(
        self,
        ctx: Any,
        user: str,
        session_id: str,
        payload: dict[str, Any],
        agent_session_id: str = "",
    ) -> tuple[bool, bool]:
        """# 解析守卫审批：返回 (is_core, is_guard_ask)。

        0.12.4 及更早守卫把所有“需审批”动作都写成 h2agent-guard:core: 前缀；这里按原因区分：
        - 真正核心目标写入/无法解析核心目标/删除/绕过/git 写：core；
        - Computer Use、内联脚本无法解析、插件管理、终端、worktree、未知工具等：非核心审批
          （完全权限下自动同意；工作区内修改等低权限仍按无人值守/常规审批处理）。
        若守卫已升级为 h2agent-guard:approval: 前缀，则仅按参数是否触及核心判断。
        """
        reason = str(payload.get("reason") or "")
        call_id = str(payload.get("callId") or payload.get("call_id") or "")
        if reason.startswith("h2agent-guard:approval:"):
            return self._guard_args_mention_core(
                ctx, user, session_id, call_id, agent_session_id
            ), True
        if not reason.startswith("h2agent-guard:core:"):
            return False, False
        low = reason.lower()
        # 明确的核心路径/核心写入（中英文守卫文案）
        if "核心路径" in reason or "核心写入" in reason or "核心文件" in reason:
            return True, True
        if re.search(r"\bcore\b[^.]{0,48}write requires approval", low):
            return True, True
        # 无法解析目标/删除/绕过/git 写：保守按核心（fail-closed）；其余通用高危问询归非核心。
        if (
            "cannot resolve write target" in low
            or "unresolved-write" in low
            or "bypass delete" in low
            or "git write requires approval" in low
        ):
            return True, True
        return self._guard_args_mention_core(ctx, user, session_id, call_id, agent_session_id), True

    def _approval_is_core(
        self,
        ctx: Any,
        user: str,
        session_id: str,
        payload: dict[str, Any],
        agent_session_id: str = "",
    ) -> bool:
        """# 判断审批是否属于核心保护（守卫标记或参数命中核心，支持子代理）。Core check."""
        reason = str(payload.get("reason") or "")
        if reason.startswith("h2agent-guard:"):
            is_core, _ask = self._guard_reason_is_core(
                ctx, user, session_id, payload, agent_session_id
            )
            return is_core
        call_id = str(payload.get("callId") or payload.get("call_id") or "")
        if call_id:
            return self._is_core_target(ctx, user, session_id, call_id, agent_session_id)
        return False

    def handle_approval(self, ctx: Any, lane: _Lane, request: Any) -> None:
        """# 处理 DSH approval/request（DB + 等待用户/自动会话授权）。Handle an approval request."""
        payload = request.payload if isinstance(request.payload, dict) else {}
        raw_session_id = str(payload.get("sessionId") or "")
        session_id = self._root_of(raw_session_id) if raw_session_id else ""
        agent_session_id = raw_session_id if raw_session_id and raw_session_id != session_id else ""
        row = _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
        if row is None:
            lane.harness.client.respond(request.id, {"outcome": "rejected"})
            return
        user = row["owner"]
        role = lane.role
        core = self._approval_is_core(
            ctx, user, session_id, payload, agent_session_id=agent_session_id
        )
        if not core and str(payload.get("reason") or "").startswith("h2agent-guard:core:"):
            # 非核心的高危问询（CUA/内联脚本/插件/终端等）规范化原因前缀，避免报告/事件误称 core。
            payload = dict(payload)
            payload["reason"] = (
                "h2agent-guard:approval:"
                + str(payload.get("reason") or "")[len("h2agent-guard:core:") :]
            )
        state = self._running.get(session_id)
        unattended = bool(state is not None and state.get("unattended"))
        permission = str(row["permission"] or "")
        # 无人值守：完全权限只放行非核心；核心/受保护路径与其他安全级别一律自动拒绝（不弹窗、不挂起）。
        if unattended and (permission != "danger-full-access" or core):
            self._auto_reject_approval(ctx, user, role, session_id, payload, core=core)
            try:
                lane.harness.client.respond(request.id, {"outcome": "rejected"})
            except Exception:  # noqa: BLE001 - runtime may be closed
                pass
            return
        if core and bool(row["core_grant"]):
            lane.harness.client.respond(request.id, {"outcome": "allowed-once"})
            _store(ctx).append_event(
                ctx,
                session_id,
                "approval.auto",
                {
                    "toolName": payload.get("toolName"),
                    "callId": payload.get("callId"),
                    "reason": str(payload.get("reason") or "")[:300],
                    "agentSessionId": agent_session_id,
                },
            )
            _store(ctx).audit(
                ctx,
                user,
                role,
                "approval.auto_allowed",
                session_id,
                core=True,
                tool=payload.get("toolName"),
            )
            return
        if permission == "danger-full-access" and not core:
            outcome = self._auto_allow_approval(
                ctx, user, role, session_id, payload, permission=permission, unattended=unattended
            )
            try:
                lane.harness.client.respond(request.id, {"outcome": outcome})
            except Exception:  # noqa: BLE001 - runtime may be closed
                pass
            return
        approval_id = _uid("ap")
        reason = _cap(payload.get("reason") or "", 1000)
        _store(ctx).execute(
            ctx,
            "INSERT INTO approvals(id, session_id, owner, tool_name, call_id, reason, scope, "
            "status, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                approval_id,
                session_id,
                user,
                str(payload.get("toolName") or ""),
                str(payload.get("callId") or ""),
                reason,
                "core" if core else "once",
                "pending",
                _store(ctx).now(),
            ),
        )
        _store(ctx).append_event(
            ctx,
            session_id,
            "approval.request",
            {
                "id": approval_id,
                "toolName": payload.get("toolName"),
                "callId": payload.get("callId"),
                "reason": reason,
                "core": core,
                "agentSessionId": agent_session_id,
            },
        )
        waiter = {"event": threading.Event(), "outcome": None}
        with self._lock:
            self._approval_waiters[approval_id] = waiter
        waiter["event"].wait(timeout=APPROVAL_TIMEOUT)
        with self._lock:
            self._approval_waiters.pop(approval_id, None)
        outcome = str(waiter["outcome"] or "rejected")
        try:
            lane.harness.client.respond(request.id, {"outcome": outcome})
        except Exception:  # noqa: BLE001 - runtime may be closed
            pass
        if outcome not in {"allowed-once", "rejected"}:
            _store(ctx).execute(
                ctx,
                "UPDATE approvals SET status = 'expired', decided_at = ? WHERE id = ? AND "
                "status = 'pending'",
                (_store(ctx).now(), approval_id),
            )
            _store(ctx).append_event(
                ctx, session_id, "approval.decided", {"id": approval_id, "outcome": "expired"}
            )
        elif not waiter.get("decided"):
            _store(ctx).execute(
                ctx,
                "UPDATE approvals SET status = 'expired', decided_at = ? WHERE id = ? AND "
                "status = 'pending'",
                (_store(ctx).now(), approval_id),
            )
            _store(ctx).append_event(
                ctx, session_id, "approval.decided", {"id": approval_id, "outcome": "expired"}
            )

    def resolve_approval(
        self, ctx: Any, approval_id: str, outcome: str, *, session_grant: bool = False
    ) -> None:
        """# 由 API 唤醒等待中的审批。Resolve a pending approval from the API."""
        with self._lock:
            waiter = self._approval_waiters.get(approval_id)
        row = _store(ctx).query_one(ctx, "SELECT * FROM approvals WHERE id = ?", (approval_id,))
        if waiter is not None:
            waiter["outcome"] = outcome
            waiter["decided"] = True
            waiter["event"].set()
        if row is not None:
            _store(ctx).append_event(
                ctx,
                row["session_id"],
                "approval.decided",
                {
                    "id": approval_id,
                    "outcome": outcome,
                    "scope": "session" if session_grant else "once",
                },
            )

    def _cancel_session_waiters(self, ctx: Any, session_id: str, outcome: str) -> None:
        """# 取消会话所有待决审批/提问。Cancel pending requests for a session."""
        rows = _store(ctx).query(
            ctx,
            "SELECT id FROM approvals WHERE session_id = ? AND status = 'pending'",
            (session_id,),
        )
        with self._lock:
            for row in rows:
                waiter = self._approval_waiters.get(row["id"])
                if waiter is not None:
                    waiter["outcome"] = outcome
                    waiter["event"].set()
        _store(ctx).execute(
            ctx,
            "UPDATE approvals SET status = 'expired', decided_at = ? WHERE session_id = ? AND "
            "status = 'pending'",
            (_store(ctx).now(), session_id),
        )
        questions = _store(ctx).query(
            ctx,
            "SELECT id FROM questions WHERE session_id = ? AND status = 'pending'",
            (session_id,),
        )
        with self._lock:
            for row in questions:
                waiter = self._question_waiters.get(row["id"])
                if waiter is not None:
                    waiter["answer"] = {"cancelled": True}
                    waiter["event"].set()
        _store(ctx).execute(
            ctx,
            "UPDATE questions SET status = 'expired', decided_at = ? WHERE session_id = ? AND "
            "status = 'pending'",
            (_store(ctx).now(), session_id),
        )

    def handle_question_request(self, ctx: Any, lane: _Lane, request: Any) -> None:
        """# 处理非原生 user-question 请求（兜底拒绝）。Fallback reject for direct question requests."""
        try:
            lane.harness.client.respond_error(request.id, code=-32601, message="unsupported")
        except Exception:  # noqa: BLE001 - runtime closed
            pass

    def _on_user_question(
        self, ctx: Any, user: str, request: Any, cancelled: threading.Event
    ) -> dict[str, Any]:
        """# SDK on_user_question 回调：记录待答问题并等待前端回答。Handle native user questions."""
        try:
            payload = (
                request.model_dump() if hasattr(request, "model_dump") else dict(request or {})
            )
        except Exception:  # noqa: BLE001 - defensive conversion
            payload = {}
        raw_session_id = str(payload.get("session_id") or payload.get("sessionId") or "")
        session_id = self._root_of(raw_session_id) if raw_session_id else ""
        agent_session_id = raw_session_id if raw_session_id and raw_session_id != session_id else ""
        questions = payload.get("questions") if isinstance(payload, dict) else []
        state = self._running.get(session_id) if session_id else None
        if state is not None and state.get("unattended"):
            _store(ctx).append_event(
                ctx,
                session_id,
                "question.auto_cancelled",
                {"questions": questions, "outcome": "cancelled", "unattended": True},
            )
            _store(ctx).audit(
                ctx,
                user,
                str(state.get("role") or "automation"),
                "question.auto_cancelled",
                session_id,
                unattended=True,
            )
            return {"cancelled": True}
        qid = _uid("q")
        owner = user
        row = _store(ctx).query_one(ctx, "SELECT owner FROM sessions WHERE id = ?", (session_id,))
        if row is not None:
            owner = row["owner"]
        _store(ctx).execute(
            ctx,
            "INSERT INTO questions(id, session_id, owner, payload, status, created_at) "
            "VALUES(?,?,?,?,?,?)",
            (
                qid,
                session_id,
                owner,
                json.dumps({"questions": questions}, ensure_ascii=False),
                "pending",
                _store(ctx).now(),
            ),
        )
        _store(ctx).append_event(
            ctx,
            session_id,
            "question.request",
            {"id": qid, "questions": questions, "agentSessionId": agent_session_id},
        )
        waiter = {"event": threading.Event(), "answer": None}
        with self._lock:
            self._question_waiters[qid] = waiter
        deadline = time.monotonic() + QUESTION_TIMEOUT
        while not waiter["event"].wait(timeout=0.5):
            if cancelled.is_set() or time.monotonic() > deadline:
                waiter["answer"] = {"cancelled": True}
                break
        with self._lock:
            self._question_waiters.pop(qid, None)
        answer = waiter["answer"]
        if isinstance(answer, dict):
            return answer
        return {"cancelled": True}

    def resolve_question(self, ctx: Any, qid: str, answer: Any) -> None:
        """# 由 API 唤醒等待中的用户提问。Resolve a question from the API."""
        with self._lock:
            waiter = self._question_waiters.get(qid)
        if waiter is not None:
            waiter["answer"] = answer if isinstance(answer, dict) else {"cancelled": True}
            waiter["event"].set()
        row = _store(ctx).query_one(ctx, "SELECT session_id FROM questions WHERE id = ?", (qid,))
        if row is not None:
            payload: dict[str, Any] = {
                "id": qid,
                "cancelled": bool(isinstance(answer, dict) and answer.get("cancelled")),
            }
            if isinstance(answer, dict) and isinstance(answer.get("answers"), list):
                payload["answers"] = answer["answers"]
            _store(ctx).append_event(ctx, row["session_id"], "question.answered", payload)
