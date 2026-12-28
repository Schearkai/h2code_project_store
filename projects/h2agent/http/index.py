"""
# h2agent 对话主页面路由 / h2agent chat page route

GET / 路由适配器：保留 PAGE 元数据与 handler 方法校验；通过
ctx.module.load_module("h2agent/admin/web/index") 调用渲染入口并传入 ui，再由 admin/ui 渲染 DSH 风格
对话页。页面布局/控件/外壳位于 admin/ui，渲染入口位于 admin/web/index.py。

Route adapter for GET /: keeps PAGE metadata and the handler method check; loads the render
entry via ctx.module.load_module("h2agent/admin/web/index") and passes ui; admin/ui renders the
DSH-style chat page. Layout/controls/shell live in admin/ui and the render entry lives in
admin/web/index.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {"name": "对话", "icon": "message", "order": 0}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /。Handle GET /."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    web = ctx.module.load_module("h2agent/admin/web/index")
    return web.render(ctx, request, ui)
