"""
# h2agent API 运行结果路由 / h2agent API run route

GET /api/v1/run?run_id=&session_id=&wait=1&timeout=：Token 鉴权；等待/查询某轮运行结果。
交互式审批流程：chat(approval_mode=defer) 返回 pending → POST /api/v1/approvals|questions →
GET /api/v1/run?wait=1 取最终结果（若再次 pending 则继续处理）。wait=0 返回即时快照。
实现位于 admin/api_service.py。

Route adapter for GET /api/v1/run; business logic lives in admin/api_service.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /api/v1/run。Handle /api/v1/run."""
    service = ctx.module.load_module("h2agent/admin/api_service")
    return await service.run_handler(ctx, request)
