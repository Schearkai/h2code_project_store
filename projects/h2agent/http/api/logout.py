"""
# h2agent退出 API / Example logout API / Example logout API

POST /api/logout：删除当前会话并清除 h2sid Cookie（幂等）。
POST /api/logout: deletes the session and clears the h2sid cookie (idempotent).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

_SERVICE_REF = "sys/admin/service"


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 POST /api/logout。Handle POST /api/logout"""
    if request.method != "POST":
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    if not http_util.same_origin(request):
        return http_util.fail("H2-7108", "Cross-origin request rejected", 403)
    service = ctx.module.load(_SERVICE_REF, class_name="AdminService", singleton=True)
    return service.logout(ctx, request)
