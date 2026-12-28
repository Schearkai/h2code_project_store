"""
# 路径归一化与判定基础 / Path normalization and classification primitives

路径展开、符号链接宽松解析、通配父目录、角色范围与核心/禁止根判定，以及守卫决策结果与 reason 构造；
被读写分类、命令分析与工具求值共同复用。
Path expansion, lenient symlink resolution, glob parent, role/core/forbidden checks and shared
decision/result/reason builders reused by classification, command analysis and tool evaluation.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from typing import Any

from .constants import (
    _GLOB_CHARS,
    _MAX_REASON,
    CORE_PREFIX,
    DENIED_PREFIX,
    ROLES,
)


def _valid_config(config: Any) -> bool:
    """# 检查配置最小完整性。Check minimal config validity."""
    if not isinstance(config, Mapping):
        return False
    if config.get("role") not in ROLES:
        return False
    if not isinstance(config.get("user"), str) or not config.get("user"):
        return False
    for key in ("homeDir", "repoRoot", "h2agentDir", "workspaceRoot", "projectRoot"):
        if not isinstance(config.get(key), str) or not config.get(key):
            return False
    return isinstance(config.get("corePaths"), list) and isinstance(
        config.get("protectedOtherUsers"), list
    )


def _cmp(path: str, config: Mapping[str, Any]) -> str:
    """# 按配置做大小写归一（比较用）。Case-normalize paths for comparisons."""
    return path.lower() if config.get("caseInsensitive") else path


def is_under(path: str, root: str, config: Mapping[str, Any] | None = None) -> bool:
    """# 判断 path 是否等于或位于 root 下（按配置大小写）。Return path == root or child."""
    cfg = config or {}
    left = _cmp(os.path.normpath(path), cfg)
    right = _cmp(os.path.normpath(root), cfg)
    if left == right:
        return True
    if right.endswith(os.sep):
        return left.startswith(right)
    return left.startswith(right + os.sep)


def _is_strictly_under(path: str, root: str, config: Mapping[str, Any]) -> bool:
    """# 严格子路径（不等于 root）。Strict descendant check."""
    return is_under(path, root, config) and _cmp(os.path.normpath(path), config) != _cmp(
        os.path.normpath(root), config
    )


def _resolve_lenient(path: str) -> str:
    """# 解析已存在前缀的 realpath 并拼回不存在尾部（解析符号链接）。Resolve symlinks leniently."""
    normalized = os.path.normpath(path)
    tail: list[str] = []
    current = normalized
    while current and not os.path.lexists(current):
        parent = os.path.dirname(current)
        if parent == current:
            break
        tail.insert(0, os.path.basename(current))
        current = parent
    if current and os.path.lexists(current):
        try:
            real = os.path.realpath(current)
        except OSError:
            return normalized
        return os.path.normpath(os.path.join(real, *tail)) if tail else os.path.normpath(real)
    return normalized


def own_skills_root(config: Mapping[str, Any]) -> str:
    """# 当前用户技能目录（不接受符号链接根）。Current user's skills root (no symlink root)."""
    home = str(config.get("homeDir") or "")
    user = str(config.get("user") or "")
    if not home or not user:
        return ""
    user_root = os.path.realpath(os.path.join(home, "users", user))
    skills = os.path.join(user_root, "skills")
    try:
        if os.path.islink(skills) or not os.path.isdir(skills):
            return ""
        return os.path.realpath(skills)
    except OSError:
        return ""


def in_own_skills(path: str, config: Mapping[str, Any]) -> bool:
    """# 是否位于当前用户技能目录内。Whether path is inside the current user's skills."""
    root = own_skills_root(config)
    if not root or not isinstance(path, str) or not path:
        return False
    return is_under(os.path.realpath(path), root, config)


def _glob_parent(path: str) -> str:
    """# 取通配路径首个通配组件之前的目录（realpath）。Parent directory before first glob part."""
    normalized = os.path.normpath(path)
    drive, rest = os.path.splitdrive(normalized)
    parts = rest.split(os.sep)
    index = next((i for i, part in enumerate(parts) if any(ch in part for ch in _GLOB_CHARS)), None)
    if index is None:
        return _resolve_lenient(normalized)
    prefix = os.sep.join(parts[:index])
    if not prefix:
        static = drive + os.sep if drive else os.sep
    else:
        static = drive + prefix if drive else prefix
        if not os.path.isabs(static):
            static = os.path.abspath(static)
    return _resolve_lenient(static)


def _expand_vars(raw: str, config: Mapping[str, Any], cwd: str | None) -> tuple[str, bool]:
    """# 展开 ~/$PWD/$HOME/$H2AGENT_HOME；未知变量标记 unresolved。Expand known shell vars."""
    text = raw.strip()
    unresolved = False
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        text = text[1:-1]
    if not text or chr(0) in text:
        return text, True
    if text.startswith("~"):
        if text == "~" or text.startswith("~/") or text.startswith("~\\"):
            home = str(config.get("osHome") or "")
            if not home:
                unresolved = True
            else:
                text = home + text[1:]
        else:
            unresolved = True

    def replace(match: re.Match[str]) -> str:
        nonlocal unresolved
        name = match.group(1) or match.group(2)
        values = {
            "PWD": cwd or "",
            "HOME": str(config.get("osHome") or ""),
            "H2AGENT_HOME": str(config.get("homeDir") or ""),
        }
        value = values.get(name, "")
        if name not in values or not value:
            unresolved = True
            return match.group(0)
        return value

    text = re.sub(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))", replace, text)
    if "$" in text or chr(96) in text:
        unresolved = True
    return text, unresolved


def normalize_path(
    raw: str, *, config: Mapping[str, Any], cwd: str | None = None
) -> dict[str, Any]:
    """# 归一化路径（展开/解析符号链接/识别通配与未解析）。Normalize one path token."""
    if not isinstance(raw, str):
        return {"path": "", "raw": str(raw), "unresolved": True, "glob": False, "globParent": None}
    expanded, unresolved = _expand_vars(raw, config, cwd)
    glob = any(ch in expanded for ch in _GLOB_CHARS)
    base = expanded
    if expanded and not os.path.isabs(expanded):
        if not cwd:
            unresolved = True
            base = expanded
        else:
            base = os.path.join(cwd, expanded)
    elif not expanded:
        unresolved = True
    path = os.path.normpath(base) if base else ""
    if unresolved:
        return {"path": path, "raw": raw, "unresolved": True, "glob": glob, "globParent": None}
    if glob:
        parent = _glob_parent(path)
        return {"path": path, "raw": raw, "unresolved": False, "glob": True, "globParent": parent}
    resolved = _resolve_lenient(path)
    return {"path": resolved, "raw": raw, "unresolved": False, "glob": False, "globParent": None}


def _is_core(path: str, config: Mapping[str, Any]) -> bool:
    """# 核心清单判定（h2agent/.h2/** 除外）。Core path check with .h2 exception."""
    h2dir = str(config.get("h2agentDir") or "")
    if h2dir and is_under(path, os.path.join(h2dir, ".h2"), config):
        return False
    for core in config.get("corePaths") or []:
        if is_under(path, str(core), config):
            return True
    return False


def _affects_core(path: str, config: Mapping[str, Any]) -> bool:
    """# 路径命中核心或是核心的祖先目录。Path is core or an ancestor of core paths."""
    if _is_core(path, config):
        return True
    for core in config.get("corePaths") or []:
        if is_under(str(core), path, config):
            return True
    return False


def _is_forbidden(path: str, config: Mapping[str, Any]) -> bool:
    """# 是否位于角色硬禁止根下。Whether path is under a forbidden root."""
    return any(is_under(path, str(root), config) for root in config.get("forbiddenRoots") or [])


def _in_scope(path: str, config: Mapping[str, Any], cwd: str | None) -> bool:
    """# system 绕过删除的“未越界”判定：位于会话 cwd 或 allowedRoots。System bypass scope."""
    roots = [str(root) for root in config.get("allowedRoots") or []]
    if cwd:
        roots.append(cwd)
    return any(is_under(path, root, config) for root in roots)


def _short(text: str, limit: int = 160) -> str:
    """# 截断原因中的路径/摘要，避免日志膨胀。Truncate path summaries."""
    value = " ".join(str(text).split())
    return value if len(value) <= limit else value[: limit - 3] + "..."


def _core_reason(message: str) -> str:
    """# 构造核心审批 reason（固定前缀）。Build core approval reason."""
    return CORE_PREFIX + _short(message, _MAX_REASON - len(CORE_PREFIX))


def _deny_reason(message: str) -> str:
    """# 构造拒绝 reason（固定前缀）。Build denied reason."""
    return DENIED_PREFIX + _short(message, _MAX_REASON - len(DENIED_PREFIX))


def _result(
    decision: str,
    reason: str = "",
    *,
    rule: str = "",
    path: str = "",
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """# 统一决策结果结构。Build a normalized decision dict."""
    result: dict[str, Any] = {"decision": decision, "reason": reason, "rule": rule}
    if path:
        result["path"] = path
    if extra:
        result.update(extra)
    return result


def _invalid_decision() -> dict[str, Any]:
    """# 配置非法时的 fail-closed 结果。Fail-closed result for invalid config."""
    return _result("deny", _deny_reason("invalid or missing guard config"), rule="invalid-config")
