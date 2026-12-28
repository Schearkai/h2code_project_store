"""
# h2agent 自动化 API / h2agent automation API

GET /api/automations：本人任务列表 + 调度器状态 + 表单选项；?all=1（仅 system 审计全部）与 ?runs=1
（附带最近运行）；POST action=create|update|delete|toggle|run_now|runs|report|status。写操作仅任务
owner；system 可通过 ?all=1 / all=true 只读审计全部任务、运行与报告，但不能代改/代删/代运行他人；
工作区、cron、时区、模式、安全级别、提示词长度与并发/重入错误均返回中文 H2-7xxx（冲突 409）。
GET /api/automations: own tasks + scheduler status + form options; ?all=1 (system audit only) and
?runs=1 (recent runs); POST actions create|update|delete|toggle|run_now|runs|report|status. Writes
are owner-only; system may read all tasks/runs/reports with all=1 for audit, never edit others'
tasks. Validation/busy errors map to readable H2-7xxx JSON (busy -> 409).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error


def _truthy(value: Any) -> bool:
    """# 解析布尔查询/请求字段。Parse a boolean flag."""
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/automations。Handle /api/automations."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        automation = ctx.module.load_module("h2agent/admin/automation")
        service = ctx.module.load(
            "h2agent/admin/automation", class_name="AutomationService", singleton=True
        )
        if request.method in {"GET", "HEAD"}:
            query = request.query if isinstance(request.query, dict) else {}
            all_ = _truthy(query.get("all"))
            if all_ and role != "system":
                return http_util.fail(
                    http_util.H2_FORBIDDEN, "仅 system 可查看全部自动化任务", 403
                )
            tasks = service.list_tasks(ctx, user, role, all_=all_)
            payload: dict[str, Any] = {
                "ok": True,
                "user": user,
                "role": role,
                "all": all_,
                "tasks": tasks,
                "scheduler": service.scheduler_status(ctx),
                "options": service.form_options(ctx, user, role),
            }
            if _truthy(query.get("runs")):
                task_id = str(query.get("task_id") or "").strip() or None
                raw_limit = str(query.get("limit") or "").strip()
                limit = int(raw_limit) if raw_limit.isdigit() else 30
                result = service.runs(
                    ctx, user, role, {"task_id": task_id, "all": all_, "limit": limit}
                )
                payload["runs"] = result["runs"]
                payload["runs_count"] = result["count"]
            return http_util.ok(payload)
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        action = str(body.get("action") or "")
        if action == "create":
            return http_util.ok(service.create(ctx, user, role, body))
        if action == "update":
            return http_util.ok(service.update(ctx, user, role, body))
        if action == "delete":
            return http_util.ok(service.delete(ctx, user, role, body))
        if action == "toggle":
            return http_util.ok(service.toggle(ctx, user, role, body))
        if action == "run_now":
            try:
                result = service.run_now(ctx, user, role, body)
            except automation.AutomationBusy as exc:
                return http_util.fail(
                    http_util.H2_CONFLICT, str(exc)[:300] or "任务正在运行，请稍后重试", 409
                )
            return http_util.ok(result)
        if action == "runs":
            return http_util.ok(service.runs(ctx, user, role, body))
        if action == "report":
            return http_util.ok(service.report(ctx, user, role, body))
        if action == "status":
            return http_util.ok(
                {"user": user, "role": role, "scheduler": service.scheduler_status(ctx)}
            )
        raise ValueError("unknown action")
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="automations")
