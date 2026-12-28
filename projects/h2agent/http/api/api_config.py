"""
# h2agent API 配置管理 API / h2agent API config management API

GET /api/api_config：当前用户 Token（仅本人可见）、API 会话快照、默认模型/模式/权限；
POST /api/api_config：action=rotate|revoke|reset_session|update_session；写操作同源校验、
仅本人、no-store；Token 文件 0600 保存。API 调用鉴权使用 Token，不复用 Web Cookie。

Owner-only management API for the API config page; business logic in admin/api_access.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

_POST_ACTIONS = {"rotate", "revoke", "reset_session", "update_session"}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/api_config。Handle /api/api_config."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    action = "api_config"
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_user(ctx, user, role)
        access = ctx.module.load_module("h2agent/admin/api_access")
        if request.method in {"GET", "HEAD"}:
            return http_util.ok(access.status(ctx, user, role, request))
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        action = str(body.get("action") or "")
        if action not in _POST_ACTIONS:
            raise ValueError("unknown action")
        try:
            if action == "rotate":
                access.rotate(ctx, user)
                result = {"rotated": True}
            elif action == "revoke":
                access.revoke(ctx, user)
                result = {"revoked": True}
            elif action == "reset_session":
                result = {
                    "reset": True,
                    "session": access.reset_session(
                        ctx,
                        user,
                        role,
                        preset=body.get("preset") or None,
                        permission=body.get("permission") or None,
                    ),
                }
            else:
                result = {
                    "updated": True,
                    "session": access.update_session(ctx, user, role, body),
                }
        except Exception as exc:  # noqa: BLE001 - ApiError translation
            if isinstance(exc, access.ApiError):
                return http_util.fail("H2-7003", exc.message, int(exc.status))
            raise
        payload = access.status(ctx, user, role, request)
        payload.update(result)
        return http_util.ok(payload)
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action=action)
