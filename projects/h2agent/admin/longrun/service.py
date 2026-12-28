"""
# h2agent 长任务服务 / h2agent long-run service

面向前端/HTTP/内部调用的长任务状态与控制：任务、等待、检查点、goal/todo、预算与人工批准、
暂停/恢复/取消/完成。只做校验与状态变更，等待条件评估与自动调度在 waits/scheduler/budget 中。

State and control surface for long-run tasks: task/waits/checkpoints/goal/todo, budget and
human approval, pause/resume/cancel/done. Condition evaluation and auto scheduling live in
sibling modules.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
from typing import Any

from . import constants as C
from . import store as S


def _store(ctx: Any) -> Any:
    """# 主存储模块。Main store module."""
    return ctx.module.load_module("h2agent/admin/store")


def _budget_mod(ctx: Any) -> Any | None:
    """# 可选加载预算模块。Load budget module if available."""
    try:
        pkg = ctx.module.load_module("h2agent/admin/longrun")
        return getattr(pkg, "budget", None)
    except Exception:  # noqa: BLE001 - fallback keeps service usable
        return None


def _waits_mod(ctx: Any) -> Any | None:
    """# 可选加载等待条件模块。Load waits module if available."""
    try:
        pkg = ctx.module.load_module("h2agent/admin/longrun")
        return getattr(pkg, "waits", None)
    except Exception:  # noqa: BLE001 - fallback summary
        return None


def _audit(ctx: Any, user: str, role: str, action: str, session_id: str, **extra: Any) -> None:
    """# 写审计（best-effort）。Audit best effort."""
    try:
        _store(ctx).audit(ctx, user, role, action, session_id, **extra)
    except Exception:  # noqa: BLE001 - audit must not break long-run control
        pass


def _event(ctx: Any, session_id: str, kind: str, data: dict[str, Any]) -> None:
    """# 追加会话事件（会话不存在时丢弃）。Append session event best effort."""
    try:
        _store(ctx).append_event(ctx, session_id, kind, data)
    except Exception:  # noqa: BLE001 - events are best effort
        pass


def _session_row(ctx: Any, user: str, role: str, session_id: str) -> dict[str, Any]:
    """# 校验会话存在与权限。Validate session ownership."""
    row = _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (str(session_id),))
    if row is None:
        raise LookupError("会话不存在或无权访问")
    if str(row["owner"]) != user and role != "system":
        raise PermissionError("无权访问该会话的长任务")
    return row


def _role_for(ctx: Any, user: str) -> str:
    """# 查询用户角色。Resolve user role."""
    try:
        access = ctx.module.load_module("h2agent/admin/api_access")
        return str(access.role_for(ctx, user) or "user")
    except Exception:  # noqa: BLE001 - fallback role
        return "user"


def _goal_todo(
    ctx: Any, session_id: str
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], str]:
    """# 提取 goal/todo 摘要（优先 waits 模块）。Extract goal/todo summary."""
    try:
        rows = _store(ctx).query(
            ctx,
            "SELECT seq,type,data,time FROM session_events WHERE session_id = ? "
            "AND (type LIKE 'goal.%' OR type = 'todo.write') ORDER BY seq DESC LIMIT 200",
            (session_id,),
        )
        events = list(reversed(rows))
    except Exception:  # noqa: BLE001 - summary is best effort
        events = []
    mod = _waits_mod(ctx)
    if mod is not None and hasattr(mod, "summarize_goal_todo"):
        try:
            summary = mod.summarize_goal_todo(events) or {}
            return (
                summary.get("goal"),
                list(summary.get("todo") or []),
                str(summary.get("revision") or ""),
            )
        except Exception:  # noqa: BLE001 - fallback parser
            pass
    goal = None
    todo: list[dict[str, Any]] = []
    revision = ""
    for ev in events:
        data = ev.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = {}
        if not isinstance(data, dict):
            continue
        kind = str(ev.get("type") or "")
        if kind == "todo.write" and isinstance(data.get("todos"), list):
            todo = [item for item in data["todos"] if isinstance(item, dict)]
            revision = f"todo:{len(todo)}"
        elif kind.startswith("goal."):
            raw = data.get("goal") if isinstance(data.get("goal"), dict) else data
            if isinstance(raw, dict) and raw.get("objective"):
                goal = raw
                revision = "goal:" + str(raw.get("id") or "") + ":" + str(raw.get("revision") or "")
    return goal, todo, revision


def _tokens_used(ctx: Any, session_id: str, since: float) -> int:
    """# 任务开始后的 token 用量。Tokens used since task start."""
    try:
        rows = _store(ctx).query(
            ctx,
            "SELECT type,data FROM session_events WHERE session_id = ? AND time >= ? "
            "AND type IN ('assistant.usage','subagent.usage') ORDER BY seq ASC",
            (str(session_id), float(since or 0.0)),
        )
    except Exception:  # noqa: BLE001 - token accounting best effort
        return 0
    total = 0
    for row in rows:
        data = row.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = {}
        if not isinstance(data, dict):
            continue
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else data
        if not isinstance(usage, dict):
            continue
        raw_total = usage.get("totalTokens")
        if raw_total is None:
            raw_total = usage.get("total_tokens")
        if raw_total is not None:
            try:
                total += max(0, int(raw_total))
                continue
            except TypeError, ValueError:
                pass
        total += sum(
            max(0, int(usage.get(key) or 0))
            for key in ("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens")
        )
    return total


def _task_public(ctx: Any, task: dict[str, Any]) -> dict[str, Any]:
    """# 任务公开结构（含预算剩余/用量）。Public task shape with computed budget."""
    out = dict(task)
    out["metadata"] = task.get("metadata") or {}
    out["budget_enabled"] = bool(task.get("budget_enabled"))
    now = S.now()
    deadline = float(task.get("deadline_at") or 0.0)
    out["remaining_seconds"] = max(0.0, deadline - now) if deadline > 0 else 0.0
    out["tokens_used"] = _tokens_used(
        ctx, str(task.get("session_id") or ""), float(task.get("started_at") or 0.0)
    )
    token_limit = int(task.get("token_limit") or 0)
    out["token_remaining"] = max(0, token_limit - out["tokens_used"]) if token_limit > 0 else 0
    out["live"] = str(task.get("status") or "") in C.LIVE_STATUSES
    return out


def _wait_public(wait: dict[str, Any]) -> dict[str, Any]:
    """# 等待公开结构。Public wait shape."""
    out = dict(wait)
    spec = wait.get("spec") or {}
    result = wait.get("result") or {}
    out["spec"] = spec
    out["result"] = result
    out["human"] = str(wait.get("kind") or "") == C.KIND_CONFIRM
    out["active"] = str(wait.get("status") or "") == C.WAIT_WAITING
    if str(wait.get("kind") or "") == C.KIND_EVENT and spec.get("key"):
        out["signal_key"] = str(spec["key"])
    if str(wait.get("kind") or "") == C.KIND_CONFIRM:
        out["signal_key"] = str(spec.get("key") or ("confirm:" + str(wait.get("id") or "")))
    return out


def _ensure_task(ctx: Any, row: dict[str, Any], objective: str = "") -> dict[str, Any]:
    """# 确保任务存在。Ensure task exists."""
    mode = "normal"
    try:
        auto = _store(ctx).query_one(
            ctx,
            "SELECT id FROM automation_runs WHERE session_id = ? AND status = 'running' "
            "ORDER BY started_at DESC LIMIT 1",
            (str(row["id"]),),
        )
        if auto is not None:
            mode = "automation"
    except Exception:  # noqa: BLE001 - mode detection best effort
        pass
    task = S.task_ensure(
        ctx,
        str(row["id"]),
        owner=str(row.get("owner") or ""),
        role=_role_for(ctx, str(row.get("owner") or "")),
        mode=mode,
        objective=objective,
    )
    if not task.get("started_at"):
        task = S.task_update(ctx, str(row["id"]), started_at=S.now()) or task
    return task


def get_state(
    ctx: Any, user: str, role: str, session_id: str, *, include_all_waits: bool = False
) -> dict[str, Any]:
    """# 读取某会话的长任务状态。Read long-run state for a session."""
    row = _session_row(ctx, user, role, session_id)
    task = S.task_get(ctx, str(session_id))
    waits = S.waits_list(ctx, str(session_id))
    if not include_all_waits:
        active = [w for w in waits if str(w.get("status")) == C.WAIT_WAITING]
        recent = [w for w in waits if str(w.get("status")) != C.WAIT_WAITING][-12:]
        waits = active + recent
    checkpoints = S.checkpoints_list(ctx, str(session_id), limit=30)
    goal, todo, revision = _goal_todo(ctx, str(session_id))
    running = False
    try:
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        running = bool(bridge.is_running(str(session_id)))
    except Exception:  # noqa: BLE001 - bridge may be unavailable in unit tests
        running = False
    automation_running = False
    try:
        auto = _store(ctx).query_one(
            ctx,
            "SELECT id FROM automation_runs WHERE session_id = ? AND status = 'running' "
            "ORDER BY started_at DESC LIMIT 1",
            (str(session_id),),
        )
        automation_running = auto is not None
    except Exception:  # noqa: BLE001 - optional
        pass
    cfg = C.cfg()
    config = {
        "max_wait_seconds": cfg["max_wait_seconds"],
        "extend_seconds": cfg["extend_seconds"],
        "max_extend_seconds": cfg["max_extend_seconds"],
        "budget_seconds": cfg["budget_seconds"],
        "token_limit": cfg["token_limit"],
        "max_wakes": cfg["max_wakes"],
        "no_progress_limit": cfg["no_progress_limit"],
        "watchdog_max": cfg["watchdog_max"],
        "max_checkpoints": cfg["max_checkpoints"],
        "tick_seconds": cfg["tick_seconds"],
    }
    return {
        "ok": True,
        "session_id": str(session_id),
        "user": str(row["owner"]),
        "role": role,
        "server_now": S.now(),
        "task": _task_public(ctx, task) if task else None,
        "waits": [_wait_public(w) for w in waits],
        "checkpoints": checkpoints,
        "goal": goal,
        "todo": todo,
        "revision": revision,
        "running": running,
        "automation_running": automation_running,
        "config": config,
        "hook": {
            "endpoint": "/api/longrun",
            "action": "signal",
            "note": "外部事件请用 CLI h2longrun signal --key K，或带登录态 POST action=signal",
        },
    }


def _cancel_waits(
    ctx: Any,
    session_id: str,
    *,
    wait_id: str = "",
    status: str = C.WAIT_CANCELLED,
    reason: str = "",
    emit: bool = True,
) -> list[dict[str, Any]]:
    """# 取消指定/全部活跃等待并写事件。Cancel waits and emit events."""
    rows = S.waits_list(ctx, session_id, active=True)
    changed: list[dict[str, Any]] = []
    for row in rows:
        if wait_id and str(row.get("id")) != wait_id:
            continue
        got = S.wait_update(
            ctx, str(row["id"]), status=status, woken_at=S.now(), error=reason[:1000]
        )
        if got:
            changed.append(got)
            if emit:
                _event(
                    ctx,
                    session_id,
                    C.EV_WAIT_CANCELLED,
                    {
                        "waitId": str(row["id"]),
                        "kind": str(row.get("kind") or ""),
                        "reason": reason or "cancelled",
                        "agentId": str(row.get("agent_id") or ""),
                    },
                )
    return changed


def _sync_status_after_waits(
    ctx: Any, session_id: str, *, task: dict[str, Any] | None = None
) -> None:
    """# 按活跃等待同步 waiting/active 状态（不覆盖 paused/needs_approval/stalled）。"""
    task = task or S.task_get(ctx, session_id)
    if not task:
        return
    status = str(task.get("status") or "")
    if status in {C.PAUSED, C.NEEDS_APPROVAL, C.STALLED, C.COMPLETED, C.CANCELLED}:
        return
    active = S.waits_list(ctx, session_id, active=True)
    target = C.WAITING if active else C.ACTIVE
    if status != target:
        S.task_update(ctx, session_id, status=target)


def _apply_extend(
    ctx: Any,
    session_id: str,
    seconds: float,
    *,
    source: str,
    reason: str = "",
    approve: bool = False,
    human_cap_override: bool = False,
) -> dict[str, Any]:
    """# 追加/批准时间预算（通用 longrun）。Extend or approve long-run time budget."""
    task = S.task_get(ctx, session_id)
    if task is None:
        raise LookupError("长任务不存在")
    req = max(0.0, min(float(seconds or 0.0), C.DEFAULT_MAX_WAIT_SECONDS))
    cap = float(task.get("max_extend_seconds") or 0.0)
    extended = float(task.get("extended_seconds") or 0.0)
    capped = False
    if cap > 0 and not human_cap_override:
        remaining = max(0.0, cap - extended)
        grant = min(req, remaining)
        capped = grant + 1e-9 < req
    else:
        grant = req
    fields: dict[str, Any] = {"updated_at": S.now()}
    event: dict[str, Any] = {
        "requested_seconds": req,
        "granted_seconds": grant,
        "source": source,
        "reason": str(reason or "")[: C.MAX_REASON],
        "capped": capped,
    }
    if grant > 0:
        deadline = float(task.get("deadline_at") or 0.0)
        base = float(task.get("base_seconds") or 0.0)
        if approve or human_cap_override:
            # 人工批准从当前时刻起算，避免旧 deadline 已过期导致批准后立刻再次到期。
            fields["deadline_at"] = S.now() + grant
        else:
            if deadline <= 0 and (base > 0 or bool(task.get("budget_enabled"))):
                deadline = S.now()
            fields["deadline_at"] = (deadline + grant) if deadline > 0 else 0.0
        fields["extended_seconds"] = extended + grant
        if cap > 0 and fields["extended_seconds"] > cap:
            fields["max_extend_seconds"] = fields["extended_seconds"]
        event["deadline_at"] = fields["deadline_at"]
        event["extended_seconds"] = fields["extended_seconds"]
    if approve or human_cap_override:
        status = C.WAITING if S.waits_list(ctx, session_id, active=True) else C.ACTIVE
        fields.update(status=status, approval_reason="", no_progress=0)
        if approve:
            # 人工批准开启新的唤醒额度周期，避免 max_wakes/stalled 立即再次拦截。
            fields["wake_count"] = 0
    if grant <= 0 and not approve:
        event["message"] = "预算已达上限或无需加时"
        _event(ctx, session_id, C.EV_EXTEND, event)
        if bool(task.get("budget_enabled")) and not capped:
            pass
        return {
            "ok": False,
            "granted_seconds": 0.0,
            "capped": capped,
            "task": task,
            "message": "已达总加时上限" if capped else "无需加时（未启用时间预算）",
        }
    updated = S.task_update(ctx, session_id, **fields) or task
    _event(ctx, session_id, C.EV_EXTEND, event)
    _event(
        ctx,
        session_id,
        C.EV_BUDGET,
        {
            "budget_enabled": bool(updated.get("budget_enabled")),
            "base_seconds": float(updated.get("base_seconds") or 0.0),
            "extended_seconds": float(updated.get("extended_seconds") or 0.0),
            "max_extend_seconds": float(updated.get("max_extend_seconds") or 0.0),
            "deadline_at": float(updated.get("deadline_at") or 0.0),
            "source": source,
            "approved": bool(approve),
        },
    )
    _audit(
        ctx,
        str(updated.get("owner") or ""),
        str(updated.get("role") or ""),
        "longrun.extend",
        session_id,
        seconds=grant,
        source=source,
        approved=bool(approve),
    )
    return {"ok": True, "granted_seconds": grant, "capped": capped, "task": updated}


def _set_budget(ctx: Any, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """# 设置长任务时间/token 预算。Set long-run budget."""
    task = S.task_get(ctx, session_id)
    if task is None:
        raise LookupError("长任务不存在")
    now = S.now()
    fields: dict[str, Any] = {}
    if "base_seconds" in payload:
        base = max(0.0, min(float(payload.get("base_seconds") or 0.0), C.DEFAULT_MAX_WAIT_SECONDS))
        fields["base_seconds"] = base
        fields["budget_enabled"] = 1 if base > 0 else 0
        fields["deadline_at"] = (now + base) if base > 0 else 0.0
        fields["extended_seconds"] = 0.0
    if "extend_seconds" in payload:
        fields["extend_seconds"] = max(
            1.0, min(float(payload.get("extend_seconds") or C.DEFAULT_EXTEND_SECONDS), 604800.0)
        )
    if "max_extend_seconds" in payload:
        fields["max_extend_seconds"] = max(
            0.0, min(float(payload.get("max_extend_seconds") or 0.0), 30 * 86400.0)
        )
    if "token_limit" in payload:
        fields["token_limit"] = max(0, int(float(payload.get("token_limit") or 0)))
    if "max_wakes" in payload:
        fields["max_wakes"] = max(1, min(int(float(payload.get("max_wakes") or 1)), 100000))
    if "no_progress_limit" in payload:
        fields["no_progress_limit"] = max(
            1, min(int(float(payload.get("no_progress_limit") or 3)), 100)
        )
    if not fields:
        raise ValueError("未提供预算字段")
    if task.get("status") in {C.PAUSED, C.COMPLETED, C.CANCELLED}:
        raise ValueError("当前状态不能修改预算")
    fields.update(
        status=C.WAITING if S.waits_list(ctx, session_id, active=True) else C.ACTIVE,
        approval_reason="",
        pause_reason="",
        no_progress=0,
        wake_count=0,
    )
    updated = S.task_update(ctx, session_id, **fields) or task
    budget_enabled = bool(updated.get("budget_enabled"))
    if bool(updated.get("token_limit")) and not budget_enabled:
        updated = S.task_update(ctx, session_id, budget_enabled=1) or updated
    _event(
        ctx,
        session_id,
        C.EV_BUDGET,
        {
            "budget_enabled": bool(updated.get("budget_enabled")),
            "base_seconds": float(updated.get("base_seconds") or 0.0),
            "extend_seconds": float(updated.get("extend_seconds") or 0.0),
            "max_extend_seconds": float(updated.get("max_extend_seconds") or 0.0),
            "deadline_at": float(updated.get("deadline_at") or 0.0),
            "token_limit": int(updated.get("token_limit") or 0),
            "source": "human",
        },
    )
    _audit(
        ctx,
        str(updated.get("owner") or ""),
        str(updated.get("role") or ""),
        "longrun.budget",
        session_id,
        base_seconds=float(updated.get("base_seconds") or 0.0),
    )
    return updated


def action(ctx: Any, user: str, role: str, payload: Any) -> dict[str, Any]:
    """# 处理长任务控制动作。Handle long-run control actions."""
    if not isinstance(payload, dict):
        raise ValueError("请求参数无效")
    sid = str(payload.get("session_id") or payload.get("id") or "").strip()
    if not sid:
        raise ValueError("缺少 session_id")
    row = _session_row(ctx, user, role, sid)
    act = str(payload.get("action") or "").strip().lower()
    owner = str(row.get("owner") or user)
    actor_role = _role_for(ctx, owner) if role == "system" else role
    task = S.task_get(ctx, sid)
    if (
        act
        in {
            "wake_now",
            "cancel_wait",
            "signal",
            "pause",
            "resume",
            "extend",
            "approve",
            "done",
            "cancel",
            "set_budget",
            "set_objective",
        }
        and task is None
    ):
        task = _ensure_task(ctx, row)
    if act == "wake_now":
        wid = str(payload.get("wait_id") or "").strip()
        if not wid:
            raise ValueError("缺少 wait_id")
        wait = S.wait_get(ctx, wid)
        if wait is None or str(wait.get("session_id")) != sid:
            raise LookupError("等待不存在")
        if str(wait.get("status")) != C.WAIT_WAITING:
            raise ValueError("等待已结束")
        spec = dict(wait.get("spec") or {})
        spec["force_wake"] = True
        S.wait_update(ctx, wid, wake_at=S.now(), spec=spec)
        _event(
            ctx,
            sid,
            C.EV_WAIT,
            {
                "waitId": wid,
                "kind": wait.get("kind"),
                "force": True,
                "reason": "人工立即唤醒",
                "agentId": wait.get("agent_id") or "",
            },
        )
    elif act == "cancel_wait":
        wid = str(payload.get("wait_id") or "").strip()
        changed = _cancel_waits(
            ctx, sid, wait_id=wid, reason=str(payload.get("reason") or "人工取消")
        )
        if not changed and wid:
            raise LookupError("等待不存在或已结束")
        _sync_status_after_waits(ctx, sid)
    elif act == "signal":
        wid = str(payload.get("wait_id") or "").strip()
        key = str(payload.get("key") or "").strip()
        wait = S.wait_get(ctx, wid) if wid else None
        if wait is not None and str(wait.get("session_id")) != sid:
            raise LookupError("等待不存在")
        if wait is not None:
            spec = wait.get("spec") or {}
            if not key:
                key = str(spec.get("key") or ("confirm:" + str(wait.get("id") or "")))
            if str(wait.get("kind")) == C.KIND_CONFIRM:
                key = str(spec.get("key") or ("confirm:" + str(wait.get("id") or "")))
        if not key:
            raise ValueError("缺少 key 或 wait_id")
        S.signal_set(ctx, key, session_id=sid, payload=payload.get("payload") or {})
        _event(ctx, sid, C.EV_SIGNAL, {"key": key, "waitId": wid, "source": "human"})
    elif act == "pause":
        if task.get("status") in {C.COMPLETED, C.CANCELLED}:
            raise ValueError("任务已结束")
        S.task_update(
            ctx, sid, status=C.PAUSED, pause_reason=str(payload.get("reason") or "人工暂停")[:500]
        )
        _event(ctx, sid, C.EV_PAUSED, {"reason": str(payload.get("reason") or "人工暂停")[:500]})
        _audit(ctx, owner, actor_role, "longrun.pause", sid)
    elif act == "resume":
        if task.get("status") in {C.COMPLETED, C.CANCELLED}:
            raise ValueError("任务已结束")
        target = C.WAITING if S.waits_list(ctx, sid, active=True) else C.ACTIVE
        fields = {"status": target, "pause_reason": "", "no_progress": 0}
        if int(task.get("wake_count") or 0) >= int(task.get("max_wakes") or C.DEFAULT_MAX_WAKES):
            fields["wake_count"] = 0
        S.task_update(ctx, sid, **fields)
        _event(ctx, sid, C.EV_RESUMED, {"reason": str(payload.get("reason") or "人工恢复")[:500]})
        _audit(ctx, owner, actor_role, "longrun.resume", sid)
    elif act == "extend":
        seconds = float(payload.get("seconds") or 0.0)
        if seconds <= 0:
            raise ValueError("seconds 必须大于 0")
        res = _apply_extend(
            ctx,
            sid,
            seconds,
            source="human",
            reason=str(payload.get("reason") or ""),
            human_cap_override=bool(payload.get("override")),
        )
        if not res.get("ok") and res.get("capped"):
            raise ValueError(str(res.get("message") or "加时被拒绝"))
    elif act == "approve":
        seconds = float(payload.get("seconds") or 0.0)
        unlimited = bool(payload.get("unlimited"))
        if unlimited:
            updated = S.task_update(
                ctx,
                sid,
                budget_enabled=0,
                base_seconds=0.0,
                deadline_at=0.0,
                status=C.WAITING if S.waits_list(ctx, sid, active=True) else C.ACTIVE,
                approval_reason="",
                no_progress=0,
                wake_count=0,
            )
            _event(
                ctx,
                sid,
                C.EV_EXTEND,
                {
                    "source": "human_approval",
                    "unlimited": True,
                    "granted_seconds": 0.0,
                    "capped": False,
                },
            )
            _audit(ctx, owner, actor_role, "longrun.approve", sid, unlimited=True)
        else:
            if seconds <= 0:
                seconds = max(float(task.get("extend_seconds") or C.DEFAULT_EXTEND_SECONDS), 600.0)
            res = _apply_extend(
                ctx,
                sid,
                seconds,
                source="human_approval",
                reason="人工批准继续",
                approve=True,
                human_cap_override=True,
            )
            if not res.get("ok"):
                raise ValueError(str(res.get("message") or "批准失败"))
            updated = res["task"]
            _event(ctx, sid, C.EV_RESUMED, {"reason": "人工批准继续"})
    elif act == "done":
        if task.get("status") == C.COMPLETED:
            pass
        else:
            _cancel_waits(ctx, sid, status=C.WAIT_SUPERSEDED, reason="任务已完成", emit=True)
            summary = str(payload.get("summary") or "")[: C.MAX_TEXT]
            task = (
                S.task_update(
                    ctx,
                    sid,
                    status=C.COMPLETED,
                    completed_at=S.now(),
                    approval_reason="",
                    pause_reason="",
                )
                or task
            )
            _event(ctx, sid, C.EV_COMPLETED, {"summary": summary, "source": "human"})
            _audit(ctx, owner, actor_role, "longrun.done", sid, summary=summary[:300])
    elif act == "cancel":
        _cancel_waits(ctx, sid, reason="人工取消长任务")
        task = (
            S.task_update(
                ctx,
                sid,
                status=C.CANCELLED,
                completed_at=S.now(),
                approval_reason="",
                pause_reason="",
            )
            or task
        )
        _event(ctx, sid, C.EV_CANCELLED, {"reason": str(payload.get("reason") or "人工取消")[:500]})
        _audit(ctx, owner, actor_role, "longrun.cancel", sid)
    elif act == "set_budget":
        task = _set_budget(ctx, sid, payload)
    elif act == "set_objective":
        obj = str(payload.get("objective") or "")[: C.MAX_TEXT]
        task = S.task_update(ctx, sid, objective=obj) or task
        _event(ctx, sid, C.EV_TASK, {"objective": obj, "source": "human"})
    elif act == "checkpoint":
        text = str(payload.get("text") or "")[: C.MAX_CHECKPOINT_CHARS]
        if not text.strip():
            raise ValueError("检查点内容不能为空")
        cp = S.checkpoint_add(
            ctx,
            {
                "session_id": sid,
                "name": str(payload.get("name") or "")[:200],
                "content": text,
                "data": payload.get("data") if isinstance(payload.get("data"), dict) else {},
                "agent_id": str(payload.get("agent_id") or ""),
            },
        )
        S.checkpoints_prune(ctx, sid, keep=C.cfg()["max_checkpoints"])
        S.task_update(ctx, sid, last_progress_at=S.now(), no_progress=0)
        _event(
            ctx,
            sid,
            C.EV_CHECKPOINT,
            {
                "checkpointId": cp["id"],
                "name": cp["name"],
                "content": text[:2000],
                "source": "human",
            },
        )
        _audit(ctx, owner, actor_role, "longrun.checkpoint", sid, checkpoint=cp["id"])
    elif act == "delete_checkpoint":
        cp_id = str(payload.get("checkpoint_id") or payload.get("id") or "").strip()
        if not cp_id:
            raise ValueError("缺少 checkpoint_id")
        if not S.checkpoint_delete(ctx, sid, cp_id):
            raise LookupError("检查点不存在")
        _event(ctx, sid, C.EV_CHECKPOINT_DELETED, {"checkpointId": cp_id, "source": "human"})
    else:
        raise ValueError("未知的长任务动作：" + act)
    state = get_state(ctx, user, role, sid)
    state["action"] = act
    return state
