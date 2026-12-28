"""
# h2agent 功能插件运行时钩子：运行前召回注入文件 + 统一学习队列 + 关闭线程池 / Feature hooks

由 bridge（运行前/运行结束）与 sessions（停止/删除）以 best-effort 调用；插件未启用或出错时
绝不阻塞会话运行与删除。会话结束统一交给 admin/learning 持久队列按记忆→技能顺序处理。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


def prepare_recall(ctx: Any, user: str, session_id: str, query: str) -> str:
    """# 运行前写记忆召回文件（h2agent-learning 插件读取）。Prepare recall file before a run."""
    try:
        memory = ctx.module.load_module("h2agent/admin/memory")
        return str(memory.prepare_recall(ctx, user, session_id, query) or "")
    except Exception:  # noqa: BLE001 - recall must never block a run
        return ""


def startup(ctx: Any) -> dict[str, Any]:
    """# 项目启动时恢复持久学习队列。Resume the durable learning queue."""
    try:
        return ctx.module.load_module("h2agent/admin/learning").start(ctx)
    except Exception as exc:  # noqa: BLE001 - startup must not block the UI
        return {"running": False, "started": False, "error": type(exc).__name__}


def on_session_end(
    ctx: Any,
    user: str,
    session_id: str,
    *,
    reason: str = "run_end",
    automation: bool = False,
    automation_failed: bool = False,
) -> dict[str, Any]:
    """# 会话结束钩子：交给统一持久学习队列，按记忆→技能顺序后台处理。Session-end hook.

    自动化运行会把 automation/automation_failed 传给学习队列：正常自动化运行不写长期记忆，
    只有遇到坑/失败时才提炼避坑经验。
    """
    try:
        return {
            "learning": ctx.module.load_module("h2agent/admin/learning").on_session_end(
                ctx,
                user,
                session_id,
                reason=reason,
                automation=automation,
                automation_failed=automation_failed,
            )
        }
    except Exception as exc:  # noqa: BLE001 - hooks must never break sessions
        return {"learning": {"accepted": False, "reason": type(exc).__name__}}


def shutdown(ctx: Any) -> None:
    """# 项目停止时关闭统一学习队列和旧后台线程池。Shutdown learning backends."""
    try:
        ctx.module.load_module("h2agent/admin/learning").shutdown()
    except Exception:  # noqa: BLE001 - shutdown best effort
        pass
    for ref in ("h2agent/admin/memory", "h2agent/admin/skills_learn"):
        try:
            ctx.module.load_module(ref).shutdown()
        except Exception:  # noqa: BLE001 - shutdown best effort
            pass
