"""
# h2agent 插件包仓库 / h2agent plugin package store

统一管理随项目发布的 zip 插件（project/h2agent/plugins/*.zip + index.json）与上传/解压到 .h2 的插件：
安全解压、版本/校验和记录、.h2 缺失时初始化、修改保留与内置升级、上传安装、卸载清理、
从 .h2 修改后的插件重新打包（更新项目 zip），以及 h2agent 原生插件（h2agent 格式）的启停、
UI 资产、server hooks（usage_extra）与资产读取。DSH 格式插件由 profile 装载，本模块只负责
包生命周期与文件清理；两者共用 package.json + Apache-2.0 LICENSE。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import types
import urllib.parse
import zipfile
from pathlib import Path, PurePath
from typing import Any

BUNDLED_DIR = "plugins"
INDEX_NAME = "index.json"
REGISTRY_NAME = "registry.json"
LICENSE_ID = "Apache-2.0"
# 插件 zip 不设大小上限（用户要求；仍校验 zip-slip/软链/清单/许可/入口；大插件如内置记忆模型）。
# MAX_ZIP_FILES 仅防病态归档（正常插件远小于此）。
MAX_ZIP_FILES = 20000
MAX_PATH_BYTES = 240
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
IGNORE_PARTS = {"__pycache__", ".git", "node_modules", ".DS_Store"}
IGNORE_SUFFIX = (".pyc", ".pyo")
NATIVE_HOOKS = {"usage"}
_SERVER_CACHE: dict[str, tuple[float, Any]] = {}
PYTHON_ENV_DIRNAME = "venvs"
PYTHON_ENV_MARKER = ".h2agent-python.json"
_PYTHON_ENV_LOCK = threading.Lock()


# ---------- paths / hashing ----------
def _is_within(root: Path | PurePath, target: Path | PurePath) -> bool:
    """# 目标是否位于 root 之下（跨平台；不能用 POSIX '/' 拼接判断，Windows 会假）。Is target under root."""
    try:
        target.relative_to(root)
    except ValueError:
        return False
    return True


def bundled_dir(project_dir: Path) -> Path:
    """# 仓库内置插件 zip 目录（project/h2agent/plugins）。Bundled plugin zip dir."""
    return Path(project_dir) / BUNDLED_DIR


def installed_dir(h2_dir: Path) -> Path:
    """# .h2 解压后的插件目录（.h2/plugins）。Installed plugin dir."""
    return Path(h2_dir) / "plugins"


def registry_path(h2_dir: Path) -> Path:
    """# 插件注册表路径。Plugin registry path."""
    return installed_dir(h2_dir) / REGISTRY_NAME


def read_json(path: Path, default: Any = None) -> Any:
    """# 读 JSON 文件；失败返回默认值。Read JSON safely."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return default
    return data


def write_json(path: Path, data: Any) -> None:
    """# 原子写 JSON。Atomic write JSON."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    tmp.replace(path)


def sha256_bytes(data: bytes) -> str:
    """# bytes SHA-256。SHA-256 of bytes."""
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    """# 文件 SHA-256。SHA-256 of file."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_sha256(root: Path) -> str:
    """# 目录内容指纹（忽略缓存/依赖目录）；用于判断 .h2 插件是否被修改。Tree fingerprint."""
    root = Path(root)
    h = hashlib.sha256()
    for item in sorted(root.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(root)
        if any(part in IGNORE_PARTS for part in rel.parts) or rel.name.endswith(IGNORE_SUFFIX):
            continue
        h.update(str(rel).replace("\\", "/").encode("utf-8"))
        h.update(b"\0")
        h.update(item.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


def version_tuple(value: str) -> tuple[int, int, int, int, str]:
    """# 轻量 SemVer 比较键（预发布低于正式版）。Loose semver sort key."""
    text = str(value or "0.0.0").strip().split("+", 1)[0]
    pre = ""
    if "-" in text:
        text, pre = text.split("-", 1)
    nums = []
    for part in text.split(".")[:3]:
        try:
            nums.append(int(re.sub(r"\D", "", part) or 0))
        except ValueError:
            nums.append(0)
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2], 0 if pre else 1, pre)


def is_newer(candidate: str, current: str) -> bool:
    """# candidate 版本是否高于 current。Whether candidate is newer."""
    return version_tuple(candidate) > version_tuple(current)


# ---------- manifest / metadata ----------
def read_package(root: Path) -> dict[str, Any]:
    """# 读插件 package.json。Read plugin package manifest."""
    data = read_json(Path(root) / "package.json", {})
    return data if isinstance(data, dict) else {}


_PLUGIN_ROLES = ("system", "admin", "developer", "user")
_RESOURCE_KINDS = ("tools", "mcp", "skills", "models", "apis")
_CONFIG_TYPES = ("text", "secret", "number", "boolean", "select")
_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
_ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_MCP_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9_.:/@-]{1,160}$")
_LICENSE_FILE_RE = re.compile(r"^(licen[cs]e|copying)([._-].*)?$", re.IGNORECASE)


def _text(value: Any, limit: int = 400) -> str:
    if value is None:
        return ""
    return str(value).strip()[:limit]


def _license_id(pkg: dict[str, Any]) -> str:
    value = pkg.get("license")
    if isinstance(value, dict):
        value = value.get("type") or value.get("name") or ""
    return _text(value, 80)


def _license_files(root: Path) -> list[str]:
    try:
        return sorted(
            p.name for p in Path(root).iterdir() if p.is_file() and _LICENSE_FILE_RE.match(p.name)
        )
    except OSError:
        return []


def _plugin_roles(pkg: dict[str, Any]) -> list[str]:
    h2a = pkg.get("h2agent") if isinstance(pkg.get("h2agent"), dict) else {}
    raw = h2a.get("roles")
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        role = str(item or "").strip()
        if role in _PLUGIN_ROLES and role not in out:
            out.append(role)
    return out


def _plugin_resources(pkg: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    h2a = pkg.get("h2agent") if isinstance(pkg.get("h2agent"), dict) else {}
    raw = h2a.get("resources") if isinstance(h2a.get("resources"), dict) else {}
    out: dict[str, list[dict[str, Any]]] = {kind: [] for kind in _RESOURCE_KINDS}
    for kind in _RESOURCE_KINDS:
        items = raw.get(kind)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            row = dict(item)
            if kind == "tools":
                name = _text(row.get("name") or row.get("id"), 160)
                if not name:
                    continue
                row["name"] = name
                row["id"] = _text(row.get("id") or name, 160)
            elif kind == "mcp":
                server = _text(row.get("server_name") or row.get("name"), 64)
                if not server:
                    continue
                row["server_name"] = server
                row["name"] = server
                args = row.get("args")
                row["args"] = [str(x) for x in args] if isinstance(args, list) else []
                env = row.get("env")
                row["env"] = (
                    {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}
                )
                row["transport"] = _text(row.get("transport") or "stdio", 32).lower()
            elif kind == "skills":
                name = _text(row.get("name"), 64)
                rel = _text(row.get("path"), 240)
                if not name or not rel:
                    continue
                row["name"] = name
                row["path"] = rel
            elif kind in {"models", "apis"}:
                rid = _text(row.get("id") or row.get("name"), 160)
                if not rid:
                    continue
                row["id"] = rid
            out[kind].append(row)
    return out


def _plugin_config_fields(pkg: dict[str, Any]) -> list[dict[str, Any]]:
    h2a = pkg.get("h2agent") if isinstance(pkg.get("h2agent"), dict) else {}
    raw = h2a.get("config")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        key = _text(item.get("key") or item.get("name"), 64)
        if not key or key in seen or not _KEY_RE.match(key):
            continue
        seen.add(key)
        kind = _text(item.get("type") or "text", 16).lower() or "text"
        if kind not in _CONFIG_TYPES:
            kind = "text"
        options: list[dict[str, str]] = []
        raw_options = item.get("options")
        if isinstance(raw_options, list):
            for option in raw_options:
                if isinstance(option, dict):
                    value = _text(option.get("value") or option.get("label"), 200)
                    label = _text(option.get("label") or option.get("value"), 200)
                else:
                    value = _text(option, 200)
                    label = value
                if value:
                    options.append({"value": value, "label": label or value})
        out.append(
            {
                "key": key,
                "label": _text(item.get("label") or key, 120) or key,
                "type": kind,
                "required": bool(item.get("required")),
                "default": item.get("default"),
                "options": options,
                "env": _text(item.get("env"), 128),
                "description": _text(item.get("description"), 400),
            }
        )
    return out


def _plugin_dependencies(pkg: dict[str, Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    h2a = pkg.get("h2agent") if isinstance(pkg.get("h2agent"), dict) else {}
    npm = pkg.get("dependencies")
    if isinstance(npm, dict):
        for name, spec in npm.items():
            name_text = _text(name, 160)
            if name_text:
                out.append(
                    {"name": name_text, "spec": _text(spec, 200), "license": "", "kind": "npm"}
                )
    extra = h2a.get("dependencies")
    if isinstance(extra, dict):
        iterable = [
            {"name": name, **(value if isinstance(value, dict) else {"version": value})}
            for name, value in extra.items()
        ]
    elif isinstance(extra, list):
        iterable = [item for item in extra if isinstance(item, dict)]
    else:
        iterable = []
    for item in iterable:
        name_text = _text(item.get("name"), 160)
        if not name_text:
            continue
        out.append(
            {
                "name": name_text,
                "spec": _text(item.get("version") or item.get("spec"), 200),
                "license": _text(item.get("license"), 80),
                "kind": "h2agent",
            }
        )
    return out


def _plugin_python(pkg: dict[str, Any]) -> dict[str, str]:
    """# 原生插件声明的本地 Python 依赖清单。Declared Python requirements file."""
    h2a = pkg.get("h2agent") if isinstance(pkg.get("h2agent"), dict) else {}
    raw = h2a.get("python")
    if not isinstance(raw, dict):
        return {}
    requirements = _text(raw.get("requirements"), 240)
    return {"requirements": requirements} if requirements else {}


def _plugin_env(pkg: dict[str, Any]) -> dict[str, str]:
    """# 插件清单声明的默认环境变量（占位符在运行时展开）。Manifest default env."""
    h2a = pkg.get("h2agent") if isinstance(pkg.get("h2agent"), dict) else {}
    raw = h2a.get("env")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in raw.items():
        name = _text(key, 128)
        if not name or not _ENV_RE.match(name) or not isinstance(value, str):
            continue
        out[name] = value
    return out


def _plugin_metadata_errors(pkg: dict[str, Any], root: Path) -> list[str]:
    errors: list[str] = []
    h2a = pkg.get("h2agent") if isinstance(pkg.get("h2agent"), dict) else {}
    roles = h2a.get("roles")
    if roles is not None:
        if isinstance(roles, str):
            roles = [roles]
        if not isinstance(roles, list):
            errors.append("h2agent.roles 必须是数组")
        else:
            for role in roles:
                if str(role or "").strip() not in _PLUGIN_ROLES:
                    errors.append("h2agent.roles 含未知角色: " + str(role)[:40])
    resources = h2a.get("resources")
    if resources is not None and not isinstance(resources, dict):
        errors.append("h2agent.resources 必须是对象")
        resources = {}
    if isinstance(resources, dict):
        for kind in resources:
            if kind not in _RESOURCE_KINDS:
                errors.append("h2agent.resources 含未知类型: " + str(kind)[:40])
        for kind in _RESOURCE_KINDS:
            items = resources.get(kind)
            if items is None:
                continue
            if not isinstance(items, list):
                errors.append("h2agent.resources." + kind + " 必须是数组")
                continue
            for item in items:
                if not isinstance(item, dict):
                    errors.append("h2agent.resources." + kind + " 项必须是对象")
                    continue
                if kind == "tools":
                    name = _text(item.get("name") or item.get("id"), 160)
                    if not name:
                        errors.append("resources.tools 项缺少 name")
                    elif not _TOOL_NAME_RE.match(name):
                        errors.append("resources.tools 名称非法: " + name[:80])
                elif kind == "mcp":
                    server = _text(item.get("server_name") or item.get("name"), 64)
                    if not server:
                        errors.append("resources.mcp 项缺少 server_name")
                    elif not _MCP_NAME_RE.match(server):
                        errors.append("resources.mcp server_name 非法: " + server[:80])
                    transport = _text(item.get("transport") or "stdio", 32).lower()
                    if transport not in {"stdio", "streamable-http"}:
                        errors.append("resources.mcp transport 需为 stdio 或 streamable-http")
                    if transport == "stdio" and not _text(item.get("command"), 400):
                        errors.append("resources.mcp stdio 项缺少 command")
                    if transport == "streamable-http" and not _text(item.get("url"), 400):
                        errors.append("resources.mcp streamable-http 项缺少 url")
                    args = item.get("args")
                    if args is not None and not isinstance(args, list):
                        errors.append("resources.mcp args 必须是数组")
                    env = item.get("env")
                    if env is not None and not isinstance(env, dict):
                        errors.append("resources.mcp env 必须是对象")
                    for field in ("startup_timeout_ms", "tool_call_timeout_ms"):
                        value = item.get(field)
                        if value is not None and (
                            isinstance(value, bool) or not isinstance(value, int) or value <= 0
                        ):
                            errors.append("resources.mcp." + field + " 必须是正整数")
                    tool_loading = item.get("tool_loading")
                    if tool_loading is not None and str(tool_loading) not in {
                        "eager",
                        "on-demand",
                    }:
                        errors.append("resources.mcp.tool_loading 需为 eager 或 on-demand")
                elif kind == "skills":
                    name = _text(item.get("name"), 64)
                    rel = _text(item.get("path"), 240)
                    if not name or not _SKILL_NAME_RE.match(name):
                        errors.append("resources.skills name 非法")
                    if not rel:
                        errors.append("resources.skills 项缺少 path")
                        continue
                    target = (root / rel).resolve()
                    if (
                        not _is_within(root.resolve(), target)
                        or not target.is_dir()
                        or not (target / "SKILL.md").is_file()
                    ):
                        errors.append("resources.skills 路径无效或缺少 SKILL.md: " + rel)
                elif kind in {"models", "apis"}:
                    rid = _text(item.get("id") or item.get("name"), 160)
                    if not rid:
                        errors.append("resources." + kind + " 项缺少 id")
    config = h2a.get("config")
    if config is not None:
        if not isinstance(config, list):
            errors.append("h2agent.config 必须是数组")
        else:
            seen: set[str] = set()
            for item in config:
                if not isinstance(item, dict):
                    errors.append("h2agent.config 项必须是对象")
                    continue
                key = _text(item.get("key") or item.get("name"), 64)
                if not key or not _KEY_RE.match(key):
                    errors.append("h2agent.config key 非法: " + key[:60])
                elif key in seen:
                    errors.append("h2agent.config key 重复: " + key)
                else:
                    seen.add(key)
                kind = _text(item.get("type") or "text", 16).lower() or "text"
                if kind not in _CONFIG_TYPES:
                    errors.append("h2agent.config type 不支持: " + kind[:30])
                if kind == "select" and not isinstance(item.get("options"), list):
                    errors.append("h2agent.config select 项需要 options 数组: " + key[:60])
                env = _text(item.get("env"), 128)
                if env and not _ENV_RE.match(env):
                    errors.append("h2agent.config env 非法: " + env[:80])
    python = h2a.get("python")
    if python is not None:
        if not isinstance(python, dict):
            errors.append("h2agent.python 必须是对象")
        else:
            rel = _text(python.get("requirements"), 240)
            if not rel:
                errors.append("h2agent.python 缺少 requirements 路径")
            else:
                target = (root / rel).resolve()
                if not _is_within(root.resolve(), target) or not target.is_file():
                    errors.append("h2agent.python.requirements 文件不存在或越界: " + rel)
    env = h2a.get("env")
    if env is not None:
        if not isinstance(env, dict):
            errors.append("h2agent.env 必须是对象")
        else:
            for env_key, env_value in env.items():
                env_name = str(env_key or "")
                if not _ENV_RE.match(env_name):
                    errors.append("h2agent.env 名称非法: " + env_name[:80])
                if not isinstance(env_value, str):
                    errors.append("h2agent.env 值必须是字符串: " + env_name[:80])
    dependencies = pkg.get("dependencies")
    if dependencies is not None and not isinstance(dependencies, dict):
        errors.append("package.json dependencies 必须是对象")
    extra = h2a.get("dependencies")
    if extra is not None and not isinstance(extra, (dict, list)):
        errors.append("h2agent.dependencies 必须是对象或数组")
    return errors


def package_meta(pkg: dict[str, Any], fallback_id: str = "") -> dict[str, Any]:
    """# 从 package.json 解析双格式元数据（h2agent / dsh / 双格式）。Parse plugin metadata."""
    h2a = pkg.get("h2agent") if isinstance(pkg.get("h2agent"), dict) else {}
    dsh = pkg.get("dsh") if isinstance(pkg.get("dsh"), dict) else {}
    native = h2a.get("format") == 1 or bool(h2a.get("entry"))
    formats: list[str] = []
    if native:
        formats.append("h2agent")
    if dsh:
        formats.append("dsh")
    name = str(pkg.get("name") or fallback_id or "").strip()
    entry = h2a.get("entry") if isinstance(h2a.get("entry"), dict) else {}
    ui = [str(x) for x in (entry.get("ui") or [])] if isinstance(entry.get("ui"), list) else []
    css = [str(x) for x in (entry.get("css") or [])] if isinstance(entry.get("css"), list) else []
    assets = (
        [str(x) for x in (h2a.get("assets") or [])] if isinstance(h2a.get("assets"), list) else []
    )
    hooks = [str(x) for x in (h2a.get("hooks") or [])] if isinstance(h2a.get("hooks"), list) else []
    feature_key = str(h2a.get("featureKey") or "")
    if not feature_key:
        feature_key = "whale" if name == "h2agent-whale" else ("plugin:" + name if native else "")
    return {
        "id": name,
        "name": name,
        "version": str(pkg.get("version") or ""),
        "license": _license_id(pkg),
        "description": str(pkg.get("description") or ""),
        "title": str(h2a.get("title") or name),
        "icon": str(h2a.get("icon") or "plugin"),
        "summary": str(h2a.get("summary") or pkg.get("description") or ""),
        "detail": str(h2a.get("detail") or ""),
        "formats": formats,
        "format": "h2agent" if native else ("dsh" if dsh else "unknown"),
        "core": bool(h2a.get("core")),
        "builtin": bool(h2a.get("builtin")),
        "default_enabled": bool(h2a.get("defaultEnabled")),
        "feature_key": feature_key,
        "ui": ui,
        "css": css,
        "server": str(entry.get("server") or ""),
        "assets": assets,
        "hooks": hooks,
        "resources": _plugin_resources(pkg),
        "config_fields": _plugin_config_fields(pkg),
        "roles": _plugin_roles(pkg),
        "dependencies": _plugin_dependencies(pkg),
        "python": _plugin_python(pkg),
        "env": _plugin_env(pkg),
    }


def validate_plugin_root(root: Path) -> dict[str, Any]:
    """# 校验解压后的插件目录（清单/许可/入口/路径）。Validate extracted plugin dir."""
    root = Path(root)
    errors: list[str] = []
    pkg = read_package(root)
    if not pkg:
        return {"ok": False, "errors": ["缺少有效 package.json"], "meta": {}}
    meta = package_meta(pkg)
    name = str(pkg.get("name") or "")
    if not NAME_RE.match(name):
        errors.append("package.json name 非法（需小写字母/数字/._-，2-64 字符）")
    version = str(pkg.get("version") or "")
    if not VERSION_RE.match(version):
        errors.append("package.json version 非法（需 SemVer，如 0.11.0）")
    if not _license_id(pkg):
        errors.append("package.json 缺少 license（SPDX）")
    if not _license_files(root):
        errors.append("缺少 LICENSE 文件")
    errors.extend(_plugin_metadata_errors(pkg, root))
    if not meta["formats"]:
        errors.append("无法识别插件格式：需 h2agent.format=1 或 dsh.bundle.patch")
    for rel in (
        meta["ui"] + meta["css"] + meta["assets"] + ([meta["server"]] if meta["server"] else [])
    ):
        target = (root / rel).resolve()
        if not _is_within(root.resolve(), target) or not target.is_file():
            errors.append("插件入口文件缺失或越界: " + rel)
    if meta["server"] and not meta["server"].endswith(".py"):
        errors.append("h2agent server 入口必须是 .py: " + meta["server"])
    for hook in meta["hooks"]:
        if hook not in NATIVE_HOOKS:
            errors.append("未知 h2agent hook: " + hook)
    if "dsh" in meta["formats"]:
        dsh = pkg.get("dsh") if isinstance(pkg.get("dsh"), dict) else {}
        bundle = dsh.get("bundle") if isinstance(dsh.get("bundle"), dict) else {}
        patch = str(bundle.get("patch") or "")
        if not patch or not (root / patch).is_file():
            errors.append("DSH 插件缺少 dsh.bundle.patch 对应文件: " + patch)
        main = str(pkg.get("main") or "")
        if main and not (root / main).is_file():
            errors.append("DSH 插件 main 入口不存在: " + main)
    return {"ok": not errors, "errors": errors, "meta": meta, "pkg": pkg}


# ---------- registry / index ----------
def read_registry(h2_dir: Path) -> dict[str, Any]:
    """# 读 .h2 插件注册表。Read plugin registry."""
    data = read_json(registry_path(h2_dir), {})
    plugins = data.get("plugins") if isinstance(data, dict) else {}
    if not isinstance(plugins, dict):
        plugins = {}
    return {"version": 1, "plugins": plugins}


def write_registry(h2_dir: Path, data: dict[str, Any]) -> None:
    """# 写 .h2 插件注册表。Write plugin registry."""
    write_json(registry_path(h2_dir), data)


def read_index(project_dir: Path) -> dict[str, Any]:
    """# 读内置插件索引（project/h2agent/plugins/index.json）。Read bundled index."""
    data = read_json(bundled_dir(project_dir) / INDEX_NAME, {})
    entries = data.get("plugins") if isinstance(data, dict) else []
    if not isinstance(entries, list):
        entries = []
    return {"version": 1, "license": LICENSE_ID, "plugins": entries}


def write_index(project_dir: Path, data: dict[str, Any]) -> None:
    """# 写内置插件索引。Write bundled index."""
    write_json(bundled_dir(project_dir) / INDEX_NAME, data)


def bundled_ids(project_dir: Path) -> set[str]:
    """# 所有内置插件 id。Bundled plugin ids."""
    return {str(x.get("id") or "") for x in read_index(project_dir)["plugins"]}


def entry_meta(entry: dict[str, Any]) -> dict[str, Any]:
    """# 把注册表/索引条目转成统一 meta。Normalize entry metadata."""
    return {
        "id": str(entry.get("id") or entry.get("name") or ""),
        "name": str(entry.get("name") or entry.get("id") or ""),
        "version": str(entry.get("version") or ""),
        "license": str(entry.get("license") or ""),
        "description": str(entry.get("description") or ""),
        "title": str(entry.get("title") or entry.get("id") or ""),
        "icon": str(entry.get("icon") or "plugin"),
        "summary": str(entry.get("summary") or entry.get("description") or ""),
        "detail": str(entry.get("detail") or ""),
        "formats": list(
            entry.get("formats") or ([entry.get("format")] if entry.get("format") else [])
        ),
        "format": str(entry.get("format") or "unknown"),
        "core": bool(entry.get("core")),
        "builtin": bool(entry.get("builtin", entry.get("source") == "bundled")),
        "default_enabled": bool(entry.get("default_enabled", entry.get("defaultEnabled"))),
        "feature_key": str(entry.get("feature_key") or ""),
        "ui": list(entry.get("ui") or []),
        "css": list(entry.get("css") or []),
        "server": str(entry.get("server") or ""),
        "assets": list(entry.get("assets") or []),
        "hooks": list(entry.get("hooks") or []),
        "resources": entry.get("resources") if isinstance(entry.get("resources"), dict) else {},
        "config_fields": list(entry.get("config_fields") or []),
        "roles": list(entry.get("roles") or []),
        "dependencies": list(entry.get("dependencies") or []),
        "python": entry.get("python") if isinstance(entry.get("python"), dict) else {},
        "env": entry.get("env") if isinstance(entry.get("env"), dict) else {},
        "source": str(entry.get("source") or ""),
        "file": str(entry.get("file") or ""),
        "tree_sha256": str(entry.get("tree_sha256") or ""),
    }


def list_installed(h2_dir: Path) -> list[dict[str, Any]]:
    """# 已解压安装的插件（注册表顺序）。Installed plugins from registry."""
    reg = read_registry(h2_dir)
    items = [entry_meta(v) for v in reg["plugins"].values() if isinstance(v, dict)]
    items.sort(key=lambda x: (0 if x["builtin"] else 1, x["id"]))
    return items


def get_installed(h2_dir: Path, plugin_id: str) -> dict[str, Any] | None:
    """# 取单个已安装插件条目。Get installed entry."""
    reg = read_registry(h2_dir)
    entry = reg["plugins"].get(str(plugin_id))
    return entry if isinstance(entry, dict) else None


# ---------- safe extraction ----------
def _safe_extract(zip_path: Path, staging: Path) -> Path:
    """# 安全解压 zip（防 zip-slip/软链/炸弹），返回唯一根目录。Safe zip extraction."""
    staging.mkdir(parents=True, exist_ok=True)
    total = 0
    count = 0
    with zipfile.ZipFile(zip_path) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_FILES:
            raise ValueError("插件 zip 文件数过多")
        for info in infos:
            name = info.filename.replace("\\", "/")
            if name.endswith("/"):
                continue
            if name.startswith("/") or ".." in Path(name).parts or ":" in name.split("/")[0]:
                raise ValueError("插件 zip 含非法路径: " + name[:80])
            mode = (info.external_attr >> 16) & 0o170000
            perms = (info.external_attr >> 16) & 0o777
            if mode == 0o120000:
                raise ValueError("插件 zip 不允许符号链接: " + name[:80])
            if len(name.encode("utf-8")) > MAX_PATH_BYTES:
                raise ValueError("插件 zip 路径过长")
            count += 1
            total += max(0, int(info.file_size))
            if count > MAX_ZIP_FILES:
                raise ValueError("插件 zip 文件数过多（>20000）")
            if any(part in IGNORE_PARTS for part in Path(name).parts):
                continue
            target = (staging / name).resolve()
            if not _is_within(staging.resolve(), target):
                raise ValueError("插件 zip 路径越界: " + name[:80])
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            if os.name != "nt" and perms & 0o111:
                target.chmod(perms)
    candidates = []
    if (staging / "package.json").is_file():
        candidates.append(staging)
    else:
        for child in staging.iterdir():
            if child.is_dir() and (child / "package.json").is_file():
                candidates.append(child)
    if len(candidates) != 1:
        raise ValueError("插件 zip 必须只有一个根目录（含 package.json）")
    root = candidates[0]
    if root != staging:
        extras = [p.name for p in staging.iterdir() if p != root]
        if extras:
            raise ValueError("插件 zip 根目录外存在多余文件: " + ", ".join(extras[:4]))
    return root


def _extract_bundled(project_dir: Path, h2_dir: Path, entry: dict[str, Any]) -> dict[str, Any]:
    """# 解压一个内置 zip 到 .h2/plugins/<id> 并写入注册表。Extract one bundled zip."""
    zpath = bundled_dir(project_dir) / str(entry.get("file") or "")
    if not zpath.is_file():
        raise ValueError("内置插件 zip 缺失: " + str(entry.get("file") or ""))
    expected = str(entry.get("sha256") or "")
    actual = file_sha256(zpath)
    if expected and actual != expected:
        raise ValueError("内置插件 zip 校验和不匹配: " + zpath.name)
    target = installed_dir(h2_dir) / str(entry.get("id"))
    tmp = installed_dir(h2_dir) / (
        ".extract-" + str(entry.get("id")) + "-" + str(int(time.time() * 1000))
    )
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        root = _safe_extract(zpath, tmp)
        checked = validate_plugin_root(root)
        if not checked["ok"]:
            raise ValueError("内置插件校验失败: " + "；".join(checked["errors"][:4]))
        meta = checked["meta"]
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(root), str(target))
        record = _record(entry, meta, source="bundled", file=zpath.name, zip_sha=actual)
        return record
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _record(
    entry: dict[str, Any],
    meta: dict[str, Any],
    *,
    source: str,
    file: str,
    zip_sha: str,
    uploaded_at: float = 0.0,
) -> dict[str, Any]:
    """# 组装注册表记录。Build registry record."""
    now = time.time()
    return {
        "id": str(entry.get("id") or meta.get("id") or ""),
        "name": str(entry.get("name") or meta.get("name") or entry.get("id") or ""),
        "version": str(entry.get("version") or meta.get("version") or ""),
        "license": str(entry.get("license") or meta.get("license") or ""),
        "description": str(entry.get("description") or meta.get("description") or ""),
        "title": str(entry.get("title") or meta.get("title") or entry.get("id") or ""),
        "icon": str(meta.get("icon") or entry.get("icon") or "plugin"),
        "summary": str(meta.get("summary") or entry.get("summary") or ""),
        "detail": str(entry.get("detail") or meta.get("detail") or ""),
        "format": str(meta.get("format") or entry.get("format") or "dsh"),
        "formats": list(meta.get("formats") or []),
        "core": bool(meta.get("core", entry.get("core"))),
        "builtin": source == "bundled",
        "default_enabled": (
            bool(meta.get("default_enabled", entry.get("defaultEnabled")))
            if source == "bundled"
            else False
        ),
        "feature_key": str(meta.get("feature_key") or ""),
        "ui": list(meta.get("ui") or []),
        "css": list(meta.get("css") or []),
        "server": str(meta.get("server") or ""),
        "assets": list(meta.get("assets") or []),
        "hooks": list(meta.get("hooks") or []),
        "resources": meta.get("resources") if isinstance(meta.get("resources"), dict) else {},
        "config_fields": list(meta.get("config_fields") or []),
        "roles": list(meta.get("roles") or []),
        "dependencies": list(meta.get("dependencies") or []),
        "python": meta.get("python") if isinstance(meta.get("python"), dict) else {},
        "env": meta.get("env") if isinstance(meta.get("env"), dict) else {},
        "source": source,
        "file": file,
        "zip_sha256": zip_sha,
        "tree_sha256": "",
        "installed_at": now,
        "updated_at": now,
        "uploaded_at": uploaded_at or None,
    }


def ensure_bundled(project_dir: Path, h2_dir: Path) -> dict[str, Any]:
    """# 初始化解压内置 zip：缺失安装、旧 .h2 备份迁移、未改动且内置更新才升级。Seed bundled plugins."""
    project_dir, h2_dir = Path(project_dir), Path(h2_dir)
    pdir = installed_dir(h2_dir)
    pdir.mkdir(parents=True, exist_ok=True)
    index = read_index(project_dir)
    reg = read_registry(h2_dir)
    known = {str(e.get("id") or "") for e in index["plugins"]}
    ts = time.strftime("%Y%m%d-%H%M%S")
    backup_root = h2_dir / "backups" / ("plugins-legacy-" + ts)
    summary: dict[str, Any] = {
        "installed": [],
        "upgraded": [],
        "kept": [],
        "backups": [],
        "updates": [],
    }
    # 旧 .h2/plugins 目录（无注册表记录）先备份，再按内置 zip 重建；不认识的目录保留。
    for child in sorted(pdir.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if child.name in reg["plugins"]:
            continue
        dst = backup_root / child.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copytree(
                child, dst, ignore=shutil.ignore_patterns("__pycache__", "node_modules", ".git")
            )
            summary["backups"].append(str(dst))
        except OSError:
            pass
        if child.name in known:
            shutil.rmtree(child, ignore_errors=True)
    for entry in index["plugins"]:
        pid = str(entry.get("id") or "")
        if not pid:
            continue
        target = pdir / pid
        prev = reg["plugins"].get(pid) if isinstance(reg["plugins"].get(pid), dict) else None
        bundled_v = str(entry.get("version") or "")
        try:
            if target.is_dir() and prev is None:
                record = _extract_bundled(project_dir, h2_dir, entry)
                record["tree_sha256"] = tree_sha256(target)
                reg["plugins"][pid] = record
                summary["installed"].append(pid)
                continue
            if not target.is_dir():
                record = _extract_bundled(project_dir, h2_dir, entry)
                record["tree_sha256"] = tree_sha256(target)
                reg["plugins"][pid] = record
                summary["installed"].append(pid)
                continue
            installed_v = str(prev.get("version") or "")
            modified = tree_sha256(target) != str(prev.get("tree_sha256") or "")
            if is_newer(bundled_v, installed_v) and not modified:
                record = _extract_bundled(project_dir, h2_dir, entry)
                record["tree_sha256"] = tree_sha256(target)
                record["installed_at"] = prev.get("installed_at") or record["installed_at"]
                reg["plugins"][pid] = record
                summary["upgraded"].append(pid)
            else:
                if is_newer(bundled_v, installed_v) and modified:
                    summary["updates"].append(
                        {
                            "id": pid,
                            "bundled": bundled_v,
                            "installed": installed_v,
                            "reason": "modified",
                        }
                    )
                summary["kept"].append(pid)
        except Exception as exc:  # noqa: BLE001 - keep remaining plugins working
            summary.setdefault("errors", []).append({"id": pid, "error": str(exc)[:200]})
    write_registry(h2_dir, reg)
    return summary


# ---------- upload / remove / repackage ----------
def install_upload(
    project_dir: Path, h2_dir: Path, data: bytes, filename: str = "upload.zip"
) -> dict[str, Any]:
    """# 安装上传 zip（仅 system 调用层校验）；校验包并解压到 .h2/plugins。Install uploaded zip."""
    project_dir, h2_dir = Path(project_dir), Path(h2_dir)
    if not data:
        raise ValueError("上传文件为空")
    if not data.startswith(b"PK"):
        raise ValueError("不是有效的 zip 文件")
    staging = h2_dir / "plugins" / (".upload-" + str(int(time.time() * 1000)))
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    try:
        blob = staging / "upload.zip"
        blob.write_bytes(data)
        root = _safe_extract(blob, staging / "x")
        checked = validate_plugin_root(root)
        if not checked["ok"]:
            raise ValueError("插件校验失败: " + "；".join(checked["errors"][:6]))
        meta = checked["meta"]
        pid = str(meta["id"])
        if pid in bundled_ids(project_dir):
            raise ValueError("不能覆盖内置插件 id: " + pid + "（内置插件请用重打包流程）")
        reg = read_registry(h2_dir)
        # 已从内置 index 迁出的旧 bundled 记录（如迁移到官方插件市场的插件）允许被上传/官方安装覆盖；
        # 仍在当前内置 index 中的 id 已在上方拒绝。Legacy bundled entries no longer in index may upgrade.
        target = installed_dir(h2_dir) / pid
        if target.exists():
            backup = (
                h2_dir
                / "backups"
                / ("plugins-upload-" + time.strftime("%Y%m%d-%H%M%S") + "-" + pid)
            )
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(
                target, backup, ignore=shutil.ignore_patterns("__pycache__", "node_modules", ".git")
            )
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        shutil.move(str(root), str(target))
        entry = {
            "id": pid,
            "name": meta["name"],
            "version": meta["version"],
            "license": meta["license"],
            "format": meta["format"],
            "formats": meta["formats"],
            "title": meta["title"],
            "description": meta["description"],
            "file": str(filename or "upload.zip"),
            "sha256": sha256_bytes(data),
        }
        record = _record(
            entry,
            meta,
            source="upload",
            file=str(filename or "upload.zip"),
            zip_sha=sha256_bytes(data),
            uploaded_at=time.time(),
        )
        record["tree_sha256"] = tree_sha256(target)
        reg["plugins"][pid] = record
        write_registry(h2_dir, reg)
        return {
            "id": pid,
            "name": meta["name"],
            "version": meta["version"],
            "format": meta["format"],
            "formats": meta["formats"],
            "license": meta["license"],
            "entry": record,
        }
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def remove_uploaded(h2_dir: Path, plugin_id: str) -> dict[str, Any]:
    """# 移除上传安装的插件文件与注册表（内置插件不允许）。Remove uploaded plugin."""
    h2_dir = Path(h2_dir)
    reg = read_registry(h2_dir)
    entry = reg["plugins"].get(str(plugin_id))
    if not isinstance(entry, dict):
        raise ValueError("未找到插件: " + str(plugin_id))
    if str(entry.get("source")) == "bundled":
        raise ValueError("内置插件不可卸载（可停用；如需重置请使用恢复内置）")
    target = installed_dir(h2_dir) / str(plugin_id)
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    reg["plugins"].pop(str(plugin_id), None)
    write_registry(h2_dir, reg)
    return {"id": str(plugin_id), "removed": [str(target)], "source": entry.get("source")}


def repackage_plugin(
    project_dir: Path,
    h2_dir: Path,
    plugin_id: str,
    *,
    assume_yes: bool = False,
    allow_dsh: bool = False,
) -> dict[str, Any]:
    """# 把 .h2 中修改后的插件重新打包回 project/h2agent/plugins（需更新 package.json 版本）。Repackage."""
    project_dir, h2_dir = Path(project_dir), Path(h2_dir)
    pid = str(plugin_id or "").strip()
    target = installed_dir(h2_dir) / pid
    checked = (
        validate_plugin_root(target)
        if target.is_dir()
        else {"ok": False, "errors": ["插件未安装: " + pid], "meta": {}}
    )
    if not checked["ok"]:
        raise ValueError("插件校验失败: " + "；".join(checked["errors"][:6]))
    meta = checked["meta"]
    if meta["format"] != "h2agent" and not allow_dsh:
        raise ValueError(
            "该重打包流程仅针对 h2agent 插件格式（DSH 格式请走 DSH 标准发布/上传流程）"
        )
    index = read_index(project_dir)
    current = next((e for e in index["plugins"] if str(e.get("id")) == pid), None)
    version = str(meta.get("version") or "")
    if current is not None and not is_newer(version, str(current.get("version") or "0.0.0")):
        raise ValueError(
            "请先更新 .h2/plugins/"
            + pid
            + "/package.json 的 version（当前 "
            + version
            + " 不高于内置 "
            + str(current.get("version"))
            + "）"
        )
    new_file = f"{pid}-{version}.zip"
    out = bundled_dir(project_dir) / new_file
    if not assume_yes:
        answer = input(
            "检测到 .h2/plugins/"
            + pid
            + " 版本 "
            + version
            + "；是否重新打包内置插件 zip（"
            + str(out)
            + "）？[y/N] "
        )
        if str(answer or "").strip().lower() not in {"y", "yes"}:
            raise ValueError("已取消重新打包")
    bundled_dir(project_dir).mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(target.rglob("*")):
            if not f.is_file():
                continue
            rel = f.relative_to(target)
            if any(part in IGNORE_PARTS for part in rel.parts) or rel.name.endswith(IGNORE_SUFFIX):
                continue
            arc = str(Path(pid) / rel).replace("\\", "/")
            zi = zipfile.ZipInfo(arc, date_time=(2026, 12, 21, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3
            zi.external_attr = (0o100000 | (f.stat().st_mode & 0o777)) << 16
            zf.writestr(zi, f.read_bytes())
    tmp.replace(out)
    sha = file_sha256(out)
    # 只保留同 id 最新 zip；更新 index.json 与注册表。
    for old in sorted(bundled_dir(project_dir).glob(pid + "-*.zip")):
        if old.name != new_file:
            old.unlink(missing_ok=True)
    entry = {
        "id": pid,
        "name": meta["name"],
        "version": version,
        "license": meta["license"],
        "format": meta["format"],
        "file": new_file,
        "sha256": sha,
        "core": meta["core"],
        "defaultEnabled": meta["default_enabled"],
        "title": meta["title"],
        "description": meta["description"],
    }
    if current is not None:
        index["plugins"] = [entry if str(e.get("id")) == pid else e for e in index["plugins"]]
    else:
        index["plugins"].append(entry)
    write_index(project_dir, index)
    reg = read_registry(h2_dir)
    if isinstance(reg["plugins"].get(pid), dict):
        reg["plugins"][pid]["file"] = new_file
        reg["plugins"][pid]["zip_sha256"] = sha
        reg["plugins"][pid]["version"] = version
        reg["plugins"][pid]["tree_sha256"] = tree_sha256(target)
        write_registry(h2_dir, reg)
    return {"id": pid, "version": version, "file": str(out), "sha256": sha, "index_updated": True}


# ---------- native runtime (h2agent format) ----------
def _home(ctx: Any) -> Any:
    """# 懒加载 Home 单例。Lazy Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _paths(ctx: Any) -> tuple[Path, Path]:
    """# 取 (project_dir, h2_dir)。Resolve project/h2 dirs."""
    home = _home(ctx)
    return home.project_dir(ctx), home.h2(ctx)


def python_env_dir(h2_dir: Path, plugin_id: str) -> Path:
    """# 插件私有 Python venv 目录（.h2/venvs/<plugin>）。Prepare plugin Python env."""
    return Path(h2_dir) / PYTHON_ENV_DIRNAME / str(plugin_id)


def python_env_bin(env_dir: Path) -> Path:
    """# venv 可执行文件目录（POSIX bin / Windows Scripts）。Venv executable directory."""
    return Path(env_dir) / ("Scripts" if os.name == "nt" else "bin")


def python_env_python(env_dir: Path) -> Path:
    """# venv 解释器路径。Venv interpreter path."""
    return python_env_bin(env_dir) / ("python.exe" if os.name == "nt" else "python")


def python_env_ready(env_dir: Path) -> bool:
    """# 插件 Python 环境是否已完整准备（标记+解释器）。Whether the env is ready."""
    return (
        (Path(env_dir) / PYTHON_ENV_MARKER).is_file()
        and python_env_python(env_dir).is_file()
    )


def plugin_python_bin_dir(h2_dir: Path, plugin_id: str) -> Path | None:
    """# 已准备插件的 venv bin 目录；未准备返回 None。Ready plugin venv bin directory."""
    env_dir = python_env_dir(h2_dir, plugin_id)
    return python_env_bin(env_dir) if python_env_ready(env_dir) else None


def _python_env_marker(env_dir: Path) -> dict[str, Any]:
    """# 读插件 Python 环境标记。Read plugin Python env marker."""
    data = read_json(Path(env_dir) / PYTHON_ENV_MARKER, {})
    return data if isinstance(data, dict) else {}


def _python_runtime_version() -> str:
    """# 当前 h2agent 解释器版本字符串。Current interpreter version string."""
    return ".".join(str(part) for part in sys.version_info[:3])


def _run_python_setup(command: list[str], timeout: int) -> None:
    """# 执行 venv/pip 安装；失败时附最后输出。Run venv/pip setup with output on failure."""
    env = os.environ.copy()
    env["PIP_NO_INPUT"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    try:
        proc = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("插件 Python 依赖安装失败: " + str(exc)[:500]) from exc
    if proc.returncode != 0:
        output = (proc.stdout or "").strip()
        raise RuntimeError("插件 Python 依赖安装失败: " + output[-1800:])


def ensure_python_env(
    h2_dir: Path,
    plugin_id: str,
    requirements_file: Path,
    plugin_version: str = "",
) -> dict[str, Any]:
    """# 准备插件私有 Python venv 并安装 requirements。Prepare plugin-local Python venv."""
    requirements_file = Path(requirements_file)
    if not requirements_file.is_file():
        raise FileNotFoundError("插件 Python 依赖清单不存在: " + str(requirements_file))
    env_dir = python_env_dir(h2_dir, plugin_id)
    env_python = python_env_python(env_dir)
    requirements_sha = file_sha256(requirements_file)
    py_version = _python_runtime_version()
    with _PYTHON_ENV_LOCK:
        marker = _python_env_marker(env_dir)
        if (
            env_python.is_file()
            and marker.get("requirements_sha256") == requirements_sha
            and marker.get("python_version") == py_version
        ):
            return {
                "installed": False,
                "ready": True,
                "env_dir": str(env_dir),
                "python": str(env_python),
                "requirements": str(requirements_file),
                "requirements_sha256": requirements_sha,
            }
        if env_dir.exists():
            shutil.rmtree(env_dir, ignore_errors=True)
        _run_python_setup([sys.executable, "-m", "venv", str(env_dir)], 300)
        if not env_python.is_file():
            raise RuntimeError("Python venv 创建失败: 未找到 " + str(env_python))
        _run_python_setup(
            [
                str(env_python),
                "-m",
                "pip",
                "install",
                "--no-input",
                "--disable-pip-version-check",
                "--no-cache-dir",
                "-r",
                str(requirements_file),
            ],
            1800,
        )
        marker = {
            "version": 1,
            "plugin": str(plugin_id),
            "plugin_version": str(plugin_version or ""),
            "requirements": str(requirements_file),
            "requirements_sha256": requirements_sha,
            "python_version": py_version,
            "python": str(env_python),
            "installed_at": time.time(),
        }
        write_json(env_dir / PYTHON_ENV_MARKER, marker)
        return {
            "installed": True,
            "ready": True,
            "env_dir": str(env_dir),
            "python": str(env_python),
            "requirements": str(requirements_file),
            "requirements_sha256": requirements_sha,
        }


def ensure_plugin_python(ctx: Any, plugin_id: str) -> dict[str, Any]:
    """# 准备已安装原生插件的本地 Python 依赖。Prepare installed plugin Python env."""
    _, h2_dir = _paths(ctx)
    root = installed_dir(h2_dir) / str(plugin_id)
    pkg = read_package(root)
    python = _plugin_python(pkg)
    if not python:
        return {}
    requirements = python["requirements"]
    target = (root / requirements).resolve()
    if not _is_within(root.resolve(), target) or not target.is_file():
        raise ValueError("插件 Python 依赖清单缺失或越界: " + requirements)
    return ensure_python_env(
        h2_dir,
        plugin_id,
        target,
        plugin_version=str(pkg.get("version") or ""),
    )


def remove_plugin_python_env(h2_dir: Path, plugin_id: str) -> list[str]:
    """# 删除插件私有 Python venv（卸载上传插件时）。Remove a plugin Python venv."""
    env_dir = python_env_dir(h2_dir, plugin_id)
    if not env_dir.exists():
        return []
    shutil.rmtree(env_dir, ignore_errors=True)
    return [str(env_dir)] if not env_dir.exists() else []


def _features(ctx: Any, user: str) -> dict[str, Any]:
    """# 读用户功能开关。Read user feature flags."""
    try:
        home = _home(ctx)
        return ctx.module.load_module("h2agent/admin/workspace_env").read_features(
            home.workspace_root(ctx, user)
        )
    except Exception:  # noqa: BLE001 - default off
        return {
            "version": 1,
            "memory": False,
            "skill_learning": False,
            "whale": False,
            "plugins": {},
        }


def enabled_by_features(meta: dict[str, Any], features: dict[str, Any]) -> bool:
    """# 按用户功能开关判断原生插件是否启用（默认关；core 常开）。Whether native plugin enabled."""
    if meta.get("core"):
        return True
    key = str(meta.get("feature_key") or "")
    if key in {"memory", "skill_learning", "whale"}:
        return bool(features.get(key))
    if key.startswith("plugin:"):
        key = key.split(":", 1)[1]
    plugins_map = features.get("plugins") if isinstance(features.get("plugins"), dict) else {}
    pid = str(meta.get("id") or key)
    if pid in plugins_map:
        return bool(plugins_map[pid])
    return bool(meta.get("default_enabled"))


def native_plugins(ctx: Any, user: str | None = None) -> list[dict[str, Any]]:
    """# 已安装的 h2agent 原生插件（含启停与来源）。Installed native plugins."""
    project_dir, h2_dir = _paths(ctx)
    features = _features(ctx, user) if user else {}
    out: list[dict[str, Any]] = []
    for meta in list_installed(h2_dir):
        if "h2agent" not in meta["formats"]:
            continue
        item = dict(meta)
        item["enabled"] = enabled_by_features(meta, features) if user else False
        item["toggleable"] = not meta["core"]
        item["removable"] = meta["source"] == "upload"
        out.append(item)
    return out


def native_assets_for_features(
    project_dir: Path, h2_dir: Path, features: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """# 返回已启用原生插件应注入的 CSS/JS URL（/api/plugin-assets）。Enabled native assets."""
    css_urls: list[str] = []
    js_urls: list[str] = []
    for meta in list_installed(h2_dir):
        if "h2agent" not in meta["formats"] or not enabled_by_features(meta, features):
            continue
        pid = meta["id"]
        base = "/api/plugin-assets?id=" + _quote(pid) + "&path="
        for rel in meta["css"]:
            css_urls.append(base + _quote(rel))
        for rel in meta["ui"]:
            js_urls.append(base + _quote(rel))
    return css_urls, js_urls


def _quote(value: str) -> str:
    """# URL 查询参数编码。Quote query value."""
    return urllib.parse.quote(str(value), safe="")


def asset_path(ctx: Any, plugin_id: str, rel: str) -> tuple[Path, str]:
    """# 解析已安装原生插件声明的资产（只允许 manifest 声明的文件）。Resolve allowed plugin asset."""
    project_dir, h2_dir = _paths(ctx)
    meta = get_installed(h2_dir, plugin_id)
    if meta is None:
        raise ValueError("插件未安装: " + str(plugin_id))
    meta = entry_meta(meta)
    allowed = set(meta["ui"] + meta["css"] + meta["assets"])
    rel_norm = str(rel or "").replace("\\", "/").lstrip("/")
    if rel_norm not in allowed:
        raise ValueError("资产未在插件清单中声明: " + rel_norm[:100])
    root = (installed_dir(h2_dir) / str(plugin_id)).resolve()
    target = (root / rel_norm).resolve()
    if not _is_within(root, target) or not target.is_file():
        raise ValueError("资产不存在: " + rel_norm[:100])
    return target, mime_for(target)


def mime_for(path: Path) -> str:
    """# 资产 MIME。MIME type for plugin asset."""
    suffix = Path(path).suffix.lower()
    known = {
        ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".svg": "image/svg+xml",
        ".json": "application/json; charset=utf-8",
        ".md": "text/markdown; charset=utf-8",
    }
    return known.get(suffix) or mimetypes.guess_type(str(path))[0] or "application/octet-stream"


def load_server(ctx: Any, plugin_id: str) -> Any:
    """# 加载原生插件 server 入口模块（按 mtime 缓存）。Load native plugin server module."""
    project_dir, h2_dir = _paths(ctx)
    meta = get_installed(h2_dir, plugin_id)
    if meta is None:
        raise ValueError("插件未安装: " + str(plugin_id))
    meta = entry_meta(meta)
    rel = meta["server"]
    if not rel:
        raise ValueError("插件未声明 server 入口: " + str(plugin_id))
    root = (installed_dir(h2_dir) / str(plugin_id)).resolve()
    target = (root / rel).resolve()
    if not _is_within(root, target) or not target.is_file():
        raise ValueError("插件 server 入口缺失")
    if not str(target).endswith(".py"):
        raise ValueError("插件 server 入口必须是 .py")
    mtime = target.stat().st_mtime
    key = str(target)
    cached = _SERVER_CACHE.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    mod_name = (
        "h2agent_plugin_" + re.sub(r"[^a-zA-Z0-9_]", "_", str(plugin_id)) + "_" + str(int(mtime))
    )
    module = types.ModuleType(mod_name)
    module.__file__ = str(target)
    # h2agent 原生插件的 server 入口是受控 hook（内置 zip 或 system 上传校验后才落盘）；
    # 以 compile+exec 载入可避免应用模块直接依赖 importlib（热加载与单测约束）。
    code = compile(target.read_text(encoding="utf-8"), str(target), "exec")
    exec(code, module.__dict__)  # noqa: S102 - trusted native plugin server hook
    sys.modules[mod_name] = module
    _SERVER_CACHE[key] = (mtime, module)
    return module


def usage_extras(
    ctx: Any, user: str, sessions: list[Any], session_events: list[Any]
) -> dict[str, Any]:
    """# 合并已启用原生插件的 usage hook 返回值（如 whale）。Merge enabled native plugin usage hooks."""
    _, h2_dir = _paths(ctx)
    features = _features(ctx, user)
    extras: dict[str, Any] = {}
    for meta in list_installed(h2_dir):
        if "h2agent" not in meta["formats"] or "usage" not in meta["hooks"]:
            continue
        if not enabled_by_features(meta, features):
            continue
        try:
            module = load_server(ctx, meta["id"])
            fn = getattr(module, "usage_extra", None)
            if not callable(fn):
                continue
            data = fn(ctx, user, sessions, session_events, now=time.time())
            if isinstance(data, dict):
                for key, value in data.items():
                    extras.setdefault(str(key), value)
        except Exception:  # noqa: BLE001 - plugin hook best-effort
            continue
    return extras


def main(argv: list[str] | None = None) -> int:
    """# CLI：列出 .h2/内置插件，或把 .h2 修改后的原生插件重新打包回项目 zip。Repackage CLI."""
    parser = argparse.ArgumentParser(description="重新打包 .h2 中修改后的 h2agent 格式插件")
    parser.add_argument("plugin_id", nargs="?", help="插件 id（如 h2agent-whale）")
    parser.add_argument("--yes", "-y", action="store_true", help="跳过交互确认")
    parser.add_argument("--allow-dsh", action="store_true", help="允许维护内置 DSH 插件")
    parser.add_argument("--list", action="store_true", help="列出已安装与内置 zip")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    project, h2 = root, root / ".h2"
    if args.list or not args.plugin_id:
        print("已在 .h2 安装：")  # noqa: T201
        for item in list_installed(h2):
            print(  # noqa: T201
                "  {:<22} {:<8} {:<10} {}".format(
                    item["id"], item["version"], item["format"], item["source"]
                )
            )
        print("内置 zip（project/h2agent/plugins）：")  # noqa: T201
        for item in read_index(project)["plugins"]:
            print(  # noqa: T201
                "  {:<22} {:<8} {:<10} {}".format(
                    item["id"], item["version"], item["format"], item["file"]
                )
            )
        return 0
    try:
        result = repackage_plugin(
            project, h2, args.plugin_id, assume_yes=args.yes, allow_dsh=args.allow_dsh
        )
    except ValueError as exc:
        print("错误：" + str(exc), file=sys.stderr)  # noqa: T201
        return 2
    print("已重新打包：" + result["file"] + "（version " + result["version"] + "）")  # noqa: T201
    print("index.json 已更新；旧版本同 id zip 已移除；未改动 .h2 插件内容。")  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def toggle_native(ctx: Any, user: str, role: str, plugin_id: str, enabled: bool) -> dict[str, Any]:
    """# 启停 h2agent 原生插件（写入用户 features；core 不可关）。Toggle native plugin for user."""
    _, h2_dir = _paths(ctx)
    meta = get_installed(h2_dir, plugin_id)
    if meta is None:
        raise ValueError("未找到插件: " + str(plugin_id))
    meta = entry_meta(meta)
    if "h2agent" not in meta["formats"]:
        raise ValueError("不是 h2agent 原生插件: " + plugin_id)
    if meta["core"]:
        raise ValueError("核心插件不可关闭: " + plugin_id)
    home = _home(ctx)
    ws_env = ctx.module.load_module("h2agent/admin/workspace_env")
    key = str(meta["feature_key"] or "")
    if key in {"memory", "skill_learning", "whale"}:
        ws_env.write_features(home.workspace_root(ctx, user), {key: bool(enabled)})
    else:
        current = _features(ctx, user).get("plugins")
        plugins_map = dict(current) if isinstance(current, dict) else {}
        plugins_map[str(meta["id"])] = bool(enabled)
        ws_env.write_features(home.workspace_root(ctx, user), {"plugins": plugins_map})
    return {"ok": True, "id": plugin_id, "enabled": bool(enabled), "feature": key}
