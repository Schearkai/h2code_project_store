"""
# h2agent 插件/工具/技能/MCP 目录与管理 / plugin, tool, skill and MCP catalog

为 /plugins 页面与 /api/plugins 提供运行时插件视图：DSH 守卫插件、h2code-dev MCP 服务器、共享技能、
Browser Control、CUA 系统权限检测、h2agent 自动化；工具目录按内置/MCP/团队分组；支持每用户开关
MCP 服务器与单个 skill（写入用户设置，关闭该用户运行泳道，新消息/新会话按新配置启动）。只读/开关操作，
不安装任意第三方插件；技能内容来自仓库 dsh/skills。
Runtime plugin view for /plugins and /api/plugins: guard, h2code-dev MCP, shared skills,
Browser Control, CUA, automations, tools, market plugins; per-user MCP/skill toggles.
(persisted in user settings, closes user lanes; new message/session uses new config). No arbitrary
plugin installation; skill content comes from repo dsh/skills.

包内按职责拆分为 constants/common/shared/profile/market/actions/mcp/skills/catalog/inspect；
本入口统一再导出原有全部公开与私有名称，调用方仍通过 `h2agent/admin/plugins` 加载。
Split by responsibility; this entry re-exports every original public/private name for callers.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from .actions import (
    _refresh,
    add_plugin,
    init_profile,
    remove_plugin,
    set_plugin_config,
    toggle_plugin,
    toggle_plugin_resource,
    toggle_tool,
    update_plugin,
    upload_plugin,
    validate_plugin_spec,
)
from .bundles import (
    bundles_for_user,
    drop_plugin_config,
    drop_plugin_disabled_resources,
    enrich_items,
    get_bundle,
    plugin_config_env,
    plugin_mcp_servers,
    plugin_skill_sources,
    read_plugin_config,
    save_plugin_config,
    sync_plugin_skills,
)
from .catalog import (
    _HIDDEN_PUBLIC_PROFILE,
    _PUBLIC_LIMITATIONS,
    _PUBLIC_PLUGIN_TEXT,
    _publicize_catalog,
    _tool_catalog,
    catalog,
)
from .common import (
    _audit,
    _home,
    _read_json,
    _reload_user,
    _spec_name,
    _store_now,
    _workspace,
    _ws_env,
)
from .constants import (
    _AGENT_HINTS,
    _WEB_HINTS,
    BASE_PROFILE_BUNDLES,
    BASE_PROFILE_DEPS,
    CORE_PROFILE_PLUGINS,
    MANAGED_PROFILE_PLUGINS,
    MARKET_KNOWN,
    MCP_NAME_RE,
    MCP_TOOLS,
    PLUGIN_SPEC_RE,
)
from .cua import cua_status
from .inspect import _fetch_text, _github_repo, inspect_source
from .market import (
    _host_dsh_home,
    _market_kind,
    _market_plugins,
    _market_spec,
    toggle_market,
)
from .mcp import (
    _load_user_mcp,
    _mcp_entries,
    _write_user_mcp,
    add_mcp,
    mcp_servers_for_user,
    remove_mcp,
    toggle_mcp,
    toggle_mcp_custom,
)
from .profile import (
    _all_users,
    _ensure_bundle,
    _install_dir_into_profile,
    _migrate_shared_plugins,
    _plugins,
    _profile_plugins,
    _reload_all_users,
    _remove_plugin_files,
    _run_dsh,
    _sync_all_users,
    _sync_managed_plugins,
    _system_identity,
    _system_profile,
)
from .shared import (
    _assets,
    _load_shared_mcp,
    _load_shared_plugins,
    _save_shared_mcp,
    _save_shared_plugins,
    _set_assets,
    _shared_dir,
    _shared_plugin_add,
    _shared_plugin_remove,
)
from .skills import _skill_frontmatter, _skill_list, toggle_skill

__all__ = [
    "BASE_PROFILE_BUNDLES",
    "BASE_PROFILE_DEPS",
    "CORE_PROFILE_PLUGINS",
    "MANAGED_PROFILE_PLUGINS",
    "MARKET_KNOWN",
    "MCP_NAME_RE",
    "MCP_TOOLS",
    "PLUGIN_SPEC_RE",
    "_AGENT_HINTS",
    "_HIDDEN_PUBLIC_PROFILE",
    "_PUBLIC_LIMITATIONS",
    "_PUBLIC_PLUGIN_TEXT",
    "_WEB_HINTS",
    "_assets",
    "_audit",
    "_ensure_bundle",
    "_fetch_text",
    "_github_repo",
    "_home",
    "_host_dsh_home",
    "_load_shared_mcp",
    "_load_shared_plugins",
    "_load_user_mcp",
    "_market_kind",
    "_market_plugins",
    "_market_spec",
    "_mcp_entries",
    "_migrate_shared_plugins",
    "_plugins",
    "_profile_plugins",
    "_publicize_catalog",
    "_read_json",
    "_refresh",
    "_reload_user",
    "_run_dsh",
    "_save_shared_mcp",
    "_save_shared_plugins",
    "_set_assets",
    "_shared_dir",
    "_shared_plugin_add",
    "_shared_plugin_remove",
    "_skill_frontmatter",
    "_skill_list",
    "_spec_name",
    "_store_now",
    "_sync_managed_plugins",
    "_system_identity",
    "_system_profile",
    "_tool_catalog",
    "_workspace",
    "_write_user_mcp",
    "_ws_env",
    "add_mcp",
    "add_plugin",
    "catalog",
    "cua_status",
    "init_profile",
    "inspect_source",
    "mcp_servers_for_user",
    "remove_mcp",
    "remove_plugin",
    "toggle_market",
    "toggle_mcp",
    "toggle_mcp_custom",
    "toggle_plugin",
    "toggle_skill",
    "toggle_tool",
    "update_plugin",
    "validate_plugin_spec",
]
