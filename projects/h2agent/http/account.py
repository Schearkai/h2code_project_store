"""
# h2agent 账户页路由 / h2agent account page route

/account 路由适配器：保留 PAGE 元数据与 handler 方法校验；通过
ctx.module.load_module("h2agent/admin/web/account") 调用页面渲染实现并传入 ui。页面内容与布局位于
admin/web/account.py。

Route adapter for /account: keeps PAGE metadata and the handler method check; loads the renderer via
ctx.module.load_module("h2agent/admin/web/account") and passes ui. Page content and layout live in
admin/web/account.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {"name": "账户", "icon": "user", "order": 900}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /account。Handle GET /account."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    web = ctx.module.load_module("h2agent/admin/web/account")
    return web.render(ctx, request, ui)
