"""
# h2agent 长任务调度器 / h2agent long-run scheduler

后台线程（默认 0.5s tick）：消费 .h2/longrun/requests 请求文件；评估持久等待条件；到点/满足时
通过 Bridge 唤醒会话（或给子代理发消息）；处理时间/token 预算自动加时与人工批准；无进展停滞；
后台工作 watchdog；重启后从 SQLite 恢复全部等待/任务。单进程单实例（线程锁）；不依赖自动化
runner 即可工作，自动化会话的 extend 请求会路由到既有 automation extensions 协议。

Background thread (0.5s tick): consumes request files, evaluates durable waits, wakes sessions or
children through the Bridge, handles budget/deadline/approval and no-progress stalls, watchdog and
restart recovery. Works without automation; extend requests in running automations are routed to
the existing automation extension protocol.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from . import constants as C
from . import service as SVC
from . import store as S


def _store(ctx: Any) -> Any:
    """# 主存储模块。Main store module."""
    return ctx.module.load_module("h2agent/admin/store")


def _bridge(ctx: Any) -> Any:
    """# Bridge 单例（不可用时抛错）。Bridge singleton."""
    return ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)


def _home(ctx: Any) -> Any:
    """# Home 单例。Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _role_for(ctx: Any, owner: str) -> str:
    """# 用户角色。User role."""
    try:
        access = ctx.module.load_module("h2agent/admin/api_access")
        return str(access.role_for(ctx, owner) or "user")
    except Exception:  # noqa: BLE001 - fallback
        return "user"


def _record_error(ctx: Any, session_id: str, request_id: str, message: str) -> None:
    """# 记录请求错误事件。Record a request error event."""
    try:
        _store(ctx).append_event(
            ctx,
            session_id,
            C.EV_REQUEST_ERROR,
            {"requestId": request_id, "message": str(message)[:800]},
        )
    except Exception:  # noqa: BLE001 - best effort
        pass


def _session_row(ctx: Any, session_id: str) -> dict[str, Any] | None:
    """# 读取会话行。Read a session row."""
    return _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (str(session_id),))


def _resolve_root(ctx: Any, agent_id: str) -> dict[str, Any] | None:
    """# 将 root/子代理 DSH id 解析为根会话行。Resolve root/child DSH id to the root session."""
    row = _session_row(ctx, agent_id)
    if row is not None:
        return row
    try:
        rows = _store(ctx).query(
            ctx,
            "SELECT session_id, data FROM session_events WHERE type IN "
            "('subagent.start','subagent.catalog') AND data LIKE ? ORDER BY seq DESC LIMIT 40",
            ("%" + str(agent_id) + "%",),
        )
    except Exception:  # noqa: BLE001 - resolution best effort
        rows = []
    for item in rows:
        data = item.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                continue
        if isinstance(data, dict) and str(data.get("agentSessionId") or "") == str(agent_id):
            root = _session_row(ctx, str(item.get("session_id") or ""))
            if root is not None:
                return root
    return None


def _workspace_path(ctx: Any, row: dict[str, Any]) -> Path:
    """# 会话工作区路径。Session workspace path."""
    raw = str(row.get("workspace_path") or "").strip()
    if raw:
        return Path(raw)
    try:
        home = _home(ctx)
        ws = home.workspaces_resolve(
            ctx, str(row.get("owner") or ""), row.get("role") or "user", None
        )
        if isinstance(ws, dict) and ws.get("path"):
            return Path(str(ws["path"]))
    except Exception:  # noqa: BLE001 - fallback
        pass
    return Path.cwd()


def _resolve_wait_file(ctx: Any, row: dict[str, Any], raw: str) -> Path:
    """# 解析等待文件路径（相对工作区）。Resolve wait file path."""
    text = str(raw or "").strip()
    if not text:
        raise ValueError("file 路径不能为空")
    p = Path(text).expanduser()
    if not p.is_absolute():
        p = _workspace_path(ctx, row) / p
    try:
        return p.resolve()
    except OSError:
        return p


def _file_baseline(path: Path) -> dict[str, Any]:
    """# 文件基线元数据（不读内容）。File baseline metadata."""
    try:
        st = path.stat()
        return {
            "exists": True,
            "size": int(st.st_size),
            "mtime_ns": int(st.st_mtime_ns),
            "is_dir": bool(path.is_dir()),
        }
    except OSError:
        return {"exists": False, "size": 0, "mtime_ns": 0, "is_dir": False}


def _wait_id() -> str:
    """# 新等待 ID。New wait id."""
    return "wait-" + uuid.uuid4().hex[:16]


def _build_wait(
    ctx: Any, row: dict[str, Any], payload: dict[str, Any], agent_id: str
) -> tuple[dict[str, Any], str]:
    """# 校验并构造等待记录。Validate and build a wait record from request payload."""
    cfg = C.cfg()
    now = S.now()
    reason = str(payload.get("reason") or "").strip()[: C.MAX_REASON]
    if not reason:
        raise ValueError("wait 需要 reason")
    max_wait = float(cfg["max_wait_seconds"])
    seconds = payload.get("seconds")
    until = payload.get("until")
    job = str(payload.get("job") or "").strip()
    subagent = payload.get("subagent")
    file_raw = str(payload.get("file") or "").strip()
    file_mode = str(payload.get("file_mode") or "changed").strip().lower()
    event = str(payload.get("event") or "").strip()
    confirm = bool(payload.get("confirm"))
    timeout_raw = payload.get("timeout_seconds")
    timeout_seconds = None
    if timeout_raw is not None and str(timeout_raw).strip() != "":
        timeout_seconds = float(timeout_raw)
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds 必须大于 0")
    wid = _wait_id()
    spec: dict[str, Any] = {"reason": reason, "source": "cli"}
    kind = C.KIND_TIME
    if seconds is not None or until not in (None, ""):
        if seconds is not None:
            sec = float(seconds)
            if sec <= 0:
                raise ValueError("seconds 必须大于 0")
            wake_at = now + sec
        else:
            wake_at = float(until)
            if wake_at <= now:
                wake_at = now + 0.5
        if wake_at > now + max_wait:
            wake_at = now + max_wait
            spec["clamped"] = True
        spec.update({"seconds": max(0.0, wake_at - now), "wake_at": wake_at})
        timeout_at = wake_at
    elif job:
        kind = C.KIND_JOB
        spec["job"] = job
        spec["all"] = job.lower() in {"all", "*"}
        timeout_at = now + (timeout_seconds if timeout_seconds else 86400.0)
    elif subagent not in (None, ""):
        kind = C.KIND_SUBAGENT
        raw = str(subagent).strip()
        spec["all"] = raw.lower() in {"all", "*"}
        spec["agent_ids"] = (
            [] if spec["all"] else [part.strip() for part in raw.split(",") if part.strip()]
        )
        if not spec["all"] and not spec["agent_ids"]:
            raise ValueError("subagent 不能为空")
        timeout_at = now + (timeout_seconds if timeout_seconds else 86400.0)
    elif file_raw:
        kind = C.KIND_FILE
        if file_mode not in {"changed", "exists", "created", "deleted"}:
            raise ValueError("file_mode 必须是 changed/exists/created/deleted")
        path = _resolve_wait_file(ctx, row, file_raw)
        spec.update({"path": str(path), "file_mode": file_mode, "baseline": _file_baseline(path)})
        timeout_at = now + (timeout_seconds if timeout_seconds else 86400.0)
    elif event:
        kind = C.KIND_EVENT
        spec["key"] = event
        timeout_at = now + (timeout_seconds if timeout_seconds else 86400.0)
    elif confirm:
        kind = C.KIND_CONFIRM
        spec["key"] = "confirm:" + wid
        spec["wait_id"] = wid
        timeout_at = now + (timeout_seconds if timeout_seconds else 86400.0)
    else:
        raise ValueError("wait 需要时间/任务/子代理/文件/事件/确认条件之一")
    if kind != C.KIND_TIME:
        if timeout_at > now + max_wait:
            timeout_at = now + max_wait
            spec["clamped"] = True
        spec["timeout_seconds"] = max(0.0, timeout_at - now)
    objective = str(payload.get("objective") or "").strip()[: C.MAX_TEXT]
    wait = {
        "id": wid,
        "session_id": str(row["id"]),
        "agent_id": agent_id,
        "kind": kind,
        "reason": reason,
        "spec": spec,
        "origin": "agent",
        "created_at": now,
        "wake_at": float(spec.get("wake_at") or 0.0),
        "timeout_at": float(timeout_at),
        "status": C.WAIT_WAITING,
    }
    return wait, objective


def _waits_mod(ctx: Any) -> Any | None:
    """# 可选 waits 模块。Optional waits module."""
    try:
        return getattr(ctx.module.load_module("h2agent/admin/longrun"), "waits", None)
    except Exception:  # noqa: BLE001
        return None


def _budget_mod(ctx: Any) -> Any | None:
    """# 可选 budget 模块。Optional budget module."""
    try:
        return getattr(ctx.module.load_module("h2agent/admin/longrun"), "budget", None)
    except Exception:  # noqa: BLE001
        return None


def _watchdog_mod(ctx: Any) -> Any | None:
    """# 可选 watchdog 模块。Optional watchdog module."""
    try:
        return getattr(ctx.module.load_module("h2agent/admin/longrun"), "watchdog", None)
    except Exception:  # noqa: BLE001
        return None


def _eval_wait(ctx: Any, wait: dict[str, Any], now: float) -> dict[str, Any]:
    """# 评估等待条件（优先 waits 模块；基础兜底）。Evaluate a wait condition."""
    mod = _waits_mod(ctx)
    if mod is not None and hasattr(mod, "evaluate"):
        try:
            res = mod.evaluate(ctx, wait, now=now) or {}
            if isinstance(res, dict) and "triggered" in res:
                return res
        except Exception as exc:  # noqa: BLE001 - fallback still tries basic time
            return {"triggered": False, "expired": False, "result": {}, "error": str(exc)[:300]}
    kind = str(wait.get("kind") or "")
    spec = wait.get("spec") or {}
    now = float(now)
    if spec.get("force_wake"):
        return {"triggered": True, "expired": False, "result": {"force": True}, "error": ""}
    timeout_at = float(wait.get("timeout_at") or 0.0)
    if kind == C.KIND_TIME:
        due = float(wait.get("wake_at") or spec.get("wake_at") or 0.0)
        if due <= now:
            return {"triggered": True, "expired": False, "result": {"at": due}, "error": ""}
        return {"triggered": False, "expired": False, "result": {}, "error": ""}
    if kind in {C.KIND_EVENT, C.KIND_CONFIRM}:
        key = str(spec.get("key") or "")
        sig = S.signal_get(ctx, key) if key else None
        if sig is not None:
            return {
                "triggered": True,
                "expired": False,
                "result": {"key": key, "payload": sig.get("payload") or {}},
                "error": "",
            }
    if timeout_at > 0 and timeout_at <= now:
        return {"triggered": False, "expired": True, "result": {"timeout": True}, "error": ""}
    return {"triggered": False, "expired": False, "result": {}, "error": ""}


def _goal_todo(
    ctx: Any, session_id: str
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], str]:
    """# goal/todo 摘要。Goal/todo summary."""
    try:
        return SVC._goal_todo(ctx, session_id)
    except Exception:  # noqa: BLE001
        return None, [], ""


def _latest_checkpoint(ctx: Any, session_id: str) -> tuple[dict[str, Any] | None, float, int]:
    """# 最新检查点、时间与数量。Latest checkpoint, timestamp, count."""
    rows = S.checkpoints_list(ctx, session_id, limit=5)
    total = len(S.checkpoints_list(ctx, session_id, limit=200))
    if not rows:
        return None, 0.0, total
    cp = rows[0]
    return cp, float(cp.get("created_at") or 0.0), total


def _format_result(result: Any) -> str:
    """# 截断结果摘要。Short result string."""
    try:
        text = json.dumps(result, ensure_ascii=False)
    except TypeError, ValueError:
        text = str(result)
    return text[:1500]


def _wake_prompt(
    ctx: Any,
    row: dict[str, Any],
    task: dict[str, Any] | None,
    wait: dict[str, Any],
    result: dict[str, Any],
    *,
    expired: bool = False,
) -> str:
    """# 生成唤醒消息（优先 waits 模块）。Build the wake prompt."""
    objective = str((task or {}).get("objective") or row.get("title") or "长任务").strip()
    goal, todo, _rev = _goal_todo(ctx, str(row["id"]))
    cp, _ts, _n = _latest_checkpoint(ctx, str(row["id"]))
    mod = _waits_mod(ctx)
    if mod is not None and hasattr(mod, "build_wake_prompt"):
        try:
            text = mod.build_wake_prompt(
                task or {},
                wait,
                cp,
                goal,
                todo,
                "",
                result=result,
                expired=expired,
                now=S.now(),
            )
            if isinstance(text, str) and text.strip():
                return text
        except Exception:  # noqa: BLE001 - fallback prompt
            pass
    try:
        home = _home(ctx)
        cli = str(Path(home.project_dir(ctx)) / "bin" / "h2longrun")
    except Exception:  # noqa: BLE001
        cli = "python3 bin/h2longrun"
    lines = [
        "[h2agent 长任务唤醒] 调度器已满足你的等待条件并唤醒你；这是系统唤醒，不是用户新消息。",
        "任务目标：" + objective,
        "等待原因：" + str(wait.get("reason") or "") + "（" + str(wait.get("kind") or "") + "）",
        ("等待超时/条件未在时限内满足：" if expired else "等待结果：") + _format_result(result),
        "",
        "最近检查点（恢复基准）：",
        (str(cp.get("name") or "检查点") + " · " + str(cp.get("content") or ""))[:3000]
        if cp
        else "（尚无检查点；请先记录当前进度）",
        "",
    ]
    if goal:
        lines.append(
            "当前 goal："
            + str(goal.get("objective") or "")[:1200]
            + "（"
            + str(goal.get("phase") or "")
            + "）"
        )
    if todo:
        lines.append("当前 todo：")
        for item in todo[:12]:
            if isinstance(item, dict):
                lines.append(
                    "- [" + str(item.get("status") or "") + "] " + str(item.get("content") or "")
                )
    lines.extend(
        [
            "",
            "请从这里继续：",
            "1) 先核对最新检查点、产物、后台 job/子代理状态，不重复已完成工作；",
            "2) 继续未完成的步骤；如还需等待，先运行 checkpoint，再运行 wait（不要轮询/在 bash 里长 sleep）；",
            "3) 需要更多预算时用 extend；需要人确认时用 wait --confirm；",
            "4) 全部完成后运行 done --summary 并给出最终摘要。",
            "长任务 CLI："
            + cli
            + "（先用 status 查看当前任务/等待/检查点；协议见系统 Long-Running tasks 指引）。",
        ]
    )
    return "\n".join(lines)


class LongRunScheduler:
    """# 长任务运行时调度器（单例线程）。Long-run scheduler (singleton thread)."""

    def __init__(self) -> None:
        self._ctx: Any = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.RLock()
        self._started_at = 0.0
        self._last_tick_at = 0.0
        self._last_error = ""
        self._tick_seconds = float(C.cfg()["tick_seconds"])
        self._processed = 0
        self._wakes = 0
        self._errors = 0

    def is_running(self) -> bool:
        """# 是否运行中。Whether the scheduler is running."""
        thread = self._thread
        return bool(thread is not None and thread.is_alive() and not self._stop_event.is_set())

    def start(self, ctx: Any) -> dict[str, Any]:
        """# 启动调度器线程。Start the scheduler thread."""
        if self.is_running():
            return self.status(ctx)
        with self._lock:
            self._ctx = ctx
            self._stop_event.clear()
            self._started_at = S.now()
            self._last_error = ""
            self._tick_seconds = float(C.cfg()["tick_seconds"])
            S.ensure_schema(ctx)
            thread = threading.Thread(target=self._loop, name="h2agent-longrun", daemon=True)
            self._thread = thread
            thread.start()
        return self.status(ctx)

    def stop(self, ctx: Any, *, reason: str = "stop") -> dict[str, Any]:
        """# 停止调度器（等待/任务持久保留，重启恢复）。Stop scheduler; waits persist."""
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=max(2.0, self._tick_seconds + 1.5))
        with self._lock:
            self._thread = None
            self._last_error = ""
        return self.status(ctx)

    def status(self, ctx: Any | None = None) -> dict[str, Any]:
        """# 调度器状态。Scheduler status."""
        waits = 0
        tasks = 0
        try:
            c = ctx or self._ctx
            if c is not None:
                waits = len(S.waits_list(c, active=True))
                tasks = len(
                    [
                        t
                        for t in (S._store(c).query(c, "SELECT status FROM longrun_tasks") or [])
                        if str(t.get("status") or "") in C.LIVE_STATUSES
                    ]
                )
        except Exception:  # noqa: BLE001 - status best effort
            pass
        return {
            "running": self.is_running(),
            "started_at": self._started_at,
            "last_tick_at": self._last_tick_at,
            "last_error": self._last_error,
            "tick_seconds": self._tick_seconds,
            "active_waits": waits,
            "live_tasks": tasks,
            "processed_requests": self._processed,
            "wakes": self._wakes,
            "errors": self._errors,
            "version": "0.17.3",
        }

    def _loop(self) -> None:
        """# 调度循环。Scheduler loop."""
        while not self._stop_event.is_set():
            started = time.time()
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001 - loop must survive tick failures
                self._errors += 1
                self._last_error = f"{type(exc).__name__}: {str(exc)[:240]}"
                self._last_tick_at = S.now()
            elapsed = time.time() - started
            wait = max(0.1, self._tick_seconds - elapsed)
            self._stop_event.wait(wait)

    def tick(self, now: float | None = None) -> dict[str, int]:
        """# 执行一轮调度（请求→等待→预算→watchdog）。Run one tick."""
        ctx = self._ctx
        if ctx is None:
            return {"requests": 0, "wakes": 0}
        now = S.now() if now is None else float(now)
        with self._lock:
            counts = {"requests": 0, "wakes": 0, "stalls": 0, "watchdog": 0, "budget": 0}
            try:
                counts["requests"] = self._process_requests(now)
            except Exception as exc:  # noqa: BLE001 - requests best effort
                self._errors += 1
                self._last_error = "requests: " + str(exc)[:240]
            try:
                counts.update(self._process_waits(now))
            except Exception as exc:  # noqa: BLE001
                self._errors += 1
                self._last_error = "waits: " + str(exc)[:240]
            try:
                counts["watchdog"] = self._process_watchdog(now)
            except Exception as exc:  # noqa: BLE001
                self._errors += 1
                self._last_error = "watchdog: " + str(exc)[:240]
            self._last_tick_at = now
            return counts

    # ---------- request inbox ----------
    def _process_requests(self, now: float) -> int:
        """# 消费请求文件。Consume request files."""
        ctx = self._ctx
        root = S.requests_root(ctx)
        if not root.is_dir():
            return 0
        count = 0
        for path in sorted(root.glob("*/*.json")):
            try:
                if path.name.startswith("."):
                    continue
                raw = path.read_text(encoding="utf-8")
                req = json.loads(raw)
                if not isinstance(req, dict):
                    raise ValueError("请求必须是 JSON 对象")
                rid = str(req.get("id") or "").strip()
                if not rid:
                    raise ValueError("请求缺少 id")
                sid = str(req.get("session_id") or "").strip()
                if not sid:
                    raise ValueError("请求缺少 session_id")
                action = str(req.get("action") or "").strip()
                payload = req.get("payload") if isinstance(req.get("payload"), dict) else {}
                row = _resolve_root(ctx, sid)
                if row is None:
                    self._errors += 1
                    self._last_error = "请求对应会话不存在: " + sid[:80]
                    try:
                        path.unlink()
                    except OSError:
                        pass
                    continue
                if not S.request_record(ctx, req):
                    try:
                        path.unlink()
                    except OSError:
                        pass
                    continue
                self._processed += 1
                count += 1
                try:
                    result = self._handle_request(ctx, row, req, action, payload, now)
                    S.request_finish(ctx, rid, status="done", result=result)
                except Exception as exc:  # noqa: BLE001 - request error must not kill loop
                    self._errors += 1
                    self._last_error = "request: " + str(exc)[:240]
                    S.request_finish(ctx, rid, status="error", error=str(exc)[:800])
                    _record_error(ctx, str(row["id"]), rid, str(exc))
                try:
                    path.unlink()
                except OSError:
                    pass
            except Exception as exc:  # noqa: BLE001 - malformed request
                self._errors += 1
                self._last_error = "request file: " + str(exc)[:240]
                try:
                    path.unlink()
                except OSError:
                    pass
        return count

    def _handle_request(
        self,
        ctx: Any,
        row: dict[str, Any],
        req: dict[str, Any],
        action: str,
        payload: dict[str, Any],
        now: float,
    ) -> dict[str, Any]:
        """# 处理单条长任务请求。Handle one request."""
        root_id = str(row["id"])
        owner = str(row.get("owner") or "")
        role = _role_for(ctx, owner)
        raw_sid = str(req.get("session_id") or "")
        agent_id = "" if raw_sid == root_id else raw_sid
        ensure_actions = {
            C.REQ_WAIT,
            C.REQ_CHECKPOINT,
            C.REQ_DONE,
            C.REQ_EXTEND,
            C.REQ_PAUSE,
            C.REQ_RESUME,
        }
        created = False
        task = S.task_get(ctx, root_id)
        if action in ensure_actions or task is not None:
            task, created = self._ensure_task(ctx, row, str(payload.get("objective") or ""))
        if created:
            self._event(
                ctx,
                root_id,
                C.EV_STARTED,
                {
                    "objective": str((task or {}).get("objective") or ""),
                    "mode": str((task or {}).get("mode") or "normal"),
                },
            )
        if action == C.REQ_WAIT:
            wait, objective = _build_wait(ctx, row, payload, agent_id)
            if objective:
                task = S.task_update(ctx, root_id, objective=objective) or task
            old = S.waits_list(ctx, root_id, active=True)
            for item in old:
                if str(item.get("agent_id") or "") != agent_id:
                    continue
                S.wait_update(
                    ctx,
                    str(item["id"]),
                    status=C.WAIT_SUPERSEDED,
                    woken_at=now,
                    error="被新的等待取代",
                )
                self._event(
                    ctx,
                    root_id,
                    C.EV_WAIT_CANCELLED,
                    {
                        "waitId": str(item["id"]),
                        "kind": str(item.get("kind") or ""),
                        "reason": "superseded",
                        "agentId": agent_id,
                    },
                )
            wait = S.wait_insert(ctx, wait)
            S.task_update(
                ctx,
                root_id,
                status=C.WAITING,
                last_progress_at=float(task.get("last_progress_at") or 0.0),
            )
            self._event(
                ctx,
                root_id,
                C.EV_WAIT,
                {
                    "waitId": wait["id"],
                    "kind": wait["kind"],
                    "reason": wait["reason"],
                    "wakeAt": wait["wake_at"],
                    "timeoutAt": wait["timeout_at"],
                    "spec": wait["spec"],
                    "agentId": agent_id,
                    "createdAt": wait["created_at"],
                },
            )
            return {
                "wait_id": wait["id"],
                "kind": wait["kind"],
                "wake_at": wait["wake_at"],
                "timeout_at": wait["timeout_at"],
            }
        if action == C.REQ_CHECKPOINT:
            text = str(payload.get("text") or payload.get("content") or "")[
                : C.MAX_CHECKPOINT_CHARS
            ]
            if not text.strip():
                raise ValueError("检查点内容为空")
            cp = S.checkpoint_add(
                ctx,
                {
                    "session_id": root_id,
                    "agent_id": agent_id,
                    "name": str(payload.get("name") or "")[:200],
                    "content": text,
                    "data": payload.get("data") if isinstance(payload.get("data"), dict) else {},
                },
            )
            S.checkpoints_prune(ctx, root_id, keep=int(C.cfg()["max_checkpoints"]))
            S.task_update(ctx, root_id, last_progress_at=now, no_progress=0)
            self._event(
                ctx,
                root_id,
                C.EV_CHECKPOINT,
                {
                    "checkpointId": cp["id"],
                    "name": cp["name"],
                    "content": text[:2000],
                    "agentId": agent_id,
                    "source": "agent",
                    "ts": cp["created_at"],
                },
            )
            return {"checkpoint_id": cp["id"], "name": cp["name"]}
        if action == C.REQ_DONE:
            summary = str(payload.get("summary") or "")[: C.MAX_TEXT]
            if agent_id:
                self._event(
                    ctx,
                    root_id,
                    C.EV_CHECKPOINT,
                    {
                        "checkpointId": "",
                        "name": "子代理完成",
                        "content": summary[:2000],
                        "agentId": agent_id,
                        "source": "agent",
                        "ts": now,
                    },
                )
                return {"ok": True, "agent_id": agent_id, "root_completed": False}
            SVC._cancel_waits(ctx, root_id, status=C.WAIT_SUPERSEDED, reason="任务已完成")
            S.task_update(
                ctx,
                root_id,
                status=C.COMPLETED,
                completed_at=now,
                approval_reason="",
                pause_reason="",
            )
            self._event(ctx, root_id, C.EV_COMPLETED, {"summary": summary, "source": "agent"})
            self._audit(ctx, owner, role, "longrun.done", root_id, summary=summary[:300])
            return {"ok": True, "completed": True}
        if action == C.REQ_EXTEND:
            return self._extend(ctx, row, agent_id, payload)
        if action == C.REQ_CANCEL:
            wid = str(payload.get("wait_id") or "")
            rows = S.waits_list(ctx, root_id, active=True)
            changed = 0
            for item in rows:
                if wid and str(item.get("id")) != wid:
                    continue
                if not wid and agent_id and str(item.get("agent_id") or "") != agent_id:
                    continue
                S.wait_update(
                    ctx, str(item["id"]), status=C.WAIT_CANCELLED, woken_at=now, error="agent 取消"
                )
                self._event(
                    ctx,
                    root_id,
                    C.EV_WAIT_CANCELLED,
                    {
                        "waitId": str(item["id"]),
                        "kind": str(item.get("kind") or ""),
                        "reason": "agent_cancel",
                        "agentId": str(item.get("agent_id") or ""),
                    },
                )
                changed += 1
            SVC._sync_status_after_waits(ctx, root_id)
            return {"cancelled": changed}
        if action == C.REQ_SIGNAL:
            key = str(payload.get("key") or "").strip()
            if not key:
                raise ValueError("signal key 为空")
            S.signal_set(ctx, key, session_id=root_id, payload=payload.get("payload") or {})
            self._event(ctx, root_id, C.EV_SIGNAL, {"key": key, "source": "agent"})
            return {"key": key}
        if action in {C.REQ_PAUSE, C.REQ_RESUME}:
            if task and task.get("status") in {C.COMPLETED, C.CANCELLED}:
                raise ValueError("任务已结束")
            reason = str(payload.get("reason") or "")[:500]
            if action == C.REQ_PAUSE:
                S.task_update(ctx, root_id, status=C.PAUSED, pause_reason=reason or "agent 暂停")
                self._event(ctx, root_id, C.EV_PAUSED, {"reason": reason or "agent 暂停"})
            else:
                target = C.WAITING if S.waits_list(ctx, root_id, active=True) else C.ACTIVE
                S.task_update(ctx, root_id, status=target, pause_reason="", no_progress=0)
                self._event(ctx, root_id, C.EV_RESUMED, {"reason": reason or "agent 恢复"})
            return {"ok": True}
        raise ValueError("未知请求动作：" + action)

    def _ensure_task(
        self, ctx: Any, row: dict[str, Any], objective: str = ""
    ) -> tuple[dict[str, Any], bool]:
        """# 确保任务存在并返回是否新建。Ensure task, return created flag."""
        existing = S.task_get(ctx, str(row["id"]))
        task = SVC._ensure_task(ctx, row, objective=objective)
        return task, existing is None

    def _event(self, ctx: Any, session_id: str, kind: str, data: dict[str, Any]) -> None:
        """# 追加事件。Append event."""
        try:
            _store(ctx).append_event(ctx, session_id, kind, data)
        except Exception:  # noqa: BLE001
            pass

    def _audit(
        self, ctx: Any, user: str, role: str, action: str, session_id: str, **extra: Any
    ) -> None:
        """# 审计。Audit."""
        try:
            _store(ctx).audit(ctx, user, role, action, session_id, **extra)
        except Exception:  # noqa: BLE001
            pass

    def _extend(
        self, ctx: Any, row: dict[str, Any], agent_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """# 处理加时请求：自动化运行路由到 automation extensions，否则通用预算。"""
        root_id = str(row["id"])
        owner = str(row.get("owner") or "")
        role = _role_for(ctx, owner)
        seconds = float(payload.get("seconds") or C.DEFAULT_EXTEND_SECONDS)
        if seconds <= 0:
            raise ValueError("seconds 必须大于 0")
        reason = str(payload.get("reason") or "agent 自助加时")[: C.MAX_REASON]
        auto = None
        try:
            auto = _store(ctx).query_one(
                ctx,
                "SELECT id FROM automation_runs WHERE session_id = ? AND status = 'running' "
                "ORDER BY started_at DESC LIMIT 1",
                (root_id,),
            )
        except Exception:  # noqa: BLE001
            auto = None
        if auto is not None:
            run_id = str(auto["id"])
            safe_run = "".join(ch for ch in run_id if ch.isalnum() or ch in "-_.")[:80]
            folder = S.h2_dir(ctx) / "automations" / "extensions"
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / (safe_run + ".json")
            granted = max(60.0, min(seconds, 3600.0))
            data = {
                "seconds": granted,
                "reason": reason,
                "source": "agent",
                "session_id": root_id,
                "requested_at": S.now(),
            }
            tmp = folder / ("." + safe_run + ".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, target)
            self._event(
                ctx,
                root_id,
                C.EV_EXTEND,
                {
                    "source": "automation",
                    "granted_seconds": granted,
                    "requested_seconds": seconds,
                    "reason": reason,
                    "automation_run_id": run_id,
                    "agentId": agent_id,
                },
            )
            self._audit(
                ctx, owner, role, "longrun.extend", root_id, seconds=granted, source="automation"
            )
            return {"ok": True, "routed": "automation", "granted_seconds": granted}
        task = S.task_get(ctx, root_id)
        if task is None or not (
            task.get("budget_enabled") or float(task.get("deadline_at") or 0) > 0
        ):
            self._event(
                ctx,
                root_id,
                C.EV_EXTEND,
                {
                    "source": "agent",
                    "granted_seconds": 0.0,
                    "requested_seconds": seconds,
                    "reason": reason,
                    "unlimited": True,
                    "agentId": agent_id,
                    "message": "未启用时间预算（默认不限）",
                },
            )
            return {"ok": True, "granted_seconds": 0.0, "unlimited": True}
        mod = _budget_mod(ctx)
        if mod is not None and hasattr(mod, "handle_extend_request"):
            try:
                res = mod.handle_extend_request(
                    ctx,
                    row,
                    {"seconds": seconds, "reason": reason, "agent_id": agent_id},
                )
                if isinstance(res, dict):
                    return res
            except Exception as exc:  # noqa: BLE001 - fallback direct
                self._last_error = "budget extend: " + str(exc)[:200]
        res = SVC._apply_extend(ctx, root_id, seconds, source="agent", reason=reason)
        return res

    # ---------- waits / budget / watchdog ----------
    def _process_waits(self, now: float) -> dict[str, int]:
        """# 评估等待、加时与唤醒。Evaluate waits, budgets and wake."""
        ctx = self._ctx
        counts = {"wakes": 0, "stalls": 0, "budget": 0}
        # 预算先于唤醒：到期自动加时/人工批准
        counts["budget"] = self._check_budgets(now)
        waits = S.waits_list(ctx, active=True)
        for wait in waits:
            root_id = str(wait.get("session_id") or "")
            row = _session_row(ctx, root_id)
            if row is None:
                continue
            if not self._session_alive_for_wake(ctx, root_id, wait):
                continue
            task = S.task_get(ctx, root_id)
            status = str((task or {}).get("status") or "")
            if status in {C.PAUSED, C.NEEDS_APPROVAL, C.STALLED, C.COMPLETED, C.CANCELLED}:
                continue
            goal_now, _todo_now, _rev_now = _goal_todo(ctx, root_id)
            if str((goal_now or {}).get("phase") or "") == "complete":
                # DSH 目标已由目标轮完成：长任务同步收尾，不再重复唤醒。
                SVC._cancel_waits(ctx, root_id, status=C.WAIT_SUPERSEDED, reason="目标已完成")
                S.task_update(
                    ctx,
                    root_id,
                    status=C.COMPLETED,
                    completed_at=now,
                    approval_reason="",
                    pause_reason="",
                )
                self._event(
                    ctx,
                    root_id,
                    C.EV_COMPLETED,
                    {
                        "summary": "DSH goal 已完成；长任务自动收尾",
                        "source": "goal",
                    },
                )
                continue
            res = _eval_wait(ctx, wait, now)
            if not res.get("triggered") and not res.get("expired"):
                continue
            if self._bridge_running(ctx, root_id):
                continue
            if str(wait.get("agent_id") or ""):
                started = self._wake_child(ctx, row, wait, res, now)
            else:
                started = self._wake_root(ctx, row, task, wait, res, now, counts)
            if started:
                counts["wakes"] += 1
        return counts

    def _session_alive_for_wake(self, ctx: Any, root_id: str, wait: dict[str, Any]) -> bool:
        """# 等待是否仍有效（会话/任务存在）。Check wait still valid."""
        if _session_row(ctx, root_id) is None:
            S.wait_update(ctx, str(wait["id"]), status=C.WAIT_EXPIRED, error="会话已删除")
            return False
        return True

    def _bridge_running(self, ctx: Any, session_id: str) -> bool:
        """# 会话是否正在运行。Whether session is running."""
        try:
            return bool(_bridge(ctx).is_running(session_id))
        except Exception:  # noqa: BLE001 - fallback false
            return False

    def _wake_root(
        self,
        ctx: Any,
        row: dict[str, Any],
        task: dict[str, Any] | None,
        wait: dict[str, Any],
        res: dict[str, Any],
        now: float,
        counts: dict[str, int],
    ) -> bool:
        """# 唤醒根会话（含无进展/预算检查）。Wake the root session."""
        root_id = str(row["id"])
        expired = bool(res.get("expired"))
        if not self._check_wake_limits(ctx, row, task, wait, res, now, counts):
            return False
        result = res.get("result") or {}
        prompt = _wake_prompt(ctx, row, task, wait, result, expired=expired)
        try:
            bridge = _bridge(ctx)
            if bridge.is_running(root_id):
                return False
            self._event(
                ctx,
                root_id,
                C.EV_WAKE,
                {
                    "waitId": wait["id"],
                    "kind": wait.get("kind"),
                    "reason": wait.get("reason"),
                    "expired": expired,
                    "result": _format_result(result)[:800],
                },
            )
            bridge.start_run(
                ctx,
                str(row["owner"]),
                _role_for(ctx, str(row["owner"])),
                root_id,
                # 长任务唤醒使用常规审批语义：完全权限下非核心自动放行；h2code/h2agent
                # 核心/其他安全级别会生成待审批并等待人工，不再静默自动拒绝。
                {"text": prompt, "unattended": False},
            )
        except Exception as exc:  # noqa: BLE001 - retry on next tick
            attempts = int(wait.get("attempts") or 0) + 1
            S.wait_update(ctx, str(wait["id"]), attempts=attempts, error=str(exc)[:500])
            if attempts >= 3:
                S.wait_update(
                    ctx,
                    str(wait["id"]),
                    status=C.WAIT_CANCELLED,
                    woken_at=now,
                    error="唤醒失败：" + str(exc)[:300],
                )
                self._event(
                    ctx,
                    root_id,
                    C.EV_REQUEST_ERROR,
                    {
                        "requestId": "",
                        "message": "唤醒失败：" + str(exc)[:300],
                        "waitId": wait["id"],
                    },
                )
            return False
        S.wait_update(
            ctx,
            str(wait["id"]),
            status=C.WAIT_WOKEN,
            woken_at=now,
            result=result,
            attempts=int(wait.get("attempts") or 0),
        )
        latest_cp, cp_ts, _n = _latest_checkpoint(ctx, root_id)
        _goal, _todo, revision = _goal_todo(ctx, root_id)
        S.task_update(
            ctx,
            root_id,
            status=C.ACTIVE,
            wake_count=int((task or {}).get("wake_count") or 0) + 1,
            last_wake_at=now,
            last_wake_checkpoint_at=cp_ts,
            last_wake_goal_rev=revision,
            pause_reason="",
            approval_reason="",
        )
        self._wakes += 1
        return True

    def _check_wake_limits(
        self,
        ctx: Any,
        row: dict[str, Any],
        task: dict[str, Any] | None,
        wait: dict[str, Any],
        res: dict[str, Any],
        now: float,
        counts: dict[str, int],
    ) -> bool:
        """# 检查唤醒次数/无进展/预算；必要时停滞或需要批准。Check wake limits and progress."""
        root_id = str(row["id"])
        if task is None:
            return True
        wake_count = int(task.get("wake_count") or 0)
        max_wakes = int(task.get("max_wakes") or C.DEFAULT_MAX_WAKES)
        if wake_count >= max_wakes:
            S.task_update(
                ctx,
                root_id,
                status=C.NEEDS_APPROVAL,
                approval_reason="唤醒次数已达上限（%d），需要人工确认" % max_wakes,
            )
            self._event(
                ctx,
                root_id,
                C.EV_NEEDS_APPROVAL,
                {
                    "reason": "max_wakes",
                    "limit": max_wakes,
                    "waitId": wait.get("id"),
                },
            )
            self._notify(ctx, root_id, "长任务唤醒次数达上限", "需要人工确认后继续")
            return False
        latest_cp, cp_ts, _n = _latest_checkpoint(ctx, root_id)
        _goal, _todo, revision = _goal_todo(ctx, root_id)
        if wake_count <= 0:
            return True
        last_cp = float(task.get("last_wake_checkpoint_at") or 0.0)
        last_goal = str(task.get("last_wake_goal_rev") or "")
        last_progress = float(task.get("last_progress_at") or 0.0)
        last_wake = float(task.get("last_wake_at") or 0.0)
        progressed = (
            cp_ts > last_cp + 1e-6 or revision != last_goal or last_progress > last_wake + 1e-6
        )
        if progressed:
            if int(task.get("no_progress") or 0):
                S.task_update(ctx, root_id, no_progress=0)
            return True
        no_progress = int(task.get("no_progress") or 0) + 1
        limit = int(task.get("no_progress_limit") or C.DEFAULT_NO_PROGRESS_LIMIT)
        if no_progress >= limit:
            S.task_update(
                ctx,
                root_id,
                status=C.STALLED,
                no_progress=no_progress,
                approval_reason="连续 %d 次唤醒没有新检查点/目标进展，已停滞" % no_progress,
            )
            self._event(
                ctx,
                root_id,
                C.EV_STALLED,
                {
                    "waitId": wait.get("id"),
                    "noProgress": no_progress,
                    "limit": limit,
                    "message": "连续唤醒未检测到检查点/目标进展；等待人工恢复或继续",
                },
            )
            self._notify(ctx, root_id, "长任务疑似无进展", "已暂停自动唤醒，请人工确认")
            counts["stalls"] += 1
            return False
        S.task_update(ctx, root_id, no_progress=no_progress)
        return True

    def _wake_child(
        self,
        ctx: Any,
        row: dict[str, Any],
        wait: dict[str, Any],
        res: dict[str, Any],
        now: float,
    ) -> bool:
        """# 唤醒子代理（通过 AgentService.message 继续其会话）。Wake a child agent."""
        root_id = str(row["id"])
        agent_id = str(wait.get("agent_id") or "")
        result = res.get("result") or {}
        expired = bool(res.get("expired"))
        prompt = _wake_prompt(ctx, row, S.task_get(ctx, root_id), wait, result, expired=expired)
        try:
            agents = ctx.module.load(
                "h2agent/admin/agents", class_name="AgentService", singleton=True
            )
            agents.message(
                ctx,
                str(row["owner"]),
                _role_for(ctx, str(row["owner"])),
                root_id,
                agent_id,
                prompt,
                delivery="queue",
            )
        except Exception as exc:  # noqa: BLE001 - retry
            attempts = int(wait.get("attempts") or 0) + 1
            S.wait_update(ctx, str(wait["id"]), attempts=attempts, error=str(exc)[:500])
            if attempts >= 3:
                S.wait_update(
                    ctx,
                    str(wait["id"]),
                    status=C.WAIT_CANCELLED,
                    woken_at=now,
                    error="子代理唤醒失败：" + str(exc)[:300],
                )
            return False
        S.wait_update(ctx, str(wait["id"]), status=C.WAIT_WOKEN, woken_at=now, result=result)
        self._event(
            ctx,
            root_id,
            C.EV_WAKE,
            {
                "waitId": wait["id"],
                "kind": wait.get("kind"),
                "reason": wait.get("reason"),
                "agentId": agent_id,
                "expired": expired,
                "result": _format_result(result)[:800],
                "source": "child",
            },
        )
        self._wakes += 1
        return True

    def _check_budgets(self, now: float) -> int:
        """# 检查时间/token 预算：自动加时/人工批准/停滞。Check budgets and auto-extend."""
        ctx = self._ctx
        changed = 0
        try:
            rows = _store(ctx).query(ctx, "SELECT * FROM longrun_tasks")
        except Exception:  # noqa: BLE001
            return 0
        for raw in rows:
            task = S._row_task(raw)
            if task is None:
                continue
            status = str(task.get("status") or "")
            if status in {C.PAUSED, C.NEEDS_APPROVAL, C.STALLED, C.COMPLETED, C.CANCELLED}:
                continue
            root_id = str(task.get("session_id") or "")
            mod = _budget_mod(ctx)
            if mod is not None and hasattr(mod, "check_deadline"):
                try:
                    res = mod.check_deadline(ctx, task, now)
                    if isinstance(res, dict) and res.get("changed"):
                        changed += 1
                    continue
                except Exception as exc:  # noqa: BLE001 - fallback below
                    self._last_error = "budget check: " + str(exc)[:200]
            if not bool(task.get("budget_enabled")):
                continue
            token_limit = int(task.get("token_limit") or 0)
            if token_limit > 0:
                used = SVC._tokens_used(ctx, root_id, float(task.get("started_at") or 0.0))
                if used >= token_limit:
                    S.task_update(
                        ctx,
                        root_id,
                        status=C.NEEDS_APPROVAL,
                        tokens_used=used,
                        approval_reason="token 预算已达上限（%d/%d）" % (used, token_limit),
                    )
                    self._event(
                        ctx,
                        root_id,
                        C.EV_NEEDS_APPROVAL,
                        {
                            "reason": "token_limit",
                            "tokens_used": used,
                            "token_limit": token_limit,
                        },
                    )
                    self._notify(ctx, root_id, "长任务 token 预算达上限", "需要人工批准后继续")
                    changed += 1
                    continue
            deadline = float(task.get("deadline_at") or 0.0)
            if deadline <= 0 or now < deadline:
                continue
            active = self._has_active_work(ctx, root_id, task)
            cfg = C.cfg()
            cap = float(task.get("max_extend_seconds") or 0.0)
            extended = float(task.get("extended_seconds") or 0.0)
            remaining = max(0.0, cap - extended) if cap > 0 else float("inf")
            if active and remaining > 0:
                inc = min(float(task.get("extend_seconds") or cfg["extend_seconds"]), remaining)
                SVC._apply_extend(
                    ctx, root_id, inc, source="auto", reason="到点仍有活跃工作，自动加时"
                )
                changed += 1
            else:
                why = "总加时已达上限" if active else "到点无活跃工作"
                S.task_update(
                    ctx,
                    root_id,
                    status=C.NEEDS_APPROVAL,
                    approval_reason="时间预算到期（" + why + "）",
                )
                self._event(
                    ctx,
                    root_id,
                    C.EV_NEEDS_APPROVAL,
                    {
                        "reason": "deadline",
                        "message": why,
                        "deadline_at": deadline,
                        "extended_seconds": extended,
                        "max_extend_seconds": cap,
                    },
                )
                self._notify(ctx, root_id, "长任务时间预算到期", why)
                changed += 1
        return changed

    def _has_active_work(self, ctx: Any, root_id: str, task: dict[str, Any]) -> bool:
        """# 是否存在活跃工作（运行/等待/job/子代理）。Whether active work remains."""
        if self._bridge_running(ctx, root_id):
            return True
        if S.waits_list(ctx, root_id, active=True):
            return True
        try:
            rows = _store(ctx).query(
                ctx,
                "SELECT type,data FROM session_events WHERE session_id = ? AND type IN "
                "('job.registered','job.settled') ORDER BY seq DESC LIMIT 60",
                (root_id,),
            )
            open_jobs: set[str] = set()
            for item in reversed(rows):
                data = item.get("data")
                if isinstance(data, str):
                    try:
                        data = json.loads(data)
                    except ValueError:
                        continue
                if not isinstance(data, dict):
                    continue
                jid = str(data.get("jobId") or data.get("id") or "")
                if not jid:
                    continue
                if item.get("type") == "job.registered":
                    open_jobs.add(jid)
                else:
                    open_jobs.discard(jid)
            if open_jobs:
                return True
        except Exception:  # noqa: BLE001
            pass
        return False

    def _process_watchdog(self, now: float) -> int:
        """# 后台工作 watchdog：agent 结束后仍有活跃 job/子代理时补发继续提示。"""
        ctx = self._ctx
        mod = _watchdog_mod(ctx)
        if mod is None or not hasattr(mod, "find_watchdog_candidates"):
            return 0
        try:
            candidates = mod.find_watchdog_candidates(ctx, now) or []
        except Exception as exc:  # noqa: BLE001
            self._last_error = "watchdog: " + str(exc)[:200]
            return 0
        count = 0
        for cand in candidates:
            if not isinstance(cand, dict):
                continue
            root_id = str(cand.get("session_id") or "")
            if not root_id or self._bridge_running(ctx, root_id):
                continue
            row = _session_row(ctx, root_id)
            if row is None:
                continue
            if S.waits_list(ctx, root_id, active=True):
                continue
            prompt = str(cand.get("prompt") or "").strip()
            if not prompt:
                continue
            try:
                _bridge(ctx).start_run(
                    ctx,
                    str(row["owner"]),
                    _role_for(ctx, str(row["owner"])),
                    root_id,
                    {"text": prompt, "unattended": False},
                )
            except Exception as exc:  # noqa: BLE001
                self._last_error = "watchdog start: " + str(exc)[:200]
                continue
            try:
                if hasattr(mod, "mark_watchdog_sent"):
                    mod.mark_watchdog_sent(ctx, cand, now)
            except Exception:  # noqa: BLE001
                pass
            self._event(
                ctx,
                root_id,
                C.EV_WATCHDOG,
                {
                    "jobs": cand.get("jobs") or [],
                    "reason": str(cand.get("reason") or "")[:300],
                },
            )
            count += 1
        return count

    def _notify(self, ctx: Any, session_id: str, title: str, detail: str) -> None:
        """# 通知（应用内事件 + 可选 webhook，best-effort）。Notify in-app and optionally webhook."""
        token = ""
        try:
            task = S.task_get(ctx, session_id)
            token = str((task or {}).get("hook_token") or "")
        except Exception:  # noqa: BLE001
            token = ""
        try:
            _store(ctx).append_event(
                ctx,
                session_id,
                "longrun.notify",
                {
                    "title": title,
                    "detail": detail,
                    "hookToken": token,
                    "at": S.now(),
                },
            )
        except Exception:  # noqa: BLE001
            pass
        url = str(C.cfg().get("notify_webhook") or "").strip()
        if not url:
            return
        try:
            payload = json.dumps(
                {
                    "session_id": session_id,
                    "title": title,
                    "detail": detail,
                    "hook_token": token,
                    "at": S.now(),
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                url, data=payload, method="POST", headers={"Content-Type": "application/json"}
            )
            urllib.request.urlopen(req, timeout=2.5).read(2048)
        except Exception:  # noqa: BLE001 - notification must not break scheduler
            pass


_REGISTRY: dict[str, LongRunScheduler] = {}
_REGISTRY_LOCK = threading.Lock()


def get_scheduler(ctx: Any) -> LongRunScheduler:
    """# 获取进程内单例调度器。Get process singleton scheduler."""
    key = str(S.h2_dir(ctx)) if ctx is not None else "default"
    with _REGISTRY_LOCK:
        inst = _REGISTRY.get(key)
        if inst is None:
            inst = LongRunScheduler()
            _REGISTRY[key] = inst
        return inst
