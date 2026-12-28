"""
# h2agent登录 API / Example login API / Example login API

POST /api/login {username,password}：同源校验后调用 sys 认证服务创建会话并下发 h2sid Cookie；跨站 403，失败 H2-7101。
POST /api/login: same-origin checked, delegates to sys auth, creates a session and sets h2sid.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

_SERVICE_REF = "sys/admin/service"


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 POST /api/login。Handle POST /api/login"""
    if request.method != "POST":
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    if not http_util.same_origin(request):
        return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
    service = ctx.module.load(_SERVICE_REF, class_name="AdminService", singleton=True)
    return service.login(ctx, request)
