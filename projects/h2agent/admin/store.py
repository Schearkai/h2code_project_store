"""
# h2agent SQLite 存储 / h2agent SQLite store

h2agent 的应用数据库助手：工作区、会话索引、会话事件、审批、提问、上传、审计与自动化表；SQLite WAL，
连接按操作创建，事务内使用全局锁保证事件序号连续。数据库位于 <project>/.h2/h2agent.sqlite3。
Application database helpers for h2agent: workspaces, session index, events, approvals, questions,
uploads, audit and automation tables; SQLite WAL, per-operation connections, and a process lock for
contiguous event sequence numbers. Database lives at <project>/.h2/h2agent.sqlite3.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'user',
    path TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    UNIQUE(owner, scope, path)
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    workspace_id TEXT NOT NULL DEFAULT '',
    workspace_path TEXT NOT NULL DEFAULT '',
    preset TEXT NOT NULL DEFAULT 'standard',
    permission TEXT NOT NULL DEFAULT 'workspace-write',
    provider TEXT NOT NULL DEFAULT 'deepseek',
    model TEXT NOT NULL DEFAULT 'deepseek-flash',
    reasoning TEXT NOT NULL DEFAULT 'off',
    team INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'idle',
    archived INTEGER NOT NULL DEFAULT 0,
    core_grant INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    last_event_at REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_sessions_owner ON sessions(owner, archived, updated_at);
CREATE TABLE IF NOT EXISTS session_events (
    session_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    type TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}',
    time REAL NOT NULL,
    PRIMARY KEY (session_id, seq)
);
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    owner TEXT NOT NULL,
    tool_name TEXT NOT NULL DEFAULT '',
    call_id TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT 'once',
    status TEXT NOT NULL DEFAULT 'pending',
    decision TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    decided_at REAL NOT NULL DEFAULT 0,
    decided_by TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_approvals_owner ON approvals(owner, status);
CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    owner TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    answer TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    decided_at REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS uploads (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    session_id TEXT NOT NULL DEFAULT '',
    filename TEXT NOT NULL DEFAULT '',
    mime TEXT NOT NULL DEFAULT 'application/octet-stream',
    size INTEGER NOT NULL DEFAULT 0,
    path TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL DEFAULT '',
    target TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS automations (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    name TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    cron TEXT NOT NULL,
    timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
    workspace_id TEXT NOT NULL DEFAULT '',
    workspace_path TEXT NOT NULL DEFAULT '',
    prompt TEXT NOT NULL DEFAULT '',
    preset TEXT NOT NULL DEFAULT 'standard',
    permission TEXT NOT NULL DEFAULT 'workspace-write',
    team INTEGER NOT NULL DEFAULT 0,
    session_mode TEXT NOT NULL DEFAULT 'new',
    session_id TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    reasoning TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    next_run_at REAL NOT NULL DEFAULT 0,
    last_run_at REAL NOT NULL DEFAULT 0,
    last_status TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_automations_owner ON automations(owner, created_at);
CREATE TABLE IF NOT EXISTS automation_runs (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    owner TEXT NOT NULL,
    session_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'running',
    trigger TEXT NOT NULL DEFAULT 'schedule',
    started_at REAL NOT NULL,
    ended_at REAL NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    report TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_automation_runs_task ON automation_runs(task_id, started_at);
CREATE INDEX IF NOT EXISTS idx_automation_runs_owner ON automation_runs(owner, started_at);
CREATE TABLE IF NOT EXISTS auto_resumes (
    session_id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user',
    reason TEXT NOT NULL DEFAULT 'timeout',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 6,
    started INTEGER NOT NULL DEFAULT 0,
    next_at REAL NOT NULL DEFAULT 0,
    deadline_at REAL NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    error_code TEXT NOT NULL DEFAULT '',
    unattended INTEGER NOT NULL DEFAULT 0,
    automation_run_id TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    run_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
"""


def now() -> float:
    """# 当前 Unix 时间戳。Current Unix timestamp."""
    return time.time()


def db_path(ctx: Any) -> Path:
    """# 数据库路径。Database path."""
    return Path(ctx.paths.project_dir) / ".h2" / "h2agent.sqlite3"


def connect(ctx: Any) -> sqlite3.Connection:
    """# 打开数据库连接（WAL + Row 工厂）。Open a DB connection (WAL + row factory)."""
    path = db_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


_TASK_COLUMNS: dict[str, str] = {
    "description": "TEXT NOT NULL DEFAULT ''",
    "next_run_at": "REAL NOT NULL DEFAULT 0",
    "last_run_at": "REAL NOT NULL DEFAULT 0",
    "last_status": "TEXT NOT NULL DEFAULT ''",
}


def _migrate(conn: sqlite3.Connection) -> None:
    """# 幂等补充 automations 新列（兼容 P1 旧库）。Idempotently add automation task columns."""
    existing = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(automations)").fetchall()
    }
    for name, ddl in _TASK_COLUMNS.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE automations ADD COLUMN {name} {ddl}")


def init(ctx: Any) -> None:
    """# 初始化数据库 schema 并幂等迁移自动化任务列。Initialize the schema and migrate."""
    with _LOCK:
        conn = connect(ctx)
        try:
            conn.executescript(SCHEMA)
            _migrate(conn)
            conn.commit()
        finally:
            conn.close()


def query(ctx: Any, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    """# 查询多行（dict）。Query rows as dicts."""
    with _LOCK:
        conn = connect(ctx)
        try:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()


def query_one(ctx: Any, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
    """# 查询单行。Query one row."""
    rows = query(ctx, sql, params)
    return rows[0] if rows else None


def execute(ctx: Any, sql: str, params: Iterable[Any] = ()) -> int:
    """# 执行写语句，返回 lastrowid。Execute a write statement, return lastrowid."""
    with _LOCK:
        conn = connect(ctx)
        try:
            cur = conn.execute(sql, tuple(params))
            conn.commit()
            return int(cur.lastrowid or 0)
        finally:
            conn.close()


def audit(ctx: Any, actor: str, role: str, action: str, target: str = "", **detail: Any) -> None:
    """# 写审计记录（detail 自动 JSON）。Write an audit row."""
    try:
        execute(
            ctx,
            "INSERT INTO audit(actor, role, action, target, detail, created_at) "
            "VALUES(?,?,?,?,?,?)",
            (actor, role, action, target, json.dumps(detail, ensure_ascii=False), now()),
        )
    except Exception:  # noqa: BLE001 - audit must not break the request
        pass


def append_event(
    ctx: Any, session_id: str, event_type: str, data: dict[str, Any] | None = None
) -> int:
    """# 追加会话事件（序号连续）并更新会话时间。Append a session event and bump timestamps.

    仅允许写入仍存在的会话行：会话删除后迟到的子代理/run 收尾事件直接丢弃，避免产生孤儿
    session_events（用户删除运行中会话后，旧子会话通知仍可能迟到）。返回 0 表示已丢弃。
    """
    with _LOCK:
        conn = connect(ctx)
        try:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute(
                "SELECT 1 FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if exists is None:
                conn.rollback()
                return 0
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 AS seq FROM session_events WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            seq = int(row["seq"])
            ts = now()
            conn.execute(
                "INSERT INTO session_events(session_id, seq, type, data, time) VALUES(?,?,?,?,?)",
                (session_id, seq, event_type, json.dumps(data or {}, ensure_ascii=False), ts),
            )
            conn.execute(
                "UPDATE sessions SET updated_at = ?, last_event_at = ? WHERE id = ?",
                (ts, ts, session_id),
            )
            conn.commit()
            return seq
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _event_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """# 行转事件字典（内部）。Convert rows to event dicts (internal)."""
    out: list[dict[str, Any]] = []
    for row in rows:
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            data = {}
        out.append({"seq": row["seq"], "type": row["type"], "data": data, "time": row["time"]})
    return out


def events_since(
    ctx: Any, session_id: str, after: int = 0, limit: int = 500
) -> list[dict[str, Any]]:
    """# 读取某序号之后的事件（升序）。Read events after a sequence number."""
    rows = query(
        ctx,
        "SELECT seq, type, data, time FROM session_events WHERE session_id = ? AND seq > ? "
        "ORDER BY seq ASC LIMIT ?",
        (session_id, after, limit),
    )
    return _event_items(rows)


def events_tail(
    ctx: Any, session_id: str, limit: int = 800, before: int | None = None
) -> list[dict[str, Any]]:
    """# 读取最近 N 条事件（升序；before 用于向前翻页）。Read newest events, optionally before seq."""
    if before is not None:
        rows = query(
            ctx,
            "SELECT seq, type, data, time FROM session_events WHERE session_id = ? AND seq < ? "
            "ORDER BY seq DESC LIMIT ?",
            (session_id, max(0, before), max(1, limit)),
        )
    else:
        rows = query(
            ctx,
            "SELECT seq, type, data, time FROM session_events WHERE session_id = ? "
            "ORDER BY seq DESC LIMIT ?",
            (session_id, max(1, limit)),
        )
    rows = list(rows)
    rows.reverse()
    return _event_items(rows)


def latest_event(
    ctx: Any, session_id: str, event_type: str
) -> dict[str, Any] | None:
    """# 读取指定类型的最新事件。Read the newest event of one type."""
    rows = query(
        ctx,
        "SELECT seq, type, data, time FROM session_events "
        "WHERE session_id = ? AND type = ? ORDER BY seq DESC LIMIT 1",
        (session_id, event_type),
    )
    items = _event_items(list(rows))
    return items[0] if items else None


def events_range(
    ctx: Any, session_id: str, start_seq: int, end_seq: int | None = None
) -> list[dict[str, Any]]:
    """# 读取 seq 区间事件（升序；end_seq 不含）。Read events in a seq range."""
    sql = (
        "SELECT seq, type, data, time FROM session_events WHERE session_id = ? AND seq >= ?"
    )
    params: list[Any] = [session_id, max(0, int(start_seq))]
    if end_seq is not None:
        sql += " AND seq < ?"
        params.append(max(0, int(end_seq)))
    sql += " ORDER BY seq"
    return _event_items(list(query(ctx, sql, tuple(params))))


def event_outline_rows(ctx: Any, session_id: str) -> list[dict[str, Any]]:
    """# 轮次摘要轻量行（只取轮次/提示/回复/错误字段）。Lightweight rows for turn outline."""
    sql = (
        "SELECT seq, type, time, CASE "
        "WHEN type = 'turn.start' THEN json_extract(data, '$.turn') "
        "WHEN type = 'user.message' THEN substr(json_extract(data, '$.text'), 1, 240) "
        "WHEN type = 'assistant.message' THEN substr(json_extract(data, '$.text'), 1, 320) "
        "WHEN type = 'run.error' THEN substr(json_extract(data, '$.message'), 1, 240) "
        "WHEN type = 'turn.end' THEN json_extract(data, '$.reason') "
        "ELSE NULL END AS v FROM session_events WHERE session_id = ? "
        "AND type IN ('turn.start', 'user.message', 'assistant.message', 'run.error', 'turn.end') "
        "ORDER BY seq"
    )
    try:
        rows = query(ctx, sql, (session_id,))
        return [
            {
                "seq": int(row["seq"]),
                "type": str(row["type"] or ""),
                "time": row["time"],
                "v": row["v"],
            }
            for row in rows
        ]
    except Exception:  # noqa: BLE001 - fallback when SQLite JSON1 is unavailable
        events = _event_items(
            list(
                query(
                    ctx,
                    "SELECT seq, type, data, time FROM session_events WHERE session_id = ? "
                    "ORDER BY seq",
                    (session_id,),
                )
            )
        )
        out: list[dict[str, Any]] = []
        for ev in events:
            typ = str(ev.get("type") or "")
            data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
            value: Any = None
            if typ == "turn.start":
                value = data.get("turn")
            elif typ in {"user.message", "assistant.message"}:
                value = data.get("text")
            elif typ == "run.error":
                value = data.get("message")
            elif typ == "turn.end":
                value = data.get("reason")
            out.append(
                {"seq": int(ev.get("seq") or 0), "type": typ, "time": ev.get("time"), "v": value}
            )
        return out


def count_events(ctx: Any, session_id: str) -> int:
    """# 会话事件总数。Count session events."""
    rows = query(
        ctx, "SELECT COUNT(*) AS n FROM session_events WHERE session_id = ?", (session_id,)
    )
    return int(rows[0]["n"]) if rows else 0


def copy_events(
    ctx: Any, dest_session_id: str, rows: list[dict[str, Any]]
) -> int:
    """# 批量复制事件行到新会话（保留 seq/type/data/time），更新 last_event_at。Copy events."""
    if not rows:
        return 0
    with _LOCK:
        conn = connect(ctx)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.executemany(
                "INSERT INTO session_events(session_id, seq, type, data, time) VALUES(?,?,?,?,?)",
                [
                    (
                        dest_session_id,
                        int(row["seq"]),
                        str(row["type"]),
                        str(row["data"]),
                        float(row["time"]),
                    )
                    for row in rows
                ],
            )
            last_time = max(float(row["time"]) for row in rows)
            conn.execute(
                "UPDATE sessions SET last_event_at = MAX(last_event_at, ?), "
                "updated_at = ? WHERE id = ?",
                (last_time, now(), dest_session_id),
            )
            conn.commit()
            return len(rows)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
