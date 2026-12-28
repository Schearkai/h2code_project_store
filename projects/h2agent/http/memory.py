"""
# h2agent 记忆页路由 / h2agent memory page route

GET /memory 兼容子页路由：登录守卫 + 记忆开关校验；未开启返回 403 说明并引导到插件页。
开启时通过 admin/web/memory 渲染记忆管理内容；统一入口为 /learning，本页不再出现在左侧菜单。

Compatibility subpage for GET /memory: auth guard + memory switch check; the canonical learning
page is /learning, and this route is no longer shown in the sidebar.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {
    "name": "记忆",
    "menu": False,
    "icon": "database",
    "order": 9,
    "roles": ["system", "admin", "developer", "user"],
}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /memory。Handle GET /memory."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    actor, redirect = ui.guard(ctx, request)
    if redirect is not None:
        return redirect
    user = str(actor[0] if actor else "")
    memory = ctx.module.load_module("h2agent/admin/memory")
    if not memory.feature_enabled(ctx, user):
        content = ui.stack(
            ui.page_head(
                "记忆",
                "记忆开关当前未启用；请在插件页「插件」tab中开启后再访问。",
                [
                    ui.button(
                        "去插件页开启",
                        variant="primary",
                        size="sm",
                        icon_name="plugin",
                        href="/plugins",
                    )
                ],
                icon_name="database",
            ),
            ui.note(
                "记忆是统一学习插件的独立开关，默认关闭；开启后会话结束会自动整理长期记忆，"
                "并在运行时注入相关记忆；统一入口为 /learning。关闭时不会读取或注入任何记忆。",
                tone="warning",
            ),
            gap="lg",
            class_name="ui-page",
        )
        return ui.page(
            ctx,
            request,
            active="memory",
            title="记忆",
            content=content,
            extra_css=[
                "/static/css/h2agent.css",
                "/static/css/h2a-pages.css",
                "/static/css/h2a-features.css",
            ],
            status=403,
        )
    web = ctx.module.load_module("h2agent/admin/web/memory")
    return web.render(ctx, request, ui)
