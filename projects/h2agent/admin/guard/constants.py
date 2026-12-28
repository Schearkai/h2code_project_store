"""
# 守卫常量与工具分类 / Guard constants and tool sets

h2agent-guard 共享常量：角色、核心/拒绝前缀、配置版本、默认回收站策略、受保护/敏感路径名、
命令与守卫限制，以及只读/会话/时间线/文档/Ops/终端工具集合；与 JS 插件规则保持镜像一致。
Shared constants for h2agent-guard: roles, prefixes, config version, protected/sensitive names,
limits and tool sets mirrored by the dsh/plugins/h2agent-guard JS plugin.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

ROLES = ("system", "admin", "developer", "user")
CORE_PREFIX = "h2agent-guard:core: "
DENIED_PREFIX = "h2agent-guard:denied: "
DENIED_INFO = {"name": "H2AgentGuardDenied", "code": "H2AGENT_GUARD_DENIED"}
CONFIG_VERSION = 1
DEFAULT_RM_TO_TRASH = True
PROTECTED_ROOT_NAMES = ("users", "sessions", "workspace", "uploads", "trash", "automations")
SENSITIVE_READ_NAMES = (".env", ".env.local", "h2agent.sqlite3", "logs", "cache")
_GLOB_CHARS = "*?["
_MAX_COMMAND = 20000
_MAX_REASON = 420
_MAX_DEPTH = 3

_PATH_KEYS = (
    "path",
    "file_path",
    "filePath",
    "filepath",
    "file",
    "files",
    "paths",
    "dir",
    "directory",
    "root",
    "cwd",
    "target",
    "targets",
    "dest",
    "destination",
    "source",
    "sources",
    "output",
    "out",
)
_READ_HINTS = (
    "read",
    "get",
    "list",
    "search",
    "find",
    "info",
    "inspect",
    "show",
    "query",
    "status",
    "check",
    "guide",
    "docs",
    "describe",
    "view",
)
# 只读/非文件类工具：显式放行，不触发未知工具 fail-closed。
_SAFE_TOOLS = frozenset(
    {
        "ai_skill_index",
        "ask_user_question",
        "cordis_inspect",
        "create_goal",
        "get_goal",
        "job_kill",
        "job_list",
        "job_output",
        "learning_learn_now",
        "list_agents",
        "list_subagent_models",
        "load_workspace_dependencies",
        "memory_remember",
        "memory_search",
        "run_code",
        "schedule_create",
        "schedule_edit",
        "schedule_list",
        "schedule_view",
        "send_message",
        "skill",
        "subagent",
        "subagent_fork",
        "subagent_process",
        "team_task_create",
        "team_task_get",
        "team_task_list",
        "team_task_update",
        "todo_write",
        "update_goal",
        "wait_agent",
        "web_fetch",
        "web_search",
        "workflow",
    }
)
_SESSION_READ_TOOLS = frozenset(
    {
        "session_search",
        "session_event_search",
        "session_trace",
        "session_event_trace",
        "session_event_read",
    }
)
_TIMELINE_TOOLS = frozenset(
    {"timeline_tree", "timeline_tasks", "timeline_pull", "timeline_read", "timeline_reply"}
)
_DOCUMENT_TOOLS = frozenset({"document_render", "document_convert", "document_recalculate"})
_TERMINAL_SAFE_TOOLS = frozenset(
    {"terminal_read", "terminal_list", "terminal_signal", "terminal_close"}
)
# 第三方插件工具（当前主要适配 dsh-ops 的 ops_* 文件工具）：读/写/元数据分类，
# 沿用路径守卫；ops_bash/ops_remove/ops_batch 等未覆盖工具仍走未知工具策略（system 审批 / 非 system 拒绝）。
_OPS_READ_TOOLS = frozenset(
    {
        "read_files",
        "inspect_local_file",
        "read_table",
        "read_docx",
        "read_pdf",
        "diff",
        "stat",
        "grep",
        "glob",
    }
)
_OPS_WRITE_TOOLS = frozenset({"write_file", "edit_file", "replace", "copy", "move"})
_OPS_SAFE_TOOLS = frozenset({"result", "discover_tools"})


def _plugin_tool_kind(name: str) -> str:
    """# 判断插件工具策略：ops 读/写/元数据，或只读命名启发式；未知返回空。Plugin tool policy kind."""
    lower = str(name or "").lower()
    if lower.startswith("ops_"):
        base = lower[4:]
        if base in _OPS_READ_TOOLS:
            return "read"
        if base in _OPS_WRITE_TOOLS:
            return "write"
        if base in _OPS_SAFE_TOOLS:
            return "safe"
        return ""
    if any(hint in lower for hint in _READ_HINTS):
        return "read"
    return ""
