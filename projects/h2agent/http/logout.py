"""
# h2agent 项目退出页 / h2agent logout page

GET 只显示确认页，POST 才清除会话并 302 到 h2agent 登录页；不再传 next。menu:false 不进菜单。
GET shows a confirmation page only; POST clears the session, clears h2sid and redirects to /login.
No next parameter is propagated. menu:false keeps it out of the menu.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.server import Response

PAGE = {"name": "退出", "icon": "logout", "menu": False}


async def handler(ctx: Any, request: Any) -> Response:
    """# 处理 GET/POST /logout：GET 确认页、POST 退出。Handle GET/POST /logout."""
    logout = ctx.module.load_module("sys/admin/logout")
    return logout.handle(ctx, request, back_href="/")
