"""
# h2agent API 配置页路由 / h2agent API config page route

GET /api_config：登录守卫；渲染「更多 → API配置」页（Token 管理、API 会话、模型/推理调整、
接口教程与上传用法）。渲染实现位于 admin/web/api_config.py。

Route adapter for GET /api_config; renderer lives in admin/web/api_config.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {
    "name": "API配置",
    "icon": "key",
    "order": 19,
    "roles": ["system", "admin", "developer", "user"],
}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /api_config。Handle GET /api_config."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    actor, redirect = ui.guard(ctx, request)
    if redirect is not None:
        return redirect
    web = ctx.module.load_module("h2agent/admin/web/api_config")
    return web.render(ctx, request, ui)
