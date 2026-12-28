"""
# h2agent 共享壳 404 页 / h2agent shared-shell 404 page

页面路由未命中时由核心 HTTP 运行时调用（<root>/404.py 约定）：通过 h2agent 自有 UI 组件库渲染 404
（已登录用产品外壳，未登录用独立品牌页）；HTTP 404、no-store；/api/* 与 /static/* 的 404 仍为 JSON。
Called by the core HTTP runtime on a missing page route: renders 404 via h2agent UI (product shell
when signed in, standalone brand page when signed out); HTTP 404, no-store; /api/* stay JSON.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {"name": "页面不存在", "icon": "search", "menu": False}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 404 页面（直接 /404 或核心未命中路由调用）。Render the 404 page."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    return ui.not_found_page(ctx, request)
