"""
# h2agent 文件管理 API / h2agent file manager API

GET /api/files?action=init|list|trash：工作区列表、目录列表、回收站列表（只读）；POST /api/files：
read/write/create/upload/download/artifact/zip/delete/clean_tmp/trash_restore/trash_delete/
trash_empty；所有操作按当前登录用户与可见工作区校验，非 system 不返回真实绝对路径；写操作要求同源。
路径安全/回收站/临时静态文件逻辑见 admin/files.py。

GET /api/files?action=init|list|trash (read-only); POST /api/files for
read/write/create/upload/download/artifact/zip/delete/clean_tmp/trash_restore/trash_delete/
trash_empty; actor + visible workspace checks; same-origin required for POST; no absolute
workspace paths for non-system.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

_POST_ACTIONS = {
    "read",
    "write",
    "create",
    "upload",
    "download",
    "artifact",
    "zip",
    "delete",
    "clean_tmp",
    "trash_restore",
    "trash_delete",
    "trash_empty",
}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/files。Handle /api/files."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_user(ctx, user, role)
        files = ctx.module.load_module("h2agent/admin/files")
        if request.method in {"GET", "HEAD"}:
            query = getattr(request, "query", None)
            query = query if isinstance(query, dict) else {}
            action = str(query.get("action") or "init")
            if action == "init":
                return http_util.ok(files.init_payload(ctx, user, role))
            if action == "list":
                return http_util.ok(
                    files.list_dir(
                        ctx,
                        user,
                        role,
                        workspace_id=query.get("workspace_id"),
                        rel=query.get("path"),
                    )
                )
            if action == "trash":
                return http_util.ok(files.trash_list(ctx, user, role))
            raise ValueError("unknown action: " + action)
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        action = str(body.get("action") or "")
        if action not in _POST_ACTIONS:
            raise ValueError("unknown action: " + action)
        ws = body.get("workspace_id")
        if action == "read":
            result = files.read_file(ctx, user, role, ws, body.get("path"))
        elif action == "write":
            result = files.write_file(ctx, user, role, ws, body.get("path"), body.get("content"))
        elif action == "create":
            result = files.create_entry(
                ctx,
                user,
                role,
                ws,
                body.get("dir"),
                body.get("name"),
                body.get("kind") or "file",
                body.get("content") or "",
            )
        elif action == "upload":
            result = files.upload_file(
                ctx,
                user,
                role,
                ws,
                body.get("dir"),
                body.get("name"),
                body.get("content_base64"),
            )
        elif action == "download":
            result = files.download_file(ctx, user, role, ws, body.get("path"))
        elif action == "artifact":
            result = files.materialize_artifact(
                ctx, user, role, body.get("path"), body.get("workspace_id") or ws
            )
        elif action == "zip":
            result = files.zip_entry(ctx, user, role, ws, body.get("path"))
        elif action == "delete":
            result = files.delete_entry(ctx, user, role, ws, body.get("path"))
        elif action == "clean_tmp":
            result = files.clean_tmp(ctx, user, role, ws)
        elif action == "trash_restore":
            result = files.trash_restore(ctx, user, role, body.get("run_id"), body.get("index"))
        elif action == "trash_delete":
            result = files.trash_delete(ctx, user, role, body.get("run_id"), body.get("index"))
        else:
            result = files.trash_empty(ctx, user, role)
        return http_util.ok(result)
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="files")
