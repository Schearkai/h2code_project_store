"""
# h2agent 自动化公开视图与占用错误 / h2agent automation public views and busy error

定义 AutomationBusy 异常及任务/运行记录的对外字段映射（task_public/run_public），供 API 与服务层复用。
Defines the AutomationBusy error and the public field mappings for tasks/runs
(task_public/run_public).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from .common import _fmt_epoch
from .constants import DEFAULT_TIMEZONE


class AutomationBusy(RuntimeError):
    """# 任务/并发占用错误（API 映射为 409）。Busy/conflict error mapped to HTTP 409."""


def task_public(row: dict[str, Any], *, running: bool = False) -> dict[str, Any]:
    """# 任务对外字段（不含内部实现细节）。Public automation task fields."""
    tz_name = str(row.get("timezone") or DEFAULT_TIMEZONE)
    next_run = float(row.get("next_run_at") or 0.0)
    enabled = bool(row.get("enabled"))
    return {
        "id": row["id"],
        "owner": row["owner"],
        "name": row["name"],
        "description": str(row.get("description") or ""),
        "enabled": enabled,
        "cron": row["cron"],
        "timezone": tz_name,
        "workspace_id": str(row.get("workspace_id") or ""),
        "workspace_path": str(row.get("workspace_path") or ""),
        "prompt": str(row.get("prompt") or ""),
        "preset": str(row.get("preset") or "standard"),
        "permission": str(row.get("permission") or "workspace-write"),
        "team": bool(row.get("team")),
        "session_mode": str(row.get("session_mode") or "new"),
        "session_id": str(row.get("session_id") or ""),
        "model": str(row.get("model") or ""),
        "reasoning": str(row.get("reasoning") or ""),
        "next_run_at": next_run,
        "next_run_local": _fmt_epoch(next_run, tz_name) if enabled and next_run else "—",
        "last_run_at": float(row.get("last_run_at") or 0.0),
        "last_run_local": _fmt_epoch(float(row.get("last_run_at") or 0.0), tz_name),
        "last_status": str(row.get("last_status") or ""),
        "running": bool(running),
        "created_at": float(row.get("created_at") or 0.0),
        "updated_at": float(row.get("updated_at") or 0.0),
    }


def run_public(
    row: dict[str, Any], *, task_name: str = "", report_available: bool = False
) -> dict[str, Any]:
    """# 运行记录对外字段。Public automation run fields."""
    started = float(row.get("started_at") or 0.0)
    ended = float(row.get("ended_at") or 0.0)
    duration = max(0.0, ended - started) if ended else 0.0
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "task_name": task_name,
        "owner": row["owner"],
        "session_id": str(row.get("session_id") or ""),
        "status": str(row.get("status") or ""),
        "trigger": str(row.get("trigger") or "schedule"),
        "started_at": started,
        "ended_at": ended,
        "duration_seconds": round(duration, 3),
        "error": str(row.get("error") or ""),
        "report": str(row.get("report") or ""),
        "report_available": bool(report_available),
        "running": str(row.get("status") or "") == "running",
    }
