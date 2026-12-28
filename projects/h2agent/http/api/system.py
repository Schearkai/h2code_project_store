"""
# h2agent 系统维护 API / h2agent system API

仅 system：GET /api/system?what=orphans|audit；POST /api/system action=orphan_cleanup（可 apply=true）。
孤儿扫描/清理不删除工作区文件与有效会话；审计只读；全部操作写审计、no-store、同源校验。
System-only: GET /api/system?what=orphans|audit; POST action=orphan_cleanup (apply=true optional).
Orphan cleanup never removes workspace files or valid sessions; audit read-only; all audited,
no-store, same-origin writes.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from h2code.error import H2Error

_STARTED_AT = time.time()
_DSH_VERSION_CACHE: dict[str, Any] = {"value": "", "checked": 0.0}


def _read_json_file(path: Path) -> dict[str, Any]:
    """# 读取 JSON 文件（失败返回空）。Read a JSON file defensively."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _dir_bytes(path: Path, *, budget: float = 0.5) -> dict[str, Any]:
    """# 有界统计目录大小（避免大 node_modules/超时）。Bounded directory size."""
    if not path.is_dir():
        return {"bytes": 0, "files": 0, "truncated": False}
    started = time.monotonic()
    total = 0
    files = 0
    truncated = False
    for root, dirs, names in os.walk(path):
        dirs[:] = [d for d in dirs if d not in {"node_modules", "__pycache__"}]
        for name in names:
            if time.monotonic() - started > budget:
                truncated = True
                break
            full = os.path.join(root, name)
            try:
                if os.path.islink(full) or not os.path.isfile(full):
                    continue
                total += os.path.getsize(full)
                files += 1
            except OSError:
                continue
        if truncated:
            break
    return {"bytes": total, "files": files, "truncated": truncated}


def _dsh_info() -> dict[str, Any]:
    """# 定位并缓存 dsh CLI 版本（3s 超时）。Locate and cache dsh CLI version."""
    now = time.time()
    if _DSH_VERSION_CACHE["checked"] and now - _DSH_VERSION_CACHE["checked"] < 300:
        return dict(_DSH_VERSION_CACHE)
    candidates: list[Path] = []
    exe = Path(sys.executable)
    for directory in (
        exe.parent,
        exe.resolve().parent,
        exe.parent / "Scripts",
        exe.resolve().parent / "Scripts",
        Path(sys.base_prefix) / "Scripts",
        Path(sys.base_prefix) / "bin",
    ):
        for name in ("dsh", "dsh.exe"):  # pip 在 Windows 生成 dsh.exe（Scripts/）
            candidates.append(directory / name)
    dsh = next((candidate for candidate in candidates if candidate.is_file()), None)
    if dsh is None:
        found = shutil.which("dsh") or shutil.which("dsh.exe")
        dsh = Path(found) if found else None
    version = ""
    if dsh is not None:
        try:
            proc = subprocess.run(
                [str(dsh), "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3.0,
                env=os.environ.copy(),
            )
            version = (proc.stdout or proc.stderr or "").strip().splitlines()[0][:120]
        except Exception:  # noqa: BLE001 - diagnostic only
            version = ""
    _DSH_VERSION_CACHE.update({"value": version, "checked": now, "path": str(dsh) if dsh else ""})
    return dict(_DSH_VERSION_CACHE)


def _health(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# 构建运行健康/版本/存储摘要（system）。Build runtime health/version/storage summary."""
    home_mod = ctx.module.load_module("h2agent/admin/home")
    home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
    store = ctx.module.load_module("h2agent/admin/store")
    try:
        # bridge 导入时加载 deepseek_harness；能加载说明 SDK 可导入（仅用 .venv 解释器时）。
        ctx.module.load_module("h2agent/admin/bridge")
        sdk_importable = True
    except Exception:  # noqa: BLE001 - diagnostic only
        sdk_importable = False
    h2 = home.h2(ctx)
    project = home.project_dir(ctx)
    marker = _read_json_file(home.profile_marker_path(ctx, user))
    users: list[dict[str, Any]] = []
    users_dir = h2 / "users"
    if users_dir.is_dir():
        for child in sorted(users_dir.iterdir(), key=lambda item: item.name):
            if not child.is_dir():
                continue
            # 历史遗留/异常初始化可能在 users/ 下产生 home、profiles 伪目录；健康摘要不把它们当用户。
            if child.name in {"home", "profiles"}:
                continue
            m = _read_json_file(child / "h2agent" / "profile.json")
            users.append(
                {
                    "user": child.name,
                    "installed": bool(m),
                    "sdk": str(m.get("sdk") or ""),
                    "guard": bool(m.get("guard")),
                    "guard_version": str(m.get("guard_version") or ""),
                    "ops": bool(m.get("ops")),
                    "auto_review": bool(m.get("auto_review")),
                }
            )
    skills_dir = project / "dsh" / "skills"
    skills = (
        sorted(item.name for item in skills_dir.iterdir() if item.is_dir())
        if skills_dir.is_dir()
        else []
    )
    bridge_stats: dict[str, Any] = {}
    try:
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        bridge_stats = bridge.stats()
    except Exception as exc:  # noqa: BLE001 - health best effort
        bridge_stats = {"error": type(exc).__name__}
    scheduler: dict[str, Any] = {}
    try:
        automation = ctx.module.load(
            "h2agent/admin/automation", class_name="AutomationService", singleton=True
        )
        scheduler = automation.scheduler_status(ctx)
    except Exception as exc:  # noqa: BLE001 - health best effort
        scheduler = {"error": type(exc).__name__}
    counts: dict[str, int] = {}
    for table in (
        "sessions",
        "session_events",
        "approvals",
        "questions",
        "uploads",
        "automations",
        "automation_runs",
        "audit",
    ):
        try:
            row = store.query_one(ctx, f"SELECT COUNT(*) AS n FROM {table}", ()) or {}
            counts[table] = int(row.get("n") or 0)
        except Exception:  # noqa: BLE001 - old DB/missing table
            counts[table] = -1
    db_path = store.db_path(ctx)
    try:
        db_bytes = db_path.stat().st_size
    except OSError:
        db_bytes = 0
    storage: dict[str, Any] = {}
    for name in ("sessions", "uploads", "automations", "plugins", "bin"):
        storage[name] = _dir_bytes(h2 / name)
    dsh_info = _dsh_info()
    browser_cli = shutil.which("browser-control")
    return {
        "generated_at": time.time(),
        "runtime": {
            "pid": os.getpid(),
            "uptime_seconds": round(time.time() - _STARTED_AT, 1),
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "executable": sys.executable,
            "prefix": sys.prefix,
            "user": user,
            "role": role,
        },
        "sdk": {
            "version": str(getattr(home_mod, "SDK_VERSION", "")),
            "profile_version": int(getattr(home_mod, "PROFILE_VERSION", 0) or 0),
            "guard_version": str(getattr(home_mod, "GUARD_VERSION", "")),
            "expected_dsh": "0.3.0-rc.2",
            "mcp_insert": bool((project / "dsh" / "mcp" / "h2code_dev.py").is_file()),
            "importable": sdk_importable,
        },
        "dsh": {"path": dsh_info.get("path", ""), "version": dsh_info.get("value", "")},
        "guard": {
            # 0.11.0 起守卫随内置 zip 解压到 .h2/plugins（兼容旧仓库源码布局）。
            "plugin": (
                (h2 / "plugins" / "h2agent-guard" / "cordis.patch.yml").is_file()
                or (project / "dsh" / "plugins" / "h2agent-guard" / "cordis.patch.yml").is_file()
            ),
            "version": str(getattr(home_mod, "GUARD_VERSION", "")),
            "rm_shim": (h2 / "bin" / "rm").is_file(),
        },
        "profile": {"current": marker, "users": users},
        "skills": skills,
        "tools": {
            "browser_control": {
                "cli": browser_cli or "",
                "skill": (skills_dir / "browser-control" / "SKILL.md").is_file(),
            },
            "h2code_dev": {
                "server": (project / "dsh" / "mcp" / "h2code_dev.py").is_file(),
                "skill": (skills_dir / "h2code-dev" / "SKILL.md").is_file(),
            },
        },
        "scheduler": {
            "running": bool(scheduler.get("running")),
            "pid": scheduler.get("pid"),
            "tick_seconds": scheduler.get("tick_seconds"),
            "active_count": scheduler.get("active_count"),
            "max_concurrency": scheduler.get("max_concurrency"),
            "last_tick_at": scheduler.get("last_tick_at"),
        },
        "bridge": bridge_stats,
        "db": {"path": str(db_path), "bytes": db_bytes, "counts": counts},
        "storage": storage,
    }


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/system。Handle /api/system."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        if role != "system":
            return http_util.fail(http_util.H2_FORBIDDEN, "仅 system 可访问维护接口", 403)
        sessions = ctx.module.load(
            "h2agent/admin/sessions", class_name="SessionService", singleton=True
        )
        store = ctx.module.load_module("h2agent/admin/store")
        if request.method in {"GET", "HEAD"}:
            what = str((request.query or {}).get("what") or "orphans")
            if what == "orphans":
                return http_util.ok(sessions.orphan_scan(ctx, user, role))
            if what == "health":
                return http_util.ok({"health": _health(ctx, user, role)})
            if what == "audit":
                rows = store.query(ctx, "SELECT * FROM audit ORDER BY id DESC LIMIT 120", ())
                for row in rows:
                    try:
                        row["detail"] = json.loads(row["detail"] or "{}")
                    except ValueError:
                        row["detail"] = {}
                return http_util.ok({"audit": rows})
            raise ValueError("unknown what")
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        if str(body.get("action") or "") == "orphan_cleanup":
            return http_util.ok(sessions.orphan_cleanup(ctx, user, role, body))
        raise ValueError("unknown action")
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="system")
