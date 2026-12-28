"""
# h2agent 设置页路由 / h2agent settings page route

GET /settings 路由适配器：保留 PAGE 元数据、handler 方法校验；通过
ctx.module.load_module("h2agent/admin/web/settings") 调用页面渲染实现并传入 ui。
模型/偏好/运行时/工作区/工具/账户卡片位于 admin/web/settings.py。

Route adapter for GET /settings: keeps PAGE metadata and the handler method check; loads the
renderer via ctx.module.load_module("h2agent/admin/web/settings") and passes ui. Model/prefs/runtime/workspaces/tools/account cards live in
admin/web/settings.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {"name": "设置", "icon": "settings", "order": 20}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /settings。Handle GET /settings."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    web = ctx.module.load_module("h2agent/admin/web/settings")
    return web.render(ctx, request, ui)
