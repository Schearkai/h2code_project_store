"""
# h2agent 系统维护页路由 / h2agent system maintenance page route

/system 路由适配器：保留 PAGE 元数据与 handler 方法校验；通过
ctx.module.load_module("h2agent/admin/web/system") 调用页面渲染实现并传入 ui。页面内容与布局位于
admin/web/system.py。

Route adapter for /system: keeps PAGE metadata and the handler method check; loads the renderer via
ctx.module.load_module("h2agent/admin/web/system") and passes ui. Page content and layout live in
admin/web/system.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {"name": "系统维护", "icon": "server", "order": 800}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /system。Handle GET /system."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    web = ctx.module.load_module("h2agent/admin/web/system")
    return web.render(ctx, request, ui)
