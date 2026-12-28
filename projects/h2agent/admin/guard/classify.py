"""
# 读写与搜索范围分类 / Read, write and search scope classification

按角色/工作区/核心清单/敏感路径判定写、读与搜索根：classify_write、classify_read、_search_root_check，
以及私有 .h2 目录与敏感读辅助函数。
Classify write, read and search roots by role/workspace/core/sensitive paths: classify_write,
classify_read, _search_root_check plus private .h2 and sensitive-read helpers.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from .paths import (
    _affects_core,
    _cmp,
    _core_reason,
    _deny_reason,
    _invalid_decision,
    _result,
    _short,
    _valid_config,
    in_own_skills,
    is_under,
    normalize_path,
)


def classify_write(
    path: str,
    config: Mapping[str, Any],
    *,
    cwd: str | None = None,
    tool: str | None = None,
) -> dict[str, Any]:
    """# 对单个写/删目标做角色/核心判定。Classify one write/delete target.

    返回 {decision: allow|ask|deny, reason, rule, path, glob, resolved}。
    system：核心/核心祖先 ask（h2agent-guard:core:）；其他 allow。
    user/developer：仅自己的 workspaceRoot 下 allow；其余 deny。
    admin：自己的 workspaceRoot 或 project/<其他项目>（非核心/禁止根）allow；其余 deny。
    """
    if not _valid_config(config):
        return _invalid_decision()
    role = str(config["role"])
    norm = normalize_path(path, config=config, cwd=cwd)
    if norm["unresolved"]:
        target = _short(norm["raw"])
        if role == "system":
            return _result(
                "ask",
                _core_reason(f"role=system cannot resolve write target: {target}"),
                rule="unresolved-write",
                path=norm["path"],
                extra={"unresolved": True},
            )
        return _result(
            "deny",
            _deny_reason(f"role={role} cannot resolve write target: {target}"),
            rule="unresolved-write",
            path=norm["path"],
            extra={"unresolved": True},
        )
    target = norm["globParent"] if norm["glob"] else norm["path"]
    extra = {"glob": bool(norm["glob"]), "resolved": target}
    if role == "system":
        if target and _affects_core(target, config):
            kind = "glob ancestor" if norm["glob"] else "path"
            return _result(
                "ask",
                _core_reason(f"role=system core {kind} write requires approval: {_short(target)}"),
                rule="core",
                path=target,
                extra=extra,
            )
        return _result("allow", rule="system-write", path=target, extra=extra)
    ws_root = str(config["workspaceRoot"])
    if target and is_under(target, ws_root, config):
        return _result("allow", rule="workspace", path=target, extra=extra)
    return _result(
        "deny",
        _deny_reason(f"role={role} may only write inside own workspace: {_short(target)}"),
        rule="workspace-only",
        path=target,
        extra=extra,
    )


def _sensitive_read(path: str, config: Mapping[str, Any]) -> bool:
    """# 是否命中共享敏感读路径（.env*、DB、logs、cache）。Shared sensitive read check."""
    home = str(config.get("homeDir") or "")
    if home and _cmp(os.path.dirname(path), config) == _cmp(home, config):
        base = os.path.basename(path)
        if base == ".env" or base.startswith(".env."):
            return True
    for root in config.get("sensitiveReadPaths") or []:
        if is_under(path, str(root), config):
            return True
    return False


def _other_user_decision(path: str, config: Mapping[str, Any]) -> str:
    """# 私有根 owner-scope 判定：返回 allow/deny/shared-root。Owner-scope check for private roots."""
    user = str(config.get("user") or "")
    for root in config.get("protectedOtherUsers") or []:
        root_s = str(root)
        if not is_under(path, root_s, config):
            continue
        if _cmp(path, config) == _cmp(root_s, config):
            return "shared-root"
        relative = path[len(os.path.normpath(root_s).rstrip(os.sep)) + 1 :]
        owner = relative.split(os.sep, 1)[0]
        if config.get("caseInsensitive"):
            return "allow" if owner.lower() == user.lower() else "deny"
        return "allow" if owner == user else "deny"
    return "allow"


def _own_private(target: str, config: Mapping[str, Any]) -> bool:
    """# 是否位于自己的私有 .h2 子目录或工作区（读限制例外）。Own private/workspace check."""
    home = str(config.get("homeDir") or "")
    user = str(config.get("user") or "")
    ws_root = str(config.get("workspaceRoot") or "")
    if ws_root and is_under(target, ws_root, config):
        return True
    if not home or not user:
        return False
    for name in ("users", "sessions", "workspace", "uploads", "trash", "automations"):
        if is_under(target, os.path.join(home, name, user), config):
            return True
    return False


def _search_root_check(
    root: str,
    config: Mapping[str, Any],
    *,
    tool: str | None = None,
    unresolved: bool = False,
) -> dict[str, Any]:
    """# 递归搜索根检查（防止非 system 经 repo/ancestor 搜到他人 .h2）。Search-root privacy check."""
    if not _valid_config(config):
        return _invalid_decision()
    role = str(config["role"])
    if role == "system":
        return _result("allow", rule="system-search", path=root)
    if unresolved or not root:
        return _result(
            "deny",
            _deny_reason(f"role={role} cannot resolve search path for {tool or 'search'}"),
            rule="unresolved-search",
        )
    ws_root = str(config["workspaceRoot"])
    if not is_under(root, ws_root, config):
        return _result(
            "deny",
            _deny_reason(f"role={role} may only search inside own workspace: {_short(root)}"),
            rule="workspace-only",
            path=root,
        )
    read = classify_read(root, config, tool=tool)
    if read["decision"] != "allow":
        return read
    return _result("allow", rule="search", path=root)


def classify_read(
    path: str,
    config: Mapping[str, Any],
    *,
    cwd: str | None = None,
    tool: str | None = None,
) -> dict[str, Any]:
    """# 对单个读目标做隐私判定。Classify one read target.

    system：全部 allow。非 system：自己的 workspaceRoot 与自有技能目录内 allow；其余一律拒绝。
    System: allow all. Other roles: only their own workspace and own skills root are readable.
    """
    if not _valid_config(config):
        return _invalid_decision()
    role = str(config["role"])
    norm = normalize_path(path, config=config, cwd=cwd)
    if role == "system":
        target = norm["globParent"] if norm["glob"] else norm["path"]
        return _result("allow", rule="system-read", path=target or "")
    if norm["unresolved"]:
        return _result(
            "deny",
            _deny_reason(f"role={role} cannot resolve read target: {_short(norm['raw'])}"),
            rule="unresolved-read",
            path=norm["path"],
        )
    target = norm["globParent"] if norm["glob"] else norm["path"]
    extra = {"glob": bool(norm["glob"]), "resolved": target}
    ws_root = str(config["workspaceRoot"])
    if target and is_under(target, ws_root, config):
        return _result("allow", rule="workspace", path=target, extra=extra)
    if target and in_own_skills(target, config):
        return _result("allow", rule="own-skills", path=target, extra=extra)
    return _result(
        "deny",
        _deny_reason(f"role={role} may only read inside own workspace: {_short(target)}"),
        rule="workspace-only",
        path=target,
        extra=extra,
    )
