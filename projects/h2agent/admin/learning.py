"""
# h2agent 统一学习队列 / unified learning queue

记忆与技能学习共享一个 SQLite 持久化后台队列：会话结束后只记录一次任务，按
“记忆整理 → 技能提炼”顺序执行，成功后逐项记录进度，失败按指数退避重试；进程重启
会恢复未完成或中断的任务。同时负责技能使用统计、active-index 刷新和定期清理。

Durable per-user learning pipeline shared by memory and skill learning: enqueue once on
session end, extract memory first then skills, persist component progress, retry with backoff,
and recover interrupted work after restart.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

DB_FILE = "learning.sqlite3"
POLL_SECONDS = 1.0
MAX_ATTEMPTS = 4
RETRY_DELAYS_SECONDS = (15.0, 60.0, 180.0)
HISTORY_SECONDS = 14 * 86400.0
COMPONENTS = ("memory", "skill_learning")

# 自动化运行中常见的“遇到坑”信号：只用于决定是否提炼避坑经验，正常执行不触发学习。
_AUTOMATION_TROUBLE_RE = re.compile(
    r"(?i)(traceback|error:|exception|failed|failure|command not found|permission denied|"
    r"no such file|not found|exit code [1-9]|exit status [1-9]|timed out|timeout|denied|"
    r"失败|错误|异常|超时|拒绝|未找到|不存在|无法|重试|修复)"
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS learning_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user TEXT NOT NULL,
    session_id TEXT NOT NULL,
    digest TEXT NOT NULL,
    features TEXT NOT NULL DEFAULT '{}',
    done TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    available_at REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    started_at REAL NOT NULL DEFAULT 0,
    finished_at REAL NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_learning_jobs_key
    ON learning_jobs(user, session_id, digest);
CREATE INDEX IF NOT EXISTS idx_learning_jobs_queue
    ON learning_jobs(status, available_at, id);
CREATE TABLE IF NOT EXISTS deleted_sessions (
    user TEXT NOT NULL,
    session_id TEXT NOT NULL,
    deleted_at REAL NOT NULL,
    PRIMARY KEY (user, session_id)
);
"""

_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY: set[str] = set()
_WORKER_LOCK = threading.Lock()
_WAKE = threading.Event()
_STOP = threading.Event()
_WORKER: threading.Thread | None = None
_WORKER_CTX: Any = None


class _FatalJobError(Exception):
    """# 不可重试的学习任务错误。Non-retryable learning job error."""


def _now() -> float:
    """# 当前时间戳。Current timestamp."""
    return time.time()


def _home(ctx: Any) -> Any:
    """# h2agent Home 单例。h2agent Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _db_path(ctx: Any) -> Path:
    """# 学习队列数据库路径。Learning queue database path."""
    return Path(_home(ctx).h2(ctx)) / DB_FILE


def _connect(ctx: Any) -> sqlite3.Connection:
    """# 打开队列数据库（WAL + Row 工厂）。Open the queue database."""
    path = _db_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def _init(ctx: Any) -> None:
    """# 幂等初始化队列表。Idempotently initialize queue schema."""
    key = str(_db_path(ctx))
    if key in _SCHEMA_READY:
        return
    with _SCHEMA_LOCK:
        if key in _SCHEMA_READY:
            return
        conn = _connect(ctx)
        try:
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()
        _SCHEMA_READY.add(key)


def _json_dict(text: Any) -> dict[str, Any]:
    """# 读取 JSON 对象字段。Parse a JSON-object column."""
    try:
        data = json.loads(str(text or "{}"))
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _warn(ctx: Any, message: str, exc: BaseException | None = None) -> None:
    """# 写后台队列诊断日志，不向调用方抛出。Log queue diagnostics without raising."""
    log = getattr(ctx, "log", None)
    fn = getattr(log, "warning", None)
    if not callable(fn):
        return
    try:
        if exc is None:
            fn(message)
        else:
            fn(message, error=type(exc).__name__, detail=str(exc)[:200])
    except Exception:  # noqa: BLE001 - logging must not break sessions
        pass


def _reset_running(ctx: Any) -> int:
    """# 启动时把中断的 running 任务放回队列。Requeue interrupted jobs."""
    _init(ctx)
    conn = _connect(ctx)
    try:
        stamp = _now()
        cur = conn.execute(
            "UPDATE learning_jobs SET status='queued', available_at=?, updated_at=? "
            "WHERE status='running'",
            (stamp, stamp),
        )
        conn.commit()
        return int(cur.rowcount or 0)
    finally:
        conn.close()


def _prune_history(ctx: Any) -> None:
    """# 清理保留期已过的完成/失败任务。Prune expired finished jobs."""
    _init(ctx)
    conn = _connect(ctx)
    try:
        conn.execute(
            "DELETE FROM learning_jobs WHERE status IN ('done','failed') "
            "AND finished_at > 0 AND finished_at < ?",
            (_now() - HISTORY_SECONDS,),
        )
        conn.commit()
    finally:
        conn.close()


def _mark_session_deleted(ctx: Any, user: str, session_id: str) -> dict[str, Any]:
    """# 标记会话已删除并取消其学习任务。Mark a deleted session and cancel jobs."""
    _init(ctx)
    stamp = _now()
    conn = _connect(ctx)
    try:
        with conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS deleted_sessions ("
                "user TEXT NOT NULL, session_id TEXT NOT NULL, deleted_at REAL NOT NULL, "
                "PRIMARY KEY (user, session_id))"
            )
            conn.execute(
                "INSERT OR REPLACE INTO deleted_sessions(user, session_id, deleted_at) "
                "VALUES(?,?,?)",
                (user, session_id, stamp),
            )
            cur = conn.execute(
                "DELETE FROM learning_jobs WHERE user=? AND session_id=?",
                (user, session_id),
            )
        return {"marked": True, "cancelled_jobs": int(cur.rowcount or 0), "at": stamp}
    finally:
        conn.close()


def _session_deleted(ctx: Any, user: str, session_id: str) -> bool:
    """# 该会话是否已被删除。Whether the session is tombstoned."""
    _init(ctx)
    conn = _connect(ctx)
    try:
        try:
            row = conn.execute(
                "SELECT 1 FROM deleted_sessions WHERE user=? AND session_id=?",
                (user, session_id),
            ).fetchone()
        except sqlite3.OperationalError:
            return False
        return row is not None
    finally:
        conn.close()


def _forget_deleted_memory(ctx: Any, user: str, session_id: str) -> dict[str, Any]:
    """# 删除与已删除会话相关的记忆。Purge memory for a deleted session."""
    try:
        memory = ctx.module.load_module("h2agent/admin/memory")
        return dict(memory.forget_session(ctx, user, session_id) or {})
    except Exception as exc:  # noqa: BLE001 - cleanup must not kill the worker
        _warn(ctx, "learning deleted-session memory cleanup failed", exc)
        return {}


_EXPLICIT_REMEMBER_TOOL = "memory_remember"
_EXPLICIT_LEARN_TOOL = "learning_learn_now"
_EXPLICIT_INGEST_TOOL = "memory_ingest"


def _explicit_args(value: Any) -> dict[str, Any]:
    """# 解析工具参数 JSON 对象。Parse a tool-argument JSON object."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _learning_scope(value: Any, current: str = "") -> str:
    """# 规范化并合并显式学习范围。Normalize/merge explicit learning scopes."""
    text = str(value or "both").strip().lower()
    if text in {"memory", "skills", "both"}:
        scope = text
    elif text in {"skill", "skill_learning"}:
        scope = "skills"
    else:
        scope = "both"
    if not current or current == scope:
        return scope
    return "both"


def _explicit_learning_requests(ctx: Any, session_id: str) -> dict[str, Any]:
    """# 识别本轮会话中的显式学习工具调用。Scan current run for explicit learning tools."""
    empty: dict[str, Any] = {"remember": [], "learn": "", "ingest": []}
    try:
        store = ctx.module.load_module("h2agent/admin/store")
        tail = getattr(store, "events_tail", None)
        if not callable(tail):
            return empty
        events = list(tail(ctx, session_id, 4000) or [])
    except Exception as exc:  # noqa: BLE001 - explicit scan is best effort
        _warn(ctx, "explicit learning request scan failed", exc)
        return empty
    boundary = 0
    for index, event in enumerate(events):
        if str(event.get("type") or "") == "run.start":
            boundary = index + 1
    if boundary == 0:
        for index, event in enumerate(events):
            if str(event.get("type") or "") == "user.message":
                boundary = index + 1
    remembers: list[dict[str, str]] = []
    ingests: list[str] = []
    seen: set[tuple[str, str]] = set()
    scope = ""
    for event in events[boundary:]:
        if str(event.get("type") or "") != "tool.call":
            continue
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        name = str(data.get("name") or data.get("tool") or "").strip()
        if name not in {_EXPLICIT_REMEMBER_TOOL, _EXPLICIT_LEARN_TOOL, _EXPLICIT_INGEST_TOOL}:
            continue
        raw = data.get("arguments")
        if raw is None:
            raw = data.get("args")
        args = _explicit_args(raw)
        if name == _EXPLICIT_INGEST_TOOL:
            target = str(args.get("path") or args.get("dir") or args.get("file") or "").strip()
            if target and target not in ingests:
                ingests.append(target)
            continue
        if name == _EXPLICIT_LEARN_TOOL:
            value = args.get("scope") if "scope" in args else args.get("target")
            scope = _learning_scope(value or "both", scope)
            continue
        text = str(args.get("text") or "").strip()
        if not text:
            continue
        kind = str(args.get("kind") or "fact").strip().lower()
        if kind not in {"preference", "profile", "project", "fact"}:
            kind = "fact"
        key = (kind, text)
        if key in seen:
            continue
        seen.add(key)
        remembers.append({"text": text, "kind": kind})
    return {"remember": remembers, "learn": scope, "ingest": ingests}


def _document_ingest_paths(ctx: Any, session_id: str) -> list[str]:
    """# 扫描本轮用户消息中的 /ingest 命令或写入记忆路径。Scan current run for doc paths."""
    paths: list[str] = []
    try:
        store = ctx.module.load_module("h2agent/admin/store")
        events = list(store.events_tail(ctx, session_id, 4000) or [])
        memory = ctx.module.load_module("h2agent/admin/memory")
        documents = memory.documents
    except Exception:  # noqa: BLE001 - best effort
        return paths
    boundary = 0
    for index, event in enumerate(events):
        if str(event.get("type") or "") == "run.start":
            boundary = index + 1
    if boundary == 0:
        for index, event in enumerate(events):
            if str(event.get("type") or "") == "user.message":
                boundary = index + 1
    for event in events[boundary:]:
        if str(event.get("type") or "") != "user.message":
            continue
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        text = data.get("text") or data.get("content") or ""
        for item in documents.paths_from_message(str(text)):
            if item and item not in paths:
                paths.append(item)
    return paths


def _enqueue(
    ctx: Any, user: str, session_id: str, digest: str, features: dict[str, bool]
) -> dict[str, Any]:
    """# 持久化一个会话学习任务（同指纹幂等）。Persist a deduplicated session job."""
    _init(ctx)
    stamp = _now()
    conn = _connect(ctx)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id, status FROM learning_jobs WHERE user=? AND session_id=? AND digest=?",
            (user, session_id, digest),
        ).fetchone()
        if row is not None:
            conn.commit()
            status = str(row["status"])
            job_id = int(row["id"])
            if status == "done":
                return {
                    "accepted": False,
                    "queued": False,
                    "reason": "unchanged",
                    "job_id": job_id,
                }
            if status == "failed":
                return {
                    "accepted": False,
                    "queued": False,
                    "reason": "failed",
                    "job_id": job_id,
                }
            return {
                "accepted": True,
                "queued": False,
                "reason": "already_queued",
                "job_id": job_id,
            }
        cur = conn.execute(
            "INSERT INTO learning_jobs(user, session_id, digest, features, done, status, "
            "attempts, available_at, created_at, updated_at) "
            "VALUES(?,?,?,?,'{}','queued',0,?,?,?)",
            (
                user,
                session_id,
                digest,
                json.dumps(features, ensure_ascii=False, sort_keys=True),
                stamp,
                stamp,
                stamp,
            ),
        )
        job_id = int(cur.lastrowid or 0)
        conn.commit()
        return {
            "accepted": True,
            "queued": True,
            "reason": "queued",
            "job_id": job_id,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _claim_next(ctx: Any) -> dict[str, Any] | None:
    """# 领取一个到期任务。Claim the next due job."""
    _init(ctx)
    stamp = _now()
    conn = _connect(ctx)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM learning_jobs WHERE status='queued' AND available_at <= ? "
            "ORDER BY id LIMIT 1",
            (stamp,),
        ).fetchone()
        if row is None:
            conn.commit()
            return None
        conn.execute(
            "UPDATE learning_jobs SET status='running', attempts=attempts+1, "
            "started_at=?, updated_at=? WHERE id=?",
            (stamp, stamp, int(row["id"])),
        )
        conn.commit()
        job = dict(row)
        job["status"] = "running"
        job["attempts"] = int(job.get("attempts") or 0) + 1
        job["started_at"] = stamp
        job["updated_at"] = stamp
        return job
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _persist_done(ctx: Any, job_id: int, done: dict[str, bool]) -> None:
    """# 保存已完成的组件进度。Persist completed component progress."""
    _init(ctx)
    conn = _connect(ctx)
    try:
        with conn:
            conn.execute(
                "UPDATE learning_jobs SET done=?, updated_at=? WHERE id=?",
                (json.dumps(done, ensure_ascii=False, sort_keys=True), _now(), job_id),
            )
    finally:
        conn.close()


def _finish_done(ctx: Any, job_id: int, done: dict[str, bool]) -> None:
    """# 标记任务成功。Mark a job succeeded."""
    _init(ctx)
    stamp = _now()
    conn = _connect(ctx)
    try:
        with conn:
            conn.execute(
                "UPDATE learning_jobs SET status='done', done=?, finished_at=?, "
                "updated_at=?, last_error='' WHERE id=?",
                (
                    json.dumps(done, ensure_ascii=False, sort_keys=True),
                    stamp,
                    stamp,
                    job_id,
                ),
            )
    finally:
        conn.close()


def _fail_job(
    ctx: Any, job: dict[str, Any], message: str, *, retryable: bool
) -> dict[str, Any]:
    """# 记录任务失败并按策略重试。Record failure and schedule retry when allowed."""
    _init(ctx)
    stamp = _now()
    job_id = int(job["id"])
    attempts = int(job.get("attempts") or 0)
    final = not retryable or attempts >= MAX_ATTEMPTS
    if final:
        status = "failed"
        available_at = stamp
        finished_at = stamp
    else:
        index = min(max(attempts - 1, 0), len(RETRY_DELAYS_SECONDS) - 1)
        status = "queued"
        available_at = stamp + RETRY_DELAYS_SECONDS[index]
        finished_at = 0.0
    conn = _connect(ctx)
    try:
        with conn:
            conn.execute(
                "UPDATE learning_jobs SET status=?, available_at=?, finished_at=?, "
                "updated_at=?, last_error=? WHERE id=?",
                (
                    status,
                    available_at,
                    finished_at,
                    stamp,
                    str(message or "")[:500],
                    job_id,
                ),
            )
    finally:
        conn.close()
    if final:
        _warn(ctx, "learning job failed", RuntimeError(message))
    else:
        _warn(ctx, "learning job scheduled for retry")
    return {
        "job_id": job_id,
        "status": status,
        "attempts": attempts,
        "retry_after": available_at - stamp if not final else 0.0,
    }


def _error_skippable(component: str, exc: BaseException) -> bool:
    """# 会话级跳过错误（无用户消息/功能已关闭）不重试。Skip-only errors."""
    text = str(exc)
    if "未启用" in text:
        return True
    if component == "memory" and "没有用户消息" in text:
        return True
    return False


def _process_job(ctx: Any, job: dict[str, Any]) -> None:
    """# 顺序执行记忆与技能提炼，成功一项即持久化进度。Run components in order."""
    user = str(job["user"])
    session_id = str(job["session_id"])
    job_id = int(job["id"])
    features = _json_dict(job.get("features"))
    done = _json_dict(job.get("done"))
    manual = bool(features.get("manual"))
    memory_source = "manual" if manual else "learning"
    skill_source = "manual" if manual else "auto"
    if _session_deleted(ctx, user, session_id):
        _forget_deleted_memory(ctx, user, session_id)
        return
    long_built: dict[str, Any] | None = None
    pending = [name for name in COMPONENTS if features.get(name) and not done.get(name)]
    if features.get("long") and pending:
        try:
            memory_mod = ctx.module.load_module("h2agent/admin/memory")
            longctx = getattr(memory_mod, "longctx", None)
            if longctx is None:
                raise RuntimeError("longctx unavailable")
            long_built = longctx.build(ctx, user, session_id)
            if long_built is None:
                raise RuntimeError("longctx produced no transcript")
        except Exception as exc:  # noqa: BLE001 - let the queue retry long sessions
            _warn(ctx, "long-session rolling recap failed", exc)
            raise
        if _session_deleted(ctx, user, session_id):
            _forget_deleted_memory(ctx, user, session_id)
            return
    for component in COMPONENTS:
        if done.get(component):
            continue
        if _session_deleted(ctx, user, session_id):
            _forget_deleted_memory(ctx, user, session_id)
            return
        if not features.get(component):
            done[component] = True
            _persist_done(ctx, job_id, done)
            continue
        if component == "memory":
            memory = ctx.module.load_module("h2agent/admin/memory")
            if not memory.feature_enabled(ctx, user):
                done[component] = True
                _persist_done(ctx, job_id, done)
                continue
            try:
                if features.get("automation_lesson"):
                    memory.extract_automation_lesson(
                        ctx,
                        user,
                        session_id,
                        source="automation",
                        failed=bool(features.get("automation_failed")),
                    )
                elif long_built is None:
                    memory.extract_session(ctx, user, session_id, source=memory_source)
                else:
                    memory.extract_session(
                        ctx, user, session_id, source=memory_source, built=long_built
                    )
            except ValueError as exc:
                if not _error_skippable(component, exc):
                    raise _FatalJobError(str(exc)) from exc
                done[component] = True
                _persist_done(ctx, job_id, done)
                continue
        else:
            skills = ctx.module.load_module("h2agent/admin/skills_learn")
            if not skills.feature_enabled(ctx, user):
                done[component] = True
                _persist_done(ctx, job_id, done)
                continue
            try:
                if long_built is None:
                    skills.extract_session(ctx, user, session_id, source=skill_source)
                else:
                    skills.extract_session(
                        ctx, user, session_id, source=skill_source, built=long_built
                    )
            except ValueError as exc:
                if not _error_skippable(component, exc):
                    raise _FatalJobError(str(exc)) from exc
                done[component] = True
                _persist_done(ctx, job_id, done)
                continue
        if _session_deleted(ctx, user, session_id):
            _forget_deleted_memory(ctx, user, session_id)
            return
        done[component] = True
        _persist_done(ctx, job_id, done)
    _finish_done(ctx, job_id, done)


def _worker_loop() -> None:
    """# 后台队列工作线程。Background learning worker loop."""
    ctx = _WORKER_CTX
    while not _STOP.is_set():
        job: dict[str, Any] | None = None
        try:
            job = _claim_next(ctx)
        except Exception as exc:  # noqa: BLE001 - DB contention must not kill the worker
            _warn(ctx, "learning queue claim failed", exc)
        if job is None:
            _WAKE.wait(POLL_SECONDS)
            _WAKE.clear()
            continue
        try:
            _process_job(ctx, job)
        except _FatalJobError as exc:
            _fail_job(ctx, job, str(exc), retryable=False)
        except Exception as exc:  # noqa: BLE001 - retry transient extraction failures
            _fail_job(ctx, job, str(exc), retryable=True)


def start(ctx: Any) -> dict[str, Any]:
    """# 启动（或确认）学习队列工作线程并恢复中断任务。Start/recover worker."""
    global _WORKER, _WORKER_CTX
    with _WORKER_LOCK:
        if _WORKER is not None and _WORKER.is_alive():
            return {"running": True, "started": False, "recovered": 0}
        _init(ctx)
        recovered = _reset_running(ctx)
        try:
            _prune_history(ctx)
        except Exception as exc:  # noqa: BLE001 - history cleanup is best effort
            _warn(ctx, "learning history prune skipped", exc)
        _WORKER_CTX = ctx
        _STOP.clear()
        worker = threading.Thread(
            target=_worker_loop, name="h2agent-learning", daemon=True
        )
        _WORKER = worker
        worker.start()
        return {"running": True, "started": True, "recovered": recovered}


def shutdown() -> None:
    """# 停止学习工作线程（当前任务完成后退出）。Stop the learning worker."""
    _STOP.set()
    _WAKE.set()
    with _WORKER_LOCK:
        worker = _WORKER
    if worker is not None and worker.is_alive():
        worker.join(timeout=2.0)


def process_pending(ctx: Any, limit: int = 1) -> int:
    """# 同步处理若干排队任务（调试/测试用）。Process due jobs synchronously."""
    _init(ctx)
    count = 0
    for _ in range(max(0, int(limit))):
        job = _claim_next(ctx)
        if job is None:
            break
        try:
            _process_job(ctx, job)
        except _FatalJobError as exc:
            _fail_job(ctx, job, str(exc), retryable=False)
        except Exception as exc:  # noqa: BLE001 - mirror worker retry policy
            _fail_job(ctx, job, str(exc), retryable=True)
        count += 1
    return count


def _run_skill_housekeeping(ctx: Any, user: str, built: dict[str, Any]) -> None:
    """# 会话结束时的技能使用统计、索引刷新与定期休眠。Skill housekeeping."""
    skills = ctx.module.load_module("h2agent/admin/skills_learn")
    service = getattr(skills, "service", None)
    try:
        loader = getattr(service, "_skill_loads", None)
        recorder = getattr(service, "_record_uses", None)
        if callable(loader) and callable(recorder):
            recorder(ctx, user, loader(built))
    except Exception:  # noqa: BLE001 - usage accounting is best effort
        pass
    try:
        skills.write_active_index(ctx, user)
    except Exception:  # noqa: BLE001 - active index is best effort
        pass
    try:
        skills.prune_due(ctx, user)
    except Exception:  # noqa: BLE001 - prune is best effort
        pass


def _session_digest(built: dict[str, Any], features: dict[str, bool]) -> str:
    """# 会话内容 + 启用的学习组件指纹。Session + component digest."""
    payload = {
        "transcript": str(built.get("transcript") or ""),
        "last_seq": int(built.get("last_seq") or 0),
        "features": features,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _automation_trouble(built: dict[str, Any], failed: bool = False) -> bool:
    """# 自动化运行是否遇到坑（失败或工具报错/运行错误）。Whether an automation run hit trouble."""
    if failed:
        return True
    for tool in built.get("tool_calls") or []:
        if not isinstance(tool, dict):
            continue
        if _AUTOMATION_TROUBLE_RE.search(str(tool.get("result") or "")):
            return True
    return "[运行错误]" in str(built.get("transcript") or "")


def on_session_end(
    ctx: Any,
    user: str,
    session_id: str,
    *,
    reason: str = "stop",
    start_worker: bool = True,
    automation: bool = False,
    automation_failed: bool = False,
) -> dict[str, Any]:
    """# 会话结束：一次建转录→技能统计→入持久队列→按需启动工作线程。Session-end hook.

    自动化会话：正常成功执行不进入记忆/技能学习（避免几百次运行制造无用记录）；仅当运行
    失败或工具报错出现“坑/修复”信号时，入队提炼少量避坑经验（只写事实、不写会话摘要、不自动
    生成技能）。自动化会话中的显式 /remember、/ingest、/learn 仍按显式请求处理。
    """
    memory = None
    skills = None
    try:
        memory = ctx.module.load_module("h2agent/admin/memory")
    except Exception:  # noqa: BLE001 - memory module may be unavailable
        pass
    try:
        skills = ctx.module.load_module("h2agent/admin/skills_learn")
    except Exception:  # noqa: BLE001 - skills module may be unavailable
        pass
    if not session_id:
        return {"accepted": False, "reason": "no_session"}
    if str(reason or "") in {"session_delete", "delete"}:
        queue_info: dict[str, Any] = {}
        try:
            queue_info = _mark_session_deleted(ctx, user, session_id)
        except Exception as exc:  # noqa: BLE001 - queue cleanup best effort
            _warn(ctx, "learning session delete marker failed", exc)
            queue_info = {"error": type(exc).__name__}
        memory_info: dict[str, Any] = {}
        if memory is not None:
            try:
                memory_info = dict(memory.forget_session(ctx, user, session_id) or {})
            except Exception as exc:  # noqa: BLE001 - cleanup must not block session delete
                _warn(ctx, "learning memory delete cleanup failed", exc)
                memory_info = {"error": type(exc).__name__}
        return {
            "accepted": True,
            "mode": "session_delete",
            "session_id": session_id,
            "queue": queue_info,
            "memory": memory_info,
        }
    if _session_deleted(ctx, user, session_id):
        return {"accepted": False, "reason": "deleted"}
    if memory is not None:
        try:
            memory.cleanup_session(ctx, user, session_id)
        except Exception:  # noqa: BLE001 - cleanup must not block session end
            pass
    if memory is None or skills is None:
        return {"accepted": False, "reason": "unavailable"}
    try:
        memory_on = bool(memory.feature_enabled(ctx, user))
        skills_on = bool(skills.feature_enabled(ctx, user))
    except Exception:  # noqa: BLE001 - feature read errors must not break sessions
        return {"accepted": False, "reason": "features_error"}
    if not memory_on and not skills_on:
        return {"accepted": False, "reason": "disabled"}
    try:
        built = memory.transcript.build(ctx, session_id)
    except Exception as exc:  # noqa: BLE001 - transcript read is best effort
        _warn(ctx, "learning transcript build failed", exc)
        return {"accepted": False, "reason": "transcript_error"}
    if skills_on:
        _run_skill_housekeeping(ctx, user, built)
    explicit = _explicit_learning_requests(ctx, session_id)
    if memory_on:
        for item in explicit.get("remember") or []:
            try:
                memory.add_memory(
                    ctx,
                    user,
                    str(item.get("text") or ""),
                    kind=str(item.get("kind") or "fact"),
                )
            except Exception as exc:  # noqa: BLE001 - explicit save must not block learning
                _warn(ctx, "explicit memory save failed", exc)
        doc_paths = list(explicit.get("ingest") or [])
        for item in _document_ingest_paths(ctx, session_id):
            if item not in doc_paths:
                doc_paths.append(item)
        if doc_paths:
            try:
                role = "user"
                try:
                    auth = ctx.module.load_module("sys/admin/auth")
                    role = str((auth.get_user(ctx, user) or {}).get("role") or "user")
                except Exception:  # noqa: BLE001 - role fallback
                    pass
                doc_result = memory.ingest_documents(ctx, user, role, doc_paths)
                ctx.log.info(
                    "document memory ingested", user=user, paths=len(doc_paths),
                    documents=len(doc_result.get("documents") or []),
                    errors=len(doc_result.get("errors") or []),
                )
            except Exception as exc:  # noqa: BLE001 - document ingest must not block learning
                _warn(ctx, "document memory ingest failed", exc)
    explicit_scope = str(explicit.get("learn") or "")
    if automation and not explicit_scope:
        # 自动化会话不会走常规"整场会话摘要 + 自动技能"学习链路。
        if explicit.get("remember") or explicit.get("ingest"):
            return {
                "accepted": True,
                "mode": "automation_explicit",
                "reason": "explicit_only",
                "memory": bool(explicit.get("remember")),
                "skill_learning": False,
            }
        if not memory_on:
            return {"accepted": False, "reason": "automation_memory_disabled"}
        if not automation_failed and not _automation_trouble(built):
            return {"accepted": False, "reason": "automation_routine"}
        features: dict[str, bool] = {
            "memory": True,
            "automation_lesson": True,
            "automation_failed": bool(automation_failed),
        }
        digest = _session_digest(built, features)
        result = _enqueue(ctx, user, session_id, digest, features)
        if start_worker and result.get("accepted"):
            try:
                start(ctx)
            except Exception as exc:  # noqa: BLE001 - queue remains durable if worker start fails
                _warn(ctx, "learning worker start failed", exc)
        result["memory"] = True
        result["skill_learning"] = False
        result["automation_lesson"] = True
        return result
    memory_eligible = memory_on and int(built.get("user_messages") or 0) > 0
    skill_eligible = False
    if skills_on:
        try:
            skill_eligible = bool(
                skills.service._eligible(
                    built, min_tools=int(skills.constants.MIN_TOOL_CALLS)
                )
            )
        except Exception as exc:  # noqa: BLE001 - eligibility read is best effort
            _warn(ctx, "learning skill eligibility check failed", exc)
    if explicit_scope in {"memory", "both"} and memory_on:
        memory_eligible = True
    if explicit_scope in {"skills", "both"} and skills_on:
        skill_eligible = True
    if not memory_eligible and not skill_eligible:
        return {"accepted": False, "reason": "not_eligible"}
    features: dict[str, bool] = {
        "memory": memory_eligible,
        "skill_learning": skill_eligible,
    }
    if explicit_scope:
        features["manual"] = True
    if built.get("truncated"):
        features["long"] = True
    digest = _session_digest(built, features)
    result = _enqueue(ctx, user, session_id, digest, features)
    if start_worker and result.get("accepted"):
        try:
            start(ctx)
        except Exception as exc:  # noqa: BLE001 - queue remains durable if worker start fails
            _warn(ctx, "learning worker start failed", exc)
    result["memory"] = memory_eligible
    result["skill_learning"] = skill_eligible
    return result
