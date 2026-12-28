"""
# h2agent 用量与轨迹页路由 / h2agent usage and trajectory page route

/usage 路由适配器：保留 PAGE 元数据与 handler 方法校验；通过
ctx.module.load_module("h2agent/admin/web/usage") 调用页面渲染实现并传入 ui。页面内容与布局位于
admin/web/usage.py。

Route adapter for /usage: keeps PAGE metadata and the handler method check; loads the renderer via
ctx.module.load_module("h2agent/admin/web/usage") and passes ui. Page content and layout live in
admin/web/usage.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {"name": "用量与轨迹", "icon": "bar-chart", "order": 15}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /usage。Handle GET /usage."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    web = ctx.module.load_module("h2agent/admin/web/usage")
    return web.render(ctx, request, ui)
