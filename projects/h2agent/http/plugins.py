"""
# h2agent 插件管理页路由 / h2agent plugin manager page route

GET /plugins 路由适配器：保留 PAGE 元数据与 handler 方法校验；通过
ctx.module.load_module("h2agent/admin/web/plugins") 调用页面渲染实现并传入 ui 与
admin/plugins.catalog() 数据。二级菜单/卡片/钩子布局位于 admin/web/plugins.py。

Route adapter for GET /plugins: keeps PAGE metadata and the handler method check; loads the
renderer via ctx.module.load_module("h2agent/admin/web/plugins") and passes ui plus the
admin/plugins.catalog() data. Tabs/cards/hooks live in admin/web/plugins.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {"name": "插件", "icon": "plugin", "order": 18}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /plugins。Handle GET /plugins."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    user, profile = ui.actor(ctx, request)
    role = str(profile.get("role") or "user")
    plugins = ctx.module.load_module("h2agent/admin/plugins")
    data = plugins.catalog(ctx, user, role)
    web = ctx.module.load_module("h2agent/admin/web/plugins")
    return web.render(ctx, request, ui, data)
