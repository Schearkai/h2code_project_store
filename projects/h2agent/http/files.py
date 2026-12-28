"""
# h2agent 文件管理页路由 / h2agent file manager page route

GET /files 路由适配器：保留 PAGE 元数据、handler 方法校验、登录守卫与工作区数据装载；通过
ctx.module.load_module("h2agent/admin/web/files") 调用页面渲染实现并传入 ui、角色、工作区列表与默认
工作区 ID。文件/回收站布局与页面资源清单（h2a-codemirror、h2a-files.css/js、h2a-editor.js）位于
admin/web/files.py。

Route adapter for GET /files: keeps PAGE metadata, the handler method check, the auth guard and
workspace loading; loads the renderer via ctx.module.load_module("h2agent/admin/web/files") and
passes ui, role, workspaces and default workspace id. Files/trash layout and page assets
(h2a-codemirror, h2a-files.css/js, h2a-editor.js) live in admin/web/files.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {
    "name": "文件管理",
    "icon": "files",
    "order": 8,
    "roles": ["system", "admin", "developer", "user"],
}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /files。Handle GET /files."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    actor, redirect = ui.guard(ctx, request)
    if redirect is not None:
        return redirect
    user = str(actor[0] if actor else "")
    profile = actor[1] if actor else {}
    role = str(profile.get("role") or "user")
    workspaces: list[dict[str, Any]] = []
    default_id = ""
    try:
        service = ctx.module.load(
            "h2agent/admin/workspaces", class_name="WorkspaceService", singleton=True
        )
        service.ensure_default(ctx, user, role)
        rows = service.list(ctx, user, role)
        default = service.default(ctx, user, role)
        default_id = str(default.get("id") or "")
        workspaces = [
            {
                "id": row.get("id"),
                "name": row.get("name"),
                "display_path": row.get("display_path"),
                "default": row.get("default"),
            }
            for row in rows
        ]
    except Exception:  # noqa: BLE001 - page still loads with JS init
        workspaces = []
    web = ctx.module.load_module("h2agent/admin/web/files")
    return web.render(ctx, request, ui, role, workspaces, default_id)
