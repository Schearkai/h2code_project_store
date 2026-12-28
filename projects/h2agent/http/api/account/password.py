"""
# h2agent修改密码 API / Example change-password API / Example change-password API

POST /api/account/password {old,new}：调用 sys 服务校验旧密码并轮换会话；错误 H2-7101/H2-7104。
POST /api/account/password: delegates to sys service (old password check + session rotation).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

_SERVICE_REF = "sys/admin/service"


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 POST /api/account/password。Handle POST /api/account/password"""
    if request.method != "POST":
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    service = ctx.module.load(_SERVICE_REF, class_name="AdminService", singleton=True)
    return service.change_password(ctx, request)
