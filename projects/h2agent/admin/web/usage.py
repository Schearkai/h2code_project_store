"""
# h2agent 用量与轨迹页渲染实现 / h2agent usage and trajectory page renderer

由 http/usage.py 路由适配器（ctx.module.load_module("h2agent/admin/web/usage")）加载并渲染
GET /usage：用量概览、近 14 天活动、最近会话明细、自动化用量与 DeepSeek 余额卡片；保留
data-h2a-usage-* 钩子与 h2a-usage-* 类供脚本与冒烟使用。PAGE 元数据、路由与方法校验保留在
http 适配器中。

Renderer for GET /usage loaded by the http/usage.py route adapter: overview, 14-day activity,
recent sessions, automations and DeepSeek balance cards; keeps data-h2a-usage-* hooks/classes.
PAGE metadata and route/method checks stay in the http adapter.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


def _content(ctx: Any, request: Any, ui: Any) -> Any:
    """# 生成用量页内容。Build the usage page."""
    header = ui.page_head(
        "用量与轨迹",
        "按用户统计会话、消息、工具、Token、审批、子代理与自动化用量；可按需查询 DeepSeek 余额。",
        [
            ui.button("返回对话", variant="secondary", size="sm", icon_name="message", href="/"),
            ui.button("刷新", variant="secondary", size="sm", icon_name="refresh",
                      attrs="data-h2a-usage-refresh"),
        ],
        icon_name="bar-chart",
    )
    note = ui.note(
        "统计来自本人会话事件与索引；余额由服务端使用当前用户的 DeepSeek Key 查询（6s 超时/60s 缓存），"
        "密钥不会回传或写入日志；网络偶发超时会并发重试，刷新失败自动沿用上次成功余额。OpenAI 兼容端点不支持余额查询。"
        "右下角鲸鱼娘挂件（h2agent 原生二次创作，致敬 MeteorNOX 的 MIT 代码思路；角色头像取自本机 DSH Web 鲸鱼插件角色图）"
        "普通点击只显示余额、今日已用与峰谷时间；余额每 60 秒自动更新，点击金额获取当前值（60 秒保护期内不重复请求）；右上角菜单可调大小并查看原作者与许可。",
        tone="info",
    )
    error = ui.error_line(attrs="data-h2a-usage-error")
    status = ui.text("", size="xs", tone="muted", attrs="data-h2a-usage-status")
    balance_card = ui.card(
        ui.row(
            ui.stack(
                ui.text("", size="sm", attrs="data-h2a-usage-balance"),
                ui.text("", size="xs", tone="muted", attrs="data-h2a-usage-balance-hint"),
                gap="sm",
            ),
            ui.button("查询 DeepSeek 余额", variant="secondary", size="sm", icon_name="wallet",
                      attrs="data-h2a-usage-balance-btn"),
            align="between",
            gap="sm",
            class_name="ui-row-wrap",
        ),
        title="DeepSeek 余额",
        subtitle="仅当前用户自己的 DeepSeek API 配置；不查询、不展示他人信息",
    )
    summary_card = ui.card(
        ui.stack(attrs="data-h2a-usage-summary", class_name="h2a-usage-cards"),
        title="用量概览",
        subtitle=(
            "Token 优先取 assistant.usage/subagent.usage（主会话含全部后代、子代理含全部后代）；"
            "旧会话回退 message usage 并去重；工具错误按 tool.result.isError 统计"
        ),
    )
    daily_card = ui.card(
        ui.stack(attrs="data-h2a-usage-daily", class_name="h2a-usage-daily"),
        title="近 14 天活动",
        subtitle="按北京时间自然日聚合 Token / 消息 / 工具调用；今日计费 Token 与鲸鱼娘同口径（含已删除会话遗留事件）",
    )
    sessions_card = ui.card(
        ui.stack(attrs="data-h2a-usage-sessions", class_name="h2a-usage-sessions"),
        title="最近会话轨迹",
        subtitle="最多显示最近 60 个会话的消息/工具/Token/子代理/审批摘要；完整轨迹在对话页",
    )
    auto_card = ui.card(
        ui.stack(attrs="data-h2a-usage-automations", class_name="h2a-usage-automations"),
        title="自动化用量",
        subtitle="本人任务与运行历史摘要；详细任务/报告在自动化页",
    )
    content = ui.stack(
header, note, error, status, balance_card, summary_card, daily_card, sessions_card,
        auto_card,
        gap="lg", class_name="ui-page",
    )
    return ui.page(
        ctx,
        request,
        active="usage",
        title="用量与轨迹",
        content=content,
        extra_css=["/static/css/h2agent.css", "/static/css/usage.css", "/static/css/h2a-pages.css"],
        extra_js=["/static/js/pages/usage.js"],
    )


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染用量与轨迹页（路由适配器入口）。Render the usage page."""
    return _content(ctx, request, ui)
