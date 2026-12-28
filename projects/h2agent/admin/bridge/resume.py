"""
# h2agent 运行中断自动续跑与延迟重试 / h2agent auto-resume and delayed retry

AutoResumeMixin 为会话运行提供持久化的自动续跑：h2agent 重启后恢复运行中的会话/自动化会话；API 连接
超时等临时错误在 DSH 内建重试（normal 默认 5 次）耗尽后，按 5m/15m/30m/60m/2h/4h 延迟重试；API 错误码、
欠费/额度等不可重试错误立即结束。自动续跑记录存 SQLite auto_resumes 表，跨进程重启可恢复。
AutoResumeMixin gives session runs durable continuation: after an h2agent restart, running chat and
automation sessions resume; transient timeout/transport failures that exhaust DSH's built-in retry
(normal default 5) are retried after 5m/15m/30m/60m/2h/4h; API error codes and insufficient-balance
failures stop immediately. Durable state lives in the auto_resumes table and survives restarts.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any

from .helpers import _cap, _store, _uid

AUTO_RETRY_DELAYS_DEFAULT: tuple[float, ...] = (300.0, 900.0, 1800.0, 3600.0, 7200.0, 14400.0)
TRANSIENT_ERROR_CODES = frozenset({"TIMEOUT", "TRANSPORT", "EMPTY_RESPONSE", "STREAM_CLOSED"})
KNOWN_ERROR_CODE_RE = re.compile(
    r"\b(TIMEOUT|TRANSPORT|EMPTY_RESPONSE|STREAM_CLOSED|ACCOUNT_QUOTA|QUOTA|RATE_LIMIT|SERVER|"
    r"AUTH|INVALID_CREDENTIAL|MISSING_CREDENTIAL|INVALID_REQUEST|CONTENT_REFUSED|"
    r"CONTEXT_WINDOW_EXCEEDED)\b"
)
FATAL_MARKERS = (
    "insufficient",
    "balance",
    "quota",
    "欠费",
    "余额",
    "billing",
    "payment",
    "http 4",
    "http 5",
    "status 4",
    "status 5",
    "status code",
    "error code",
    "api error",
    "unauthorized",
    "forbidden",
    "invalid api",
    "rate limit",
    "too many requests",
    "context window",
    "too large",
    "content policy",
    "refused",
    "bad request",
)
TRANSIENT_MARKERS = (
    "timed out",
    "timeout",
    "time out",
    "econnreset",
    "econnrefused",
    "econnaborted",
    "connection reset",
    "connection aborted",
    "connection refused",
    "network",
    "socket",
    "transport",
    "stream idle",
    "stream closed",
    "empty response",
    "returned no content",
    "temporarily unavailable",
)
API_FATAL_CODES = frozenset(
    {
        "QUOTA",
        "ACCOUNT_QUOTA",
        "ACCOUNT_SIGN_IN_REQUIRED",
        "ACCOUNT_TOKEN_INVALID",
        "AUTH",
        "INVALID_CREDENTIAL",
        "MISSING_CREDENTIAL",
        "RATE_LIMIT",
        "SERVER",
        "INVALID_REQUEST",
        "INVALID_API_KEY",
    }
)


def auto_retry_delays() -> tuple[float, ...]:
    """# 延迟重试间隔（秒）；可用 H2AGENT_AUTO_RETRY_DELAYS 覆盖（测试/定制）。Retry delays."""
    raw = str(os.environ.get("H2AGENT_AUTO_RETRY_DELAYS") or "").strip()
    if raw:
        vals: list[float] = []
        for part in raw.replace(";", ",").split(","):
            try:
                value = float(part.strip())
            except ValueError:
                continue
            if value > 0:
                vals.append(value)
        if vals:
            return tuple(vals)
    return AUTO_RETRY_DELAYS_DEFAULT


def auto_restart_delay() -> float:
    """# 重启后自动续跑的启动延迟（秒，默认 2s）。Restart resume delay."""
    raw = str(os.environ.get("H2AGENT_RESTART_RESUME_DELAY") or "").strip()
    try:
        value = float(raw) if raw else 2.0
    except ValueError:
        value = 2.0
    return max(0.05, min(value, 300.0))


def classify_auto_error(error_code: Any, message: Any) -> tuple[bool, str]:
    """# 判定错误是否可延迟重试：仅 TIMEOUT/TRANSPORT 等临时错误；API 错误码/欠费不重试。Classify."""
    raw_code = str(error_code or "").strip().upper()
    text = str(message or "").strip()
    if not raw_code:
        match = KNOWN_ERROR_CODE_RE.search(text.upper())
        if match:
            raw_code = match.group(1)
    if raw_code:
        return raw_code in TRANSIENT_ERROR_CODES, raw_code
    low = text.lower()
    if any(marker in low for marker in FATAL_MARKERS):
        return False, "API_ERROR"
    if any(marker in low for marker in TRANSIENT_MARKERS):
        return True, "TRANSIENT"
    return False, "UNKNOWN"


def plan_next_retry(
    record: dict[str, Any] | None,
    delays: tuple[float, ...],
    now: float,
    error: Any = "",
    error_code: Any = "",
) -> dict[str, Any]:
    """# 纯计划函数：给定当前记录/间隔/时间，计算下一次延迟重试或放弃。Pure retry planner."""
    max_attempts = len(delays)
    if max_attempts <= 0:
        return {"retry": False, "fatal": False, "record": record, "maxAttempts": 0}
    code = str(error_code or "")
    if record:
        attempts = int(record.get("attempts") or 0)
        reason = str(record.get("reason") or "timeout")
        if reason == "timeout" and attempts >= max_attempts:
            return {
                "retry": False,
                "gave_up": True,
                "record": record,
                "attempts": attempts,
                "maxAttempts": max_attempts,
                "code": code,
            }
        idx = attempts if attempts < max_attempts else max_attempts - 1
        wait = float(delays[idx])
        next_rec = dict(record)
        next_rec.update(
            {
                "reason": "timeout",
                "started": 0,
                "next_at": now + wait,
                "deadline_at": now + sum(delays[idx:]),
                "last_error": _cap(str(error or ""), 1200),
                "error_code": code,
                "updated_at": now,
            }
        )
        return {
            "retry": True,
            "record": next_rec,
            "idx": idx,
            "wait": wait,
            "nextAttempt": attempts + 1,
            "maxAttempts": max_attempts,
            "code": code,
        }
    wait = float(delays[0])
    fresh: dict[str, Any] = {
        "reason": "timeout",
        "attempts": 0,
        "max_attempts": max_attempts,
        "started": 0,
        "next_at": now + wait,
        "deadline_at": now + sum(delays),
        "last_error": _cap(str(error or ""), 1200),
        "error_code": code,
        "created_at": now,
        "updated_at": now,
    }
    return {
        "retry": True,
        "record": fresh,
        "idx": 0,
        "wait": wait,
        "nextAttempt": 1,
        "maxAttempts": max_attempts,
        "code": code,
    }


def assess_auto_error(
    record: dict[str, Any] | None,
    delays: tuple[float, ...],
    now: float,
    error: Any = "",
    error_code: Any = "",
) -> dict[str, Any]:
    """# 纯评估函数：分类错误并规划是否延迟重试。Assess error and next retry plan."""
    transient, code = classify_auto_error(error_code, error)
    if not transient:
        return {
            "retry": False,
            "fatal": True,
            "code": code,
            "record": record,
            "skipped": code in API_FATAL_CODES or code == "API_ERROR",
        }
    plan = plan_next_retry(record, delays, now, error, code)
    plan["code"] = code
    return plan


def continuation_prompt(record: dict[str, Any]) -> str:
    """# 自动续跑提示词：重启恢复/延迟重试均要求基于已有进度继续。Continuation prompt."""
    reason = str(record.get("reason") or "timeout")
    attempts = int(record.get("attempts") or 0)
    max_attempts = int(record.get("max_attempts") or len(auto_retry_delays()) or 6)
    error = str(record.get("last_error") or "").strip()
    if reason == "restart":
        head = "系统通知：上一轮运行因 h2agent 重启被中断（未完成）。"
        body = (
            "请基于已有对话、工具调用结果与当前工作区状态，从中断处继续完成原任务；"
            "不要重复已经成功的操作，必要时先检查文件/进程/命令状态。"
            "若原任务已经完成，请直接给出最终总结。重启时未决的审批与提问已失效，如仍需要请重新发起。"
        )
    else:
        head = (
            f"系统通知：上一轮运行因 API 连接超时/网络中断失败，"
            f"当前是第 {max(1, attempts)}/{max_attempts} 次自动重试。"
        )
        body = (
            "请基于已有进度继续完成原任务；不要重复已完成的步骤；必要时先检查当前状态。"
            "若已无法继续，请说明原因。"
        )
    if error:
        head += "上次错误：" + _cap(error, 300) + "。"
    return head + body


def _owner_role(ctx: Any, user: str) -> str:
    """# 查询 owner 的 sys 角色（失败回退 user）。Look up owner role."""
    try:
        auth = ctx.module.load_module("sys/admin/auth")
        profile = auth.get_user(ctx, user) or {}
        role = str(profile.get("role") or "user")
        return role if role in {"system", "admin", "developer", "user"} else "user"
    except Exception:  # noqa: BLE001 - role lookup is best-effort
        return "user"


def _exception_code(exc: BaseException) -> str:
    """# 从异常链提取 DSH 错误码（LlmError.failure/code）。Extract error code from exception."""
    current: BaseException | None = exc
    for _ in range(6):
        if current is None:
            break
        failure = getattr(current, "failure", None)
        if isinstance(failure, dict) and failure.get("code"):
            return str(failure["code"]).strip().upper()[:40]
        code = getattr(current, "code", None)
        if code:
            return str(code).strip().upper()[:40]
        current = getattr(current, "__cause__", None) or getattr(current, "cause", None)
    return ""


class AutoResumeMixin:
    """# 自动续跑/延迟重试 mixin。Auto-resume and delayed-retry mixin."""

    # ---------- durable record helpers ----------
    def _auto_get(self, ctx: Any, session_id: str) -> dict[str, Any] | None:
        """# 读取会话自动续跑记录。Read durable auto-resume record."""
        ctx = ctx or getattr(self, "_ctx", None)
        if ctx is None or not session_id:
            return None
        try:
            row = _store(ctx).query_one(
                ctx, "SELECT * FROM auto_resumes WHERE session_id = ?", (session_id,)
            )
            return dict(row) if row else None
        except Exception:  # noqa: BLE001 - best-effort
            return None

    def _auto_save(self, ctx: Any, record: dict[str, Any]) -> dict[str, Any]:
        """# 写入/更新自动续跑记录并返回最新值。Upsert durable record."""
        now = float(record.get("updated_at") or time.time())
        data = dict(record)
        data.setdefault("created_at", now)
        data["updated_at"] = now
        store = _store(ctx)
        store.execute(
            ctx,
            "INSERT INTO auto_resumes(session_id, owner, role, reason, attempts, max_attempts, "
            "started, next_at, deadline_at, last_error, error_code, unattended, "
            "automation_run_id, task_id, run_id, created_at, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(session_id) DO UPDATE SET owner=excluded.owner, role=excluded.role, "
            "reason=excluded.reason, attempts=excluded.attempts, "
            "max_attempts=excluded.max_attempts, "
            "started=excluded.started, next_at=excluded.next_at, deadline_at=excluded.deadline_at, "
            "last_error=excluded.last_error, error_code=excluded.error_code, "
            "unattended=excluded.unattended, automation_run_id=excluded.automation_run_id, "
            "task_id=excluded.task_id, run_id=excluded.run_id, updated_at=excluded.updated_at",
            (
                str(data.get("session_id") or ""),
                str(data.get("owner") or ""),
                str(data.get("role") or "user"),
                str(data.get("reason") or "timeout"),
                int(data.get("attempts") or 0),
                int(data.get("max_attempts") or len(auto_retry_delays()) or 6),
                int(data.get("started") or 0),
                float(data.get("next_at") or 0.0),
                float(data.get("deadline_at") or 0.0),
                str(data.get("last_error") or "")[:1200],
                str(data.get("error_code") or "")[:80],
                1 if data.get("unattended") else 0,
                str(data.get("automation_run_id") or ""),
                str(data.get("task_id") or ""),
                str(data.get("run_id") or ""),
                float(data.get("created_at") or now),
                float(data.get("updated_at") or now),
            ),
        )
        return self._auto_get(ctx, str(data.get("session_id") or "")) or data

    def _auto_delete(self, ctx: Any, session_id: str) -> bool:
        """# 删除自动续跑记录；返回是否存在。Delete durable record."""
        ctx = ctx or getattr(self, "_ctx", None)
        if ctx is None or not session_id:
            return False
        existed = self._auto_get(ctx, session_id) is not None
        try:
            _store(ctx).execute(ctx, "DELETE FROM auto_resumes WHERE session_id = ?", (session_id,))
        except Exception:  # noqa: BLE001 - best-effort
            pass
        return existed

    def _auto_public(self, record: dict[str, Any] | None) -> dict[str, Any] | None:
        """# 自动续跑记录公开视图（API/自动化等待）。Public resume view."""
        if not record:
            return None
        return {
            "sessionId": str(record.get("session_id") or ""),
            "reason": str(record.get("reason") or "timeout"),
            "attempts": int(record.get("attempts") or 0),
            "maxAttempts": int(record.get("max_attempts") or 0),
            "started": bool(record.get("started")),
            "nextAt": float(record.get("next_at") or 0.0),
            "deadlineAt": float(record.get("deadline_at") or 0.0),
            "lastError": str(record.get("last_error") or ""),
            "errorCode": str(record.get("error_code") or ""),
            "unattended": bool(record.get("unattended")),
            "automationRunId": str(record.get("automation_run_id") or ""),
            "taskId": str(record.get("task_id") or ""),
            "runId": str(record.get("run_id") or ""),
        }

    def auto_resume_state(self, ctx: Any, session_id: str) -> dict[str, Any] | None:
        """# 查询会话是否存在待续跑/重试记录（公开 API/自动化用）。Pending auto-resume state."""
        return self._auto_public(self._auto_get(ctx or getattr(self, "_ctx", None), session_id))

    def _auto_begin_attempt(self, ctx: Any, record: dict[str, Any]) -> dict[str, Any] | None:
        """# 开始一次续跑/重试：timeout 记录首次启动时计数 attempts。Begin attempt."""
        rec = self._auto_get(ctx, str(record.get("session_id") or ""))
        if rec is None:
            return None
        attempts = int(rec.get("attempts") or 0)
        reason = str(rec.get("reason") or "timeout")
        started = int(rec.get("started") or 0)
        if reason == "timeout" and started == 0:
            attempts += 1
        rec.update(
            {
                "attempts": attempts,
                "started": 1,
                "next_at": 0.0,
                "updated_at": time.time(),
            }
        )
        return self._auto_save(ctx, rec)

    def _auto_append_resume_message(
        self,
        ctx: Any,
        session_id: str,
        record: dict[str, Any],
        state: dict[str, Any],
        *,
        started_event: bool = True,
    ) -> str:
        """# 追加可见的自动继续 user.message 与 auto.resume.started 事件。Append resume events."""
        reason = str(record.get("reason") or "timeout")
        attempts = int(record.get("attempts") or 0)
        max_attempts = int(record.get("max_attempts") or 0)
        prompt = continuation_prompt(record)
        unattended = bool(state.get("unattended") or record.get("unattended"))
        message: dict[str, Any] = {
            "text": prompt,
            "attachments": [],
            "autoResume": True,
            "resume": {
                "reason": reason,
                "attempt": attempts,
                "maxAttempts": max_attempts,
                "previousError": str(record.get("last_error") or "")[:600],
                "errorCode": str(record.get("error_code") or ""),
                "restart": reason == "restart",
            },
        }
        if unattended:
            message["unattended"] = True
        store = _store(ctx)
        store.append_event(ctx, session_id, "user.message", message)
        if started_event:
            label = (
                "h2agent 重启后自动继续..."
                if reason == "restart"
                else f"自动重试第 {max(1, attempts)}/{max_attempts} 次"
            )
            data: dict[str, Any] = {
                "reason": reason,
                "attempt": attempts,
                "maxAttempts": max_attempts,
                "message": label,
                "restart": reason == "restart",
            }
            if unattended:
                data["unattended"] = True
            store.append_event(ctx, session_id, "auto.resume.started", data)
            store.execute(
                ctx,
                "UPDATE sessions SET status = 'running', updated_at = ? WHERE id = ?",
                (store.now(), session_id),
            )
        return prompt

    # ---------- recovery / timers ----------
    def _auto_recover(self, ctx: Any) -> None:
        """# 启动恢复：为 running 会话与持久记录安排重启续跑。Schedule restart resumes."""
        now = time.time()
        delays = auto_retry_delays()
        max_attempts = len(delays)
        restart_delay = auto_restart_delay()
        store = _store(ctx)
        seen: set[str] = set()
        try:
            rows = store.query(ctx, "SELECT * FROM auto_resumes ORDER BY created_at ASC", ())
        except Exception:  # noqa: BLE001 - table best-effort
            rows = []
        for raw in rows:
            rec = dict(raw)
            session_id = str(rec.get("session_id") or "")
            if not session_id:
                continue
            session = store.query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
            if session is None:
                self._auto_delete(ctx, session_id)
                continue
            seen.add(session_id)
            auto_run = self._auto_running_run(ctx, session_id)
            if auto_run is not None:
                rec["automation_run_id"] = str(auto_run.get("id") or "")
                rec["task_id"] = str(auto_run.get("task_id") or "")
                rec["unattended"] = 1
            attempts = int(rec.get("attempts") or 0)
            reason = str(rec.get("reason") or "timeout")
            rec["next_at"] = now + restart_delay
            rec["max_attempts"] = max_attempts or int(rec.get("max_attempts") or 0)
            if reason == "timeout":
                idx = min(attempts, max_attempts - 1) if max_attempts else 0
                rec["deadline_at"] = now + sum(delays[idx:]) if delays else now
            else:
                rec["deadline_at"] = now + sum(delays)
            rec["updated_at"] = now
            rec = self._auto_save(ctx, rec)
            store.execute(
                ctx,
                "UPDATE sessions SET status = 'running', updated_at = ? WHERE id = ?",
                (store.now(), session_id),
            )
            self._auto_record_restart_scheduled(ctx, session_id, rec)
            self._auto_start_timer(ctx, session_id)
        try:
            running_rows = store.query(
                ctx, "SELECT * FROM sessions WHERE status = 'running'", ()
            )
        except Exception:  # noqa: BLE001
            running_rows = []
        for raw in running_rows:
            row = dict(raw)
            session_id = str(row.get("id") or "")
            if not session_id or session_id in seen:
                continue
            seen.add(session_id)
            owner = str(row.get("owner") or "")
            auto_run = self._auto_running_run(ctx, session_id)
            run_id = ""
            try:
                ev = store.query_one(
                    ctx,
                    "SELECT data FROM session_events WHERE session_id = ? AND type = 'run.start' "
                    "ORDER BY seq DESC LIMIT 1",
                    (session_id,),
                )
                if ev:
                    run_id = str(json.loads(str(ev.get("data") or "{}")).get("runId") or "")
            except Exception:  # noqa: BLE001
                run_id = ""
            rec = {
                "session_id": session_id,
                "owner": owner,
                "role": _owner_role(ctx, owner),
                "reason": "restart",
                "attempts": 0,
                "max_attempts": max_attempts,
                "started": 0,
                "next_at": now + restart_delay,
                "deadline_at": now + sum(delays),
                "last_error": "h2agent 重启，上一轮运行被中断",
                "error_code": "RESTART",
                "unattended": 1 if auto_run is not None else 0,
                "automation_run_id": str(auto_run.get("id") or "") if auto_run else "",
                "task_id": str(auto_run.get("task_id") or "") if auto_run else "",
                "run_id": run_id,
                "created_at": now,
                "updated_at": now,
            }
            rec = self._auto_save(ctx, rec)
            self._auto_record_restart_scheduled(ctx, session_id, rec)
            self._auto_start_timer(ctx, session_id)

    def _auto_running_run(self, ctx: Any, session_id: str) -> dict[str, Any] | None:
        """# 查该会话当前 running 的自动化运行（用于重启关联）。Find running automation run."""
        try:
            row = _store(ctx).query_one(
                ctx,
                "SELECT * FROM automation_runs WHERE session_id = ? AND status = 'running' "
                "ORDER BY started_at DESC LIMIT 1",
                (session_id,),
            )
            return dict(row) if row else None
        except Exception:  # noqa: BLE001
            return None

    def _auto_record_restart_scheduled(
        self, ctx: Any, session_id: str, record: dict[str, Any]
    ) -> None:
        """# 追加重启后的自动续跑安排事件。Append restart scheduled event."""
        reason = str(record.get("reason") or "restart")
        attempts = int(record.get("attempts") or 0)
        max_attempts = int(record.get("max_attempts") or 0)
        next_at = float(record.get("next_at") or 0.0)
        wait = max(0.0, next_at - time.time())
        wait_sec = max(1, int(round(wait)))
        if reason == "restart":
            message = f"h2agent 重启：约 {wait_sec} 秒后自动继续未完成任务"
        elif int(record.get("started") or 0) == 1:
            message = (
                f"h2agent 重启：立即继续第 {max(1, attempts)}/{max_attempts} 次自动重试"
            )
        else:
            message = (
                f"h2agent 重启：约 {wait_sec} 秒后继续第 {attempts + 1}/{max_attempts} 次自动重试"
            )
        data: dict[str, Any] = {
            "reason": reason,
            "attempt": (
                attempts
                if reason == "timeout" and int(record.get("started") or 0)
                else attempts + 1
            ),
            "maxAttempts": max_attempts,
            "nextAt": next_at,
            "deadlineAt": float(record.get("deadline_at") or 0.0),
            "waitSeconds": wait,
            "message": message,
            "restart": True,
        }
        if record.get("unattended"):
            data["unattended"] = True
        try:
            _store(ctx).append_event(ctx, session_id, "auto.resume.scheduled", data)
        except Exception:  # noqa: BLE001
            pass

    def _auto_start_timer(self, ctx: Any, session_id: str) -> None:
        """# 启动后台定时器：到 next_at 后自动开始续跑 run。Start resume timer."""
        stop = getattr(self, "_resume_stop", None)
        if stop is None:
            stop = threading.Event()
            self._resume_stop = stop
        timers = getattr(self, "_resume_timers", None)
        if timers is None:
            timers = {}
            self._resume_timers = timers
        old = timers.get(session_id)
        if old is not None and old.is_alive():
            return

        def _loop() -> None:
            while True:
                if stop.is_set() or getattr(self, "_ctx", None) is None:
                    return
                rec = self._auto_get(ctx, session_id)
                if rec is None:
                    return
                next_at = float(rec.get("next_at") or 0.0)
                wait = next_at - time.time()
                if wait > 0:
                    if stop.wait(min(wait, 0.5)):
                        return
                    continue
                if self.is_running(session_id):
                    return
                try:
                    self._auto_start_run(ctx, session_id)
                except Exception:  # noqa: BLE001 - recovery retries on next startup
                    pass
                return

        thread = threading.Thread(target=_loop, name="h2agent-auto-resume", daemon=True)
        timers[session_id] = thread
        thread.start()

    def _auto_start_run(self, ctx: Any, session_id: str) -> dict[str, Any] | None:
        """# 到点后启动一次重启续跑 run（新 run_id；保持 same session）。Start resumed run."""
        rec = self._auto_get(ctx, session_id)
        row = _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
        if rec is None or row is None:
            self._auto_delete(ctx, session_id)
            return None
        with self._lock:
            if session_id in self._running:
                return None
        rec = self._auto_begin_attempt(ctx, rec)
        if rec is None:
            return None
        owner = str(rec.get("owner") or row.get("owner") or "")
        role = str(rec.get("role") or _owner_role(ctx, owner))
        run_id = _uid("run")
        rec = self._auto_save(ctx, {**rec, "run_id": run_id, "updated_at": time.time()})
        cancel = threading.Event()
        # 重启续跑沿用原用户请求起点：刷新/重启后“用时”连续（后端记录），不从续跑时刻重新归零。
        task_start = self._task_started_at(ctx, session_id) or time.time()
        state: dict[str, Any] = {
            "run_id": run_id,
            "cancel": cancel,
            "role": role,
            "lane": None,
            "unattended": bool(rec.get("unattended")),
            "done": threading.Event(),
            "outcome": "running",
            "error": "",
            "error_code": "",
            "finish_reason": "",
            "stop_reason": "",
            "started_at": task_start,
            "ended_at": 0.0,
            "retrying": False,
            "retry": None,
            "auto_resume": rec,
            "automation_run_id": str(rec.get("automation_run_id") or ""),
            "task_id": str(rec.get("task_id") or ""),
        }
        with self._lock:
            if session_id in self._running:
                return None
            self._running[session_id] = state
        prompt = self._auto_append_resume_message(ctx, session_id, rec, state)
        blocks = [{"type": "text", "text": prompt}]
        thread = threading.Thread(
            target=self._run_thread,
            args=(ctx, owner, role, session_id, run_id, blocks, [], cancel, state),
            name="h2agent-auto-run",
            daemon=True,
        )
        state["thread"] = thread
        thread.start()
        return {"run_id": run_id, "session_id": session_id}

    # ---------- failure planning used by _run_thread ----------
    def _auto_plan_failure(
        self,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        state: dict[str, Any],
        error: str,
        error_code: str,
    ) -> dict[str, Any]:
        """# 运行失败后规划自动重试；必要时写记录/记录 attempts 信息。Plan failure retry."""
        delays = auto_retry_delays()
        record = self._auto_get(ctx, session_id)
        if record is None:
            record = state.get("auto_resume")
        now = time.time()
        plan = assess_auto_error(record, delays, now, error, error_code)
        if not plan.get("retry"):
            return plan
        rec = dict(plan.get("record") or {})
        rec.update(
            {
                "session_id": session_id,
                "owner": user,
                "role": role,
                "max_attempts": int(plan.get("maxAttempts") or len(delays)),
                "unattended": 1
                if (state.get("unattended") or rec.get("unattended"))
                else 0,
                "automation_run_id": str(
                    state.get("automation_run_id") or rec.get("automation_run_id") or ""
                ),
                "task_id": str(state.get("task_id") or rec.get("task_id") or ""),
                "run_id": str(state.get("run_id") or rec.get("run_id") or ""),
                "updated_at": now,
            }
        )
        rec = self._auto_save(ctx, rec)
        plan["record"] = rec
        plan["delays"] = delays
        plan["idx"] = int(plan.get("idx") or 0)
        plan["nextAttempt"] = int(rec.get("attempts") or 0) + 1
        return plan

    def _auto_record_scheduled(
        self,
        ctx: Any,
        session_id: str,
        state: dict[str, Any],
        plan: dict[str, Any],
        error: str,
        error_code: str,
    ) -> None:
        """# 追加自动重试安排事件。Append auto retry scheduled event."""
        rec = plan.get("record") or {}
        wait = float(plan.get("wait") or 0.0)
        attempt = int(plan.get("nextAttempt") or 1)
        max_attempts = int(plan.get("maxAttempts") or 0)
        if wait >= 60:
            wait_label = f"{max(1, int(round(wait / 60)))} 分钟"
        else:
            wait_label = f"{max(1, int(round(wait)))} 秒"
        data: dict[str, Any] = {
            "reason": "timeout",
            "attempt": attempt,
            "maxAttempts": max_attempts,
            "attempts": int(rec.get("attempts") or 0),
            "waitSeconds": wait,
            "nextAt": float(rec.get("next_at") or 0.0),
            "deadlineAt": float(rec.get("deadline_at") or 0.0),
            "error": _cap(str(error or ""), 600),
            "errorCode": str(plan.get("code") or error_code or ""),
            "message": f"API 连接超时/网络中断：约 {wait_label}后进行第 {attempt}/{max_attempts} 次自动重试",
        }
        if state.get("unattended"):
            data["unattended"] = True
        try:
            _store(ctx).append_event(ctx, session_id, "auto.retry.scheduled", data)
        except Exception:  # noqa: BLE001
            pass

    def _auto_record_gave_up(
        self,
        ctx: Any,
        session_id: str,
        plan: dict[str, Any],
        error: str,
        error_code: str,
        state: dict[str, Any],
    ) -> None:
        """# 自动重试耗尽：写 gave_up 事件。Append give-up event."""
        attempts = int(plan.get("attempts") or 0)
        max_attempts = int(plan.get("maxAttempts") or 0)
        data: dict[str, Any] = {
            "attempts": attempts,
            "maxAttempts": max_attempts,
            "error": _cap(str(error or ""), 600),
            "errorCode": str(error_code or ""),
            "message": f"自动重试 {attempts}/{max_attempts} 次后仍失败（已等待 4 小时后仍不可用），停止重试",
        }
        if state.get("unattended"):
            data["unattended"] = True
        try:
            _store(ctx).append_event(ctx, session_id, "auto.retry.gave_up", data)
        except Exception:  # noqa: BLE001
            pass

    def _auto_record_skipped(
        self,
        ctx: Any,
        session_id: str,
        plan: dict[str, Any],
        error: str,
        error_code: str,
        state: dict[str, Any],
    ) -> None:
        """# 不可重试错误：写 skipped 事件（API 错误码/欠费）。Append non-retryable notice."""
        if not plan.get("skipped"):
            return
        code = str(plan.get("code") or error_code or "")
        data: dict[str, Any] = {
            "reason": "non_retryable",
            "errorCode": code,
            "error": _cap(str(error or ""), 600),
            "message": f"检测到不可自动重试的错误（{code or 'API 错误/欠费'}），本次不自动重试",
        }
        if state.get("unattended"):
            data["unattended"] = True
        try:
            _store(ctx).append_event(ctx, session_id, "auto.retry.skipped", data)
        except Exception:  # noqa: BLE001
            pass

    def _task_started_at(self, ctx: Any, session_id: str) -> float:
        """# 最近一次用户请求起点（排除自动续跑/补充指令），用于跨刷新/重启连续计时。Task start."""
        try:
            rows = _store(ctx).query(
                ctx,
                "SELECT time, data FROM session_events WHERE session_id = ? "
                "AND type = 'user.message' ORDER BY seq DESC LIMIT 40",
                (session_id,),
            )
            for row in rows:
                try:
                    data = json.loads(str(row.get("data") or "{}"))
                except Exception:  # noqa: BLE001 - ignore malformed payload
                    data = {}
                if not isinstance(data, dict):
                    data = {}
                if data.get("autoResume") or data.get("steering"):
                    continue
                ts = float(row.get("time") or 0.0)
                if ts > 0:
                    return ts
        except Exception:  # noqa: BLE001 - fallback to current time
            pass
        return 0.0

    def _auto_exception_code(self, exc: BaseException) -> str:
        """# 提取异常错误码（供延迟重试分类）。Extract exception error code."""
        return _exception_code(exc)

    def _auto_wait_until(self, cancel: threading.Event, next_at: float) -> bool:
        """# 等待下一次重试时间；被取消返回 False。Wait for next retry or cancellation."""
        while not cancel.is_set():
            remaining = next_at - time.time()
            if remaining <= 0:
                return True
            if cancel.wait(min(remaining, 0.25)):
                return False
        return False

    def _auto_clear_pending(self, ctx: Any, session_id: str, reason: str) -> bool:
        """# 取消尚无活跃 run 的待续跑记录（用户停止/新消息接管）；返回是否处理。Cancel pending."""
        rec = self._auto_get(ctx, session_id)
        if rec is None:
            return False
        self._auto_delete(ctx, session_id)
        store = _store(ctx)
        try:
            store.execute(
                ctx,
                "UPDATE sessions SET status = 'idle', updated_at = ? WHERE id = ?",
                (store.now(), session_id),
            )
            data: dict[str, Any] = {
                "reason": reason,
                "message": f"已取消待执行的自动续跑（{reason}）",
            }
            if rec.get("unattended"):
                data["unattended"] = True
            store.append_event(ctx, session_id, "auto.retry.cancelled", data)
        except Exception:  # noqa: BLE001
            pass
        return True
