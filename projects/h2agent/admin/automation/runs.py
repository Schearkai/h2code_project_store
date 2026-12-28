"""
# h2agent 自动化运行收尾、跳过与恢复 / h2agent automation run finalization, skips and recovery

实现运行结束/中断收尾、跳过槽位记录（不补跑）与启动恢复（中断 running、补算/跳过槽位），由
CronScheduler 通过 RunsMixin 调用。
Run finalization/interruption, skipped-slot bookkeeping (no catch-up) and startup recovery,
invoked by CronScheduler through RunsMixin.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any

from .common import (
    _cap,
    _cron,
    _extension_request_path,
    _fmt_epoch,
    _one_line,
    _owner_role,
    _store,
    _timeout_error_text,
)
from .constants import DEFAULT_TIMEZONE, FINAL_RUN_STATUSES


class RunsMixin:
    """# 运行收尾、跳过记录与启动恢复 / Run finalization, skipped bookkeeping and recovery."""

    # ---------- run finalization / skipped slots ----------
    def _finalize_abandoned(self, ctx: Any, task_id: str, run_ctx: dict[str, Any]) -> None:
        """# 停止时仍未结束的运行：标记 interrupted 并兜底写报告。Finalize an abandoned run."""
        run_ctx["stop_requested"] = True
        run_ctx["cancel"].set()
        task_row = _store(ctx).query_one(ctx, "SELECT * FROM automations WHERE id = ?", (task_id,))
        if task_row is None:
            task_row = {"id": task_id, "owner": "", "name": "（任务已删除）"}
        self._finish_run(
            ctx,
            task_row,
            run_ctx,
            {"status": "interrupted", "error": "调度器停止，运行被中断"},
        )

    def _finish_run(
        self,
        ctx: Any,
        task_row: dict[str, Any],
        run_ctx: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        """# 收尾：归一化状态、生成报告、更新运行历史与任务最近状态。Finalize a run."""
        task_id = str(run_ctx.get("task_id") or task_row.get("id") or "")
        with self._lock:
            if run_ctx.get("finalized"):
                return
            run_ctx["finalized"] = True
            self._active.pop(task_id, None)
        # 运行已收尾：清理该 run 尚未消费的加时申请文件，避免遗留。
        run_id_clean = str(run_ctx.get("run_id") or "")
        if run_id_clean:
            try:
                _extension_request_path(ctx, run_id_clean).unlink(missing_ok=True)
            except OSError:
                pass
        status = str(result.get("status") or "failed")
        error = str(result.get("error") or "")
        if run_ctx.get("stop_requested") and status != "ok":
            status = "interrupted"
            error = "调度器停止，运行被中断"
        elif run_ctx.get("timed_out") and status != "ok":
            status = "timeout"
            error = str(run_ctx.get("timeout_message") or "").strip() or _timeout_error_text(
                run_ctx, float(run_ctx.get("timeout_seconds") or self.timeout_seconds)
            )
        if status not in FINAL_RUN_STATUSES:
            status = "failed"
        if status not in {"ok", "skipped"} and not error:
            error = "运行失败"
        started = float(run_ctx.get("started_at") or 0.0)
        ended = max(started, float(self.clock()))
        run_ctx["ended_at"] = ended
        md, payload = self._build_report(ctx, task_row, run_ctx, status, error, result)
        report_rel = ""
        try:
            report_rel = self._write_report_files(
                ctx, task_id, str(run_ctx.get("run_id") or ""), md, payload
            )
        except OSError as exc:
            error = _one_line(f"{error}（报告写入失败：{type(exc).__name__}）", 1200)
        session_id = str(run_ctx.get("session_id") or "")
        owner = str(task_row.get("owner") or "")
        try:
            store = _store(ctx)
            store.execute(
                ctx,
                "UPDATE automation_runs SET status = ?, ended_at = ?, error = ?, session_id = ?, "
                "report = ? WHERE id = ? AND status = 'running'",
                (
                    status,
                    ended,
                    _cap(error, 1000),
                    session_id,
                    report_rel,
                    run_ctx.get("run_id"),
                ),
            )
            store.execute(
                ctx,
                "UPDATE automations SET last_run_at = ?, last_status = ?, updated_at = ? "
                "WHERE id = ?",
                (started, status, ended, task_id),
            )
            store.audit(
                ctx,
                owner,
                _owner_role(ctx, owner),
                "automation.run_finish",
                task_id,
                run=run_ctx.get("run_id"),
                status=status,
                trigger=run_ctx.get("trigger"),
                session=session_id,
                denied=len(payload.get("denied_approvals") or []),
                unattended=True,
            )
        except Exception:  # noqa: BLE001 - report files are already written
            pass

    def _record_skipped(
        self,
        ctx: Any,
        task_row: dict[str, Any],
        due_slot: float,
        now: float,
        reason: str,
    ) -> None:
        """# 记录跳过（不补跑）：写 skipped 运行、报告并重建下一未来槽位。Record a skipped slot."""
        task_id = str(task_row["id"])
        owner = str(task_row.get("owner") or "")
        tz_name = str(task_row.get("timezone") or DEFAULT_TIMEZONE)
        run_id = "run-" + uuid.uuid4().hex[:16]
        started = float(now)
        slot_text = _fmt_epoch(float(due_slot), tz_name)
        error = f"{reason}（原定槽位：{slot_text}）"
        next_run_at = 0.0
        try:
            nxt = _cron(ctx).parse(task_row.get("cron")).next_after(started, tz_name)
            if nxt is not None:
                next_run_at = float(nxt)
        except Exception:  # noqa: BLE001 - keep next_run_at 0 if cron invalid
            next_run_at = 0.0
        run_ctx: dict[str, Any] = {
            "run_id": run_id,
            "task_id": task_id,
            "trigger": "schedule",
            "started_at": started,
            "ended_at": started,
            "session_id": "",
            "start_seq": None,
            "notes": [f"排程槽位 {slot_text} 未触发，已跳过并重建下一未来槽位"],
        }
        md, payload = self._build_report(
            ctx, task_row, run_ctx, "skipped", error, {"status": "skipped"}
        )
        report_rel = ""
        try:
            report_rel = self._write_report_files(ctx, task_id, run_id, md, payload)
        except OSError:
            report_rel = ""
        try:
            store = _store(ctx)
            store.execute(
                ctx,
                "INSERT INTO automation_runs(id, task_id, owner, session_id, status, trigger, "
                "started_at, ended_at, error, report) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    task_id,
                    owner,
                    "",
                    "skipped",
                    "schedule",
                    started,
                    started,
                    _cap(error, 1000),
                    report_rel,
                ),
            )
            store.execute(
                ctx,
                "UPDATE automations SET next_run_at = ?, last_run_at = ?, last_status = ?, "
                "updated_at = ? WHERE id = ?",
                (next_run_at, started, "skipped", started, task_id),
            )
            store.audit(
                ctx,
                owner,
                _owner_role(ctx, owner),
                "automation.run_skipped",
                task_id,
                run=run_id,
                reason=_one_line(error, 300),
                next_run_at=next_run_at,
            )
        except Exception:  # noqa: BLE001 - skip bookkeeping is best-effort
            pass

    # ---------- startup recovery ----------
    def _recover(self, ctx: Any) -> None:
        """# 启动恢复：中断未完成运行、错过槽位 skipped、补算缺失 next_run_at。Recover on start."""
        now = float(self.clock())
        store = _store(ctx)
        interrupted = 0
        skipped = 0
        resumed = 0
        resumed_ids: list[str] = []
        bridge = None
        try:
            bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        except Exception:  # noqa: BLE001 - bridge optional in isolated scheduler tests
            bridge = None
        rows = store.query(
            ctx,
            "SELECT * FROM automation_runs WHERE status = 'running' ORDER BY started_at ASC",
            (),
        )
        for run in rows:
            task_row = store.query_one(
                ctx, "SELECT * FROM automations WHERE id = ?", (run["task_id"],)
            )
            session_id = str(run.get("session_id") or "")
            resume = None
            if bridge is not None and session_id:
                try:
                    resume = bridge.auto_resume_state(ctx, session_id)
                except Exception:  # noqa: BLE001 - resume lookup best-effort
                    resume = None
            if resume:
                task_id = str(run.get("task_id") or "")
                now_mono = time.monotonic()
                run_ctx = {
                    "run_id": run["id"],
                    "task_id": task_id,
                    "owner": str(run.get("owner") or ""),
                    "trigger": run.get("trigger") or "schedule",
                    "started_at": float(run.get("started_at") or now),
                    "started_monotonic": now_mono,
                    "ended_at": 0.0,
                    "cancel": threading.Event(),
                    "stop_requested": False,
                    "timed_out": False,
                    "stop_reason": "",
                    "cancel_cb": None,
                    "session_id": session_id,
                    "start_seq": 0,
                    "bridge_run_id": str(resume.get("runId") or ""),
                    "timeout_seconds": self.timeout_seconds,
                    "deadline_monotonic": now_mono + self.timeout_seconds,
                    "extend_seconds": self.extend_seconds,
                    "max_extend_seconds": self.max_extend_seconds,
                    "extended_seconds": 0.0,
                    "extensions": [],
                    "timeout_message": "",
                    "timeout_reason": "",
                    "timeout_work": {},
                    "notes": ["h2agent 重启：检测到任务会话将自动续跑，已重新接管等待与运行报告"],
                    "result": None,
                    "finalized": False,
                    "report_rel": str(run.get("report") or ""),
                    "thread": None,
                    "auto_retrying": True,
                    "recovered": True,
                    "suspend_on_stop": False,
                }
                self._restore_extensions(ctx, run_ctx)
                started = False
                with self._lock:
                    if task_id and task_id not in self._active:
                        self._active[task_id] = run_ctx
                        started = True
                if started:
                    thread = threading.Thread(
                        target=self._resume_recovered_run,
                        args=(ctx, task_row or {}, run_ctx, session_id),
                        name="h2agent-auto-resume-" + task_id[:16],
                        daemon=True,
                    )
                    run_ctx["thread"] = thread
                    thread.start()
                    resumed_ids.append(task_id)
                    resumed += 1
                    try:
                        store.audit(
                            ctx,
                            str(run.get("owner") or ""),
                            _owner_role(ctx, str(run.get("owner") or "")),
                            "automation.recover_resumed",
                            task_id,
                            run=run["id"],
                            session=session_id,
                        )
                    except Exception:  # noqa: BLE001 - audit best-effort
                        pass
                continue
            run_ctx: dict[str, Any] = {
                "run_id": run["id"],
                "task_id": run["task_id"],
                "trigger": run.get("trigger") or "schedule",
                "started_at": float(run.get("started_at") or now),
                "ended_at": now,
                "session_id": str(run.get("session_id") or ""),
                "start_seq": None,
                "notes": ["调度器启动时发现上次运行仍为 running，已按中断处理（不自动重跑）"],
            }
            error = "调度器重启，上一轮运行被中断"
            md, payload = self._build_report(
                ctx, task_row, run_ctx, "interrupted", error, {"status": "interrupted"}
            )
            report_rel = str(run.get("report") or "")
            try:
                written = self._write_report_files(
                    ctx, str(run["task_id"]), str(run["id"]), md, payload
                )
                if written:
                    report_rel = written
            except OSError:
                pass
            try:
                store.execute(
                    ctx,
                    "UPDATE automation_runs SET status = 'interrupted', ended_at = ?, error = ?, "
                    "report = ? WHERE id = ? AND status = 'running'",
                    (now, error, report_rel, run["id"]),
                )
                if task_row is not None:
                    store.execute(
                        ctx,
                        "UPDATE automations SET last_status = 'interrupted', updated_at = ? "
                        "WHERE id = ?",
                        (now, task_row["id"]),
                    )
                session_id = str(run.get("session_id") or "")
                if session_id and store.query_one(
                    ctx, "SELECT id FROM sessions WHERE id = ?", (session_id,)
                ):
                    store.append_event(
                        ctx,
                        session_id,
                        "run.interrupted",
                        {"message": error, "runId": run["id"], "unattended": True},
                    )
                owner = str(run.get("owner") or "")
                store.audit(
                    ctx,
                    owner,
                    _owner_role(ctx, owner),
                    "automation.recover_interrupted",
                    str(run["task_id"]),
                    run=run["id"],
                )
                interrupted += 1
            except Exception:  # noqa: BLE001 - continue with other runs
                pass
        try:
            if resumed_ids:
                marks = ",".join("?" for _ in resumed_ids)
                store.execute(
                    ctx,
                    "UPDATE automations SET last_status = 'interrupted' "
                    f"WHERE last_status = 'running' AND id NOT IN ({marks})",
                    tuple(resumed_ids),
                )
            else:
                store.execute(
                    ctx,
                    "UPDATE automations SET last_status = 'interrupted' "
                    "WHERE last_status = 'running'",
                    (),
                )
        except Exception:  # noqa: BLE001 - best-effort repair
            pass
        tasks = store.query(
            ctx, "SELECT * FROM automations WHERE enabled = 1 ORDER BY created_at ASC", ()
        )
        for row in tasks:
            try:
                expr = _cron(ctx).parse(row.get("cron"))
                tz_name = _cron(ctx).validate_timezone(row.get("timezone") or DEFAULT_TIMEZONE)
            except ValueError:
                continue
            due = float(row.get("next_run_at") or 0.0)
            if due <= 0.0:
                nxt = expr.next_after(now, tz_name)
                try:
                    store.execute(
                        ctx,
                        "UPDATE automations SET next_run_at = ?, updated_at = ? WHERE id = ?",
                        (float(nxt) if nxt is not None else 0.0, now, row["id"]),
                    )
                except Exception:  # noqa: BLE001 - best-effort
                    pass
            elif due <= now:
                self._record_skipped(ctx, row, due, now, "调度器启动时已错过触发槽位（不补跑）")
                skipped += 1
        with self._lock:
            self._recovered_interrupted = interrupted
            self._recovered_skipped = skipped
            self._recovered_resumed = resumed

    def _resume_recovered_run(
        self,
        ctx: Any,
        task_row: dict[str, Any],
        run_ctx: dict[str, Any],
        session_id: str,
    ) -> None:
        """# 重启后接管原自动化运行的等待：等会话自动续跑结束再写报告。Reattach recovered run."""
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        owner = str(task_row.get("owner") or run_ctx.get("owner") or "")
        task_id = str(run_ctx.get("task_id") or "")

        def stop_bridge(reason: str) -> None:
            effective = "shutdown" if run_ctx.get("suspend_on_stop") else reason
            try:
                bridge.stop_session(ctx, owner, session_id, reason=effective)
            except Exception:  # noqa: BLE001 - best-effort
                pass

        run_ctx["cancel_cb"] = stop_bridge
        result: dict[str, Any] = {"status": "failed", "error": "运行失败", "finish_reason": ""}
        try:
            while True:
                if run_ctx["cancel"].is_set():
                    suspend = bool(run_ctx.get("suspend_on_stop"))
                    reason = str(run_ctx.get("stop_reason") or "automation_stop")
                    stop_bridge("shutdown" if suspend else reason)
                    wait = bridge.wait_session(ctx, session_id, timeout=6.0)
                    if suspend:
                        with self._lock:
                            self._active.pop(task_id, None)
                        run_ctx["finalized"] = True
                        return
                    result = {
                        "status": "cancelled",
                        "error": "调度器停止，运行被中断",
                        "finish_reason": str(wait.get("finish_reason") or ""),
                    }
                    break
                res = bridge.wait_session(ctx, session_id, timeout=0.25)
                pending = None
                try:
                    pending = bridge.auto_resume_state(ctx, session_id)
                except Exception:  # noqa: BLE001
                    pending = None
                if pending or bridge.is_running(session_id):
                    # 仅待续跑/重试等待期间跳过超时；恢复后的实际执行同样受统一 deadline 约束。
                    run_ctx["auto_retrying"] = bool(pending)
                    if pending:
                        retry_deadline = float(pending.get("deadlineAt") or 0.0)
                        if retry_deadline > 0:
                            grace = max(
                                60.0,
                                float(run_ctx.get("timeout_seconds") or self.timeout_seconds),
                            )
                            remaining_wait = max(0.0, retry_deadline - time.time())
                            current = float(run_ctx.get("deadline_monotonic") or 0.0)
                            run_ctx["deadline_monotonic"] = max(
                                current, time.monotonic() + remaining_wait + grace
                            )
                    continue
                run_ctx["auto_retrying"] = False
                if res.get("timed_out"):
                    continue
                status = str(res.get("status") or "failed")
                finish = str(res.get("finish_reason") or "")
                if status == "ok":
                    result = {"status": "ok", "error": "", "finish_reason": finish}
                elif status == "cancelled":
                    result = {
                        "status": "cancelled",
                        "error": str(res.get("error") or "运行被取消"),
                        "finish_reason": finish,
                    }
                else:
                    result = {
                        "status": "failed",
                        "error": str(res.get("error") or "运行失败"),
                        "finish_reason": finish,
                    }
                break
        except Exception as exc:  # noqa: BLE001 - boundary must settle
            result = {"status": "failed", "error": _cap(str(exc), 1200), "finish_reason": ""}
        run_ctx["auto_retrying"] = False
        try:
            self._finish_run(ctx, task_row, run_ctx, result)
        except Exception as exc:  # noqa: BLE001 - finalization must not crash
            self._last_error = f"重启续跑收尾失败：{type(exc).__name__}: {_cap(exc, 160)}"
