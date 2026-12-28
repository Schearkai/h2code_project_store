"""
# h2agent 账户页渲染实现 / h2agent account page renderer

由 http/account.py 路由适配器（ctx.module.load_module("h2agent/admin/web/account")）加载并渲染
GET /account：产品外壳与资料/改密卡片；资料与改密表单复用 sys 表单契约（profile/password）与
account.js，账号/会话由 sys 认证模块提供。PAGE 元数据、路由与方法校验保留在 http 适配器中。

Renderer for GET /account loaded by the http/account.py route adapter: product shell plus profile/
password cards; forms reuse the sys form contracts and account.js; accounts/sessions come from sys
auth. PAGE metadata and route/method checks stay in the http adapter.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


def _content(ctx: Any, request: Any, ui: Any) -> str:
    """# 生成账户页内容。Build the account page content."""
    user, profile = ui.actor(ctx, request)
    role_label = ui.role_label(profile)
    email = str(profile.get("email") or "")
    phone = str(profile.get("phone") or "")
    info = ui.kv(
        [
            ("用户名", ui.text(user, mono=True)),
            ("权限", role_label),
            ("登录方式", "H2Code 统一账号（sys 与接入项目通用）"),
            ("邮箱 / 手机号", (email or "未填写") + " / " + (phone or "未填写") + "（在下方表单修改）"),
        ]
    )
    profile_card = ui.card(
        info,
        ui.form(ctx, "profile", {"email": email, "phone": phone}, "grid"),
        title="我的资料",
        subtitle="用户名与权限不可自行修改；邮箱、手机号选填且可自行更新",
    )
    password_card = ui.card(
        ui.form(ctx, "password", {}, "stack"),
        title="修改密码",
        subtitle="当前登录：" + user + " · 账号在 sys 与接入项目间通用",
    )
    warning = ""
    if profile.get("default_password"):
        warning = ui.note(
            "当前仍在使用默认密码 admin，请立即在下方「修改密码」中更换；修改后登录页提示会消失。",
            tone="warning",
        )
    note = ui.note(
        "h2agent 是独立项目，与 sys 共用 H2Code 账号体系；本页只管理本人资料与密码，用户管理请到 sys 后台。",
        tone="info",
    )
    header = ui.page_head(
        "我的账户",
        "管理我的资料与密码；用户管理在 sys 后台（system / admin 可见）。",
        [ui.button("返回对话", variant="secondary", size="sm", icon_name="message", href="/")],
        icon_name="user",
    )
    content = ui.stack(
        header,
        warning,
        note,
        ui.grid(profile_card, ui.stack(password_card, id="account-password"), columns=2),
        gap="lg",
        class_name="ui-page",
    )
    # 同源静态资源：账号页脚本由 h2agent 自托管，不依赖 sys 管理端口。
    base = ""
    return ui.page(
        ctx,
        request,
        active="account",
        title="账户",
        content=content,
        extra_css=["/static/css/h2a-pages.css"],
        extra_js=[base + "/static/js/api.js", base + "/static/js/pages/account.js"],
    )


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染账户页（路由适配器入口）。Render the account page."""
    return _content(ctx, request, ui)
