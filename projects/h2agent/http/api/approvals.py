"""
# h2agent 审批 API / h2agent approvals API

GET /api/approvals?session_id=：本人待决审批；POST /api/approvals：{id, decision: allow|reject,
scope: once|session}；仅核心审批支持 session（本会话内允许），由 Bridge 自动应答后续核心请求。
GET /api/approvals?session_id=: own pending approvals; POST: decide allow/reject with once|session
(session only for core approvals; Bridge auto-approves subsequent core requests in that session).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/approvals。Handle /api/approvals."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        sessions = ctx.module.load(
            "h2agent/admin/sessions", class_name="SessionService", singleton=True
        )
        if request.method in {"GET", "HEAD"}:
            sid = str((request.query or {}).get("session_id") or "")
            return http_util.ok({"approvals": sessions.pending_approvals(ctx, user, sid or None)})
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        return http_util.ok(sessions.decide_approval(ctx, user, role, body))
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="approvals")
