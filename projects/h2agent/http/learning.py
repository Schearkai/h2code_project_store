"""
# h2agent 学习页路由 / h2agent learning page route

GET /learning 整合记忆页与技能学习页；任一功能开启时出现在左侧菜单。两个开关独立，
页面只渲染已开启的部分；均未开启时返回 403 说明。

Route adapter for GET /learning: one unified page for the independent memory and skill-learning
switches; it renders only enabled sections and returns a 403 explanation when both are off.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {
    "name": "学习",
    "icon": "lightbulb",
    "order": 9,
    "roles": ["system", "admin", "developer", "user"],
}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /learning。Handle GET /learning."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    actor, redirect = ui.guard(ctx, request)
    if redirect is not None:
        return redirect
    user = str(actor[0] if actor else "")
    memory = ctx.module.load_module("h2agent/admin/memory")
    skills = ctx.module.load_module("h2agent/admin/skills_learn")
    if not memory.feature_enabled(ctx, user) and not skills.feature_enabled(ctx, user):
        content = ui.stack(
            ui.page_head(
                "学习",
                "记忆与技能学习开关均未启用；请在插件页开启至少一个开关后再访问。",
                [
                    ui.button(
                        "去插件页开启",
                        variant="primary",
                        size="sm",
                        icon_name="plugin",
                        href="/plugins",
                    )
                ],
                icon_name="lightbulb",
            ),
            ui.note(
                "记忆与技能学习共用一个学习插件但开关独立；关闭时不会出现在左侧菜单。",
                tone="warning",
            ),
            gap="lg",
            class_name="ui-page",
        )
        return ui.page(
            ctx,
            request,
            active="learning",
            title="学习",
            content=content,
            extra_css=[
                "/static/css/h2agent.css",
                "/static/css/h2a-pages.css",
                "/static/css/h2a-features.css",
            ],
            status=403,
        )
    web = ctx.module.load_module("h2agent/admin/web/learning")
    return web.render(ctx, request, ui)
