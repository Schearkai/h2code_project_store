"""
# h2agent 长任务后台工作 watchdog / h2agent long-run background-work watchdog

当普通（非自动化）会话的 run 正常结束，但事件里仍有未结算的后台 job 或运行中的子代理时，
判定 agent 可能在工具超时/转后台后提前结束；调度器据此补发一次继续等待/检查结果的提示
（有次数与去重上限，事件 longrun.watchdog），让 agent 依据工具情况重新等待或收尾。

Finds normal sessions whose run ended normally while background jobs/subagents remain open;
the scheduler sends one continuation prompt per work set (bounded, deduped).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
from typing import Any

from . import constants as C
from . import service as SVC
from . import store as S


def _store(ctx: Any) -> Any:
    """# 主存储模块。Main store module."""
    return ctx.module.load_module("h2agent/admin/store")


def _event_data(row: dict[str, Any]) -> dict[str, Any]:
    """# 解析事件 data。Parse event data."""
    data = row.get("data")
    if isinstance(data, dict):
        return data
    if isinstance(data, str):
        try:
            parsed = json.loads(data)
            return parsed if isinstance(parsed, dict) else {}
        except ValueError:
            return {}
    return {}


def _active_work(events: list[dict[str, Any]], end_seq: int) -> tuple[list[str], list[str]]:
    """# 计算 run 结束时的未结算 job 与运行中子代理。Open work at run end."""
    jobs: set[str] = set()
    agents: set[str] = set()
    for row in events:
        try:
            seq = int(row.get("seq") or 0)
        except TypeError, ValueError:
            seq = 0
        if seq > end_seq:
            break
        kind = str(row.get("type") or "")
        data = _event_data(row)
        if kind == "job.registered":
            jid = str(data.get("jobId") or data.get("id") or "")
            if jid:
                jobs.add(jid)
        elif kind == "job.settled":
            jid = str(data.get("jobId") or data.get("id") or "")
            jobs.discard(jid)
        elif kind in {"subagent.start", "subagent.catalog"}:
            aid = str(data.get("agentSessionId") or "")
            if aid:
                agents.add(aid)
        elif kind == "subagent.status":
            aid = str(data.get("agentSessionId") or "")
            st = str(data.get("status") or "")
            if aid:
                if st == "running":
                    agents.add(aid)
                elif st in {"idle", "error", "completed", "cancelled"}:
                    agents.discard(aid)
        elif kind == "subagent.turn.end":
            aid = str(data.get("agentSessionId") or "")
            agents.discard(aid)
    return sorted(jobs), sorted(agents)


def _find_last_end(events: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, int]:
    """# 找到最后一次 run 结束事件；若其后又有 run.start 则视为仍在运行。"""
    for row in reversed(events):
        kind = str(row.get("type") or "")
        if kind in {"run.end", "run.cancelled", "run.error"}:
            return row, int(row.get("seq") or 0)
        if kind == "run.start":
            return None, 0
    return None, 0


def find_watchdog_candidates(ctx: Any, now: float | None = None) -> list[dict[str, Any]]:
    """# 扫描需要补发继续提示的会话。Find watchdog candidates."""
    now = S.now() if now is None else float(now)
    cfg = C.cfg()
    delay = float(cfg.get("watchdog_delay_seconds") or C.DEFAULT_WATCHDOG_DELAY_SECONDS)
    lookback = float(C.DEFAULT_WATCHDOG_LOOKBACK_SECONDS)
    try:
        rows = _store(ctx).query(
            ctx,
            "SELECT id, owner, title, status, updated_at, workspace_path FROM sessions "
            "WHERE status = 'idle' ORDER BY updated_at DESC LIMIT 40",
        )
    except Exception:  # noqa: BLE001
        return []
    candidates: list[dict[str, Any]] = []
    for row in rows:
        sid = str(row.get("id") or "")
        owner = str(row.get("owner") or "")
        if not sid or not owner:
            continue
        try:
            if row.get("updated_at") and float(row.get("updated_at")) < now - lookback:
                continue
        except TypeError, ValueError:
            pass
        try:
            bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
            if bridge.is_running(sid):
                continue
        except Exception:  # noqa: BLE001 - bridge optional
            pass
        task = S.task_get(ctx, sid)
        if task is not None:
            if str(task.get("mode") or "") == "automation":
                continue
            if str(task.get("status") or "") in {
                C.PAUSED,
                C.NEEDS_APPROVAL,
                C.STALLED,
                C.COMPLETED,
                C.CANCELLED,
            }:
                continue
            raw_max = task.get("watchdog_max")
            if raw_max is None:
                raw_max = cfg.get("watchdog_max")
            max_wd = int(C.DEFAULT_WATCHDOG_MAX if raw_max is None else raw_max)
            if max_wd <= 0 or int(task.get("watchdog_count") or 0) >= max_wd:
                continue
        # 自动化会话不参与（自动化 runner 自己管理超时/唤醒）；有自动化运行历史即跳过。
        try:
            auto = _store(ctx).query_one(
                ctx,
                "SELECT id FROM automation_runs WHERE session_id = ? LIMIT 1",
                (sid,),
            )
            if auto is not None:
                continue
        except Exception:  # noqa: BLE001
            pass
        if S.waits_list(ctx, sid, active=True):
            continue
        try:
            resume = _store(ctx).query_one(
                ctx, "SELECT session_id FROM auto_resumes WHERE session_id = ?", (sid,)
            )
            if resume is not None:
                continue
        except Exception:  # noqa: BLE001
            pass
        try:
            events = _store(ctx).query(
                ctx,
                "SELECT seq,type,data,time FROM session_events WHERE session_id = ? "
                "ORDER BY seq DESC LIMIT ?",
                (sid, C.MAX_EVENTS_SCAN),
            )
            events.reverse()
        except Exception:  # noqa: BLE001
            continue
        end, end_seq = _find_last_end(events)
        if end is None or str(end.get("type")) != "run.end":
            continue
        try:
            end_time = float(end.get("time") or 0.0)
        except TypeError, ValueError:
            end_time = 0.0
        if end_time <= 0 or now - end_time < delay:
            continue
        if now - end_time > lookback:
            continue
        jobs, agents = _active_work(events, end_seq)
        if not jobs and not agents:
            continue
        ref = "jobs:" + ",".join(jobs) + "|agents:" + ",".join(agents)
        if (
            task is not None
            and str(task.get("watchdog_ref") or "") == ref
            and int(task.get("watchdog_count") or 0) > 0
        ):
            continue
        try:
            home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
            cli = str(home.project_dir(ctx)) + "/bin/h2longrun"
        except Exception:  # noqa: BLE001
            cli = "python3 bin/h2longrun"
        parts: list[str] = []
        if jobs:
            parts.append("后台 job：" + ", ".join(jobs[:8]))
        if agents:
            parts.append("运行中的子代理：" + ", ".join(agents[:8]))
        job_hint = (" " + jobs[0]) if jobs else ""
        if jobs:
            wait_hint = (
                "- 用 job_output(wait:true) 等待后台 job，或先运行 checkpoint 再运行 "
                + cli
                + " wait --job"
                + job_hint
                + " --reason '等待超时转后台的任务'；"
            )
        else:
            wait_hint = (
                "- 用 job_output/job_list 检查后台任务，或先运行 checkpoint 再运行 "
                + cli
                + " wait --subagent "
                + (agents[0] if agents else "all")
                + " --reason '等待子代理完成'；"
            )
        prompt = "\n".join(
            [
                "[h2agent 长任务 watchdog] 上一轮运行已结束，但检测到仍有后台工作未结算："
                + "；".join(parts)
                + "。",
                "这通常发生在工具调用超时后转后台、或子代理仍在运行时；请不要当作任务已完成或直接结束。",
                "请根据工具结果继续：",
                wait_hint,
                "- 用 job_list 查看全部 job，检查产物/进程后再推进，不重复已完成工作；",
                "- 如确实已全部完成，请运行 " + cli + " checkpoint/done 收尾并说明。",
                "详细协议见系统 Long-Running tasks 指引与 docs/LONG_RUN.md。",
            ]
        )
        candidates.append(
            {
                "session_id": sid,
                "owner": owner,
                "role": SVC._role_for(ctx, owner),
                "jobs": jobs,
                "agents": agents,
                "reason": "background_work_after_run_end",
                "prompt": prompt,
                "ref": ref,
                "watchdog_count": int((task or {}).get("watchdog_count") or 0),
            }
        )
    return candidates


def mark_watchdog_sent(
    ctx: Any, candidate: dict[str, Any], now: float | None = None
) -> dict[str, Any]:
    """# 记录 watchdog 已发送（次数/引用去重）。Mark a watchdog continuation sent."""
    now = S.now() if now is None else float(now)
    sid = str((candidate or {}).get("session_id") or "")
    if not sid:
        return {}
    row = _store(ctx).query_one(ctx, "SELECT owner, title FROM sessions WHERE id = ?", (sid,))
    if row is None:
        return {}
    owner = str(row.get("owner") or "")
    role = str((candidate or {}).get("role") or "") or SVC._role_for(ctx, owner)
    task = S.task_get(ctx, sid)
    if task is None:
        task = S.task_ensure(
            ctx,
            sid,
            owner=owner,
            role=role,
            mode="normal",
            objective=str(row.get("title") or "")[: C.MAX_TEXT],
        )
    count = int(task.get("watchdog_count") or 0) + 1
    return (
        S.task_update(
            ctx,
            sid,
            watchdog_count=count,
            watchdog_ref=str((candidate or {}).get("ref") or ""),
            last_progress_at=now,
        )
        or task
    )
