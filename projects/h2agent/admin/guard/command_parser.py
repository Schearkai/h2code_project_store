"""
# 命令解析与检查累积 / Command parsing and check accumulation

shell/PowerShell 命令的 heredoc/命令替换剥离、词法与段解析、重定向检查，以及拒绝/审批检查累积与
最终决策汇总；为各命令分析器与工具求值提供统一管道。
Heredoc/substitution stripping, tokenization, segment/redirect parsing, check accumulation and
final decision aggregation used by command analyzers and tool evaluation.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import fnmatch
import os
import re
from collections.abc import Mapping, Sequence
from typing import Any

from .classify import _search_root_check, classify_read, classify_write
from .constants import CORE_PREFIX, DENIED_PREFIX
from .paths import (
    _affects_core,
    _cmp,
    _core_reason,
    _deny_reason,
    _in_scope,
    _result,
    _short,
    is_under,
    normalize_path,
)


def _strip_heredocs(command: str) -> str:
    """# 去掉 heredoc 正文。Strip heredoc bodies."""
    lines = command.splitlines()
    kept: list[str] = []
    index = 0
    pattern = re.compile(r"(?<!<)<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
    while index < len(lines):
        line = lines[index]
        kept.append(line)
        index += 1
        for match in pattern.finditer(line):
            delimiter = match.group(2)
            while index < len(lines) and lines[index].strip() != delimiter:
                index += 1
            if index < len(lines):
                index += 1
    return "\n".join(kept)


def _extract_substitutions(command: str) -> list[str]:
    """# 提取 $() 与反引号命令替换。Extract command substitutions."""
    results: list[str] = []
    index = 0
    tick = chr(96)
    while index < len(command):
        if command.startswith("$(", index) and not command.startswith("$((", index):
            cursor = index + 2
            depth = 1
            quote = ""
            while cursor < len(command) and depth > 0:
                current = command[cursor]
                if quote:
                    if current == quote:
                        quote = ""
                    elif current == "\\" and quote == '"':
                        cursor += 1
                elif current in {"'", '"'}:
                    quote = current
                elif current == "\\":
                    cursor += 1
                elif current == "(":
                    depth += 1
                elif current == ")":
                    depth -= 1
                cursor += 1
            if depth == 0:
                results.append(command[index + 2 : cursor - 1])
                index = cursor
                continue
            results.append(command[index + 2 :])
            break
        if command[index] == tick:
            cursor = index + 1
            while cursor < len(command):
                if command[cursor] == tick and command[cursor - 1] != "\\":
                    break
                cursor += 1
            if cursor < len(command):
                results.append(command[index + 1 : cursor])
                index = cursor + 1
                continue
            results.append(command[index + 1 :])
            break
        index += 1
    return results


def _read_redirection(
    command: str, index: int, tokens: list[tuple[Any, ...]], fd: int | None
) -> int:
    """# 读取重定向操作符。Read one redirection token."""
    for operator, size in (
        ("<<<", 3),
        ("<<-", 3),
        ("<<", 2),
        ("<>", 2),
        (">>", 2),
        (">|", 2),
        (">&", 2),
        ("<&", 2),
    ):
        if command.startswith(operator, index):
            tokens.append(("r", operator, fd))
            return index + size
    tokens.append(("r", ">" if command[index] == ">" else "<", fd))
    return index + 1


def _tokenize(command: str) -> list[tuple[Any, ...]]:
    """# shell 词法：引号/转义/重定向/控制符。Tokenize POSIX-like commands."""
    tokens: list[tuple[Any, ...]] = []
    word: list[str] = []
    started = False
    index = 0
    length = len(command)

    def flush() -> None:
        nonlocal word, started
        if started:
            tokens.append(("w", "".join(word)))
            word = []
            started = False

    while index < length:
        char = command[index]
        if char in " \t\r":
            flush()
            index += 1
            continue
        if char == "\n":
            flush()
            tokens.append(("op", "\n"))
            index += 1
            continue
        if char == "#" and not started:
            while index < length and command[index] != "\n":
                index += 1
            continue
        if char == "\\" and index + 1 < length:
            if command[index + 1] == "\n":
                index += 2
                continue
            word.append(command[index + 1])
            started = True
            index += 2
            continue
        if char in {"'", '"'}:
            quote = char
            index += 1
            started = True
            while index < length and command[index] != quote:
                if command[index] == "\\" and quote == '"' and index + 1 < length:
                    word.append(command[index + 1])
                    index += 2
                    continue
                word.append(command[index])
                index += 1
            if index < length:
                index += 1
            continue
        if char in "<>" and started and all(item.isdigit() for item in word):
            fd = int("".join(word))
            word = []
            started = False
            index = _read_redirection(command, index, tokens, fd)
            continue
        if char in "<>":
            flush()
            index = _read_redirection(command, index, tokens, None)
            continue
        if char == "&":
            if command.startswith("&&", index):
                flush()
                tokens.append(("op", "&&"))
                index += 2
                continue
            if command.startswith("&>>", index):
                flush()
                tokens.append(("r", "&>>", None))
                index += 3
                continue
            if command.startswith("&>", index):
                flush()
                tokens.append(("r", "&>", None))
                index += 2
                continue
            flush()
            tokens.append(("op", "&"))
            index += 1
            continue
        if char == "|":
            flush()
            if command.startswith("||", index):
                tokens.append(("op", "||"))
                index += 2
            else:
                tokens.append(("op", "|"))
                index += 1
            continue
        if char in {";", "(", ")"}:
            flush()
            tokens.append(("op", char))
            index += 1
            continue
        word.append(char)
        started = True
        index += 1
    flush()
    return tokens


def _parse_segments(
    tokens: list[tuple[Any, ...]],
) -> list[tuple[list[str], list[tuple[str, str | None]], str]]:
    """# 拆分为简单命令段与括号标记。Split tokens into command segments."""
    segments: list[tuple[list[str], list[tuple[str, str | None]], str]] = []
    words: list[str] = []
    redirs: list[tuple[str, str | None]] = []
    index = 0

    def finish(marker: str = "") -> None:
        nonlocal words, redirs
        if words or redirs or marker:
            segments.append((words, redirs, marker))
        words = []
        redirs = []

    while index < len(tokens):
        token = tokens[index]
        if token[0] == "op":
            operator = token[1]
            if operator in {";", "&&", "||", "|", "&", "\n"}:
                finish()
            elif operator in {"(", ")"}:
                finish()
                finish(operator)
            index += 1
            continue
        if token[0] == "r":
            operator = token[1]
            target = None
            if index + 1 < len(tokens) and tokens[index + 1][0] == "w":
                target = tokens[index + 1][1]
                index += 2
            else:
                index += 1
            redirs.append((operator, target))
            continue
        words.append(token[1])
        index += 1
    finish()
    return segments


def _add_check(checks: list[dict[str, Any]], result: Mapping[str, Any], kind: str) -> None:
    """# 记录非 allow 检查。Record non-allow check."""
    if result.get("decision") == "allow":
        return
    item: dict[str, Any] = {
        "decision": result.get("decision"),
        "kind": kind,
        "rule": result.get("rule", ""),
        "reason": result.get("reason", ""),
    }
    target = result.get("resolved") or result.get("path")
    if target:
        item["path"] = target
    checks.append(item)


def _add_unparseable(checks: list[dict[str, Any]], config: Mapping[str, Any], via: str) -> None:
    """# 不可解析写/删命令 fail-closed。Fail-closed for unparseable writes."""
    role = str(config.get("role"))
    message = f"role={role} cannot safely parse write/delete command {via}"
    if role == "system":
        _add_check(
            checks, _result("ask", _core_reason(message), rule="unparseable-write"), "unparseable"
        )
    else:
        _add_check(
            checks, _result("deny", _deny_reason(message), rule="unparseable-write"), "unparseable"
        )


def _add_write(
    checks: list[dict[str, Any]],
    raw: str | None,
    config: Mapping[str, Any],
    cwd: str | None,
    via: str,
    *,
    kind: str = "write",
) -> None:
    """# 检查普通写目标。Check one write target."""
    if raw is None:
        role = str(config.get("role"))
        message = f"role={role} cannot resolve write target for {via}"
        if role == "system":
            _add_check(checks, _result("ask", _core_reason(message), rule="unresolved-write"), kind)
        else:
            _add_check(
                checks, _result("deny", _deny_reason(message), rule="unresolved-write"), kind
            )
        return
    _add_check(checks, classify_write(raw, config, cwd=cwd, tool=via), kind)


def _add_bypass_delete(
    checks: list[dict[str, Any]],
    targets: Sequence[str | None],
    config: Mapping[str, Any],
    cwd: str | None,
    via: str,
    *,
    unknown: bool = False,
) -> None:
    """# 绕过删除规则：非 system 拒绝，system 核心/越界 ask。Bypass delete."""
    role = str(config.get("role"))
    clean = [item for item in targets if item is not None]
    if not clean and not unknown:
        return
    summary = ", ".join(_short(item, 80) for item in clean[:3])
    if len(clean) > 3:
        summary += f" (+{len(clean) - 3} more)"
    if role != "system":
        message = f"role={role} bypass delete is forbidden ({via}): {summary or 'unknown target'}"
        _add_check(checks, _result("deny", _deny_reason(message), rule="bypass-delete"), "delete")
        return
    if unknown or not clean:
        message = (
            f"role=system bypass delete requires approval ({via}): {summary or 'unknown target'}"
        )
        _add_check(checks, _result("ask", _core_reason(message), rule="bypass-delete"), "delete")
        return
    resolved: list[str] = []
    unresolved = False
    for raw in clean:
        norm = normalize_path(raw, config=config, cwd=cwd)
        if norm["unresolved"]:
            unresolved = True
            break
        resolved.append(norm["globParent"] if norm["glob"] else norm["path"])
    if unresolved:
        message = f"role=system bypass delete requires approval ({via}): {summary}"
        _add_check(checks, _result("ask", _core_reason(message), rule="bypass-delete"), "delete")
        return
    core = [item for item in resolved if _affects_core(item, config)]
    outside = [item for item in resolved if not _in_scope(item, config, cwd)]
    if core or outside:
        where = f" core={_short(core[0])}" if core else f" outside-scope={_short(outside[0])}"
        message = f"role=system bypass delete requires approval ({via}):{where}"
        _add_check(checks, _result("ask", _core_reason(message), rule="bypass-delete"), "delete")


def _glob_read_guard(norm: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any] | None:
    """# 通配读可能命中隐藏 .h2 时的兜底。Glob read guard."""
    role = str(config.get("role"))
    if role == "system" or not norm.get("glob"):
        return None
    home = str(config.get("homeDir") or "")
    target = str(norm.get("globParent") or "")
    pattern = str(norm.get("path") or "")
    if (
        not home
        or not target
        or not (_cmp(target, config) == _cmp(home, config) or is_under(home, target, config))
    ):
        return None
    for segment in pattern.split(os.sep):
        if not segment:
            continue
        for name in (".h2", ".env", ".env.local", "h2agent.sqlite3"):
            if fnmatch.fnmatchcase(name, segment):
                message = f"role={role} glob pattern may access private .h2 data: {_short(pattern)}"
                return _result("deny", _deny_reason(message), rule="private-glob", path=pattern)
    return None


def _unsafe_glob_pattern(pattern: str) -> bool:
    """# 非 system 通配模式越界判定。Unsafe glob pattern check for non-system."""
    text = str(pattern or "")
    if not text:
        return False
    if text.startswith(("/", "~")) or "$" in text or chr(96) in text:
        return True
    parts = re.split(r"[\\/]", text)
    return ".." in parts or ".h2" in parts or ".env" in parts


def _add_read(
    checks: list[dict[str, Any]],
    raw: str | None,
    config: Mapping[str, Any],
    cwd: str | None,
    via: str,
    *,
    recursive: bool = False,
) -> None:
    """# 检查读目标或递归搜索根。Check read target or search root."""
    role = str(config.get("role"))
    if raw is None:
        if role != "system":
            message = f"role={role} cannot resolve read target for {via}"
            _add_check(
                checks, _result("deny", _deny_reason(message), rule="unresolved-read"), "read"
            )
        return
    norm = normalize_path(raw, config=config, cwd=cwd)
    if recursive:
        root = norm["globParent"] if norm["glob"] else norm["path"]
        _add_check(
            checks,
            _search_root_check(root, config, tool=via, unresolved=norm["unresolved"]),
            "read",
        )
        return
    if role != "system" and norm["glob"]:
        hidden = _glob_read_guard(norm, config)
        if hidden is not None:
            _add_check(checks, hidden, "read")
            return
    _add_check(checks, classify_read(raw, config, cwd=cwd, tool=via), "read")


def _finalize(
    checks: list[dict[str, Any]],
    config: Mapping[str, Any],
    rm_to_trash: bool,
    tool: str,
) -> dict[str, Any]:
    """# 汇总决策：deny 优先；system 的 ask 次之。Aggregate checks fail-closed."""
    role = str(config.get("role"))
    denied = [item for item in checks if item.get("decision") == "deny"]
    asked = [item for item in checks if item.get("decision") == "ask"]
    if denied:
        selected = denied[0]
        return {
            "decision": "deny",
            "reason": selected.get("reason", ""),
            "rule": selected.get("rule", ""),
            "details": checks,
            "rmToTrash": rm_to_trash,
            "tool": tool,
        }
    if asked:
        selected = asked[0]
        if role != "system":
            reason = str(selected.get("reason", ""))
            if reason.startswith(CORE_PREFIX):
                reason = DENIED_PREFIX + reason[len(CORE_PREFIX) :]
            return {
                "decision": "deny",
                "reason": reason,
                "rule": selected.get("rule", ""),
                "details": checks,
                "rmToTrash": rm_to_trash,
                "tool": tool,
            }
        return {
            "decision": "ask",
            "reason": selected.get("reason", ""),
            "rule": selected.get("rule", ""),
            "details": checks,
            "rmToTrash": rm_to_trash,
            "tool": tool,
        }
    return {
        "decision": "allow",
        "reason": "",
        "rule": "",
        "details": [],
        "rmToTrash": rm_to_trash,
        "tool": tool,
    }
