"""
# Git 读写规则与分析 / Git read/write rules and analysis

Git 子命令只读白名单、写子命令、workspace 本地安全子命令（与 JS 插件镜像），以及 _analyze_git 对
git 写/读与核心审批的判定。
Git read-only/write sets and workspace-local safe subcommands mirrored by the JS plugin, plus
_analyze_git decisions for git writes, reads and core approvals.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from typing import Any

from .command_parser import _add_check, _add_read
from .paths import (
    _core_reason,
    _deny_reason,
    _expand_vars,
    _result,
    is_under,
)

_GIT_READ = {
    "status",
    "log",
    "diff",
    "show",
    "rev-parse",
    "ls-files",
    "ls-tree",
    "cat-file",
    "blame",
    "shortlog",
    "describe",
    "grep",
    "rev-list",
    "merge-base",
    "name-rev",
    "show-ref",
    "check-ignore",
    "check-attr",
    "diff-files",
    "diff-index",
    "diff-tree",
    "for-each-ref",
    "count-objects",
    "verify-commit",
    "verify-tag",
    "whatchanged",
    "ls-remote",
    "help",
    "version",
}
_GIT_WRITE = {
    "add",
    "commit",
    "merge",
    "rebase",
    "reset",
    "checkout",
    "switch",
    "restore",
    "clean",
    "stash",
    "push",
    "pull",
    "fetch",
    "rm",
    "mv",
    "apply",
    "am",
    "cherry-pick",
    "revert",
    "init",
    "clone",
    "gc",
    "prune",
    "maintenance",
    "worktree",
    "submodule",
    "notes",
    "bisect",
    "archive",
    "format-patch",
    "bundle",
    "daemon",
    "config",
    "branch",
    "tag",
    "remote",
    "reflog",
    "update-ref",
    "update-index",
    "read-tree",
    "write-tree",
    "commit-tree",
    "hash-object",
    "symbolic-ref",
    "replace",
    "filter-branch",
    "filter-repo",
    "fast-import",
    "send-email",
    "request-pull",
    "mergetool",
    "difftool",
    "credential",
    "rerere",
    "sparse-checkout",
}


def _git_kind(sub: str, args: Sequence[str]) -> str:
    """# 判定 git 子命令读写（保守）。Classify git subcommand."""
    if not sub:
        return "read"
    if any(item == "--output" or item.startswith("--output=") for item in args):
        return "write"
    if sub in _GIT_READ:
        return "read"
    if sub not in _GIT_WRITE:
        return "unknown"
    if sub == "branch":
        if any(
            item
            in {
                "-d",
                "-D",
                "-m",
                "-M",
                "-c",
                "-C",
                "--delete",
                "--move",
                "--copy",
                "--create",
                "-f",
                "--force",
                "-u",
                "--set-upstream-to",
            }
            for item in args
        ):
            return "write"
        allowed = {
            "-a",
            "-r",
            "-v",
            "-vv",
            "--all",
            "--remotes",
            "--verbose",
            "--list",
            "-l",
            "--show-current",
        }
        return "read" if all(item.startswith("-") and item in allowed for item in args) else "write"
    if sub == "tag":
        allowed = {
            "-l",
            "--list",
            "-n",
            "--contains",
            "--merged",
            "--no-merged",
            "--points-at",
            "--sort",
            "--format",
            "--column",
        }
        if not args or all(
            item in allowed or item.startswith("-n") or item.startswith("--") for item in args
        ):
            return "read"
        return "write"
    if sub == "remote":
        return (
            "read"
            if not args or all(item in {"-v", "--verbose", "show", "get-url"} for item in args)
            else "write"
        )
    if sub == "config":
        read_flags = {
            "--get",
            "--get-all",
            "--get-regexp",
            "--list",
            "-l",
            "--show-origin",
            "--show-scope",
            "--name-only",
        }
        return "read" if any(item in read_flags for item in args) else "write"
    read_first = {
        "stash": {"list", "show"},
        "reflog": {"show"},
        "worktree": {"list"},
        "submodule": {"status", "summary"},
        "notes": {"list", "show"},
    }
    if sub in read_first:
        if not args:
            return "read" if sub == "reflog" else "write"
        return "read" if args[0] in read_first[sub] else "write"
    return "write"


_GIT_LOCAL_SAFE = frozenset(
    {
        "init",
        "status",
        "diff",
        "log",
        "show",
        "add",
        "commit",
        "restore",
        "rev-parse",
        "ls-files",
        "branch",
        "switch",
        "checkout",
        "blame",
        "grep",
        "describe",
        "shortlog",
        "tag",
        "stash",
        "rm",
        "mv",
    }
)


def _analyze_git(
    args: Sequence[str],
    checks: list[dict[str, Any]],
    config: Mapping[str, Any],
    cwd: str | None,
) -> None:
    """# 分析 git 命令：system 读白名单/写审批；非 system 仅 workspace 本地安全子命令。Analyze git."""
    role = str(config.get("role"))
    index = 0
    sub = ""
    sub_args: list[str] = []
    git_cwd = cwd
    unknown = False
    ws_root = str(config.get("workspaceRoot") or "")
    while index < len(args):
        item = args[index]
        if item == "-C":
            if index + 1 < len(args):
                expanded, bad = _expand_vars(args[index + 1], config, git_cwd)
                if bad or (git_cwd and not os.path.isabs(expanded)):
                    unknown = True
                    break
                git_cwd = (
                    expanded if os.path.isabs(expanded) else os.path.join(git_cwd or ".", expanded)
                )
                if role != "system" and (
                    not git_cwd
                    or not is_under(os.path.realpath(git_cwd), os.path.realpath(ws_root), config)
                ):
                    unknown = True
                    break
                index += 2
                continue
            unknown = True
            break
        if item in {
            "-c",
            "--config-env",
            "--namespace",
            "--git-dir",
            "--work-tree",
            "--exec-path",
            "--upload-pack",
        }:
            if role != "system":
                unknown = True
                break
            index += 2
            continue
        if item.startswith(
            ("--git-dir=", "--work-tree=", "--namespace=", "--exec-path=", "--upload-pack=")
        ):
            if role != "system":
                unknown = True
                break
            index += 1
            continue
        if item in {
            "--no-pager",
            "-P",
            "--bare",
            "--no-replace-objects",
            "--literal-pathspecs",
            "--glob-pathspecs",
            "--noglob-pathspecs",
            "--icase-pathspecs",
            "--no-optional-locks",
            "--paginate",
            "-p",
            "--version",
            "-v",
            "--help",
            "-h",
        }:
            if item in {"--version", "-v", "--help", "-h"}:
                return
            index += 1
            continue
        if item.startswith("-"):
            unknown = True
            break
        sub = item
        sub_args = list(args[index + 1 :])
        break
    if unknown:
        sub = sub or "unknown-option"
    if role != "system":
        if unknown or not sub or sub not in _GIT_LOCAL_SAFE:
            _add_check(
                checks,
                _result(
                    "deny",
                    _deny_reason(
                        f"role={role} git subcommand is not allowed in workspace-local mode: "
                        f"{sub or 'unknown'}"
                    ),
                    rule="git-restricted",
                ),
                "git",
            )
            return
        if git_cwd and not is_under(os.path.realpath(git_cwd), os.path.realpath(ws_root), config):
            _add_check(
                checks,
                _result(
                    "deny",
                    _deny_reason(f"role={role} git -C outside workspace is forbidden"),
                    rule="git-restricted",
                ),
                "git",
            )
            return
        if sub == "diff" and "--no-index" in sub_args:
            for token in sub_args:
                if token.startswith("-") or token == "--no-index":
                    continue
                _add_read(checks, token, config, git_cwd, via="git diff --no-index")
        return
    if not sub:
        return
    kind = _git_kind(sub, sub_args)
    if kind == "read":
        if sub == "diff" and "--no-index" in sub_args:
            for token in sub_args:
                if token.startswith("-") or token == "--no-index":
                    continue
                _add_read(checks, token, config, git_cwd, via="git diff --no-index")
        return
    message = f"role={role} git write requires approval: {sub} (git)"
    _add_check(checks, _result("ask", _core_reason(message), rule="git-write"), "git")
