"""
# h2agent 主目录常量与默认设置 / h2agent home constants and defaults

定义 .h2 布局、DSH profile 与守卫版本、运行时配置白名单/默认值、每用户默认设置及 profile 插件名；不含运行逻辑。
Defines layout/profile/guard versions, runtime config whitelist and defaults, default per-user
settings and profile plugin names. No runtime logic lives here.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

PROFILE_VERSION = 1
GUARD_VERSION = "0.12.4"
AUTO_REVIEW_SPEC = "@deepseek-ai/dsh-experimental-auto-review@0.3.0-rc.2"
SUBAGENT_DSH_SDK_PKG = "@deepseek-ai/dsh-subagent-dsh-sdk"
SUBAGENT_DSH_SDK_SPEC = "@deepseek-ai/dsh-subagent-dsh-sdk@0.3.0-rc.2"
SDK_VERSION = "0.3.0rc2"

# 运行时配置白名单：用户设置键 -> 默认值/范围；仅这些键可读写并下发 DSH patch。
# DSH 对应项：agent-loop.maxParallelToolCalls、subagent.maxDepth/maxActiveSubagents、
# bash-sandbox.timeoutMs（Windows 同步 pwsh-sandbox）、bash-sandbox.maxOutputBytes。
RUNTIME_CONFIG_SPEC: dict[str, dict[str, int]] = {
    "max_parallel_tool_calls": {"default": 10, "min": 1, "max": 64},
    "subagent_max_depth": {"default": 1, "min": 1, "max": 8},
    "subagent_max_active_subagents": {"default": 8, "min": 1, "max": 32},
    "bash_timeout_ms": {"default": 60000, "min": 1000, "max": 3600000},
    "bash_max_output_bytes": {"default": 64000, "min": 1024, "max": 10485760},
}
RUNTIME_CONFIG_DEFAULTS: dict[str, int] = {
    key: item["default"] for key, item in RUNTIME_CONFIG_SPEC.items()
}

DEFAULT_USER_SETTINGS: dict[str, Any] = {
    "rm_to_trash": True,
    "default_preset": "standard",
    "default_permission": "workspace-write",
    "default_workspace_id": "",
    "default_team": False,
    "mcp_enabled": True,
    "skills_disabled": [],
    "tools_disabled": [],
    "plugins_disabled": [],
    "mcp_servers": [],
    "runtime_config": dict(RUNTIME_CONFIG_DEFAULTS),
}

_FALLBACK_MODEL = "deepseek-flash"

PROFILE_GUARD = "h2agent-guard"
PROFILE_AUTO_REVIEW = "@deepseek-ai/dsh-experimental-auto-review"
