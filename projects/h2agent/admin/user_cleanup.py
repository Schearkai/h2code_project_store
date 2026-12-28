"""
# h2agent 已删除用户的数据清理 / Cleanup h2agent data for deleted accounts.

sys 删除用户后，h2agent 定期（启动时 + 每 5 秒）对照 sys 认证用户列表，清理已不存在的用户的
.h2 数据（用户目录/工作区/会话/上传/回收站）、SQLite 记录（h2agent.sqlite3）与学习队列。
只有成功读到认证用户列表且列表非空时才清理，避免认证模块异常时误删。system 账号同样以认证库为准。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import shutil
import sqlite3
import threading
from pathlib import Path
from typing import Any

# .h2/cache 是共享缓存目录（用户 HOME 缓存链接到此），不能按用户名清理；用户私有数据在 users/<user>。
_DIRS = ("users", "workspace", "sessions", "uploads", "trash", "logs")
_OWNER_TABLES = (
    "workspaces",
    "sessions",
    "approvals",
    "questions",
    "uploads",
    "automations",
    "automation_runs",
    "auto_resumes",
)


def _home(ctx: Any) -> Any:
    """# Home 单例。Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def auth_usernames(ctx: Any) -> set[str] | None:
    """# 认证库当前用户名；失败或空返回 None（表示不清理）。Current auth usernames or None."""
    try:
        auth = ctx.module.load_module("sys/admin/auth")
        rows = auth.list_users(ctx)
        names = {
            str(item.get("username") or item.get("user") or "").strip()
            for item in rows or []
            if isinstance(item, dict)
        }
        names.discard("")
        return names or None
    except Exception:  # noqa: BLE001 - auth unavailable must not trigger cleanup
        return None


def _clean_h2_db(path: Path, username: str) -> dict[str, int]:
    """# 清理 h2agent.sqlite3 中该用户的记录。Delete user rows in main DB."""
    removed: dict[str, int] = {}
    if not path.is_file():
        return removed
    conn = sqlite3.connect(path, timeout=15)
    try:
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "sessions" in tables:
            ids = [
                row[0] for row in conn.execute("SELECT id FROM sessions WHERE owner=?", (username,))
            ]
            if ids:
                marks = ",".join("?" for _ in ids)
                for lr_table in (
                    "longrun_waits", "longrun_checkpoints", "longrun_requests", "longrun_signals"
                ):
                    if lr_table in tables:
                        cur = conn.execute(
                            f"DELETE FROM {lr_table} WHERE session_id IN ({marks})", ids
                        )
                        removed[lr_table] = int(cur.rowcount)
                if "longrun_tasks" in tables:
                    cur = conn.execute(
                        f"DELETE FROM longrun_tasks WHERE session_id IN ({marks})", ids
                    )
                    removed["longrun_tasks"] = int(cur.rowcount)
            if ids and "session_events" in tables:
                marks = ",".join("?" for _ in ids)
                cur = conn.execute(f"DELETE FROM session_events WHERE session_id IN ({marks})", ids)
                removed["session_events"] = cur.rowcount
            cur = conn.execute("DELETE FROM sessions WHERE owner=?", (username,))
            removed["sessions"] = cur.rowcount
        for table in _OWNER_TABLES:
            if table not in tables or table == "sessions":
                continue
            cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            if "owner" not in cols:
                continue
            cur = conn.execute(f"DELETE FROM {table} WHERE owner=?", (username,))
            removed[table] = int(cur.rowcount)
        if "audit" in tables:
            cols = {row[1] for row in conn.execute("PRAGMA table_info(audit)")}
            if "actor" in cols:
                cur = conn.execute("DELETE FROM audit WHERE actor=?", (username,))
                removed["audit"] = int(cur.rowcount)
            if "target" in cols:
                conn.execute("DELETE FROM audit WHERE target=?", (username,))
        conn.commit()
    except sqlite3.Error:
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
    return removed


def _clean_learning_db(path: Path, username: str) -> dict[str, int]:
    """# 清理学习队列与已删除会话墓碑中的该用户记录。Delete user rows in learning DB."""
    removed: dict[str, int] = {}
    if not path.is_file():
        return removed
    conn = sqlite3.connect(path, timeout=15)
    try:
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        for table in ("learning_jobs", "deleted_sessions"):
            if table not in tables:
                continue
            cur = conn.execute(f"DELETE FROM {table} WHERE user=?", (username,))
            removed[table] = int(cur.rowcount)
        conn.commit()
    except sqlite3.Error:
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
    return removed


def cleanup_user(ctx: Any, username: str) -> dict[str, Any]:
    """# 清理单个用户的全部 h2agent 数据。Cleanup all h2agent data of one user."""
    name = str(username or "").strip()
    if not name or "/" in name or "\\" in name or name in {".", ".."}:
        raise ValueError("invalid username")
    home = _home(ctx)
    h2 = home.h2(ctx)
    report: dict[str, Any] = {"user": name, "dirs": [], "db": {}, "learning": {}}
    try:
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        close = getattr(bridge, "close_user_lanes", None)
        if callable(close):
            report["lanes_closed"] = int(close(ctx, name) or 0)
    except Exception:  # noqa: BLE001 - bridge best effort
        pass
    report["db"] = _clean_h2_db(h2 / "h2agent.sqlite3", name)
    report["learning"] = _clean_learning_db(h2 / "learning.sqlite3", name)
    for sub in _DIRS:
        path = h2 / sub / name
        try:
            if not path.exists():
                continue
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
            report["dirs"].append(str(path))
        except OSError as exc:
            report.setdefault("warnings", []).append(f"{sub}: {type(exc).__name__}")
    try:
        ctx.log.info(
            "h2agent user data cleaned",
            user=name,
            dirs=len(report["dirs"]),
            db=sum(report["db"].values()),
            learning=sum(report["learning"].values()),
        )
    except Exception:  # noqa: BLE001 - logging best effort
        pass
    return report


def _candidates(ctx: Any) -> set[str]:
    """# 可能残留用户数据的用户名集合。Candidate usernames present in h2agent data."""
    home = _home(ctx)
    h2 = home.h2(ctx)
    names: set[str] = set()
    for sub in _DIRS:
        directory = h2 / sub
        if not directory.is_dir():
            continue
        try:
            for item in directory.iterdir():
                if item.is_dir() and not item.name.startswith("."):
                    names.add(item.name)
        except OSError:
            continue
    for db_name, queries in (
        (
            "h2agent.sqlite3",
            ("SELECT DISTINCT owner FROM workspaces", "SELECT DISTINCT owner FROM sessions"),
        ),
        ("learning.sqlite3", ("SELECT DISTINCT user FROM learning_jobs",)),
    ):
        path = h2 / db_name
        if not path.is_file():
            continue
        try:
            conn = sqlite3.connect(path, timeout=5)
            try:
                for query in queries:
                    try:
                        for (value,) in conn.execute(query):
                            if value:
                                names.add(str(value))
                    except sqlite3.Error:
                        continue
            finally:
                conn.close()
        except sqlite3.Error:
            continue
    return names


def cleanup_orphans(ctx: Any) -> dict[str, Any]:
    """# 清理认证库中已不存在的用户数据。Cleanup orphan user data."""
    users = auth_usernames(ctx)
    if users is None:
        return {"ok": False, "reason": "auth_unavailable", "cleaned": []}
    candidates = _candidates(ctx)
    orphans = sorted(name for name in candidates if name not in users and not name.startswith("_"))
    cleaned: list[str] = []
    errors: list[str] = []
    for name in orphans:
        try:
            cleanup_user(ctx, name)
            cleaned.append(name)
        except Exception as exc:  # noqa: BLE001 - one user failure must not block others
            errors.append(name + ": " + type(exc).__name__)
    return {"ok": True, "checked": len(users), "cleaned": cleaned, "errors": errors}


def start_sweeper(ctx: Any, interval: float = 5.0) -> dict[str, Any]:
    """# 启动孤儿用户清理线程并立即清理一次。Start cleanup sweeper."""
    stop = threading.Event()

    def loop() -> None:
        while not stop.wait(max(1.0, float(interval))):
            try:
                cleanup_orphans(ctx)
            except Exception as exc:  # noqa: BLE001 - sweeper must survive
                try:
                    ctx.log.warning("h2agent user cleanup sweep failed", error=type(exc).__name__)
                except Exception:  # noqa: BLE001
                    pass

    try:
        cleanup_orphans(ctx)
    except Exception:  # noqa: BLE001 - startup cleanup best effort
        pass
    thread = threading.Thread(target=loop, name="h2agent-user-cleanup", daemon=True)
    thread.start()
    return {"thread": thread, "stop": stop}
