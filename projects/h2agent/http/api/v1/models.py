"""
# h2agent API 模型与默认项路由 / h2agent API models route

GET /api/v1/models：返回当前用户默认模型/推理、模型目录、可用模式与权限、API 会话快照。
Token 鉴权；实现位于 admin/api_service.py。

Route adapter for GET /api/v1/models; logic lives in admin/api_service.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /api/v1/models。Handle /api/v1/models."""
    service = ctx.module.load_module("h2agent/admin/api_service")
    return await service.models_handler(ctx, request)
