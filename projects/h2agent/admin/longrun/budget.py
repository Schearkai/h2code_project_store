"""
# h2agent 长任务预算 / h2agent long-run budget

通用长任务时间/token 预算：自动加时（有活跃工作）、到上限/无活跃工作转 needs_approval、agent/CLI
自助 extend（自动化运行中路由到既有 automation extensions 协议）、token 上限与人工批准后的顺延。
实际状态更新复用 service._apply_extend，保证 API/调度/CLI 同一语义。

Long-run time/token budget helpers: auto-extension while active, approval on cap, agent/CLI extend
(automation runs route to the existing extensions protocol), token cap, and human approval resets.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import time
import urllib.request
from typing import Any

from . import constants as C
from . import service as SVC
from . import store as S


def _store(ctx: Any) -> Any:
    """# 主存储模块。Main store module."""
    return ctx.module.load_module("h2agent/admin/store")


def _bridge_running(ctx: Any, session_id: str) -> bool:
    """# 会话是否正在运行。Whether the session is running."""
    try:
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        return bool(bridge.is_running(str(session_id)))
    except Exception:  # noqa: BLE001 - bridge optional in unit tests
        return False


def _notify(ctx: Any, task: dict[str, Any] | None, title: str, detail: str, now: float) -> None:
    """# 写应用内通知事件并可选 POST webhook。Emit notify event and optional webhook."""
    session_id = str((task or {}).get("session_id") or "")
    hook = str((task or {}).get("hook_token") or "")
    SVC._event(
        ctx,
        session_id,
        "longrun.notify",
        {"title": title, "detail": detail, "hookToken": hook, "at": now},
    )
    url = str(C.cfg().get("notify_webhook") or "").strip()
    if not url:
        return
    try:
        payload = json.dumps(
            {
                "session_id": session_id,
                "title": title,
                "detail": detail,
                "hook_token": hook,
                "at": now or time.time(),
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url, data=payload, method="POST", headers={"Content-Type": "application/json"}
        )
        urllib.request.urlopen(req, timeout=2.5).read(2048)
    except Exception:  # noqa: BLE001 - notification must not break budget checks
        pass


def _open_jobs(ctx: Any, session_id: str) -> list[str]:
    """# 未结算后台 job id。Open background job ids."""
    try:
        rows = _store(ctx).query(
            ctx,
            "SELECT type,data FROM session_events WHERE session_id = ? AND type IN "
            "('job.registered','job.settled') ORDER BY seq ASC",
            (str(session_id),),
        )
    except Exception:  # noqa: BLE001
        return []
    open_ids: set[str] = set()
    for item in rows:
        data = item.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                continue
        if not isinstance(data, dict):
            continue
        jid = str(data.get("jobId") or data.get("id") or "")
        if not jid:
            continue
        if item.get("type") == "job.registered":
            open_ids.add(jid)
        else:
            open_ids.discard(jid)
    return sorted(open_ids)


def _has_active_work(ctx: Any, root_id: str, task: dict[str, Any]) -> bool:
    """# 是否存在活跃工作（运行/等待/未结算 job）。Whether active work remains."""
    if _bridge_running(ctx, root_id):
        return True
    if S.waits_list(ctx, root_id, active=True):
        return True
    if _open_jobs(ctx, root_id):
        return True
    return False


def tokens_used(ctx: Any, session_id: str, since: float) -> int:
    """# 任务开始后 token 用量。Tokens used since task start."""
    return SVC._tokens_used(ctx, str(session_id), float(since or 0.0))


def apply_extend(
    ctx: Any,
    session_id: str,
    seconds: float,
    *,
    source: str = "agent",
    reason: str = "",
    approve: bool = False,
    human_cap_override: bool = False,
) -> dict[str, Any]:
    """# 追加/批准时间预算（统一入口）。Extend or approve time budget."""
    return SVC._apply_extend(
        ctx,
        str(session_id),
        float(seconds or 0.0),
        source=source,
        reason=reason,
        approve=approve,
        human_cap_override=human_cap_override,
    )


def check_deadline(ctx: Any, task: dict[str, Any], now: float) -> dict[str, Any]:
    """# 检查任务到期：自动加时/needs_approval/token 上限。Check a task budget."""
    if not isinstance(task, dict):
        return {"changed": False}
    root_id = str(task.get("session_id") or "")
    if not root_id:
        return {"changed": False}
    status = str(task.get("status") or "")
    if status in {C.PAUSED, C.NEEDS_APPROVAL, C.STALLED, C.COMPLETED, C.CANCELLED}:
        return {"changed": False}
    now = float(now)
    if not bool(task.get("budget_enabled")) and not int(task.get("token_limit") or 0):
        return {"changed": False}
    token_limit = int(task.get("token_limit") or 0)
    if token_limit > 0:
        used = tokens_used(ctx, root_id, float(task.get("started_at") or 0.0))
        if used >= token_limit:
            S.task_update(
                ctx,
                root_id,
                status=C.NEEDS_APPROVAL,
                tokens_used=used,
                approval_reason="token 预算已达上限（%d/%d）" % (used, token_limit),
            )
            SVC._event(
                ctx,
                root_id,
                C.EV_NEEDS_APPROVAL,
                {
                    "reason": "token_limit",
                    "tokens_used": used,
                    "token_limit": token_limit,
                    "message": "token 预算已达上限",
                },
            )
            _notify(ctx, task, "长任务 token 预算达上限", "需要人工批准后继续", now)
            SVC._audit(
                ctx,
                str(task.get("owner") or ""),
                str(task.get("role") or ""),
                "longrun.needs_approval",
                root_id,
                reason="token_limit",
            )
            return {"changed": True, "action": "needs_approval", "reason": "token_limit"}
    deadline = float(task.get("deadline_at") or 0.0)
    if deadline <= 0 or now < deadline:
        return {"changed": False}
    active = _has_active_work(ctx, root_id, task)
    cap = float(task.get("max_extend_seconds") or 0.0)
    extended = float(task.get("extended_seconds") or 0.0)
    remaining = max(0.0, cap - extended) if cap > 0 else float("inf")
    extend_seconds = float(task.get("extend_seconds") or C.DEFAULT_EXTEND_SECONDS)
    if active and remaining > 0:
        inc = min(extend_seconds, remaining)
        res = SVC._apply_extend(
            ctx,
            root_id,
            inc,
            source="auto",
            reason="到点仍有活跃工作，自动加时",
        )
        return {
            "changed": True,
            "action": "auto_extend",
            "granted": res.get("granted_seconds", 0.0),
        }
    why = "总加时已达上限" if active else "到点无活跃工作"
    S.task_update(
        ctx,
        root_id,
        status=C.NEEDS_APPROVAL,
        approval_reason="时间预算到期（" + why + "）",
    )
    SVC._event(
        ctx,
        root_id,
        C.EV_NEEDS_APPROVAL,
        {
            "reason": "deadline",
            "message": why,
            "deadline_at": deadline,
            "extended_seconds": extended,
            "max_extend_seconds": cap,
        },
    )
    _notify(ctx, task, "长任务时间预算到期", why, now)
    SVC._audit(
        ctx,
        str(task.get("owner") or ""),
        str(task.get("role") or ""),
        "longrun.needs_approval",
        root_id,
        reason="deadline",
    )
    return {"changed": True, "action": "needs_approval", "reason": why}


def check_token_limit(ctx: Any, task: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    """# 单独检查 token 上限（兼容入口）。Check token limit only."""
    limit = int((task or {}).get("token_limit") or 0)
    if limit <= 0:
        return {"changed": False}
    used = tokens_used(ctx, str(task.get("session_id") or ""), float(task.get("started_at") or 0.0))
    return {"changed": used >= limit, "tokens_used": used, "token_limit": limit}


def handle_extend_request(ctx: Any, row: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """# 处理 agent/CLI 加时请求（通用预算；自动化路由在 scheduler._extend 处理）。"""
    root_id = str(row.get("id") or "")
    task = S.task_get(ctx, root_id)
    if task is None:
        raise LookupError("长任务不存在")
    seconds = float((payload or {}).get("seconds") or C.DEFAULT_EXTEND_SECONDS)
    reason = str((payload or {}).get("reason") or "agent 自助加时")[: C.MAX_REASON]
    if seconds <= 0:
        raise ValueError("seconds 必须大于 0")
    if not bool(task.get("budget_enabled")) and float(task.get("deadline_at") or 0.0) <= 0:
        SVC._event(
            ctx,
            root_id,
            C.EV_EXTEND,
            {
                "source": "agent",
                "granted_seconds": 0.0,
                "requested_seconds": seconds,
                "reason": reason,
                "unlimited": True,
                "message": "未启用时间预算（默认不限）",
            },
        )
        return {"ok": True, "granted_seconds": 0.0, "unlimited": True}
    res = apply_extend(ctx, root_id, seconds, source="agent", reason=reason)
    if not res.get("ok"):
        # 到上限时记录申请被拒/待人工批准；不自动越过上限。
        SVC._event(
            ctx,
            root_id,
            C.EV_EXTEND,
            {
                "source": "agent",
                "granted_seconds": 0.0,
                "requested_seconds": seconds,
                "reason": reason,
                "capped": True,
                "rejected": True,
                "message": str(res.get("message") or "加时已达上限"),
            },
        )
        if task.get("status") not in {C.NEEDS_APPROVAL, C.PAUSED, C.STALLED}:
            S.task_update(
                ctx,
                root_id,
                status=C.NEEDS_APPROVAL,
                approval_reason="agent 申请加时已达上限，需要人工批准",
            )
            SVC._event(
                ctx,
                root_id,
                C.EV_NEEDS_APPROVAL,
                {
                    "reason": "agent_extend_cap",
                    "message": "agent 申请加时已达总上限",
                },
            )
    return res
