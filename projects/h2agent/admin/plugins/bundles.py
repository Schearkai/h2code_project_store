"""
# h2agent 插件包资源视图与每用户配置 / plugin bundle resources and per-user config

把 profile 插件、h2agent 原生插件与内置 zip 统一成“包”视图；从包清单读取资源
(tools / mcp / skills / models / apis)、配置字段、依赖与许可证，并按当前用户
的启停与资源开关返回状态。也提供运行时注入 helper（MCP、Skill、env）。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from .common import _pkg
from .constants import SYSTEM_DEFAULT_PROFILE_PLUGINS

_RESOURCE_KEYS = ("tools", "mcp", "skills", "models", "apis")
_SKILL_MARKER = ".h2agent-plugin-skill"
_PLACEHOLDER_RE = re.compile(
    r"\{(python|dsh|plugin_dir|repo_root|project_dir|user_home|workspace|runtime_dir"
    r"|config:([A-Za-z0-9_.-]+))\}"
)
_RESERVED_ENV = {
    "PATH",
    "HOME",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "DSH_HOME",
    "NODE_OPTIONS",
    "PYTHONPATH",
    "PYTHONHOME",
    "LD_PRELOAD",
    "DYLD_INSERT_LIBRARIES",
}
_EMPTY_RESOURCES: dict[str, list[dict[str, Any]]] = {key: [] for key in _RESOURCE_KEYS}


def _home(ctx: Any) -> Any:
    return _pkg()._home(ctx)


def _packages(ctx: Any) -> Any:
    return ctx.module.load_module("h2agent/admin/plugin_packages")


def _features(ctx: Any, user: str) -> dict[str, Any]:
    try:
        return _pkg()._ws_env(ctx).read_features(_home(ctx).workspace_root(ctx, user))
    except Exception:  # noqa: BLE001 - optional workspace
        return {"plugins": {}}


def _assets(ctx: Any, user: str, role: str) -> dict[str, Any]:
    try:
        return _pkg()._assets(ctx, user, role)
    except Exception:  # noqa: BLE001 - optional workspace
        return {}


def _is_native(item: dict[str, Any]) -> bool:
    if str(item.get("format") or "") == "h2agent":
        return True
    return "h2agent" in (item.get("formats") or [])


def _package_root(ctx: Any, home: Any, user: str, item: dict[str, Any]) -> Path:
    """# 取包目录（native zip 或 profile node_modules）。Resolve package directory."""
    name = str(item.get("name") or "")
    if _is_native(item):
        return home.plugins_dir(ctx) / name
    # .h2/plugins 中的包是规范来源（上传/内置 zip 的清单与资源声明所在处）；
    # profile 中的 node_modules 只是 DSH 运行时的副本，可能尚未同步到最新版本。
    alt = home.plugins_dir(ctx) / name
    if (alt / "package.json").is_file():
        return alt
    prof = home.user_home(ctx, user) / "profiles" / "sdk-preset"
    return prof / "node_modules" / name


def _meta(ctx: Any, root: Path, item: dict[str, Any]) -> dict[str, Any]:
    try:
        pkg = _pkg()._read_json(Path(root) / "package.json")
        if pkg:
            return _packages(ctx).package_meta(pkg)
    except Exception:  # noqa: BLE001 - optional metadata
        pass
    resources = (
        item.get("resources") if isinstance(item.get("resources"), dict) else _EMPTY_RESOURCES
    )
    return {
        "resources": resources,
        "config_fields": list(item.get("config_fields") or []),
        "roles": list(item.get("roles") or []),
        "dependencies": list(item.get("dependencies") or []),
    }


def _default_enabled(item: dict[str, Any]) -> bool:
    if item.get("core"):
        return True
    if "default_enabled" in item:
        return bool(item.get("default_enabled"))
    if str(item.get("name") or "") in SYSTEM_DEFAULT_PROFILE_PLUGINS:
        return True
    return False


def _license_files(ctx: Any, root: Path) -> list[str]:
    try:
        return _packages(ctx)._license_files(Path(root))
    except Exception:  # noqa: BLE001 - optional
        try:
            return sorted(
                p.name
                for p in root.iterdir()
                if p.is_file() and p.name.lower().startswith("license")
            )
        except OSError:
            return []


def _config_path(ctx: Any, user: str) -> Path:
    return _home(ctx).user_home(ctx, user) / "h2agent" / "plugin-config.json"


def read_plugin_config(ctx: Any, user: str) -> dict[str, Any]:
    """# 读取用户插件配置。Read per-user plugin config."""
    data = _pkg()._read_json(_config_path(ctx, user))
    plugins = data.get("plugins") if isinstance(data.get("plugins"), dict) else {}
    return {
        "version": 1,
        "plugins": {str(k): (v if isinstance(v, dict) else {}) for k, v in plugins.items()},
    }


def write_plugin_config(ctx: Any, user: str, data: dict[str, Any]) -> None:
    """# 原子写用户插件配置（0600，含 secret）。Write per-user plugin config securely."""
    path = _config_path(ctx, user)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = {
        "version": 1,
        "plugins": {
            str(k): dict(v) for k, v in (data.get("plugins") or {}).items() if isinstance(v, dict)
        },
    }
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex[:8] + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def drop_plugin_disabled_resources(
    ctx: Any, name: str, targets: list[tuple[str, str]]
) -> None:
    """# 插件卸载时清除其声明的工具/MCP/Skill 禁用记录。Remove resource flags."""
    home = _home(ctx)
    packages = _packages(ctx)
    ids: dict[str, set[str]] = {"tools": set(), "mcp": set(), "skills": set()}
    candidates: list[Path] = []
    try:
        candidates.append(home.plugins_dir(ctx) / name / "package.json")
    except Exception:  # noqa: BLE001 - fake/stand-in home
        pass
    for uname, _role in targets:
        node_modules = home.user_home(ctx, uname) / "profiles" / "sdk-preset" / "node_modules"
        candidates.append(node_modules / name / "package.json")
    for path in candidates:
        pkg = _pkg()._read_json(path)
        if not pkg:
            continue
        try:
            meta = packages.package_meta(pkg)
        except Exception:  # noqa: BLE001 - optional metadata
            continue
        resources = meta.get("resources") if isinstance(meta.get("resources"), dict) else {}
        for kind in ids:
            for row in resources.get(kind) or []:
                if not isinstance(row, dict):
                    continue
                rid = str(row.get("server_name") if kind == "mcp" else row.get("name") or "")
                if rid:
                    ids[kind].add(rid)
        if any(ids.values()):
            break
    if not any(ids.values()):
        return
    mapping = {"tools": "tools_disabled", "mcp": "mcp_disabled", "skills": "skills_disabled"}
    for uname, role in targets:
        try:
            assets = _pkg()._assets(ctx, uname, role)
            patch: dict[str, Any] = {}
            for kind, key in mapping.items():
                current = [str(x) for x in (assets.get(key) or [])]
                kept = [x for x in current if x not in ids[kind]]
                if len(kept) != len(current):
                    patch[key] = sorted(set(kept))
            if not patch:
                continue
            _pkg()._set_assets(ctx, uname, role, **patch)
            try:
                home.write_guard_config(ctx, uname, role)
            except Exception:  # noqa: BLE001 - best-effort guard refresh
                pass
        except Exception:  # noqa: BLE001 - best effort per user
            continue


def drop_plugin_config(ctx: Any, user: str, name: str) -> None:
    """# 删除某用户该插件的配置项（插件卸载时清理）。Drop per-user plugin config."""
    data = read_plugin_config(ctx, user)
    if str(name) in data["plugins"]:
        data["plugins"].pop(str(name), None)
        write_plugin_config(ctx, user, data)


def _config_view(fields: list[dict[str, Any]], values: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for field in fields:
        row = dict(field)
        key = str(row.get("key") or "")
        kind = str(row.get("type") or "text")
        row["configured"] = key in values and values.get(key) not in (None, "")
        if kind == "secret":
            row.pop("default", None)
            row["value"] = ""
        else:
            row["value"] = values.get(key, row.get("default"))
        out.append(row)
    return out


def enrich_items(
    ctx: Any, user: str, role: str, items: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """# 给 profile_plugins 补包内资源与每用户状态。Enrich plugin items with resources/config."""
    home = _home(ctx)
    assets = _assets(ctx, user, role)
    disabled = {
        "tools": set(assets.get("tools_disabled") or []),
        "mcp": set(assets.get("mcp_disabled") or []),
        "skills": set(assets.get("skills_disabled") or []),
    }
    stored = read_plugin_config(ctx, user).get("plugins") or {}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        name = str(item.get("name") or "")
        if not name or name in seen:
            continue
        root = _package_root(ctx, home, user, item)
        meta = _meta(ctx, root, item)
        roles = [str(x) for x in (meta.get("roles") or item.get("roles") or []) if str(x)]
        if roles and role not in roles:
            continue
        resources = meta.get("resources") if isinstance(meta.get("resources"), dict) else {}
        normalized: dict[str, list[dict[str, Any]]] = {}
        plugin_on = bool(item.get("enabled"))
        for kind in _RESOURCE_KEYS:
            rows = resources.get(kind) if isinstance(resources.get(kind), list) else []
            out_rows: list[dict[str, Any]] = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                view = dict(row)
                if kind == "tools":
                    rid = str(view.get("name") or "")
                    view["enabled"] = bool(plugin_on and rid not in disabled["tools"])
                    view["toggleable"] = True
                elif kind == "mcp":
                    rid = str(view.get("server_name") or view.get("name") or "")
                    view["enabled"] = bool(plugin_on and rid not in disabled["mcp"])
                    view["toggleable"] = True
                elif kind == "skills":
                    rid = str(view.get("name") or "")
                    view["enabled"] = bool(plugin_on and rid not in disabled["skills"])
                    view["toggleable"] = True
                else:
                    view["enabled"] = None
                    view["toggleable"] = False
                out_rows.append(view)
            normalized[kind] = out_rows
        config_fields = (
            meta.get("config_fields") if isinstance(meta.get("config_fields"), list) else []
        )
        values = stored.get(name) if isinstance(stored.get(name), dict) else {}
        row = dict(item)
        row["version"] = str(meta.get("version") or item.get("version") or "")
        row["license"] = str(meta.get("license") or item.get("license") or "")
        row["resources"] = normalized
        row["config_fields"] = _config_view(config_fields, values)
        row["dependencies"] = meta.get("dependencies") or item.get("dependencies") or []
        row["python"] = meta.get("python") if isinstance(meta.get("python"), dict) else {}
        row["env"] = meta.get("env") if isinstance(meta.get("env"), dict) else {}
        row["license_files"] = _license_files(ctx, root) if root.is_dir() else []
        row["roles"] = roles
        row["default_enabled"] = _default_enabled(item)
        row["has_resources"] = any(normalized.get(key) for key in _RESOURCE_KEYS)
        out.append(row)
        seen.add(name)
    return out


def bundles_for_user(ctx: Any, user: str, role: str) -> list[dict[str, Any]]:
    home = _home(ctx)
    items = _pkg()._profile_plugins(ctx, home, user, role)
    return enrich_items(ctx, user, role, items)


def get_bundle(ctx: Any, user: str, role: str, name: str) -> dict[str, Any] | None:
    wanted = str(name or "").strip()
    for item in bundles_for_user(ctx, user, role):
        if str(item.get("name") or "") == wanted:
            return item
    return None


def _expand(
    value: Any,
    ctx: Any,
    home: Any,
    user: str,
    root: Path,
    config: dict[str, Any],
    plugin_id: str = "",
) -> str:
    text = str(value)

    def repl(match: re.Match[str]) -> str:
        token = match.group(1)
        if token == "python":
            return sys.executable
        if token == "dsh":
            finder = getattr(home, "_dsh_bin", None)
            if not callable(finder):
                loader = getattr(getattr(ctx, "module", None), "load_module", None)
                module = loader("h2agent/admin/home") if callable(loader) else None
                finder = getattr(module, "_dsh_bin", None)
            if not callable(finder):
                raise RuntimeError("无法解析 DSH runtime 路径")
            return str(finder())
        if token == "plugin_dir":
            return str(root)
        if token == "repo_root":
            return str(home.repo_root(ctx))
        if token == "project_dir":
            return str(home.project_dir(ctx))
        if token == "user_home":
            return str(home.user_home(ctx, user))
        if token == "workspace":
            return str(home.workspace_root(ctx, user))
        if token == "runtime_dir":
            ident = str(plugin_id or Path(root).name)
            digest = hashlib.sha256((str(user) + chr(0) + ident).encode("utf-8")).hexdigest()[:12]
            return str(Path(tempfile.gettempdir()) / ("h2a-" + digest))
        if token.startswith("config:"):
            return str(config.get(token.split(":", 1)[1]) or "")
        return match.group(0)
    return _PLACEHOLDER_RE.sub(repl, text)


def plugin_mcp_servers(ctx: Any, user: str, role: str) -> list[dict[str, Any]]:
    """# 已启用插件声明的 MCP 资源（供 bridge 注入）。Enabled plugin MCP resources."""
    home = _home(ctx)
    stored = read_plugin_config(ctx, user).get("plugins") or {}
    out: list[dict[str, Any]] = []
    for item in bundles_for_user(ctx, user, role):
        if not item.get("enabled"):
            continue
        name = str(item.get("name") or "")
        root = _package_root(ctx, home, user, item)
        config = stored.get(name) if isinstance(stored.get(name), dict) else {}
        for row in (item.get("resources") or {}).get("mcp") or []:
            if not row.get("enabled"):
                continue
            sname = str(row.get("server_name") or row.get("name") or "").strip()
            if not sname:
                continue
            transport = str(row.get("transport") or "stdio")
            entry: dict[str, Any] = {"server_name": sname, "transport": transport, "enabled": True}
            if transport == "stdio":
                entry["command"] = _expand(
                    row.get("command") or "", ctx, home, user, root, config, name
                )
                entry["args"] = [
                    _expand(arg, ctx, home, user, root, config, name)
                    for arg in (row.get("args") or [])
                ]
                row_env = row.get("env") if isinstance(row.get("env"), dict) else {}
                env = {}
                for key, value in row_env.items():
                    key_text = str(key or "").strip()
                    if key_text:
                        env[key_text] = _expand(value, ctx, home, user, root, config, name)
                if env:
                    entry["env"] = env
            else:
                entry["url"] = _expand(
                    row.get("url") or "", ctx, home, user, root, config, name
                )
            for field in ("startup_timeout_ms", "tool_call_timeout_ms"):
                value = row.get(field)
                if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                    entry[field] = value
            tool_loading = str(row.get("tool_loading") or "")
            if tool_loading in {"eager", "on-demand"}:
                entry["tool_loading"] = tool_loading
            out.append(entry)
    return out


def plugin_skill_sources(ctx: Any, user: str, role: str) -> list[dict[str, Any]]:
    """# 已启用插件声明的 Skill 目录。Enabled plugin skill sources."""
    home = _home(ctx)
    out: list[dict[str, Any]] = []
    for item in bundles_for_user(ctx, user, role):
        if not item.get("enabled"):
            continue
        name = str(item.get("name") or "")
        root = _package_root(ctx, home, user, item)
        for row in (item.get("resources") or {}).get("skills") or []:
            if not row.get("enabled"):
                continue
            skill = str(row.get("name") or "")
            rel = str(row.get("path") or "")
            if not skill or not rel:
                continue
            source = (root / rel).resolve()
            if not source.is_dir() or not (source / "SKILL.md").is_file():
                continue
            out.append(
                {
                    "name": skill,
                    "path": source,
                    "plugin": name,
                    "label": str(row.get("label") or skill),
                    "description": str(row.get("description") or ""),
                }
            )
    return out


def sync_plugin_skills(ctx: Any, user: str, role: str, skills_dir: Path | None = None) -> None:
    """# 把已启用插件的 skill 同步到用户 skills 目录；只管理带 marker 的副本。Sync plugin skills."""
    home = _home(ctx)
    target_root = (
        Path(skills_dir) if skills_dir is not None else home.user_home(ctx, user) / "skills"
    )
    target_root.mkdir(parents=True, exist_ok=True)
    sources = plugin_skill_sources(ctx, user, role)
    wanted = {str(s["name"]): s for s in sources}
    for child in list(target_root.iterdir()):
        if not child.is_dir() or not (child / _SKILL_MARKER).is_file():
            continue
        if child.name not in wanted:
            shutil.rmtree(child, ignore_errors=True)
    for name, source in wanted.items():
        if not name or name.startswith(".") or "/" in name or chr(92) in name:
            continue
        target = target_root / name
        tmp = target_root / (".h2a-skill-" + uuid.uuid4().hex[:10])
        try:
            shutil.copytree(source["path"], tmp, dirs_exist_ok=False)
            (tmp / _SKILL_MARKER).write_text(str(source["plugin"]), encoding="utf-8")
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
            tmp.replace(target)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def plugin_config_env(ctx: Any, user: str, role: str) -> dict[str, str]:
    """# 启用插件的配置环境与本地 Python CLI PATH（供 DSH/MCP 读取）。Plugin runtime env."""
    home = _home(ctx)
    stored = read_plugin_config(ctx, user).get("plugins") or {}
    items = bundles_for_user(ctx, user, role)
    env: dict[str, str] = {}
    for item in items:
        if not item.get("enabled"):
            continue
        name = str(item.get("name") or "")
        values = stored.get(name) if isinstance(stored.get(name), dict) else {}
        for field in item.get("config_fields") or []:
            env_name = str(field.get("env") or "").strip()
            key = str(field.get("key") or "")
            if not env_name or not key:
                continue
            if env_name in _RESERVED_ENV or env_name.startswith("H2AGENT_"):
                continue
            value = values.get(key)
            if value is None or value == "":
                continue
            if isinstance(value, bool):
                env[env_name] = "true" if value else "false"
            else:
                env[env_name] = str(value)
        manifest_env = item.get("env") if isinstance(item.get("env"), dict) else {}
        if manifest_env:
            root = _package_root(ctx, home, user, item)
            for env_key, raw in manifest_env.items():
                key_name = str(env_key or "").strip()
                if not key_name or key_name in _RESERVED_ENV or key_name.startswith("H2AGENT_"):
                    continue
                if key_name in env:
                    continue
                expanded = _expand(raw, ctx, home, user, root, values, name)
                if expanded:
                    env[key_name] = expanded
    bin_dirs: list[str] = []
    try:
        packages = _packages(ctx)
        h2_dir = home.h2(ctx)
        for item in items:
            if not item.get("enabled"):
                continue
            python = item.get("python") if isinstance(item.get("python"), dict) else {}
            if not python.get("requirements"):
                continue
            bin_dir = packages.plugin_python_bin_dir(h2_dir, str(item.get("name") or ""))
            if bin_dir is not None:
                bin_dirs.append(str(bin_dir))
    except Exception:  # noqa: BLE001 - tests / early bootstrap may not load packages
        bin_dirs = []
    if bin_dirs:
        current = env.get("PATH") or os.environ.get("PATH", "")
        env["PATH"] = os.pathsep.join(bin_dirs + ([current] if current else []))
    return env


def _convert_config_value(field: dict[str, Any], value: Any) -> Any:
    key = str(field.get("key") or "")
    kind = str(field.get("type") or "text")
    if kind == "boolean":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in {"1", "true", "yes", "on"}:
            return True
        if text in {"0", "false", "no", "off"}:
            return False
        raise ValueError("配置项需为布尔值: " + key)
    if kind == "number":
        text = str(value).strip()
        if not text:
            raise ValueError("配置项需为数字: " + key)
        try:
            return float(text) if "." in text else int(text)
        except ValueError as exc:
            raise ValueError("配置项需为数字: " + key) from exc
    if kind == "select":
        options = [
            str(x.get("value") if isinstance(x, dict) else x)
            for x in (field.get("options") or [])
        ]
        text = str(value).strip()
        if options and text not in options:
            raise ValueError("配置项值不在可选项内: " + key)
        return text
    return str(value).strip()


def save_plugin_config(
    ctx: Any, user: str, role: str, name: str, values: Any, clear: Any = None
) -> dict[str, Any]:
    """# 保存/清除当前用户的一个插件配置。Save per-user plugin config."""
    item = get_bundle(ctx, user, role, name)
    if item is None:
        raise ValueError("未找到插件: " + str(name))
    if not isinstance(values, dict):
        raise ValueError("values 必须是对象")
    fields = {str(f.get("key") or ""): f for f in (item.get("config_fields") or [])}
    if any(str(k) not in fields for k in values):
        raise ValueError("包含未声明的配置项")
    clear_keys = {str(k) for k in (clear or []) if str(k)} if isinstance(clear, list) else set()
    data = read_plugin_config(ctx, user)
    entry = dict((data.get("plugins") or {}).get(str(name)) or {})
    for key in clear_keys:
        entry.pop(key, None)
    for key, raw_value in values.items():
        if str(key) in clear_keys:
            continue
        field = fields.get(str(key))
        if not field:
            continue
        if field.get("type") == "secret":
            text = str(raw_value or "").strip()
            if text:
                entry[str(key)] = text
            elif str(key) in clear_keys:
                entry.pop(str(key), None)
        elif field.get("type") == "boolean":
            if raw_value in (None, ""):
                entry.pop(str(key), None)
            else:
                entry[str(key)] = _convert_config_value(field, raw_value)
        else:
            if raw_value is None:
                entry.pop(str(key), None)
            else:
                entry[str(key)] = _convert_config_value(field, raw_value)
    data["plugins"][str(name)] = entry
    write_plugin_config(ctx, user, data)
    return {"plugin": str(name), "saved": True}
