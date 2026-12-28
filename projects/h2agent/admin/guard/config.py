"""
# 守卫配置构建与写入 / Guard config builder and writer

按用户/角色与运行目录构造 h2agent-guard JSON 配置，解析 rm_to_trash 设置并原子写入 0600 配置文件；
供 home.write_guard_config、API 预检与单测使用。
Build the h2agent-guard JSON config for a user/role, resolve rm_to_trash settings and atomically
write the 0600 config file for home.write_guard_config, preflight checks and unit tests.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .constants import (
    CONFIG_VERSION,
    CORE_PREFIX,
    DEFAULT_RM_TO_TRASH,
    DENIED_INFO,
    DENIED_PREFIX,
    ROLES,
)


def _abs_path(value: str | os.PathLike[str]) -> str:
    """# 规范化绝对路径（保留字面，不强制 realpath）。Normalize to an absolute path."""
    text = os.fspath(value)
    return os.path.abspath(os.path.expanduser(text))


def _path_list(values: Sequence[str | os.PathLike[str]] | None) -> list[str]:
    """# 路径列表去重保序并转绝对路径。Deduplicate absolute paths preserving order."""
    result: list[str] = []
    seen: set[str] = set()
    for value in values or ():
        path = _abs_path(value)
        key = os.path.normcase(path)
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def _ctx_root(ctx: Any) -> Path | None:
    """# 从 h2code ctx 读取项目根。Read the project root from an h2code ctx when present."""
    paths = getattr(ctx, "paths", None)
    if paths is None:
        return None
    root = paths.get("root") if isinstance(paths, Mapping) else getattr(paths, "root", None)
    return Path(root) if root else None


def _read_settings(path: str | os.PathLike[str]) -> dict[str, Any]:
    """# 读取用户 h2agent-settings.json（失败返回空 dict）。Read user settings safely."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _setting_rm_to_trash(settings: Mapping[str, Any], default: bool) -> bool:
    """# 解析 rm_to_trash 设置（缺失/非法用默认）。Resolve rm_to_trash with default."""
    for key in ("rm_to_trash", "rmToTrash"):
        if key in settings:
            value = settings[key]
            if isinstance(value, bool):
                return value
            if isinstance(value, str) and value.strip().lower() in {"true", "1", "yes", "on"}:
                return True
            if isinstance(value, str) and value.strip().lower() in {"false", "0", "no", "off"}:
                return False
    return default


def read_rm_to_trash(config: Mapping[str, Any], settings_path: str | None = None) -> bool:
    """# 读取当前 rm_to_trash（每次调用可重新读取设置）。Read rm_to_trash from user settings."""
    default = bool(config.get("rmToTrash", DEFAULT_RM_TO_TRASH))
    path = settings_path or config.get("settingsPath")
    if not path:
        return default
    return _setting_rm_to_trash(_read_settings(path), default)


def build_guard_config(
    *args: Any,
    ctx: Any = None,
    user: str | None = None,
    role: str | None = None,
    home_dir: str | os.PathLike[str] | None = None,
    repo_root: str | os.PathLike[str] | None = None,
    h2agent_dir: str | os.PathLike[str] | None = None,
    workspace_root: str | os.PathLike[str] | None = None,
    allowed_roots: Sequence[str | os.PathLike[str]] | None = None,
    forbidden_roots: Sequence[str | os.PathLike[str]] | None = None,
    core_paths: Sequence[str | os.PathLike[str]] | None = None,
    rm_to_trash: bool = DEFAULT_RM_TO_TRASH,
    trash_dir: str | os.PathLike[str] | None = None,
    settings_path: str | os.PathLike[str] | None = None,
    protected_extra_roots: Sequence[str | os.PathLike[str]] | None = None,
    sensitive_extra_paths: Sequence[str | os.PathLike[str]] | None = None,
    os_home: str | os.PathLike[str] | None = None,
    user_settings: Mapping[str, Any] | None = None,
    case_insensitive: bool | None = None,
) -> dict[str, Any]:
    """# 构造 h2agent-guard JSON 配置（支持 ctx 或显式参数）。Build guard config.

    兼容调用方式：
    - build_guard_config(ctx, "alice", "user", home_dir=...)
    - build_guard_config("alice", "user", home_dir=..., repo_root=...)
    - build_guard_config(user="alice", role="user", home_dir=..., repo_root=...)
    返回可直接 json 序列化的配置（schema 见模块报告/文档的守卫配置说明）。
    """
    positional = list(args)
    if positional and ctx is None and not isinstance(positional[0], str):
        ctx = positional.pop(0)
    if positional:
        if user is None:
            user = str(positional.pop(0))
        if positional and role is None:
            role = str(positional.pop(0))
    if positional:
        raise TypeError("build_guard_config: unexpected positional arguments")
    if user is None or role is None:
        raise TypeError("build_guard_config requires user and role")
    user_name = str(user).strip()
    role_name = str(role).strip().lower()
    if (
        not user_name
        or user_name in {".", ".."}
        or any(ch in user_name for ch in ("/", chr(92), chr(0)))
    ):
        raise ValueError("build_guard_config: invalid user name")
    if role_name not in ROLES:
        raise ValueError("build_guard_config: role must be one of system/admin/developer/user")

    # 本模块位于 admin/guard/config.py，向上 4 层为仓库根目录。
    default_repo = Path(__file__).resolve().parents[4]
    ctx_root = _ctx_root(ctx)
    repo = (
        Path(repo_root).resolve() if repo_root is not None else (ctx_root or default_repo).resolve()
    )
    h2dir = (
        Path(h2agent_dir).resolve() if h2agent_dir is not None else (repo / "project" / "h2agent")
    )
    home = Path(home_dir).resolve() if home_dir is not None else (h2dir / ".h2")
    ws_root = (
        Path(workspace_root).resolve()
        if workspace_root is not None
        else (home / "workspace" / user_name)
    )
    trash = Path(trash_dir).resolve() if trash_dir is not None else (home / "trash" / user_name)
    if settings_path is not None:
        settings = Path(settings_path).resolve()
    else:
        legacy = home / "users" / user_name / "h2agent-settings.json"
        nested = home / "users" / user_name / "h2agent" / "settings.json"
        settings = (legacy if legacy.exists() or not nested.exists() else nested).resolve()

    default_core = [
        repo / "h2code",
        repo / "init.py",
        repo / "tests",
        repo / "docs",
        repo / "LICENSE",
        repo / "NOTICE",
        repo / "pyproject.toml",
        repo / "README.md",
        repo / ".gitignore",
        repo / "project" / "sys",
        repo / "project" / "example",
        h2dir,
        repo / ".git",
    ]
    core = _path_list(core_paths if core_paths is not None else default_core)
    project_root = repo / "project"
    if allowed_roots is not None:
        allowed = _path_list(allowed_roots)
    elif role_name == "system":
        allowed = []
    else:
        allowed = _path_list([ws_root])
    if forbidden_roots is not None:
        forbidden = _path_list(forbidden_roots)
    elif role_name == "system":
        forbidden = []
    else:
        forbidden = _path_list([*core, h2dir, repo / ".git"])
    protected = _path_list(
        [
            home / "users",
            home / "sessions",
            home / "workspace",
            home / "uploads",
            home / "trash",
            home / "automations",
            *(protected_extra_roots or ()),
        ]
    )
    project_data: list[Path] = []
    try:
        project_data = [entry / "data" for entry in project_root.iterdir() if entry.is_dir()]
    except OSError:
        project_data = []
    sensitive = _path_list(
        [
            home / ".env",
            home / ".env.local",
            home / "h2agent.sqlite3",
            home / "logs",
            home / "cache",
            repo / ".env",
            repo / ".env.local",
            repo / "run",
            repo / ".git",
            repo / ".venv",
            project_root / "sys" / "data",
            project_root / "example" / "data",
            project_root / "h2agent" / "data",
            *project_data,
            *(sensitive_extra_paths or ()),
        ]
    )
    read_forbidden = [] if role_name == "system" else _path_list(
        [
            project_root / "sys",
            project_root / "example",
            project_root / "h2agent",
        ]
    )
    resolved_settings = user_settings if user_settings is not None else _read_settings(settings)
    resolved_trash = _setting_rm_to_trash(resolved_settings, bool(rm_to_trash))
    if case_insensitive is None:
        case_insensitive = os.name == "nt"
    return {
        "version": CONFIG_VERSION,
        "role": role_name,
        "user": user_name,
        "homeDir": str(home),
        "repoRoot": str(repo),
        "h2agentDir": str(h2dir),
        "projectRoot": str(project_root),
        "workspaceRoot": str(ws_root),
        "corePaths": core,
        "allowedRoots": allowed,
        "forbiddenRoots": forbidden,
        "protectedOtherUsers": protected,
        "sensitiveReadPaths": sensitive,
        "readForbiddenRoots": read_forbidden,
        "rmToTrash": resolved_trash,
        "settingsPath": str(settings),
        "trashDir": str(trash),
        "osHome": _abs_path(os_home if os_home is not None else Path.home()),
        "caseInsensitive": bool(case_insensitive),
        "gitWriteRoles": ["system"],
        "gitCoreAsk": True,
        "corePrefix": CORE_PREFIX,
        "deniedPrefix": DENIED_PREFIX,
        "deniedInfo": dict(DENIED_INFO),
    }


def write_guard_config(
    path: str | os.PathLike[str], config: Mapping[str, Any], *, mode: int = 0o600
) -> Path:
    """# 原子写入守卫配置（0600；失败不留半成品）。Atomically write guard config."""
    if not isinstance(config, Mapping):
        raise TypeError("write_guard_config requires a mapping")
    for key in ("role", "user", "homeDir", "repoRoot", "corePaths"):
        if key not in config:
            raise ValueError(f"write_guard_config: missing key {key}")
    if config.get("role") not in ROLES:
        raise ValueError("write_guard_config: invalid role")
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(dict(config), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".guard-", suffix=".tmp", dir=str(target.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
        if os.name != "nt":
            os.chmod(target, mode)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return target
