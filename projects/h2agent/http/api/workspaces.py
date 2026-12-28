"""
# h2agent 工作区 API / h2agent workspaces API

GET /api/workspaces 列出当前用户可见工作区与默认项（含 display_path）；GET ?action=browse&path=...
按角色浏览目录。POST 支持 action=add|remove|set_default|browse|mkdir|delete_dir；目录选择器
browse 返回角色安全路径（system 真实路径 / admin 去 project/ 前缀 / user 虚拟路径）、面包屑、
可选与可删标记；mkdir/delete_dir 仅角色允许范围（admin/user 仅自有工作区；system 任意），
删除仅空目录且禁止根/自有根/受保护/已注册目录；写操作同源校验、no-store、审计。
GET /api/workspaces lists visible workspaces/default (with display_path); GET with
?action=browse&path=... browses by role. POST supports add|remove|set_default|browse|mkdir|
delete_dir; browse returns role-safe paths, breadcrumbs and selectable/deletable flags;
mkdir/delete_dir are role-scoped
(admin/user own workspace only; system anywhere) and delete only empty, non-root, non-protected,
non-registered dirs; writes are same-origin checked, no-store and audited.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error


def _query(request: Any) -> dict[str, Any]:
    """# 取查询参数（只接受 dict）。Query dict or empty."""
    query = getattr(request, "query", None)
    return query if isinstance(query, dict) else {}


def _public_ok(role: str, http_util: Any, payload: dict[str, Any]) -> Any:
    """# 非 system 响应剥离工作区真实绝对路径。Strip absolute workspace paths for non-system."""
    data = dict(payload)
    if role != "system":
        for key in ("workspaces",):
            if isinstance(data.get(key), list):
                data[key] = [
                    {**row, "path": ""} if isinstance(row, dict) and "path" in row else row
                    for row in data[key]
                ]
        for key in ("default", "workspace"):
            row = data.get(key)
            if isinstance(row, dict) and "path" in row:
                data[key] = {**row, "path": ""}
    return http_util.ok(data)


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/workspaces。Handle /api/workspaces."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        workspaces = ctx.module.load(
            "h2agent/admin/workspaces", class_name="WorkspaceService", singleton=True
        )
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_user(ctx, user, role)
        workspaces.ensure_default(ctx, user, role)
        if request.method in {"GET", "HEAD"}:
            query = _query(request)
            if str(query.get("action") or "") == "browse":
                result = workspaces.browse(ctx, user, role, path=str(query.get("path") or ""))
                return http_util.ok(result)
            rows = workspaces.list(ctx, user, role)
            default = workspaces.default(ctx, user, role)
            return _public_ok(role, http_util, {"workspaces": rows, "default": default})
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        action = str(body.get("action") or "")
        if action == "add":
            row = workspaces.add(
                ctx,
                user,
                role,
                path=str(body.get("path") or ""),
                name=str(body.get("name") or ""),
            )
            return _public_ok(role, http_util, {"workspace": row})
        if action == "remove":
            result = workspaces.remove(ctx, user, role, str(body.get("id") or ""))
            return _public_ok(role, http_util, result)
        if action == "set_default":
            row = workspaces.set_default(ctx, user, role, str(body.get("id") or ""))
            return _public_ok(role, http_util, {"workspace": row})
        if action == "browse":
            result = workspaces.browse(ctx, user, role, path=str(body.get("path") or ""))
            return http_util.ok(result)
        if action == "mkdir":
            created = workspaces.mkdir(
                ctx,
                user,
                role,
                parent=str(body.get("parent") or ""),
                name=str(body.get("name") or ""),
            )
            return http_util.ok({"dir": created})
        if action == "delete_dir":
            deleted = workspaces.delete_dir(ctx, user, role, path=str(body.get("path") or ""))
            return http_util.ok({"deleted": deleted})
        raise ValueError("unknown action")
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="workspaces")
