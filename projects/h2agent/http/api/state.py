"""
# h2agent会话状态 API / Example session state API / Example session state API

GET /api/state：公开返回登录状态/当前用户（共用 sys 会话）。
GET /api/state: public session state (shared sys sessions).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

_SERVICE_REF = "sys/admin/service"


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /api/state。Handle GET /api/state"""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    service = ctx.module.load(_SERVICE_REF, class_name="AdminService", singleton=True)
    return service.state(ctx, request)
