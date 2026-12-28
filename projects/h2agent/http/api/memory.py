"""
# h2agent 记忆 API / h2agent memory API

GET /api/memory?action=status：插件状态、embedding 本地模型状态、记忆列表与最近会话（仅当前用户）。
POST /api/memory：extract（整理指定会话）、add（手动添加）、delete、clear、ingest、delete_document、export、
restore（打包/恢复记忆）；写操作同源校验、按用户隔离、
no-store；插件未启用返回 403。数据位于 .h2/users/<user>/h2agent/memory/，不跨用户。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import asyncio
from typing import Any

from h2code.error import H2Error

_POST_ACTIONS = {
    "extract",
    "add",
    "delete",
    "clear",
    "ingest",
    "delete_document",
    "export",
    "restore",
}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/memory。Handle /api/memory."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    action = "memory"
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_user(ctx, user, role)
        memory = ctx.module.load_module("h2agent/admin/memory")
        if not memory.feature_enabled(ctx, user):
            raise PermissionError("记忆插件未启用，请先在插件页「插件」tab中开启")
        if request.method in {"GET", "HEAD"}:
            query = getattr(request, "query", None)
            query = query if isinstance(query, dict) else {}
            data = memory.list_memories(ctx, user, kind=str(query.get("kind") or ""))
            status = memory.status(ctx, user)
            if role != "system":
                status.pop("paths", None)
                emb = status.get("embedding")
                if isinstance(emb, dict):
                    emb.pop("path", None)
            return http_util.ok(
                {
                    "status": status,
                    "items": data.get("items") or [],
                    "counts": data.get("counts") or {},
                    "latest_summary": data.get("latest_summary"),
                    "sessions": memory.recent_sessions(ctx, user, limit=10),
                    "documents": memory.list_documents(ctx, user).get("documents") or [],
                }
            )
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        action = str(body.get("action") or "")
        if action not in _POST_ACTIONS:
            raise ValueError("unknown action: " + action)
        if action == "extract":
            session_id = str(body.get("session_id") or "")
            return http_util.ok(memory.extract_session(ctx, user, session_id, source="manual"))
        if action == "add":
            return http_util.ok(
                memory.add_memory(
                    ctx,
                    user,
                    str(body.get("text") or ""),
                    kind=str(body.get("kind") or "fact"),
                )
            )
        if action == "ingest":
            raw_paths = body.get("paths") if isinstance(body.get("paths"), list) else []
            if body.get("path") is not None:
                raw_paths = [body.get("path")]
            paths = [str(item) for item in raw_paths if str(item or "").strip()]
            if not paths:
                raise ValueError("path/paths 不能为空")
            return http_util.ok(
                await asyncio.to_thread(memory.ingest_documents, ctx, user, role, paths)
            )
        if action == "delete_document":
            return http_util.ok(memory.delete_document(ctx, user, body.get("id")))
        if action == "export":
            return http_util.ok(await asyncio.to_thread(memory.export_bundle, ctx, user))
        if action == "restore":
            return http_util.ok(
                await asyncio.to_thread(memory.restore_bundle, ctx, user, body.get("data_base64"))
            )
        if action == "delete":
            return http_util.ok(memory.delete_memory(ctx, user, body.get("id")))
        if action == "clear":
            return http_util.ok(memory.clear_all(ctx, user))
        raise ValueError("unknown action: " + action)
    except H2Error:
        raise
    except PermissionError as exc:
        return http_util.fail(http_util.H2_FORBIDDEN, str(exc), 403)
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action=action)
