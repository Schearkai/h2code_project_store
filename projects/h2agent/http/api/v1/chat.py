"""
# h2agent API 对话路由 / h2agent API chat route

POST /api/v1/chat：Token 鉴权（Authorization: Bearer 或 X-API-Key）；支持 JSON/multipart、
stream 流式 SSE 与非流式 JSON；复用用户唯一 API 会话。实现位于 admin/api_service.py。

Route adapter for POST /api/v1/chat; business logic lives in admin/api_service.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 POST /api/v1/chat。Handle /api/v1/chat."""
    service = ctx.module.load_module("h2agent/admin/api_service")
    return await service.chat_handler(ctx, request)
