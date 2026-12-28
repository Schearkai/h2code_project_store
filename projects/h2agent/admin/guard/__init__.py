"""
# h2agent 守卫策略与配置 / h2agent guard policy and config

h2agent-guard 的 Python 策略镜像与配置构建器：供 home.py/bridge.py 生成守卫配置、API 预检与单测使用，
不依赖 DSH SDK。规则与 dsh/plugins/h2agent-guard/lib/index.js 保持一致：
- 角色写矩阵：user/developer 仅 .h2/workspace/<user>/**；admin 仅自己的 .h2/workspace/<admin>/** 与
  project/**（sys/example/h2agent 除外）；system 除核心清单需 ask 外放行。
- 核心清单：h2code/**、init.py、tests/**、docs/**、LICENSE、NOTICE、pyproject.toml、README.md、
  .gitignore、project/sys/**、project/example/**、project/h2agent/**（.h2/** 除外）、.git/**。
- 非 system 写核心/越界/绕过删除/git 写一律 deny；非 system 读其他用户 .h2 私有目录与敏感文件 deny。
- 命令分析覆盖 rm、mv、cp、tee、重定向、sed -i、find -delete、git 写/读、常见绕过模式与内联脚本；
  无法可靠解析的破坏性写操作 fail-closed；任意脚本/未识别命令无法完全拦截（文档已知限制）。
- 工具覆盖：文件/命令/plugin_manager/MCP 及可选工具族（terminal_*、
  worktree、ralph、session_*、timeline_*、plugin_market、list_host/change_host、document_*）；
  未知工具 fail-closed（system ask、非 system deny）；disabledTools 一律 deny。
- 守卫配置由 H2AGENT_GUARD_CONFIG 指向的 JSON 文件提供；设置变更每次 pre-execute 重新读取。
Python policy mirror/config builder for the h2agent-guard plugin; stdlib only, no DSH SDK import.
It is
shared by config generation, preflight checks and unit tests; the JS plugin mirrors path/command
rules.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

# 显式重导出全部历史公开/私有名称（含私有辅助函数），供调用方与单测按属性访问。
# ruff: noqa: F401

from __future__ import annotations

import fnmatch
import json
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .classify import (
    _other_user_decision,
    _own_private,
    _search_root_check,
    _sensitive_read,
    classify_read,
    classify_write,
)
from .command_analysis import (
    _analyze_command_inner,
    _analyze_find,
    _analyze_words,
    _find_roots,
    _handle_xargs,
    analyze_command,
)
from .command_analyzers import (
    _add_redirect_check,
    _analyze_awk,
    _analyze_copy_move,
    _analyze_inline,
    _analyze_ps,
    _analyze_read_cmd,
    _analyze_sed,
    _apply_cd,
    _inline_danger,
    _inline_private,
    _parse_cmv,
    _parse_ps_args,
    _parse_rm,
    _power_shell_cmdlet,
)
from .command_git import (
    _GIT_LOCAL_SAFE,
    _GIT_READ,
    _GIT_WRITE,
    _analyze_git,
    _git_kind,
)
from .command_parser import (
    _add_bypass_delete,
    _add_check,
    _add_read,
    _add_unparseable,
    _add_write,
    _extract_substitutions,
    _finalize,
    _glob_read_guard,
    _parse_segments,
    _read_redirection,
    _strip_heredocs,
    _tokenize,
    _unsafe_glob_pattern,
)
from .config import (
    _abs_path,
    _ctx_root,
    _path_list,
    _read_settings,
    _setting_rm_to_trash,
    build_guard_config,
    read_rm_to_trash,
    write_guard_config,
)
from .constants import (
    _DOCUMENT_TOOLS,
    _GLOB_CHARS,
    _MAX_COMMAND,
    _MAX_DEPTH,
    _MAX_REASON,
    _PATH_KEYS,
    _READ_HINTS,
    _SAFE_TOOLS,
    _SESSION_READ_TOOLS,
    _TERMINAL_SAFE_TOOLS,
    _TIMELINE_TOOLS,
    CONFIG_VERSION,
    CORE_PREFIX,
    DEFAULT_RM_TO_TRASH,
    DENIED_INFO,
    DENIED_PREFIX,
    PROTECTED_ROOT_NAMES,
    ROLES,
    SENSITIVE_READ_NAMES,
)
from .paths import (
    _affects_core,
    _cmp,
    _core_reason,
    _deny_reason,
    _expand_vars,
    _glob_parent,
    _in_scope,
    _invalid_decision,
    _is_core,
    _is_forbidden,
    _is_strictly_under,
    _resolve_lenient,
    _result,
    _short,
    _valid_config,
    is_under,
    normalize_path,
)
from .script_audit import (
    _BS,
    _DANGEROUS_SCAN,
    _INLINE_CODE_RE,
    _INLINE_FLAGS,
    _INTERPRETER_BASES,
    _PYTHON_SCRIPT_BASES,
    _SCRIPT_FORBIDDEN,
    _SCRIPT_VALUE_OPTS,
    _SHELL_BASES,
    _WRAPPER_BASES,
    _audit_script_source,
    _audit_workspace_script,
    _inline_code_checks,
    _script_abs_literal_escape,
    _script_exec_checks,
    _strip_cmd_wrappers,
    _workspace_symlink_escape,
    _workspace_token_checks,
    _workspace_token_escape,
)
from .tools import (
    _extract_mcp_paths,
    _extract_path_values,
    _parse_patch_ops,
    evaluate_tool_call,
)

__all__: list[str] = [
    "CONFIG_VERSION",
    "CORE_PREFIX",
    "DEFAULT_RM_TO_TRASH",
    "DENIED_INFO",
    "DENIED_PREFIX",
    "PROTECTED_ROOT_NAMES",
    "ROLES",
    "SENSITIVE_READ_NAMES",
    "analyze_command",
    "build_guard_config",
    "classify_read",
    "classify_write",
    "evaluate_tool_call",
    "is_under",
    "normalize_path",
    "read_rm_to_trash",
    "write_guard_config",
]
