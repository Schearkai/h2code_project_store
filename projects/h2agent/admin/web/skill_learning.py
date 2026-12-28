"""
# h2agent 技能学习页渲染实现 / h2agent skill-learning page renderer

由 http/skill_learning.py 加载：安全技能跨会话自动启用、高风险隔离、权重休眠、置顶保护与
休眠 90 天回收；支持从最近会话提炼、启用/停用/唤醒/删除/立即清理。数据仅在当前用户 auto-skills 目录。

Renderer for /skill-learning: draft-to-enable workflow, activation ranking, archive/trash policy,
session extraction and per-user management.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlencode

SKILL_PAGE_SIZE = 10

STATUS_TONE = {
    "active": "success",
    "draft": "warning",
    "quarantined": "warning",
    "archived": "neutral",
}
STATUS_ICON = {
    "active": "check-circle",
    "draft": "edit",
    "quarantined": "alert-triangle",
    "archived": "archive",
}


def _fmt_time(stamp: Any) -> str:
    """# 时间戳转本地短时间。Format epoch seconds."""
    try:
        value = float(stamp or 0)
    except TypeError, ValueError:
        return "—"
    if value <= 0:
        return "—"
    return time.strftime("%m-%d %H:%M", time.localtime(value))


def _days_text(days: Any) -> str:
    """# 距上次使用天数文案。Days-since-use text."""
    try:
        value = float(days)
    except TypeError, ValueError:
        return "—"
    if value < 1:
        return "今天"
    return str(int(value)) + " 天前"


def _skill_actions(ui: Any, item: dict[str, Any]) -> str:
    """# 技能操作按钮。Skill action buttons."""
    name = str(item.get("name") or "")
    status = str(item.get("status") or "draft")
    esc = ui.esc
    buttons: list[str] = []
    if status == "active":
        buttons.append(
            ui.button(
                "停用并休眠",
                variant="secondary",
                size="sm",
                icon_name="archive",
                attrs='data-skill-action="archive" data-skill-name="' + esc(name) + '"',
            )
        )
    elif status == "draft":
        buttons.append(
            ui.button(
                "启用",
                variant="primary",
                size="sm",
                icon_name="check",
                attrs='data-skill-action="activate" data-skill-name="' + esc(name) + '"',
            )
        )
        buttons.append(
            ui.button(
                "休眠",
                variant="secondary",
                size="sm",
                icon_name="archive",
                attrs='data-skill-action="archive" data-skill-name="' + esc(name) + '"',
            )
        )
    elif status == "quarantined":
        buttons.append(
            ui.button(
                "解除隔离并启用",
                variant="primary",
                size="sm",
                icon_name="check",
                attrs=(
                    'data-skill-action="activate" data-skill-name="'
                    + esc(name)
                    + '" data-skill-risk="high"'
                ),
            )
        )
        buttons.append(
            ui.button(
                "休眠",
                variant="secondary",
                size="sm",
                icon_name="archive",
                attrs='data-skill-action="archive" data-skill-name="' + esc(name) + '"',
            )
        )
    elif status == "archived":
        buttons.append(
            ui.button(
                "唤醒为草稿",
                variant="secondary",
                size="sm",
                icon_name="rotate-ccw",
                attrs='data-skill-action="restore" data-skill-name="' + esc(name) + '"',
            )
        )
    buttons.append(
        ui.button(
            "永久删除",
            variant="secondary",
            size="sm",
            icon_name="trash",
            class_name="h2a-feature-danger",
            attrs='data-skill-action="delete" data-skill-name="' + esc(name) + '"',
        )
    )
    return '<div class="skill-actions">' + "".join(buttons) + "</div>"


def _skill_card(ui: Any, item: dict[str, Any], rank: int | None = None) -> str:
    """# 单个 AI 技能卡片。One auto skill card."""
    esc = ui.esc
    status = str(item.get("status") or "draft")
    name = str(item.get("name") or "")
    title = str(item.get("title") or name)
    description = str(item.get("description") or "")
    content = str(item.get("content") or "")
    files = [part for part in (item.get("files") or []) if isinstance(part, dict)]
    risk = str(item.get("risk") or "low")
    risk_reasons = [str(part) for part in (item.get("risk_reasons") or [])]
    metrics = (
        '<div class="skill-metrics">'
        + (
            '<span class="skill-metric"><strong>#' + str(rank) + "</strong> 激活排名</span>"
            if rank is not None
            else ""
        )
        + '<span class="skill-metric"><strong>'
        + esc(str(item.get("activation_score", 0)))
        + "</strong> 激活度</span>"
        + '<span class="skill-metric"><strong>'
        + esc(str(item.get("weight", 0)))
        + "</strong> 权重</span>"
        + (
            '<span class="skill-metric"><strong>' + str(len(files)) + "</strong> 个附带脚本</span>"
            if files
            else ""
        )
        + '<span class="skill-metric"><strong>'
        + esc(str(item.get("use_count", 0)))
        + "</strong> 次使用</span>"
        + '<span class="skill-metric">最近使用：'
        + esc(_days_text(item.get("days_since_use")))
        + "</span>"
        + '<span class="skill-metric">更新：'
        + esc(_fmt_time(item.get("updated_at")))
        + "</span>"
        + "</div>"
    )
    sources = list(item.get("source_sessions") or [])
    tools = list(item.get("tools") or [])
    meta_bits = []
    if tools:
        meta_bits.append(
            '<span class="skill-meta-item">工具：'
            + esc(" / ".join(str(t) for t in tools[:8]))
            + "</span>"
        )
    if sources:
        meta_bits.append(
            '<span class="skill-meta-item">来源会话：'
            + esc(" / ".join(str(s)[:12] for s in sources[:3]))
            + "</span>"
        )
    if risk == "high" and risk_reasons:
        meta_bits.append(
            '<span class="skill-meta-item">风险：' + esc("；".join(risk_reasons[:4])) + "</span>"
        )
    if files:
        meta_bits.append(
            '<span class="skill-meta-item">附带脚本不会自动执行；启用后由模型按需读取</span>'
        )
    if item.get("archived"):
        meta_bits.append(
            '<span class="skill-meta-item">'
            "已休眠（移出 DSH 技能目录），可唤醒为草稿或永久删除</span>"
        )
    risk_badge = (
        ui.badge(str(item.get("risk_label") or "高风险"), "warning") if risk == "high" else ""
    )
    head = (
        '<div class="skill-card-head">'
        + ui.badge(str(item.get("status_label") or status), STATUS_TONE.get(status, "neutral"))
        + risk_badge
        + '<div class="skill-title-wrap"><h3 class="skill-title">'
        + esc(title)
        + "</h3>"
        + '<code class="skill-name">'
        + esc(name)
        + "</code></div></div>"
    )
    file_html = ""
    for entry in files:
        path = str(entry.get("path") or "")
        if not path:
            continue
        language = "Python" if str(entry.get("language") or "") == "python" else "Node"
        truncated = "（预览已截断）" if entry.get("truncated") else ""
        file_html += (
            '<details class="skill-details"><summary>查看脚本 '
            + esc(path)
            + "（"
            + language
            + "）"
            + truncated
            + '</summary><pre class="skill-md">'
            + esc(str(entry.get("content") or "（尚未读取到脚本内容）"))
            + "</pre></details>"
        )
    body = (
        head
        + ('<p class="skill-desc">' + esc(description) + "</p>" if description else "")
        + metrics
        + ('<div class="skill-meta">' + "".join(meta_bits) + "</div>" if meta_bits else "")
        + '<details class="skill-details"><summary>查看 SKILL.md</summary><pre class="skill-md">'
        + esc(content or "（尚未读取到内容）")
        + "</pre></details>"
        + file_html
        + _skill_actions(ui, item)
    )
    return (
        '<article class="skill-card" data-skill-item="'
        + esc(name)
        + '" data-skill-status="'
        + esc(status)
        + '">'
        + body
        + "</article>"
    )


def _session_rows(ui: Any, sessions: list[dict[str, Any]]) -> str:
    """# 最近会话与提炼按钮。Recent sessions with extract buttons."""
    if not sessions:
        return '<p class="mem-empty">还没有会话。完成带工具调用的会话后，这里可以手动或自动提炼技能。</p>'
    rows = []
    for item in sessions:
        sid = str(item.get("session_id") or "")
        rows.append(
            '<div class="mem-session-row">'
            '<div class="mem-session-main">'
            + ui.badge("会话", "neutral")
            + '<div><div class="mem-session-title">'
            + ui.esc(str(item.get("title") or "未命名会话"))
            + "</div>"
            + '<div class="mem-meta"><span class="mem-meta-item">更新 '
            + ui.esc(_fmt_time(item.get("updated_at")))
            + "</span></div></div></div>"
            + ui.button(
                "提炼技能",
                variant="secondary",
                size="sm",
                icon_name="sparkles",
                attrs='data-skill-extract="' + ui.esc(sid) + '"',
            )
            + "</div>"
        )
    return "".join(rows)


def _pager(ui: Any, query: dict[str, Any], param: str, page: int, pages: int, total: int) -> str:
    """# 技能分页条。Skill pagination bar."""
    if pages <= 1:
        return ""

    def url(number: int) -> str:
        params = dict(query or {})
        params.pop("mem", None)
        params.pop("doc", None)
        if number <= 1:
            params.pop(param, None)
        else:
            params[param] = str(number)
        return "/learning" + ("?" + urlencode(params) if params else "")

    parts: list[str] = []
    if page > 1:
        parts.append('<a class="mem-page-btn" href="' + ui.esc(url(page - 1)) + '">上一页</a>')
    parts.append(
        '<span class="mem-pager-info">第 '
        + str(page)
        + " / "
        + str(pages)
        + " 页 · 共 "
        + str(total)
        + " 个</span>"
    )
    if page < pages:
        parts.append('<a class="mem-page-btn" href="' + ui.esc(url(page + 1)) + '">下一页</a>')
    return '<div class="mem-pager">' + "".join(parts) + "</div>"


def _section(ui: Any, key: str, title: str, subtitle: str, cards: list[str], empty: str) -> str:
    """# 分组卡片（带 data-skill-section 锚点）。Section card."""
    body = "".join(cards) if cards else '<p class="mem-empty">' + ui.esc(empty) + "</p>"
    return ui.card(body, title=title, subtitle=subtitle, attrs='data-skill-section="' + key + '"')


def _content(ctx: Any, request: Any, ui: Any) -> Any:
    """# 生成技能学习页内容。Build skill-learning page content."""
    user, profile = ui.actor(ctx, request)
    skills = ctx.module.load_module("h2agent/admin/skills_learn")
    data = skills.list_skills(ctx, user)
    items = data.get("items") or []
    sessions = skills.recent_sessions(ctx, user, limit=8)
    counts = data.get("counts") or {}
    thresholds = data.get("thresholds") or {}
    role = str((profile or {}).get("role") or "user")
    auto_high_risk = bool(data.get("auto_high_risk"))
    active = [item for item in items if item.get("status") == "active"]
    drafts = [item for item in items if item.get("status") == "draft"]
    quarantine = [item for item in items if item.get("status") == "quarantined"]
    archived = [item for item in items if item.get("status") == "archived"]
    query_raw = getattr(request, "query", None)
    query: dict[str, Any] = query_raw if isinstance(query_raw, dict) else {}

    def _slice(values: list[dict[str, Any]], param: str) -> tuple[list[dict[str, Any]], list[str]]:
        total = len(values)
        pages = max(1, (total + SKILL_PAGE_SIZE - 1) // SKILL_PAGE_SIZE)
        try:
            page = int(str(query.get(param) or 1))
        except TypeError, ValueError:
            page = 1
        page = max(1, min(page, pages))
        part = values[(page - 1) * SKILL_PAGE_SIZE : page * SKILL_PAGE_SIZE]
        pager = _pager(ui, query, param, page, pages, total)
        return part, ([pager] if pager else [])

    active, active_pager = _slice(active, "sk_active")
    drafts, draft_pager = _slice(drafts, "sk_draft")
    quarantine, quarantine_pager = _slice(quarantine, "sk_quarantine")
    archived, archived_pager = _slice(archived, "sk_archived")
    state = data.get("last_extract") or None
    last_text = "暂无"
    if isinstance(state, dict) and state.get("at"):
        last_text = _fmt_time(state.get("at"))
        if state.get("error"):
            last_text += " · 失败"
        elif state.get("eligible") is False:
            last_text += " · 未生成"
        elif state.get("name"):
            last_text += " · " + str(state.get("name"))
    err = str(data.get("last_error") or "")
    header = ui.page_head(
        "技能学习",
        "AI 技能提炼：安全技能跨会话重复验证后自动启用，高风险技能自动隔离；"
        "30 天未用休眠（低权重 14 天），休眠 90 天后进入回收站。仅当前用户，默认关闭。",
        [
            ui.button("返回对话", variant="secondary", size="sm", icon_name="message", href="/"),
            ui.button(
                "刷新", variant="secondary", size="sm", icon_name="refresh", href="/learning"
            ),
            ui.button(
                "插件设置", variant="secondary", size="sm", icon_name="plugin", href="/plugins"
            ),
        ],
        icon_name="lightbulb",
    )
    note = ui.note(
        "策略：安全/低风险技能在至少 2 个不同会话且置信度达标后自动启用，其余进入「待启用」；"
        "含 bash、删除、凭据、发布、系统配置等步骤，或附带 Python/Node 脚本的高风险技能自动进入隔离区，"
        "管理员可放行或手动解除；"
        "30 天未用休眠（低权重 14 天即可休眠），休眠 90 天后进入回收站；置顶不自动休眠/回收；"
        "激活度按近 7/30 天使用次数、最近使用与置顶计算；手写技能与共享技能永不自动删除。",
        tone="info",
    )
    error = ui.error_line(attrs="data-skill-error")
    ok_line = ui.text("", size="sm", tone="success", attrs="data-skill-ok")
    stats = ui.grid(
        ui.card(
            '<div class="mem-stat"><span class="mem-stat-num">'
            + ui.esc(str(counts.get("active", 0)))
            + '</span><span class="mem-stat-label">已启用（按激活度排序）</span></div>',
            title="生效技能",
            subtitle="同步到 DSH 用户技能目录；运行时提示按激活度排序",
        ),
        ui.card(
            '<div class="mem-stat"><span class="mem-stat-num">'
            + ui.esc(str(counts.get("draft", 0)))
            + '</span><span class="mem-stat-label">待启用草稿</span></div>',
            title="草稿",
            subtitle="单会话候选；安全技能跨会话重复验证后自动晋级",
        ),
        ui.card(
            '<div class="mem-stat"><span class="mem-stat-num">'
            + ui.esc(str(counts.get("quarantined", 0)))
            + '</span><span class="mem-stat-label">隔离中</span></div>',
            title="高风险隔离",
            subtitle="不进入 DSH；需管理员放行或手动解除",
        ),
        ui.card(
            '<div class="mem-stat"><span class="mem-stat-num">'
            + ui.esc(str(counts.get("archived", 0)))
            + '</span><span class="mem-stat-label">休眠中</span></div>',
            title="休眠与清理",
            subtitle="30 天未用休眠（低权重 14 天）→ 休眠 90 天后回收；最近提炼：" + last_text,
        ),
        columns=4,
    )
    extract_card = ui.card(
        _session_rows(ui, sessions),
        title="从最近会话提炼",
        subtitle="会话运行结束/停止/删除时会自动尝试提炼（需 ≥2 次有效工具调用）；也可手动指定会话",
    )
    policy_row = ""
    if role in {"system", "admin"}:
        policy_hint = (
            "当前已允许高风险技能在满足跨会话证据后自动启用；现有隔离项仍需手动解除。"
            if auto_high_risk
            else "当前高风险技能会进入隔离区；开启后新的高风险技能满足跨会话证据时可自动启用。"
        )
        policy_row = (
            '<div class="skill-toolbar">'
            + ui.button(
                "关闭高风险自动放行" if auto_high_risk else "允许高风险自动启用",
                variant="secondary",
                size="sm",
                icon_name="check-circle",
                attrs=(
                    'data-skill-auto-high-risk data-skill-risk-enabled="'
                    + ("true" if auto_high_risk else "false")
                    + '"'
                ),
            )
            + '<span class="mem-hint">'
            + ui.esc(policy_hint)
            + "</span></div>"
        )
    active_cards = [
        _skill_card(ui, item, rank=index + 1) for index, item in enumerate(active)
    ] + active_pager
    draft_cards = [_skill_card(ui, item) for item in drafts] + draft_pager
    quarantine_cards = [_skill_card(ui, item) for item in quarantine] + quarantine_pager
    archived_cards = [_skill_card(ui, item) for item in archived] + archived_pager
    sections = ui.stack(
        _section(
            ui,
            "active",
            "已启用技能（按激活度排序）",
            "激活度越高越靠前；所有已启用技能仍在原生 skill 目录中，模型按需加载",
            active_cards,
            "暂无已启用技能。先启用一个草稿，或从会话提炼。",
        ),
        _section(
            ui,
            "draft",
            "待启用草稿",
            "单会话候选；安全技能跨会话重复验证后自动晋级，也可检查后手动启用",
            draft_cards,
            "暂无草稿。完成带工具调用的会话后，可点击上方「提炼技能」。",
        ),
        _section(
            ui,
            "quarantined",
            "隔离中（高风险）",
            "高风险技能不进入 DSH；管理员可开启自动放行，或在这里手动解除",
            quarantine_cards,
            "暂无隔离技能。含 bash、删除、凭据、发布、系统配置等高风险步骤，或附带 Python/Node 脚本的技能会出现在这里。",
        ),
        _section(
            ui,
            "archived",
            "休眠中",
            "已移出 DSH；休眠 90 天后自动进入回收站，可唤醒为草稿（低权重可提前休眠）",
            archived_cards,
            "暂无休眠技能。30 天未用（低权重 14 天）的技能会出现在这里。",
        ),
        gap="lg",
    )
    tool_row = (
        '<div class="skill-toolbar">'
        + ui.button(
            "立即执行清理（休眠/回收站）",
            variant="secondary",
            size="sm",
            icon_name="archive",
            attrs="data-skill-prune",
        )
        + '<span class="mem-hint">手动触发同一清理；休眠满 '
        + ui.esc(str(thresholds.get("trash_days", 90)))
        + " 天回收；低权重阈值 "
        + ui.esc(str(thresholds.get("low_weight_threshold", 0.35)))
        + "，超过 "
        + ui.esc(str(thresholds.get("early_sleep_days", 14)))
        + " 天未用可提前休眠。</span></div>"
    )
    content = ui.stack(
        header,
        note,
        policy_row,
        error,
        ok_line,
        ui.note(err, tone="warning") if err else "",
        stats,
        extract_card,
        tool_row,
        sections,
        gap="lg",
        class_name="ui-page skill-page",
    )
    return ui.page(
        ctx,
        request,
        active="skill_learning",
        title="技能学习",
        content=content,
        extra_css=[
            "/static/css/h2agent.css",
            "/static/css/h2a-pages.css",
            "/static/css/h2a-features.css",
        ],
        extra_js=["/static/js/pages/skill-learning.js"],
    )


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染技能学习页（路由适配器入口）。Render skill-learning page."""
    return _content(ctx, request, ui)
