"""
# h2agent 长任务 API / h2agent long-run API

GET /api/longrun?session_id=<sid>：读取该会话长任务状态（任务/等待/检查点/goal/todo/预算/配置），
可选 ?all=1 返回全部等待（含历史）。POST /api/longrun：{action, session_id, ...} 控制动作
（wake_now/cancel_wait/signal/pause/resume/extend/approve/done/cancel/set_budget/checkpoint/
delete_checkpoint/set_objective）。认证与同源校验复用 /api/sessions；system 可读写任意会话。
自动化会话的加时由 h2longrun extend 请求自动路由到 automation extensions 协议。

GET /api/longrun?session_id=<sid>: long-run state. POST /api/longrun: control actions, same auth
and same-origin checks as /api/sessions; system may operate any session.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/longrun。Handle /api/longrun."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        longrun = ctx.module.load_module("h2agent/admin/longrun")
        service = longrun.service
        if request.method in {"GET", "HEAD"}:
            query = request.query if isinstance(request.query, dict) else {}
            sid = str(query.get("session_id") or query.get("id") or "").strip()
            if not sid:
                return http_util.ok(
                    {
                        "sessions": None,
                        "scheduler": longrun.get_scheduler(ctx).status(ctx),
                        "config": longrun.constants.cfg(),
                    }
                )
            all_waits = str(query.get("all") or "").strip().lower() in {"1", "true", "yes"}
            return http_util.ok(
                service.get_state(ctx, user, role, sid, include_all_waits=all_waits)
            )
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        return http_util.ok(service.action(ctx, user, role, body))
    except PermissionError as exc:
        return http_util.fail(http_util.H2_FORBIDDEN, str(exc), 403)
    except LookupError as exc:
        return http_util.fail(http_util.H2_NOT_FOUND, str(exc), 404)
    except ValueError as exc:
        return http_util.fail(http_util.H2_INVALID, str(exc), 400)
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API error surface
        return http_util.fail(http_util.H2_INTERNAL, "长任务请求失败：" + str(exc)[:200], 500)
