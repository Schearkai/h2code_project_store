"""
# h2agent 自动化常量与限制 / h2agent automation constants and limits

集中定义调度器默认参数、字段长度限制、运行状态集合与任务表列，供服务层、调度器、报告与 runner 共用。
Centralises scheduler defaults, field limits, run statuses and task columns shared by the service,
scheduler, reports and runner.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

DEFAULT_TICK_SECONDS = 1.0
DEFAULT_MAX_CONCURRENCY = 2
DEFAULT_TIMEOUT_SECONDS = 1800.0
# 超时自动加时/agent 申请加时：增量、总上限与单次申请范围（秒；可用环境变量覆盖增量与总上限）。
DEFAULT_EXTEND_SECONDS = 600.0
DEFAULT_MAX_EXTEND_SECONDS = 3600.0
MIN_EXTEND_REQUEST_SECONDS = 60.0
MAX_EXTEND_REQUEST_SECONDS = 3600.0
DEFAULT_STOP_GRACE_SECONDS = 12.0
DEFAULT_TIMEZONE = "Asia/Shanghai"
DEFAULT_RUNS_LIMIT = 30
MAX_RUNS_LIMIT = 100
MAX_NAME = 80
MAX_DESCRIPTION = 2000
MAX_PROMPT = 16000
MAX_MODEL = 120
MAX_REPORT_READ = 300_000
MAX_EVENTS_READ = 4000
# Grace window for tick jitter: a slot that just passed still triggers; older slots are skipped.
MIN_TRIGGER_GRACE_SECONDS = 5.0
SESSION_MODES = ("new", "reuse")
RUN_STATUSES = ("running", "ok", "failed", "skipped", "timeout", "interrupted", "cancelled")
FINAL_RUN_STATUSES = ("ok", "failed", "skipped", "timeout", "interrupted", "cancelled")
TASK_COLUMNS = (
    "id",
    "owner",
    "name",
    "description",
    "enabled",
    "cron",
    "timezone",
    "workspace_id",
    "workspace_path",
    "prompt",
    "preset",
    "permission",
    "team",
    "session_mode",
    "session_id",
    "model",
    "reasoning",
    "next_run_at",
    "last_run_at",
    "last_status",
    "created_at",
    "updated_at",
)
