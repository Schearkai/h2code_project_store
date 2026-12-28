"""
# h2agent 长任务运行时常量 / h2agent long-run runtime constants

集中定义长任务（等待/唤醒/预算/检查点/治理）的状态、限制、事件与默认配置；所有模块与 CLI
共享同一套语义，避免自动化与普通会话各写一份。超时/等待/预算均可通过环境变量覆盖。

Shared constants for h2agent long-run tasks: statuses, limits, events and defaults. Env overrides:
H2AGENT_LONGRUN_MAX_WAIT_SECONDS / H2AGENT_LONGRUN_EXTEND_SECONDS /
H2AGENT_LONGRUN_MAX_EXTEND_SECONDS / H2AGENT_LONGRUN_MAX_WAKES /
H2AGENT_LONGRUN_NO_PROGRESS_LIMIT / H2AGENT_LONGRUN_WATCHDOG_MAX /
H2AGENT_LONGRUN_NOTIFY_WEBHOOK / H2AGENT_LONGRUN_TICK_SECONDS.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os

# 任务状态 / Task statuses
ACTIVE = "active"
WAITING = "waiting"
PAUSED = "paused"
NEEDS_APPROVAL = "needs_approval"
STALLED = "stalled"
COMPLETED = "completed"
CANCELLED = "cancelled"
TASK_STATUSES = (ACTIVE, WAITING, PAUSED, NEEDS_APPROVAL, STALLED, COMPLETED, CANCELLED)
LIVE_STATUSES = (ACTIVE, WAITING, PAUSED, NEEDS_APPROVAL, STALLED)

# 等待状态 / Wait statuses
WAIT_WAITING = "waiting"
WAIT_WOKEN = "woken"
WAIT_CANCELLED = "cancelled"
WAIT_EXPIRED = "expired"
WAIT_SUPERSEDED = "superseded"
WAIT_STATUSES = (WAIT_WAITING, WAIT_WOKEN, WAIT_CANCELLED, WAIT_EXPIRED, WAIT_SUPERSEDED)

# 等待条件类型 / Wait kinds
KIND_TIME = "time"
KIND_JOB = "job"
KIND_SUBAGENT = "subagent"
KIND_FILE = "file"
KIND_EVENT = "event"
KIND_CONFIRM = "confirm"
WAIT_KINDS = (KIND_TIME, KIND_JOB, KIND_SUBAGENT, KIND_FILE, KIND_EVENT, KIND_CONFIRM)

# 请求动作 / Request actions
REQ_WAIT = "wait"
REQ_CHECKPOINT = "checkpoint"
REQ_DONE = "done"
REQ_EXTEND = "extend"
REQ_CANCEL = "cancel"
REQ_SIGNAL = "signal"
REQ_PAUSE = "pause"
REQ_RESUME = "resume"
REQUEST_ACTIONS = (
    REQ_WAIT,
    REQ_CHECKPOINT,
    REQ_DONE,
    REQ_EXTEND,
    REQ_CANCEL,
    REQ_SIGNAL,
    REQ_PAUSE,
    REQ_RESUME,
)

# 事件 / Event types (appended to session_events)
EV_WAIT = "longrun.wait"
EV_WAIT_CANCELLED = "longrun.wait.cancelled"
EV_WAKE = "longrun.wake"
EV_CHECKPOINT = "longrun.checkpoint"
EV_CHECKPOINT_DELETED = "longrun.checkpoint.deleted"
EV_TASK = "longrun.task"
EV_BUDGET = "longrun.budget"
EV_EXTEND = "longrun.extend"
EV_COMPLETED = "longrun.completed"
EV_CANCELLED = "longrun.cancelled"
EV_PAUSED = "longrun.paused"
EV_RESUMED = "longrun.resumed"
EV_NEEDS_APPROVAL = "longrun.needs_approval"
EV_STALLED = "longrun.stalled"
EV_WATCHDOG = "longrun.watchdog"
EV_REQUEST_ERROR = "longrun.request_error"
EV_SIGNAL = "longrun.signal"
EV_CONFIRM = "longrun.confirm"
EV_STARTED = "longrun.started"


def _env_float(name: str, default: float, minimum: float = 0.0, maximum: float = 1e9) -> float:
    """# 读取浮点环境变量并夹取范围。Read a bounded float env var."""
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        value = float(str(raw).strip())
    except TypeError, ValueError:
        return default
    if value != value:  # NaN
        return default
    return max(minimum, min(maximum, value))


def _env_int(name: str, default: int, minimum: int = 0, maximum: int = 1000000) -> int:
    """# 读取整数环境变量并夹取范围。Read a bounded int env var."""
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        value = int(float(str(raw).strip()))
    except TypeError, ValueError:
        return default
    return max(minimum, min(maximum, value))


# 默认值（秒）/ Defaults in seconds
DEFAULT_MAX_WAIT_SECONDS = _env_float(
    "H2AGENT_LONGRUN_MAX_WAIT_SECONDS", 7 * 86400.0, 1.0, 60 * 86400.0
)
DEFAULT_EXTEND_SECONDS = _env_float("H2AGENT_LONGRUN_EXTEND_SECONDS", 600.0, 1.0, 86400.0)
DEFAULT_MAX_EXTEND_SECONDS = _env_float(
    "H2AGENT_LONGRUN_MAX_EXTEND_SECONDS", 86400.0, 0.0, 30 * 86400.0
)
DEFAULT_BUDGET_SECONDS = _env_float("H2AGENT_LONGRUN_BUDGET_SECONDS", 0.0, 0.0, 60 * 86400.0)
DEFAULT_TOKEN_LIMIT = _env_int("H2AGENT_LONGRUN_TOKEN_LIMIT", 0, 0, 10**12)
DEFAULT_MAX_WAKES = _env_int("H2AGENT_LONGRUN_MAX_WAKES", 200, 1, 100000)
DEFAULT_NO_PROGRESS_LIMIT = _env_int("H2AGENT_LONGRUN_NO_PROGRESS_LIMIT", 3, 1, 100)
DEFAULT_WATCHDOG_MAX = _env_int("H2AGENT_LONGRUN_WATCHDOG_MAX", 2, 0, 20)
DEFAULT_MAX_CHECKPOINTS = _env_int("H2AGENT_LONGRUN_MAX_CHECKPOINTS", 100, 1, 1000)
DEFAULT_TICK_SECONDS = _env_float("H2AGENT_LONGRUN_TICK_SECONDS", 0.5, 0.1, 30.0)
DEFAULT_WAKE_GRACE_SECONDS = _env_float("H2AGENT_LONGRUN_WAKE_GRACE_SECONDS", 5.0, 0.0, 300.0)
DEFAULT_WATCHDOG_DELAY_SECONDS = _env_float(
    "H2AGENT_LONGRUN_WATCHDOG_DELAY_SECONDS", 3.0, 0.0, 3600.0
)
DEFAULT_WATCHDOG_LOOKBACK_SECONDS = _env_float(
    "H2AGENT_LONGRUN_WATCHDOG_LOOKBACK_SECONDS", 1800.0, 30.0, 7 * 86400.0
)
DEFAULT_HOOK_TTL_SECONDS = _env_float(
    "H2AGENT_LONGRUN_HOOK_TTL_SECONDS", 7 * 86400.0, 60.0, 90 * 86400.0
)

# 上限/安全 / Safety caps
MAX_TEXT = 20000
MAX_REASON = 2000
MAX_CHECKPOINT_CHARS = 20000
MAX_SPEC_JSON = 20000
MAX_EVENTS_SCAN = 4000

# 默认通知/外部 webhook（可选）/ Optional external notify webhook
NOTIFY_WEBHOOK = str(os.environ.get("H2AGENT_LONGRUN_NOTIFY_WEBHOOK") or "").strip()


def cfg() -> dict[str, float | int]:
    """# 当前配置快照（每次读取环境变量）。Current config snapshot."""
    return {
        "max_wait_seconds": DEFAULT_MAX_WAIT_SECONDS,
        "extend_seconds": DEFAULT_EXTEND_SECONDS,
        "max_extend_seconds": DEFAULT_MAX_EXTEND_SECONDS,
        "budget_seconds": DEFAULT_BUDGET_SECONDS,
        "token_limit": DEFAULT_TOKEN_LIMIT,
        "max_wakes": DEFAULT_MAX_WAKES,
        "no_progress_limit": DEFAULT_NO_PROGRESS_LIMIT,
        "watchdog_max": DEFAULT_WATCHDOG_MAX,
        "max_checkpoints": DEFAULT_MAX_CHECKPOINTS,
        "tick_seconds": DEFAULT_TICK_SECONDS,
        "wake_grace_seconds": DEFAULT_WAKE_GRACE_SECONDS,
        "watchdog_delay_seconds": DEFAULT_WATCHDOG_DELAY_SECONDS,
        "hook_ttl_seconds": DEFAULT_HOOK_TTL_SECONDS,
        "notify_webhook": NOTIFY_WEBHOOK,
    }
