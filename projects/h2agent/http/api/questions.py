"""
# h2agent 用户提问 API / h2agent questions API

GET /api/questions?session_id=：本人待回答提问（ask_user_question/plan review）；POST /api/questions：
{id, answer} 将答案回传 SDK。仅本人可访问；写操作同源校验、no-store。
GET /api/questions?session_id=: own pending questions (ask_user_question/plan review); POST:
{id, answer} resolves the SDK question. Owner-only, same-origin writes, no-store.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/questions。Handle /api/questions."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, _role, _profile = http_util.require_actor(ctx, request)
        sessions = ctx.module.load(
            "h2agent/admin/sessions", class_name="SessionService", singleton=True
        )
        if request.method in {"GET", "HEAD"}:
            sid = str((request.query or {}).get("session_id") or "")
            return http_util.ok({"questions": sessions.pending_questions(ctx, user, sid or None)})
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        return http_util.ok(sessions.answer_question(ctx, user, body))
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="questions")
