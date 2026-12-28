"""
# h2agent 长任务等待条件评估与唤醒提示 / h2agent long-run wait evaluation & wake prompt

纯/半纯函数评估持久等待条件（time/job/subagent/file/event/confirm），并生成中文唤醒提示与
goal/todo 摘要；由 scheduler 周期性调用、service 读取摘要。evaluate 只在信号命中消费、
file 基线武装等必要场景产生受控副作用，不直接修改任务状态。

Evaluates durable wait conditions for the long-run scheduler and builds Chinese wake prompts.
Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import json
import os
import stat as _stat
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import constants as C
from . import store as S

_FILE_MODES = {
    "exists": "exists",
    "exist": "exists",
    "appear": "exists",
    "changed": "changed",
    "change": "changed",
    "modified": "changed",
    "modify": "changed",
    "created": "created",
    "create": "created",
    "new": "created",
    "deleted": "deleted",
    "delete": "deleted",
    "removed": "deleted",
    "gone": "deleted",
}
_KIND_LABELS = {
    C.KIND_TIME: "定时",
    C.KIND_JOB: "后台任务",
    C.KIND_SUBAGENT: "子代理",
    C.KIND_FILE: "文件",
    C.KIND_EVENT: "外部事件",
    C.KIND_CONFIRM: "人工确认",
}
_SUBAGENT_TERMINAL = {"idle", "error", "completed", "cancelled", "aborted"}


# ---------- 基础工具 / small helpers ----------
def _float(value: Any, default: float = 0.0) -> float:
    """# 安全转浮点。Safe float conversion."""
    try:
        number = float(value)
    except TypeError, ValueError:
        return default
    if number != number:  # NaN
        return default
    return number


def _cap(text: Any, limit: int = 1200) -> str:
    """# 截断文本。Cap text length."""
    value = str(text if text is not None else "")
    if len(value) <= limit:
        return value
    return value[: max(1, limit - 1)] + "…"


def _as_dict(value: Any, fallback: dict[str, Any] | None = None) -> dict[str, Any]:
    """# 解析 dict 或 JSON 字符串。Parse dict or JSON text."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except ValueError:
            return dict(fallback or {})
        return parsed if isinstance(parsed, dict) else dict(fallback or {})
    return dict(fallback or {})


def _spec(wait: dict[str, Any]) -> dict[str, Any]:
    """# 读取 wait.spec（兼容 JSON 字符串）。Read wait spec."""
    return _as_dict(wait.get("spec"), {})


def _norm_type(etype: Any) -> str:
    """# 事件类型统一为点号。Normalize event type to dotted form."""
    return str(etype or "").strip().replace("/", ".").lower()


def _norm_kind(kind: Any) -> str:
    """# 归一化等待类型。Normalize wait kind."""
    value = str(kind or "").strip().lower()
    if value in {"timer", "delay", "sleep"}:
        return C.KIND_TIME
    return value


def _fmt_ts(value: Any) -> str:
    """# 时间戳格式化（本地时间）。Format epoch seconds for display."""
    ts = _float(value)
    if ts <= 0:
        return "—"
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    except OSError, OverflowError, ValueError:
        return str(int(ts))


def _fmt_duration(seconds: Any) -> str:
    """# 人性化时长（含秒数）。Human-readable duration with seconds."""
    total = max(0, int(_float(seconds)))
    if total < 60:
        return f"{total} 秒"
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days} 天")
    if hours:
        parts.append(f"{hours} 小时")
    if minutes:
        parts.append(f"{minutes} 分")
    if secs and not days:
        parts.append(f"{secs} 秒")
    text = " ".join(parts)
    return f"{text}（{total}s）"


def _main_store(ctx: Any) -> Any:
    """# 主存储模块。Main h2agent store module."""
    return ctx.module.load_module("h2agent/admin/store")


def _parse_event_rows(rows: Any) -> list[dict[str, Any]]:
    """# 把 session_events 行转为事件字典（data 解码）。Parse event rows."""
    out: list[dict[str, Any]] = []
    for row in list(rows or []):
        if not isinstance(row, dict):
            continue
        data = row.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data or "{}")
            except ValueError:
                data = {}
        if not isinstance(data, dict):
            data = {}
        out.append(
            {
                "seq": row.get("seq"),
                "type": str(row.get("type") or ""),
                "time": row.get("time"),
                "data": data,
            }
        )
    try:
        out.sort(key=lambda item: (int(item.get("seq") or 0), _float(item.get("time"))))
    except TypeError, ValueError:
        pass
    return out


def _load_events(ctx: Any, session_id: str) -> list[dict[str, Any]]:
    """# 读取该会话最近的相关事件（job/subagent/goal/todo，升序）。Load relevant events."""
    if not session_id:
        return []
    main = _main_store(ctx)
    try:
        query = getattr(main, "query", None)
        if callable(query):
            rows = query(
                ctx,
                "SELECT seq, type, data, time FROM session_events WHERE session_id = ? "
                "AND (type LIKE 'job.%' OR type LIKE 'job/%' OR type LIKE 'subagent.%' "
                "OR type LIKE 'subagent/%' OR type LIKE 'goal.%' OR type LIKE 'goal/%' "
                "OR type = 'todo.write' OR type = 'todo/write') "
                "ORDER BY seq DESC LIMIT ?",
                (str(session_id), int(C.MAX_EVENTS_SCAN)),
            )
            return _parse_event_rows(rows)
        tail = getattr(main, "events_tail", None)
        if callable(tail):
            return _parse_event_rows(tail(ctx, str(session_id), limit=int(C.MAX_EVENTS_SCAN)))
    except Exception:  # noqa: BLE001 - event scan failure degrades to no events
        return []
    return []


# ---------- file helpers (stat metadata only) ----------
def file_metadata(path: str | Path) -> dict[str, Any]:
    """# 仅 stat 元数据（不读内容），不存在安全返回。Stat-only file metadata."""
    raw = str(path)
    out: dict[str, Any] = {
        "path": raw,
        "exists": False,
        "is_file": False,
        "is_dir": False,
        "size": 0,
        "mtime": 0.0,
        "mtime_ns": 0,
        "ino": 0,
    }
    try:
        st = os.stat(raw)
    except OSError, ValueError:
        return out
    mtime = _float(getattr(st, "st_mtime", 0.0))
    mtime_ns = int(getattr(st, "st_mtime_ns", 0) or int(mtime * 1e9))
    out.update(
        exists=True,
        is_file=_stat.S_ISREG(st.st_mode),
        is_dir=_stat.S_ISDIR(st.st_mode),
        size=int(getattr(st, "st_size", 0) or 0),
        mtime=mtime,
        mtime_ns=mtime_ns,
        ino=int(getattr(st, "st_ino", 0) or 0),
    )
    return out


def resolve_file_path(ctx: Any, session_id: str, raw_path: Any) -> Path:
    """# 解析工作区相对/绝对路径（不要求存在）。Resolve workspace-relative/absolute path."""
    text = str(raw_path or "").strip()
    if not text:
        raise ValueError("文件等待缺少路径")
    candidate = Path(text).expanduser()
    if candidate.is_absolute():
        resolved = candidate
    else:
        root = _workspace_root(ctx, session_id)
        resolved = root / candidate
    try:
        return resolved.resolve(strict=False)
    except OSError, RuntimeError:
        return resolved


def _workspace_root(ctx: Any, session_id: str) -> Path:
    """# 会话工作区根（sessions.workspace_path → Home 解析 → cwd）。Resolve workspace root."""
    owner = ""
    try:
        main = _main_store(ctx)
        query_one = getattr(main, "query_one", None)
        if callable(query_one):
            row = query_one(
                ctx,
                "SELECT workspace_path, owner FROM sessions WHERE id = ?",
                (str(session_id or ""),),
            )
            if isinstance(row, dict):
                if str(row.get("workspace_path") or "").strip():
                    return Path(str(row["workspace_path"]))
                owner = str(row.get("owner") or "")
    except Exception:  # noqa: BLE001 - fallback below
        pass
    try:
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        resolve = getattr(home, "workspaces_resolve", None)
        if callable(resolve) and owner:
            ws = resolve(ctx, owner, "user", None)
            if isinstance(ws, dict) and str(ws.get("path") or "").strip():
                return Path(str(ws["path"]))
        fn = getattr(home, "workspace_root", None)
        if callable(fn):
            try:
                value = fn(ctx, str(session_id or ""))
            except TypeError:
                value = fn(ctx, owner)
            if value:
                return Path(str(value))
    except Exception:  # noqa: BLE001 - optional fallback
        pass
    return Path.cwd()


def _normalize_file_mode(raw: Any) -> str:
    """# 归一化文件等待模式。Normalize file wait mode."""
    mode = str(raw or "exists").strip().lower()
    if mode in _FILE_MODES:
        return _FILE_MODES[mode]
    raise ValueError("未知文件等待模式：" + mode)


def _baseline_dict(value: Any) -> dict[str, Any] | None:
    """# 读取 file 基线（dict 或 JSON 串）。Read file baseline."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _file_changed(baseline: dict[str, Any], current: dict[str, Any]) -> bool:
    """# 对比基线元数据是否变化。Whether file metadata changed from baseline."""
    base_exists = baseline.get("exists")
    if base_exists is None:
        base_exists = True
    if bool(base_exists) != bool(current.get("exists")):
        return True
    if not current.get("exists"):
        return False
    for key in ("is_dir", "size", "mtime_ns", "ino"):
        if key in baseline and baseline.get(key) is not None:
            if int(baseline.get(key) or 0) != int(current.get(key) or 0):
                return True
    if "mtime" in baseline and baseline.get("mtime") is not None:
        try:
            if abs(float(baseline.get("mtime")) - float(current.get("mtime") or 0.0)) > 1e-6:
                return True
        except TypeError, ValueError:
            pass
    return False


def _arm_file_baseline(
    ctx: Any, wait: dict[str, Any], spec: dict[str, Any], current: dict[str, Any]
) -> None:
    """# 把当前 stat 写入 spec.baseline（内存 + 若 wait 有 id 则持久化）。Arm file baseline."""
    updated = dict(spec)
    updated["baseline"] = dict(current)
    if isinstance(wait, dict):
        wait["spec"] = updated
    wid = str((wait or {}).get("id") or "")
    if wid:
        try:
            S.wait_update(ctx, wid, spec=updated)
        except Exception:  # noqa: BLE001 - baseline persistence best effort
            pass


# ---------- kind evaluators ----------
def _eval_time(wait: dict[str, Any], spec: dict[str, Any], now: float) -> dict[str, Any]:
    """# 定时等待：wake_at <= now。Time wait."""
    wake_at = _float(wait.get("wake_at"))
    if wake_at <= 0:
        wake_at = _float(spec.get("wake_at") or spec.get("until") or spec.get("at"))
    if wake_at <= 0 and spec.get("seconds") not in (None, ""):
        created = _float(wait.get("created_at"))
        if created > 0:
            wake_at = created + _float(spec.get("seconds"))
    if wake_at <= 0:
        raise ValueError("time 等待缺少 wake_at/until/seconds")
    if wake_at <= now:
        return {
            "triggered": True,
            "result": {
                "kind": C.KIND_TIME,
                "wake_at": wake_at,
                "at": now,
                "summary": "定时等待已到（" + _fmt_ts(wake_at) + "）",
            },
        }
    return {"triggered": False, "result": {}}


def _job_output_text(data: dict[str, Any]) -> str:
    """# 汇总 job 输出摘要（detail/output/stdout 等，仅文本）。Job output summary."""
    parts: list[str] = []
    for key in ("output", "result", "text", "stdout", "stderr", "tail", "message"):
        value = data.get(key)
        if value in (None, ""):
            continue
        if isinstance(value, (dict, list)):
            try:
                value = json.dumps(value, ensure_ascii=False)
            except TypeError, ValueError:
                value = str(value)
        text = str(value).strip()
        if text:
            parts.append(text)
    detail = str(data.get("detail") or "").strip()
    if detail and detail not in parts:
        parts.append(detail)
    return _cap(" | ".join(parts), 1200)


def _eval_job(ctx: Any, wait: dict[str, Any], spec: dict[str, Any], now: float) -> dict[str, Any]:
    """# 后台任务等待：指定 job 或 all 全部结算。Job wait."""
    session_id = str(wait.get("session_id") or "")
    if not session_id:
        raise ValueError("job 等待缺少 session_id")
    scope_agent = str(wait.get("agent_id") or spec.get("agent_id") or "")
    raw_filter = spec.get("job_id")
    if raw_filter in (None, ""):
        raw_filter = spec.get("job")
    if raw_filter in (None, ""):
        raw_filter = spec.get("jobId")
    if raw_filter in (None, ""):
        raw_filter = spec.get("job_ids")
    wanted: set[str] = set()
    all_mode = bool(spec.get("all"))
    if isinstance(raw_filter, (list, tuple)):
        for item in raw_filter:
            text = str(item or "").strip()
            if not text:
                continue
            if text.lower() in {"all", "*"}:
                all_mode = True
            else:
                wanted.add(text)
    elif raw_filter not in (None, ""):
        text = str(raw_filter).strip()
        if text.lower() in {"all", "*"}:
            all_mode = True
        else:
            wanted.add(text)
    if not all_mode and not wanted:
        all_mode = True
    jobs: dict[str, dict[str, Any]] = {}
    for ev in _load_events(ctx, session_id):
        etype = _norm_type(ev.get("type"))
        if etype not in {"job.registered", "job.settled"}:
            continue
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        aid = str(data.get("agentSessionId") or "")
        if aid != scope_agent:
            continue
        jid = str(data.get("jobId") or data.get("id") or "")
        if not jid:
            continue
        row = jobs.get(jid)
        if row is None:
            row = {
                "id": jid,
                "kind": str(data.get("kind") or "job"),
                "label": "",
                "status": "running",
                "settled": False,
                "startedAt": 0,
                "finishedAt": 0,
                "detail": "",
                "output": "",
            }
            jobs[jid] = row
        if data.get("kind"):
            row["kind"] = str(data.get("kind"))
        if data.get("label"):
            row["label"] = str(data.get("label"))
        started = int(_float(data.get("startedAt")))
        if started and not row["startedAt"]:
            row["startedAt"] = started
        if etype == "job.settled":
            row["settled"] = True
            row["status"] = str(data.get("status") or "completed")
            row["finishedAt"] = int(_float(data.get("finishedAt")))
            row["detail"] = _cap(data.get("detail") or "", 500)
            row["output"] = _job_output_text(data)
        elif not row["output"]:
            row["output"] = _job_output_text(data)
    if all_mode:
        matched = list(jobs.values())
        trigger = bool(matched) and all(bool(item["settled"]) for item in matched)
    else:
        matched = [jobs[jid] for jid in wanted if jid in jobs]
        trigger = bool(wanted) and all(jid in jobs and bool(jobs[jid]["settled"]) for jid in wanted)
    if not trigger:
        return {"triggered": False, "result": {}}
    items: list[dict[str, Any]] = []
    for item in matched[:50]:
        items.append(
            {
                "id": item["id"],
                "kind": item["kind"],
                "label": _cap(item["label"], 400),
                "status": item["status"],
                "settled": bool(item["settled"]),
                "startedAt": int(item["startedAt"]),
                "finishedAt": int(item["finishedAt"]),
                "detail": item["detail"],
                "output": item["output"],
            }
        )
    statuses = []
    for item in matched[:20]:
        extra = str(item.get("detail") or "").strip()
        statuses.append(f"{item['id']}: {item['status']}" + (f"（{extra}）" if extra else ""))
    summary = "后台任务已全部结算（" + "；".join(statuses) + "）"
    single = matched[0] if len(matched) == 1 else None
    result: dict[str, Any] = {
        "kind": C.KIND_JOB,
        "all": all_mode,
        "job_id": single["id"] if single else (next(iter(wanted)) if len(wanted) == 1 else ""),
        "job_ids": [item["id"] for item in matched],
        "matched": len(matched),
        "settled": sum(1 for item in matched if item["settled"]),
        "jobs": items,
        "summary": summary,
        "at": now,
    }
    if single is not None:
        result["status"] = single["status"]
        result["output"] = single["output"]
        result["detail"] = single["detail"]
    return {"triggered": True, "result": result}


def _eval_subagent(
    ctx: Any, wait: dict[str, Any], spec: dict[str, Any], now: float
) -> dict[str, Any]:
    """# 子代理等待：agent_ids 或 all 全部终态且无活跃 longrun wait。Subagent wait."""
    session_id = str(wait.get("session_id") or "")
    if not session_id:
        raise ValueError("subagent 等待缺少 session_id")
    waiter_agent = str(wait.get("agent_id") or spec.get("agent_id") or "")
    raw_targets = spec.get("agent_ids")
    if raw_targets in (None, ""):
        raw_targets = spec.get("agents")
    if raw_targets in (None, ""):
        raw_targets = spec.get("subagent")
    all_mode = bool(spec.get("all"))
    targets: list[str] = []
    if isinstance(raw_targets, (list, tuple)):
        for item in raw_targets:
            text = str(item or "").strip()
            if not text:
                continue
            if text.lower() in {"all", "*"}:
                all_mode = True
            else:
                targets.append(text)
    elif raw_targets not in (None, ""):
        text = str(raw_targets).strip()
        if text.lower() in {"all", "*"}:
            all_mode = True
        else:
            for part in text.split(","):
                if part.strip():
                    targets.append(part.strip())
    if not all_mode and not targets:
        all_mode = True
    states: dict[str, dict[str, Any]] = {}
    parents: dict[str, str] = {}
    for ev in _load_events(ctx, session_id):
        etype = _norm_type(ev.get("type"))
        if not etype.startswith("subagent."):
            continue
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        aid = str(data.get("agentSessionId") or data.get("childId") or "")
        if not aid:
            continue
        st = states.get(aid)
        if st is None:
            st = {
                "status": "unknown",
                "running": False,
                "terminal": False,
                "stop_reason": "",
                "started_at": 0,
                "mode": "",
            }
            states[aid] = st
        parent = str(data.get("parentSessionId") or data.get("parentId") or "")
        if parent:
            parents[aid] = parent
        if etype == "subagent.start":
            st["running"] = True
            st["terminal"] = False
            st["status"] = "running"
            raw_at = _float(ev.get("time"))
            if not st["started_at"]:
                st["started_at"] = int(raw_at if raw_at > 1e11 else raw_at * 1000)
        elif etype == "subagent.catalog":
            if data.get("mode") and not st["mode"]:
                st["mode"] = str(data.get("mode"))
            if st["status"] == "unknown" and str(data.get("mode") or "") == "external":
                st["status"] = "running"
                st["running"] = True
        elif etype == "subagent.status":
            status = str(data.get("status") or "").strip().lower()
            if status:
                st["status"] = status
                st["running"] = status == "running"
                if status in _SUBAGENT_TERMINAL and status != "running":
                    st["terminal"] = True
                    if not st["stop_reason"]:
                        st["stop_reason"] = "error" if status == "error" else "completed"
                elif status == "running":
                    st["terminal"] = False
                    st["stop_reason"] = ""
        elif etype == "subagent.turn.end":
            reason = str(data.get("reason") or "")
            st["running"] = False
            st["terminal"] = True
            st["stop_reason"] = reason
            st["status"] = "error" if reason == "error" else "idle"

    def is_descendant(cid: str, ancestor: str) -> bool:
        """# cid 是否为 ancestor 的后代。Whether cid descends from ancestor."""
        if not ancestor:
            return True
        cur = cid
        seen: set[str] = set()
        while cur and cur not in seen:
            if cur == ancestor:
                return True
            seen.add(cur)
            cur = str(parents.get(cur) or "")
            if cur == session_id:
                return ancestor == session_id
        return False

    if all_mode:
        candidates = [aid for aid in states if not waiter_agent or is_descendant(aid, waiter_agent)]
        candidates = [aid for aid in candidates if aid != waiter_agent]
    else:
        candidates = list(dict.fromkeys(targets))
    if not candidates:
        return {"triggered": False, "result": {}}
    current_wait_id = str(wait.get("id") or "")
    active_agents: set[str] = set()
    try:
        for row in S.waits_list(ctx, session_id, active=True):
            if str(row.get("id") or "") == current_wait_id:
                continue
            if str(row.get("status") or C.WAIT_WAITING) != C.WAIT_WAITING:
                continue
            active_agents.add(str(row.get("agent_id") or ""))
    except Exception:  # noqa: BLE001 - wait table may be absent in pure tests
        active_agents = set()

    def blocked_by_wait(aid: str) -> bool:
        """# 目标自身或其子树存在活跃 longrun wait。Whether target/subtree has active wait."""
        for ag in active_agents:
            if not ag:
                continue
            if ag == aid or is_descendant(ag, aid):
                return True
        return False

    rows: list[dict[str, Any]] = []
    all_done = True
    for aid in candidates:
        st = states.get(aid)
        terminal = bool(st and st.get("terminal") and not st.get("running"))
        waiting = blocked_by_wait(aid)
        status = str(st.get("status") if st else "missing")
        rows.append(
            {
                "id": aid,
                "status": status,
                "running": bool(st.get("running")) if st else False,
                "terminal": terminal,
                "active_wait": waiting,
                "reason": str(st.get("stop_reason") if st else ""),
            }
        )
        if not terminal or waiting:
            all_done = False
    if not all_done:
        return {"triggered": False, "result": {}}
    summary = (
        "子代理已完成（" + "；".join(f"{row['id']}: {row['status']}" for row in rows[:20]) + "）"
    )
    return {
        "triggered": True,
        "result": {
            "kind": C.KIND_SUBAGENT,
            "all": all_mode,
            "agent_ids": [row["id"] for row in rows],
            "agents": rows,
            "running": [row["id"] for row in rows if row["running"]],
            "summary": summary,
            "at": now,
        },
    }


def _eval_file(ctx: Any, wait: dict[str, Any], spec: dict[str, Any], now: float) -> dict[str, Any]:
    """# 文件等待：exists/changed/created/deleted，仅 stat 元数据。File wait."""
    raw_path = spec.get("path")
    if raw_path in (None, ""):
        raw_path = spec.get("file")
    if raw_path in (None, ""):
        raw_path = spec.get("file_path")
    if raw_path in (None, ""):
        raw_path = spec.get("target")
    mode = _normalize_file_mode(spec.get("mode") or spec.get("file_mode") or spec.get("on"))
    session_id = str(wait.get("session_id") or "")
    path = resolve_file_path(ctx, session_id, raw_path)
    current = file_metadata(path)
    baseline = _baseline_dict(spec.get("baseline"))
    triggered = False
    if mode == "exists":
        triggered = bool(current["exists"])
    elif mode == "changed":
        if baseline is None:
            _arm_file_baseline(ctx, wait, spec, current)
            return {"triggered": False, "result": {}}
        triggered = _file_changed(baseline, current)
    elif mode == "created":
        if baseline is not None:
            triggered = bool(current["exists"]) and not bool(baseline.get("exists", False))
        elif current["exists"]:
            triggered = True
        else:
            _arm_file_baseline(ctx, wait, spec, current)
            return {"triggered": False, "result": {}}
    elif mode == "deleted":
        if baseline is not None:
            triggered = (not current["exists"]) and bool(baseline.get("exists", False))
        elif not current["exists"]:
            triggered = True
        else:
            _arm_file_baseline(ctx, wait, spec, current)
            return {"triggered": False, "result": {}}
    if not triggered:
        return {"triggered": False, "result": {}}
    return {
        "triggered": True,
        "result": {
            "kind": C.KIND_FILE,
            "mode": mode,
            "path": str(path),
            "exists": bool(current["exists"]),
            "stat": current,
            "baseline": baseline,
            "summary": f"文件 {mode} 条件已满足：{path}",
            "at": now,
        },
    }


def _signal_hit(ctx: Any, keys: list[str], session_id: str) -> tuple[dict[str, Any] | None, str]:
    """# 查找并消费匹配会话的信号（session_id 为空或相同）。Find & consume signal."""
    for key in keys:
        try:
            row = S.signal_get(ctx, key)
        except Exception as exc:  # noqa: BLE001 - ensure schema lazily if table missing
            if "no such table" in str(exc).lower():
                try:
                    S.ensure_schema(ctx)
                except Exception:  # noqa: BLE001 - schema ensure best effort
                    pass
                try:
                    row = S.signal_get(ctx, key)
                except Exception as exc2:  # noqa: BLE001 - store error surfaces as wait error
                    return None, _cap(str(exc2), 300)
            else:
                return None, _cap(str(exc), 300)
        if not row:
            continue
        sig_sid = str(row.get("session_id") or "")
        if sig_sid and session_id and sig_sid != session_id:
            continue
        payload = row.get("payload")
        if isinstance(payload, str):
            try:
                payload = json.loads(payload or "{}")
            except ValueError:
                payload = {"text": payload}
        if not isinstance(payload, dict):
            payload = {"value": payload}
        try:
            S.signal_delete(ctx, key)
        except Exception:  # noqa: BLE001 - consumption best effort
            pass
        return {
            "key": key,
            "signal_session_id": sig_sid,
            "payload": payload,
            "created_at": _float(row.get("created_at")),
        }, ""
    return None, ""


def _eval_event(ctx: Any, wait: dict[str, Any], spec: dict[str, Any], now: float) -> dict[str, Any]:
    """# 外部事件等待：signal key 命中即消费。Event wait."""
    session_id = str(wait.get("session_id") or "")
    keys: list[str] = []
    raw_keys = spec.get("keys")
    if isinstance(raw_keys, (list, tuple)):
        keys.extend(str(item).strip() for item in raw_keys if str(item or "").strip())
    for field in ("key", "event", "name"):
        value = spec.get(field)
        if value not in (None, ""):
            keys.append(str(value).strip())
    keys = list(dict.fromkeys([key for key in keys if key]))
    if not keys:
        raise ValueError("event 等待缺少 spec.key")
    hit, error = _signal_hit(ctx, keys, session_id)
    if error:
        raise RuntimeError(error)
    if not hit:
        return {"triggered": False, "result": {}}
    payload = hit["payload"]
    return {
        "triggered": True,
        "result": {
            "kind": C.KIND_EVENT,
            "key": hit["key"],
            "payload": payload,
            "signal_session_id": hit["signal_session_id"],
            "at": now,
            "summary": "外部事件已到达：" + hit["key"],
        },
    }


def _eval_confirm(
    ctx: Any, wait: dict[str, Any], spec: dict[str, Any], now: float
) -> dict[str, Any]:
    """# 人工确认等待：confirm:<wait_id> 或 spec.key 信号。Confirm wait."""
    session_id = str(wait.get("session_id") or "")
    wait_id = str(wait.get("id") or "")
    keys: list[str] = []
    if spec.get("key") not in (None, ""):
        keys.append(str(spec.get("key")).strip())
    spec_wait_id = str(spec.get("wait_id") or spec.get("id") or "").strip()
    if spec_wait_id:
        keys.append("confirm:" + spec_wait_id)
    if wait_id:
        keys.append("confirm:" + wait_id)
    keys = list(dict.fromkeys([key for key in keys if key]))
    if not keys:
        raise ValueError("confirm 等待缺少 wait_id/信号 key")
    hit, error = _signal_hit(ctx, keys, session_id)
    if error:
        raise RuntimeError(error)
    if not hit:
        return {"triggered": False, "result": {}}
    payload = hit["payload"]
    decision = str(payload.get("decision") or payload.get("action") or "confirmed")
    return {
        "triggered": True,
        "result": {
            "kind": C.KIND_CONFIRM,
            "key": hit["key"],
            "confirmed": True,
            "decision": decision,
            "payload": payload,
            "signal_session_id": hit["signal_session_id"],
            "at": now,
            "summary": "人工确认已收到（" + decision + "）",
        },
    }


# ---------- public evaluate ----------
def evaluate(ctx: Any, wait: Any, *, now: float | None = None) -> dict[str, Any]:
    """# 评估单个等待条件。Evaluate one durable wait.

    Returns {triggered, expired, result, error}. timeout_at 到期但条件未命中时 expired=True；
    条件命中优先于超时。spec.force_wake=True（人工“唤醒现在”）立即触发。
    """
    now_value = _float(now if now is not None else time.time(), time.time())
    outcome: dict[str, Any] = {"triggered": False, "expired": False, "result": {}, "error": ""}
    if not isinstance(wait, dict):
        outcome["error"] = "等待记录无效"
        return outcome
    spec = _spec(wait)
    kind = _norm_kind(wait.get("kind"))
    timeout_at = _float(wait.get("timeout_at"))
    if timeout_at <= 0:
        timeout_at = _float(spec.get("timeout_at"))
        if timeout_at <= 0 and spec.get("timeout_seconds") not in (None, ""):
            created = _float(wait.get("created_at"))
            if created > 0:
                timeout_at = created + _float(spec.get("timeout_seconds"))
    expired = bool(timeout_at > 0 and now_value >= timeout_at)
    if bool(spec.get("force_wake")):
        return {
            "triggered": True,
            "expired": False,
            "result": {
                "kind": kind or "force",
                "force": True,
                "triggered_by": "force_wake",
                "reason": str(wait.get("reason") or ""),
                "at": now_value,
                "summary": "人工立即唤醒",
            },
            "error": "",
        }
    try:
        if kind == C.KIND_TIME:
            evaluated = _eval_time(wait, spec, now_value)
        elif kind == C.KIND_JOB:
            evaluated = _eval_job(ctx, wait, spec, now_value)
        elif kind == C.KIND_SUBAGENT:
            evaluated = _eval_subagent(ctx, wait, spec, now_value)
        elif kind == C.KIND_FILE:
            evaluated = _eval_file(ctx, wait, spec, now_value)
        elif kind == C.KIND_EVENT:
            evaluated = _eval_event(ctx, wait, spec, now_value)
        elif kind == C.KIND_CONFIRM:
            evaluated = _eval_confirm(ctx, wait, spec, now_value)
        else:
            raise ValueError("未知等待类型：" + str(wait.get("kind") or ""))
    except Exception as exc:  # noqa: BLE001 - evaluate contract returns error instead of raising
        outcome["error"] = _cap(str(exc), 500)
        evaluated = {"triggered": False, "result": {}}
    if bool(evaluated.get("triggered")):
        return {
            "triggered": True,
            "expired": False,
            "result": evaluated.get("result") if isinstance(evaluated.get("result"), dict) else {},
            "error": "",
        }
    if expired:
        outcome["expired"] = True
        label = _KIND_LABELS.get(kind, kind or "未知")
        outcome["result"] = {
            "kind": kind,
            "timeout": True,
            "timeout_at": timeout_at,
            "reason": str(wait.get("reason") or ""),
            "triggered_by": "timeout",
            "at": now_value,
            "summary": f"等待超时（{label}；截止 {_fmt_ts(timeout_at)}）",
        }
    return outcome


# ---------- goal / todo summary ----------
def _goal_payload(ev: dict[str, Any]) -> dict[str, Any]:
    """# 取出 goal 事件载荷（兼容 {raw} 包装）。Extract goal payload."""
    data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
    raw = data.get("raw") if isinstance(data.get("raw"), dict) else data
    if isinstance(raw.get("raw"), dict) and not raw.get("goal"):
        raw = raw["raw"]
    return raw if isinstance(raw, dict) else {}


def summarize_goal_todo(events: Any) -> dict[str, Any]:
    """# 汇总 goal/todo 摘要（兼容 DSH 原始事件与桥接投影）。Summarize goal/todo.

    返回 {"goal": dict|None, "todo": list[dict], "revision": str}。goal 事件支持
    goal.change/goal.changed（含 clear、blockedReason、roundsStarted）与
    goal.activation-changed；todo 取最后一次 todo.write 整表快照。revision 是 goal
    （id/revision/roundsStarted/phase/blocked/activation）与 todo（数量+摘要）的稳定联合串，
    便于 last_wake_goal_rev 判断是否有变化。
    """
    rows = _parse_event_rows(events) if isinstance(events, (list, tuple)) else []
    goal: dict[str, Any] | None = None
    todo: list[dict[str, Any]] = []
    for ev in rows:
        kind = _norm_type(ev.get("type"))
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        if kind in {"todo.write", "todo/write"}:
            raw_todos = data.get("todos")
            if isinstance(raw_todos, list):
                items: list[dict[str, Any]] = []
                for item in raw_todos:
                    if not isinstance(item, dict):
                        continue
                    content = str(item.get("content") or "").strip()
                    status = str(item.get("status") or "pending").strip().lower()
                    if not content:
                        continue
                    if status not in {"pending", "in_progress", "completed"}:
                        status = "pending"
                    items.append({"content": content, "status": status})
                todo = items
            continue
        if not kind.startswith("goal."):
            continue
        raw = _goal_payload(ev)
        if kind in {"goal.change", "goal.changed"}:
            change = raw.get("change") if isinstance(raw.get("change"), dict) else raw
            operation = str(change.get("operation") or raw.get("operation") or "").strip().lower()
            if operation == "clear":
                goal = None
                continue
            snap = change.get("goal") if isinstance(change.get("goal"), dict) else None
            if snap is None and isinstance(raw.get("goal"), dict):
                snap = raw.get("goal")
            if not isinstance(snap, dict):
                continue
            objective = str(snap.get("objective") or "").strip()
            if not objective:
                continue
            blocked_raw = snap.get("blockedReason")
            if blocked_raw is None:
                blocked_raw = change.get("blockedReason")
            if blocked_raw is None:
                blocked_raw = raw.get("blockedReason")
            blocked = blocked_raw if isinstance(blocked_raw, dict) else None
            blocked_text = (
                str(blocked_raw or "")
                if blocked_raw is not None and not isinstance(blocked_raw, dict)
                else ""
            )
            rounds_raw = change.get("roundsStarted")
            if rounds_raw is None:
                rounds_raw = snap.get("roundsStarted")
            if rounds_raw is None:
                rounds_raw = raw.get("roundsStarted")
            max_rounds_raw = snap.get("maxGoalRounds")
            if max_rounds_raw is None:
                max_rounds_raw = snap.get("max_goal_rounds")
            revision_raw = snap.get("revision")
            if revision_raw is None:
                revision_raw = raw.get("revision")
            goal = {
                "id": str(snap.get("id") or ""),
                "revision": int(_float(revision_raw)),
                "objective": _cap(objective, 2000),
                "phase": str(snap.get("phase") or "active"),
                "maxGoalRounds": int(_float(max_rounds_raw)),
                "roundsStarted": int(_float(rounds_raw)),
                "blockedCode": str(blocked.get("code") or "") if blocked else "",
                "blockedMessage": (str(blocked.get("message") or "") if blocked else blocked_text),
                "activation": str(snap.get("activation") or ""),
            }
        elif kind == "goal.activation-changed" and goal is not None:
            act = raw.get("goal") if isinstance(raw.get("goal"), dict) else None
            if act is None:
                goal["activation"] = ""
            else:
                act_id = str(act.get("id") or "")
                act_rev = int(_float(act.get("revision")))
                if (not act_id or act_id == goal.get("id")) and (
                    act.get("revision") is None or act_rev == int(goal.get("revision") or 0)
                ):
                    goal["activation"] = str(act.get("activation") or "")
    goal_rev = ""
    if goal is not None:
        goal_rev = (
            f"{goal.get('id') or '-'}@{int(goal.get('revision') or 0)}"
            f":r{int(goal.get('roundsStarted') or 0)}:{goal.get('phase') or ''}"
            f":{goal.get('blockedCode') or ''}:{goal.get('activation') or ''}"
        )
    todo_rev = ""
    if todo:
        digest = hashlib.sha1(
            json.dumps(todo, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()[:12]
        todo_rev = f"n{len(todo)}:{digest}"
    revision = "|".join(
        part
        for part in (
            f"goal={goal_rev}" if goal_rev else "",
            f"todo={todo_rev}" if todo_rev else "",
        )
        if part
    )
    return {"goal": goal, "todo": todo, "revision": revision}


# ---------- wake prompt ----------
def summarize_wait_result(kind: str, result: Any, *, expired: bool = False) -> str:
    """# 把等待触发结果压缩成一行中文摘要。Compact result summary."""
    data = _as_dict(result, {})
    if expired or data.get("timeout"):
        timeout_at = data.get("timeout_at")
        base = "等待超时"
        if timeout_at:
            base += "（" + _fmt_ts(timeout_at) + "）"
        return base
    if data.get("force"):
        return "人工立即唤醒"
    if kind == C.KIND_JOB:
        jobs = data.get("jobs") if isinstance(data.get("jobs"), list) else []
        parts = []
        for item in jobs[:10]:
            if not isinstance(item, dict):
                continue
            text = f"{item.get('id')}: {item.get('status') or 'settled'}"
            detail = str(item.get("output") or item.get("detail") or "").strip()
            if detail:
                text += "（" + _cap(detail, 160) + "）"
            parts.append(text)
        if parts:
            return "后台任务已结算：" + "；".join(parts)
    if kind == C.KIND_SUBAGENT:
        agents = data.get("agents") if isinstance(data.get("agents"), list) else []
        if agents:
            return "子代理已结束：" + "；".join(
                f"{a.get('id')}: {a.get('status')}" for a in agents[:10] if isinstance(a, dict)
            )
    if kind == C.KIND_FILE:
        return f"文件条件满足（{data.get('mode') or 'file'}）：{data.get('path') or ''}"
    if kind in {C.KIND_EVENT, C.KIND_CONFIRM}:
        if data.get("key"):
            return ("外部事件已到达：" if kind == C.KIND_EVENT else "人工确认已收到：") + str(
                data.get("key")
            )
    if kind == C.KIND_TIME and data.get("wake_at"):
        return "定时等待已到（" + _fmt_ts(data.get("wake_at")) + "）"
    if data.get("summary"):
        return str(data["summary"])
    if data:
        return _cap(json.dumps(data, ensure_ascii=False), 800)
    return "条件已满足"


def _todo_view(todo: Any) -> tuple[list[dict[str, Any]], str]:
    """# 归一化 todo 参数为列表。Normalize todo input."""
    if isinstance(todo, dict):
        raw = todo.get("todo", todo.get("todos"))
    else:
        raw = todo
    items: list[dict[str, Any]] = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, dict):
                content = str(item.get("content") or "").strip()
                status = str(item.get("status") or "pending").strip().lower()
            elif isinstance(item, str):
                content = item.strip()
                status = "pending"
            else:
                continue
            if not content:
                continue
            if status not in {"pending", "in_progress", "completed"}:
                status = "pending"
            items.append({"content": content, "status": status})
    counts = {"completed": 0, "in_progress": 0, "pending": 0}
    for item in items:
        counts[item["status"]] += 1
    summary = "已完成 {completed} / 进行中 {in_progress} / 待处理 {pending}".format(**counts)
    return items, summary


def _budget_lines(task: Any, now: float) -> list[str]:
    """# 生成预算/唤醒次数提示。Build budget hints."""
    lines: list[str] = []
    if not isinstance(task, dict) or not task:
        lines.append("- 时间预算：未提供任务记录（如任务配置了预算，以服务端状态为准）")
        lines.append(
            "- 需要更多时间：使用 h2longrun extend 申请加时；超上限会进入 needs_approval 等待人工批准。"
        )
        return lines
    budget_enabled = bool(task.get("budget_enabled"))
    deadline = _float(task.get("deadline_at"))
    base = _float(task.get("base_seconds"))
    extended = _float(task.get("extended_seconds"))
    extend_step = _float(task.get("extend_seconds") or C.DEFAULT_EXTEND_SECONDS)
    max_extend = _float(task.get("max_extend_seconds") or C.DEFAULT_MAX_EXTEND_SECONDS)
    if deadline > 0:
        remaining = deadline - now
        if remaining > 0:
            lines.append(
                "- 时间预算：剩余 "
                + _fmt_duration(remaining)
                + "（截止 "
                + _fmt_ts(deadline)
                + "）；已扩展 "
                + _fmt_duration(extended)
                + " / 上限 "
                + _fmt_duration(max_extend)
            )
        else:
            lines.append(
                "- 时间预算：已到/超过截止时间（超 "
                + _fmt_duration(abs(remaining))
                + "，截止 "
                + _fmt_ts(deadline)
                + "）；继续前需申请加时或等待人工批准"
            )
    elif budget_enabled:
        lines.append(
            "- 时间预算：已启用（base " + _fmt_duration(base) + "，未设置 deadline_at；可申请加时）"
        )
    else:
        lines.append("- 时间预算：未启用（不限制墙钟时间）")
    token_limit = int(_float(task.get("token_limit")))
    tokens_used = task.get("tokens_used")
    if tokens_used is None:
        tokens_used = 0
    tokens_used = int(_float(tokens_used))
    token_remaining = task.get("token_remaining")
    if token_limit > 0:
        if token_remaining is None:
            token_remaining = max(0, token_limit - tokens_used)
        lines.append(
            f"- Token 预算：已用 {tokens_used} / {token_limit}（剩余 {int(_float(token_remaining))}）"
        )
    elif tokens_used > 0:
        lines.append(f"- Token 已用：{tokens_used}（未设上限）")
    wakes = int(_float(task.get("wake_count")))
    max_wakes = int(_float(task.get("max_wakes")))
    if max_wakes > 0:
        lines.append(f"- 唤醒次数：{wakes} / {max_wakes}（本次唤醒后计数请以服务端为准）")
    else:
        lines.append(f"- 唤醒次数：{wakes}（未设上限）")
    if str(task.get("mode") or "") == "automation":
        lines.append(
            "- 自动化模式：加时走自动化扩展协议；预算超上限会进入 needs_approval 等待人工批准。"
        )
    lines.append(
        "- 需要更多时间：运行 h2longrun extend --seconds "
        + str(int(extend_step or 600))
        + " --reason '...'；超过加时上限会进入 needs_approval，等待人工批准。"
    )
    return lines


def build_wake_prompt(
    task: Any = None,
    wait: Any = None,
    checkpoint: Any = None,
    goal: Any = None,
    todo: Any = None,
    base: Any = "",
    *,
    result: Any = None,
    expired: bool | None = None,
    now: float | None = None,
    events: list[dict[str, Any]] | None = None,
) -> str:
    """# 生成中文长任务唤醒消息。Build the Chinese wake prompt.

    wait 可携带 result/status/expired；也可通过 result=/expired= 显式传入。goal 可传
    summarize_goal_todo() 的 summary dict（自动解包 goal/todo）；events 提供时自动摘要。
    base 作为基础上下文置于开头（可为字符串或含 text/prompt 的 dict）。
    """
    now_value = _float(now if now is not None else time.time(), time.time())
    wait_d = wait if isinstance(wait, dict) else {}
    spec = _spec(wait_d)
    kind = _norm_kind(wait_d.get("kind"))
    if isinstance(goal, dict) and "goal" in goal and ("todo" in goal or "revision" in goal):
        if todo is None:
            todo = goal.get("todo")
        goal = goal.get("goal")
    if events is not None and goal is None and todo is None:
        try:
            summary = summarize_goal_todo(events)
            goal = summary.get("goal")
            todo = summary.get("todo")
        except Exception:  # noqa: BLE001 - summary best effort
            pass
    goal_d = goal if isinstance(goal, dict) else None
    todo_items, todo_summary = _todo_view(todo)
    cp_d: dict[str, Any] | None = None
    if isinstance(checkpoint, dict):
        cp_d = checkpoint
    elif checkpoint not in (None, ""):
        cp_d = {"name": "", "content": str(checkpoint), "created_at": 0, "updated_at": 0}
    raw_result = result if result is not None else wait_d.get("result")
    result_d = _as_dict(raw_result, {})
    status = str(wait_d.get("status") or "").strip().lower()
    if expired is None:
        expired_flag = bool(
            wait_d.get("expired")
            or status == C.WAIT_EXPIRED
            or result_d.get("timeout")
            or result_d.get("triggered_by") == "timeout"
        )
    else:
        expired_flag = bool(expired)
    force = bool(spec.get("force_wake") or result_d.get("force"))
    result_text = summarize_wait_result(kind, result_d, expired=expired_flag)
    reason = str(wait_d.get("reason") or "").strip()
    label = _KIND_LABELS.get(kind, kind or "等待")
    wait_id = str(wait_d.get("id") or "")
    base_text = ""
    if isinstance(base, dict):
        base_text = str(
            base.get("text")
            or base.get("prompt")
            or base.get("content")
            or base.get("instructions")
            or ""
        )
    elif base not in (None, ""):
        base_text = str(base)
    base_text = base_text.strip()
    lines: list[str] = []
    if base_text:
        lines.extend([_cap(base_text, 4000), ""])
    header_state = "等待超时" if expired_flag else ("人工立即唤醒" if force else "等待条件已满足")
    lines.append("【h2agent 长任务唤醒】" + header_state)
    if reason:
        lines.append("等待原因：" + _cap(reason, C.MAX_REASON))
    lines.append(
        "等待类型："
        + label
        + "（"
        + (kind or "unknown")
        + "）"
        + ("；等待 ID：" + wait_id if wait_id else "")
    )
    lines.append("触发结果：" + result_text)
    if expired_flag and not wait_id:
        lines.append("提示：本次为超时兜底唤醒，请检查等待条件是否仍然有效，必要时重新登记 wait。")
    lines.append("")
    lines.append("## 最新检查点")
    if cp_d and (str(cp_d.get("content") or "").strip() or str(cp_d.get("name") or "").strip()):
        cp_name = str(cp_d.get("name") or "未命名")
        cp_time = _float(cp_d.get("updated_at") or cp_d.get("created_at"))
        lines.append("- 名称：" + cp_name + ("（" + _fmt_ts(cp_time) + "）" if cp_time > 0 else ""))
        lines.append(_cap(str(cp_d.get("content") or "").strip() or "（无正文）", 2000))
    else:
        lines.append("（暂无检查点；继续前请先写 checkpoint，便于中断恢复与接力。）")
    lines.append("")
    lines.append("## 目标与任务清单")
    if goal_d:
        lines.append("- 目标：" + _cap(goal_d.get("objective") or "", 800))
        phase = str(goal_d.get("phase") or "active")
        phase_label = {
            "active": "进行中",
            "paused": "已暂停",
            "blocked": "已阻塞",
            "complete": "已完成",
        }.get(phase, phase)
        rounds = int(_float(goal_d.get("roundsStarted")))
        max_rounds = int(_float(goal_d.get("maxGoalRounds")))
        meta = "阶段：" + phase_label
        if rounds or max_rounds:
            meta += "；轮次：" + (f"{rounds}/{max_rounds}" if max_rounds else str(rounds))
        if goal_d.get("activation"):
            meta += "；激活：" + str(goal_d.get("activation"))
        lines.append("- " + meta)
        if goal_d.get("blockedCode") or goal_d.get("blockedMessage"):
            lines.append(
                "- 阻塞："
                + (str(goal_d.get("blockedCode") or "") + ": " if goal_d.get("blockedCode") else "")
                + str(goal_d.get("blockedMessage") or "")
            )
    else:
        task_objective = ""
        if isinstance(task, dict):
            task_objective = str(task.get("objective") or "").strip()
        if task_objective:
            lines.append("- 目标：" + _cap(task_objective, 800) + "（未登记 DSH goal）")
        else:
            lines.append("- 目标：未登记（可用 update_goal 或 h2longrun wait --objective 设置）")
    if todo_items:
        lines.append("- 任务清单（" + todo_summary + "）：")
        for item in todo_items[:40]:
            mark = {"completed": "[x]", "in_progress": "[~]", "pending": "[ ]"}.get(
                item["status"], "[ ]"
            )
            lines.append("  " + mark + " " + _cap(item["content"], 240))
        if len(todo_items) > 40:
            lines.append(f"  … 其余 {len(todo_items) - 40} 项省略")
    else:
        lines.append("- 任务清单：无")
    lines.append("")
    lines.append("## 预算与唤醒")
    lines.extend(_budget_lines(task, now_value))
    lines.append("")
    lines.append("## 下一步提醒")
    lines.append(
        "- 不要轮询（poll）或用 bash sleep 等待条件；检查必要状态后继续推进任务。"
        "若仍需等待，登记 wait 后结束本轮，由调度器在条件满足或超时后唤醒。"
    )
    lines.append(
        "- 先 checkpoint 再 wait：每次进入等待或阶段收尾前，先执行 "
        "h2longrun checkpoint --name '...' --text '已完成 / 下一步 / 阻塞'，"
        "再登记 h2longrun wait ...；不要在没有检查点的情况下等待。"
    )
    lines.append("- 同一代理只保留一个活跃 wait，新 wait 会替换旧 wait；等待期间不产生模型调用。")
    lines.append(
        "- 任务完成时执行 h2longrun done --summary '...'，并确保产物与验证已完成；不要只回复自然语言而漏掉 done。"
    )
    return "\n".join(lines).strip() + "\n"
