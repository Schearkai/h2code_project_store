"""
# h2agent API 审批路由 / h2agent API approvals route

GET /api/v1/approvals?session_id=：Token 鉴权；查询本人待审批（含 core/本会话授权能力）。
POST /api/v1/approvals：Token 鉴权；{id, decision: allow|reject, scope: once|session} 决定审批，
使等待中的 API 运行继续；等价于 Web 审批弹窗确认。实现位于 admin/api_service.py。

Route adapter for /api/v1/approvals; business logic lives in admin/api_service.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/v1/approvals。Handle /api/v1/approvals."""
    service = ctx.module.load_module("h2agent/admin/api_service")
    return await service.approvals_handler(ctx, request)
