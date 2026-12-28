"""
# h2agent 插件共享清单与资产 / h2agent shared plugin manifests and assets

system 共享插件/MCP 清单（bootstrap/shared）与每用户工作区资产开关的读写。
Read/write shared plugin/MCP manifests under bootstrap/shared and per-user workspace assets.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .common import _pkg


def _shared_dir(ctx: Any) -> Path:
    """# 仓库内共享资产目录（bootstrap/shared）。Repo shared asset directory."""
    return _pkg()._home(ctx).project_dir(ctx) / "bootstrap" / "shared"


def _runtime_shared_plugins_path(ctx: Any) -> Path:
    """# 运行期共享插件清单（.h2/shared/plugins.json；.h2 删除即清空，回到默认清单）。Runtime manifest."""
    home = _pkg()._home(ctx)
    try:
        base = Path(home.h2(ctx))
    except Exception:  # noqa: BLE001 - test/fake home fallback
        base = Path(home.project_dir(ctx)) / ".h2"
    return base / "shared" / "plugins.json"


def _load_shared_plugins(ctx: Any) -> list[dict[str, str]]:
    """# 读共享插件清单：仓库默认（bootstrap/shared）+ 运行期安装（.h2）。Load shared plugins."""
    out: dict[str, dict[str, str]] = {}
    for path in (
        _pkg()._shared_dir(ctx) / "plugins.json",
        _runtime_shared_plugins_path(ctx),
    ):
        data = _pkg()._read_json(path)
        raw = data.get("plugins") if isinstance(data, dict) else None
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            spec = str(item.get("spec") or name).strip()
            if name and spec:
                out[name] = {"name": name, "spec": spec}
    return [out[key] for key in sorted(out)]


def _save_shared_plugins(ctx: Any, items: list[dict[str, str]]) -> None:
    """# 写运行期共享插件清单（.h2/shared；不修改仓库 bootstrap 默认清单）。Save runtime shared plugins."""
    path = _runtime_shared_plugins_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "plugins": items}
    temp = path.with_name("." + path.name + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    temp.replace(path)


def _shared_plugin_add(ctx: Any, name: str, spec: str) -> None:
    """# 登记/更新共享插件。Register a shared plugin."""
    name = str(name or "").strip()
    spec = str(spec or name).strip()
    if not name or not spec:
        return
    items = _pkg()._load_shared_plugins(ctx)
    items = [item for item in items if item.get("name") != name]
    items.append({"name": name, "spec": spec})
    items.sort(key=lambda item: item["name"])
    _pkg()._save_shared_plugins(ctx, items)


def _shared_plugin_remove(ctx: Any, name: str) -> None:
    """# 从共享清单移除插件。Remove a shared plugin."""
    items = [item for item in _pkg()._load_shared_plugins(ctx) if item.get("name") != name]
    _pkg()._save_shared_plugins(ctx, items)


def _load_shared_mcp(ctx: Any) -> list[dict[str, Any]]:
    """# 读 system 共享 MCP 定义。Load shared MCP servers."""
    data = _pkg()._read_json(_pkg()._shared_dir(ctx) / "mcp.json")
    raw = data.get("servers")
    return [dict(item) for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _save_shared_mcp(ctx: Any, servers: list[dict[str, Any]]) -> None:
    """# 写 system 共享 MCP 定义（仓库内）。Save shared MCP servers."""
    path = _pkg()._shared_dir(ctx) / "mcp.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + path.name + ".tmp")
    temp.write_text(
        json.dumps({"version": 1, "servers": servers}, ensure_ascii=False, indent=2) + chr(10),
        encoding="utf-8",
    )
    temp.replace(path)


def _assets(ctx: Any, user: str, role: str) -> dict[str, list[str]]:
    """# 读用户资产开关（workspace/.h2agent，旧 settings 兜底）。Read per-user asset toggles."""
    home = _pkg()._home(ctx)
    ws_env = _pkg()._ws_env(ctx)
    if ws_env is not None:
        try:
            data = ws_env.read_assets(_pkg()._workspace(ctx, user))
            if any(
                data.get(key)
                for key in ("skills_disabled", "tools_disabled", "plugins_disabled", "mcp_disabled")
            ):
                return data
            settings = home.user_settings(ctx, user)
            for key in ("skills_disabled", "tools_disabled", "plugins_disabled", "mcp_disabled"):
                if settings.get(key):
                    data[key] = [str(x) for x in settings.get(key) or []]
            if settings.get("mcp_enabled") is False and "h2codedev" not in data["mcp_disabled"]:
                data["mcp_disabled"].append("h2codedev")
            return data
        except Exception:  # noqa: BLE001 - fallback
            pass
    settings = home.user_settings(ctx, user)
    out = {
        key: [str(x) for x in (settings.get(key) or [])]
        for key in ("skills_disabled", "tools_disabled", "plugins_disabled", "mcp_disabled")
    }
    if settings.get("mcp_enabled") is False and "h2codedev" not in out["mcp_disabled"]:
        out["mcp_disabled"].append("h2codedev")
    return out


def _set_assets(ctx: Any, user: str, role: str, **patch: Any) -> dict[str, list[str]]:
    """# 写用户资产开关（workspace + legacy settings 同步，供旧 API 读取）。Update toggles."""
    home = _pkg()._home(ctx)
    assets = _pkg()._assets(ctx, user, role)
    for key, value in patch.items():
        if key in assets and isinstance(value, list):
            assets[key] = [str(x) for x in value]
    ws_env = _pkg()._ws_env(ctx)
    if ws_env is not None:
        try:
            ws_env.write_assets(_pkg()._workspace(ctx, user), assets)
        except Exception:  # noqa: BLE001 - best effort
            pass
    home.save_user_settings(
        ctx,
        user,
        {
            "skills_disabled": assets["skills_disabled"],
            "tools_disabled": assets["tools_disabled"],
            "plugins_disabled": assets["plugins_disabled"],
            "mcp_disabled": assets["mcp_disabled"],
            "mcp_enabled": "h2codedev" not in assets["mcp_disabled"],
        },
    )
    return assets
