"""
# h2agent 技能学习页路由 / h2agent skill-learning page route

GET /skill_learning 兼容子页路由：登录守卫 + 技能学习开关校验；未开启返回 403 说明并引导到插件页。
开启时通过 admin/web/skill_learning 渲染技能管理内容；统一入口为 /learning，本页不再出现在左侧菜单。

Compatibility subpage for GET /skill_learning: auth guard + switch check; the canonical learning
page is /learning, and this route is no longer shown in the sidebar.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {
    "name": "技能学习",
    "menu": False,
    "icon": "lightbulb",
    "order": 10,
    "roles": ["system", "admin", "developer", "user"],
}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /skill_learning。Handle GET /skill_learning."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    actor, redirect = ui.guard(ctx, request)
    if redirect is not None:
        return redirect
    user = str(actor[0] if actor else "")
    skills = ctx.module.load_module("h2agent/admin/skills_learn")
    if not skills.feature_enabled(ctx, user):
        content = ui.stack(
            ui.page_head(
                "技能学习",
                "技能学习开关当前未启用；请在插件页「插件」tab中开启后再访问。",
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
                "技能学习是统一学习插件的独立开关，默认关闭；开启后会从会话中提炼/合并技能，"
                "安全技能跨会话验证后自动启用、高风险隔离；30 天休眠（低权重 14 天）、休眠 90 天回收；"
                "统一入口为 /learning。",
                tone="warning",
            ),
            gap="lg",
            class_name="ui-page",
        )
        return ui.page(
            ctx,
            request,
            active="skill_learning",
            title="技能学习",
            content=content,
            extra_css=[
                "/static/css/h2agent.css",
                "/static/css/h2a-pages.css",
                "/static/css/h2a-features.css",
            ],
            status=403,
        )
    web = ctx.module.load_module("h2agent/admin/web/skill_learning")
    return web.render(ctx, request, ui)
