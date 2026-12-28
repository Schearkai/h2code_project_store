"""
# h2agent 长任务运行时 / h2agent long-run runtime

通用长任务能力：持久等待/唤醒、检查点、时间与 token 预算、自助加时、人工确认、无进展停滞、
后台工作 watchdog。供所有会话（含开发会话、自动化）使用；与自动化 runner 的既有超时/加时
协议兼容，CLI 会按会话是否有运行中的自动化运行自动路由。

注意：h2code 模块加载器只在加载目录包（ref 为 h2agent/admin/longrun）时支持相对导入；调度器/
服务/API/补丁必须加载本包并访问其属性，不能直接 load_module 子文件。

General long-run runtime: durable waits/wakes, checkpoints, time/token budgets, self-extension,
human confirmation, no-progress stall detection and background-work watchdog.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from . import cli as cli
from . import constants as constants
from . import guidance as guidance
from . import scheduler as scheduler
from . import service as service
from . import store as store

try:  # 可选子模块（由并行任务落地；缺失时调度器有基础兜底）
    from . import waits as waits
except Exception:  # noqa: BLE001 - optional module
    waits = None  # type: ignore[assignment]
try:
    from . import budget as budget
except Exception:  # noqa: BLE001 - optional module
    budget = None  # type: ignore[assignment]
try:
    from . import watchdog as watchdog
except Exception:  # noqa: BLE001 - optional module
    watchdog = None  # type: ignore[assignment]

from .scheduler import LongRunScheduler as LongRunScheduler
from .scheduler import get_scheduler as get_scheduler

__all__ = [
    "constants",
    "store",
    "waits",
    "budget",
    "watchdog",
    "service",
    "scheduler",
    "cli",
    "guidance",
    "LongRunScheduler",
    "get_scheduler",
]
