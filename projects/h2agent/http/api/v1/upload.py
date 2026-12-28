"""
# h2agent API 附件上传路由 / h2agent API upload route

POST /api/v1/upload：Token 鉴权；multipart（file/files）或 JSON attachments；先落盘为 upload，
再在 /api/v1/chat 中以 upload_ids 引用。单文件 ≤8MB、单次 ≤10 个。实现位于 admin/api_service.py。

Route adapter for POST /api/v1/upload; logic lives in admin/api_service.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 POST /api/v1/upload。Handle /api/v1/upload."""
    service = ctx.module.load_module("h2agent/admin/api_service")
    return await service.upload_handler(ctx, request)
