"""
# h2agent 插件目录与公开视图 / h2agent plugin catalog and public view

组装 /plugins 页面与 /api/plugins 的插件/工具/技能/MCP/市场数据，并对非 system 角色做公开投影。
Build plugin/tool/skill/MCP/market catalog for /plugins and /api/plugins, with public projection.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import sys
from typing import Any

from .common import _pkg
from .constants import MCP_TOOLS


def _tool_catalog(ctx: Any, home: Any) -> dict[str, Any]:
    """# 读取实测 DSH 工具目录 JSON。Load captured DSH tool catalog."""
    path = home.project_dir(ctx) / "dsh" / "tools" / "catalog.json"
    data = _pkg()._read_json(path)
    if not isinstance(data.get("tools"), list) or not data.get("tools"):
        return {
            "tools": [],
            "mcp_tools": [{"name": n, "description": d} for n, d in MCP_TOOLS],
            "mode_counts": {},
        }
    return data


# 非 system 角色的公开视图：不展示 h2codedev / h2agent-guard / 内部路径与命令地址。
_HIDDEN_PUBLIC_PROFILE = {
    "h2agent-guard",
    "@deepseek-ai/dsh-experimental-auto-review",
    "@deepseek-ai/dsh-base",
    "@deepseek-ai/dsh-sdk-app",
    "@deepseek-ai/dsh-sdk-preset",
}
_PUBLIC_PLUGIN_TEXT = {
    "shared-skills": (
        "技能（skill 工具）",
        "SKILL.md 驱动的按需指引；模型通过 skill 工具读取",
        "按用户启停单个技能；停用后该用户新运行不再看到对应技能。",
    ),
    "browser-control": (
        "Browser Control",
        "浏览器控制 CLI 与技能",
        "可用性取决于宿主是否安装 CLI 与浏览器扩展；技能可在下方单独启停。",
    ),
    "cua": (
        "CUA 桌面控制",
        "桌面 GUI 自动化（当前未接入）",
        "当前 runtime 未接入 CUA；暂不可用。",
    ),
    "h2agent-automation": (
        "h2agent 自动化",
        "内置 cron 调度、无人值守运行与报告",
        "任务与报告在 /automations；每次运行使用任务 owner 的模型与工作区。",
    ),
}
_PUBLIC_LIMITATIONS = [
    "工具、技能、MCP 与插件开关写入你的工作区并只影响当前用户；新消息/新会话生效，进行中的生成会中断。",
    "MCP 服务器进程运行在宿主机器，可能访问工作区外文件与网络；请只添加可信来源。",
    "自定义技能放在工作区 .h2agent/skills/<name>/SKILL.md；自定义 MCP 仅自己可见，随工作区迁移。",
    "Browser Control 需要宿主 CLI 与浏览器扩展；桌面控制能力不对普通用户开放。",
    "profile 插件可按用户启停；仅 system 可安装/卸载/更新插件。",
]


def _publicize_catalog(data: dict[str, Any]) -> dict[str, Any]:
    """# 非 system 公开视图：隐藏 h2codedev/h2agent-guard 与地址/命令/内部路径。Public projection."""
    out = dict(data)
    plugins: list[dict[str, Any]] = []
    for item in data.get("plugins") or []:
        pid = str(item.get("id") or "")
        if pid in {"h2agent-guard", "mcp-h2codedev", "h2code-dev", "cua"} or "h2codedev" in pid:
            continue
        row = dict(item)
        text = _PUBLIC_PLUGIN_TEXT.get(pid)
        if text:
            row["name"], row["description"], row["detail"] = text
        row["path"] = ""
        if pid == "shared-skills":
            row["version"] = "系统同步"
        if pid == "browser-control":
            row["version"] = "CLI: " + ("已安装" if item.get("enabled") else "未安装")
        plugins.append(row)
    profile_plugins = [
        item
        for item in (data.get("profile_plugins") or [])
        if str(item.get("name") or "") not in _HIDDEN_PUBLIC_PROFILE
    ]
    servers: list[dict[str, Any]] = []
    for item in data.get("mcp_servers") or []:
        row = dict(item)
        row["command"] = ""
        row["args"] = []
        row["url"] = ""
        row["description"] = ""
        servers.append(row)
    skills: list[dict[str, Any]] = []
    for item in data.get("skills") or []:
        row = dict(item)
        name = str(row.get("dir") or row.get("name") or "").strip("/")
        row["path"] = "skills/" + name + "/SKILL.md" if name else ""
        skills.append(row)
    market = dict(data.get("market") or {})
    market["dsh_home"] = ""
    market["note"] = "插件市场由 system 维护；仅 system 可导入/移除/更新插件。"
    m_plugins = []
    for item in market.get("plugins") or []:
        row = dict(item)
        row["source_profiles"] = []
        m_plugins.append(row)
    market["plugins"] = m_plugins
    out["plugins"] = plugins
    out["profile_plugins"] = profile_plugins
    out["mcp"] = {"available": False, "enabled": False, "toggleable": False, "tools": []}
    out["mcp_servers"] = servers
    out["skills"] = skills
    out["market"] = market
    out["limitations"] = list(_PUBLIC_LIMITATIONS)
    out["plugin_registry"] = []
    fp = dict(out.get("feature_plugins") or {})
    fp_items = []
    for item in fp.get("items") or []:
        row = dict(item)
        if str(row.get("source") or "").startswith("/"):
            row["source"] = ""
        fp_items.append(row)
    fp["items"] = fp_items
    out["feature_plugins"] = fp
    enabled_plugins = [item for item in plugins if item.get("enabled")]
    out["counts"] = {
        "plugins": len(plugins),
        "plugins_enabled": len(enabled_plugins),
        "profile_plugins": len(profile_plugins),
        "profile_plugins_enabled": len([p for p in profile_plugins if p.get("enabled")]),
        "mcp_servers": len(servers),
        "mcp_enabled": len([s for s in servers if s.get("enabled")]),
        "custom_mcp": len(servers),
        "tools": len(data.get("tools") or []),
        "builtin_tools": len(
            [t for t in (data.get("tools") or []) if not str(t.get("group") or "") == "MCP"]
        ),
        "mcp_tools": 0,
        "tools_enabled": len([t for t in (data.get("tools") or []) if t.get("enabled")]),
        "skills": len(skills),
        "skills_enabled": len([s for s in skills if s.get("enabled")]),
        "market_sources": len(market.get("sources") or []),
    }
    return out


def catalog(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# 组装插件页/API 数据。Build plugin page/API data."""
    home = _pkg()._home(ctx)
    # 目录只读：profile 初始化和共享插件同步由 lane 启动/后台任务完成，避免 GET 阻塞在网络上。
    assets = _pkg()._assets(ctx, user, role)
    mcp_dev_available = role == "system"
    mcp_enabled = mcp_dev_available and "h2codedev" not in set(assets.get("mcp_disabled") or [])
    tools_disabled = set(str(item) for item in (assets.get("tools_disabled") or []))
    disabled_skills = [str(item) for item in (assets.get("skills_disabled") or [])]
    skills = _pkg()._skill_list(ctx, home, user, disabled_skills, role)
    tc = _pkg()._tool_catalog(ctx, home)
    mcp_tools: list[dict[str, Any]] = []
    for item in (tc.get("mcp_tools") or []) if mcp_dev_available else []:
        short = str(item.get("name") or "")
        full = "mcp__h2codedev__" + short
        mcp_tools.append(
            {
                "name": full,
                "short": short,
                "group": "MCP",
                "source": "h2code-dev MCP",
                "description": str(item.get("description") or ""),
                "enabled": mcp_enabled and full not in tools_disabled,
                "disabled_by_user": full in tools_disabled,
                "modes": ["MCP"],
                "team_only": False,
            }
        )
    builtin_tools: list[dict[str, Any]] = []
    for item in tc.get("tools") or []:
        name = str(item.get("name") or "")
        if not name:
            continue
        entry: dict[str, Any] = {
            "name": name,
            "short": name,
            "group": str(item.get("group") or "其他"),
            "source": str(item.get("source") or "DSH 内置"),
            "description": str(item.get("description") or ""),
            "enabled": name not in tools_disabled,
            "disabled_by_user": name in tools_disabled,
            "modes": [str(m) for m in (item.get("modes") or [])],
            "team_only": bool(item.get("team_only")),
        }
        if "conditional" in item:
            entry["conditional"] = bool(item.get("conditional"))
        if isinstance(item.get("lanes"), dict):
            entry["lanes"] = item["lanes"]
        builtin_tools.append(entry)
    tools = builtin_tools + mcp_tools
    custom_servers = _pkg()._mcp_entries(ctx, user, role)
    profile_plugins = _pkg()._profile_plugins(ctx, home, user, role)
    try:
        profile_plugins = _pkg().enrich_items(ctx, user, role, profile_plugins)
    except Exception:  # noqa: BLE001 - resource metadata is best-effort
        pass
    mcp = {
        "id": "mcp-h2codedev",
        "server_name": "h2codedev",
        "enabled": mcp_enabled and mcp_dev_available,
        "available": mcp_dev_available,
        "toggleable": mcp_dev_available,
        "transport": "stdio",
        "command": sys.executable,
        "script": str(home.project_dir(ctx) / "dsh" / "mcp" / "h2code_dev.py"),
        "root": str(home.repo_root(ctx)),
        "startup_timeout_ms": 15000,
        "fail_on_startup_error": True,
        "tools": mcp_tools,
    }
    plugins = _pkg()._plugins(ctx, home, mcp_enabled and mcp_dev_available)
    if not mcp_dev_available:
        plugins = [item for item in plugins if item.get("id") != "mcp-h2codedev"]
    market = ctx.module.load_module("h2agent/admin/market").state(ctx, user, role)
    enabled_plugins = [item for item in plugins if item["enabled"]]
    enabled_skills = [item for item in skills if item["enabled"]]
    result: dict[str, Any] = {
        "user": user,
        "role": role,
        "mcp_enabled": mcp_enabled,
        "skills_disabled": disabled_skills,
        "plugins_disabled": sorted(str(x) for x in (assets.get("plugins_disabled") or [])),
        "tools_disabled": sorted(tools_disabled),
        "plugins": plugins,
        "profile_plugins": profile_plugins,
        "mcp": mcp,
        "mcp_servers": custom_servers,
        "tools": tools,
        "skills": skills,
        "market": market,
        "profile": {
            "initialized": (
                home.user_home(ctx, user) / "profiles" / "sdk-preset" / "package.json"
            ).is_file(),
        },
        "mode_counts": tc.get("mode_counts") or {},
        "tool_sources": tc.get("tool_sources") or {},
        "web_search_lane_readiness": tc.get("web_search_lane_readiness") or {},
        "counts": {
            "plugins": len(plugins),
            "plugins_enabled": len(enabled_plugins),
            "profile_plugins": len(profile_plugins),
            "profile_plugins_enabled": len([p for p in profile_plugins if p["enabled"]]),
            "mcp_servers": (1 if mcp_dev_available else 0) + len(custom_servers),
            "mcp_enabled": (1 if (mcp_enabled and mcp_dev_available) else 0)
            + len([s for s in custom_servers if s["enabled"]]),
            "custom_mcp": len(custom_servers),
            "tools": len(tools),
            "builtin_tools": len(builtin_tools),
            "mcp_tools": len(mcp_tools),
            "tools_enabled": len([t for t in tools if t["enabled"]]),
            "skills": len(skills),
            "skills_enabled": len(enabled_skills),
            "market_sources": len(market.get("sources") or []),
        },
        "h2agent_plugins": [],
        "feature_plugins": {"features": {}, "items": []},
        "plugin_registry": [],
        "limitations": [
            "工具目录为 DSH runtime 0.3.0-rc.2 基础组合的静态采集：35 个内置（standard 30、团队 34、"
            "minimal 2、chat 2、PTC 1 个 run_code）+ 7 个 MCP = 42；插件动态提供/隐藏的工具不在静态目录中，"
            "实际可用工具以当前 profile 为准；不在 preset 的工具不能凭空新增，可通过 MCP 服务器或插件包添加。",
            "静态目录采集时部分官方工具（如 read/glob/grep）被已装插件隐藏而未列出；实际以运行时 profile 为准；"
            "本目录不含 rm 工具（删除由 bash rm + h2agent 回收站 shim 约束）；"
            "web_search 仅在 DeepSeek 路由/Key 就绪时注册，OpenAI 兼容路由仅保留 web_fetch。",
            "内置工具「停用」写入用户守卫配置，模型仍能看到工具定义，但调用会被 h2agent-guard "
            "拒绝；MCP 工具随服务器开关整体启停。",
            "插件列表为本项目实际集成能力 + 当前 profile 插件；core 仅 "
            "dsh-base/dsh-sdk-app/dsh-sdk-preset/auto-review/h2agent-guard（受保护）；"
            "其余 @deepseek-ai/* 可选/实验 bundle 与第三方插件对 system 可启停/移除。",
            "action-cards/creation-recommendations/plugin-recommendations 由 dsh-sdk-app "
            "默认插入，但 h2agent 不渲染推荐卡片；bridge 通过 action-cards config.enabled=false "
            "停用（避免额外 skills/token 与模型输出被忽略）；profile 侧暂未提供单独开关。",
            "MCP/技能/插件/工具开关写入当前用户工作区 .h2agent/assets.json（跳过重活）；"
            "新消息/新会话生效，进行中的生成会中断。",
            "插件市场由 h2agent 自己维护市场源（.h2/market_sources.json；默认 Awesome DSH "
            "Plugin index.json，可添加自定义市场 URL），不读取本机 ~/.dsh；服务端拉取并按 Agent "
            "分类与 engines.dsh 兼容性筛选；仅 system 可安装/移除/更新；其他角色只能启停自己 "
            "profile 中已安装的插件（各用户 profile 独立）。",
            "每用户隔离：profile 插件、技能副本、工具开关、自定义 MCP 均存于 "
            ".h2/users/<user>/；system 可安装插件/自定义 MCP/市场源，admin/developer/user "
            "只能启停自己已有项；h2code-dev MCP 与共享技能 h2code-dev 仅 system 可用。",
            "当前 system 安装插件/自定义 MCP 写入 system 自己的用户 profile；其他用户不会自动获得，"
            "需 system 在各自 profile 内安装（当前 UI 按登录用户操作，暂未提供代装选择器）。",
            "换机/跨平台：市场安装使用 npm spec（macOS/Linux/Windows 可迁移）；link:/file: "
            "本地插件与自定义 MCP 命令是机器相关；profile/node_modules 在目标机按需重建；"
            "工具目录采集自 macOS runtime 0.3.0-rc.2（Windows 的 bash/pwsh 等以实际 runtime 为准）。",
            "Browser Control 是宿主 CLI（@opencode-ai/browser-control，npm 全局）+ skill："
            "skill 随仓库自动同步，但 CLI 与浏览器扩展不会自动安装，换机需手动安装/连接；"
            "Browser Use、Computer Use、h2agent-whale 已迁移至官网官方插件市场，通过「官方插件」标签安装/更新"
            "（Computer Use 仅 system、默认关闭、macOS/Windows；CUA MCP 跟随 DSH runtime，原生 helper 与 DSH "
            "CUA 版本配套）；Browser Control 取决于本机 CLI 是否安装。",
        ],
    }
    try:
        result["feature_plugins"] = ctx.module.load_module(
            "h2agent/admin/feature_plugins"
        ).status(ctx, user, role)
    except Exception:  # noqa: BLE001 - native/feature status best-effort
        pass
    try:
        packages = ctx.module.load_module("h2agent/admin/plugin_packages")
        result["h2agent_plugins"] = [
            item
            for item in packages.native_plugins(ctx, user)
            if not item.get("roles") or role in (item.get("roles") or [])
        ]
        result["plugin_registry"] = packages.list_installed(home.h2(ctx))
    except Exception:  # noqa: BLE001 - plugin registry best-effort
        pass
    if ctx is not None and not result["profile"]["initialized"]:
        try:
            # 目录请求不再同步初始化 profile；在后台补齐并在完成后继续等待的会话。
            ctx.module.load_module("h2agent/admin/plugin_jobs").submit(
                ctx, user, role, "prepare_profile", {}
            )
        except Exception:  # noqa: BLE001 - catalog reads stay best-effort
            pass
    return _pkg()._publicize_catalog(result) if role != "system" else result
