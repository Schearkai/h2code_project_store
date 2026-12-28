"""
# h2agent Bridge 泳道生命周期 / h2agent Bridge lane lifecycle

_Lane 持有单条 DSH harness（含审批/提问监听线程），LanesMixin 负责泳道键计算、取得/启动/复用、按空闲
TTL 与 LRU 上限回收、启动前预留名额、关闭用户泳道、健康摘要以及 recover/shutdown 生命周期；本模块是
Bridge 包中唯一 import deepseek_harness 的位置（SDK 适配点）。
_Lane wraps one DSH harness (with its approval/question listener thread); LanesMixin computes lane
keys, acquires/starts/reuses lanes, reaps idle lanes by TTL and LRU cap, reserves slots, closes user
lanes, reports health and implements recover/shutdown. This is the only module in the Bridge package
importing deepseek_harness (the single SDK adapter point).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from typing import Any

from deepseek_harness import DeepSeekHarness, DeepSeekHarnessConfig

try:
    from deepseek_harness_runtime import resolve_bundled_launch_args
except ImportError:  # pragma: no cover - optional runtime probe for subagent nesting
    resolve_bundled_launch_args = None

from .helpers import (
    REASONING_MAP,
    _free_loopback_port,
    _store,
)


def _dsh_runtime_launch_json() -> str:
    """# 当前 Python SDK 运行时启动参数 JSON（供 provider 子进程嵌套启动）。Runtime launch JSON."""
    if resolve_bundled_launch_args is None:
        return ""
    try:
        launch = tuple(resolve_bundled_launch_args())
    except Exception:  # noqa: BLE001 - optional env for provider patch only
        return ""
    return json.dumps(list(launch)) if launch else ""


class _Lane:
    """# 一个 DSH runtime 泳道。One DSH runtime lane."""

    def __init__(
        self, key: tuple[Any, ...], harness: Any, home: Any, ctx: Any, user: str, role: str
    ) -> None:
        """# 构造泳道并启动请求监听线程。Create lane and start the request listener."""
        self.key = key
        self.harness = harness
        self.home = home
        self.ctx = ctx
        self.user = user
        self.role = role
        self.sessions: set[str] = set()
        self.keep_sessions: set[str] = set()
        self.handles: dict[str, Any] = {}
        self.permissions: dict[str, str] = {}
        self.wake_watchers: dict[str, Any] = {}
        self.external_agents: dict[str, set[str]] = {}
        self.last_used = time.monotonic()
        self.created_at = self.last_used
        self.stop = threading.Event()
        self.listener = threading.Thread(target=self._listen, daemon=True)
        self.listener.start()

    def touch(self) -> None:
        """# 刷新最近使用时间（空闲回收用）。Refresh last-used time for idle reaping."""
        self.last_used = time.monotonic()

    def _listen(self) -> None:
        """# 读取 SDK 审批/提问请求。Drain SDK request stream."""
        bridge = self.ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        while not self.stop.is_set():
            try:
                request = self.harness.client.next_request()
            except Exception:  # noqa: BLE001 - runtime closed
                break
            try:
                if request.method == "approval/request":
                    bridge.handle_approval(self.ctx, self, request)
                elif request.method == "user-question/ask":
                    bridge.handle_question_request(self.ctx, self, request)
                else:
                    self.harness.client.respond_error(
                        request.id, code=-32601, message="unsupported request"
                    )
            except Exception:  # noqa: BLE001 - request handling must not kill the listener
                try:
                    self.harness.client.respond_error(
                        request.id, code=-32603, message="h2agent request handling failed"
                    )
                except Exception:  # noqa: BLE001 - runtime closed
                    pass

    def close(self) -> None:
        """# 关闭泳道（幂等：停止监听 + 关闭 harness）。Close the lane (idempotent)."""
        if self.stop.is_set():
            return
        self.stop.set()
        for watcher in list(self.wake_watchers.values()):
            try:
                watcher.close()
            except Exception:  # noqa: BLE001 - wake teardown best effort
                pass
        self.wake_watchers.clear()
        try:
            self.harness.close()
        except Exception:  # noqa: BLE001 - shutdown best-effort
            pass
        if self.listener.is_alive():
            self.listener.join(timeout=3.0)


class LanesMixin:
    """# 泳道生命周期 mixin。Lane lifecycle mixin."""

    def recover(self, ctx: Any) -> None:
        """# 启动恢复：清理内存并启动空闲泳道回收线程。Startup recovery hook."""
        self._stop_lane_reaper()
        with self._lock:
            old_lanes = list(self._lanes.values())
            self._lanes.clear()
            self._running.clear()
            self._queued.clear()
            self._draining.clear()
            self._approval_waiters.clear()
            self._question_waiters.clear()
            self._finished.clear()
            self._last_by_session.clear()
            self._child_roots.clear()
        for lane in old_lanes:
            lane.close()
        self._ctx = ctx
        self._resume_stop = threading.Event()
        self._resume_timers = {}
        try:
            self._fake_fail_counts = {}
        except Exception:  # noqa: BLE001 - older test doubles may not expose it
            pass
        try:
            self._auto_recover(ctx)
        except Exception:  # noqa: BLE001 - auto-resume recovery is best-effort
            pass
        self._lane_reaper_stop = threading.Event()
        thread = threading.Thread(
            target=self._lane_reaper_loop, name="h2agent-lane-reaper", daemon=True
        )
        self._lane_reaper = thread
        thread.start()

    def shutdown(self, ctx: Any) -> None:
        """# 停止回收线程并关闭所有泳道与等待中的请求；唤醒等待运行结束的调用方。Shutdown all."""
        try:
            self._resume_stop.set()
        except Exception:  # noqa: BLE001 - best-effort
            pass
        self._resume_timers = {}
        self._stop_lane_reaper()
        with self._lock:
            lanes = list(self._lanes.values())
            self._lanes.clear()
            for waiter in list(self._approval_waiters.values()):
                waiter["outcome"] = "cancelled"
                waiter["event"].set()
            for waiter in list(self._question_waiters.values()):
                waiter["answer"] = {"cancelled": True}
                waiter["event"].set()
            self._approval_waiters.clear()
            self._question_waiters.clear()
            running = list(self._running.values())
            for item in running:
                item["cancel"].set()
                if not item.get("stop_reason"):
                    item["stop_reason"] = "shutdown"
        for lane in lanes:
            lane.close()
        for item in running:
            item.get("thread", threading.Thread()).join(timeout=2.0)
        with self._lock:
            for item in running:
                done = item.get("done")
                if done is not None and not done.is_set():
                    if item.get("outcome") in {None, "", "running"}:
                        item["outcome"] = "cancelled"
                    item["error"] = str(item.get("error") or "h2agent 停止")
                    item["ended_at"] = time.time()
                    done.set()
            self._running.clear()
            self._finished.clear()
            self._last_by_session.clear()
            self._child_roots.clear()
            self._ctx = None

    def _lane_reaper_loop(self) -> None:
        """# 后台空闲泳道回收循环（守护线程）。Background idle-lane reaper loop."""
        stop = self._lane_reaper_stop
        while not stop.wait(self.lane_reap_interval):
            try:
                self.reap_idle_lanes(self._ctx)
            except Exception:  # noqa: BLE001 - the reaper must survive transient errors
                pass

    def _stop_lane_reaper(self) -> None:
        """# 停止并等待回收线程（幂等）。Stop and join the reaper thread (idempotent)."""
        thread = self._lane_reaper
        self._lane_reaper = None
        self._lane_reaper_stop.set()
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=max(1.0, min(self.lane_reap_interval, 5.0)))

    def _lane_busy_locked(self, lane: _Lane) -> bool:
        """# 泳道是否有运行中会话（调用方持 self._lock）。Whether the lane has an active run."""
        running_ids = set(self._running)
        if lane.external_agents or lane.sessions or (set(lane.handles) & running_ids):
            return True
        return any(state.get("lane") is lane for state in self._running.values())


    def _mark_external_agent(self, session_id: str, agent_id: str, active: bool) -> None:
        """# 外部子代理运行期间保护泳道不被空闲回收。Protect a lane while external agents run."""
        if not agent_id:
            return
        with self._lock:
            for lane in list(self._lanes.values()):
                if session_id not in lane.handles:
                    continue
                agents = lane.external_agents.get(session_id)
                changed = False
                if active:
                    if agents is None:
                        agents = set()
                        lane.external_agents[session_id] = agents
                    if agent_id not in agents:
                        agents.add(agent_id)
                        changed = True
                elif agents is not None:
                    agents.discard(agent_id)
                    if not agents:
                        lane.external_agents.pop(session_id, None)
                    changed = True
                if changed:
                    lane.touch()

    def _pick_idle_lanes_locked(
        self, now: float, reserve: int = 0
    ) -> tuple[list[_Lane], list[_Lane]]:
        """# 计算待回收空闲泳道：TTL 过期 + 超 LRU 上限（调用方持锁）。Pick idle lanes to close.

        reserve 为即将新建的泳道预留名额（_ensure_lane 传 1），使新泳道加入后不超过 lane_max。
        reserve keeps a slot for a lane about to be created so the total stays within lane_max.
        """
        busy_count = 0
        idle: list[_Lane] = []
        for lane in self._lanes.values():
            # API 会话保活的泳道不参与 Web 的 TTL/LRU 回收。
            if lane.keep_sessions:
                continue
            if self._lane_busy_locked(lane):
                busy_count += 1
            else:
                idle.append(lane)
        expired = [lane for lane in idle if now - lane.last_used >= self.lane_idle_seconds]
        remaining = [lane for lane in idle if lane not in expired]
        remaining.sort(key=lambda lane: lane.last_used)
        limit = max(0, self.lane_max - max(0, reserve))
        excess = busy_count + len(remaining) - limit
        overflow = remaining[:excess] if excess > 0 else []
        return expired, overflow

    def reap_idle_lanes(
        self, ctx: Any, *, now: float | None = None, reserve: int = 0
    ) -> list[dict[str, Any]]:
        """# 回收空闲泳道（TTL + LRU 上限）；运行中泳道不关闭，返回已关闭泳道摘要。Reap idle."""
        moment = time.monotonic() if now is None else float(now)
        with self._lock:
            expired, overflow = self._pick_idle_lanes_locked(moment, reserve)
            plan: list[tuple[_Lane, str]] = [
                *((lane, "ttl") for lane in expired),
                *((lane, "cap") for lane in overflow),
            ]
            targets: list[tuple[_Lane, str]] = []
            for lane, reason in plan:
                if self._lanes.get(lane.key) is not lane:
                    continue
                if self._lane_busy_locked(lane):
                    continue
                self._lanes.pop(lane.key, None)
                targets.append((lane, reason))
        closed: list[dict[str, Any]] = []
        for lane, reason in targets:
            idle_for = max(0.0, moment - lane.last_used)
            # 先写审计再关 harness：审计不会因 harness 关闭耗时/异常而丢失，也便于测试观察释放记录。
            # Audit before closing the harness so slow/failed closes never lose the release record.
            if ctx is not None:
                try:
                    _store(ctx).audit(
                        ctx,
                        lane.user,
                        lane.role,
                        "lane.idle_release",
                        str(lane.key[1]) if len(lane.key) > 1 else "",
                        reason=reason,
                        model=str(lane.key[3]) if len(lane.key) > 3 else "",
                        workspace=str(lane.key[5]) if len(lane.key) > 5 else "",
                        idle_seconds=round(idle_for, 3),
                    )
                except Exception:  # noqa: BLE001 - audit must never block reaping
                    pass
            lane.close()
            closed.append(
                {
                    "key": list(lane.key),
                    "user": lane.user,
                    "reason": reason,
                    "idle_seconds": round(idle_for, 3),
                    "sessions_cached": len(lane.handles),
                }
            )
        return closed

    def close_user_lanes(self, ctx: Any, user: str) -> int:
        """# 关闭某用户全部泳道（MCP/技能开关后重建配置）。Close all lanes of a user."""
        with self._lock:
            targets = [lane for lane in self._lanes.values() if lane.user == user]
            for lane in targets:
                self._lanes.pop(lane.key, None)
        for lane in targets:
            lane.close()
        if targets and ctx is not None:
            _store(ctx).audit(ctx, user, "", "plugin.lane_release", "plugins", lanes=len(targets))
        return len(targets)

    def release_api_keep(self, user: str, session_id: str = "") -> int:
        """# 清除 API 会话的泳道保活标记（不立即关闭，交给空闲回收）。Release API lane keep."""
        with self._lock:
            targets: list[_Lane] = []
            for lane in self._lanes.values():
                if lane.user != user or not lane.keep_sessions:
                    continue
                if session_id and session_id not in lane.keep_sessions:
                    continue
                targets.append(lane)
            for lane in targets:
                if session_id:
                    lane.keep_sessions.discard(session_id)
                else:
                    lane.keep_sessions.clear()
        return len(targets)

    def stats(self) -> dict[str, Any]:
        """# 运行时健康摘要：泳道/空闲/运行中/子会话映射/收尾缓存。Runtime health summary."""
        with self._lock:
            lanes = len(self._lanes)
            busy = sum(1 for lane in self._lanes.values() if self._lane_busy_locked(lane))
            running = len(self._running)
            waiting = len(self._approval_waiters)
            child_roots = len(self._child_roots)
            finished = len(self._finished)
            reaper_alive = bool(self._lane_reaper is not None and self._lane_reaper.is_alive())
        return {
            "lanes": lanes,
            "idle_lanes": lanes - busy,
            "busy_lanes": busy,
            "lane_idle_seconds": self.lane_idle_seconds,
            "lane_max": self.lane_max,
            "lane_reaper_running": reaper_alive,
            "running_sessions": running,
            "pending_approvals": waiting,
            "child_sessions": child_roots,
            "finished_cache": finished,
        }

    def _lane_key(
        self,
        user: str,
        row: dict[str, Any],
        cfg: dict[str, Any],
        runtime: dict[str, Any] | None = None,
    ) -> tuple[Any, ...]:
        """# 计算泳道键（模式/模型/推理/工作区/密钥指纹/团队/运行时配置）。Compute lane key."""
        runtime_key = tuple(sorted((runtime or {}).items()))
        return (
            user,
            str(row["preset"]),
            cfg["provider_id"],
            cfg["model"],
            cfg["reasoning"],
            str(row["workspace_path"]),
            cfg.get("fingerprint", ""),
            str(cfg.get("models_digest") or ""),
            str(cfg.get("retry_policy") or ""),
            1 if row["team"] else 0,
            runtime_key,
        )

    def _release_session_lanes(
        self, ctx: Any, user: str, session_id: str, keep_key: tuple[Any, ...]
    ) -> None:
        """# 会话将换泳道（模型/推理/团队/密钥变化）：先关闭持有它的旧泳道。Release old lanes."""
        with self._lock:
            targets = [
                lane
                for lane in self._lanes.values()
                if lane.user == user and lane.key != keep_key and session_id in lane.handles
            ]
            for lane in targets:
                self._lanes.pop(lane.key, None)
        for lane in targets:
            lane.close()
            if ctx is not None:
                _store(ctx).audit(
                    ctx, user, "", "lane.release", str(lane.key[1]), session=session_id
                )

    def _ensure_lane(
        self,
        ctx: Any,
        user: str,
        role: str,
        row: dict[str, Any],
        cfg: dict[str, Any],
        home: Any,
        runtime: dict[str, Any] | None = None,
    ) -> _Lane:
        """# 取得/启动对应泳道（等待 profile/插件维护完成）。Get or start the lane."""
        lock_getter = getattr(home, "maintenance_lock", None)
        if callable(lock_getter):
            guard = lock_getter()
            if guard is not None:
                with guard:
                    return self._ensure_lane_locked(
                        ctx, user, role, row, cfg, home, runtime=runtime
                    )
        return self._ensure_lane_locked(ctx, user, role, row, cfg, home, runtime=runtime)

    def _ensure_lane_locked(
        self,
        ctx: Any,
        user: str,
        role: str,
        row: dict[str, Any],
        cfg: dict[str, Any],
        home: Any,
        runtime: dict[str, Any] | None = None,
    ) -> _Lane:
        """# 取得/启动对应泳道的实现（调用方持维护锁）。Locked lane implementation."""
        preset = str(row["preset"])
        workspace = str(row["workspace_path"])
        if runtime is None:
            runtime = home.runtime_config(ctx, user)
        key = self._lane_key(user, row, cfg, runtime)
        session_id = str(row["id"])
        state = self._running.get(session_id)
        with self._lock:
            lane = self._lanes.get(key)
            if lane is not None:
                lane.touch()
                if state is not None:
                    state["lane"] = lane
                    lane.sessions.add(session_id)
                return lane
        # 新泳道启动前先按 TTL/LRU 回收空闲泳道，避免多工作区/多模型累积 DSH runtime 与 MCP 子进程。
        # Reap idle lanes before starting one so workspace/model churn cannot pile up runtimes.
        try:
            self.reap_idle_lanes(ctx, reserve=1)
        except Exception:  # noqa: BLE001 - reaping is best effort and must not block runs
            pass
        with self._lock:
            lane = self._lanes.get(key)
            if lane is not None:
                lane.touch()
                if state is not None:
                    state["lane"] = lane
                    lane.sessions.add(session_id)
                return lane
        marker = home.ensure_profile(ctx, user, role)
        try:
            ctx.module.load_module("h2agent/admin/plugins")._sync_managed_plugins(
                ctx, user, role
            )
        except Exception:  # noqa: BLE001 - plugin sync is best-effort before lane start
            pass
        patches = self._build_patches(ctx, user, role, row, cfg, marker, home)
        env = os.environ.copy()
        env.update(home.runtime_env(ctx, user))
        try:
            plugins_mod = ctx.module.load_module("h2agent/admin/plugins")
            env.update(plugins_mod.plugin_config_env(ctx, user, role))
        except Exception:  # noqa: BLE001 - plugin config env is best-effort
            pass
        env.update(cfg.get("env") or {})
        launch_json = _dsh_runtime_launch_json()
        if launch_json:
            env["H2AGENT_DSH_RUNTIME_LAUNCH"] = launch_json
        agent_port = _free_loopback_port()
        agent_token = uuid.uuid4().hex
        env["H2AGENT_AGENT_PORT"] = str(agent_port)
        env["H2AGENT_AGENT_TOKEN"] = agent_token
        config = DeepSeekHarnessConfig(
            provider=cfg["provider_id"],
            model=cfg["model"],
            reasoning_effort=REASONING_MAP.get(cfg["reasoning"], None),
            cwd=workspace,
            dsh_home=str(home.user_home(ctx, user)),
            profile="sdk-preset",
            patches=tuple(str(item) for item in patches),
            env=env,
            approval_requests=True,
            on_user_question=lambda request, cancelled: self._on_user_question(
                ctx, user, request, cancelled
            ),
            initialize_timeout_seconds=120.0,
            request_timeout_seconds=None,
            shutdown_timeout_seconds=5.0,
        )
        harness = DeepSeekHarness(config)
        try:
            harness.start()
        except Exception:
            try:
                harness.close()
            except Exception:  # noqa: BLE001 - close best-effort
                pass
            raise
        lane = _Lane(key, harness, home, ctx, user, role)
        lane.agent_port = agent_port
        lane.agent_token = agent_token
        with self._lock:
            existing = self._lanes.get(key)
            if existing is not None:
                existing.touch()
                if state is not None:
                    state["lane"] = existing
                    existing.sessions.add(session_id)
                lane.close()
                return existing
            self._lanes[key] = lane
            if state is not None:
                state["lane"] = lane
                lane.sessions.add(session_id)
        _store(ctx).audit(
            ctx, user, role, "lane.start", preset, model=cfg["model"], workspace=workspace
        )
        return lane

    def warm_lane(
        self,
        ctx: Any,
        user: str,
        role: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """# 提前启动当前会话/默认配置的 DSH 泳道，降低首条消息等待。Warm the next lane."""
        payload = payload if isinstance(payload, dict) else {}
        if self._fake_mode():
            return {"ok": True, "warmed": False, "reason": "fake"}
        session_id = str(payload.get("id") or "")
        try:
            home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
            llm = ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)
            home.ensure_user(ctx, user, role)
            cfg = llm.runtime_provider(ctx, user)
        except Exception as exc:  # noqa: BLE001 - prewarm is best-effort
            return {"ok": True, "warmed": False, "reason": "config: " + str(exc)[:120]}
        if not cfg.get("api_key"):
            return {"ok": True, "warmed": False, "reason": "missing_api_key"}
        lane_row: dict[str, Any]
        if session_id:
            try:
                row = _store(ctx).query_one(
                    ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,)
                )
            except Exception as exc:  # noqa: BLE001 - prewarm is best-effort
                return {"ok": True, "warmed": False, "reason": "session: " + str(exc)[:120]}
            if row is None or row["owner"] != user:
                return {"ok": True, "warmed": False, "reason": "session_not_found"}
            lane_row = dict(row)
            preset = str(lane_row["preset"])
            workspace = str(lane_row["workspace_path"])
            team = bool(lane_row["team"])
            if "team" in payload:
                team = bool(payload.get("team"))
            lane_row["team"] = 1 if team else 0
            if str(lane_row.get("provider") or "") == str(cfg.get("provider_type") or ""):
                model = (
                    payload.get("model")
                    or lane_row.get("model")
                    or cfg.get("model")
                    or ""
                )
                model = str(model).strip()[:120]
                reasoning = (
                    payload.get("reasoning")
                    or lane_row.get("reasoning")
                    or cfg.get("reasoning")
                    or "off"
                )
                reasoning = str(reasoning).strip()
            else:
                model = str(cfg.get("model") or "").strip()[:120]
                reasoning = str(cfg.get("reasoning") or "off").strip()
        else:
            try:
                prefs = home.user_settings(ctx, user)
                preset = str(payload.get("preset") or prefs.get("default_preset") or "standard")
                sessions_mod = ctx.module.load_module("h2agent/admin/sessions")
                available = list(sessions_mod.available_presets(ctx, user, role))
                if not available:
                    return {"ok": True, "warmed": False, "reason": "presets_unavailable"}
                if preset not in available:
                    if payload.get("preset"):
                        return {"ok": True, "warmed": False, "reason": "preset_unavailable"}
                    preset = "standard" if "standard" in available else ""
                if not preset:
                    return {"ok": True, "warmed": False, "reason": "no_preset"}
                workspace_service = ctx.module.load(
                    "h2agent/admin/workspaces", class_name="WorkspaceService", singleton=True
                )
                requested_workspace = (
                    payload.get("workspace_id") or prefs.get("default_workspace_id") or ""
                )
                ws = workspace_service.resolve(
                    ctx, user, role, str(requested_workspace) or None
                )
                workspace = str(ws["path"])
                if "team" in payload:
                    team = bool(payload.get("team"))
                else:
                    team = bool(prefs.get("default_team"))
                llm_cfg = llm.load(ctx, user)
                model = (
                    payload.get("model")
                    or llm_cfg.get("model")
                    or cfg.get("model")
                    or ""
                )
                model = str(model).strip()[:120]
                reasoning = (
                    payload.get("reasoning")
                    or llm_cfg.get("reasoning")
                    or cfg.get("reasoning")
                    or "off"
                )
                reasoning = str(reasoning).strip()
            except Exception as exc:  # noqa: BLE001 - prewarm is best-effort
                return {"ok": True, "warmed": False, "reason": "defaults: " + str(exc)[:120]}
            if not workspace:
                return {"ok": True, "warmed": False, "reason": "no_workspace"}
            lane_row = {
                "id": "__warm__",
                "preset": preset,
                "workspace_path": workspace,
                "team": 1 if team else 0,
            }
        if not model:
            model = str(cfg.get("model") or "").strip()[:120]
        if reasoning not in REASONING_MAP:
            reasoning = str(cfg.get("reasoning") or "off")
        if not model:
            return {"ok": True, "warmed": False, "reason": "no_model"}
        try:
            self._validate_workspace(ctx, user, role, workspace)
            warm_cfg = dict(cfg)
            warm_cfg["model"] = model
            warm_cfg["reasoning"] = reasoning
            models = warm_cfg.get("models")
            if not isinstance(models, list):
                models = []
            if model not in models:
                models = [model, *models]
            warm_cfg["models"] = models
            runtime = home.runtime_config(ctx, user)
            lane = self._ensure_lane(ctx, user, role, lane_row, warm_cfg, home, runtime=runtime)
        except Exception as exc:  # noqa: BLE001 - prewarm is best-effort
            return {"ok": True, "warmed": False, "reason": "lane: " + str(exc)[:160]}
        try:
            lane.touch()
        except Exception:  # noqa: BLE001 - best-effort
            pass
        return {"ok": True, "warmed": True, "session": session_id}
