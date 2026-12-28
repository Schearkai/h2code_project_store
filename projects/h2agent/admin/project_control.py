"""
# h2agent 项目生命周期内部控制 / h2agent internal project lifecycle control

通过 h2code runtime 的内部控制通道（run/control 请求/响应 + run/projects 状态文件）重启/启动/停止项目，
不启动 shell、不执行 init.py；与 h2code-dev MCP 的 h2code_project_control 工具使用同一协议（独立实现，
避免动态加载模块）。Internal project lifecycle control via the runtime control channel (run/control
request/response and run/projects status files); no shell or init.py. Shares the protocol with the
h2code-dev MCP project-control tool.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import ctypes
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any

ACTIONS = ("status", "reload", "start", "stop")
MAX_TIMEOUT = 30.0
PROJECT_TERMINAL = {
    "reload": {"RUNNING", "FAILED"},
    "start": {"RUNNING", "FAILED"},
    "stop": {"STOPPED", "FAILED"},
}


def _root(ctx: Any) -> Path:
    """# 取仓库/runtime 根。Resolve repo/runtime root."""
    home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
    return Path(home.repo_root(ctx))


def _read_json(path: Path) -> dict[str, Any] | None:
    """# 读取 JSON 对象。Read a JSON object."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    return raw if isinstance(raw, dict) else None


def _pid_alive(pid: Any) -> bool:
    """# 判断 PID 存活（Windows 用 OpenProcess；不可用 os.kill(pid, 0)）。Best-effort liveness check.

    Windows 的 os.kill(pid, 0) 等价于 CTRL_C_EVENT=0：会向控制台发送 Ctrl+C（可能停止同控制台的
    runtime）而非探测存活；这里改用 OpenProcess+GetExitCodeProcess。POSIX 仍用 kill 0。
    """
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        try:
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            handle = kernel32.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return False
            try:
                code = ctypes.c_ulong()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                return int(code.value) == 259
            finally:
                kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001 - platform probe failure
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _runtime(root: Path) -> dict[str, Any]:
    """# runtime 状态快照。Runtime snapshot."""
    lock = _read_json(root / "run" / "h2code.lock") or {}
    status = _read_json(root / "run" / "status.json") or {}
    pid = lock.get("pid") if isinstance(lock.get("pid"), int) else status.get("pid")
    alive = _pid_alive(pid)
    phase = str(status.get("phase") or ("RUNNING" if alive else "STOPPED"))
    if not alive:
        phase = "STOPPED"
    return {
        "running": bool(alive),
        "phase": phase,
        "pid": pid if isinstance(pid, int) else None,
        "instance_id": str(lock.get("instance_id") or status.get("instance_id") or ""),
        "root": str(root),
    }


def _projects(root: Path, project_id: str | None = None) -> list[dict[str, Any]]:
    """# 项目运行态白名单字段。Allowlisted project states."""
    status = _read_json(root / "run" / "status.json") or {}
    raw_map = status.get("projects") if isinstance(status.get("projects"), dict) else {}
    ids: list[str] = []
    candidates = list(raw_map.keys())
    project_dir = root / "project"
    if project_dir.is_dir():
        candidates += sorted(p.name for p in project_dir.iterdir() if p.is_dir())
    for raw_id in candidates:
        pid = str(raw_id or "")
        if pid and pid not in ids:
            ids.append(pid)
    if project_id is not None and project_id not in ids:
        ids.append(project_id)
    out: list[dict[str, Any]] = []
    for pid in ids:
        if project_id is not None and pid != project_id:
            continue
        raw = raw_map.get(pid) if isinstance(raw_map.get(pid), dict) else None
        if raw is None:
            raw = _read_json(root / "run" / "projects" / f"{pid}.json") or {}
        item: dict[str, Any] = {
            "id": pid,
            "state": str(raw.get("state") or "STOPPED"),
            "pid": raw.get("pid") if isinstance(raw.get("pid"), int) else None,
            "desired": bool(raw.get("desired", False)),
            "restarts": int(raw.get("restarts") or 0),
            "crashes": int(raw.get("crashes") or 0),
        }
        for key in ("started_at", "updated_at", "exit_code"):
            if raw.get(key) is not None:
                item[key] = raw[key]
        err = raw.get("error")
        if isinstance(err, dict) and err:
            item["error"] = {
                "code": str(err.get("code") or ""),
                "message": str(err.get("message") or "")[:300],
            }
        out.append(item)
    return out


def _exists(root: Path, pid: str) -> bool:
    """# 项目目录是否存在。Whether the project directory exists."""
    base = root / "project" / pid
    return base.is_dir() and not base.is_symlink()


def _clean_project(raw: Any) -> str:
    """# 校验项目 id。Validate a project id."""
    pid = str(raw or "").strip()[:48]
    if not pid or "/" in pid or "\\" in pid or pid.startswith("."):
        raise ValueError("项目 id 无效")
    return pid


def validate_action(action: Any) -> str:
    """# 校验动作。Validate control action."""
    act = str(action or "status").strip().lower()
    if act not in ACTIONS:
        raise ValueError("action 只能是 status/reload/start/stop")
    return act


def status(ctx: Any, project: str | None = None) -> dict[str, Any]:
    """# 查询 runtime/项目运行态。Return runtime/project status."""
    root = _root(ctx)
    wanted: str | None = None
    if project is not None and str(project).strip():
        wanted = _clean_project(project)
        if not _exists(root, wanted):
            raise ValueError(f"project does not exist: project/{wanted}")
    return {"ok": True, "runtime": _runtime(root), "projects": _projects(root, wanted)}


def _submit(root: Path, action: str, project: str) -> str:
    """# 写内部控制请求（原子）。Submit internal control request."""
    control_dir = root / "run" / "control"
    control_dir.mkdir(parents=True, exist_ok=True)
    request_id = "req-api-" + secrets.token_hex(8)
    target = control_dir / (request_id + ".json")
    temp = control_dir / ("." + request_id + ".tmp")
    payload = {"id": request_id, "action": action, "project": project, "created_at": time.time()}
    temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, target)
    return request_id


def _wait_response(root: Path, request_id: str, deadline: float) -> dict[str, Any] | None:
    """# 等待 runtime 控制响应。Wait for the control response."""
    path = root / "run" / "control" / "responses" / (request_id + ".json")
    while time.monotonic() < deadline:
        if path.is_file():
            raw = _read_json(path)
            if raw is not None:
                try:
                    path.unlink()
                except OSError:
                    pass
                return raw
        time.sleep(0.05)
    return None


def _wait_terminal(
    root: Path, action: str, pid: str, before: int | None, deadline: float
) -> dict[str, Any]:
    """# 等待项目终态。Wait for the project terminal state."""
    terminal = PROJECT_TERMINAL.get(action, {"RUNNING", "FAILED", "STOPPED"})
    latest: dict[str, Any] = {"id": pid, "state": "STOPPED", "pid": None}
    while True:
        items = _projects(root, pid)
        if items:
            latest = items[0]
        state = str(latest.get("state") or "")
        current = latest.get("pid") if isinstance(latest.get("pid"), int) else None
        if state in terminal:
            if action in {"reload", "start"}:
                if state == "FAILED" or current is None or current != before or state == "RUNNING":
                    return latest
            else:
                return latest
        if time.monotonic() >= deadline:
            return latest
        time.sleep(0.08)


def control(ctx: Any, action: str, project: str, *, timeout: float = 20.0) -> dict[str, Any]:
    """# 控制项目生命周期（等待完成）。Control project lifecycle and wait."""
    root = _root(ctx)
    act = validate_action(action)
    if act == "status":
        return status(ctx, project or None)
    pid = _clean_project(project)
    if pid == "h2agent":
        raise ValueError("h2agent 自身仅支持通过本 API 的重启（异步），不能同步停止/启动")
    if not _exists(root, pid):
        raise ValueError(f"project does not exist: project/{pid}")
    runtime = _runtime(root)
    if not runtime.get("running"):
        raise ValueError("h2code runtime 未运行")
    before_items = _projects(root, pid)
    before = before_items[0] if before_items else {}
    pid_before = before.get("pid") if isinstance(before.get("pid"), int) else None
    start = time.monotonic()
    limit = max(1.0, min(float(timeout or 20.0), MAX_TIMEOUT))
    request_id = _submit(root, act, pid)
    response = _wait_response(root, request_id, start + limit)
    final_deadline = start + min(limit + 6.0, 32.0)
    if response is None:
        final = _wait_terminal(
            root, act, pid, pid_before, min(time.monotonic() + 1.0, final_deadline)
        )
        return {
            "ok": False,
            "action": act,
            "project": pid,
            "state": final.get("state"),
            "pid_before": pid_before,
            "pid_after": final.get("pid"),
            "runtime": _runtime(root),
            "duration_ms": int((time.monotonic() - start) * 1000),
            "code": "H2-6001",
            "message": "runtime did not answer the control request in time",
        }
    payload_ok = bool(response.get("ok"))
    error = response.get("error") if isinstance(response.get("error"), dict) else {}
    code = str(response.get("code") or error.get("code") or "")
    message = str(response.get("message") or error.get("message") or "")
    final = _wait_terminal(root, act, pid, pid_before, final_deadline)
    state = str(final.get("state") or response.get("state") or "")
    pid_after = final.get("pid") if isinstance(final.get("pid"), int) else None
    ok = (
        payload_ok and state not in {"FAILED", "STOPPED"}
        if act in {"reload", "start"}
        else payload_ok and state != "FAILED"
    )
    if act == "stop" and payload_ok and state in {"STOPPED", "FAILED", "DISABLED"}:
        ok = True
    if not ok:
        err = final.get("error") if isinstance(final.get("error"), dict) else {}
        code = code or str(err.get("code") or "H2-4002")
        message = message or str(err.get("message") or f"project {act} failed (state={state})")
    result: dict[str, Any] = {
        "ok": bool(ok),
        "action": act,
        "project": pid,
        "state": state,
        "pid_before": pid_before,
        "pid_after": pid_after,
        "runtime": _runtime(root),
        "duration_ms": int((time.monotonic() - start) * 1000),
    }
    if code:
        result["code"] = code
    if message:
        result["message"] = message
    return result


def schedule_self_reload(ctx: Any, project: str = "h2agent", delay: float = 0.7) -> dict[str, Any]:
    """# 异步请求重启 h2agent 自身（先让 HTTP 响应返回）。Schedule self reload."""
    root = _root(ctx)
    pid = _clean_project(project)
    if pid != "h2agent":
        raise ValueError("schedule_self_reload 仅用于 h2agent 自身")
    runtime = _runtime(root)
    if not runtime.get("running"):
        raise ValueError("h2code runtime 未运行")
    request_id = "req-api-" + secrets.token_hex(8)

    def _fire() -> None:
        time.sleep(max(0.05, float(delay)))
        try:
            _submit_id = _submit_with_id(root, "reload", pid, request_id)
            try:
                ctx.log.info("h2agent self reload requested", request_id=_submit_id)
            except Exception:  # noqa: BLE001 - logging must not break reload
                pass
        except Exception as exc:  # noqa: BLE001 - background best effort
            try:
                ctx.log.error("h2agent self reload submit failed", error=type(exc).__name__)
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=_fire, name="h2agent-self-reload", daemon=True).start()
    return {
        "scheduled": True,
        "action": "reload",
        "project": pid,
        "request_id": request_id,
        "state": "RESTARTING",
    }


def _submit_with_id(root: Path, action: str, project: str, request_id: str) -> str:
    """# 以指定 request id 写请求（自重启用）。Submit request with a preselected id."""
    control_dir = root / "run" / "control"
    control_dir.mkdir(parents=True, exist_ok=True)
    target = control_dir / (request_id + ".json")
    temp = control_dir / ("." + request_id + ".tmp")
    payload = {"id": request_id, "action": action, "project": project, "created_at": time.time()}
    temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, target)
    return request_id
