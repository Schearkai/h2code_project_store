"""
# h2agent 终端 API / h2agent terminal API

POST /api/terminal：在当前用户的会话工作区执行单条非交互式 shell 命令（仅 system 用户且
会话为 danger-full-access），请求体 {session_id, command, timeout?}；在后台线程运行，返回
output/exit_code/timed_out/duration_ms/truncated/timeout_seconds。权限/归属/工作区不满足时返回
403/404/400。

POST /api/terminal: run one non-interactive shell command in the current user's session workspace
(system users with danger-full-access only); body {session_id, command, timeout?}; runs in a worker
thread and returns output/exit_code/timed_out/duration_ms/truncated/timeout_seconds.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import asyncio
from typing import Any

from h2code.error import H2Error


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/terminal。Handle /api/terminal."""
    if request.method != "POST":
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_user(ctx, user, role)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        term = ctx.module.load_module("h2agent/admin/terminal")
        result = await asyncio.to_thread(
            term.run,
            ctx,
            user,
            role,
            body.get("session_id"),
            body.get("command"),
            body.get("timeout"),
        )
        return http_util.ok(result)
    except H2Error:
        raise
    except PermissionError as exc:
        return http_util.fail(
            http_util.H2_FORBIDDEN, str(exc)[:300] or "没有权限执行该操作", 403
        )
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="terminal")
