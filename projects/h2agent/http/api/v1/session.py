"""
# h2agent API 会话路由 / h2agent API session route

GET /api/v1/session：查询 API 会话与默认项；POST：action=reset|update|stop（重建/调整/停止）。
Token 鉴权；实现位于 admin/api_service.py。

Route adapter for /api/v1/session; logic lives in admin/api_service.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/v1/session。Handle /api/v1/session."""
    service = ctx.module.load_module("h2agent/admin/api_service")
    return await service.session_handler(ctx, request)
