"""
# h2agent DSH 桥接 / h2agent DeepSeek Harness bridge

Bridge 是唯一 import deepseek_harness 的应用包（实际 SDK import 位于 bridge/lanes.py）：按 (user,
preset, provider, model, reasoning, workspace) 懒启动 DSH harness 泳道，运行会话回合、把事件投影到
h2agent 事件表、处理审批与用户提问、取消运行与关闭。默认使用真实 SDK；H2AGENT_FAKE_ENGINE=1 时使用
内置假引擎供 UI/接口测试（不联网、不需要 key/profile）。审批遵循“一次授权”；核心目标的会话级授权由
h2agent 自动以 allowed-once 应答。无人值守运行（start_run(unattended=True)）不挂起：非完全权限或核心
审批自动拒绝，danger-full-access 下非核心审批自动 allowed-once，并逐条写审批行/事件/审计；
用户提问直接取消，并提供 wait_session 等待运行结束；交互式运行行为保持不变。
Bridge 还按空闲 TTL 与 LRU 上限回收空闲泳道（运行中的泳道不会被关闭），避免多工作区/多模型会话不断
累积 DSH runtime 与 MCP 子进程；关闭项目时停止回收线程并关闭全部泳道。实现拆分为 helpers/config/
patches/lanes/queue/runs/agent_bridge/approvals/events/workspace 子模块，由 mixin 组合成 Bridge，并在
本模块重导出全部原有模块级名称与常量以保持调用方/测试兼容。
Bridge is the only app package importing deepseek_harness (the actual SDK import lives in
bridge/lanes.py): it lazily starts one DSH harness lane per (user, preset, provider, model,
reasoning, workspace), runs turns, projects events into h2agent's event table, handles
approvals/questions, cancellation and shutdown. Real SDK by default; H2AGENT_FAKE_ENGINE=1 uses a
deterministic fake engine for UI/API tests (no network/key/profile). Approvals are one-shot;
session-wide core grants are auto-answered as allowed-once by h2agent. Unattended runs never block:
non-core approvals are auto-allowed under danger-full-access, while core approvals and all other
security levels are auto-rejected; every decision writes approval rows, events and audits. User
questions are cancelled and wait_session waits for completion; interactive runs keep their behavior.
Bridge also reaps idle lanes by idle TTL and an LRU cap so workspace/model churn cannot accumulate
DSH runtimes and MCP child processes; project stop joins the reaper thread and closes every lane.
The implementation
is split into helpers/config/patches/lanes/queue/runs/agent_bridge/approvals/events/workspace
submodules composed into Bridge via mixins; every original module-level name and constant is
re-exported here for caller/test compatibility.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import threading
from typing import Any

from . import (
    agent_bridge,
    approvals,
    config,
    events,
    helpers,
    lanes,
    patches,
    queue,
    resume,
    runs,
    wake,
    workspace,
)
from .agent_bridge import AgentBridgeMixin
from .approvals import ApprovalsMixin
from .config import (
    _DEEPSEEK_FLASH_CAPABILITIES,
    _DEEPSEEK_MODEL_FALLBACKS,
    _OPENAI_FALLBACK_META,
    _OPENAI_REASONING_LEVELS,
    _RETRY_POLICY_MODES,
    _deepseek_model_patches,
    _entry_from_runtime,
    _fallback_meta,
    _model_entries,
    _openai_model_patches,
    _reasoning_efforts_for,
    _retry_policy_patch,
    _runtime_config_patches,
    _runtime_int,
)
from .events import (
    _GENERIC_EVENT_KEYS,
    _GENERIC_EVENT_RAW_LIMIT,
    _GENERIC_ROOT_EXACT,
    _GENERIC_ROOT_PREFIXES,
    EventsMixin,
    _blocks_images,
    _blocks_text,
    _context_injection,
    _event_args,
    _event_at_ms,
    _generic_event_payload,
    _is_generic_root_event,
    _stream_span,
    _thinking_text,
)
from .helpers import (
    AGENT_PROMPT_TIMEOUT,
    APPROVAL_TIMEOUT,
    LANE_IDLE_SECONDS,
    LANE_MAX,
    LANE_REAP_INTERVAL,
    MAX_TOOL_TEXT,
    QUESTION_TIMEOUT,
    REASONING_MAP,
    _cap,
    _env_positive_float,
    _env_positive_int,
    _free_loopback_port,
    _positive_int,
    _store,
    _uid,
    _within,
)
from .lanes import DeepSeekHarness, DeepSeekHarnessConfig, LanesMixin, _Lane
from .patches import PatchesMixin
from .queue import QueueMixin
from .resume import AutoResumeMixin
from .runs import RunsMixin
from .wake import WakeMixin
from .workspace import WorkspaceMixin


class Bridge(
    LanesMixin,
    PatchesMixin,
    QueueMixin,
    AutoResumeMixin,
    RunsMixin,
    AgentBridgeMixin,
    ApprovalsMixin,
    EventsMixin,
    WorkspaceMixin,
    WakeMixin,
):
    """# DSH 会话运行桥（单例）。DSH session execution bridge (singleton)."""

    def __init__(self) -> None:
        """# 初始化内存状态。Initialize in-memory state."""
        self._lock = threading.RLock()
        self._lanes: dict[tuple[Any, ...], _Lane] = {}
        self._running: dict[str, dict[str, Any]] = {}
        self._queued: dict[str, list[dict[str, Any]]] = {}
        self._draining: set[str] = set()
        self._approval_waiters: dict[str, dict[str, Any]] = {}
        self._question_waiters: dict[str, dict[str, Any]] = {}
        self._finished: dict[str, dict[str, Any]] = {}
        self._last_by_session: dict[str, str] = {}
        self._child_roots: dict[str, str] = {}
        self._resume_stop = threading.Event()
        self._resume_timers: dict[str, threading.Thread] = {}
        self._fake_fail_counts: dict[str, int] = {}
        self._ctx: Any = None
        self.lane_idle_seconds = _env_positive_float("H2AGENT_LANE_IDLE_SECONDS", LANE_IDLE_SECONDS)
        self.lane_max = _env_positive_int("H2AGENT_LANE_MAX", LANE_MAX)
        self.lane_reap_interval = _env_positive_float(
            "H2AGENT_LANE_REAP_INTERVAL", LANE_REAP_INTERVAL
        )
        self._lane_reaper_stop = threading.Event()
        self._lane_reaper: threading.Thread | None = None
