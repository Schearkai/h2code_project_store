"""
# h2agent资料更新 API / Example profile update API / Example profile update API

POST /api/account/profile {email,phone}：调用 sys 服务更新当前用户资料。
POST /api/account/profile: delegates to sys service to update own profile.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

_SERVICE_REF = "sys/admin/service"


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 POST /api/account/profile。Handle POST /api/account/profile"""
    if request.method != "POST":
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    service = ctx.module.load(_SERVICE_REF, class_name="AdminService", singleton=True)
    return service.profile_update(ctx, request)
