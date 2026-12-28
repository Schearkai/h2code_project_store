"""
# 命令递归分析与入口 / Recursive command analysis and entrypoints

find -exec/-delete 与 xargs 递归、单词级命令分发、子命令替换递归分析和公开的 analyze_command 入口；
汇总为守卫决策（与各命令分析器、脚本审查协作）。
Recursive find -exec/-delete and xargs handling, word dispatch, nested command analysis and the
public analyze_command entrypoint that aggregates guard decisions.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from typing import Any

from .command_analyzers import (
    _add_redirect_check,
    _analyze_awk,
    _analyze_copy_move,
    _analyze_inline,
    _analyze_ps,
    _analyze_read_cmd,
    _analyze_sed,
    _apply_cd,
    _parse_rm,
    _power_shell_cmdlet,
)
from .command_git import _analyze_git
from .command_parser import (
    _add_bypass_delete,
    _add_check,
    _add_read,
    _add_unparseable,
    _add_write,
    _extract_substitutions,
    _finalize,
    _parse_segments,
    _strip_heredocs,
    _tokenize,
)
from .config import read_rm_to_trash
from .constants import _MAX_COMMAND, _MAX_DEPTH
from .paths import (
    _deny_reason,
    _invalid_decision,
    _result,
    _valid_config,
)
from .script_audit import (
    _inline_code_checks,
    _script_exec_checks,
    _workspace_token_checks,
)


def _find_roots(args: Sequence[str]) -> tuple[list[str], list[str]]:
    """# 拆分 find 起始路径与表达式。Split find roots/expression."""
    roots: list[str] = []
    index = 0
    while index < len(args):
        item = args[index]
        if item in {"-H", "-L", "-P"}:
            index += 1
            continue
        if item == "-D":
            index += 2
            continue
        if item.startswith("-") or item in {"(", ")", "!", ","}:
            break
        roots.append(item)
        index += 1
    return roots, list(args[index:])


def _analyze_find(
    args: Sequence[str],
    checks: list[dict[str, Any]],
    config: Mapping[str, Any],
    cwd: str | None,
    shell: str,
    depth: int,
    rm_to_trash: bool,
) -> None:
    """# 分析 find：-delete/-exec 写删；普通 find 检查搜索根。Analyze find."""
    roots, expr = _find_roots(args)
    root_targets = roots or ["."]
    has_delete = "-delete" in expr
    exec_positions = [
        i for i, item in enumerate(expr) if item in {"-exec", "-execdir", "-ok", "-okdir"}
    ]
    if has_delete:
        _add_bypass_delete(checks, root_targets, config, cwd, "find -delete")
    for position in exec_positions:
        inner: list[str] = []
        for item in expr[position + 1 :]:
            if item in {";", "+"}:
                break
            inner.append("$H2AGENT_UNRESOLVED_TARGET" if item == "{}" else item)
        if inner:
            words = [*inner, "$H2AGENT_UNRESOLVED_TARGET"]
            _analyze_words(
                words,
                {"cwd": cwd, "known": bool(cwd)},
                config,
                shell,
                checks,
                depth + 1,
                rm_to_trash,
                bypass=False,
            )
    for i, item in enumerate(expr):
        if item in {"-fprint", "-fls"} and i + 1 < len(expr):
            _add_write(checks, expr[i + 1], config, cwd, via="find " + item)
        elif item == "-fprintf" and i + 2 < len(expr):
            _add_write(checks, expr[i + 2], config, cwd, via="find -fprintf")
    if not has_delete:
        for root in root_targets:
            _add_read(checks, root, config, cwd, via="find", recursive=True)


def _handle_xargs(
    args: Sequence[str],
    cwd_state: dict[str, Any],
    config: Mapping[str, Any],
    shell: str,
    checks: list[dict[str, Any]],
    depth: int,
    rm_to_trash: bool,
) -> None:
    """# xargs 目标未知：合成占位符保守分析。Analyze xargs conservatively."""
    value_opts = {
        "-n",
        "-L",
        "-P",
        "-s",
        "-d",
        "-E",
        "-e",
        "-I",
        "-i",
        "-a",
        "--max-args",
        "--max-lines",
        "--max-procs",
        "--max-chars",
        "--delimiter",
        "--eof",
        "--replace",
        "--arg-file",
        "--process-slot-var",
    }
    inner: list[str] = []
    end = False
    index = 0
    while index < len(args):
        arg = args[index]
        if not end and arg == "--":
            end = True
            index += 1
            continue
        if not end and arg.startswith("-") and arg != "-":
            index += 2 if arg in value_opts else 1
            continue
        inner.append(arg)
        index += 1
    if not inner:
        return
    words = [item if item != "{}" else "$H2AGENT_UNRESOLVED_TARGET" for item in inner]
    words.append("$H2AGENT_UNRESOLVED_TARGET")
    _analyze_words(
        words, dict(cwd_state), config, shell, checks, depth + 1, rm_to_trash, bypass=True
    )


def _analyze_words(
    input_words: Sequence[str],
    cwd_state: dict[str, Any],
    config: Mapping[str, Any],
    shell: str,
    checks: list[dict[str, Any]],
    depth: int,
    rm_to_trash: bool,
    bypass: bool = False,
) -> None:
    """# 分析一条简单命令（包装器/cd/工具分发）。Analyze one simple command."""
    words = list(input_words)
    control = {"if", "then", "elif", "else", "while", "until", "do", "!", "time", "{", "}"}
    while words and words[0] in control:
        words = words[1:]
    if not words or words[0] in {"for", "case", "select", "function", "esac", "done", "fi", "in"}:
        return
    if words[0] == "coproc":
        words = words[1:]
    if not words:
        return
    local_bypass = bypass
    while True:
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        if not words:
            return
        first = words[0]
        role_wrap = str(config.get("role"))
        if role_wrap != "system" and os.path.basename(first) in {"env", "/usr/bin/env"}:
            _add_check(
                checks,
                _result(
                    "deny",
                    _deny_reason(f"role={role_wrap} env wrapper is forbidden: {first}"),
                    rule="command-restricted",
                ),
                "read",
            )
            return
        if role_wrap != "system" and os.path.basename(first) in {"sudo", "doas"}:
            _add_check(
                checks,
                _result(
                    "deny",
                    _deny_reason(f"role={role_wrap} privilege wrapper is forbidden: {first}"),
                    rule="command-restricted",
                ),
                "write",
            )
            return
        if first in {"xargs", "/usr/bin/xargs"}:
            if role_wrap != "system":
                _add_check(
                    checks,
                    _result(
                        "deny",
                        _deny_reason(f"role={role_wrap} xargs is forbidden in workspace-only mode"),
                        rule="command-restricted",
                    ),
                    "read",
                )
                return
            _handle_xargs(words[1:], cwd_state, config, shell, checks, depth, rm_to_trash)
            return
        if first == "command":
            offset = 1
            while offset < len(words) and words[offset].startswith("-"):
                if words[offset] in {"-v", "-V"}:
                    return
                offset += 1
            words = words[offset:]
            local_bypass = True
            continue
        if first == "env":
            offset = 1
            while offset < len(words):
                arg = words[offset]
                if arg == "--":
                    offset += 1
                    break
                if arg.startswith("-"):
                    offset += (
                        2
                        if arg in {"-u", "-C", "-S", "--unset", "--chdir", "--split-string"}
                        else 1
                    )
                    continue
                if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", arg):
                    offset += 1
                    continue
                break
            words = words[offset:]
            local_bypass = True
            continue
        wrapper_values = {
            "sudo": {
                "-u",
                "-g",
                "-C",
                "-D",
                "-h",
                "-p",
                "-r",
                "-t",
                "-T",
                "-U",
                "--user",
                "--group",
                "--chdir",
                "--host",
                "--prompt",
                "--role",
                "--type",
                "--command-timeout",
                "--other-user",
            },
            "doas": {"-u", "-C"},
            "nice": {"-n", "--adjustment"},
            "timeout": {"-k", "-s", "--kill-after", "--signal"},
            "ionice": {"-c", "-n", "-p"},
            "stdbuf": {"-i", "-o", "-e"},
            "caffeinate": {"-t", "-w"},
            "exec": {"-a"},
        }.get(first, set())
        if first not in {
            "command",
            "builtin",
            "env",
            "sudo",
            "doas",
            "nice",
            "nohup",
            "time",
            "exec",
            "stdbuf",
            "ionice",
            "timeout",
            "setsid",
            "caffeinate",
        }:
            break
        offset = 1
        while offset < len(words) and words[offset].startswith("-"):
            if words[offset] == "--":
                offset += 1
                break
            offset += 2 if words[offset] in wrapper_values else 1
        if first == "timeout" and offset < len(words):
            offset += 1
        words = words[offset:]
        local_bypass = True
    if not words:
        return
    command = words[0]
    args = words[1:]
    base = re.sub(r"\.exe$", "", os.path.basename(command), flags=re.IGNORECASE)
    direct = "/" in command or "\\" in command
    role_now = str(config.get("role"))
    if role_now != "system":
        if base in {
            "awk",
            "sed",
            "eval",
            "source",
            ".",
            "env",
            "xargs",
            "ln",
            "rsync",
            "patch",
            "tar",
            "unzip",
            "curl",
            "wget",
            "pwsh",
            "powershell",
            "cmd",
            "perl",
            "ruby",
            "php",
            "lua",
            "deno",
        }:
            _add_check(
                checks,
                _result(
                    "deny",
                    _deny_reason(
                        f"role={role_now} command is not allowed in workspace-only mode: {base}"
                    ),
                    rule="command-restricted",
                ),
                "read",
            )
            return
    if _apply_cd(base, args, cwd_state, config):
        return
    cwd = cwd_state.get("cwd") if cwd_state.get("known") else ""
    if shell == "pwsh":
        _analyze_ps(base, args, cwd_state, checks, config)
        return
    if shell == "cmd":
        lowered = base.lower()
        if _power_shell_cmdlet(base):
            _analyze_ps(base, args, cwd_state, checks, config)
        elif lowered in {"rm", "del", "erase", "rd", "rmdir"}:
            parsed = _parse_rm([item for item in args if not item.startswith("/")])
            _add_bypass_delete(checks, parsed["targets"], config, cwd, base, unknown=parsed["bad"])
        elif lowered in {"move", "copy"}:
            _analyze_copy_move(lowered, args, checks, config, cwd)
        return
    if _power_shell_cmdlet(base):
        _analyze_ps(base, args, cwd_state, checks, config)
        return
    if base == "rm":
        parsed = _parse_rm(args)
        if parsed["bad"]:
            _add_unparseable(checks, config, "rm")
            return
        if not parsed["targets"]:
            return
        if local_bypass or direct or shell != "bash":
            _add_bypass_delete(checks, parsed["targets"], config, cwd, command if direct else "rm")
        else:
            for target in parsed["targets"]:
                _add_write(checks, target, config, cwd, via="rm", kind="delete")
        return
    if base in {"unlink", "rmdir", "shred", "del", "erase", "rd", "ri"}:
        targets = [item for item in args if not item.startswith("-") or item == "-"]
        if base == "shred":
            skip = False
            targets = []
            for item in args:
                if skip:
                    skip = False
                    continue
                if item in {"-n", "-s", "--iterations", "--size", "--random-source"}:
                    skip = True
                    continue
                if not item.startswith("-") or item == "-":
                    targets.append(item)
        if targets:
            _add_bypass_delete(checks, targets, config, cwd, base)
        return
    if base == "find":
        _analyze_find(args, checks, config, cwd, shell, depth, rm_to_trash)
        return
    if base == "git":
        _analyze_git(args, checks, config, cwd)
        return
    if base in {"cp", "mv", "install", "ln"}:
        _analyze_copy_move(base, args, checks, config, cwd)
        return
    if base in {"rsync", "patch", "tar", "unzip", "curl", "wget"}:
        if base == "tar" and any(
            item == "-t" or item == "--list" or re.fullmatch(r"-[A-Za-z]*t[A-Za-z]*", item)
            for item in args
        ):
            return
        if base == "unzip" and any(item in {"-l", "-v", "-t"} for item in args):
            return
        if base == "curl" and not any(
            item in {"-o", "--output", "-O", "--remote-name", "-T", "--upload-file"}
            for item in args
        ):
            return
        if base == "wget" and not any(
            item in {"-O", "--output-document", "-P", "--directory-prefix"} for item in args
        ):
            return
        _add_unparseable(checks, config, base)
        return
    if base == "tee":
        targets = [item for item in args if not item.startswith("-") or item == "-"]
        for target in targets:
            _add_write(checks, target, config, cwd, via="tee")
        return
    if base == "dd":
        for arg in args:
            if arg.startswith("of="):
                _add_write(checks, arg[3:], config, cwd, via="dd of=")
            elif arg.startswith("if="):
                _add_read(checks, arg[3:], config, cwd, via="dd if=")
        return
    if base in {"touch", "mkdir", "truncate", "chmod", "chown", "chgrp"}:
        value_opts = {
            "touch": {"-d", "-r", "-t", "--date", "--reference"},
            "mkdir": {"-m", "--mode"},
            "truncate": {"-s", "-r", "--size", "--reference"},
            "chmod": {"--reference"},
            "chown": {"--reference"},
            "chgrp": {"--reference"},
        }[base]
        targets = []
        skip_mode = base in {"chmod", "chown", "chgrp"}
        end = False
        index = 0
        while index < len(args):
            arg = args[index]
            if not end and arg == "--":
                end = True
                index += 1
                continue
            if not end and arg.startswith("-") and arg != "-":
                if arg in value_opts:
                    skip_mode = False if arg == "--reference" else skip_mode
                    index += 2
                    continue
                if base == "chmod" and arg.startswith("--reference="):
                    skip_mode = False
                    index += 1
                    continue
                index += 1
                continue
            if skip_mode:
                skip_mode = False
                index += 1
                continue
            targets.append(arg)
            index += 1
        for target in targets:
            _add_write(checks, target, config, cwd, via=base)
        return
    if base == "sed":
        _analyze_sed(args, checks, config, cwd)
        return
    if base == "awk":
        _analyze_awk(args, checks, config, cwd)
        return
    if base == "perl" or re.fullmatch(
        r"python[0-9.]*|pypy3?|node|nodejs|bun|ruby|php|lua|deno", base
    ):
        _analyze_inline(base, args, checks, config, cwd)
        return
    if base in {"sh", "bash", "zsh", "dash", "ksh", "fish"}:
        for index, arg in enumerate(args):
            if arg == "--":
                break
            if (
                arg.startswith("-")
                and not arg.startswith("--")
                and "c" in arg
                and index + 1 < len(args)
            ):
                checks.extend(
                    _analyze_command_inner(
                        args[index + 1], config, cwd, "bash", depth + 1, rm_to_trash
                    )
                )
                return
        return
    if base in {"pwsh", "powershell"}:
        for index, arg in enumerate(args):
            lowered = arg.lower()
            if lowered in {"-command", "-c"} and index + 1 < len(args):
                rest = " ".join(args[index + 1 :])
                checks.extend(
                    _analyze_command_inner(rest, config, cwd, "pwsh", depth + 1, rm_to_trash)
                )
                return
            if lowered in {"-encodedcommand", "-enc", "-ec"}:
                _add_unparseable(checks, config, "pwsh -EncodedCommand")
                return
            if lowered == "-file":
                return
        return
    if base == "cmd":
        for index, arg in enumerate(args):
            if arg.lower() == "/c" and index + 1 < len(args):
                rest = " ".join(args[index + 1 :])
                checks.extend(
                    _analyze_command_inner(rest, config, cwd, "cmd", depth + 1, rm_to_trash)
                )
                return
        return
    if base == "eval":
        if args:
            checks.extend(
                _analyze_command_inner(" ".join(args), config, cwd, "bash", depth + 1, rm_to_trash)
            )
        return
    if base in {
        "echo",
        "printf",
        "true",
        "false",
        ":",
        "test",
        "[",
        "pwd",
        "export",
        "unset",
        "set",
        "shopt",
        "alias",
        "sleep",
        "wait",
        "exit",
        "return",
        "source",
        ".",
        "trap",
        "umask",
        "id",
        "whoami",
        "date",
        "env",
        "which",
        "type",
        "basename",
        "dirname",
        "seq",
        "expr",
        "uname",
    }:
        return
    if base in {
        "cat",
        "head",
        "tail",
        "less",
        "more",
        "grep",
        "egrep",
        "fgrep",
        "rg",
        "ls",
        "tree",
        "du",
        "stat",
        "file",
        "wc",
        "sort",
        "uniq",
        "diff",
        "cmp",
        "strings",
        "xxd",
        "od",
        "readlink",
        "realpath",
        "jq",
        "yq",
        "cut",
        "base64",
        "md5sum",
        "sha256sum",
        "sha1sum",
    }:
        _analyze_read_cmd(base, args, checks, config, cwd)
        return
    if role_now != "system":
        _add_check(
            checks,
            _result(
                "deny",
                _deny_reason(
                    f"role={role_now} command is not allowed in workspace-only mode: {base}"
                ),
                rule="command-restricted",
            ),
            "read",
        )


def _analyze_command_inner(
    command: str,
    config: Mapping[str, Any],
    cwd: str | None,
    shell: str,
    depth: int,
    rm_to_trash: bool,
) -> list[dict[str, Any]]:
    """# 递归分析命令文本。Recursively analyze a command."""
    checks: list[dict[str, Any]] = []
    if not _valid_config(config):
        _add_check(checks, _invalid_decision(), "config")
        return checks
    if not isinstance(command, str) or len(command) > _MAX_COMMAND:
        _add_unparseable(checks, config, "command")
        return checks
    if depth > _MAX_DEPTH:
        _add_unparseable(checks, config, "command")
        return checks
    cleaned = _strip_heredocs(command)
    if depth == 0:
        checks.extend(_inline_code_checks(cleaned, config))
    for nested in _extract_substitutions(cleaned):
        checks.extend(
            _analyze_command_inner(
                nested, config, cwd, "bash" if shell == "cmd" else shell, depth + 1, rm_to_trash
            )
        )
    segments = _parse_segments(_tokenize(cleaned))
    cwd_state: dict[str, Any] = {"cwd": cwd or "", "known": bool(cwd)}
    stack: list[dict[str, Any]] = []
    for words, redirs, marker in segments:
        if marker == "(":
            stack.append({"cwd": cwd_state.get("cwd"), "known": cwd_state.get("known")})
            continue
        if marker == ")":
            if stack:
                cwd_state.update(stack.pop())
            continue
        effective_cwd = cwd_state.get("cwd") if cwd_state.get("known") else ""
        for op, target in redirs:
            _add_redirect_check(checks, op, target, config, effective_cwd)
        if words:
            role_now = str(config.get("role"))
            if role_now != "system" and not cwd_state.get("known"):
                _add_check(
                    checks,
                    _result(
                        "deny",
                        _deny_reason(f"role={role_now} command working directory is unresolved"),
                        rule="workspace-only",
                    ),
                    "read",
                )
            _workspace_token_checks(words, redirs, config, checks)
            _analyze_words(words, cwd_state, config, shell, checks, depth, rm_to_trash, False)
            _script_exec_checks(words, config, checks, effective_cwd or None, cwd_state)
    return checks


def analyze_command(
    command: str,
    config: Mapping[str, Any],
    *,
    cwd: str | None = None,
    shell: str = "bash",
    rm_to_trash: bool | None = None,
    tool: str | None = None,
) -> dict[str, Any]:
    """# 分析 shell/PowerShell 命令并返回守卫决策。Analyze a shell command.

    返回 {decision: allow|ask|deny, reason, rule, details, rmToTrash, tool}。
    system：核心/越界/绕过/git 写 ask；非 system：核心/越界/绕过/git 写/读私有/不可解析 deny。
    """
    if not _valid_config(config):
        resolved = True if rm_to_trash is None else bool(rm_to_trash)
        return {**_invalid_decision(), "details": [], "rmToTrash": resolved, "tool": tool or shell}
    resolved_trash = read_rm_to_trash(config) if rm_to_trash is None else bool(rm_to_trash)
    checks = _analyze_command_inner(command, config, cwd, shell, 0, resolved_trash)
    return _finalize(checks, config, resolved_trash, tool or shell)
