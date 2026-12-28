"""
# h2agent 登录页 / h2agent login page

GET /login：通过 h2agent 自有 UI 组件库（ui = ctx.module.load_module("h2agent/admin/ui")）渲染产品级
登录页；复用 sys 账号、/api/login、/api/state 与公共 login.js 表单契约（data-auth-form）。已登录时 302 到
安全 next；未登录展示品牌介绍 + 登录表单。
GET /login: product login page built via h2agent's own UI library; reuses sys accounts, /api/login,
/api/state and the shared login.js form contract. Signed-in visitors are redirected to safe next.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {"name": "登录", "icon": "login", "menu": False}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /login。Handle GET /login."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    return ui.login_page(ctx, request)
