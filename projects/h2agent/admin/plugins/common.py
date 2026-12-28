"""
# h2agent 插件公共基础设施 / h2agent plugin shared infrastructure

插件包共享的包模块延迟查找、Home/JSON/工作区访问、审计与泳道刷新等基础函数。
Shared lazy package lookup, Home/JSON/workspace access and audit/lane helpers.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

_PACKAGE: Any = sys.modules.get(__package__) if __package__ else None


def _pkg() -> Any:
    """# 取当前插件包模块（供共享调用与单测 monkeypatch 查找）。Plugin package module."""
    if _PACKAGE is not None:
        return _PACKAGE
    return sys.modules[__package__]


def _home(ctx: Any) -> Any:
    """# Home 单例。Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _read_json(path: Path) -> dict[str, Any]:
    """# 读取可选 JSON 对象。Read optional JSON object."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - optional metadata
        return {}
    return data if isinstance(data, dict) else {}


def _ws_env(ctx: Any) -> Any:
    """# 载入工作区环境模块。Load workspace_env module."""
    try:
        return ctx.module.load_module("h2agent/admin/workspace_env")
    except Exception:  # noqa: BLE001 - optional in unit tests
        return None


def _workspace(ctx: Any, user: str) -> Path:
    """# 用户工作区根（配置/资产/git/.tmp 所在）。User workspace root."""
    return _pkg()._home(ctx).workspace_root(ctx, user)


def _store_now(ctx: Any) -> str:
    """# 取 store.now，失败回退 epoch 秒。Store timestamp with fallback."""
    try:
        return str(ctx.module.load_module("h2agent/admin/store").now())
    except Exception:  # noqa: BLE001 - fallback
        return str(int(time.time()))


def _spec_name(spec: str) -> str:
    """# 从 npm/link/file spec 提取插件名。Extract plugin name from spec."""
    raw = str(spec or "").strip()
    if raw.startswith(("link:", "file:")):
        path_text = raw.split(":", 1)[1].rstrip("/")
        return Path(path_text).name
    if raw.startswith("@"):
        parts = raw.split("@")
        if len(parts) >= 3:
            return "@" + parts[1]
        return raw
    return raw.split("@")[0] if raw else ""


def _audit(ctx: Any, user: str, role: str, action: str, target: str, **extra: Any) -> None:
    """# 插件/工具操作审计（best-effort）。Audit plugin actions."""
    try:
        store = ctx.module.load_module("h2agent/admin/store")
        store.audit(ctx, user, role, action, target, **extra)
    except Exception:  # noqa: BLE001 - best-effort audit
        pass


def _reload_user(ctx: Any, user: str, role: str) -> int:
    """# 开关后关闭该用户泳道，确保新配置生效。Close user lanes after toggles."""
    try:
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        return int(bridge.close_user_lanes(ctx, user))
    except Exception:  # noqa: BLE001 - best-effort
        return 0
