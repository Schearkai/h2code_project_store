"""
# h2agent 技能学习 API / h2agent skill-learning API

GET /api/skill_learning?action=list：当前用户自动技能（active/draft/archived）、激活度、阈值与最近会话。
POST /api/skill_learning：extract（从会话提炼草稿）、activate（启用）、archive（停用/归档）、restore
（归档→草稿）、delete（永久删除）、prune（立即执行 30/90 天清理）、set_policy（管理员设置高风险自动放行）。
写操作同源校验、按用户隔离、no-store；
插件未启用返回 403。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

_POST_ACTIONS = {
    "extract",
    "activate",
    "archive",
    "restore",
    "delete",
    "prune",
    "set_policy",
}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/skill_learning。Handle /api/skill_learning."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    action = "skill_learning"
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_user(ctx, user, role)
        skills = ctx.module.load_module("h2agent/admin/skills_learn")
        if not skills.feature_enabled(ctx, user):
            raise PermissionError("技能学习插件未启用，请先在插件页「插件」tab中开启")
        if request.method in {"GET", "HEAD"}:
            data = skills.list_skills(ctx, user)
            data["sessions"] = skills.recent_sessions(ctx, user, limit=10)
            data["enabled"] = True
            if role != "system":
                data.pop("paths", None)
            return http_util.ok(data)
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        action = str(body.get("action") or "")
        if action not in _POST_ACTIONS:
            raise ValueError("unknown action: " + action)
        if action == "set_policy":
            if role not in {"system", "admin"}:
                raise PermissionError("仅管理员可设置高风险自动放行")
            return http_util.ok(
                skills.set_auto_high_risk(
                    ctx,
                    user,
                    bool(body.get("auto_enable_high_risk")),
                )
            )
        if action == "extract":
            return http_util.ok(
                skills.extract_session(
                    ctx, user, str(body.get("session_id") or ""), source="manual"
                )
            )
        if action == "activate":
            return http_util.ok(skills.activate(ctx, user, str(body.get("name") or "")))
        if action == "archive":
            return http_util.ok(skills.archive(ctx, user, str(body.get("name") or "")))
        if action == "restore":
            return http_util.ok(skills.restore(ctx, user, str(body.get("name") or "")))
        if action == "delete":
            return http_util.ok(skills.delete_skill(ctx, user, str(body.get("name") or "")))
        if action == "prune":
            return http_util.ok(skills.prune(ctx, user))
        raise ValueError("unknown action: " + action)
    except H2Error:
        raise
    except PermissionError as exc:
        return http_util.fail(http_util.H2_FORBIDDEN, str(exc), 403)
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action=action)
