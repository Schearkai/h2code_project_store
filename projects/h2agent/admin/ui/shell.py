"""
# h2agent UI 外壳、认证页与 404 / h2agent UI shell, auth page and 404

h2agent 自有产品外壳（不再套 sys 后台壳/组件）：侧栏导航、移动端抽屉、主题切换、图标 sprite、用户栏、
topbar 内容槽与 toast；登录页与 404 使用同一设计系统；鉴权仍复用 sys 账号/会话/角色与 /login、/logout。
Own product shell for h2agent (no sys admin frame/components): sidebar nav, mobile drawer, theme,
icon sprite, user footer, topbar slot and toasts; login/404 share the same design system; auth still
reuses sys accounts/sessions/roles and /login, /logout.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.server import Response

from .base import esc
from .components import button, note
from .icons import icon, sprite
from .sidebar import workspace_picker, workspace_sidebar

ROLE_LABELS = {
    "system": "系统管理员",
    "admin": "管理员",
    "developer": "开发者",
    "user": "用户",
}

NAV_ITEMS: list[dict[str, Any]] = [
    {"id": "files", "href": "/files", "label": "文件管理", "icon": "files"},
    {
        "id": "learning",
        "href": "/learning",
        "label": "学习",
        "icon": "lightbulb",
        "features": ["memory", "skill_learning"],
    },
    {"id": "plugins", "href": "/plugins", "label": "插件", "icon": "plugin"},
    {"id": "automations", "href": "/automations", "label": "自动化", "icon": "clock"},
    {
        "id": "more",
        "label": "更多",
        "icon": "grid",
        "children": [
            {"id": "usage", "href": "/usage", "label": "用量与轨迹", "icon": "bar-chart"},
            {"id": "api_config", "href": "/api_config", "label": "API配置", "icon": "key"},
            {"id": "settings", "href": "/settings", "label": "设置", "icon": "settings"},
            {
                "id": "projects",
                "href": "/projects",
                "label": "项目控制",
                "icon": "server",
                "roles": {"system"},
            },
            {
                "id": "system",
                "href": "/system",
                "label": "系统维护",
                "icon": "server",
                "roles": {"system"},
            },
            {"id": "account", "href": "/account", "label": "账户", "icon": "user"},
        ],
    },
]


def guard(ctx: Any, request: Any) -> tuple[tuple[str, dict[str, Any]] | None, Response | None]:
    """# 页面鉴权：未登录跳转 /login，否则返回 (user, profile)。Page auth guard."""
    access = ctx.module.load_module("sys/admin/access")
    frame = ctx.module.load_module("sys/admin/frame")
    state = access.page_state(ctx, request)
    if state.get("needs_setup") or state.get("user") is None:
        return None, Response(
            status=302,
            headers={"location": frame.login_url(ctx, request), "cache-control": "no-store"},
        )
    return (str(state["user"]), state.get("profile") or {}), None


NAV_TIPS: dict[str, tuple[str, str]] = {
    "learning": (
        "学习",
        "统一学习插件：记忆召回 + 自动技能提炼/语义去重、安全分级、权重休眠与回收；两个开关独立",
    ),
    "files": (
        "文件管理",
        "按工作区浏览/编辑文本（Monokai）、预览图片、下载/打包、回收站恢复与永久删除",
    ),
    "plugins": (
        "插件",
        "插件 / 市场 / MCP / 工具 / 技能管理；system 可安装/移除 profile 插件与自定义 MCP",
    ),
    "automations": ("自动化", "cron 定时任务、任务列表、运行历史与报告；可创建/停用/立即运行"),
    "usage": ("用量与轨迹", "Token、缓存命中、工具调用、子智能体与后台任务统计"),
    "api_config": (
        "API配置",
        "每用户独立 API 接口与 Token：专用会话复用、流式/非流式、模型与思考模式、模式选择、图片/音频上传与教程",
    ),
    "settings": ("设置", "模型与 API Key、默认模式/权限、工作区、MCP 与工具偏好"),
    "projects": (
        "项目控制",
        "仅 system：内部 run/control 通道查看/重启/启停项目（sys、example、h2agent）；不执行 shell",
    ),
    "system": ("系统维护", "健康检查、孤儿数据清理、审计日志、备份与运行时状态"),
    "account": ("账户", "个人资料与密码；账号体系统一由 sys 管理"),
}


def _nav_html(active: str, role: str, features: dict[str, Any] | None = None) -> str:
    """# 侧栏主导航（DSH 风格：固定项 + 更多菜单；功能插件开启才显示）。Sidebar navigation."""
    items: list[str] = []
    more_ids = {"usage", "api_config", "settings", "projects", "system", "account"}
    active_more = active in more_ids
    features = features or {}
    for item in NAV_ITEMS:
        nav_id = str(item["id"])
        feature = str(item.get("feature") or "")
        if feature and not features.get(feature):
            continue
        feature_list = item.get("features")
        if feature_list and not any(features.get(str(key)) for key in feature_list):
            continue
        tip_title, tip_desc = NAV_TIPS.get(nav_id, (str(item["label"]), ""))
        if item.get("children"):
            children = []
            for child in item["children"]:
                roles = child.get("roles")
                if roles and role not in roles:
                    continue
                cid = str(child["id"])
                ct, cd = NAV_TIPS.get(cid, (str(child["label"]), ""))
                ccls = "side-more-item" + (" is-active" if cid == active else "")
                children.append(
                    f'<a class="{ccls}" href="{esc(child["href"])}" data-nav="{esc(cid)}" '
                    f'title="{esc(cd or ct)}" data-tip-title="{esc(ct)}" data-tip-desc="{esc(cd)}">'
                    f"{icon(str(child['icon']), 'side-nav-ico', 16)}"
                    f"<span>{esc(child['label'])}</span></a>"
                )
            if not children:
                continue
            cls = "side-nav-item side-nav-more" + (" is-active" if active_more else "")
            items.append(
                '<div class="side-more" data-app-more-wrap>'
                f'<button class="{cls}" type="button" data-app-more aria-haspopup="menu" aria-expanded="false" '
                f'title="更多页面" data-tip-title="更多" data-tip-desc="用量与轨迹 / 设置 / 项目控制(system) / 系统维护 / 账户">'
                f"{icon(str(item['icon']), 'side-nav-ico', 18)}"
                f'<span class="side-nav-label">{esc(item["label"])}</span>'
                f"{icon('chevron-down', 'side-more-chev', 13)}</button>"
                f'<div class="side-more-menu" data-app-more-menu hidden role="menu">{"".join(children)}</div>'
                "</div>"
            )
            continue
        roles = item.get("roles")
        if roles and role not in roles:
            continue
        cls = "side-nav-item is-active" if nav_id == active else "side-nav-item"
        items.append(
            f'<a class="{cls}" href="{esc(item["href"])}" data-nav="{esc(nav_id)}"'
            f' title="{esc(tip_desc or tip_title)}" data-tip-title="{esc(tip_title)}" data-tip-desc="{esc(tip_desc)}">'
            f"{icon(str(item['icon']), 'side-nav-ico', 18)}"
            f'<span class="side-nav-label">{esc(item["label"])}</span></a>'
        )
    return "".join(items)


def _head(ctx: Any, request: Any, extra_css: list[str], plugin_css: list[str] | None = None) -> str:
    """# 组装 CSS 链接（含按用户启用的原生插件 CSS）。Build CSS links incl. enabled plugin CSS."""
    links = ['<link rel="stylesheet" href="/static/css/h2a-app.css">']
    for href in extra_css:
        links.append(f'<link rel="stylesheet" href="{esc(href)}">')
    links.append('<link rel="stylesheet" href="/static/css/h2a-picker.css">')
    for href in plugin_css or []:
        links.append(f'<link rel="stylesheet" href="{esc(href)}" data-h2a-plugin-asset="css">')
    return "".join(links)


def page(
    ctx: Any,
    request: Any,
    *,
    active: str,
    title: str = "",
    content: str = "",
    sidebar_extra: str = "",
    topbar_extra: str = "",
    extra_css: list[str] | None = None,
    extra_js: list[str] | None = None,
    allowed_roles: set[str] | None = None,
    body_class: str = "",
    status: int = 200,
) -> Response:
    """# 渲染完整 h2agent 页面（带外壳与鉴权）。Render a complete page through the shell."""
    actor, redirect = guard(ctx, request)
    if redirect is not None:
        return redirect
    assert actor is not None
    user, profile = actor
    role = str(profile.get("role") or "user")
    page_title = title or "H2Agent"
    extra_css = extra_css or []
    extra_js = extra_js or []
    frame = ctx.module.load_module("sys/admin/frame")
    logout = frame.logout_url(ctx, request)
    if allowed_roles is not None and role not in allowed_roles:
        status = 403
        content = (
            '<div class="app-forbidden">'
            f"{icon('lock', 'forbidden-ico', 28)}"
            "<h1>无权限访问</h1>"
            "<p>当前账号没有访问该页面的权限。</p>"
            '<a class="btn btn-primary" href="/">返回对话</a></div>'
        )
    features: dict[str, Any] = {}
    plugin_css: list[str] = []
    plugin_js: list[str] = []
    try:
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        features = ctx.module.load_module("h2agent/admin/workspace_env").read_features(
            home.workspace_root(ctx, user)
        )
        plugin_css, plugin_js = ctx.module.load_module(
            "h2agent/admin/plugin_packages"
        ).native_assets_for_features(home.project_dir(ctx), home.h2(ctx), features)
    except Exception:  # noqa: BLE001 - plugin/nav assets best effort
        plugin_css, plugin_js = [], []
    user_label = esc(user)
    role_label = esc(ROLE_LABELS.get(role, role))
    initial = esc(user[:1].upper() if user else "?")
    theme_icon = (
        '<span class="theme-ico-sun">' + icon("sun", "", 18) + "</span>"
        '<span class="theme-ico-moon">' + icon("moon", "", 18) + "</span>"
    )
    sidebar = (
        '<aside class="app-sidebar" data-app-sidebar>'
        '<div class="side-brand">'
        '<a class="brand-link" href="/" aria-label="H2Agent 对话">'
        '<span class="brand-mark" aria-hidden="true">H2</span>'
        '<span class="brand-copy"><span class="brand-name">H2Agent</span>'
        '<span class="brand-sub">DeepSeek Harness</span></span></a>'
        f'<button class="icon-btn side-collapse" type="button" data-app-collapse '
        f'title="收起侧栏" aria-label="收起侧栏">{icon("panel-left", "", 18)}</button>'
        "</div>" + f'<button class="side-new" type="button" data-h2a-new title="新会话">'
        f'{icon("plus", "", 16)}<span class="side-new-label">新会话</span></button>'
        + f'<nav class="side-nav" aria-label="主导航">{_nav_html(active, role, features)}</nav>'
        f'<div class="side-scroll" data-app-side-extra>{sidebar_extra or workspace_sidebar()}</div>'
        '<div class="side-foot">'
        f'<div class="side-user" title="{user_label} · {role_label}">'
        f'<span class="avatar">{initial}</span>'
        f'<span class="side-user-copy"><span class="side-user-name">{user_label}</span>'
        f'<span class="side-user-role">{role_label}</span></span></div>'
        '<div class="side-foot-actions">'
        f'<button class="icon-btn" type="button" data-app-theme title="切换亮/暗主题" '
        f'aria-label="切换主题">{theme_icon}</button>'
        f'<form class="logout-form" method="post" action="{esc(logout)}">'
        f'<button class="icon-btn" type="submit" title="退出登录" aria-label="退出登录">'
        f"{icon('logout', '', 18)}</button></form>"
        "</div></div></aside>"
    )
    default_topbar = '<div class="topbar-title">' + esc(page_title) + "</div>"
    topbar_slot = topbar_extra or default_topbar
    topbar = (
        '<header class="app-topbar">'
        f'<button class="icon-btn topbar-expand" type="button" data-app-collapse '
        f'title="展开侧栏" aria-label="展开侧栏">{icon("panel-left", "", 18)}</button>'
        f'<button class="icon-btn topbar-menu" type="button" data-app-menu title="菜单" '
        f'aria-label="打开菜单">{icon("menu", "", 18)}</button>'
        f'<div class="topbar-slot" data-app-topbar>{topbar_slot}</div>'
        '<div class="topbar-actions">'
        f'<button class="icon-btn topbar-theme" type="button" data-app-theme '
        f'title="切换亮/暗主题" aria-label="切换主题">{theme_icon}</button>'
        "</div></header>"
    )
    scripts = (
        '<script src="/static/js/auth-guard.js"></script>'
        '<script src="/static/js/h2a.js"></script><script src="/static/js/h2a-app.js"></script>'
        '<script src="/static/js/pages/workspace-picker.js"></script>'
    )
    for src in plugin_js:
        scripts += f'<script src="{esc(src)}" data-h2a-plugin-asset="js"></script>'

    if active != "dialogue":
        scripts += '<script src="/static/js/pages/sidebar.js"></script>'
    for src in extra_js:
        scripts += f'<script src="{esc(src)}"></script>'
    doc = (
        '<!DOCTYPE html><html lang="zh-CN" data-theme="dark"><head>'
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="referrer" content="same-origin">'
        '<meta name="color-scheme" content="dark light">'
        f"<title>{esc(page_title)} · H2Agent</title>"
        '<link rel="icon" href="/static/icons/favicon.svg" type="image/svg+xml">'
        '<script>(function(){try{var t=localStorage.getItem("h2a-theme");'
        'if(t==="light"||t==="dark")'
        'document.documentElement.setAttribute("data-theme",t);'
        "}catch(e){}})();</script>"
        f"{_head(ctx, request, extra_css, plugin_css)}</head>"
        f'<body class="app-body {esc(body_class)}">'
        f"{sprite(ctx)}"
        f'<div class="app" data-app>{sidebar}'
        '<div class="app-scrim" data-app-scrim></div>'
        f'<div class="app-main">{topbar}<main class="app-content" id="main">{content}</main></div>'
        '<div class="app-toasts" data-toasts aria-live="polite"></div>'
        "</div>"
        f"{workspace_picker()}"
        f"{scripts}</body></html>"
    )
    return Response.html(doc, status=status)


def _auth_base_head(ctx: Any, request: Any, title: str, extra_css: list[str]) -> str:
    """# 独立页面 head（登录/404）。Standalone page head."""
    css = ['<link rel="stylesheet" href="/static/css/h2a-app.css">']
    for href in extra_css:
        css.append(f'<link rel="stylesheet" href="{esc(href)}">')
    return (
        '<!DOCTYPE html><html lang="zh-CN" data-theme="dark"><head>'
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="referrer" content="same-origin">'
        '<meta name="color-scheme" content="dark light">'
        f"<title>{esc(title)} · H2Agent</title>"
        '<link rel="icon" href="/static/icons/favicon.svg" type="image/svg+xml">'
        '<script>(function(){try{var t=localStorage.getItem("h2a-theme");'
        'if(t==="light"||t==="dark")'
        'document.documentElement.setAttribute("data-theme",t);'
        "}catch(e){}})();</script>"
        f"{''.join(css)}</head>"
    )


def login_page(ctx: Any, request: Any) -> Response:
    """# 登录页（h2agent 自有设计；复用 sys 登录表单契约与 login.js）。Login page."""
    access = ctx.module.load_module("sys/admin/access")
    frame = ctx.module.load_module("sys/admin/frame")
    state = access.page_state(ctx, request)
    query = request.query if isinstance(request.query, dict) else {}
    target = frame.safe_next(query.get("next"), request, default="/")
    if state.get("user") is not None:
        return Response(status=302, headers={"location": target, "cache-control": "no-store"})
    # 登录页脚本必须走 h2agent 同源静态资源：公网只暴露 h2agent 端口，sys 的 5888 不可达。
    base = ""
    hint = ""
    if state.get("default_login"):
        hint = note(
            "当前仍在使用默认账号 admin / admin；登录后请到「账户」修改密码。默认密码修改后此提示会消失。",
            tone="warning",
            class_name="auth-hint",
        )
    form_html = (
        '<form class="ui-form auth-form" data-auth-form data-mode="login" '
        f'data-next="{esc(target)}" novalidate>'
        '<label class="ui-field"><span class="ui-field-label">用户名</span>'
        '<input class="input" id="auth-username" name="username" type="text" value="" '
        'placeholder="用户名（默认 admin）" autocomplete="username" maxlength="64" required></label>'
        '<label class="ui-field"><span class="ui-field-label">密码</span>'
        '<span class="password-wrap"><input class="input" id="auth-password" name="password" '
        'type="password" value="" placeholder="输入密码" autocomplete="current-password" required>'
        '<button class="password-toggle" type="button" data-password-toggle="#auth-password" '
        f'aria-label="显示密码" aria-pressed="false">{icon("eye", "", 18)}</button></span></label>'
        '<p class="auth-error" id="auth-error" role="alert" data-form-error hidden></p>'
        f'<button class="btn btn-primary btn-lg w-full" type="submit">'
        f"{icon('login', '', 18)}<span>登录</span></button>"
        "</form>"
    )
    features = (
        '<div class="auth-features">'
        f'<div class="auth-feature">{icon("shield-check", "", 18)}<div><strong>守卫与审批</strong>'
        "<span>核心路径、敏感读取与 git 写入均受角色与审批保护</span></div></div>"
        f'<div class="auth-feature">{icon("sparkles", "", 18)}<div>'
        "<strong>DeepSeek Harness</strong>"
        "<span>6 种模式、工具调用、MCP、团队子代理与自动化</span></div></div>"
        f'<div class="auth-feature">{icon("users", "", 18)}<div><strong>多用户隔离</strong>'
        "<span>每用户独立工作区、会话、模型密钥与用量统计</span></div></div>"
        "</div>"
    )
    html = (
        _auth_base_head(ctx, request, "登录", ["/static/css/h2a-pages.css"])
        + '<body class="auth-body">'
        + sprite(ctx)
        + '<main class="auth-shell auth-shell-login">'
        '<section class="auth-brand">'
        '<div class="auth-brand-top">'
        '<span class="brand-mark auth-mark" aria-hidden="true">H2</span>'
        '<span class="auth-brand-name">H2Agent</span>'
        '<span class="brand-sub">DeepSeek Harness</span></div>'
        "<h1>一个更像助手的<br>智能体工作台</h1>"
        "<p>登录 H2Code 账号，在隔离的工作区里与 DeepSeek Harness 协作：对话、写代码、运行工具、团队子代理与自动化。</p>"
        f"{features}</section>"
        '<section class="auth-panel"><div class="auth-card">'
        f'<button class="icon-btn auth-theme" type="button" data-app-theme '
        f'title="切换主题" aria-label="切换主题">'
        '<span class="theme-ico-sun">' + icon("sun", "", 18) + "</span>"
        '<span class="theme-ico-moon">' + icon("moon", "", 18) + "</span></button>"
        '<div class="auth-card-head"><h2>登录 H2Agent</h2>'
        "<p>账号与 sys 共用（同一主机单点登录）；登录后回到安全的目标页面。</p></div>"
        f"{hint}{form_html}"
        '<div class="auth-foot"><span>H2Agent · h2code 独立项目</span>'
        '<a href="/login">刷新</a></div></div></section>'
        "</main>"
        f'<script src="{esc(base)}/static/js/auth-guard.js"></script>'
        f'<script src="{esc(base)}/static/js/api.js"></script>'
        f'<script src="{esc(base)}/static/js/pages/login.js"></script>'
        '<script src="/static/js/h2a-app.js"></script>'
        "</body></html>"
    )
    return Response.html(html, headers={"cache-control": "no-store"})


def not_found_page(ctx: Any, request: Any) -> Response:
    """# 404 页（已登录用外壳，未登录用独立品牌页）。404 page."""
    access = ctx.module.load_module("sys/admin/access")
    frame = ctx.module.load_module("sys/admin/frame")
    state = access.page_state(ctx, request)
    path = str(getattr(request, "path", "/") or "/")
    if state.get("user") is not None:
        body = (
            '<div class="ui-error-page">'
            f'<span class="ui-error-ico">{icon("search", "", 30)}</span>'
            '<div class="ui-error-code">404 · H2-7004</div>'
            "<h2>页面不存在</h2>"
            f"<p>没有找到页面 <code>{esc(path)}</code>。请检查地址是否拼写正确，或从左侧菜单重新进入。</p>"
            '<div class="ui-error-actions">'
            + button("返回对话", icon_name="message", href="/")
            + button("我的账户", variant="secondary", icon_name="user", href="/account")
            + "</div></div>"
        )
        return page(
            ctx,
            request,
            active="",
            title="页面不存在",
            content=body,
            extra_css=["/static/css/h2a-pages.css"],
            status=404,
        )
    target = frame.login_url(ctx, request, target="/")
    html = (
        _auth_base_head(ctx, request, "页面不存在", ["/static/css/h2a-pages.css"])
        + '<body class="auth-body">'
        + sprite(ctx)
        + '<main class="auth-shell auth-shell-single"><section class="auth-panel">'
        '<div class="auth-card ui-error-page">'
        f'<span class="ui-error-ico">{icon("search", "", 30)}</span>'
        '<div class="ui-error-code">404 · H2-7004</div>'
        "<h2>页面不存在</h2>"
        f"<p>没有找到页面 <code>{esc(path)}</code>。请登录后从左侧菜单重新进入。</p>"
        '<div class="ui-error-actions">'
        + button("去登录", icon_name="login", href=target)
        + button("返回首页", variant="secondary", icon_name="home", href="/")
        + "</div></div></section></main>"
        '<script src="/static/js/auth-guard.js"></script>'
        '<script src="/static/js/h2a-app.js"></script></body></html>'
    )
    return Response.html(html, status=404, headers={"cache-control": "no-store"})
