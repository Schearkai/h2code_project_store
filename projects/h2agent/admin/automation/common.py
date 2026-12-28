"""
# h2agent 自动化共享上下文与辅助 / h2agent automation shared context and helpers

提供经 ctx.module 获取 store/home/workspaces/sessions/cron 的访问器，以及时间格式化、原子写、JSON/进程/
环境变量/owner 角色等辅助函数，供 service、scheduler、runner 与 report 共用。
ctx.module accessors for store/home/workspaces/sessions/cron plus time formatting, atomic writes,
JSON/process/env/owner-role helpers shared by the service, scheduler, runner and reports.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _store(ctx: Any) -> Any:
    """# 经 ctx.module 取 store 模块（热加载）。Load the store module via ctx.module."""
    return ctx.module.load_module("h2agent/admin/store")


def _home(ctx: Any) -> Any:
    """# 取 Home 单例。Load the Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _workspaces(ctx: Any) -> Any:
    """# 取 WorkspaceService 单例。Load the WorkspaceService singleton."""
    return ctx.module.load(
        "h2agent/admin/workspaces", class_name="WorkspaceService", singleton=True
    )


def _sessions(ctx: Any) -> Any:
    """# 取会话模块（读取模式/权限/推理常量）。Load the sessions module for constants."""
    return ctx.module.load_module("h2agent/admin/sessions")


def _cron(ctx: Any) -> Any:
    """# 取 cron 模块。Load the cron module."""
    return ctx.module.load_module("h2agent/admin/cron")


def _h2(ctx: Any) -> Path:
    """# .h2 绝对路径。Absolute .h2 path."""
    return Path(ctx.paths.project_dir).resolve() / ".h2"


def _now() -> float:
    """# 当前 Unix 时间戳。Current Unix timestamp."""
    return time.time()


def _cap(text: Any, limit: int = 1200) -> str:
    """# 截断文本。Truncate text."""
    value = str(text or "")
    return value if len(value) <= limit else value[:limit] + "…"


def _one_line(text: Any, limit: int = 240) -> str:
    """# 压缩为单行并截断。Collapse to one line and truncate."""
    return " ".join(str(text or "").split())[:limit]


def _int(value: Any) -> int:
    """# 安全转 int（失败为 0）。Safe int conversion."""
    try:
        return int(value or 0)
    except TypeError, ValueError:
        return 0


def _safe_id(value: Any) -> str:
    """# 清洗 id 作为目录名（只保留安全字符）。Sanitize an id for directory names."""
    cleaned = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in str(value or ""))
    cleaned = cleaned.strip(".")
    return cleaned[:80] or "unknown"


def _atomic_write(path: Path, text: str) -> None:
    """# 原子写文本文件。Atomically write a text file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex[:8])
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _fmt_epoch(ts: float, tz_name: str = "") -> str:
    """# 格式化时间戳（按指定时区或 UTC）。Format an epoch timestamp for display."""
    if not ts:
        return "—"
    try:
        if tz_name:
            try:
                zone: Any = ZoneInfo(str(tz_name))
            except ZoneInfoNotFoundError, ValueError:
                zone = UTC
            stamp = datetime.fromtimestamp(float(ts), tz=zone).strftime("%Y-%m-%d %H:%M:%S")
            return f"{stamp} {tz_name}"
        return datetime.fromtimestamp(float(ts), tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    except OverflowError, OSError, ValueError:
        return str(ts)


def _fmt_duration(seconds: float) -> str:
    """# 格式化耗时（秒/分）。Format a duration in seconds/minutes."""
    try:
        value = max(0.0, float(seconds))
    except TypeError, ValueError:
        value = 0.0
    if value < 60:
        return f"{value:.1f} 秒"
    return f"{int(value // 60)} 分 {int(value % 60)} 秒"


def _fmt_seconds(seconds: float) -> str:
    """# 精简格式化秒数（整数不带小数，小数最多两位）。Format seconds compactly."""
    try:
        value = max(0.0, float(seconds))
    except TypeError, ValueError:
        value = 0.0
    if abs(value - round(value)) < 1e-6:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _extension_request_path(ctx: Any, run_id: str) -> Path:
    """# agent 加时申请文件绝对路径（.h2/automations/extensions/<run_id>.json）。
    Absolute path of the agent self-service extension request file."""
    return _h2(ctx) / "automations" / "extensions" / f"{_safe_id(run_id)}.json"


def _timeout_error_text(run_ctx: dict[str, Any], base_timeout: float = 0.0) -> str:
    """# 构造超时取消说明（含基础超时、已加时、总上限与活跃工作）。Build timeout cancellation text."""
    base = float(run_ctx.get("timeout_seconds") or base_timeout or 0.0)
    extended = max(0.0, float(run_ctx.get("extended_seconds") or 0.0))
    cap = max(0.0, float(run_ctx.get("max_extend_seconds") or 0.0))
    reason = str(run_ctx.get("timeout_reason") or "")
    work = run_ctx.get("timeout_work") if isinstance(run_ctx.get("timeout_work"), dict) else {}
    details = [str(item) for item in (work.get("details") or []) if str(item)]
    active_text = "、".join(details) or "运行中"
    if reason == "max_extend_reached":
        if extended > 0:
            return (
                f"运行超时（基础 {_fmt_seconds(base)} 秒 + 已加时 {_fmt_seconds(extended)} 秒"
                f" = {_fmt_seconds(base + extended)} 秒；总加时已达上限 {_fmt_seconds(cap)} 秒，"
                f"仍有活跃工作（{active_text}）），已取消"
            )
        return (
            f"运行超时（{_fmt_seconds(base)} 秒；总加时已达上限 {_fmt_seconds(cap)} 秒，"
            f"仍有活跃工作（{active_text}）），已取消"
        )
    if reason == "auto_extend_disabled":
        if extended > 0:
            return (
                f"运行超时（基础 {_fmt_seconds(base)} 秒 + 已加时 {_fmt_seconds(extended)} 秒"
                f" = {_fmt_seconds(base + extended)} 秒；自动加时已关闭，"
                f"仍有活跃工作（{active_text}）），已取消"
            )
        return (
            f"运行超时（{_fmt_seconds(base)} 秒；自动加时已关闭，"
            f"仍有活跃工作（{active_text}）），已取消"
        )
    if extended > 0:
        tail = "；到点已无活跃工作" if reason == "no_active_work" else ""
        return (
            f"运行超时（基础 {_fmt_seconds(base)} 秒 + 已加时 {_fmt_seconds(extended)} 秒"
            f" = {_fmt_seconds(base + extended)} 秒{tail}），已取消"
        )
    return f"运行超时（{_fmt_seconds(base)} 秒），已取消"


def _read_json(path: Path, default: Any) -> Any:
    """# 读 JSON（失败返回默认）。Read JSON or return a default."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return default
    return data if isinstance(data, type(default)) else default


def _pid_alive(pid: int) -> bool:
    """# 判断进程是否存活（Windows 保守视为存活）。Whether a pid appears alive."""
    if pid <= 0:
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


def _env_float(name: str, default: float) -> float:
    """# 读取数值型环境变量（非法回退默认）。Read a float env var with a default."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _env_nonneg_float(name: str, default: float) -> float:
    """# 读取非负数值型环境变量（缺失/非法/非有限回退默认；允许 0）。Read a non-negative float env var."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if not math.isfinite(value) or value < 0:
        return default
    return value


def _owner_role(ctx: Any, user: str) -> str:
    """# 查询 owner 的 sys 角色（失败回退 user）。Look up an owner's sys role."""
    try:
        auth = ctx.module.load_module("sys/admin/auth")
        profile = auth.get_user(ctx, user) or {}
        role = str(profile.get("role") or "user")
        return role if role in {"system", "admin", "developer", "user"} else "user"
    except Exception:  # noqa: BLE001 - role lookup is best-effort
        return "user"
