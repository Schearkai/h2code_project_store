"""
# 工具调用求值 / Tool call evaluation

apply_patch/MCP 等工具参数中的路径提取与 evaluate_tool_call 总入口：
覆盖文件、命令、插件管理、MCP、终端/会话/时间线/文档等工具族的守卫决策。
Path extraction for apply_patch/MCP arguments and the evaluate_tool_call
entrypoint covering file, command, plugin manager, MCP and optional tool-family guard decisions.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from .classify import _search_root_check
from .command_analysis import analyze_command
from .command_parser import (
    _add_check,
    _add_read,
    _add_unparseable,
    _add_write,
    _finalize,
)
from .config import read_rm_to_trash
from .constants import (
    _DOCUMENT_TOOLS,
    _PATH_KEYS,
    _READ_HINTS,
    _SAFE_TOOLS,
    _SESSION_READ_TOOLS,
    _TERMINAL_SAFE_TOOLS,
    _TIMELINE_TOOLS,
    _plugin_tool_kind,
)
from .paths import (
    _core_reason,
    _deny_reason,
    _invalid_decision,
    _result,
    _short,
    _valid_config,
    normalize_path,
)


def _parse_patch_ops(patch: str) -> list[dict[str, str]]:
    """# 解析 apply_patch 文件标记。Parse apply_patch file markers."""
    ops: list[dict[str, str]] = []
    pending: str | None = None
    for line in str(patch or "").splitlines():
        match = re.match(r"^\*\*\* Add File:\s*(.+?)\s*$", line)
        if match:
            ops.append({"kind": "write", "path": match.group(1)})
            continue
        match = re.match(r"^\*\*\* Delete File:\s*(.+?)\s*$", line)
        if match:
            ops.append({"kind": "delete", "path": match.group(1)})
            continue
        match = re.match(r"^\*\*\* Update File:\s*(.+?)\s*$", line)
        if match:
            if pending:
                ops.append({"kind": "write", "path": pending})
            pending = match.group(1)
            continue
        match = re.match(r"^\*\*\* Move to:\s*(.+?)\s*$", line)
        if match:
            if pending:
                ops.append({"kind": "delete", "path": pending})
                pending = None
            ops.append({"kind": "write", "path": match.group(1)})
    if pending:
        ops.append({"kind": "write", "path": pending})
    return ops


def _extract_path_values(value: Any, out: list[str]) -> None:
    """# 递归提取路径参数值。Extract path-like values recursively."""
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _extract_path_values(item, out)
    elif isinstance(value, Mapping):
        for key, nested in value.items():
            if key in _PATH_KEYS or str(key).lower().endswith(("path", "file")):
                _extract_path_values(nested, out)


def _extract_mcp_paths(args: Mapping[str, Any]) -> list[str]:
    """# 提取 MCP 参数中的路径。Extract MCP path args."""
    values: list[str] = []
    for key, value in args.items():
        if key in _PATH_KEYS or str(key).lower().endswith(("path", "file")):
            _extract_path_values(value, values)
    return [item for item in values if item]


_PLUGIN_EXTRA_PATH_KEYS = (
    "input",
    "inputs",
    "output",
    "outputs",
    "output_path",
    "outputPath",
    "input_path",
    "inputPath",
    "save_path",
    "savePath",
    "src",
    "dst",
    "filename",
    "file_name",
)


def _extract_plugin_paths(args: Mapping[str, Any]) -> list[str]:
    """# 提取第三方插件工具参数路径（含 input/output/src/dst 等常见键）。Plugin tool path args."""
    values = list(_extract_mcp_paths(args))
    for key in _PLUGIN_EXTRA_PATH_KEYS:
        if key in args:
            extra: list[str] = []
            _extract_path_values(args[key], extra)
            values.extend(extra)
    out: list[str] = []
    for item in values:
        if item and item not in out:
            out.append(item)
    return out


def evaluate_tool_call(
    tool_name: str,
    arguments: Any,
    config: Mapping[str, Any],
    *,
    cwd: str | None = None,
    cwd_known: bool = True,
    rm_to_trash: bool | None = None,
    shell: str = "bash",
) -> dict[str, Any]:
    """# 评估一个 DSH 工具调用（API 预检/单测）。Evaluate a tool call."""
    name = str(tool_name or "")
    role_early = str(config.get("role") or "") if isinstance(config, Mapping) else ""
    if role_early and role_early != "system":
        denied_tools = {
            "run_code",
            "workflow",
            "ralph",
            "list_host",
            "change_host",
            "plugin_manager",
            "plugin_market",
            "enter_worktree",
            "exit_worktree",
        }
        mcp_dev = name.startswith("mcp__") and (
            "h2codedev" in name or "h2code_project_control" in name
        )
        mcp_cua = name.startswith("mcp__cua__")
        if name in denied_tools or name.startswith("terminal_") or mcp_dev or mcp_cua:
            return _finalize(
                [
                    {
                        "decision": "deny",
                        "kind": "read",
                        "rule": "tool-restricted",
                        "reason": _deny_reason(
                            f"role={role_early} tool is not allowed in workspace-only mode: {name}"
                        ),
                    }
                ],
                config,
                bool(rm_to_trash) if rm_to_trash is not None else read_rm_to_trash(config),
                name,
            )
    resolved_trash = read_rm_to_trash(config) if rm_to_trash is None else bool(rm_to_trash)
    if not _valid_config(config):
        return {**_invalid_decision(), "details": [], "rmToTrash": resolved_trash, "tool": name}
    disabled_tools = config.get("disabledTools")
    if isinstance(disabled_tools, list) and name in [str(item) for item in disabled_tools]:
        return {
            "decision": "deny",
            "reason": _deny_reason("tool disabled in h2agent settings: " + name),
            "rule": "disabled-tool",
            "details": [],
            "rmToTrash": resolved_trash,
            "tool": name,
        }
    if arguments is None:
        arguments = {}
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            arguments = "__invalid__"
    if not isinstance(arguments, Mapping):
        checks: list[dict[str, Any]] = []
        _add_unparseable(checks, config, name or "tool")
        return _finalize(checks, config, resolved_trash, name)
    args = dict(arguments)
    effective_cwd = cwd if cwd_known else ""
    checks = []
    role = str(config.get("role"))

    def as_str(key: str) -> str | None:
        value = args.get(key)
        return value if isinstance(value, str) else None

    if name in {"write", "edit"}:
        _add_write(checks, as_str("file_path") or as_str("path"), config, effective_cwd, via=name)
    elif name == "apply_patch":
        ops = _parse_patch_ops(args.get("input") if isinstance(args.get("input"), str) else "")
        if not ops:
            _add_unparseable(checks, config, "apply_patch")
        for op in ops:
            kind = "delete" if op["kind"] == "delete" else "write"
            _add_write(checks, op["path"], config, effective_cwd, via="apply_patch", kind=kind)
    elif name in {"read", "read_image"}:
        _add_read(checks, as_str("file_path") or as_str("path"), config, effective_cwd, via=name)
    elif name == "str_replace_editor":
        target = as_str("path") or as_str("file_path")
        if (as_str("command") or "view") == "view":
            _add_read(checks, target, config, effective_cwd, via=name)
        else:
            _add_write(checks, target, config, effective_cwd, via=name)
    elif name == "glob":
        pattern = as_str("pattern") or ""
        raw_path = as_str("path") or effective_cwd
        if str(config.get("role")) != "system":
            parts = re.split(r"[\\/]", pattern)
            unsafe = (
                pattern.startswith(("/", "~"))
                or "$" in pattern
                or chr(96) in pattern
                or ".." in parts
                or ".h2" in parts
                or ".env" in parts
            )
            if unsafe:
                pattern_label = _short(pattern)
                role_label = config["role"]
                message = "role=" + str(role_label) + " glob pattern escapes allowed search area: "
                message += pattern_label
                checks.append(
                    {
                        "decision": "deny",
                        "kind": "read",
                        "rule": "unsafe-glob",
                        "reason": _deny_reason(message),
                    }
                )
            else:
                norm = normalize_path(raw_path, config=config, cwd=effective_cwd or None)
                root = norm["globParent"] if norm["glob"] else norm["path"]
                _add_check(
                    checks,
                    _search_root_check(
                        root, config, tool="glob", unresolved=norm["unresolved"] or not cwd_known
                    ),
                    "read",
                )
    elif name == "grep":
        raw_path = as_str("path") or effective_cwd
        norm = normalize_path(raw_path, config=config, cwd=effective_cwd or None)
        root = norm["globParent"] if norm["glob"] else norm["path"]
        _add_check(
            checks,
            _search_root_check(
                root, config, tool="grep", unresolved=norm["unresolved"] or not cwd_known
            ),
            "read",
        )
    elif name == "present":
        files = args.get("files")
        if isinstance(files, list):
            for entry in files:
                if isinstance(entry, Mapping) and isinstance(entry.get("path"), str):
                    _add_read(checks, entry["path"], config, effective_cwd, via="present")
    elif name in {"bash", "pwsh"}:
        command = args.get("command")
        if not isinstance(command, str):
            _add_unparseable(checks, config, name)
        else:
            command_shell = "pwsh" if name == "pwsh" else "bash"
            analysis_cwd = effective_cwd or None
            workdir = as_str("workdir")
            if workdir:
                work_norm = normalize_path(workdir, config=config, cwd=effective_cwd or None)
                analysis_cwd = (
                    None
                    if work_norm["unresolved"]
                    else (work_norm["globParent"] if work_norm["glob"] else work_norm["path"])
                )
            result = analyze_command(
                command,
                config,
                cwd=analysis_cwd,
                shell=command_shell,
                rm_to_trash=resolved_trash,
                tool=name,
            )
            result["tool"] = name
            return result
    elif name == "plugin_manager":
        action = as_str("action") or ""
        if str(config.get("role")) != "system":
            message = f"role={config['role']} plugin_manager is restricted"
            checks.append(
                {
                    "decision": "deny",
                    "kind": "write",
                    "rule": "plugin-manager",
                    "reason": _deny_reason(message),
                }
            )
        elif not action.startswith("list_"):
            message = f"role=system plugin_manager action requires approval: {action or 'unknown'}"
            checks.append(
                {
                    "decision": "ask",
                    "kind": "write",
                    "rule": "plugin-manager",
                    "reason": _core_reason(message),
                }
            )
    elif name.startswith("mcp__") and "h2code_project_control" in name:
        if role != "system":
            _add_check(
                checks,
                _result(
                    "deny",
                    _deny_reason(f"role={role} h2code_project_control is restricted"),
                    rule="project-control",
                ),
                "write",
            )
    elif name.startswith("mcp__cua__"):
        if name in {"mcp__cua__cua_get_api_reference", "mcp__cua__cua_reset"}:
            pass  # 只读 API 参考 / 清理持久程序环境；非 system 在入口处已拒绝
        elif role == "system":
            message = f"role=system Computer Use desktop action requires approval: {name}"
            _add_check(checks, _result("ask", _core_reason(message), rule="computer-use"), "write")
        else:
            message = f"role={role} Computer Use tools are restricted: {name}"
            _add_check(checks, _result("deny", _deny_reason(message), rule="computer-use"), "write")
    elif name.startswith("mcp__"):
        paths = _extract_mcp_paths(args)
        read_like = any(hint in name.lower() for hint in _READ_HINTS)
        for target in paths:
            if read_like:
                _add_read(checks, target, config, effective_cwd, via=name)
            else:
                _add_write(checks, target, config, effective_cwd, via=name)
    elif name in {"enter_worktree", "exit_worktree"}:
        if role == "system":
            message = f"role=system {name} changes the session workspace and requires approval"
            _add_check(checks, _result("ask", _core_reason(message), rule="worktree"), "write")
        else:
            _add_check(
                checks,
                _result("deny", _deny_reason(f"role={role} {name} is restricted"), rule="worktree"),
                "write",
            )
    elif name in {"terminal_open", "terminal_send"}:
        if role == "system":
            message = f"role=system {name} controls a persistent PTY and requires approval"
            _add_check(checks, _result("ask", _core_reason(message), rule="terminal"), "write")
        else:
            message = f"role={role} {name} (persistent terminal) is restricted"
            _add_check(checks, _result("deny", _deny_reason(message), rule="terminal"), "write")
    elif name in _TERMINAL_SAFE_TOOLS:
        pass  # owner-scoped terminal read/list/signal/close do not touch files
    elif name == "plugin_market":
        action = as_str("action") or ""
        if role != "system":
            message = f"role={role} plugin_market is restricted"
            _add_check(
                checks, _result("deny", _deny_reason(message), rule="plugin-market"), "write"
            )
        elif not action.startswith("list_"):
            message = f"role=system plugin_market action requires approval: {action or 'unknown'}"
            _add_check(checks, _result("ask", _core_reason(message), rule="plugin-market"), "write")
    elif name == "list_host":
        if role != "system":
            message = f"role={role} list_host is restricted"
            _add_check(checks, _result("deny", _deny_reason(message), rule="exec-host"), "read")
    elif name == "change_host":
        if role == "system":
            message = "role=system change_host switches the execution host and requires approval"
            _add_check(checks, _result("ask", _core_reason(message), rule="exec-host"), "write")
        else:
            message = f"role={role} change_host is restricted"
            _add_check(checks, _result("deny", _deny_reason(message), rule="exec-host"), "write")
    elif name in _SESSION_READ_TOOLS:
        # session search/trace/event read are workspace-authorized by DSH; check any paths.
        for target in _extract_mcp_paths(args):
            _add_read(checks, target, config, effective_cwd, via=name)
    elif name == "session_send_message":
        pass  # message delivery to another authorized session; no filesystem effect
    elif name in _TIMELINE_TOOLS or name == "ralph":
        pass  # session task-tree state / subagent loop; child tool calls guarded separately
    elif name in _DOCUMENT_TOOLS:
        _add_read(checks, as_str("input"), config, effective_cwd, via=name)
    elif name in _SAFE_TOOLS:
        pass
    elif _plugin_tool_kind(name):
        plugin_kind = _plugin_tool_kind(name)
        for target in _extract_mcp_paths(args):
            if plugin_kind == "write":
                _add_write(checks, target, config, effective_cwd, via=name)
            elif plugin_kind == "read":
                _add_read(checks, target, config, effective_cwd, via=name)
    elif _extract_plugin_paths(args):
        # 第三方插件文件类工具（如 epub_import/epub_build）：带路径参数时按写路径守卫
        # （工作区内允许；越界拒绝；核心路径 system 审批），提升市场插件兼容性。
        for target in _extract_plugin_paths(args):
            _add_write(checks, target, config, effective_cwd, via=name)
    else:
        if role == "system":
            message = f"role=system unrecognized tool requires approval: {name or 'unknown'}"
            _add_check(
                checks, _result("ask", _core_reason(message), rule="unknown-tool"), "unknown"
            )
        else:
            message = f"role={role} tool is not covered by h2agent-guard: {name or 'unknown'}"
            _add_check(
                checks, _result("deny", _deny_reason(message), rule="unknown-tool"), "unknown"
            )
    return _finalize(checks, config, resolved_trash, name)
