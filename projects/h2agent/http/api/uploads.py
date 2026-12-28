"""
# h2agent 上传 API / h2agent uploads API

POST /api/uploads：JSON {session_id, filename, mime, data(base64)}；保存到 .h2/uploads/<user>/<session>/，
单文件上限 8MB（服务 max_body_bytes 512MB，0.11.1 起为插件上传放宽；附件仍按 8MB 校验），仅本人/本会话；返回 upload id 供消息引用。
POST /api/uploads: JSON {session_id, filename, mime, data(base64)}; stored under
.h2/uploads/<user>/<session>/, max 8MB/file (server max_body_bytes 12MB), owner/session checked;
returns an upload id for message references.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 POST /api/uploads。Handle POST /api/uploads."""
    if request.method != "POST":
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        sessions = ctx.module.load(
            "h2agent/admin/sessions", class_name="SessionService", singleton=True
        )
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_user(ctx, user, role)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        return http_util.ok(sessions.upload(ctx, user, body))
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="uploads")
