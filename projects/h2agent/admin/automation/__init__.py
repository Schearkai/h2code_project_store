"""
# h2agent 自动化任务与调度器包入口 / h2agent automation package entry

原 admin/automation.py 按职责拆分为本包：constants（常量与限制）、models（AutomationBusy 与任务/运行公开
视图）、common（ctx 模块访问与时间/IO/进程辅助）、service（任务 CRUD/校验/运行历史/报告读取）、
scheduler（调度循环、单实例锁/状态、触发与运行线程）、runs（运行收尾、跳过记录与启动恢复）、report（报告
生成与落盘）、runner（默认 SessionService + Bridge 无人值守执行）。本入口只做 re-export，保持原模块的
公共/私有名称、调用方 API 与 ModuleLoader ref h2agent/admin/automation 不变。
Former admin/automation.py split into cohesive submodules: constants, models, common, service,
scheduler, runs, report and runner. This entry only re-exports the original public/private
module-level names so callers and the h2agent/admin/automation module ref keep working unchanged.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .common import _atomic_write as _atomic_write
from .common import _cap as _cap
from .common import _cron as _cron
from .common import _env_float as _env_float
from .common import _fmt_duration as _fmt_duration
from .common import _fmt_epoch as _fmt_epoch
from .common import _h2 as _h2
from .common import _home as _home
from .common import _int as _int
from .common import _now as _now
from .common import _one_line as _one_line
from .common import _owner_role as _owner_role
from .common import _pid_alive as _pid_alive
from .common import _read_json as _read_json
from .common import _safe_id as _safe_id
from .common import _sessions as _sessions
from .common import _store as _store
from .common import _workspaces as _workspaces
from .constants import (
    DEFAULT_EXTEND_SECONDS,
    DEFAULT_MAX_CONCURRENCY,
    DEFAULT_MAX_EXTEND_SECONDS,
    DEFAULT_RUNS_LIMIT,
    DEFAULT_STOP_GRACE_SECONDS,
    DEFAULT_TICK_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_TIMEZONE,
    FINAL_RUN_STATUSES,
    MAX_DESCRIPTION,
    MAX_EVENTS_READ,
    MAX_EXTEND_REQUEST_SECONDS,
    MAX_MODEL,
    MAX_NAME,
    MAX_PROMPT,
    MAX_REPORT_READ,
    MAX_RUNS_LIMIT,
    MIN_EXTEND_REQUEST_SECONDS,
    MIN_TRIGGER_GRACE_SECONDS,
    RUN_STATUSES,
    SESSION_MODES,
    TASK_COLUMNS,
)
from .models import AutomationBusy, run_public, task_public
from . import todo_sync as todo_sync
from .scheduler import _REGISTRY as _REGISTRY
from .scheduler import _REGISTRY_LOCK as _REGISTRY_LOCK
from .scheduler import CronScheduler
from .service import AutomationService

__all__ = [
    "AutomationBusy",
    "AutomationService",
    "Callable",
    "CronScheduler",
    "DEFAULT_EXTEND_SECONDS",
    "DEFAULT_MAX_CONCURRENCY",
    "DEFAULT_MAX_EXTEND_SECONDS",
    "DEFAULT_RUNS_LIMIT",
    "DEFAULT_STOP_GRACE_SECONDS",
    "DEFAULT_TICK_SECONDS",
    "DEFAULT_TIMEOUT_SECONDS",
    "DEFAULT_TIMEZONE",
    "FINAL_RUN_STATUSES",
    "MAX_DESCRIPTION",
    "MAX_EVENTS_READ",
    "MAX_EXTEND_REQUEST_SECONDS",
    "MAX_MODEL",
    "MAX_NAME",
    "MAX_PROMPT",
    "MAX_REPORT_READ",
    "MAX_RUNS_LIMIT",
    "MIN_EXTEND_REQUEST_SECONDS",
    "MIN_TRIGGER_GRACE_SECONDS",
    "Path",
    "RUN_STATUSES",
    "SESSION_MODES",
    "TASK_COLUMNS",
    "UTC",
    "ZoneInfo",
    "ZoneInfoNotFoundError",
    "datetime",
    "json",
    "os",
    "run_public",
    "task_public",
    "threading",
    "time",
    "uuid",
]
