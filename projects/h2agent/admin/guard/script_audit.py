"""
# 脚本执行静态审查 / Script execution static audit

内联解释器代码拦截、命令包装器剥离、workspace 路径/符号链接越界检查，以及 Python/Node 脚本源码
审查与执行前检查（与 JS 插件行为保持镜像）。
Inline interpreter blocking, wrapper stripping, workspace path/symlink escape checks and static
source audit for Python/Node scripts before execution, mirrored by the JS plugin.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from typing import Any

from .command_parser import _add_check, _add_read
from .paths import (
    _deny_reason,
    _result,
    _short,
    in_own_skills,
    is_under,
    normalize_path,
    own_skills_root,
)

_INTERPRETER_BASES = frozenset(
    {
        "python",
        "python3",
        "node",
        "nodejs",
        "perl",
        "ruby",
        "php",
        "deno",
        "bun",
    }
)
_SHELL_BASES = frozenset({"bash", "sh", "zsh", "fish", "dash", "ksh", "pwsh", "powershell"})
_INLINE_FLAGS = frozenset({"-c", "-e", "--eval", "-p", "--print", "-r", "eval", "-"})
_SCRIPT_VALUE_OPTS = frozenset(
    {"-W", "-X", "-Q", "-m", "--module", "-r", "--require", "-I", "-d", "-F", "--config", "-f"}
)
_WRAPPER_BASES = frozenset(
    {
        "sudo",
        "doas",
        "env",
        "command",
        "exec",
        "nohup",
        "time",
        "nice",
        "ionice",
        "stdbuf",
        "caffeinate",
        "timeout",
    }
)
_BS = chr(92)
_INLINE_CODE_RE = re.compile(
    "(?i)(?:python[0-9.]*|node(?:js)?|perl|ruby|php|deno|bun)"
    + "[^;&|]*?(?:"
    + _BS + "s(?:-[A-Za-z]*[cepr]|--eval|--print|eval)(?![A-Za-z])"
    + "|" + _BS + "s-" + _BS + "s"
    + "|" + _BS + "s-$"
    + "|" + _BS + "s<<)"
)


def _inline_code_checks(command: str, config: Mapping[str, Any]) -> list[dict[str, Any]]:
    """# 非 system 禁止内联解释器代码（可绕过路径静态检查）。Deny inline interpreter code."""
    if str(config.get("role")) == "system":
        return []
    if not _INLINE_CODE_RE.search(str(command or "")):
        return []
    role = config["role"]
    return [
        _result(
            "deny",
            _deny_reason(f"role={role} inline interpreter code is forbidden"),
            rule="inline-code",
        )
    ]


def _strip_cmd_wrappers(words: Sequence[str]) -> list[str]:
    """# 去掉 env 赋值/包装命令，定位真实命令。Strip env assignments and wrappers."""
    out = list(words)
    while out:
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", out[0]):
            out = out[1:]
            continue
        base = os.path.basename(out[0])
        if base in _WRAPPER_BASES:
            out = out[1:]
            while out and out[0].startswith("-"):
                if out[0] == "--":
                    out = out[1:]
                    break
                out = out[1:]
            continue
        break
    return out


_SCRIPT_FORBIDDEN = (
    "..",
    "~",
    "$HOME",
    "$" + "{HOME}",
    "%USERPROFILE%",
    "expanduser",
    "Path.home",
    "os.homedir",
    "homedir(",
    "os.environ",
    "getenv",
    "process.env",
    "subprocess",
    "os.system",
    "os.popen",
    "Popen",
    "os.spawn",
    "os.exec",
    "child_process",
    "execSync",
    "spawnSync",
    "eval(",
    "exec(",
    "new Function",
    "vm.",
    "ctypes",
    "pty.",
    "__import__",
    "importlib",
    "sys.path",
    "chdir",
    "symlink",
    "os.link",
    "linkSync",
    "tempfile",
    "os.tmpdir",
    "process.chdir",
    "file:/",
)
_DANGEROUS_SCAN = (
    "os.remove",
    "os.unlink",
    "os.rmdir",
    "os.removedirs",
    "os.walk",
    "os.listdir",
    "os.scandir",
    "shutil.rmtree",
    "shutil.move",
    "shutil.copy",
    "shutil.copytree",
    "glob.",
    "rglob",
    "iterdir",
    "unlink(",
    "rmdir(",
    "write_text",
    "write_bytes",
    "open(",
    "rmSync",
    "rmdirSync",
    "unlinkSync",
    "readdir",
    "readdirSync",
    "globSync",
    "fs.rm",
    "fs.unlink",
    "fs.writeFile",
    "fs.appendFile",
    "fs.rename",
    "fs.copyFile",
)
_PYTHON_SCRIPT_BASES = frozenset({"python", "python3", "pypy", "pypy3", "node", "nodejs", "bun"})


def _workspace_token_escape(token: str, config: Mapping[str, Any]) -> str:
    """# 非 system 单个命令 token 是否越出 workspace/自有技能目录。Check one token for path escape."""
    text = str(token or "")
    if not text or text in {"-", "/dev/null", "/dev/stdout", "/dev/stderr", "/dev/zero"}:
        return ""
    if text.startswith("/dev/fd/"):
        return ""
    if ".." in text:
        return "parent traversal"
    if "~" in text or "$HOME" in text or ("$" + "{HOME}") in text or "%USERPROFILE%" in text:
        return "home/env path"
    if "file:/" in text:
        return "file URL"
    ws_root = str(config["workspaceRoot"])
    allow_skills = not text.startswith("-")
    pieces = [text]
    for sep in ("=", ":", ","):
        pieces = [part for piece in pieces for part in piece.split(sep)]
    for piece in pieces:
        piece = piece.strip(chr(39) + chr(34) + "()[]{}")
        if not piece or piece.startswith("//") or "://" in piece:
            continue
        if piece.startswith("/"):
            norm = os.path.realpath(piece)
            if (
                is_under(norm, os.path.realpath(ws_root), config)
                or norm.startswith("/dev/")
                or (allow_skills and in_own_skills(norm, config))
            ):
                continue
            return "absolute path outside workspace"
    if text.startswith("-") and "/" in text and "=" not in text:
        pos = text.find("/")
        if pos > 0 and text[pos : pos + 2] != "//":
            norm = os.path.realpath(text[pos:])
            if not is_under(norm, os.path.realpath(ws_root), config) and not norm.startswith(
                "/dev/"
            ):
                return "option path outside workspace"
    return ""


def _workspace_token_checks(
    words: Sequence[str],
    redirs: Sequence[Any],
    config: Mapping[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    """# 非 system 命令参数/重定向不得包含越界路径或 ~/$HOME/..。Token path confinement."""
    if str(config.get("role")) == "system":
        return
    tokens = list(words[1:])
    for _op, target in redirs:
        if target:
            tokens.append(str(target))
    for token in tokens:
        reason = _workspace_token_escape(token, config)
        if reason:
            _add_check(
                checks,
                _result(
                    "deny",
                    _deny_reason(
                        f"role={config['role']} {reason} is forbidden: {_short(token)}"
                    ),
                    rule="workspace-only",
                ),
                "read",
            )
            return


def _workspace_symlink_escape(config: Mapping[str, Any]) -> str:
    """# 检查 workspace 内是否存在指向外部的符号链接。Detect escaping workspace symlinks."""
    ws_root = str(config["workspaceRoot"])
    seen = 0
    try:
        for root, dirs, files in os.walk(ws_root, followlinks=False):
            for name in list(dirs) + list(files):
                path = os.path.join(root, name)
                seen += 1
                if seen > 5000:
                    return ""
                if os.path.islink(path):
                    target = os.path.realpath(path)
                    if not is_under(target, ws_root, config):
                        return path
    except OSError:
        return ""
    return ""


def _own_skills_symlink_escape(config: Mapping[str, Any]) -> str:
    """# 检查自有技能目录中指向允许范围外的符号链接。Detect escaping symlinks in own skills."""
    root = own_skills_root(config)
    if not root:
        return ""
    ws_root = os.path.realpath(str(config["workspaceRoot"]))
    seen = 0
    try:
        for base, dirs, files in os.walk(root, followlinks=False):
            for name in list(dirs) + list(files):
                path = os.path.join(base, name)
                seen += 1
                if seen > 5000:
                    return ""
                if os.path.islink(path):
                    target = os.path.realpath(path)
                    if not (
                        is_under(target, ws_root, config)
                        or is_under(target, root, config)
                    ):
                        return path
    except OSError:
        return ""
    return ""


def _script_abs_literal_escape(source: str, config: Mapping[str, Any]) -> str:
    """# 脚本中的绝对路径字面量是否指向 workspace 外。Absolute path literal escape."""
    ws_root = str(config["workspaceRoot"])
    for quote in (chr(39), chr(34)):
        index = 0
        while True:
            at = source.find(quote + "/", index)
            if at < 0:
                break
            end_at = source.find(quote, at + 1)
            path = source[at + 1 : end_at if end_at > 0 else len(source)]
            index = at + 2
            norm = os.path.realpath(path)
            if is_under(norm, os.path.realpath(ws_root), config) or norm.startswith("/dev/"):
                continue
            return path
    return ""


def _audit_script_source(source: str, config: Mapping[str, Any]) -> list[str]:
    """# 审查 Python/Node 脚本：禁止越界路径、HOME/env、子进程、动态执行、symlink。Audit code source."""
    errors: list[str] = []
    escaping = _workspace_symlink_escape(config)
    if escaping:
        errors.append("workspace contains symlink escaping workspace: " + _short(escaping))
    for marker in _SCRIPT_FORBIDDEN:
        if marker in source:
            errors.append("forbidden construct " + marker)
            break
    absolute = _script_abs_literal_escape(source, config)
    if absolute:
        errors.append("absolute path outside workspace: " + _short(absolute))
    if any(marker in source for marker in _DANGEROUS_SCAN) and any(
        marker in source for marker in ("input(", "sys.stdin", "readline(", "process.stdin")
    ):
        errors.append("delete/scan script reads interactive input")
    return errors


def _audit_workspace_script(
    script: str,
    config: Mapping[str, Any],
    cwd: str | None,
    checks: list[dict[str, Any]],
) -> None:
    """# 执行前审查 workspace 或自有技能目录内脚本；拒绝越界/危险构造。Audit script files."""
    ws_root = str(config["workspaceRoot"])
    norm = normalize_path(script, config=config, cwd=cwd)
    if norm["unresolved"]:
        _add_check(
            checks,
            _result("deny", _deny_reason("script path cannot be resolved"), rule="script-audit"),
            "read",
        )
        return
    abs_path = norm["globParent"] if norm["glob"] else norm["path"]
    skill_script = in_own_skills(abs_path, config)
    if not is_under(abs_path, ws_root, config) and not skill_script:
        return
    if skill_script:
        escaping = _own_skills_symlink_escape(config)
        if escaping:
            _add_check(
                checks,
                _result(
                    "deny",
                    _deny_reason(
                        f"own skills contains symlink escaping allowed roots: {_short(escaping)}"
                    ),
                    rule="script-audit",
                ),
                "read",
            )
            return
    try:
        if os.path.getsize(abs_path) > 1024 * 1024:
            raise ValueError("script too large")
        with open(abs_path, encoding="utf-8", errors="replace") as handle:
            source = handle.read()
    except Exception:  # noqa: BLE001 - unreadable script fails closed
        _add_check(
            checks,
            _result(
                "deny",
                _deny_reason(f"script audit unreadable: {_short(abs_path)}"),
                rule="script-audit",
            ),
            "read",
        )
        return
    for error in _audit_script_source(source, config):
        _add_check(
            checks,
            _result(
                "deny",
                _deny_reason(f"script audit denied ({error}): {_short(abs_path)}"),
                rule="script-audit",
            ),
            "read",
        )
        return


def _script_exec_checks(
    words: Sequence[str],
    config: Mapping[str, Any],
    checks: list[dict[str, Any]],
    prev_cwd: str | None,
    cwd_state: Mapping[str, Any],
) -> None:
    """# 非 system 脚本/内联执行与 cd 读边界审查。Guard script execution for non-system."""
    role = str(config.get("role"))
    if role == "system":
        return
    cleaned = _strip_cmd_wrappers(words)
    if not cleaned:
        return
    base = os.path.basename(cleaned[0]).lower()
    args = cleaned[1:]
    cur_cwd = cwd_state.get("cwd") if cwd_state.get("known") else None
    if base in {"cd", "pushd"}:
        target = ""
        for arg in args:
            if arg.startswith("-") and arg != "-":
                continue
            target = arg
            break
        if target and target != "-":
            _add_read(checks, target, config, prev_cwd, via="cd")
        return
    if base in _INTERPRETER_BASES or base.startswith("python"):
        if any(arg in _INLINE_FLAGS for arg in args):
            return
        if base not in _PYTHON_SCRIPT_BASES:
            if any(not arg.startswith("-") for arg in args):
                _add_check(
                    checks,
                    _result(
                        "deny",
                        _deny_reason(f"role={role} interpreter {base} is not allowed"),
                        rule="script-audit",
                    ),
                    "read",
                )
            return
        index = 0
        while index < len(args):
            arg = args[index]
            if arg in {"-m", "--module"}:
                _add_check(
                    checks,
                    _result(
                        "deny",
                        _deny_reason(
                            f"role={role} interpreter module mode is forbidden: {base} -m"
                        ),
                        rule="script-audit",
                    ),
                    "read",
                )
                return
            if arg.startswith("-") and arg != "-":
                if arg in _SCRIPT_VALUE_OPTS:
                    index += 2
                else:
                    index += 1
                continue
            break
        if index >= len(args):
            return
        script = args[index]
        if not script or script == "-":
            return
        _add_read(checks, script, config, cur_cwd, via="script")
        _audit_workspace_script(script, config, cur_cwd, checks)
        return
    if base in _SHELL_BASES:
        inline_shell = any(
            arg in {"-c", "-Command", "-command"}
            or (arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:])
            for arg in args
        )
        if inline_shell:
            return
        for arg in args:
            if arg.startswith("-") and arg != "-":
                continue
            if arg != "-":
                _add_read(checks, arg, config, cur_cwd, via="script")
                _add_check(
                    checks,
                    _result(
                        "deny",
                        _deny_reason(
                            f"role={role} shell script files are not allowed; "
                            f"use bash -c or audited python/node scripts: {_short(arg)}"
                        ),
                        rule="script-audit",
                    ),
                    "read",
                )
                return
        return
    if "/" in cleaned[0] or cleaned[0].startswith("."):
        _add_read(checks, cleaned[0], config, cur_cwd, via="exec")
