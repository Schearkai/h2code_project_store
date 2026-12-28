"""
# h2agent 自动化调度循环与触发 / h2agent automation scheduler loop and triggering

实现 CronScheduler：默认 1s tick、全局并发 ≤2、每任务不重入、单实例锁/状态文件、超时自动加时/取消、到点
触发与 run-now；运行收尾/跳过/恢复、报告与默认 runner 分别由 runs/report/runner mixin 提供。
Implements CronScheduler: 1s tick, global concurrency <=2, per-task non-reentry, single-instance
lock/state file, timeout auto-extension/cancel, due triggers and run-now;
finalization/skips/recovery,
reports and the default runner are provided by the runs/report/runner mixins.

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
from typing import Any

from .common import (
    _atomic_write,
    _cap,
    _cron,
    _env_float,
    _env_nonneg_float,
    _h2,
    _int,
    _now,
    _owner_role,
    _pid_alive,
    _read_json,
    _safe_id,
    _store,
)
from .constants import (
    DEFAULT_EXTEND_SECONDS,
    DEFAULT_MAX_CONCURRENCY,
    DEFAULT_MAX_EXTEND_SECONDS,
    DEFAULT_STOP_GRACE_SECONDS,
    DEFAULT_TICK_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_TIMEZONE,
    MIN_TRIGGER_GRACE_SECONDS,
)
from .models import AutomationBusy
from .report import ReportMixin
from .runner import RunnerMixin
from .runs import RunsMixin

# Process-wide instance registry keyed by resolved .h2 path (plus a cross-process lock file).
_REGISTRY_LOCK = threading.RLock()
_REGISTRY: dict[str, CronScheduler] = {}


class CronScheduler(RunsMixin, ReportMixin, RunnerMixin):
    """# 内置 cron 调度器（线程循环/单实例锁/状态/无人值守执行/报告）。Built-in cron scheduler."""

    def __init__(
        self,
        *,
        tick_seconds: float | None = None,
        max_concurrency: int | None = None,
        timeout_seconds: float | None = None,
        extend_seconds: float | None = None,
        max_extend_seconds: float | None = None,
        runner: Callable[[Any, dict[str, Any], dict[str, Any]], Any] | None = None,
        clock: Callable[[], float] | None = None,
        stop_grace_seconds: float | None = None,
    ) -> None:
        """# 构造调度器（测试可注入 fake clock/runner 与短 tick/超时/加时参数）。Create a scheduler."""
        self.tick_seconds = float(
            tick_seconds
            if tick_seconds is not None
            else _env_float("H2AGENT_AUTOMATION_TICK", DEFAULT_TICK_SECONDS)
        )
        raw_concurrency = (
            max_concurrency
            if max_concurrency is not None
            else _int(os.environ.get("H2AGENT_AUTOMATION_CONCURRENCY") or DEFAULT_MAX_CONCURRENCY)
        )
        self.max_concurrency = max(1, int(raw_concurrency or DEFAULT_MAX_CONCURRENCY))
        self.timeout_seconds = float(
            timeout_seconds
            if timeout_seconds is not None
            else _env_float("H2AGENT_AUTOMATION_TIMEOUT", DEFAULT_TIMEOUT_SECONDS)
        )
        self.extend_seconds = max(
            0.0,
            float(
                extend_seconds
                if extend_seconds is not None
                else _env_nonneg_float("H2AGENT_AUTOMATION_EXTEND_SECONDS", DEFAULT_EXTEND_SECONDS)
            ),
        )
        self.max_extend_seconds = max(
            0.0,
            float(
                max_extend_seconds
                if max_extend_seconds is not None
                else _env_nonneg_float(
                    "H2AGENT_AUTOMATION_MAX_EXTEND_SECONDS", DEFAULT_MAX_EXTEND_SECONDS
                )
            ),
        )
        self.stop_grace_seconds = float(
            stop_grace_seconds if stop_grace_seconds is not None else DEFAULT_STOP_GRACE_SECONDS
        )
        self.runner = runner
        self.clock = clock or _now
        self._ctx: Any = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.RLock()
        self._active: dict[str, dict[str, Any]] = {}
        self._started_at = 0.0
        self._stopped_at = 0.0
        self._last_tick_at = 0.0
        self._stop_reason = ""
        self._last_error = ""
        self._recovered_interrupted = 0
        self._recovered_skipped = 0
        self._recovered_resumed = 0
        self._lock_token = ""
        self._lock_held = False

    # ---------- lifecycle / status ----------
    def is_running(self) -> bool:
        """# 调度循环是否正在运行。Whether the scheduler loop is running."""
        thread = self._thread
        return bool(thread is not None and thread.is_alive() and not self._stop_event.is_set())

    def active_task_ids(self) -> list[str]:
        """# 当前运行中的任务 id。Task ids with active runs."""
        with self._lock:
            return list(self._active.keys())

    def _write_lock(self, ctx: Any) -> str:
        """# 获取单实例锁文件；被其他存活进程占用时返回错误文本。Acquire the instance lock."""
        root = _h2(ctx) / "automations"
        root.mkdir(parents=True, exist_ok=True)
        path = root / "scheduler.lock"
        existing = _read_json(path, {})
        pid = _int(existing.get("pid"))
        if pid and pid != os.getpid() and _pid_alive(pid):
            return f"调度器单实例锁被占用（pid {pid}）；同一 .h2 只允许一个 h2agent 调度器"
        token = "sched-" + uuid.uuid4().hex[:12]
        payload = {
            "pid": os.getpid(),
            "token": token,
            "started_at": self.clock(),
            "h2": str(_h2(ctx)),
        }
        try:
            _atomic_write(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        except OSError as exc:
            return f"调度器锁文件写入失败：{type(exc).__name__}"
        self._lock_token = token
        self._lock_held = True
        return ""

    def _release_lock(self, ctx: Any) -> None:
        """# 释放单实例锁与进程内注册表。Release the instance lock and registry entry."""
        path = _h2(ctx) / "automations" / "scheduler.lock"
        if self._lock_token:
            existing = _read_json(path, {})
            if existing.get("token") == self._lock_token:
                try:
                    path.unlink()
                except OSError:
                    pass
        self._lock_held = False
        self._lock_token = ""
        with _REGISTRY_LOCK:
            if _REGISTRY.get(str(_h2(ctx))) is self:
                _REGISTRY.pop(str(_h2(ctx)), None)

    def start(self, ctx: Any) -> dict[str, Any]:
        """# 启动调度器（单实例锁 + 恢复中断/错过 + 线程循环）。Start the scheduler."""
        if self.is_running():
            return self.status(ctx)
        with _REGISTRY_LOCK:
            key = str(_h2(ctx))
            existing = _REGISTRY.get(key)
            if existing is not None and existing is not self and existing.is_running():
                self._last_error = "已有另一个自动化调度器在运行（单实例锁）"
                return self.status(ctx)
            lock_error = self._write_lock(ctx)
            if lock_error:
                self._last_error = lock_error
                return self.status(ctx)
            _REGISTRY[key] = self
        with self._lock:
            self._ctx = ctx
            self._stop_event.clear()
            self._stop_reason = ""
            self._started_at = self.clock()
            self._stopped_at = 0.0
            self._last_tick_at = 0.0
            self._last_error = ""
            self._recovered_interrupted = 0
            self._recovered_skipped = 0
            self._recovered_resumed = 0
            self._active.clear()
        try:
            self._recover(ctx)
        except Exception as exc:  # noqa: BLE001 - recovery failure must not block the loop
            self._last_error = f"启动恢复失败：{type(exc).__name__}: {_cap(exc, 200)}"
        thread = threading.Thread(target=self._loop, name="h2agent-automation", daemon=True)
        with self._lock:
            self._thread = thread
        thread.start()
        self._persist_state(ctx)
        return self.status(ctx)

    def stop(self, ctx: Any, *, reason: str = "stop") -> dict[str, Any]:
        """# 停止调度器：不再触发新任务；取消/等待运行中任务并写报告。Stop the scheduler."""
        with self._lock:
            if self._thread is None and not self._lock_held:
                return self.status(ctx)
            self._stop_reason = reason or "stop"
            self._stop_event.set()
            thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=max(2.0, self.tick_seconds + 1.5))
        with self._lock:
            active = list(self._active.items())
        suspend = reason == "project_stop"
        for _task_id, run_ctx in active:
            run_ctx["stop_requested"] = True
            if suspend:
                run_ctx["suspend_on_stop"] = True
            self._abort_run(run_ctx, "scheduler_stop")
        deadline = time.monotonic() + self.stop_grace_seconds
        for _task_id, run_ctx in active:
            run_thread = run_ctx.get("thread")
            remaining = max(0.05, deadline - time.monotonic())
            if isinstance(run_thread, threading.Thread) and run_thread.is_alive():
                run_thread.join(timeout=remaining)
        with self._lock:
            leftovers = list(self._active.items())
        for task_id, run_ctx in leftovers:
            if run_ctx.get("suspend_on_stop"):
                with self._lock:
                    self._active.pop(task_id, None)
                run_ctx["finalized"] = True
                continue
            try:
                self._finalize_abandoned(ctx, task_id, run_ctx)
            except Exception:  # noqa: BLE001 - stop must complete
                pass
        with self._lock:
            self._stopped_at = self.clock()
            self._thread = None
        self._release_lock(ctx)
        self._persist_state(ctx)
        return self.status(ctx)

    def status(self, ctx: Any = None) -> dict[str, Any]:
        """# 调度器状态（运行/并发/最近 tick/恢复计数/锁）。Scheduler status."""
        context = ctx if ctx is not None else self._ctx
        thread = self._thread
        with self._lock:
            now_mono = time.monotonic()
            active = [
                {
                    "task_id": task_id,
                    "run_id": run_ctx.get("run_id"),
                    "trigger": run_ctx.get("trigger"),
                    "started_at": float(run_ctx.get("started_at") or 0.0),
                    "elapsed_seconds": max(
                        0.0, now_mono - float(run_ctx.get("started_monotonic") or now_mono)
                    ),
                    "extended_seconds": float(run_ctx.get("extended_seconds") or 0.0),
                }
                for task_id, run_ctx in self._active.items()
            ]
            return {
                "running": bool(
                    thread is not None and thread.is_alive() and not self._stop_event.is_set()
                ),
                "thread_alive": bool(thread is not None and thread.is_alive()),
                "pid": os.getpid(),
                "started_at": self._started_at,
                "stopped_at": self._stopped_at,
                "last_tick_at": self._last_tick_at,
                "tick_seconds": self.tick_seconds,
                "max_concurrency": self.max_concurrency,
                "timeout_seconds": self.timeout_seconds,
                "extend_seconds": self.extend_seconds,
                "max_extend_seconds": self.max_extend_seconds,
                "active": active,
                "active_count": len(active),
                "stop_requested": self._stop_event.is_set(),
                "stop_reason": self._stop_reason,
                "lock_held": self._lock_held,
                "recovered_interrupted": self._recovered_interrupted,
                "recovered_skipped": self._recovered_skipped,
                "recovered_resumed": self._recovered_resumed,
                "last_error": self._last_error,
                "state_file": str(_h2(context) / "automations" / "scheduler.json")
                if context is not None
                else "",
                "next_tick_at": (self._last_tick_at + self.tick_seconds)
                if self._last_tick_at
                else 0.0,
            }

    def _persist_state(self, ctx: Any) -> None:
        """# 写调度器状态文件（失败不影响调度）。Persist scheduler state best-effort."""
        try:
            root = _h2(ctx) / "automations"
            root.mkdir(parents=True, exist_ok=True)
            with self._lock:
                active = [
                    {
                        "task_id": task_id,
                        "run_id": run_ctx.get("run_id"),
                        "trigger": run_ctx.get("trigger"),
                    }
                    for task_id, run_ctx in self._active.items()
                ]
                payload = {
                    "running": bool(self._thread is not None and self._thread.is_alive()),
                    "pid": os.getpid(),
                    "started_at": self._started_at,
                    "stopped_at": self._stopped_at,
                    "last_tick_at": self._last_tick_at,
                    "stop_requested": self._stop_event.is_set(),
                    "stop_reason": self._stop_reason,
                    "tick_seconds": self.tick_seconds,
                    "max_concurrency": self.max_concurrency,
                    "timeout_seconds": self.timeout_seconds,
                    "extend_seconds": self.extend_seconds,
                    "max_extend_seconds": self.max_extend_seconds,
                    "active_count": len(active),
                    "active": active,
                    "recovered_interrupted": self._recovered_interrupted,
                    "recovered_skipped": self._recovered_skipped,
                    "last_error": self._last_error,
                    "updated_at": self.clock(),
                }
            _atomic_write(
                root / "scheduler.json", json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
            )
        except Exception:  # noqa: BLE001 - state file is diagnostic only
            pass

    # ---------- loop / tick ----------
    def _loop(self) -> None:
        """# 调度线程主循环（默认 1s tick；停止事件可立即唤醒）。Scheduler loop."""
        ctx = self._ctx
        while not self._stop_event.is_set():
            try:
                self._tick(ctx)
            except Exception as exc:  # noqa: BLE001 - loop must survive bad ticks
                self._last_error = f"调度 tick 失败：{type(exc).__name__}: {_cap(exc, 200)}"
            try:
                self._persist_state(ctx)
            except Exception:  # noqa: BLE001 - diagnostics only
                pass
            self._stop_event.wait(self.tick_seconds)

    def _tick(self, ctx: Any) -> None:
        """# 单次 tick：超时检查 → 查找到点任务 → 触发/跳过。One scheduler tick."""
        now = float(self.clock())
        self._last_tick_at = now
        self._check_timeouts()
        rows = _store(ctx).query(
            ctx, "SELECT * FROM automations WHERE enabled = 1 ORDER BY created_at ASC", ()
        )
        for row in rows:
            if self._stop_event.is_set():
                break
            try:
                self._process_task(ctx, row, now)
            except Exception as exc:  # noqa: BLE001 - one bad task must not stop others
                self._last_error = (
                    f"任务 {row.get('id')} 调度失败：{type(exc).__name__}: {_cap(exc, 160)}"
                )

    def _check_timeouts(self) -> None:
        """# 超时监控：先消费 agent 加时申请；到点仍有活跃工作则自动加时，无活跃工作/达上限才取消。

        runner 与 scheduler 共用 run_ctx 的 timeout_seconds/deadline_monotonic/extended_seconds 等字段，
        避免任一侧到点误杀仍在执行的运行（包括自动加时与 agent 申请加时）。
        """
        with self._lock:
            active = [
                (task_id, run_ctx)
                for task_id, run_ctx in self._active.items()
                if not run_ctx.get("finalized") and not run_ctx.get("timed_out")
            ]
        ctx = self._ctx
        for _task_id, run_ctx in active:
            try:
                self._process_extension_request(ctx, run_ctx, source="scheduler")
            except Exception as exc:  # noqa: BLE001 - one bad request file must not stop ticks
                self._last_error = f"加时申请处理失败：{type(exc).__name__}: {_cap(exc, 160)}"
            if run_ctx.get("auto_retrying"):
                continue
            self._ensure_timeout_state(run_ctx)
            deadline = float(run_ctx.get("deadline_monotonic") or 0.0)
            if deadline <= 0.0:
                deadline = float(run_ctx.get("started_monotonic") or time.monotonic()) + float(
                    run_ctx.get("timeout_seconds") or self.timeout_seconds
                )
                run_ctx["deadline_monotonic"] = deadline
            if time.monotonic() <= deadline:
                continue
            try:
                self._handle_deadline(ctx, run_ctx, source="scheduler")
            except Exception as exc:  # noqa: BLE001 - one bad timeout must not stop other runs
                self._last_error = f"超时处理失败：{type(exc).__name__}: {_cap(exc, 160)}"

    def _abort_run(self, run_ctx: dict[str, Any], reason: str) -> None:
        """# 请求中止某次运行（设置取消事件并通知 runner 的取消回调）。Request run cancellation."""
        if not run_ctx.get("stop_reason"):
            run_ctx["stop_reason"] = reason
        run_ctx["cancel"].set()
        callback = run_ctx.get("cancel_cb")
        if callable(callback):
            try:
                callback(reason)
            except Exception:  # noqa: BLE001 - cancellation is best-effort
                pass

    def _process_task(self, ctx: Any, row: dict[str, Any], now: float) -> None:
        """# 处理单个任务：到点触发，错过/忙碌/并发满记录 skipped。Handle one task."""
        task_id = str(row["id"])
        try:
            expr = _cron(ctx).parse(row.get("cron"))
            tz_name = _cron(ctx).validate_timezone(row.get("timezone") or DEFAULT_TIMEZONE)
        except ValueError as exc:
            if str(row.get("last_status") or "") != "error":
                _store(ctx).execute(
                    ctx,
                    "UPDATE automations SET last_status = 'error', updated_at = ? WHERE id = ?",
                    (now, task_id),
                )
                self._last_error = f"任务 {task_id} cron/时区无效：{_cap(exc, 160)}"
            return
        due = float(row.get("next_run_at") or 0.0)
        if due <= 0.0:
            nxt = expr.next_after(now, tz_name)
            _store(ctx).execute(
                ctx,
                "UPDATE automations SET next_run_at = ?, updated_at = ? WHERE id = ?",
                (float(nxt) if nxt is not None else 0.0, now, task_id),
            )
            return
        if due > now:
            return
        grace = max(MIN_TRIGGER_GRACE_SECONDS, self.tick_seconds * 2.0)
        if now - due > grace:
            self._record_skipped(ctx, row, due, now, "错过触发槽位（不补跑）")
            return
        with self._lock:
            busy = task_id in self._active
            over_cap = len(self._active) >= self.max_concurrency
        if busy:
            self._record_skipped(ctx, row, due, now, "上一轮仍在运行，跳过本次触发")
            return
        if over_cap:
            self._record_skipped(
                ctx,
                row,
                due,
                now,
                f"全局并发已达上限（{self.max_concurrency}），跳过本次触发",
            )
            return
        self._trigger(ctx, row, trigger="schedule", now=now, due_slot=due)

    # ---------- triggering / run thread ----------
    def trigger_now(self, ctx: Any, task_row: dict[str, Any]) -> dict[str, Any]:
        """# 立即运行一次任务（不改排程；受不重入/全局并发约束）。Trigger a run now."""
        return self._trigger(ctx, dict(task_row), trigger="run-now", now=float(self.clock()))

    def _trigger(
        self,
        ctx: Any,
        task_row: dict[str, Any],
        *,
        trigger: str,
        now: float,
        due_slot: float | None = None,
    ) -> dict[str, Any]:
        """# 创建运行记录、占用并发槽并启动运行线程。Create a run and start its thread."""
        task = dict(task_row)
        task_id = str(task["id"])
        owner = str(task.get("owner") or "")
        expr = _cron(ctx).parse(task.get("cron"))
        tz_name = _cron(ctx).validate_timezone(task.get("timezone") or DEFAULT_TIMEZONE)
        next_run_at: float | None = None
        if trigger == "schedule":
            nxt = expr.next_after(now, tz_name)
            next_run_at = float(nxt) if nxt is not None else 0.0
        with self._lock:
            if task_id in self._active:
                raise AutomationBusy("任务正在运行，请等待完成或停止后再试")
            if len(self._active) >= self.max_concurrency:
                raise AutomationBusy(
                    f"当前自动化并发运行已达上限（{self.max_concurrency}），请稍后重试"
                )
            run_id = "run-" + uuid.uuid4().hex[:16]
            report_rel = f"automations/runs/{_safe_id(task_id)}/{_safe_id(run_id)}/report.md"
            now_mono = time.monotonic()
            run_ctx: dict[str, Any] = {
                "run_id": run_id,
                "task_id": task_id,
                "owner": owner,
                "trigger": trigger,
                "started_at": float(now),
                "started_monotonic": now_mono,
                "ended_at": 0.0,
                "cancel": threading.Event(),
                "stop_requested": False,
                "timed_out": False,
                "stop_reason": "",
                "cancel_cb": None,
                "session_id": "",
                "start_seq": None,
                "bridge_run_id": "",
                "timeout_seconds": self.timeout_seconds,
                "deadline_monotonic": now_mono + self.timeout_seconds,
                "extend_seconds": self.extend_seconds,
                "max_extend_seconds": self.max_extend_seconds,
                "extended_seconds": 0.0,
                "extensions": [],
                "timeout_message": "",
                "timeout_reason": "",
                "timeout_work": {},
                "notes": [],
                "result": None,
                "finalized": False,
                "report_rel": report_rel,
                "thread": None,
            }
            self._active[task_id] = run_ctx
        try:
            store = _store(ctx)
            store.execute(
                ctx,
                "INSERT INTO automation_runs(id, task_id, owner, session_id, status, trigger, "
                "started_at, ended_at, error, report) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (run_id, task_id, owner, "", "running", trigger, float(now), 0.0, "", report_rel),
            )
            if trigger == "schedule":
                store.execute(
                    ctx,
                    "UPDATE automations SET next_run_at = ?, last_run_at = ?, "
                    "last_status = 'running', updated_at = ? WHERE id = ?",
                    (
                        float(next_run_at) if next_run_at is not None else 0.0,
                        float(now),
                        float(now),
                        task_id,
                    ),
                )
            else:
                store.execute(
                    ctx,
                    "UPDATE automations SET last_run_at = ?, last_status = 'running', "
                    "updated_at = ? WHERE id = ?",
                    (float(now), float(now), task_id),
                )
            store.audit(
                ctx,
                owner,
                _owner_role(ctx, owner),
                "automation.run",
                task_id,
                run=run_id,
                trigger=trigger,
                schedule_slot=due_slot,
                unattended=True,
            )
        except Exception:
            with self._lock:
                self._active.pop(task_id, None)
            raise
        thread = threading.Thread(
            target=self._run_thread,
            args=(ctx, task, run_ctx),
            name=f"h2agent-auto-{_safe_id(task_id)[:16]}",
            daemon=True,
        )
        run_ctx["thread"] = thread
        thread.start()
        return {
            "run_id": run_id,
            "task_id": task_id,
            "trigger": trigger,
            "status": "running",
            "started_at": float(now),
        }

    def _run_thread(self, ctx: Any, task: dict[str, Any], run_ctx: dict[str, Any]) -> None:
        """# 运行线程：调用 runner（默认 Bridge 无人值守）并收尾写报告。Run thread entry."""
        result: dict[str, Any]
        try:
            if self.runner is not None:
                raw = self.runner(ctx, task, run_ctx)
            else:
                raw = self._execute_with_bridge(ctx, task, run_ctx)
            result = (
                raw
                if isinstance(raw, dict)
                else {
                    "status": "failed",
                    "error": "runner 返回无效结果",
                }
            )
        except Exception as exc:  # noqa: BLE001 - run boundary must always settle
            if run_ctx["cancel"].is_set():
                result = {
                    "status": "cancelled",
                    "error": _cap(run_ctx.get("stop_reason") or str(exc), 1200),
                }
            else:
                result = {"status": "failed", "error": _cap(str(exc), 1200)}
        run_ctx["result"] = result
        if run_ctx.get("suspend_on_stop") and str(result.get("status") or "") in {
            "cancelled",
            "interrupted",
        }:
            # 项目停止：保留 automation_runs=running 与任务会话运行态，重启后由 _recover 重新接管。
            with self._lock:
                self._active.pop(str(run_ctx.get("task_id") or task.get("id") or ""), None)
            run_ctx["finalized"] = True
            return
        try:
            self._finish_run(ctx, task, run_ctx, result)
        except Exception as exc:  # noqa: BLE001 - finalization must not crash the process
            self._last_error = f"运行收尾失败：{type(exc).__name__}: {_cap(exc, 160)}"
