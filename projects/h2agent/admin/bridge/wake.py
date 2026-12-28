"""
# h2agent Bridge 后台唤醒监听 / h2agent Bridge background wake watcher

监听真实 DSH 会话的 session.event 通知：前台运行期间暂停读取并记录已投影的事件序号，前台结束后
按序号补投后台唤醒（如 dsh-sdk 子代理完成触发的 root turn），将其纳入 H2agent 运行状态与事件投影。
Watches real DSH session notifications per session: pauses while a foreground run is active, records
foreground event sequences, and projects later background wake turns with H2agent run state.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import threading
import time
from typing import Any

from .helpers import _cap, _store, _uid

WAKE_POLL_SECONDS = 0.5


def _session_event(notification: Any) -> tuple[str, dict[str, Any] | None, int | None]:
    """# 取 session.event 通知的会话/事件/seq。Extract session, event and seq from a notification."""
    try:
        method = str(getattr(notification, "method", "") or "")
        payload = getattr(notification, "payload", None)
        if method != "session.event" or not isinstance(payload, dict):
            return "", None, None
        session_id = str(payload.get("sessionId") or "")
        event = payload.get("event")
        if not isinstance(event, dict):
            return session_id, None, None
        seq = event.get("seq")
        if isinstance(seq, bool) or not isinstance(seq, int):
            seq = None
        return session_id, event, seq
    except Exception:  # noqa: BLE001 - notification shape is runtime-owned
        return "", None, None


def _assistant_text(data: Any) -> str:
    """# 取 assistant/message 事件文本。Assistant message text from event data."""
    if not isinstance(data, dict):
        return ""
    message = data.get("message")
    content = message.get("content") if isinstance(message, dict) else data.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    text = data.get("text")
    return text if isinstance(text, str) else ""


def _turn_finish(event: dict[str, Any]) -> str:
    """# turn/end 的结束原因。Finish kind from a turn/end event."""
    data = event.get("data")
    if not isinstance(data, dict):
        return "completed"
    reason = data.get("reason")
    kind = reason.get("kind") if isinstance(reason, dict) else reason
    return str(kind or "completed")


class WakeWatcher:
    """# 单个真实 DSH 会话的后台唤醒监听器。Background wake watcher for one DSH session."""

    def __init__(
        self,
        bridge: Any,
        lane: Any,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        *,
        paused: bool = False,
    ) -> None:
        """# 打开会话树通知订阅（调用方处理失败）。Open the session-tree notification subscription."""
        self.bridge = bridge
        self.lane = lane
        self.ctx = ctx
        self.user = user
        self.role = role
        self.session_id = session_id
        self._subscription = lane.harness.client.subscribe_session_notifications(session_id)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._cond = threading.Condition()
        self._paused = bool(paused)
        self._processing = False
        self._pending: list[Any] = []
        self._seen: dict[str, int] = {}
        self._active_state: dict[str, Any] | None = None

    def start(self) -> None:
        """# 启动监听线程。Start the watcher thread."""
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._loop, name=f"h2agent-wake-{self.session_id[-8:]}", daemon=True
        )
        self._thread.start()

    def pause(self) -> None:
        """# 暂停读取并等待在途事件处理完。Pause reading until a foreground run leaves."""
        with self._cond:
            self._paused = True
            while self._processing and not self._stop.is_set():
                self._cond.wait(0.05)

    def resume(self) -> None:
        """# 恢复读取。Resume reading after a foreground run."""
        with self._cond:
            if self._stop.is_set():
                return
            self._paused = False
            self._cond.notify_all()

    def record_seen(self, notification: Any) -> None:
        """# 标记前台已处理的事件序号。Record an event seq already handled by the foreground run."""
        session_id, _event, seq = _session_event(notification)
        if not session_id or seq is None:
            return
        with self._cond:
            current = self._seen.get(session_id)
            if current is None or seq > current:
                self._seen[session_id] = seq

    def close(self) -> None:
        """# 停止监听并释放订阅。Stop the watcher and release its subscription."""
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
            state = self._active_state
            self._active_state = None
        if state is not None:
            try:
                self.bridge._complete_wake_run(state, "error", "lane closed", "")
            except Exception:  # noqa: BLE001 - teardown best effort
                pass
        try:
            self._subscription.close()
        except Exception:  # noqa: BLE001 - runtime may be closed
            pass
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.5)

    def _foreground_active(self) -> bool:
        """# 是否存在前台运行状态。Whether a foreground run state exists."""
        try:
            return bool(self.bridge._wake_foreground_active(self.session_id))
        except Exception:  # noqa: BLE001 - bridge may be shutting down
            return False

    def _loop(self) -> None:
        """# 监听循环：暂停、去重并补投后台事件。Watch loop with pause and seq de-duplication."""
        try:
            while not self._stop.is_set():
                if self._foreground_active():
                    self._stop.wait(0.1)
                    continue
                with self._cond:
                    while self._paused and not self._stop.is_set():
                        self._cond.wait(0.2)
                    if self._stop.is_set():
                        break
                    note = self._pending.pop(0) if self._pending else None
                if note is None:
                    try:
                        note = self._subscription.next(timeout_seconds=WAKE_POLL_SECONDS)
                    except TimeoutError:
                        continue
                    except Exception:  # noqa: BLE001 - runtime closed
                        break
                if self._stop.is_set():
                    break
                if self._foreground_active():
                    with self._cond:
                        self._pending.insert(0, note)
                    continue
                with self._cond:
                    if self._paused:
                        self._pending.insert(0, note)
                        continue
                    self._processing = True
                try:
                    self._handle(note)
                finally:
                    with self._cond:
                        self._processing = False
                        self._cond.notify_all()
        finally:
            with self._cond:
                state = self._active_state
                self._active_state = None
            if state is not None:
                try:
                    self.bridge._complete_wake_run(state, "error", "watcher stopped", "")
                except Exception:  # noqa: BLE001 - teardown best effort
                    pass

    def _begin_wake(self, notification: Any) -> bool:
        """# 为 root turn 建立后台运行；需要时退回待处理队列。Start a background run for a root turn."""
        with self._cond:
            active = self._active_state
        if active is not None:
            return True
        if self._foreground_active():
            with self._cond:
                self._pending.insert(0, notification)
            return False
        state = self.bridge._start_wake_run(
            self.ctx, self.user, self.role, self.session_id, self.lane
        )
        if state is None:
            if self._foreground_active():
                with self._cond:
                    self._pending.insert(0, notification)
                return False
            return True
        with self._cond:
            self._active_state = state
        return True

    def _wait_finalized(self, state: dict[str, Any]) -> None:
        """# 等后台运行收尾完成后再读取下一事件。Wait for the background run finalizer."""
        event = state.get("background_finalized")
        if not isinstance(event, threading.Event):
            return
        while not event.wait(0.2):
            if self._stop.is_set():
                return

    def _handle(self, notification: Any) -> None:
        """# 投影一个已去重事件，并管理后台运行边界。Project a fresh event and manage wake bounds."""
        session_id, event, seq = _session_event(notification)
        if not session_id or not isinstance(event, dict):
            return
        with self._cond:
            seen = self._seen.get(session_id)
        if seq is not None and seen is not None and seq <= seen:
            return
        etype = str(event.get("type") or "")
        root = session_id == self.session_id
        if root and etype == "turn/start" and not self._begin_wake(notification):
            return
        try:
            info = self.bridge._on_notification(
                self.ctx, self.user, self.session_id, notification
            )
        except Exception as exc:  # noqa: BLE001 - projection failure must still settle a wake run
            info = {"turn_end": False, "error": _cap(str(exc), 400), "error_code": "projection"}
        if seq is not None:
            with self._cond:
                current = self._seen.get(session_id)
                if current is None or seq > current:
                    self._seen[session_id] = seq
        if root and etype == "assistant/message":
            text = _assistant_text(event.get("data"))
            if text:
                with self._cond:
                    active = self._active_state
                if active is not None:
                    active["wake_final"] = _cap(text, 4000)
        if root and etype == "turn/end":
            with self._cond:
                active = self._active_state
                self._active_state = None
            if active is not None:
                finish = "error" if info.get("error") else _turn_finish(event)
                try:
                    self.bridge._complete_wake_run(
                        active,
                        finish,
                        str(info.get("error") or ""),
                        str(info.get("error_code") or ""),
                    )
                except Exception:  # noqa: BLE001 - settle waiters best effort
                    pass
                self._wait_finalized(active)


class WakeMixin:
    """# 后台唤醒运行与监听器生命周期 mixin。Background wake run and watcher lifecycle mixin."""

    def _ensure_wake_watcher(
        self,
        lane: Any,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        *,
        paused: bool = True,
    ) -> Any:
        """# 取得或创建会话唤醒监听器。Get or create the wake watcher for a session."""
        watcher = lane.wake_watchers.get(session_id)
        if watcher is not None:
            return watcher
        try:
            if getattr(lane, "stop", None) is not None and lane.stop.is_set():
                return None
            watcher = WakeWatcher(
                self, lane, ctx, user, role, session_id, paused=bool(paused)
            )
            watcher.start()
        except Exception:  # noqa: BLE001 - wake support must not block a foreground run
            return None
        lane.wake_watchers[session_id] = watcher
        return watcher

    def _wake_foreground_active(self, session_id: str) -> bool:
        """# 会话是否处于前台运行（非后台唤醒）。Whether a foreground run is active."""
        with self._lock:
            state = self._running.get(session_id)
            return bool(state is not None and not state.get("background"))

    def _maybe_resume_wake(self, session_id: str, lane: Any) -> None:
        """# 前台运行结束且无排队前台运行时恢复监听。Resume the watcher after foreground settles."""
        if lane is None:
            return
        watcher = lane.wake_watchers.get(session_id)
        if watcher is None:
            return
        if self._wake_foreground_active(session_id):
            return
        try:
            watcher.resume()
        except Exception:  # noqa: BLE001 - wake support must not break run finalization
            pass

    def _start_wake_run(
        self, ctx: Any, user: str, role: str, session_id: str, lane: Any
    ) -> dict[str, Any] | None:
        """# 为已开始的 DSH 后台 root turn 建立后台 h2agent 运行。Start a background wake run."""
        with self._lock:
            if session_id in self._running:
                return None
            state: dict[str, Any] = {
                "run_id": _uid("run"),
                "cancel": threading.Event(),
                "role": role,
                "lane": lane,
                "unattended": False,
                "keep_lane": False,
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
                "automation_run_id": "",
                "task_id": "",
                "background": True,
                "background_done": threading.Event(),
                "background_finalized": threading.Event(),
                "wake_finish": "",
                "wake_error": "",
                "wake_error_code": "",
                "wake_final": "",
            }
            self._running[session_id] = state
            lane.sessions.add(session_id)
        thread = threading.Thread(
            target=self._run_thread,
            args=(
                ctx,
                user,
                role,
                session_id,
                state["run_id"],
                [],
                [],
                state["cancel"],
                state,
            ),
            name="h2agent-background-run",
            daemon=True,
        )
        state["thread"] = thread
        try:
            store = _store(ctx)
            row = store.query_one(
                ctx, "SELECT owner FROM sessions WHERE id = ?", (session_id,)
            )
            if row is None or str(row["owner"]) != user:
                raise LookupError("session not found")
            store.execute(
                ctx,
                "UPDATE sessions SET status = 'running', updated_at = ? WHERE id = ?",
                (store.now(), session_id),
            )
            store.append_event(ctx, session_id, "run.start", {"runId": state["run_id"]})
        except Exception:  # noqa: BLE001 - background wake startup is best effort
            with self._lock:
                if self._running.get(session_id) is state:
                    self._running.pop(session_id, None)
                lane.sessions.discard(session_id)
            state["done"].set()
            state["background_done"].set()
            state["background_finalized"].set()
            return None
        try:
            thread.start()
        except Exception:  # noqa: BLE001 - thread start failure must not poison the session
            with self._lock:
                if self._running.get(session_id) is state:
                    self._running.pop(session_id, None)
                lane.sessions.discard(session_id)
            state["done"].set()
            state["background_done"].set()
            state["background_finalized"].set()
            return None
        return state

    def _complete_wake_run(
        self,
        state: dict[str, Any],
        finish: str,
        error: str,
        error_code: str,
    ) -> None:
        """# 记录后台 root turn 的结束并唤醒等待线程。Complete a background wake turn."""
        state["wake_finish"] = str(finish or "completed")
        state["wake_error"] = _cap(str(error or ""), 1200)
        state["wake_error_code"] = str(error_code or "")
        done = state.get("background_done")
        if isinstance(done, threading.Event):
            done.set()

    def _run_wake_wait(
        self, ctx: Any, user: str, session_id: str, state: dict[str, Any]
    ) -> None:
        """# 后台运行线程等待 root turn 结束并补 run.end。Wait for a background turn and record it."""
        done = state.get("background_done")
        cancel = state.get("cancel")
        if not isinstance(done, threading.Event) or not isinstance(cancel, threading.Event):
            raise RuntimeError("后台唤醒状态无效")
        while not done.wait(0.25):
            if cancel.is_set():
                raise RuntimeError("cancelled")
        if cancel.is_set():
            raise RuntimeError("cancelled")
        finish = str(state.get("wake_finish") or "completed")
        error = str(state.get("wake_error") or "")
        if finish == "error" and not error:
            error = "模型或运行时返回错误（无详细信息）"
        state["finish_reason"] = finish
        state["outcome"] = "failed" if (finish == "error" or error) else "ok"
        state["error"] = _cap(error, 1200)
        state["error_code"] = str(state.get("wake_error_code") or "")
        _store(ctx).append_event(
            ctx,
            session_id,
            "run.end",
            {
                "finishReason": finish,
                "finalResponse": _cap(str(state.get("wake_final") or ""), 4000),
            },
        )
