"""
# h2agent 项目控制页渲染实现 / h2agent project control page renderer

由 http/projects.py 路由适配器（ctx.module.load_module("h2agent/admin/web/projects")）加载并渲染
GET /projects：项目运行与重启卡片、说明与状态区；仅 system 可用，数据来自 /api/projects，操作走
runtime 内部 run/control 通道。PAGE 元数据、路由与方法校验保留在 http 适配器中。

Renderer for GET /projects loaded by the http/projects.py route adapter: project lifecycle card,
notes and status areas; system-only; data from /api/projects, actions use the internal runtime
control channel. PAGE metadata and route/method checks stay in the http adapter.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


def _content(ctx: Any, request: Any, ui: Any) -> Any:
    """# 生成项目控制页。Build the project control page."""
    header = ui.page_head(
        "项目控制",
        "通过 runtime 内部 run/control 通道查看/重启/启动/停止项目（sys、example、h2agent 等）；不执行 shell，不运行 init.py。",
        [ui.button("返回对话", variant="secondary", size="sm", icon_name="message", href="/")],
        icon_name="server",
    )
    error = ui.error_line(attrs="data-h2a-system-error")
    status = ui.text("", size="sm", tone="muted", attrs="data-h2a-system-status")
    card = ui.card(
        ui.stack(
            ui.row(
                ui.button(
                    "刷新项目",
                    variant="secondary",
                    size="sm",
                    icon_name="refresh",
                    attrs="data-h2a-projects-refresh",
                    title="读取 runtime/项目运行态（只读）；重启/启停走内部 run/control 通道",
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
        subtitle=(
            "仅 system 可用；admin/developer/user 仅能使用自己的 workspace；"
            "重启 h2agent 会短暂断开当前页面并自动恢复，其余项目重启通常 < 1 秒"
        ),
    )
    note = ui.note(
        "agent 在会话中同样可调用内部工具 h2code_project_control（status/reload/start/stop），"
        "不再需要用 bash 执行 init.py reload；"
        "h2agent 自身不能从自己的 MCP 进程内重启，请用本页或 API 异步重启。",
        tone="info",
    )
    return ui.page(
        ctx,
        request,
        active="projects",
        title="项目控制",
        content=ui.stack(header, note, error, status, card, gap="lg", class_name="ui-page"),
        extra_css=[
            "/static/css/h2agent.css",
            "/static/css/h2a-pages.css",
            "/static/css/h2a-system.css",
        ],
        extra_js=["/static/js/pages/projects.js"],
        allowed_roles={"system"},
    )


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染项目控制页（路由适配器入口）。Render the project control page."""
    return _content(ctx, request, ui)
