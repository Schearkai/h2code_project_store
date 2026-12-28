"""
# h2agent API 提问路由 / h2agent API questions route

GET /api/v1/questions?session_id=：Token 鉴权；查询本人待回答提问（问题/选项/多选标记）。
POST /api/v1/questions：Token 鉴权；{id, answer:{answers:[{id, selected:[标签], custom?}]}} 回答提问
（也兼容顶层 answers / cancelled），使等待中的 API 运行继续；等价于 Web 提问选择框。实现位于 admin/api_service.py。

Route adapter for /api/v1/questions; business logic lives in admin/api_service.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/v1/questions。Handle /api/v1/questions."""
    service = ctx.module.load_module("h2agent/admin/api_service")
    return await service.questions_handler(ctx, request)
