"""
# h2agent 插件常量 / h2agent plugin constants

插件/技能/MCP 目录与管理模块共享的常量、受保护集合与校验正则。
Shared constants, protected sets and validation regexes for the plugin/skill/MCP catalog.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import re

MCP_TOOLS: list[tuple[str, str]] = [
    ("h2code_overview", "仓库总览：项目/路由/API/文档/约定（只读）"),
    ("h2code_read", "读取仓库内允许的 UTF-8 文件（路径限制/敏感排除/行范围）"),
    ("h2code_search", "仓库文本/正则搜索（结果上限；跳过敏感与运行时文件）"),
    ("h2code_docs", "列出或读取 docs/project 与 docs/h2code 文档"),
    ("h2code_check", "运行允许的只读检查：ruff / node-check / pytest"),
    ("h2code_scaffold", "按 h2code 规范生成新页面/API 等脚手架"),
    (
        "h2code_project_control",
        "项目生命周期内部控制：status/reload/start/stop（内部 run/control，无需命令）",
    ),
]

MARKET_KNOWN: dict[str, tuple[str, str, bool]] = {
    "dsh-volcengine-plugin": ("agent", "LLM Provider（火山方舟 / Ark）", False),
    "dshmarket": ("web", "DSH Web 插件市场界面", False),
    "dsh-better-sidebar": ("web", "DSH Web 增强侧栏", False),
    "dsh-whale-widget": ("web", "DSH Web 余额小鲸鱼挂件", False),
    "dsh-automation-panel": ("web", "DSH Web 自动化面板", False),
}
_WEB_HINTS = ("widget", "sidebar", "market", "panel", "ui", "web", "theme", "locale")
_AGENT_HINTS = (
    "tool",
    "mcp",
    "skill",
    "provider",
    "llm",
    "agent",
    "ops",
    "model",
    "browser",
)

# 核心/受保护集合：仅这些 profile bundle 不可启停/移除；其余 @deepseek-ai/* 可选/实验 bundle
# 对 system 角色 toggleable/removable（由 /plugins 管理）。
CORE_PROFILE_PLUGINS = {
    "@deepseek-ai/dsh-base",
    "@deepseek-ai/dsh-sdk-app",
    "@deepseek-ai/dsh-sdk-preset",
    "@deepseek-ai/dsh-experimental-auto-review",
    "h2agent-guard",
}
# 第三方/共享插件按普通插件处理：system 可安装/卸载/更新，各用户可在自己的 profile 内启停。
MANAGED_PROFILE_PLUGINS = {
    "h2agent-guard",
    "@deepseek-ai/dsh-experimental-auto-review",
}
# h2agent 自身依赖的 profile plugin：默认开启，其他 system 安装的第三方插件默认关闭。
SYSTEM_DEFAULT_PROFILE_PLUGINS = {
    "@deepseek-ai/dsh-subagent-dsh-sdk",
}
BASE_PROFILE_DEPS = {
    "h2agent-guard",
    "@deepseek-ai/dsh-experimental-auto-review",
}
BASE_PROFILE_BUNDLES = {
    "@deepseek-ai/dsh-base",
    "@deepseek-ai/dsh-sdk-app",
    "@deepseek-ai/dsh-sdk-preset",
    "h2agent-guard",
    "@deepseek-ai/dsh-experimental-auto-review",
}
# h2agent 自研功能插件（记忆 / 技能学习）：本地 file: 依赖，由 workspace features 每用户启停；
# 不计入 profile 插件市场/列表，由 /plugins 的「插件」tab 内卡片管理。
FEATURE_PROFILE_PLUGINS = {
    "memory": "h2agent-learning",
    "skill_learning": "h2agent-learning",
}
FEATURE_PROFILE_DEPS = set(FEATURE_PROFILE_PLUGINS.values())
FEATURE_PROFILE_INFO = {
    "h2agent-learning": {
        "label": "记忆与技能学习",
        "description": (
            "h2agent 自研统一学习插件（默认关闭）：独立开关向量记忆与技能学习；"
            "记忆整理、BGE 向量召回、语义去重、自动启用安全分级及休眠回收由统一后台队列驱动；"
            "数据仅当前用户。"
        ),
        "features": {
            "memory": "向量记忆",
            "skill_learning": "技能学习",
        },
    },
}
MCP_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
PLUGIN_SPEC_RE = re.compile(r"^[A-Za-z0-9@._:/+~?#%=-]{1,300}$")
