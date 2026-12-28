"""
# h2agent Bridge 子代理续聊 / h2agent Bridge continuable-subagent follow-ups

AgentBridgeMixin.prompt_agent 在父会话泳道上恢复可复用子代理：校验会话/配置/工作区、复用或新建
泳道、登记子会话→根会话映射、经泳道内守卫插件回环通道（/send）投递用户输入，并后台消费会话树
通知投影到父会话直到子代理 idle/超时。
AgentBridgeMixin.prompt_agent continues a reusable subagent on the parent lane: validates the
session/config/workspace, reuses or creates the lane, registers the child→root mapping, delivers the
user message through the guard plugin loopback channel (/send), and drains session-tree
notifications into the parent session until the child is idle or times out.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import http.client
import json
import threading
import time
import urllib.parse
import uuid
from typing import Any

from .helpers import AGENT_PROMPT_TIMEOUT, REASONING_MAP, _cap, _store
from .lanes import _Lane


class AgentBridgeMixin:
    """# 子代理续聊 mixin。Continuable-subagent follow-up mixin."""

    def prompt_agent(
        self,
        ctx: Any,
        user: str,
        role: str,
        session_id: str,
        agent_id: str,
        text: str,
        delivery: str = "queue",
    ) -> dict[str, Any]:
        """# 在父会话泳道上继续可复用子代理；delivery=queue|steer 透传 guard /send。
        Continue a continuable subagent on the parent's lane; delivery passes through to guard."""
        requested = str(delivery or "queue").strip().lower()
        if requested not in {"queue", "steer"}:
            raise ValueError("delivery 必须是 queue 或 steer")
        if self._fake_mode():
            store = _store(ctx)
            store.append_event(
                ctx,
                session_id,
                "subagent.status",
                {"agentSessionId": agent_id, "status": "running"},
            )
            store.append_event(
                ctx,
                session_id,
                "subagent.message",
                {
                    "agentSessionId": agent_id,
                    "text": "（fake engine）子代理继续回复：" + _cap(text, 160),
                    "usage": {},
                },
            )
            store.append_event(
                ctx,
                session_id,
                "subagent.turn.end",
                {"agentSessionId": agent_id, "reason": "completed", "error": ""},
            )
            store.append_event(
                ctx, session_id, "subagent.status", {"agentSessionId": agent_id, "status": "idle"}
            )
            return {
                "ok": True,
                "agentSessionId": agent_id,
                "messageId": "fake-agent-msg",
                "delivery": requested,
                "requested_delivery": requested,
                "mode": requested,
                "steered": requested == "steer",
            }
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        llm = ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)
        row = _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
        if row is None or row["owner"] != user:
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
        self._register_child(session_id, agent_id)
        if session_id not in lane.handles:
            if not self._has_dsh_session(ctx, home, user, session_id):
                raise RuntimeError("父会话不存在，无法继续子代理")
            sess = lane.harness.resume_session(
                session_id, {"permission_mode": row["permission"]}
            )
            lane.handles[session_id] = sess
            lane.permissions[session_id] = str(row["permission"])
        # 让会话树通知过滤器认识持久化的子会话（重载/休眠恢复后 _session_parents 为空）。
        client = lane.harness.client
        parents = getattr(client, "_session_parents", None)
        if isinstance(parents, dict):
            parents[agent_id] = session_id
        key = (session_id, agent_id)
        turn_lock = self._agent_turn_lock(key)
        subscription = None
        message_id = ""
        actual = requested
        fallback = ""
        state: dict[str, Any] | None = None
        with turn_lock:
            active = self._agent_loop_active(key)
            with self._lock:
                lane.touch()
                lane.sessions.add(session_id)
            try:
                if active is None:
                    subscription = client.subscribe_session_notifications(agent_id)
                try:
                    message_id, mode = self._agent_bridge_send_full(
                        lane, agent_id, text, uuid.uuid4().hex, delivery=requested
                    )
                except Exception:
                    if requested != "steer":
                        raise
                    fallback = "steer_failed"
                    actual = "queue"
                    message_id, mode = self._agent_bridge_send_full(
                        lane, agent_id, text, uuid.uuid4().hex, delivery="queue"
                    )
                else:
                    if mode in {"queue", "steer"}:
                        actual = mode
                    else:
                        actual = "queue" if requested == "steer" else requested
                    if requested == "steer" and actual != "steer":
                        fallback = fallback or "steer_unavailable"
            except Exception as exc:  # noqa: BLE001 - surface runtime refusal to the caller
                if subscription is not None:
                    try:
                        subscription.close()
                    except Exception:  # noqa: BLE001 - best-effort close
                        pass
                if active is None:
                    with self._lock:
                        lane.sessions.discard(session_id)
                raise RuntimeError("子代理继续对话失败：" + _cap(str(exc), 400)) from exc
            if active is not None:
                with self._lock:
                    active["pending"] = int(active.get("pending") or 0) + 1
                    active["last_activity"] = time.time()
                    active["last_delivery"] = actual
            else:
                state = {
                    "thread": None,
                    "done": False,
                    "started_at": time.time(),
                    "last_activity": time.time(),
                    "pending": 0,
                    "last_delivery": actual,
                }
                states = self._agent_turn_states()
                states[key] = state
                thread = threading.Thread(
                    target=self._agent_turn_loop,
                    args=(ctx, user, session_id, agent_id, lane, subscription),
                    kwargs={"state": state},
                    name="h2agent-agent-turn",
                    daemon=True,
                )
                state["thread"] = thread
                try:
                    thread.start()
                except Exception:
                    if states.get(key) is state:
                        states.pop(key, None)
                    if subscription is not None:
                        try:
                            subscription.close()
                        except Exception:  # noqa: BLE001 - best-effort close
                            pass
                    with self._lock:
                        lane.sessions.discard(session_id)
                    raise
        result: dict[str, Any] = {
            "ok": True,
            "agentSessionId": agent_id,
            "messageId": message_id,
            "delivery": actual,
            "requested_delivery": requested,
            "mode": actual,
            "steered": actual == "steer",
        }
        if fallback:
            result["fallback"] = fallback
        return result

    def _agent_turn_states(self) -> dict[tuple[str, str], dict[str, Any]]:
        """# 当前活跃的子代理续聊循环状态（按根+代理）。Active agent turn-loop states."""
        states = getattr(self, "_agent_turn_states_map", None)
        if not isinstance(states, dict):
            states = {}
            self._agent_turn_states_map = states
        return states

    def _agent_turn_lock(self, key: tuple[str, str]) -> threading.Lock:
        """# 取得某子代理的发送/循环串行锁。Per-agent turn lock."""
        lock = getattr(self, "_lock", None)
        held = False
        if lock is not None:
            try:
                lock.acquire()
                held = True
            except Exception:  # noqa: BLE001 - fake bridge without lock
                held = False
        try:
            locks = getattr(self, "_agent_turn_locks_map", None)
            if not isinstance(locks, dict):
                locks = {}
                self._agent_turn_locks_map = locks
            item = locks.get(key)
            if not isinstance(item, threading.Lock):
                item = threading.Lock()
                locks[key] = item
            return item
        finally:
            if held:
                try:
                    lock.release()
                except Exception:  # noqa: BLE001 - best-effort release
                    pass

    def _agent_loop_active(self, key: tuple[str, str]) -> dict[str, Any] | None:
        """# 该子代理是否已有存活续聊循环；有则复用避免重复订阅/投影。Reuse active loop."""
        item = self._agent_turn_states().get(key)
        if not isinstance(item, dict):
            return None
        thread = item.get("thread")
        if item.get("done") or not isinstance(thread, threading.Thread) or not thread.is_alive():
            return None
        return item

    def _agent_bridge_send(
        self, lane: _Lane, agent_id: str, text: str, request_id: str, delivery: str = "queue"
    ) -> str:
        """# 兼容旧调用：返回 messageId。Compatibility wrapper returning messageId."""
        message_id, _mode = self._agent_bridge_send_full(
            lane, agent_id, text, request_id, delivery=delivery
        )
        return message_id

    def _agent_bridge_send_full(
        self, lane: _Lane, agent_id: str, text: str, request_id: str, delivery: str = "queue"
    ) -> tuple[str, str]:
        """# 经守卫插件 /send 投递用户输入（透传 delivery），返回 (messageId, mode)。
        Deliver a follow-up through guard /send with delivery; returns (messageId, mode)."""
        port = int(getattr(lane, "agent_port", 0) or 0)
        token = str(getattr(lane, "agent_token", "") or "")
        if not port or not token:
            raise RuntimeError("当前泳道未启用子代理输入通道，请重试或重新加载项目")
        body = json.dumps(
            {
                "agent": agent_id,
                "text": text,
                "requestId": request_id,
                "delivery": delivery,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        last = ""
        deadline = time.time() + 8.0
        while time.time() < deadline:
            conn = None
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                conn.request(
                    "POST",
                    "/send",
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
                    if isinstance(parsed, dict) and parsed.get("ok") is False:
                        last = str(parsed.get("error") or raw[:300] or "send failed")
                        break
                    mode = str(parsed.get("mode") or "") if isinstance(parsed, dict) else ""
                    message_id = (
                        str(parsed.get("messageId") or "")
                        if isinstance(parsed, dict)
                        else ""
                    )
                    return message_id, mode
                last = raw[:300] or f"HTTP {status}"
                if status in {400, 403, 404, 409}:
                    break
            except Exception as exc:  # noqa: BLE001 - retry while runtime starts listening
                last = str(exc)[:200]
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:  # noqa: BLE001 - best-effort close
                        pass
            time.sleep(0.25)
        raise RuntimeError(last or "子代理输入通道不可用")

    def live_stream(self, user: str, session_id: str) -> dict[str, Any] | None:
        """# 读取当前会话的 DSH 实时助手快照（由守卫插件 /live 提供）。Live assistant snapshot."""
        session_id = str(session_id or "")
        if not session_id:
            return None
        targets: list[tuple[int, str]] = []
        try:
            with self._lock:
                for lane in list(self._lanes.values()):
                    if str(getattr(lane, "user", "") or "") != user:
                        continue
                    sessions = getattr(lane, "sessions", set()) or set()
                    handles = getattr(lane, "handles", {}) or {}
                    if session_id not in sessions and session_id not in handles:
                        continue
                    port = int(getattr(lane, "agent_port", 0) or 0)
                    token = str(getattr(lane, "agent_token", "") or "")
                    if port > 0 and token:
                        targets.append((port, token))
        except Exception:  # noqa: BLE001 - live stream is best-effort
            return None
        seen: set[int] = set()
        for port, token in targets:
            if port in seen:
                continue
            seen.add(port)
            live = self._agent_live_get(port, token, session_id)
            if live is not None:
                return live
        return None

    def _agent_live_get(
        self, port: int, token: str, session_id: str
    ) -> dict[str, Any] | None:
        """# 向守卫插件取一次会话实时文本；失败/无快照返回 None。Fetch one live snapshot."""
        conn = None
        try:
            path = "/live?session=" + urllib.parse.quote(session_id, safe="")
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.4)
            conn.request("GET", path, headers={"X-H2Agent-Token": token})
            response = conn.getresponse()
            raw = response.read().decode("utf-8", errors="replace")
            if response.status != 200:
                return None
            parsed = json.loads(raw or "{}")
            live = parsed.get("live") if isinstance(parsed, dict) else None
            return live if isinstance(live, dict) else None
        except Exception:  # noqa: BLE001 - live stream is best-effort
            return None
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:  # noqa: BLE001 - close best-effort
                    pass

    def _agent_root_exists(self, ctx: Any, session_id: str) -> bool:
        """# 根会话是否仍存在（父删除后停止投影/丢弃迟到事件）。Whether root row exists."""
        store = _store(ctx)
        query_one = getattr(store, "query_one", None)
        if not callable(query_one):
            return True
        try:
            return query_one(ctx, "SELECT id FROM sessions WHERE id = ?", (session_id,)) is not None
        except Exception:  # noqa: BLE001 - best-effort presence check
            return True

    def _agent_turn_loop(
        self,
        ctx: Any,
        user: str,
        session_id: str,
        agent_id: str,
        lane: _Lane,
        subscription: Any,
        state: dict[str, Any] | None = None,
    ) -> None:
        """# 消费子代理续聊通知：多轮 queue、去重订阅、终态、父删除丢弃。Drain child follow-up."""
        store = _store(ctx)
        key = (session_id, agent_id)
        owned_state = state if isinstance(state, dict) else None
        if owned_state is None:
            found = self._agent_turn_states().get(key)
            if isinstance(found, dict):
                owned_state = found
        deadline = time.time() + AGENT_PROMPT_TIMEOUT
        terminal_seen = False
        last_activity = time.time()
        pending = int((owned_state or {}).get("pending") or 0)
        root_gone = False
        activity_types = {
            "agent/inbox/spliced",
            "user/message",
            "turn/start",
            "step/start",
            "assistant/message",
            "tool/call",
            "tool/result",
            "turn/end",
        }

        def emit_status(status: str) -> None:
            """# 投影状态（优先复用 EventsMixin 去重投影）。Emit terminal status."""
            fn = getattr(self, "_project_agent_status", None)
            if callable(fn):
                fn(ctx, session_id, agent_id, status)
            else:
                store.append_event(
                    ctx,
                    session_id,
                    "subagent.status",
                    {"agentSessionId": agent_id, "status": status},
                )

        try:
            while time.time() < deadline:
                if not self._agent_root_exists(ctx, session_id):
                    root_gone = True
                    break
                if owned_state is not None:
                    with self._lock:
                        pending = int(owned_state.get("pending") or 0)
                        last_activity = max(
                            last_activity, float(owned_state.get("last_activity") or 0)
                        )
                now = time.time()
                if terminal_seen and pending <= 0 and now - last_activity >= 2.0:
                    break
                try:
                    note = subscription.next(timeout_seconds=0.5)
                except TimeoutError:
                    continue
                if not self._agent_root_exists(ctx, session_id):
                    root_gone = True
                    break
                try:
                    self._on_notification(ctx, user, session_id, note)
                except Exception:  # noqa: BLE001 - event projection is best effort
                    pass
                method = str(getattr(note, "method", "") or "")
                payload = getattr(note, "payload", None) or {}
                now = time.time()
                child_event = False
                clear_pending = False
                if method == "session.status":
                    sid = str(payload.get("sessionId") or "")
                    if sid == agent_id:
                        child_event = True
                        status = str(payload.get("status") or "")
                        if status == "running":
                            terminal_seen = False
                        elif status in {"idle", "error"}:
                            terminal_seen = True
                        clear_pending = True
                elif method == "session.event":
                    sid = str(payload.get("sessionId") or "")
                    ev = payload.get("event") if isinstance(payload.get("event"), dict) else {}
                    etype = str(ev.get("type") or "")
                    if sid == agent_id:
                        child_event = True
                        if etype == "turn/start":
                            terminal_seen = False
                        elif etype == "turn/end":
                            terminal_seen = True
                        if etype in activity_types:
                            clear_pending = True
                    elif sid and sid != session_id:
                        root_of = getattr(self, "_root_of", None)
                        if callable(root_of) and root_of(sid) == session_id:
                            child_event = True
                elif method == "subagent.started":
                    parent = str(payload.get("parentSessionId") or "")
                    root_of = getattr(self, "_root_of", None)
                    if parent == agent_id or (callable(root_of) and root_of(parent) == session_id):
                        child_event = True
                if child_event:
                    last_activity = now
                    if owned_state is not None:
                        with self._lock:
                            owned_state["last_activity"] = now
                            if clear_pending and int(owned_state.get("pending") or 0) > 0:
                                owned_state["pending"] = max(
                                    0, int(owned_state.get("pending") or 0) - 1
                                )
            if root_gone:
                return
            if not terminal_seen:
                if self._agent_root_exists(ctx, session_id):
                    emit_status("error")
        except Exception as exc:  # noqa: BLE001 - keep parent usable on observer failure
            if self._agent_root_exists(ctx, session_id):
                emit_status("error")
                store.append_event(
                    ctx,
                    session_id,
                    "subagent.message",
                    {
                        "agentSessionId": agent_id,
                        "text": "继续对话失败：" + _cap(str(exc), 400),
                        "usage": {},
                    },
                )
        finally:
            try:
                subscription.close()
            except Exception:  # noqa: BLE001 - best-effort close
                pass
            with self._lock:
                lane.sessions.discard(session_id)
                lane.touch()
                states = self._agent_turn_states()
                current = states.get(key)
                if current is not None and (owned_state is None or current is owned_state):
                    states.pop(key, None)
                if owned_state is not None:
                    owned_state["done"] = True
