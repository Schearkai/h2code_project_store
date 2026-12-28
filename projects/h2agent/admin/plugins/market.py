"""
# h2agent 本机 DSH 市场插件扫描 / h2agent host DSH market plugin scan

扫描宿主 DSH profiles 中的非内置插件并分类，生成本机市场导入规格，并处理 system 的市场插件导入/移除。
Scan host DSH profiles for non-core plugins, classify them, and import/remove market plugins.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .common import _pkg
from .constants import _AGENT_HINTS, _WEB_HINTS, MARKET_KNOWN


def _host_dsh_home() -> Path:
    """# 宿主 DSH 主目录（只读扫描市场插件）。Host DSH home (read-only scan)."""
    raw = os.environ.get("H2AGENT_DSH_HOST_HOME", "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".dsh"


def _market_kind(name: str, meta: dict[str, Any]) -> tuple[str, str, bool]:
    """# 分类市场插件：agent 可用 / web UI / 未知。Classify a market plugin."""
    if name in MARKET_KNOWN:
        kind, label, managed = MARKET_KNOWN[name]
        return kind, label, managed
    desc = str(meta.get("description") or "").lower()
    client = meta.get("dsh", {}).get("client") if isinstance(meta.get("dsh"), dict) else None
    web = any(hint in (name + " " + desc).lower() for hint in _WEB_HINTS)
    agent = any(hint in (name + " " + desc).lower() for hint in _AGENT_HINTS)
    if web and not agent:
        return "web", "Web UI 插件", False
    if agent:
        return "agent", "Agent 插件（社区/未知，需实测）", False
    if isinstance(client, dict) and client.get("platform") == "web":
        return "web", "Web UI 插件", False
    return "unknown", "未知类型（需实测）", False


def _market_plugins(ctx: Any, home: Any, user: str, role: str) -> dict[str, Any]:
    """# 扫描本机 DSH profiles 的 dsh-market 安装插件，并对照 h2agent 用户 profile。Scan host."""
    host = _pkg()._host_dsh_home()
    profiles_dir = host / "profiles"
    found: dict[str, dict[str, Any]] = {}
    if profiles_dir.is_dir():
        for profile in sorted(profiles_dir.iterdir()):
            pkg_path = profile / "package.json"
            if not pkg_path.is_file():
                continue
            data = _pkg()._read_json(pkg_path)
            dsh_cfg = data.get("dsh") if isinstance(data.get("dsh"), dict) else {}
            profile_cfg = dsh_cfg.get("profile") if isinstance(dsh_cfg.get("profile"), dict) else {}
            bundles = profile_cfg.get("bundles") or []
            deps = data.get("dependencies") or {}
            for name in bundles:
                if not isinstance(name, str) or name.startswith("@deepseek-ai/"):
                    continue
                if name in {"h2agent-guard"}:
                    continue
                pkg_dir = profile / "node_modules" / name
                if not pkg_dir.is_dir():
                    continue
                meta = _pkg()._read_json(pkg_dir / "package.json")
                engines = meta.get("engines") if isinstance(meta.get("engines"), dict) else {}
                compat_state, compat_label = "unknown", "未声明 engines.dsh（需实测）"
                try:
                    market_mod = ctx.module.load_module("h2agent/admin/market")
                    compat_state, compat_label = market_mod.compat(engines)
                except Exception:  # noqa: BLE001 - compat best effort
                    pass
                if name not in found:
                    kind, label, managed = _pkg()._market_kind(name, meta)
                    client = None
                    if isinstance(meta.get("dsh"), dict):
                        client = meta["dsh"].get("client")
                    peers = meta.get("peerDependencies") or {}
                    found[name] = {
                        "name": name,
                        "version": str(meta.get("version") or ""),
                        "description": str(meta.get("description") or "")[:280],
                        "kind": kind,
                        "kind_label": label,
                        "agent_capable": kind in {"agent", "unknown"},
                        "managed_by_h2agent": managed,
                        "client_platform": (
                            str((client or {}).get("platform") or "")
                            if isinstance(client, dict)
                            else ""
                        ),
                        "peer_dsh": str(peers.get("@deepseek-ai/dsh") or ""),
                        "engines_dsh": str(engines.get("dsh") or ""),
                        "compat": compat_state,
                        "compat_label": compat_label,
                        "path": str(pkg_dir),
                        "source_profiles": [],
                        "source_specs": {},
                    }
                entry = found[name]
                if profile.name not in entry["source_profiles"]:
                    entry["source_profiles"].append(profile.name)
                entry["source_specs"][profile.name] = str(deps.get(name) or "")

    prof_pkg = _pkg()._read_json(
        home.user_home(ctx, user) / "profiles" / "sdk-preset" / "package.json"
    )
    prof_dsh = prof_pkg.get("dsh") if isinstance(prof_pkg.get("dsh"), dict) else {}
    prof_cfg = prof_dsh.get("profile") if isinstance(prof_dsh.get("profile"), dict) else {}
    installed_bundles = set(str(item) for item in (prof_cfg.get("bundles") or []))
    items: list[dict[str, Any]] = []
    for name in sorted(found):
        entry = found[name]
        enabled = name in installed_bundles
        entry["enabled_in_h2agent"] = enabled
        reasons: list[str] = []
        if entry["managed_by_h2agent"]:
            reasons.append(
                "h2agent 已内置安装（guard / auto-review 由 profile 初始化管理）"
            )
        if not entry["agent_capable"]:
            reasons.append("Web UI 插件：不提供 Agent 工具，h2agent 不渲染 DSH Web 客户端")
        if entry.get("compat") == "incompatible":
            reasons.append("与当前 runtime 不兼容：" + str(entry.get("compat_label") or ""))
        if role != "system":
            reasons.append("仅 system 角色可导入/移除 DSH 市场插件")
        entry["blocked_reason"] = "；".join(reasons)
        entry["toggleable"] = bool(
            entry["agent_capable"]
            and entry.get("compat") != "incompatible"
            and not entry["managed_by_h2agent"]
            and role == "system"
        )
        if entry["kind"] == "web":
            compat = "Web UI 插件：在 h2agent 中不适用（不会渲染界面，也不提供 Agent 工具）。"
        elif entry["managed_by_h2agent"]:
            compat = "h2agent 内置管理器已安装（guard / auto-review）。"
        elif name == "dsh-volcengine-plugin":
            compat = (
                "Agent Provider 插件：提供 llm-volcengine（需 ARK_API_KEY）；可导入 sdk-preset。"
                "配置合成已在本地通过 --dump-config，真实会话需实测；运行时为 0.3.0-rc.2，宿主 DSH 为 0.2.x。"
            )
        else:
            compat = (
                "DSH 插件以 Cordis bundle 加载；h2agent runtime 为 0.3.0-rc.2，与宿主 DSH/插件 peer 依赖"
                "可能不同，导入后需实测。Web UI 部分不会渲染。"
            )
        entry["compat"] = compat
        items.append(entry)
    return {
        "dsh_home": str(host),
        "available": bool(items),
        "can_manage": role == "system",
        "runtime_version": "0.3.0-rc.2",
        "plugins": items,
    }


def _market_spec(entry: dict[str, Any], source_profile: str) -> str:
    """# 生成 dsh plugin add 的包规格（本地 link/file 或 name@version）。Build install spec."""
    host = _pkg()._host_dsh_home()
    raw = str((entry.get("source_specs") or {}).get(source_profile) or "")
    if raw.startswith("link:") or raw.startswith("file:"):
        prefix, target = raw.split(":", 1)
        path = Path(target)
        if not path.is_absolute():
            path = host / "profiles" / source_profile / path
        return prefix + ":" + str(path)
    version = str(entry.get("version") or "")
    return entry["name"] + ("@" + version if version else "")


def toggle_market(ctx: Any, user: str, role: str, name: str, enabled: bool) -> dict[str, Any]:
    """# system 导入/移除本机 DSH 市场插件到用户 sdk-preset。Import/remove market plugin."""
    if role != "system":
        raise PermissionError("仅 system 角色可管理 DSH 市场插件")
    home = _pkg()._home(ctx)
    market = ctx.module.load_module("h2agent/admin/market").state(ctx, user, role)
    entry = next((item for item in market["plugins"] if item["name"] == name), None)
    if entry is None:
        raise ValueError("未在本机 DSH profiles 中找到插件: " + str(name))
    if entry["managed_by_h2agent"]:
        raise ValueError("该插件由 h2agent profile 初始化管理，不能在此移除: " + name)
    if not entry["agent_capable"]:
        raise ValueError("Web UI 插件不适用于 h2agent，不能导入: " + name)
    if entry.get("compat") == "incompatible":
        raise ValueError("插件与当前 runtime 不兼容，不能导入: " + str(entry.get("compat_label") or ""))
    if enabled == bool(entry["enabled_in_h2agent"]):
        return _pkg().catalog(ctx, user, role)
    if enabled:
        source = (entry.get("source_profiles") or ["web"])[0]
        spec = _pkg()._market_spec(entry, source)
        _pkg()._run_dsh(ctx, user, role, ["add", spec], timeout=240)
        _pkg()._ensure_bundle(home.user_home(ctx, user), name, True)
        _pkg()._shared_plugin_add(ctx, name, spec)
        _pkg()._sync_all_users(ctx, user, role)
    else:
        _pkg()._run_dsh(ctx, user, role, ["remove", name], timeout=180)
        _pkg()._ensure_bundle(home.user_home(ctx, user), name, False)
        _pkg()._shared_plugin_remove(ctx, name)
        try:
            _pkg()._remove_plugin_files(ctx, name, keep_shared=True)
        except Exception:  # noqa: BLE001 - best-effort cleanup
            pass
        _pkg()._sync_all_users(ctx, user, role)
    lanes = _pkg()._reload_all_users(ctx, user, role)
    try:
        store = ctx.module.load_module("h2agent/admin/store")
        store.audit(ctx, user, role, "plugin.market", name, enabled=bool(enabled), lanes=lanes)
    except Exception:  # noqa: BLE001 - best-effort audit
        pass
    result = _pkg().catalog(ctx, user, role)
    result["lanes_closed"] = lanes
    return result
