"""
# h2agent 项目控制 API / h2agent project control API

GET /api/projects：读取 runtime/项目运行态；POST /api/projects：action=reload|start|stop 经 runtime 内部控制
通道控制项目（不执行 shell/init.py），仅 system（admin 已无项目开发/控制权限）。重启 h2agent 自身采用异步请求，先返回再触发重启。
GET /api/projects: runtime + project status; POST: internal lifecycle control (no shell),
system only.
Reloading h2agent itself is scheduled asynchronously so the HTTP response survives the restart.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

_ROLES = {"system"}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/projects。Handle /api/projects."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        if role not in _ROLES:
            return http_util.fail(
                http_util.H2_FORBIDDEN,
                "仅 system 可查看或控制项目运行态；admin/developer/user 仅能使用自己的 workspace",
                403,
            )
        pc = ctx.module.load_module("h2agent/admin/project_control")
        store = ctx.module.load_module("h2agent/admin/store")
        if request.method in {"GET", "HEAD"}:
            what = str((request.query or {}).get("project") or "").strip()
            return http_util.ok(pc.status(ctx, what or None))
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        action = pc.validate_action(body.get("action"))
        if action == "status":
            project = str(body.get("project") or "").strip()
            return http_util.ok(pc.status(ctx, project or None))
        project = str(body.get("project") or "").strip()
        if not project:
            raise ValueError("project 必填")
        if project in {"*", "all"}:
            raise ValueError("API 不支持 all；请逐个项目重启")
        # 重启自身：先返回，再让 runtime 处理 control 请求。
        if project == "h2agent":
            if action != "reload":
                raise ValueError("h2agent 仅支持重启（reload）；停止/启动请用运维命令")
            result = pc.schedule_self_reload(ctx, "h2agent")
            store.audit(
                ctx,
                user,
                role,
                "project.control",
                "h2agent",
                control_action=action,
                scheduled=True,
                request_id=result.get("request_id"),
            )
            return http_util.ok(
                {
                    "scheduled": True,
                    "result": result,
                    "message": "已请求重启 h2agent，页面将在数秒后重新连接",
                }
            )
        result = pc.control(ctx, action, project)
        store.audit(
            ctx,
            user,
            role,
            "project.control",
            project,
            control_action=action,
            ok=bool(result.get("ok")),
            state=result.get("state"),
            pid_before=result.get("pid_before"),
            pid_after=result.get("pid_after"),
        )
        return http_util.ok({"result": result})
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="projects")
