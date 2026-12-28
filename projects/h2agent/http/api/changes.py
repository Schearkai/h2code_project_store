"""
# h2agent 工作区未提交改动 API / h2agent workspace changes API

GET /api/changes?session_id=：返回本人会话所属工作区当前未提交 git 改动摘要
（已编辑文件、+增/-删行数、是否截断），供对话消息底部“已编辑 N 个文件”卡片使用；
只读、固定 git 参数、无 shell、仅本人会话、no-store。

Read-only uncommitted git change summary for the chat message footer card.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /api/changes。Handle GET /api/changes."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_user(ctx, user, role)
        sid = str((request.query or {}).get("session_id") or "")
        if not sid:
            raise ValueError("缺少 session_id")
        changes = ctx.module.load_module("h2agent/admin/changes")
        path = str((request.query or {}).get("path") or "")
        if path:
            data = changes.file_diff(ctx, user, sid, path)
        else:
            data = changes.workspace_changes(ctx, user, sid)
        data.pop("root", None)
        return http_util.ok(data)
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="changes")
