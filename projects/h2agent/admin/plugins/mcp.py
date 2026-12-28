"""
# h2agent MCP 管理与目录 / h2agent MCP management and catalog

内置 h2code-dev MCP 与共享/用户自定义 MCP 的定义、合并、启停、增删及 lane 注入视图。
Built-in h2code-dev MCP plus shared/user MCP definitions, entries, toggles, CRUD and lane view.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import time
from typing import Any

from .common import _pkg
from .constants import MCP_NAME_RE


def _load_user_mcp(ctx: Any, user: str, role: str) -> list[dict[str, Any]]:
    """# 读用户自定义 MCP（workspace 优先，旧 settings 兜底）。Load user custom MCP."""
    ws_env = _pkg()._ws_env(ctx)
    if ws_env is not None:
        try:
            items = ws_env.read_user_mcp(_pkg()._workspace(ctx, user))
            if items:
                return items
        except Exception:  # noqa: BLE001 - fallback
            pass
    settings = _pkg()._home(ctx).user_settings(ctx, user)
    return [dict(item) for item in (settings.get("mcp_servers") or []) if isinstance(item, dict)]


def _write_user_mcp(ctx: Any, user: str, servers: list[dict[str, Any]]) -> None:
    """# 写用户自定义 MCP 到 workspace/.h2agent/mcp.json（并同步旧 settings 视图）。Write user MCP."""
    ws_env = _pkg()._ws_env(ctx)
    if ws_env is not None:
        try:
            ws_env.write_user_mcp(_pkg()._workspace(ctx, user), servers)
        except Exception:  # noqa: BLE001 - best effort
            pass
    _pkg()._home(ctx).save_user_settings(ctx, user, {"mcp_servers": servers})


def _mcp_entries(ctx: Any, user: str, role: str) -> list[dict[str, Any]]:
    """# 合并 system 共享 MCP + 用户自定义 MCP（带启停状态与来源）。List shared + user MCP entries."""
    assets = _pkg()._assets(ctx, user, role)
    disabled = set(assets.get("mcp_disabled") or [])
    system_shared = _pkg()._load_shared_mcp(ctx)
    custom = _pkg()._load_user_mcp(ctx, user, role)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for srv, source in [(item, "system") for item in system_shared] + [
        (item, "workspace") for item in custom
    ]:
        name = str(srv.get("server_name") or "").strip()
        if not name or name == "h2codedev" or name in seen:
            continue
        seen.add(name)
        transport = str(srv.get("transport") or "stdio")
        args = srv.get("args") if isinstance(srv.get("args"), list) else []
        out.append(
            {
                "name": name,
                "transport": transport,
                "command": str(srv.get("command") or ""),
                "args": [str(item) for item in args][:40],
                "url": str(srv.get("url") or ""),
                "enabled": name not in disabled,
                "source": source,
                "toggleable": True,
                "removable": source == "workspace" or role == "system",
            }
        )
    return out


def mcp_servers_for_user(ctx: Any, user: str, role: str) -> list[dict[str, Any]]:
    """# 给 bridge 注入的启用 MCP 定义（共享/用户自定义 + 插件包资源）。Enabled MCP servers."""
    entries = _pkg()._mcp_entries(ctx, user, role)
    out: list[dict[str, Any]] = []
    for srv in entries:
        if not srv.get("enabled"):
            continue
        entry: dict[str, Any] = {
            "server_name": srv["name"],
            "transport": srv["transport"],
            "enabled": True,
        }
        if srv["transport"] == "stdio":
            entry["command"] = srv["command"]
            entry["args"] = list(srv["args"])
        else:
            entry["url"] = srv["url"]
        out.append(entry)
    try:
        for entry in _pkg().plugin_mcp_servers(ctx, user, role):
            name = str(entry.get("server_name") or "")
            if not name or any(str(item.get("server_name") or "") == name for item in out):
                continue
            out.append(entry)
    except Exception:  # noqa: BLE001 - plugin resource discovery is best-effort
        pass
    return out


def add_mcp(ctx: Any, user: str, role: str, payload: dict[str, Any]) -> dict[str, Any]:
    """# 添加 MCP：system 写仓库共享清单；其他角色写自己 workspace/.h2agent/mcp.json。Add MCP server."""
    name = str(payload.get("name") or "").strip()
    if name == "h2codedev" or not MCP_NAME_RE.match(name):
        raise ValueError("MCP 名称需匹配 [A-Za-z0-9_-]{1,32}，且不能占用 h2codedev")
    transport = str(payload.get("transport") or "stdio")
    if transport not in {"stdio", "streamable-http"}:
        raise ValueError("transport 仅支持 stdio 或 streamable-http")
    shared = _pkg()._load_shared_mcp(ctx)
    custom = _pkg()._load_user_mcp(ctx, user, role)
    if any(str(s.get("server_name") or "") == name for s in shared + custom):
        raise ValueError("MCP 服务器已存在: " + name)
    entry: dict[str, Any] = {
        "server_name": name,
        "transport": transport,
        "enabled": True,
        "created_at": int(time.time()),
    }
    if transport == "stdio":
        command = str(payload.get("command") or "").strip()
        if not command or len(command) > 400 or chr(10) in command:
            raise ValueError("stdio 需要非空 command（可执行文件/路径）")
        raw_args = payload.get("args") or []
        if isinstance(raw_args, str):
            raw_args = [line for line in raw_args.splitlines()]
        if not isinstance(raw_args, list) or len(raw_args) > 40:
            raise ValueError("args 需为字符串数组（≤40 项）")
        entry["command"] = command
        entry["args"] = [str(item)[:400] for item in raw_args]
    else:
        url = str(payload.get("url") or "").strip()
        if not (url.startswith("http://") or url.startswith("https://")) or len(url) > 800:
            raise ValueError("streamable-http 需要 http(s) URL")
        entry["url"] = url
    if role == "system":
        shared.append(entry)
        _pkg()._save_shared_mcp(ctx, shared)
    else:
        custom.append(entry)
        _pkg()._write_user_mcp(ctx, user, custom)
    return _pkg()._refresh(ctx, user, role, "mcp.add", name, transport=transport)


def remove_mcp(ctx: Any, user: str, role: str, name: str) -> dict[str, Any]:
    """# 移除 MCP：system 移除共享项；其他角色移除自己 workspace 的自定义项。Remove an MCP server."""
    name = str(name or "").strip()
    removed = False
    if role == "system":
        shared = _pkg()._load_shared_mcp(ctx)
        kept = [s for s in shared if str(s.get("server_name") or "") != name]
        removed = len(kept) != len(shared)
        if removed:
            _pkg()._save_shared_mcp(ctx, kept)
    custom = _pkg()._load_user_mcp(ctx, user, role)
    kept_custom = [s for s in custom if str(s.get("server_name") or "") != name]
    if len(kept_custom) != len(custom):
        removed = True
        _pkg()._write_user_mcp(ctx, user, kept_custom)
    if not removed:
        raise ValueError("未找到 MCP 服务器: " + name)
    disabled = set(_pkg()._assets(ctx, user, role).get("mcp_disabled") or [])
    if name in disabled:
        disabled.discard(name)
        _pkg()._set_assets(ctx, user, role, mcp_disabled=sorted(disabled))
    return _pkg()._refresh(ctx, user, role, "mcp.remove", name)


def toggle_mcp_custom(ctx: Any, user: str, role: str, name: str, enabled: bool) -> dict[str, Any]:
    """# 启停当前用户可见的共享/自定义 MCP 服务器（写 workspace mcp_disabled）。Toggle one MCP server."""
    name = str(name or "").strip()
    names = {entry["name"] for entry in _pkg()._mcp_entries(ctx, user, role)}
    if not name or name not in names:
        raise ValueError("未找到自定义 MCP 服务器: " + name)
    disabled = set(_pkg()._assets(ctx, user, role).get("mcp_disabled") or [])
    if enabled:
        disabled.discard(name)
    else:
        disabled.add(name)
    _pkg()._set_assets(ctx, user, role, mcp_disabled=sorted(disabled))
    return _pkg()._refresh(ctx, user, role, "mcp.toggle", name, enabled=bool(enabled))


def toggle_mcp(ctx: Any, user: str, role: str, enabled: bool) -> dict[str, Any]:
    """# 开关内置 h2code-dev MCP（仅 system；其他 MCP 用 toggle_mcp_custom）。Toggle built-in MCP."""
    if role != "system":
        raise PermissionError("h2code-dev MCP 仅 system 可开关；其他 MCP 请在自定义列表启停")
    disabled = set(_pkg()._assets(ctx, user, role).get("mcp_disabled") or [])
    if enabled:
        disabled.discard("h2codedev")
    else:
        disabled.add("h2codedev")
    _pkg()._set_assets(ctx, user, role, mcp_disabled=sorted(disabled))
    lanes = _pkg()._reload_user(ctx, user, role)
    try:
        store = ctx.module.load_module("h2agent/admin/store")
        store.audit(
            ctx, user, role, "plugin.mcp", "mcp-h2codedev", enabled=bool(enabled), lanes=lanes
        )
    except Exception:  # noqa: BLE001 - best-effort audit
        pass
    result = _pkg().catalog(ctx, user, role)
    result["lanes_closed"] = lanes
    return result
