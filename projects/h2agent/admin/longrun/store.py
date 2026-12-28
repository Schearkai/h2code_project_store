"""
# h2agent 长任务持久化 / h2agent long-run persistence

在现有 h2agent.sqlite3 中维护 longrun_tasks / longrun_waits / longrun_checkpoints /
longrun_requests / longrun_signals 五张表；所有等待、检查点、预算与请求跨进程重启可恢复。
上层 scheduler/service 只通过本模块读写；CLI 只写请求文件，不直接改库。

Durable tables for long-run tasks, waits, checkpoints, request inbox and external signals.
Only scheduler/service write; CLI drops request files.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from . import constants as C

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS longrun_tasks (
        session_id TEXT PRIMARY KEY,
        owner TEXT NOT NULL DEFAULT '',
        role TEXT NOT NULL DEFAULT '',
        mode TEXT NOT NULL DEFAULT 'normal',
        status TEXT NOT NULL DEFAULT 'active',
        objective TEXT NOT NULL DEFAULT '',
        budget_enabled INTEGER NOT NULL DEFAULT 0,
        base_seconds REAL NOT NULL DEFAULT 0,
        extend_seconds REAL NOT NULL DEFAULT 600,
        max_extend_seconds REAL NOT NULL DEFAULT 3600,
        extended_seconds REAL NOT NULL DEFAULT 0,
        deadline_at REAL NOT NULL DEFAULT 0,
        token_limit INTEGER NOT NULL DEFAULT 0,
        tokens_used INTEGER NOT NULL DEFAULT 0,
        max_wakes INTEGER NOT NULL DEFAULT 200,
        wake_count INTEGER NOT NULL DEFAULT 0,
        no_progress_limit INTEGER NOT NULL DEFAULT 3,
        no_progress INTEGER NOT NULL DEFAULT 0,
        watchdog_max INTEGER NOT NULL DEFAULT 2,
        watchdog_count INTEGER NOT NULL DEFAULT 0,
        watchdog_ref TEXT NOT NULL DEFAULT '',
        hook_token TEXT NOT NULL DEFAULT '',
        pause_reason TEXT NOT NULL DEFAULT '',
        approval_reason TEXT NOT NULL DEFAULT '',
        last_progress_at REAL NOT NULL DEFAULT 0,
        last_wake_at REAL NOT NULL DEFAULT 0,
        last_wake_checkpoint_at REAL NOT NULL DEFAULT 0,
        last_wake_goal_rev TEXT NOT NULL DEFAULT '',
        metadata TEXT NOT NULL DEFAULT '{}',
        started_at REAL NOT NULL DEFAULT 0,
        updated_at REAL NOT NULL DEFAULT 0,
        completed_at REAL NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS longrun_waits (
        id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        agent_id TEXT NOT NULL DEFAULT '',
        kind TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        spec TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'waiting',
        origin TEXT NOT NULL DEFAULT 'agent',
        created_at REAL NOT NULL DEFAULT 0,
        wake_at REAL NOT NULL DEFAULT 0,
        timeout_at REAL NOT NULL DEFAULT 0,
        woken_at REAL NOT NULL DEFAULT 0,
        attempts INTEGER NOT NULL DEFAULT 0,
        error TEXT NOT NULL DEFAULT '',
        result TEXT NOT NULL DEFAULT '{}',
        updated_at REAL NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS longrun_checkpoints (
        id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        agent_id TEXT NOT NULL DEFAULT '',
        name TEXT NOT NULL DEFAULT '',
        content TEXT NOT NULL DEFAULT '',
        data TEXT NOT NULL DEFAULT '{}',
        created_at REAL NOT NULL DEFAULT 0,
        updated_at REAL NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS longrun_requests (
        id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        agent_id TEXT NOT NULL DEFAULT '',
        action TEXT NOT NULL,
        payload TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'pending',
        error TEXT NOT NULL DEFAULT '',
        result TEXT NOT NULL DEFAULT '{}',
        created_at REAL NOT NULL DEFAULT 0,
        processed_at REAL NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS longrun_signals (
        key TEXT PRIMARY KEY,
        session_id TEXT NOT NULL DEFAULT '',
        payload TEXT NOT NULL DEFAULT '{}',
        created_at REAL NOT NULL DEFAULT 0
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_longrun_waits_session ON longrun_waits(session_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_longrun_waits_status ON longrun_waits(status, wake_at)",
    "CREATE INDEX IF NOT EXISTS idx_longrun_waits_agent ON longrun_waits(agent_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_longrun_cp_session "
    "ON longrun_checkpoints(session_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_longrun_req_status ON longrun_requests(status, created_at)",
)


def _store(ctx: Any) -> Any:
    """# h2agent 主存储模块。Main h2agent store module."""
    return ctx.module.load_module("h2agent/admin/store")


def h2_dir(ctx: Any) -> Path:
    """# .h2 目录（通过 Home 单例）。The .h2 directory."""
    home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
    return Path(home.h2(ctx))


def db_path(ctx: Any) -> Path:
    """# h2agent 主数据库路径。h2agent SQLite path."""
    return h2_dir(ctx) / "h2agent.sqlite3"


def requests_root(ctx: Any) -> Path:
    """# 请求收件根目录。Request inbox root."""
    return h2_dir(ctx) / "longrun" / "requests"


def requests_dir(ctx: Any, session_id: str) -> Path:
    """# 某会话/代理的请求目录。Request dir for a session/agent."""
    return requests_root(ctx) / _safe_id(session_id or "_unknown")


def _safe_id(value: str) -> str:
    """# 清理路径/ID 字符。Sanitize an identifier."""
    text = str(value or "").strip()
    return "".join(ch for ch in text if ch.isalnum() or ch in "-_.")[:128] or "_unknown"


def ensure_schema(ctx: Any) -> None:
    """# 确保长任务表存在（幂等）。Ensure long-run tables exist."""
    store = _store(ctx)
    for sql in SCHEMA:
        store.execute(ctx, sql)


def new_id(prefix: str) -> str:
    """# 生成短 ID。Generate a short id."""
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def now() -> float:
    """# 当前时间戳（秒）。Current epoch seconds."""
    return time.time()


def _json(value: Any, fallback: Any = None) -> Any:
    """# 安全 JSON 解码。Safe JSON decode."""
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value) if value not in (None, "") else fallback
    except TypeError, ValueError:
        return fallback


def _dump(value: Any) -> str:
    """# 安全 JSON 编码。Safe JSON encode."""
    try:
        return json.dumps(value if value is not None else {}, ensure_ascii=False)
    except TypeError, ValueError:
        return "{}"


def _row_task(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """# 任务行解码（metadata 展开）。Decode task row."""
    if not row:
        return None
    out = dict(row)
    out["metadata"] = _json(out.get("metadata"), {}) or {}
    out["budget_enabled"] = bool(out.get("budget_enabled"))
    return out


def _row_wait(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """# 等待行解码。Decode wait row."""
    if not row:
        return None
    out = dict(row)
    out["spec"] = _json(out.get("spec"), {}) or {}
    out["result"] = _json(out.get("result"), {}) or {}
    return out


def _row_cp(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """# 检查点行解码。Decode checkpoint row."""
    if not row:
        return None
    out = dict(row)
    out["data"] = _json(out.get("data"), {}) or {}
    return out


# ---------- tasks ----------
def task_get(ctx: Any, session_id: str) -> dict[str, Any] | None:
    """# 读取任务。Read a task."""
    row = _store(ctx).query_one(
        ctx, "SELECT * FROM longrun_tasks WHERE session_id = ?", (str(session_id),)
    )
    return _row_task(row)


def task_ensure(
    ctx: Any,
    session_id: str,
    *,
    owner: str,
    role: str = "",
    mode: str = "normal",
    objective: str = "",
) -> dict[str, Any]:
    """# 确保任务存在；首次自动创建并采用默认预算（默认不限）。Ensure task exists."""
    ensure_schema(ctx)
    existing = task_get(ctx, session_id)
    if existing is not None:
        if objective and not existing.get("objective"):
            task_update(ctx, session_id, objective=str(objective)[: C.MAX_TEXT])
            existing["objective"] = str(objective)[: C.MAX_TEXT]
        return existing
    cfg = C.cfg()
    ts = now()
    token = uuid.uuid4().hex
    _store(ctx).execute(
        ctx,
        "INSERT OR IGNORE INTO longrun_tasks(session_id, owner, role, mode, status, objective, "
        "budget_enabled, base_seconds, extend_seconds, max_extend_seconds, extended_seconds, "
        "deadline_at, token_limit, tokens_used, max_wakes, wake_count, no_progress_limit, "
        "no_progress, watchdog_max, watchdog_count, watchdog_ref, hook_token, pause_reason, "
        "approval_reason, last_progress_at, last_wake_at, last_wake_checkpoint_at, "
        "last_wake_goal_rev, metadata, started_at, updated_at, completed_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            session_id,
            owner,
            role,
            mode,
            C.ACTIVE,
            str(objective or "")[: C.MAX_TEXT],
            1 if cfg["budget_seconds"] > 0 else 0,
            0.0,
            float(cfg["extend_seconds"]),
            float(cfg["max_extend_seconds"]),
            0.0,
            0.0,
            int(cfg["token_limit"]),
            0,
            int(cfg["max_wakes"]),
            0,
            int(cfg["no_progress_limit"]),
            0,
            int(cfg["watchdog_max"]),
            0,
            "",
            token,
            "",
            "",
            ts,
            0.0,
            0.0,
            "",
            "{}",
            ts,
            ts,
            0.0,
        ),
    )
    task = task_get(ctx, session_id)
    if task is None:
        raise RuntimeError("长任务创建失败")
    if mode == "automation":
        task_update(ctx, session_id, mode="automation")
        task["mode"] = "automation"
    return task


def task_update(ctx: Any, session_id: str, **fields: Any) -> dict[str, Any] | None:
    """# 更新任务字段（白名单）。Update allowed task fields."""
    allowed = {
        "owner",
        "role",
        "mode",
        "status",
        "objective",
        "budget_enabled",
        "base_seconds",
        "extend_seconds",
        "max_extend_seconds",
        "extended_seconds",
        "deadline_at",
        "token_limit",
        "tokens_used",
        "max_wakes",
        "wake_count",
        "no_progress_limit",
        "no_progress",
        "watchdog_max",
        "watchdog_count",
        "watchdog_ref",
        "hook_token",
        "pause_reason",
        "approval_reason",
        "last_progress_at",
        "last_wake_at",
        "last_wake_checkpoint_at",
        "last_wake_goal_rev",
        "metadata",
        "started_at",
        "updated_at",
        "completed_at",
    }
    sets: list[str] = []
    params: list[Any] = []
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key in {"budget_enabled"}:
            value = 1 if value else 0
        elif key == "metadata":
            value = _dump(value)
        sets.append(f"{key} = ?")
        params.append(value)
    if not sets:
        return task_get(ctx, session_id)
    sets.append("updated_at = ?")
    params.append(now())
    params.append(str(session_id))
    _store(ctx).execute(
        ctx, f"UPDATE longrun_tasks SET {', '.join(sets)} WHERE session_id = ?", tuple(params)
    )
    return task_get(ctx, session_id)


# ---------- waits ----------
def wait_insert(ctx: Any, wait: dict[str, Any]) -> dict[str, Any]:
    """# 新增等待。Insert a wait."""
    ensure_schema(ctx)
    ts = now()
    row = {
        "id": str(wait.get("id") or new_id("wait")),
        "session_id": str(wait.get("session_id") or ""),
        "agent_id": str(wait.get("agent_id") or ""),
        "kind": str(wait.get("kind") or C.KIND_TIME),
        "reason": str(wait.get("reason") or "")[: C.MAX_REASON],
        "spec": _dump(wait.get("spec") or {}),
        "status": str(wait.get("status") or C.WAIT_WAITING),
        "origin": str(wait.get("origin") or "agent"),
        "created_at": float(wait.get("created_at") or ts),
        "wake_at": float(wait.get("wake_at") or 0.0),
        "timeout_at": float(wait.get("timeout_at") or 0.0),
        "woken_at": float(wait.get("woken_at") or 0.0),
        "attempts": int(wait.get("attempts") or 0),
        "error": str(wait.get("error") or "")[:1000],
        "result": _dump(wait.get("result") or {}),
        "updated_at": ts,
    }
    _store(ctx).execute(
        ctx,
        "INSERT INTO longrun_waits(id, session_id, agent_id, kind, reason, spec, status, origin, "
        "created_at, wake_at, timeout_at, woken_at, attempts, error, result, updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        tuple(
            row[key]
            for key in (
                "id",
                "session_id",
                "agent_id",
                "kind",
                "reason",
                "spec",
                "status",
                "origin",
                "created_at",
                "wake_at",
                "timeout_at",
                "woken_at",
                "attempts",
                "error",
                "result",
                "updated_at",
            )
        ),
    )
    return wait_get(ctx, row["id"]) or row


def wait_get(ctx: Any, wait_id: str) -> dict[str, Any] | None:
    """# 读取等待。Read a wait."""
    row = _store(ctx).query_one(ctx, "SELECT * FROM longrun_waits WHERE id = ?", (str(wait_id),))
    return _row_wait(row)


def wait_update(ctx: Any, wait_id: str, **fields: Any) -> dict[str, Any] | None:
    """# 更新等待字段。Update wait fields."""
    allowed = {
        "agent_id",
        "kind",
        "reason",
        "spec",
        "status",
        "origin",
        "wake_at",
        "timeout_at",
        "woken_at",
        "attempts",
        "error",
        "result",
        "updated_at",
    }
    sets: list[str] = []
    params: list[Any] = []
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key in {"spec", "result"}:
            value = _dump(value)
        sets.append(f"{key} = ?")
        params.append(value)
    if not sets:
        return wait_get(ctx, wait_id)
    if "updated_at" not in fields:
        sets.append("updated_at = ?")
        params.append(now())
    params.append(str(wait_id))
    _store(ctx).execute(
        ctx, f"UPDATE longrun_waits SET {', '.join(sets)} WHERE id = ?", tuple(params)
    )
    return wait_get(ctx, wait_id)


def waits_list(
    ctx: Any, session_id: str | None = None, *, active: bool | None = None
) -> list[dict[str, Any]]:
    """# 列出等待（可按会话/活跃过滤）。List waits."""
    sql = "SELECT * FROM longrun_waits"
    clauses: list[str] = []
    params: list[Any] = []
    if session_id:
        clauses.append("session_id = ?")
        params.append(str(session_id))
    if active is True:
        clauses.append("status = ?")
        params.append(C.WAIT_WAITING)
    elif active is False:
        clauses.append("status != ?")
        params.append(C.WAIT_WAITING)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY created_at ASC, id ASC"
    return [_row_wait(row) for row in _store(ctx).query(ctx, sql, tuple(params)) if row]


def wait_cancel_active(
    ctx: Any,
    session_id: str,
    *,
    agent_id: str | None = None,
    status: str = C.WAIT_CANCELLED,
    reason: str = "",
) -> list[dict[str, Any]]:
    """# 取消某会话/代理的活跃等待。Cancel active waits."""
    rows = waits_list(ctx, session_id, active=True)
    changed: list[dict[str, Any]] = []
    for row in rows:
        if agent_id is not None and str(row.get("agent_id") or "") != str(agent_id):
            continue
        upd = {"status": status, "woken_at": now(), "error": reason[:1000]}
        got = wait_update(ctx, row["id"], **upd)
        if got:
            changed.append(got)
    return changed


# ---------- checkpoints ----------
def checkpoint_add(ctx: Any, cp: dict[str, Any]) -> dict[str, Any]:
    """# 新增检查点。Insert a checkpoint."""
    ensure_schema(ctx)
    ts = now()
    row = {
        "id": str(cp.get("id") or new_id("cp")),
        "session_id": str(cp.get("session_id") or ""),
        "agent_id": str(cp.get("agent_id") or ""),
        "name": str(cp.get("name") or "")[:200],
        "content": str(cp.get("content") or "")[: C.MAX_CHECKPOINT_CHARS],
        "data": _dump(cp.get("data") or {}),
        "created_at": float(cp.get("created_at") or ts),
        "updated_at": ts,
    }
    _store(ctx).execute(
        ctx,
        "INSERT INTO longrun_checkpoints(id, session_id, agent_id, name, content, data, "
        "created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
        tuple(
            row[key]
            for key in (
                "id",
                "session_id",
                "agent_id",
                "name",
                "content",
                "data",
                "created_at",
                "updated_at",
            )
        ),
    )
    return (
        _row_cp(
            _store(ctx).query_one(
                ctx, "SELECT * FROM longrun_checkpoints WHERE id = ?", (row["id"],)
            )
        )
        or row
    )


def checkpoints_list(ctx: Any, session_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
    """# 列出检查点（最新在前）。List checkpoints newest first."""
    rows = _store(ctx).query(
        ctx,
        "SELECT * FROM longrun_checkpoints WHERE session_id = ? "
        "ORDER BY created_at DESC, id DESC LIMIT ?",
        (str(session_id), max(1, min(int(limit or 50), 200))),
    )
    return [_row_cp(row) for row in rows if row]


def checkpoint_get(ctx: Any, cp_id: str) -> dict[str, Any] | None:
    """# 读取检查点。Read a checkpoint."""
    return _row_cp(
        _store(ctx).query_one(ctx, "SELECT * FROM longrun_checkpoints WHERE id = ?", (str(cp_id),))
    )


def checkpoint_delete(ctx: Any, session_id: str, cp_id: str) -> bool:
    """# 删除检查点。Delete a checkpoint."""
    count = _store(ctx).execute(
        ctx,
        "DELETE FROM longrun_checkpoints WHERE id = ? AND session_id = ?",
        (str(cp_id), str(session_id)),
    )
    return bool(count)


def checkpoints_prune(ctx: Any, session_id: str, *, keep: int = C.DEFAULT_MAX_CHECKPOINTS) -> int:
    """# 限制检查点数量，删除最旧的。Prune oldest checkpoints."""
    rows = _store(ctx).query(
        ctx,
        "SELECT id FROM longrun_checkpoints WHERE session_id = ? ORDER BY created_at DESC, id DESC",
        (str(session_id),),
    )
    extra = [row["id"] for row in rows[keep:]]
    removed = 0
    for cid in extra:
        if checkpoint_delete(ctx, session_id, cid):
            removed += 1
    return removed


# ---------- signals ----------
def signal_set(ctx: Any, key: str, *, session_id: str = "", payload: Any = None) -> dict[str, Any]:
    """# 写入外部信号。Store an external signal."""
    ensure_schema(ctx)
    clean = str(key or "").strip()[:200]
    if not clean:
        raise ValueError("signal key 不能为空")
    ts = now()
    _store(ctx).execute(
        ctx,
        "INSERT INTO longrun_signals(key, session_id, payload, created_at) VALUES(?,?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET session_id = excluded.session_id, "
        "payload = excluded.payload, created_at = excluded.created_at",
        (clean, str(session_id or ""), _dump(payload or {}), ts),
    )
    return {"key": clean, "session_id": str(session_id or ""), "at": ts}


def signal_get(ctx: Any, key: str) -> dict[str, Any] | None:
    """# 读取信号。Read a signal."""
    row = _store(ctx).query_one(
        ctx, "SELECT * FROM longrun_signals WHERE key = ?", (str(key or ""),)
    )
    if not row:
        return None
    out = dict(row)
    out["payload"] = _json(out.get("payload"), {}) or {}
    return out


def signal_delete(ctx: Any, key: str) -> None:
    """# 消费/删除信号。Consume a signal."""
    _store(ctx).execute(ctx, "DELETE FROM longrun_signals WHERE key = ?", (str(key or ""),))


# ---------- requests ----------
def request_record(ctx: Any, req: dict[str, Any]) -> bool:
    """# 幂等登记请求；返回是否新请求。Idempotently record a request."""
    ensure_schema(ctx)
    rid = str(req.get("id") or "")
    if not rid:
        return False
    existing = _store(ctx).query_one(ctx, "SELECT id FROM longrun_requests WHERE id = ?", (rid,))
    if existing is not None:
        return False
    _store(ctx).execute(
        ctx,
        "INSERT OR IGNORE INTO longrun_requests(id, session_id, agent_id, action, payload, "
        "status, error, result, created_at, processed_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            rid,
            str(req.get("session_id") or ""),
            str(req.get("agent_id") or ""),
            str(req.get("action") or ""),
            _dump(req.get("payload") or {}),
            "processing",
            "",
            "{}",
            float(req.get("created_at") or now()),
            0.0,
        ),
    )
    return True


def request_finish(
    ctx: Any,
    request_id: str,
    *,
    status: str = "done",
    error: str = "",
    result: Any = None,
) -> None:
    """# 完成请求登记。Finish a request record."""
    _store(ctx).execute(
        ctx,
        "UPDATE longrun_requests SET status = ?, error = ?, result = ?, processed_at = ? "
        "WHERE id = ?",
        (
            str(status),
            str(error or "")[:1000],
            _dump(result or {}),
            now(),
            str(request_id),
        ),
    )


# ---------- cleanup / maintenance ----------
def purge_session(ctx: Any, session_id: str) -> None:
    """# 删除会话的长任务数据。Purge a session's long-run data."""
    store = _store(ctx)
    for table in (
        "longrun_waits",
        "longrun_checkpoints",
        "longrun_requests",
        "longrun_tasks",
    ):
        try:
            store.execute(ctx, f"DELETE FROM {table} WHERE session_id = ?", (str(session_id),))
        except sqlite3.Error:
            pass


def purge_owner(ctx: Any, owner: str) -> None:
    """# 删除用户的全部长任务数据。Purge an owner's long-run data."""
    store = _store(ctx)
    try:
        rows = store.query(
            ctx, "SELECT session_id FROM longrun_tasks WHERE owner = ?", (str(owner),)
        )
        for row in rows:
            purge_session(ctx, str(row["session_id"]))
    except sqlite3.Error:
        pass
