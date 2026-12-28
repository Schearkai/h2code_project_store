"""
# h2agent 系统维护页渲染实现 / h2agent system maintenance page renderer

由 http/system.py 路由适配器（ctx.module.load_module("h2agent/admin/web/system")）加载并渲染
GET /system：运行健康与版本、孤儿会话/缓存扫描清理、项目运行与重启、最近审计卡片；仅 system
可用，数据来自 /api/system 与 system.js。PAGE 元数据、路由与方法校验保留在 http 适配器中。

Renderer for GET /system loaded by the http/system.py route adapter: runtime health/version,
orphan scan/cleanup, project lifecycle and recent audit cards; system-only; data from /api/system
and system.js. PAGE metadata and route/method checks stay in the http adapter.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


def _content(ctx: Any, request: Any, ui: Any) -> Any:
    """# 生成系统维护页内容。Build the system maintenance page."""
    header = ui.page_head(
        "系统维护",
        "仅 system：扫描/清理孤儿会话与投影缓存、查看审计；不影响有效会话与工作区文件。",
        [ui.button("返回对话", variant="secondary", size="sm", icon_name="message", href="/")],
        icon_name="server",
    )
    note = ui.note(
        "孤儿清理只处理 sessions/ 下无索引目录与 users/*/storages/session_projcache 无索引缓存；"
        "不删除工作区文件，不删除有效会话日志；执行前建议先扫描确认。",
        tone="info",
    )
    error = ui.error_line(attrs="data-h2a-system-error")
    status = ui.text("", size="sm", tone="muted", attrs="data-h2a-system-status")
    health = ui.card(
        ui.stack(
            ui.row(
                ui.button(
                    "刷新健康",
                    variant="secondary",
                    size="sm",
                    icon_name="refresh",
                    attrs="data-h2a-health-refresh",
                    title=(
                        "重新采集 SDK / DSH runtime / 守卫 / profile / 调度器 / 泳道 / 数据库 / 存储 / "
                        "工具健康状态；只读诊断，不涉及密钥"
                    ),
                ),
                ui.text("", size="xs", tone="muted", attrs="data-h2a-health-note"),
                gap="sm",
                align="between",
                class_name="ui-row-wrap",
            ),
            ui.stack(attrs="data-h2a-health", class_name="h2a-health"),
            gap="sm",
        ),
        title="运行健康与版本",
        subtitle="SDK/DSH/守卫/profile/调度器/泳道/数据库/存储/工具；只读诊断，不涉及密钥",
    )
    orphans = ui.card(
        ui.stack(
            ui.row(
                ui.button(
                    "扫描孤儿",
                    variant="secondary",
                    size="sm",
                    icon_name="search",
                    attrs="data-h2a-scan",
                    title="扫描 sessions/ 下无索引目录与 session_projcache 无索引缓存；只列出，不删除",
                ),
                ui.button(
                    "清理（仅清理列出的孤儿）",
                    variant="danger",
                    size="sm",
                    icon_name="trash",
                    attrs="data-h2a-clean",
                    title="仅清理上次扫描列出的孤儿会话目录/投影缓存；不触碰工作区文件与有效会话；执行前请先扫描确认",
                ),
                gap="sm",
                class_name="ui-row-wrap",
            ),
            ui.stack(attrs="data-h2a-orphans", class_name="h2a-orphans"),
            gap="sm",
        ),
        title="孤儿会话与缓存",
        subtitle="仅清理扫描列出的 session 目录/投影缓存；不触碰工作区与有效会话",
    )
    projects = ui.card(
        ui.stack(
            ui.row(
                ui.button(
                    "刷新项目",
                    variant="secondary",
                    size="sm",
                    icon_name="refresh",
                    attrs="data-h2a-projects-refresh",
                    title="读取 runtime/项目运行态（只读）；重启/启停走内部 run/control 通道，不执行 shell",
                ),
                ui.text("", size="xs", tone="muted", attrs="data-h2a-projects-note"),
                gap="sm",
                align="between",
                class_name="ui-row-wrap",
            ),
            ui.stack(attrs="data-h2a-projects", class_name="h2a-projects"),
            gap="sm",
        ),
        title="项目运行与重启",
        subtitle="内部 run/control 通道；重启/启动/停止 sys、example 等项目（不执行 shell）；重启 h2agent 会短暂断开并自动恢复",
    )
    audit = ui.card(
        ui.stack(
            ui.row(
                ui.button(
                    "刷新审计",
                    variant="secondary",
                    size="sm",
                    icon_name="refresh",
                    attrs="data-h2a-audit-refresh",
                    title="刷新最近 120 条审计事件（只读）；记录审批、插件/工具/MCP/技能变更、孤儿清理等",
                ),
                gap="sm",
                class_name="ui-row-wrap",
            ),
            ui.stack(attrs="data-h2a-audit", class_name="h2a-audit"),
            gap="sm",
        ),
        title="最近审计",
        subtitle="最近 120 条审计事件（只读）",
    )
    content = ui.stack(
        header,
        note,
        error,
        status,
        health,
        projects,
        orphans,
        audit,
        gap="lg",
        class_name="ui-page",
    )
    return ui.page(
        ctx,
        request,
        active="system",
        title="系统维护",
        content=content,
        extra_css=[
            "/static/css/h2agent.css",
            "/static/css/h2a-pages.css",
            "/static/css/h2a-system.css",
        ],
        extra_js=["/static/js/pages/system.js"],
        allowed_roles={"system"},
    )


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染系统维护页（路由适配器入口）。Render the system maintenance page."""
    return _content(ctx, request, ui)
