"""
# h2agent Bridge 运行与回合 / h2agent Bridge runs and turns

RunsMixin 负责运行生命周期：start_run 校验/登记/写 user.message、stop_session、wait_session 与收尾
缓存；_run_thread 调度假引擎（_run_fake/_fake_approval）或真实 SDK（_run_real），维护会话句柄、
权限切换、事件投影回调、错误收尾与队列/工作区快照收尾；并包含图片门禁、上传读取、输入构造、
工作区校验与 DSH 会话日志探测。
RunsMixin owns the run lifecycle: start_run validation/registration/user.message, stop_session,
wait_session and the finished-run cache; _run_thread drives the fake engine
(_run_fake/_fake_approval) or the real SDK (_run_real), maintaining session handles, permission
switches, notification projection, error settling and queue/workspace finalization; it also includes
image gating, upload loading, input building, workspace validation and DSH session-log detection.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from .helpers import (
    APPROVAL_TIMEOUT,
    REASONING_MAP,
    _cap,
    _store,
    _uid,
    _within,
)


class RunsMixin:
    """# 运行/回合 mixin。Runs and turns mixin."""

    def _fake_mode(self) -> bool:
        """# 是否使用假引擎（UI/API 测试）。Whether the fake engine is enabled."""
        return os.environ.get("H2AGENT_FAKE_ENGINE", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }

    def start_run(
        self,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        payload: dict[str, Any],
        *,
        unattended: bool = False,
    ) -> dict[str, Any]:
        """# 启动一轮运行（后台线程）；unattended 用于无人值守自动化。Start a turn in the background."""
        payload = payload if isinstance(payload, dict) else {}
        unattended = bool(unattended or payload.get("unattended"))
        row = _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
        if row is None or row["owner"] != user:
            raise LookupError("session not found")
        with self._lock:
            if session_id in self._running:
                raise ValueError("当前会话正在运行，请等待完成或先停止")
        pending = self._auto_get(ctx, session_id)
        if pending is not None:
            # 新用户消息/新运行优先：取消尚未执行的自动续跑/重试等待。
            self._auto_delete(ctx, session_id)
            try:
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "auto.retry.cancelled",
                    {"reason": "new_run", "message": "检测到新的用户运行，已取消待执行的自动续跑"},
                )
            except Exception:  # noqa: BLE001 - best-effort
                pass
        # 先校验上传/图片门禁并构造输入，再登记运行态，避免校验失败留下“运行中”残留。
        uploads = self._uploads(ctx, user, session_id, payload.get("upload_ids"))
        self._check_image_support(ctx, user, row, payload, uploads)
        refs: list[dict[str, Any]] = []
        ref_events: list[dict[str, Any]] = []
        context_text = ""
        try:
            ref_mod = ctx.module.load_module("h2agent/admin/context_refs")
            base_refs = ref_mod.resolve(ctx, user, session_id, payload)
            if base_refs:
                refs = ref_mod.build(ctx, user, base_refs)
                context_text = ref_mod.prompt(refs)
                ref_events = ref_mod.events(refs)
        except Exception:  # noqa: BLE001 - context references must never block a run
            refs, ref_events, context_text = [], [], ""
        branch_text = ""
        try:
            branch_mod = ctx.module.load_module("h2agent/admin/branches")
            home_obj = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
            branch_ctx = branch_mod.take_context(ctx, user, home_obj, session_id)
            if branch_ctx:
                branch_text = branch_mod.prompt(branch_ctx)
                ref_events = [branch_mod.event(branch_ctx)] + ref_events
        except Exception:  # noqa: BLE001 - branch context must never block a run
            branch_text = ""
        if branch_text:
            context_text = (branch_text + chr(10) + chr(10) + context_text).strip()
        blocks, display_text = self._build_input(
            ctx, payload, uploads, context_text=context_text
        )
        with self._lock:
            if session_id in self._running:
                raise ValueError("当前会话正在运行，请等待完成或先停止")
            run_id = _uid("run")
            cancel = threading.Event()
            state: dict[str, Any] = {
                "run_id": run_id,
                "cancel": cancel,
                "role": role,
                "lane": None,
                "unattended": unattended,
                "keep_lane": bool(payload.get("keep_lane")),
                "done": threading.Event(),
                "outcome": "running",
                "error": "",
                "error_code": "",
                "finish_reason": "",
                "stop_reason": "",
                "started_at": time.time(),
                "ended_at": 0.0,
                "retrying": False,
                "retry": None,
                "auto_resume": None,
                "automation_run_id": str(payload.get("automation_run_id") or ""),
                "task_id": str(payload.get("task_id") or ""),
            }
            self._running[session_id] = state
        title = row["title"]
        if not title or title == "新会话":
            title = " ".join(display_text.split())[:40] or "新会话"
            _store(ctx).execute(
                ctx,
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
                (title, _store(ctx).now(), session_id),
            )
        message_data: dict[str, Any] = {
            "text": display_text,
            "attachments": [
                {"id": item["id"], "filename": item["filename"], "mime": item["mime"]}
                for item in uploads
            ],
        }
        if unattended:
            message_data["unattended"] = True
        _store(ctx).append_event(ctx, session_id, "user.message", message_data)
        for ref_event in ref_events:
            _store(ctx).append_event(ctx, session_id, "context.injection", ref_event)
        _store(ctx).execute(
            ctx,
            "UPDATE sessions SET status = 'running', updated_at = ? WHERE id = ?",
            (_store(ctx).now(), session_id),
        )
        thread = threading.Thread(
            target=self._run_thread,
            args=(ctx, user, role, session_id, run_id, blocks, uploads, cancel, state),
            daemon=True,
        )
        state["thread"] = thread
        thread.start()
        return {
            "ok": True,
            "run_id": run_id,
            "session_id": session_id,
            "unattended": unattended,
        }

    def is_running(self, session_id: str) -> bool:
        """# 会话是否正在运行。Whether a session turn is running."""
        with self._lock:
            return session_id in self._running

    def stop_session(
        self, ctx: Any, user: str, session_id: str, *, reason: str = "stop"
    ) -> dict[str, Any]:
        """# 停止会话运行（关闭其泳道并标记取消）；唤醒等待方。Stop a running session."""
        with self._lock:
            state = self._running.get(session_id)
            if state is None:
                if self._auto_clear_pending(ctx, session_id, reason):
                    return {
                        "ok": True,
                        "stopped": True,
                        "session_id": session_id,
                        "reason": reason,
                        "auto_resume_cancelled": True,
                    }
                return {"ok": True, "stopped": False}
            state["cancel"].set()
            if not state.get("stop_reason"):
                state["stop_reason"] = reason
            if reason not in {"steer", "shutdown"}:
                self._queued.pop(session_id, None)
            lane = state.get("lane")
            target_lanes = (
                [lane]
                if lane is not None
                else [item for item in self._lanes.values() if item.user == user]
            )
        for item in target_lanes:
            item.close()
        with self._lock:
            for key, item in list(self._lanes.items()):
                if item in target_lanes:
                    self._lanes.pop(key, None)
        self._cancel_session_waiters(ctx, session_id, "cancelled")
        thread = state.get("thread")
        if thread is not None and thread.is_alive():
            thread.join(timeout=5.0)
        done = state.get("done")
        if done is not None and not done.is_set():
            with self._lock:
                if self._running.get(session_id) is state:
                    self._running.pop(session_id, None)
                if state.get("outcome") in {None, "", "running"}:
                    state["outcome"] = "cancelled"
                state["error"] = str(state.get("error") or reason)
                state["ended_at"] = time.time()
                self._finished[str(state.get("run_id") or "")] = state
                self._last_by_session[session_id] = str(state.get("run_id") or "")
                self._prune_finished()
                done.set()
        return {"ok": True, "stopped": True, "session_id": session_id, "reason": reason}

    def run_timing(self, session_id: str) -> dict[str, Any] | None:
        """# 当前/最近一轮的权威计时（后端 started_at/ended_at/elapsed；刷新/重启不归零）。Run timing."""
        ctx = getattr(self, "_ctx", None)
        now = time.time()
        with self._lock:
            state = self._running.get(session_id)
            if state is not None:
                started = float(state.get("started_at") or 0.0)
                if started <= 0:
                    started = self._task_started_at(ctx, session_id) if ctx is not None else now
                started = started or now
                return {
                    "runId": str(state.get("run_id") or ""),
                    "status": "running",
                    "startedAt": started,
                    "endedAt": 0.0,
                    "serverNow": now,
                    "elapsed": max(0.0, now - started),
                    "retrying": bool(state.get("retrying")),
                    "unattended": bool(state.get("unattended")),
                }
            run_id = self._last_by_session.get(session_id)
            finished = self._finished.get(run_id or "")
            if finished is not None:
                started = float(finished.get("started_at") or 0.0)
                ended = float(finished.get("ended_at") or 0.0) or now
                if started > 0:
                    return {
                        "runId": run_id or "",
                        "status": "finished",
                        "startedAt": started,
                        "endedAt": ended,
                        "serverNow": now,
                        "elapsed": max(0.0, ended - started),
                        "retrying": False,
                        "unattended": bool(finished.get("unattended")),
                    }
        if ctx is None:
            return None
        return self._event_run_timing(ctx, session_id)

    def _event_run_timing(self, ctx: Any, session_id: str) -> dict[str, Any] | None:
        """# 事件回退计时：从最近非自动/非补充 user.message 起算（重启后/缓存淘汰可用）。Event fallback."""
        now = time.time()
        try:
            store = _store(ctx)
            row = store.query_one(ctx, "SELECT status FROM sessions WHERE id = ?", (session_id,))
            if row is None:
                return None
            session_running = str(row.get("status") or "") == "running"
            msgs = store.query(
                ctx,
                "SELECT seq, time, data FROM session_events WHERE session_id = ? "
                "AND type = 'user.message' ORDER BY seq DESC LIMIT 40",
                (session_id,),
            )
            start_seq = 0
            start_time = 0.0
            for item in msgs:
                try:
                    data = json.loads(str(item.get("data") or "{}"))
                except Exception:  # noqa: BLE001 - ignore malformed payload
                    data = {}
                if not isinstance(data, dict):
                    data = {}
                if data.get("autoResume") or data.get("steering"):
                    continue
                start_seq = int(item.get("seq") or 0)
                start_time = float(item.get("time") or 0.0)
                break
            rec = self._auto_get(ctx, session_id)
            if start_seq <= 0 or start_time <= 0:
                if rec is None:
                    return None
                start_time = float(rec.get("created_at") or now)
                start_seq = 0
            events = store.query(
                ctx,
                "SELECT seq, type, data, time FROM session_events WHERE session_id = ? AND seq > ? "
                "AND type IN ('run.start','run.end','run.error','run.interrupted','run.cancelled',"
                "'auto.retry.scheduled','auto.resume.started') ORDER BY seq ASC",
                (session_id, start_seq),
            )
            ended_at = 0.0
            started_any = False
            pending_retry = False
            for ev in events:
                etype = str(ev.get("type") or "")
                ts = float(ev.get("time") or 0.0)
                if etype == "run.start":
                    started_any = True
                    pending_retry = False
                elif etype in {"run.end", "run.error", "run.interrupted", "run.cancelled"}:
                    ended_at = max(ended_at, ts)
                elif etype == "auto.retry.scheduled":
                    pending_retry = True
                elif etype == "auto.resume.started":
                    pending_retry = False
            if session_running:
                pending = rec is not None or pending_retry or not started_any
                return {
                    "runId": str(rec.get("run_id") or "") if rec else "",
                    "status": "pending_resume" if pending else "running",
                    "startedAt": start_time,
                    "endedAt": 0.0,
                    "serverNow": now,
                    "elapsed": max(0.0, now - start_time),
                    "retrying": pending,
                    "unattended": bool(rec.get("unattended")) if rec else False,
                    "source": "events",
                }
            if ended_at > 0:
                return {
                    "runId": "",
                    "status": "finished",
                    "startedAt": start_time,
                    "endedAt": ended_at,
                    "serverNow": now,
                    "elapsed": max(0.0, ended_at - start_time),
                    "retrying": False,
                    "unattended": False,
                    "source": "events",
                }
            return None
        except Exception:  # noqa: BLE001 - timing fallback is best-effort
            return None

    def wait_session(
        self,
        ctx: Any,
        session_id: str,
        timeout: float | None = None,
        *,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        """# 等待会话当前/最近一次运行结束（可指定 run_id）；返回状态/错误/是否超时。Wait for a run."""
        with self._lock:
            state: dict[str, Any] | None = None
            if run_id:
                running = self._running.get(session_id)
                if running is not None and running.get("run_id") == run_id:
                    state = running
                else:
                    state = self._finished.get(run_id)
            else:
                state = self._running.get(session_id)
                if state is None:
                    last_id = self._last_by_session.get(session_id)
                    state = self._finished.get(last_id) if last_id else None
        if state is None:
            return {
                "ok": True,
                "session_id": session_id,
                "run_id": run_id or "",
                "status": "idle",
                "timed_out": False,
                "not_running": True,
                "cancelled": False,
                "unattended": False,
                "finish_reason": "",
                "stop_reason": "",
                "error": "",
                "retrying": False,
                "retry": None,
                "started_at": 0.0,
                "ended_at": 0.0,
            }
        done = state.get("done")
        finished = bool(done.wait(timeout)) if done is not None else True
        with self._lock:
            outcome = str(state.get("outcome") or ("running" if not finished else "ok"))
            return {
                "ok": True,
                "session_id": session_id,
                "run_id": str(state.get("run_id") or run_id or ""),
                "status": outcome,
                "timed_out": not finished,
                "not_running": False,
                "cancelled": outcome == "cancelled",
                "unattended": bool(state.get("unattended")),
                "finish_reason": str(state.get("finish_reason") or ""),
                "stop_reason": str(state.get("stop_reason") or ""),
                "error": str(state.get("error") or ""),
                "retrying": bool(state.get("retrying")),
                "retry": self._auto_public(state.get("retry")) if state.get("retry") else None,
                "started_at": float(state.get("started_at") or 0.0),
                "ended_at": float(state.get("ended_at") or 0.0),
            }

    def _prune_finished(self) -> None:
        """# 仅保留最近 64 个已完成运行态（调用方持锁）。Keep at most 64 finished run states."""
        while len(self._finished) > 64:
            oldest_run, oldest = next(iter(self._finished.items()))
            self._finished.pop(oldest_run, None)
            session = str(oldest.get("session_id") or "")
            if session and self._last_by_session.get(session) == oldest_run:
                self._last_by_session.pop(session, None)

    def _check_image_support(
        self,
        ctx: Any,
        user: str,
        row: dict[str, Any],
        payload: dict[str, Any],
        uploads: list[dict[str, Any]],
    ) -> None:
        """# 图片门禁：所选模型未声明图片输入时拒绝含图片的消息。Reject images for text-only models."""
        if not any(str(item.get("mime") or "").startswith("image/") for item in uploads):
            return
        effective = str(payload.get("model") or row["model"] or "").strip()[:120]
        try:
            llm = ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)
        except KeyError, AttributeError:
            # 最小单测 ctx 未挂 llm 服务：无法判定能力，放行由前端/上层保证。
            return
        if llm.supports_image(ctx, user, effective):
            return
        meta = llm.model_meta(ctx, user, effective)
        name = str(meta.get("name") or effective or "当前模型")
        raise ValueError(
            f"当前模型 {name}（{effective or '未指定'}）不支持图片输入；"
            "请在设置→模型目录勾选“图片”，或切换支持图片的模型"
        )

    def _uploads(
        self, ctx: Any, user: str, session_id: str, upload_ids: Any
    ) -> list[dict[str, Any]]:
        """# 读取本次消息关联的上传（限本人/本会话）。Load uploads for this turn."""
        if not isinstance(upload_ids, list) or not upload_ids:
            return []
        rows: list[dict[str, Any]] = []
        for uid in upload_ids[:20]:
            row = _store(ctx).query_one(
                ctx,
                "SELECT * FROM uploads WHERE id = ? AND owner = ? AND session_id = ?",
                (str(uid), user, session_id),
            )
            if row is not None:
                rows.append(row)
        return rows

    def _build_input(
        self,
        ctx: Any,
        payload: dict[str, Any],
        uploads: list[dict[str, Any]],
        *,
        context_text: str = "",
    ) -> tuple[list[dict[str, Any]], str]:
        """# 构造模型输入 blocks（文本 + 图片）与展示文本。Build model input blocks/display text."""
        text = str(payload.get("text") or "").strip()
        if len(text) > 20000:
            text = text[:20000] + "\n…（已截断）"
        parts: list[str] = []
        blocks: list[dict[str, Any]] = []
        if text:
            parts.append(text)
            blocks.append({"type": "text", "text": text})
        files: list[str] = []
        for item in uploads:
            if str(item["mime"]).startswith("image/"):
                try:
                    raw = Path(item["path"]).read_bytes()
                except OSError:
                    continue
                blocks.append(
                    {
                        "type": "image",
                        "data": base64.b64encode(raw).decode("ascii"),
                        "mimeType": item["mime"],
                    }
                )
                files.append(f"{item['filename']} (图片)")
            else:
                files.append(f"{item['filename']} -> {item['path']}")
        if files:
            note = "\n\n[上传文件]\n" + "\n".join(files)
            parts.append(note)
            if blocks and blocks[-1].get("type") == "text":
                blocks[-1]["text"] = str(blocks[-1]["text"]) + note
            else:
                blocks.append({"type": "text", "text": note.strip()})
        if context_text.strip():
            blocks.append({"type": "text", "text": context_text})
        if not blocks:
            blocks = [{"type": "text", "text": "（空消息）"}]
            parts = ["（空消息）"]
        return blocks, "\n".join(parts)

    def _run_thread(
        self,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        run_id: str,
        blocks: list[dict[str, Any]],
        uploads: list[dict[str, Any]],
        cancel: threading.Event,
        state: dict[str, Any],
    ) -> None:
        """# 运行线程入口：执行尝试→可重试失败时延迟续跑→最终收尾。Run thread with retry."""
        state["retrying"] = False
        state["retry"] = None
        outcome = "ok"
        error = ""
        error_code = ""
        current_blocks = list(blocks)
        try:
            while True:
                try:
                    if self._fake_mode():
                        self._run_fake(ctx, user, session_id, current_blocks, cancel, state)
                    else:
                        self._run_real(
                            ctx, user, role, session_id, current_blocks, cancel, state
                        )
                    outcome = str(state.get("outcome") or "ok")
                    if outcome == "running":
                        outcome = "ok"
                    error = str(state.get("error") or "")
                    error_code = str(state.get("error_code") or "")
                except Exception as exc:  # noqa: BLE001 - run boundary must settle
                    if cancel.is_set():
                        outcome = "cancelled"
                        error = _cap(state.get("stop_reason") or str(exc), 1200)
                        error_code = ""
                    else:
                        outcome = "failed"
                        error = _cap(str(exc), 1200)
                        error_code = self._auto_exception_code(exc)
                        state["error_code"] = error_code
                        try:
                            err_data: dict[str, Any] = {"message": error}
                            if error_code:
                                err_data["code"] = error_code
                            _store(ctx).append_event(ctx, session_id, "run.error", err_data)
                        except Exception:  # noqa: BLE001 - best-effort
                            pass
                if cancel.is_set():
                    outcome = "cancelled"
                    error = _cap(state.get("stop_reason") or error or "cancelled", 1200)
                    break
                if outcome == "ok":
                    error = ""
                    error_code = ""
                    break
                if state.get("background"):
                    break
                plan = self._auto_plan_failure(
                    ctx, user, role, session_id, state, error, error_code
                )
                if not plan.get("retry"):
                    outcome = "failed"
                    if plan.get("gave_up"):
                        max_attempts = int(plan.get("maxAttempts") or 0)
                        error = _cap(
                            "自动重试 " + str(max_attempts) + " 次后仍失败：" + error, 1200
                        )
                        state["error"] = error
                        state["error_code"] = error_code
                        self._auto_record_gave_up(
                            ctx, session_id, plan, error, error_code, state
                        )
                    elif plan.get("fatal"):
                        self._auto_record_skipped(
                            ctx, session_id, plan, error, error_code, state
                        )
                    break
                rec = plan["record"]
                state["outcome"] = "retrying"
                state["retrying"] = True
                state["retry"] = rec
                state["error"] = error
                state["error_code"] = error_code
                try:
                    store = _store(ctx)
                    store.execute(
                        ctx,
                        "UPDATE sessions SET status = 'running', updated_at = ? WHERE id = ?",
                        (store.now(), session_id),
                    )
                except Exception:  # noqa: BLE001 - best-effort
                    pass
                self._auto_record_scheduled(ctx, session_id, state, plan, error, error_code)
                next_at = float(rec.get("next_at") or 0.0)
                if not self._auto_wait_until(cancel, next_at):
                    outcome = "cancelled"
                    error = _cap(state.get("stop_reason") or "cancelled", 1200)
                    error_code = ""
                    break
                rec2 = self._auto_begin_attempt(ctx, rec)
                if rec2 is None:
                    outcome = "failed"
                    error = "自动重试已被取消"
                    break
                rec2 = self._auto_save(
                    ctx, {**rec2, "run_id": run_id, "updated_at": time.time()}
                )
                state["auto_resume"] = rec2
                state["retrying"] = False
                state["retry"] = None
                state["outcome"] = "running"
                state["error"] = ""
                state["error_code"] = ""
                state["finish_reason"] = ""
                prompt = self._auto_append_resume_message(ctx, session_id, rec2, state)
                current_blocks = [{"type": "text", "text": prompt}]
        finally:
            now_ts = time.time()
            stop_reason = str(state.get("stop_reason") or "")
            shutdown_suspend = cancel.is_set() and stop_reason == "shutdown"
            try:
                store = _store(ctx)
                if shutdown_suspend:
                    outcome = "cancelled"
                    error = _cap(error or "h2agent 停止，等待重启后续跑", 1200)
                    store.execute(
                        ctx,
                        "UPDATE sessions SET status = 'running', updated_at = ? WHERE id = ?",
                        (store.now(), session_id),
                    )
                    data: dict[str, Any] = {
                        "reason": "shutdown",
                        "message": "h2agent 停止，上一轮运行挂起，重启后自动继续",
                    }
                    if state.get("unattended"):
                        data["unattended"] = True
                    store.append_event(ctx, session_id, "run.interrupted", data)
                    state["outcome"] = "cancelled"
                    state["error"] = error
                elif cancel.is_set():
                    outcome = "cancelled"
                    error = _cap(stop_reason or error or "cancelled", 1200)
                    self._auto_delete(ctx, session_id)
                    store.execute(
                        ctx,
                        "UPDATE sessions SET status = 'idle', updated_at = ? WHERE id = ?",
                        (store.now(), session_id),
                    )
                    cancel_data: dict[str, Any] = {"reason": stop_reason or "user"}
                    if state.get("unattended"):
                        cancel_data["unattended"] = True
                    store.append_event(ctx, session_id, "run.cancelled", cancel_data)
                    try:
                        self._finalize_active_children(
                            ctx, session_id, "aborted", int(time.time() * 1000)
                        )
                    except Exception:  # noqa: BLE001 - child finalization must not break settle
                        pass
                    state["outcome"] = "cancelled"
                    state["error"] = error
                elif outcome == "failed":
                    self._auto_delete(ctx, session_id)
                    store.execute(
                        ctx,
                        "UPDATE sessions SET status = 'error', updated_at = ? WHERE id = ?",
                        (store.now(), session_id),
                    )
                    try:
                        self._finalize_active_children(
                            ctx, session_id, "error", int(time.time() * 1000)
                        )
                    except Exception:  # noqa: BLE001 - child finalization must not break settle
                        pass
                    state["outcome"] = "failed"
                    state["error"] = error
                    state["error_code"] = error_code
                else:
                    self._auto_delete(ctx, session_id)
                    store.execute(
                        ctx,
                        "UPDATE sessions SET status = 'idle', updated_at = ? WHERE id = ?",
                        (store.now(), session_id),
                    )
                    state["outcome"] = "ok"
                    state["error"] = ""
                    state["finish_reason"] = str(state.get("finish_reason") or "completed")
            except Exception:  # noqa: BLE001 - settle must not crash the run thread
                pass
            state["retrying"] = False
            state["retry"] = None
            with self._lock:
                current = self._running.pop(session_id, None)
                target = current if current is not None else state
                if target.get("outcome") in {None, "", "running"}:
                    target["outcome"] = outcome
                    target["error"] = error
                target["ended_at"] = now_ts
                target["done"].set()
                self._finished[run_id] = target
                self._last_by_session[session_id] = run_id
                self._prune_finished()
                lane = target.get("lane")
                if lane is not None:
                    lane.sessions.discard(session_id)
                    lane.touch()
            try:
                self._finalize_workspace(ctx, user, session_id)
            except Exception:  # noqa: BLE001 - workspace snapshot is best-effort
                pass
            try:
                ctx.module.load_module("h2agent/admin/feature_hooks").on_session_end(
                    ctx,
                    user,
                    session_id,
                    reason="run_end",
                    automation=bool(state.get("automation_run_id") or state.get("task_id")),
                    automation_failed=str(state.get("outcome") or "") == "failed",
                )
            except Exception:  # noqa: BLE001 - memory/skill hooks must never break runs
                pass
            steer_handoff = cancel.is_set() and state.get("stop_reason") == "steer"
            if not steer_handoff:
                try:
                    self._kick_queue(ctx, user, role, session_id)
                except Exception:  # noqa: BLE001 - queue kick must never break run settle
                    pass
            try:
                self._maybe_resume_wake(session_id, state.get("lane"))
            except Exception:  # noqa: BLE001 - wake support must not break run settle
                pass
            try:
                self.reap_idle_lanes(ctx)
            except Exception:  # noqa: BLE001 - reaping must never break run settle
                pass
            finalized = state.get("background_finalized")
            if isinstance(finalized, threading.Event):
                finalized.set()

    def _settle_error(
        self,
        ctx: Any,
        user: str,
        session_id: str,
        cancel: threading.Event,
        exc: Exception,
        *,
        state: dict[str, Any] | None = None,
    ) -> None:
        """# 运行异常收尾（取消则记 cancelled；无人值守事件带标记）。Settle a failed run."""
        try:
            unattended = bool(state and state.get("unattended"))
            if cancel.is_set():
                _store(ctx).execute(
                    ctx,
                    "UPDATE sessions SET status = 'idle', updated_at = ? WHERE id = ?",
                    (_store(ctx).now(), session_id),
                )
                data: dict[str, Any] = {"reason": str((state or {}).get("stop_reason") or "user")}
                if unattended:
                    data["unattended"] = True
                _store(ctx).append_event(ctx, session_id, "run.cancelled", data)
                try:
                    self._finalize_active_children(
                        ctx, session_id, "aborted", int(time.time() * 1000)
                    )
                except Exception:  # noqa: BLE001 - child finalization must not break settle
                    pass
                return
            message = _cap(str(exc), 1200)
            _store(ctx).execute(
                ctx,
                "UPDATE sessions SET status = 'error', updated_at = ? WHERE id = ?",
                (_store(ctx).now(), session_id),
            )
            data = {"message": message}
            if unattended:
                data["unattended"] = True
            _store(ctx).append_event(ctx, session_id, "run.error", data)
            try:
                self._finalize_active_children(
                    ctx, session_id, "error", int(time.time() * 1000)
                )
            except Exception:  # noqa: BLE001 - child finalization must not break settle
                pass
        except Exception:  # noqa: BLE001 - settle best-effort
            pass

    def _fake_failure_spec(self, prompt: str) -> tuple[str, str, int] | None:
        """# 测试钩子：识别 [fake-transient=N]/[fake-fatal=QUOTA] 标记。Test failure marker."""
        match = re.search(r"\[fake-(transient|fatal)(?:=([A-Za-z0-9_]+))?\]", prompt)
        if not match:
            return None
        kind = match.group(1)
        raw = str(match.group(2) or "")
        if kind == "transient":
            code = "TIMEOUT"
            try:
                times = int(raw) if raw else 1
            except ValueError:
                times = 1
        else:
            code = (raw or "QUOTA").upper()
            times = 1
        return kind, code, max(1, times)

    def _run_fake(
        self,
        ctx: Any,
        user: str,
        session_id: str,
        blocks: list[dict[str, Any]],
        cancel: threading.Event,
        state: dict[str, Any] | None = None,
    ) -> None:
        """# 假引擎：确定性事件序列（不联网）。Deterministic fake engine."""
        prompt = "\n".join(
            str(block.get("text") or "") for block in blocks if block.get("type") == "text"
        )
        turn_data: dict[str, Any] = {"fake": True}
        if state is not None and state.get("unattended"):
            turn_data["unattended"] = True
        _store(ctx).append_event(ctx, session_id, "turn.start", turn_data)
        time.sleep(0.12)
        if cancel.is_set():
            raise RuntimeError("cancelled")
        spec = self._fake_failure_spec(prompt)
        if spec is not None:
            kind, code, times = spec
            fail = False
            if kind == "fatal":
                fail = True
            else:
                with self._lock:
                    count = int(getattr(self, "_fake_fail_counts", {}).get(session_id, 0))
                    fail = count < times
                    if fail:
                        if not hasattr(self, "_fake_fail_counts"):
                            self._fake_fail_counts = {}
                        self._fake_fail_counts[session_id] = count + 1
            if fail:
                if kind == "transient":
                    message = f"（fake engine）模拟 API 连接超时（{code}）"
                else:
                    message = f"（fake engine）模拟不可重试 API 错误（{code}）"
                _store(ctx).append_event(
                    ctx, session_id, "turn.end", {"reason": "error", "error": message, "code": code}
                )
                _store(ctx).append_event(
                    ctx, session_id, "run.error", {"message": message, "code": code}
                )
                _store(ctx).append_event(
                    ctx, session_id, "run.end", {"finishReason": "error", "finalResponse": ""}
                )
                # 状态由 _run_thread 统一收尾：可重试失败保持 running，避免前端轮询到短暂 idle 而停止。
                if state is not None:
                    state["outcome"] = "failed"
                    state["error"] = message
                    state["error_code"] = code
                    state["finish_reason"] = "error"
                return
        slow = re.search(r"\[fake-slow=(\d+(?:\.\d+)?)\]", prompt)
        if slow:
            try:
                seconds = max(0.0, min(float(slow.group(1)), 60.0))
            except ValueError:
                seconds = 0.0
            end_at = time.time() + seconds
            while time.time() < end_at:
                if cancel.wait(0.1):
                    raise RuntimeError("cancelled")
        if "tool" in prompt.lower():
            _store(ctx).append_event(
                ctx,
                session_id,
                "tool.call",
                {"callId": "fake-call-1", "name": "read", "arguments": '{"path":"README.md"}'},
            )
            _store(ctx).append_event(
                ctx,
                session_id,
                "tool.result",
                {
                    "callId": "fake-call-1",
                    "name": "read",
                    "text": "（fake engine）工具结果",
                    "isError": False,
                },
            )
        if "team" in prompt.lower():
            child = "fake-child-1"
            _store(ctx).append_event(
                ctx,
                session_id,
                "subagent.start",
                {"agentSessionId": child, "parentSessionId": session_id},
            )
            _store(ctx).append_event(
                ctx,
                session_id,
                "subagent.catalog",
                {
                    "agentSessionId": child,
                    "name": "helper",
                    "label": "fake helper",
                    "mode": "continuable",
                },
            )
            _store(ctx).append_event(
                ctx, session_id, "subagent.status", {"agentSessionId": child, "status": "running"}
            )
            _store(ctx).append_event(
                ctx,
                session_id,
                "tool.call",
                {
                    "callId": "fake-team-task",
                    "name": "team_task_create",
                    "arguments": (
                        '{"subject":"fake team task","description":"fake team task description"}'
                    ),
                },
            )
            _store(ctx).append_event(
                ctx,
                session_id,
                "tool.result",
                {
                    "callId": "fake-team-task",
                    "name": "team_task_create",
                    "text": "task-fake-1 created",
                    "isError": False,
                },
            )
            _store(ctx).append_event(
                ctx,
                session_id,
                "subagent.tool.call",
                {
                    "agentSessionId": child,
                    "callId": "fake-sub-call",
                    "name": "read",
                    "arguments": '{"path":"README.md"}',
                },
            )
            _store(ctx).append_event(
                ctx,
                session_id,
                "subagent.tool.result",
                {
                    "agentSessionId": child,
                    "callId": "fake-sub-call",
                    "name": "read",
                    "text": "（fake engine）子代理工具结果",
                    "isError": False,
                },
            )
            _store(ctx).append_event(
                ctx,
                session_id,
                "subagent.message",
                {"agentSessionId": child, "text": "（fake engine）子代理回复", "usage": {}},
            )
            _store(ctx).append_event(
                ctx,
                session_id,
                "subagent.turn.end",
                {"agentSessionId": child, "reason": "completed", "error": ""},
            )
            _store(ctx).append_event(
                ctx, session_id, "subagent.status", {"agentSessionId": child, "status": "idle"}
            )
        if "approval" in prompt.lower():
            await_approval = self._fake_approval(ctx, user, session_id)
            if await_approval == "rejected":
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "assistant.message",
                    {"text": "（fake engine）审批被拒绝，未执行受保护操作。"},
                )
                _store(ctx).append_event(ctx, session_id, "turn.end", {"reason": "completed"})
                _store(ctx).append_event(ctx, session_id, "run.end", {"finishReason": "completed"})
                if state is not None:
                    state["outcome"] = "ok"
                    state["finish_reason"] = "completed"
                return
        reply = "（fake engine）已收到：" + (" ".join(prompt.split())[:200] or "（空）")
        _store(ctx).append_event(ctx, session_id, "assistant.message", {"text": reply})
        _store(ctx).append_event(ctx, session_id, "turn.end", {"reason": "completed"})
        _store(ctx).append_event(ctx, session_id, "run.end", {"finishReason": "completed"})
        if state is not None:
            state["outcome"] = "ok"
            state["finish_reason"] = "completed"

    def _fake_approval(self, ctx: Any, user: str, session_id: str) -> str:
        """# 假引擎审批（核心示例）：无人值守自动拒绝；否则写 DB + 等待决定/本会话授权。Fake approval request."""
        state = self._running.get(session_id) or {}
        if state.get("unattended"):
            payload = {
                "toolName": "write",
                "callId": "fake-call-approval",
                "reason": "h2agent-guard:core: （fake engine）示例核心写入审批",
            }
            self._auto_reject_approval(
                ctx,
                user,
                str(state.get("role") or "user"),
                session_id,
                payload,
                core=True,
            )
            return "rejected"
        approval_id = _uid("ap")
        row = _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
        owner = row["owner"] if row else user
        if row is not None and bool(row["core_grant"]):
            _store(ctx).append_event(
                ctx,
                session_id,
                "approval.auto",
                {
                    "toolName": "write",
                    "callId": "fake-call-approval",
                    "reason": "h2agent-guard:core: （fake engine）会话授权自动允许",
                },
            )
            return "allowed-once"
        _store(ctx).execute(
            ctx,
            "INSERT INTO approvals(id, session_id, owner, tool_name, call_id, reason, scope, "
            "status, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                approval_id,
                session_id,
                owner,
                "write",
                "fake-call-approval",
                "h2agent-guard:core: （fake engine）示例核心写入审批",
                "core",
                "pending",
                _store(ctx).now(),
            ),
        )
        _store(ctx).append_event(
            ctx,
            session_id,
            "approval.request",
            {
                "id": approval_id,
                "toolName": "write",
                "callId": "fake-call-approval",
                "reason": "h2agent-guard:core: （fake engine）示例核心写入审批",
                "core": True,
            },
        )
        waiter = {"event": threading.Event(), "outcome": None}
        self._approval_waiters[approval_id] = waiter
        waiter["event"].wait(timeout=APPROVAL_TIMEOUT)
        self._approval_waiters.pop(approval_id, None)
        return str(waiter["outcome"] or "rejected")

    def _run_real(
        self,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        blocks: list[dict[str, Any]],
        cancel: threading.Event,
        state: dict[str, Any] | None = None,
    ) -> None:
        """# 真实 SDK 运行：取泳道→恢复/新建会话→运行→投影事件。Real SDK run."""
        if state is not None and state.get("background"):
            self._run_wake_wait(ctx, user, session_id, state)
            return
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        llm = ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)
        row = _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
        if row is None:
            raise LookupError("session not found")
        cfg = llm.runtime_provider(ctx, user)
        if not cfg["api_key"]:
            raise RuntimeError("未配置模型 API Key，请到「设置 → 模型与密钥」填写后重试")
        if str(row["provider"]) == cfg["provider_type"]:
            cfg = dict(cfg)
            cfg["model"] = str(row["model"] or cfg["model"])
            if str(row["reasoning"]) in REASONING_MAP:
                cfg["reasoning"] = str(row["reasoning"])
            if cfg["model"] not in cfg["models"]:
                cfg["models"] = [cfg["model"], *cfg["models"]]
        home.ensure_user(ctx, user, role)
        self._validate_workspace(ctx, user, role, row["workspace_path"])
        runtime = home.runtime_config(ctx, user)
        desired_key = self._lane_key(user, row, cfg, runtime)
        self._release_session_lanes(ctx, user, session_id, desired_key)
        lane = self._ensure_lane(ctx, user, role, row, cfg, home, runtime=runtime)
        if state is not None and state.get("keep_lane"):
            with self._lock:
                lane.keep_sessions.add(session_id)
        run_start: dict[str, Any] = {
            "runId": (state or self._running.get(session_id, {})).get("run_id")
        }
        if state is not None and state.get("unattended"):
            run_start["unattended"] = True
        _store(ctx).append_event(ctx, session_id, "run.start", run_start)
        _store(ctx).append_event(ctx, session_id, "turn.start", {})
        watcher = lane.wake_watchers.get(session_id)
        if watcher is not None:
            watcher.pause()
        prelude_note = watcher.record_seen if watcher is not None else None
        sess = lane.handles.get(session_id)
        if sess is None:
            existing = self._has_dsh_session(ctx, home, user, session_id)
            if existing:
                sess = lane.harness.resume_session(
                    session_id, {"permission_mode": row["permission"]}
                )
            else:
                sess = lane.harness.start_session(session_id)
                try:
                    sess.run(
                        "/permission " + row["permission"],
                        on_notification=prelude_note,
                    )
                except Exception:  # noqa: BLE001 - permission command is best-effort prelude
                    pass
            lane.handles[session_id] = sess
            lane.permissions[session_id] = str(row["permission"])
        elif lane.permissions.get(session_id) != str(row["permission"]):
            try:
                sess.run(
                    "/permission " + str(row["permission"]),
                    on_notification=prelude_note,
                )
                lane.permissions[session_id] = str(row["permission"])
            except Exception:  # noqa: BLE001 - permission command is best-effort prelude
                pass
        watcher = self._ensure_wake_watcher(
            lane, ctx, user, role, session_id, paused=True
        )
        if watcher is not None:
            watcher.pause()

        seen: dict[str, Any] = {"turn_end": False, "error": "", "error_code": ""}

        def on_note(notification: Any) -> None:
            if watcher is not None:
                watcher.record_seen(notification)
            info = self._on_notification(ctx, user, session_id, notification)
            if info.get("turn_end"):
                seen["turn_end"] = True
            if info.get("error"):
                seen["error"] = str(info["error"])
            if info.get("error_code"):
                seen["error_code"] = str(info["error_code"])

        try:
            query_text = " ".join(
                str(block.get("text") or "") for block in blocks if block.get("type") == "text"
            )
            ctx.module.load_module("h2agent/admin/feature_hooks").prepare_recall(
                ctx, user, session_id, query_text
            )
        except Exception:  # noqa: BLE001 - recall injection must never block a run
            pass
        result = sess.run(blocks, on_notification=on_note)
        if cancel.is_set():
            raise RuntimeError("cancelled")
        finish = getattr(result, "finish_reason", None) or "completed"
        failure = str(seen["error"] or "")
        if not seen["turn_end"]:
            _store(ctx).append_event(ctx, session_id, "turn.end", {"reason": finish})
            if finish == "error" and not seen["error"]:
                message = (
                    _cap(getattr(result, "final_response", ""), 1200) or "运行结束但无响应（error）"
                )
                failure = failure or message
                _store(ctx).append_event(ctx, session_id, "run.error", {"message": message})
        if state is not None:
            state["finish_reason"] = finish
            if finish == "error" or failure:
                state["outcome"] = "failed"
                state["error"] = _cap(failure or "模型或运行时返回错误（error）", 1200)
                state["error_code"] = str(seen["error_code"] or "")
            else:
                state["outcome"] = "ok"
        run_end = {
            "finishReason": finish,
            "finalResponse": _cap(getattr(result, "final_response", ""), 4000),
        }
        if state is not None and state.get("unattended"):
            run_end["unattended"] = True
        _store(ctx).append_event(ctx, session_id, "run.end", run_end)
        # 状态由 _run_thread 统一收尾：成功 idle / 可重试失败保持 running / 最终失败 error。

    def _validate_workspace(self, ctx: Any, user: str, role: str, path: str) -> None:
        """# 运行前校验工作区仍在允许范围。Validate the workspace before running."""
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        target = Path(path)
        if not target.is_dir():
            raise RuntimeError("会话工作区不存在：" + str(path))
        if role == "system":
            return
        own = home.workspace_root(ctx, user)
        if not _within(target, own):
            raise RuntimeError("非 system 会话工作区只能位于自己的 .h2/workspace/<user>/ 内")

    def _has_dsh_session(self, ctx: Any, home: Any, user: str, session_id: str) -> bool:
        """# DSH 会话日志是否已存在。Whether a DSH session log exists."""
        root = home.session_root(ctx, user)
        if not root.is_dir():
            return False
        return any(root.glob(f"*/{session_id}"))
