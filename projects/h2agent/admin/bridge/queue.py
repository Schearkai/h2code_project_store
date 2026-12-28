"""
# h2agent Bridge 排队与插队 / h2agent Bridge busy queue and steer

QueueMixin 管理繁忙会话的消息队列（入队/查看/淘汰/移除/防重入驱动/失败续跑）与实时补充插队
（steer）：运行中不停止当前轮，经泳道守卫插件回环通道把新指令投入 DSH Agent 的 next-step inbox，
由模型在下一步自行结合调整；通道不可用时回退为普通排队（仍不停止当前轮）。
QueueMixin manages per-session busy queues and live steering: while a run is active it delivers the
new instruction to the running DSH Agent's next-step inbox via the guard loopback bridge (no
cancellation), letting the model adjust at its next step; if unavailable it falls back to queueing
without stopping the current turn.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import http.client
import json
import threading
import time
import uuid
from typing import Any

from .helpers import _cap, _store, _uid


class QueueMixin:
    """# 队列/插队 mixin。Queue and steer mixin."""

    def queue_state(self, session_id: str) -> list[dict[str, Any]]:
        """# 当前会话排队中的消息（不含内部 payload）。Queued messages view."""
        with self._lock:
            items = self._queued.get(session_id) or []
            return [
                {
                    "queue_id": item["queue_id"],
                    "text": item.get("text", ""),
                    "created_at": item.get("created_at", 0),
                }
                for item in items
            ]

    def enqueue_run(
        self,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        payload: dict[str, Any],
        *,
        front: bool = False,
    ) -> dict[str, Any]:
        """# 运行中把消息加入队列（front=True 插队到最前）。Queue a message for a busy session."""
        row = _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
        if row is None or row["owner"] != user:
            raise LookupError("session not found")
        data = dict(payload if isinstance(payload, dict) else {})
        text = str(data.get("text") or "")
        if not text.strip() and not (data.get("upload_ids") or []):
            raise ValueError("请输入消息")
        item = {
            "queue_id": _uid("q"),
            "text": text,
            "created_at": time.time(),
            "role": role,
            "payload": data,
        }
        with self._lock:
            items = self._queued.setdefault(session_id, [])
            if front:
                items.insert(0, item)
            else:
                items.append(item)
            running = self._running.get(session_id)
            if running is not None and running.get("retrying"):
                # 用户新消息/插队接管：取消待重试的等待，当前 run 收尾后立即处理队列。
                running["stop_reason"] = "user_supersede"
                running["cancel"].set()
            elif running is None:
                # 没有活跃 run，但可能处于重启续跑定时等待；新消息优先，取消待续跑记录。
                if self._auto_clear_pending(ctx, session_id, "user_message"):
                    try:
                        self._kick_queue(ctx, user, role, session_id)
                    except Exception:  # noqa: BLE001 - queue kick best-effort
                        pass
        return {"ok": True, "queued": True, "session_id": session_id, "queue_id": item["queue_id"]}

    def promote_queued(self, session_id: str, queue_id: str) -> bool:
        """# 把已排队消息移到队首。Move one queued message to the front."""
        with self._lock:
            items = self._queued.get(session_id) or []
            found = next((item for item in items if item["queue_id"] == queue_id), None)
            if found is None:
                return False
            items = [item for item in items if item["queue_id"] != queue_id]
            items.insert(0, found)
            self._queued[session_id] = items
            return True

    def remove_queued(self, session_id: str, queue_id: str) -> dict[str, Any]:
        """# 移除一条排队消息。Remove one queued message."""
        with self._lock:
            items = self._queued.get(session_id) or []
            kept = [item for item in items if item["queue_id"] != queue_id]
            if kept:
                self._queued[session_id] = kept
            else:
                self._queued.pop(session_id, None)
            return {"ok": True, "removed": len(kept) != len(items)}

    def _kick_queue(self, ctx: Any, user: str, role: str, session_id: str) -> None:
        """# 空闲时启动队首消息（防重入）。Start the queue head when idle."""
        with self._lock:
            if session_id in self._running or session_id in self._draining:
                return
            items = self._queued.get(session_id) or []
            if not items:
                return
            item = items.pop(0)
            if items:
                self._queued[session_id] = items
            else:
                self._queued.pop(session_id, None)
            self._draining.add(session_id)
        threading.Thread(
            target=self._run_queued,
            args=(ctx, user, role, session_id, item),
            daemon=True,
        ).start()

    def _run_queued(
        self,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        item: dict[str, Any],
    ) -> None:
        """# 执行一条排队消息；失败写事件并继续后续队列。Run one queued message."""
        started = False
        try:
            self.start_run(ctx, user, role, session_id, dict(item.get("payload") or {}))
            started = True
        except Exception as exc:  # noqa: BLE001 - queue item failure must be reported
            try:
                _store(ctx).append_event(
                    ctx,
                    session_id,
                    "run.queue_error",
                    {
                        "queueId": item.get("queue_id"),
                        "text": _cap(item.get("text", ""), 300),
                        "error": _cap(str(exc), 600),
                    },
                )
            except Exception:  # noqa: BLE001 - best-effort event
                pass
        finally:
            with self._lock:
                self._draining.discard(session_id)
            if not started:
                self._kick_queue(ctx, user, role, session_id)

    def steer_run(
        self,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        payload: dict[str, Any] | None = None,
        *,
        queue_id: str = "",
    ) -> dict[str, Any]:
        """# 实时补充插队：不停止当前轮，把新指令投给运行中 Agent 的下一步；失败回退排队。
        Live steer: deliver the new instruction to the running Agent's next step without stopping
        the current turn; fall back to queueing (still without stopping) when unavailable."""
        row = _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
        if row is None or row["owner"] != user:
            raise LookupError("session not found")
        running = self.is_running(session_id)
        if payload is not None:
            data = dict(payload if isinstance(payload, dict) else {})
            text = str(data.get("text") or "")
            uploads = data.get("upload_ids") or []
            if not text.strip() and not uploads:
                raise ValueError("请输入消息")
            if not running:
                queued = self.enqueue_run(ctx, user, role, session_id, data, front=True)
                self._kick_queue(ctx, user, role, session_id)
                return {**queued, "steered": False, "session_id": session_id}
            if text.strip() and not uploads:
                with self._lock:
                    state = self._running.get(session_id)
                    lane = state.get("lane") if state else None
                live = self._steer_live(lane, session_id, text)
                if live.get("ok"):
                    self._record_steering_message(ctx, session_id, text)
                    return {
                        "ok": True,
                        "steered": True,
                        "mode": "steer",
                        "message_id": str(live.get("message_id") or ""),
                        "session_id": session_id,
                    }
                queued = self.enqueue_run(ctx, user, role, session_id, data)
                return {
                    **queued,
                    "steered": False,
                    "fallback": "queue",
                    "reason": str(live.get("error") or ""),
                    "session_id": session_id,
                }
            queued = self.enqueue_run(ctx, user, role, session_id, data)
            return {
                **queued,
                "steered": False,
                "fallback": "queue",
                "reason": "attachments",
                "session_id": session_id,
            }
        if not queue_id:
            raise ValueError("缺少插队消息")
        if not running:
            if not self.promote_queued(session_id, queue_id):
                raise ValueError("排队消息不存在或已开始")
            self._kick_queue(ctx, user, role, session_id)
            return {
                "ok": True,
                "queued": True,
                "steered": False,
                "session_id": session_id,
                "queue_id": queue_id,
            }
        with self._lock:
            items = list(self._queued.get(session_id) or [])
            item = next((entry for entry in items if entry["queue_id"] == queue_id), None)
        if item is None:
            raise ValueError("排队消息不存在或已开始")
        data = dict(item.get("payload") or {})
        text = str(data.get("text") or "")
        uploads = data.get("upload_ids") or []
        reason = "attachments"
        if text.strip() and not uploads:
            with self._lock:
                state = self._running.get(session_id)
                lane = state.get("lane") if state else None
            live = self._steer_live(lane, session_id, text)
            if live.get("ok"):
                self.remove_queued(session_id, queue_id)
                self._record_steering_message(ctx, session_id, text)
                return {
                    "ok": True,
                    "steered": True,
                    "mode": "steer",
                    "message_id": str(live.get("message_id") or ""),
                    "queue_id": queue_id,
                    "session_id": session_id,
                }
            reason = str(live.get("error") or "steer unavailable")
        self.promote_queued(session_id, queue_id)
        return {
            "ok": True,
            "queued": True,
            "steered": False,
            "fallback": "queue",
            "reason": reason,
            "queue_id": queue_id,
            "session_id": session_id,
        }

    def _record_steering_message(self, ctx: Any, session_id: str, text: str) -> None:
        """# 记录本地可见的补充指令 user.message（模型由 DSH 在下一步接收）。Record visible steer."""
        _store(ctx).append_event(
            ctx,
            session_id,
            "user.message",
            {
                "text": str(text),
                "attachments": [],
                "steering": True,
                "at": int(time.time() * 1000),
            },
        )
        _store(ctx).execute(
            ctx,
            "UPDATE sessions SET updated_at = ? WHERE id = ?",
            (_store(ctx).now(), session_id),
        )

    def _steer_live(
        self, lane: Any, session_id: str, text: str
    ) -> dict[str, Any]:
        """# 经泳道守卫插件 /steer 通道向运行中 DSH Agent 投入 next-step 补充指令。Deliver live steer."""
        if lane is None:
            return {"ok": False, "error": "运行尚未建立泳道"}
        port = int(getattr(lane, "agent_port", 0) or 0)
        token = str(getattr(lane, "agent_token", "") or "")
        if not port or not token:
            return {"ok": False, "error": "泳道未启用实时补充通道"}
        body = json.dumps(
            {
                "session": session_id,
                "text": str(text),
                "requestId": uuid.uuid4().hex,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        last = ""
        deadline = time.time() + 5.0
        while time.time() < deadline:
            conn = None
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
                conn.request(
                    "POST",
                    "/steer",
                    body=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-H2Agent-Token": token,
                    },
                )
                response = conn.getresponse()
                raw = response.read().decode("utf-8", errors="replace")
                status = response.status
                if status == 200:
                    parsed = json.loads(raw or "{}")
                    return {
                        "ok": True,
                        "message_id": str(parsed.get("messageId") or ""),
                    }
                last = raw[:240] or f"HTTP {status}"
                if status in {400, 403, 404, 409, 503}:
                    break
            except Exception as exc:  # noqa: BLE001 - retry while bridge starts listening
                last = str(exc)[:200]
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:  # noqa: BLE001 - best-effort close
                        pass
            time.sleep(0.2)
        return {"ok": False, "error": last or "实时补充通道不可用"}
