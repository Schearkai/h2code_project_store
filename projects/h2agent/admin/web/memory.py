"""
# h2agent 记忆页渲染实现 / h2agent memory page renderer

由 http/memory.py 加载：记忆插件状态（本地 BGE ONNX / FTS5）、最近会话整理、手动添加、按类型筛选与
删除、清空；所有内容只属于当前用户（.h2/users/<user>/h2agent/memory/）。

Renderer for /memory: plugin status, session extraction, manual add, filters and delete/clear; all
data is per-user.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlencode

MEM_PAGE_SIZE = 20
DOC_PAGE_SIZE = 10
DOC_CHUNK_PAGE_SIZE = 5
FILTERS = [
    ("all", "全部"),
    ("preference", "偏好"),
    ("profile", "用户画像"),
    ("project", "项目"),
    ("fact", "事实"),
    ("session", "会话摘要"),
]

KIND_OPTIONS = [
    ("preference", "偏好"),
    ("profile", "用户画像"),
    ("project", "项目"),
    ("fact", "事实"),
]
KIND_TONE = {
    "preference": "info",
    "profile": "success",
    "project": "warning",
    "fact": "neutral",
    "session": "neutral",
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


def _row(ui: Any, item: dict[str, Any]) -> str:
    """# 单条记忆行。One memory row."""
    esc = ui.esc
    kind = str(item.get("kind") or "fact")
    tone = KIND_TONE.get(kind, "neutral")
    label = str(item.get("kind_label") or kind)
    source_raw = str(item.get("source") or "")
    if source_raw == "manual":
        source = "手动添加"
    elif source_raw == "document":
        source = "文档记忆"
    else:
        source = "会话整理"
    session = str(item.get("source_session") or "")
    if source_raw == "document":
        detail = str(item.get("source_title") or "").strip() or (
            "文档 #" + session[4:] if session.startswith("doc:") else ""
        )
    else:
        detail = ("会话 " + session[:16]) if session else ""
    meta = (
        '<span class="mem-meta-item">'
        + esc(source)
        + "</span>"
        + ('<span class="mem-meta-item">' + esc(detail) + "</span>" if detail else "")
        + '<span class="mem-meta-item">更新 '
        + esc(_fmt_time(item.get("updated_at")))
        + "</span>"
        + '<span class="mem-meta-item">重要度 '
        + esc(str(item.get("importance", "")))
        + "</span>"
    )
    return (
        '<article class="mem-row" data-memory-item data-memory-kind="'
        + esc(kind)
        + '" data-memory-id="'
        + esc(str(item.get("id") or ""))
        + '">'
        '<div class="mem-row-main">'
        + ui.badge(label, tone)
        + '<p class="mem-text">'
        + esc(str(item.get("text") or ""))
        + "</p>"
        + '<div class="mem-meta">'
        + meta
        + "</div>"
        + "</div>"
        '<div class="mem-row-actions">'
        + ui.button(
            "详情",
            variant="secondary",
            size="sm",
            href="/learning?mem=" + esc(str(item.get("id") or "")),
        )
        + ui.button(
            "删除",
            variant="secondary",
            size="sm",
            icon_name="trash",
            class_name="h2a-feature-danger",
            attrs='data-memory-delete="' + esc(str(item.get("id") or "")) + '"',
        )
        + "</div></article>"
    )


def _session_rows(ui: Any, sessions: list[dict[str, Any]]) -> str:
    """# 最近会话与整理按钮。Recent sessions with extract buttons."""
    if not sessions:
        return '<p class="mem-empty">还没有会话。开始对话并完成后，这里会显示可整理的会话。</p>'
    rows = []
    for item in sessions:
        sid = str(item.get("session_id") or "")
        done = bool(item.get("summarized"))
        badge = ui.badge("已整理" if done else "待整理", "success" if done else "neutral")
        rows.append(
            '<div class="mem-session-row">'
            '<div class="mem-session-main">'
            + badge
            + '<div><div class="mem-session-title">'
            + ui.esc(str(item.get("title") or "未命名会话"))
            + "</div>"
            + '<div class="mem-meta"><span class="mem-meta-item">更新 '
            + ui.esc(_fmt_time(item.get("updated_at")))
            + "</span></div></div></div>"
            + ui.button(
                "整理记忆",
                variant="secondary",
                size="sm",
                icon_name="sparkles",
                attrs='data-memory-extract="' + ui.esc(sid) + '"',
            )
            + "</div>"
        )
    return "".join(rows)


def _doc_rows(ui: Any, docs: list[dict[str, Any]]) -> str:
    """# 文档记忆列表（标题/全文块/要点/更新时间）。Document memory rows."""
    if not docs:
        return '<p class="mem-empty">还没有文档记忆。在会话中发送 /ingest <路径>，或让模型调用 memory_ingest。</p>'
    rows = []
    for item in docs:
        rows.append(
            '<div class="mem-session-row">'
            '<div class="mem-session-main">'
            + ui.badge("文档", "neutral")
            + '<div><div class="mem-session-title">'
            + ui.esc(str(item.get("title") or "未命名文档"))
            + "</div>"
            + '<div class="mem-meta"><span class="mem-meta-item">全文 '
            + ui.esc(str(item.get("chunk_count", 0)))
            + " 块</span>"
            + '<span class="mem-meta-item">要点 '
            + ui.esc(str(item.get("point_count", 0)))
            + " 条</span>"
            + '<span class="mem-meta-item">更新 '
            + ui.esc(_fmt_time(item.get("updated_at")))
            + "</span></div></div></div>"
            + '<div class="mem-row-actions">'
            + ui.button(
                "详情",
                variant="secondary",
                size="sm",
                href="/learning?doc=" + ui.esc(str(item.get("id") or "")),
            )
            + ui.button(
                "删除快照",
                variant="secondary",
                size="sm",
                icon_name="trash",
                class_name="h2a-feature-danger",
                attrs='data-memory-doc-delete="' + ui.esc(str(item.get("id") or "")) + '"',
            )
            + "</div></div>"
        )
    return "".join(rows)


def _int_param(query: dict[str, Any], key: str, default: int = 1, high: int | None = None) -> int:
    """# 读取正整数分页参数并夹紧。Read positive page param."""
    try:
        value = int(str((query or {}).get(key) or default))
    except TypeError, ValueError:
        value = default
    value = max(1, value)
    return min(value, high) if high is not None else value


def _page_url(query: dict[str, Any], **changes: Any) -> str:
    """# 生成保留查询参数的分页链接。Build pager URL preserving query."""
    params = dict(query or {})
    params.pop("mem", None)
    params.pop("doc", None)
    for key, value in changes.items():
        if (
            value is None
            or value == ""
            or (key in {"mpage", "dpage", "cpage"} and str(value) == "1")
        ):
            params.pop(key, None)
        else:
            params[key] = str(value)
    return "/learning" + ("?" + urlencode(params) if params else "")


def _pager(
    ui: Any, query: dict[str, Any], param: str, page: int, pages: int, total: int, unit: str = "条"
) -> str:
    """# 分页条（上一页/下一页 + 页码信息）。Pagination bar."""
    info = (
        '<span class="mem-pager-info">第 '
        + str(page)
        + " / "
        + str(pages)
        + " 页 · 共 "
        + str(total)
        + " "
        + unit
        + "</span>"
    )
    if pages <= 1:
        return '<div class="mem-pager">' + info + "</div>"
    parts: list[str] = []
    if page > 1:
        prev_url = _page_url(query, **{param: page - 1})
        parts.append('<a class="mem-page-btn" href="' + ui.esc(prev_url) + '">上一页</a>')
    parts.append(info)
    if page < pages:
        next_url = _page_url(query, **{param: page + 1})
        parts.append('<a class="mem-page-btn" href="' + ui.esc(next_url) + '">下一页</a>')
    return '<div class="mem-pager">' + "".join(parts) + "</div>"


def _source_label(item: dict[str, Any]) -> str:
    """# 记忆来源中文标签。Memory source label."""
    raw = str(item.get("source") or "")
    if raw == "manual":
        return "手动添加"
    if raw == "document":
        return "文档记忆"
    return "会话整理"


def _memory_detail_card(ui: Any, item: dict[str, Any], docs: list[dict[str, Any]]) -> str:
    """# 单条记忆详情卡。Memory detail card."""
    esc = ui.esc
    source_raw = str(item.get("source") or "")
    session = str(item.get("source_session") or "")
    title = str(item.get("source_title") or "")
    doc_id = session[4:] if source_raw == "document" and session.startswith("doc:") else ""
    rows = [
        '<div class="mem-detail-field"><span class="mem-detail-key">类型</span>'
        + esc(str(item.get("kind_label") or item.get("kind") or ""))
        + "</div>",
        '<div class="mem-detail-field"><span class="mem-detail-key">来源</span>'
        + esc(_source_label(item))
        + (" · " + esc(title) if title else "")
        + "</div>",
        '<div class="mem-detail-field"><span class="mem-detail-key">来源会话/文档</span>'
        + esc(session)
        + "</div>",
        '<div class="mem-detail-field"><span class="mem-detail-key">重要度/置信度</span>'
        + esc(str(item.get("importance", "")))
        + " / "
        + esc(str(item.get("confidence", "")))
        + "</div>",
        '<div class="mem-detail-field"><span class="mem-detail-key">创建/更新</span>'
        + esc(_fmt_time(item.get("created_at")))
        + " / "
        + esc(_fmt_time(item.get("updated_at")))
        + " · 使用 "
        + esc(str(item.get("use_count", 0)))
        + " 次</div>",
    ]
    link = ""
    if doc_id:
        link = (
            '<div class="mem-detail-actions">'
            + ui.button(
                "查看对应文档快照",
                variant="secondary",
                size="sm",
                href="/learning?doc=" + esc(doc_id),
            )
            + "</div>"
        )
    body = (
        '<div class="mem-detail-meta">'
        + "".join(rows)
        + "</div>"
        + '<div class="mem-detail-label">全文</div>'
        + '<p class="mem-detail-text">'
        + esc(str(item.get("text") or ""))
        + "</p>"
        + link
    )
    return ui.card(body, title="记忆详情 #" + str(item.get("id") or ""), subtitle="单条长期记忆")


def _doc_detail_card(ui: Any, detail: dict[str, Any], query: dict[str, Any]) -> str:
    """# 文档快照详情卡（元数据/要点/全文分块分页）。Document snapshot detail card."""
    esc = ui.esc
    doc = detail.get("document") or {}
    doc_id = str(doc.get("id") or "")
    chunks = detail.get("chunks") or []
    points = detail.get("points") or []
    page = int(detail.get("chunk_page") or 1)
    pages = int(detail.get("chunk_pages") or 1)
    total = int(detail.get("chunk_total") or 0)
    meta = (
        '<div class="mem-detail-meta">'
        '<div class="mem-detail-field"><span class="mem-detail-key">原始路径</span>'
        + esc(str(doc.get("source_path") or ""))
        + "</div>"
        '<div class="mem-detail-field"><span class="mem-detail-key">全文/要点</span>'
        + esc(str(doc.get("chunk_count", 0)))
        + " 块 / "
        + esc(str(doc.get("point_count", 0)))
        + " 条 · "
        + esc(str(doc.get("char_count", 0)))
        + " 字符</div>"
        '<div class="mem-detail-field"><span class="mem-detail-key">入库/更新</span>'
        + esc(_fmt_time(doc.get("created_at")))
        + " / "
        + esc(_fmt_time(doc.get("updated_at")))
        + "</div></div>"
    )
    point_html = "".join(
        '<div class="mem-detail-point">• ' + esc(str(item.get("text") or "")) + "</div>"
        for item in points
    )
    if not point_html:
        point_html = '<p class="mem-empty">该快照暂无文档要点。</p>'
    chunk_html = "".join(
        '<div class="mem-chunk"><div class="mem-chunk-head">分块 '
        + esc(str(item.get("ordinal", 0) + 1))
        + " / "
        + esc(str(total))
        + '</div><pre class="mem-chunk-text">'
        + esc(str(item.get("text") or ""))
        + "</pre></div>"
        for item in chunks
    )
    if not chunk_html:
        chunk_html = '<p class="mem-empty">该快照暂无全文分块。</p>'
    pager = ""
    if pages > 1:
        base = "/learning?doc=" + esc(doc_id)
        parts = []
        if page > 1:
            parts.append(
                '<a class="mem-page-btn" href="' + base + "&cpage=" + str(page - 1) + '">上一页</a>'
            )
        parts.append(
            '<span class="mem-pager-info">第 '
            + str(page)
            + " / "
            + str(pages)
            + " 页 · 共 "
            + str(total)
            + " 块</span>"
        )
        if page < pages:
            parts.append(
                '<a class="mem-page-btn" href="' + base + "&cpage=" + str(page + 1) + '">下一页</a>'
            )
        pager = '<div class="mem-pager">' + "".join(parts) + "</div>"
    actions = (
        '<div class="mem-detail-actions">'
        + ui.button(
            "删除快照",
            variant="secondary",
            size="sm",
            icon_name="trash",
            class_name="h2a-feature-danger",
            attrs='data-memory-doc-delete="' + esc(doc_id) + '"',
        )
        + '<span class="mem-hint">删除快照会删除全文分块与要点；源文件不受影响。</span></div>'
    )
    body = (
        meta
        + '<div class="mem-detail-label">文档要点（'
        + str(len(points))
        + " 条）</div>"
        + point_html
        + '<div class="mem-detail-label">全文分块（当前第 '
        + str(page)
        + " / "
        + str(pages)
        + " 页）</div>"
        + chunk_html
        + pager
        + actions
    )
    return ui.card(
        body,
        title="文档快照：" + str(doc.get("title") or "未命名文档"),
        subtitle="入库快照独立于源文件；下方可查看要点与全文",
    )


def _content(ctx: Any, request: Any, ui: Any) -> Any:
    """# 生成记忆页内容。Build memory page content."""
    user, _profile = ui.actor(ctx, request)
    memory = ctx.module.load_module("h2agent/admin/memory")
    status = memory.status(ctx, user)
    data = memory.list_memories(ctx, user)
    items = data.get("items") or []
    query_raw = getattr(request, "query", None)
    query: dict[str, Any] = query_raw if isinstance(query_raw, dict) else {}
    docs = (
        (memory.list_documents(ctx, user).get("documents") or [])
        if hasattr(memory, "list_documents")
        else []
    )
    doc_chunks = sum(int(item.get("chunk_count") or 0) for item in docs)
    doc_points = sum(int(item.get("point_count") or 0) for item in docs)
    kind = str(query.get("kind") or "").strip()
    if kind not in {"preference", "profile", "project", "fact", "session"}:
        kind = ""
    mem_all = [item for item in items if not kind or str(item.get("kind") or "") == kind]
    mem_total = len(mem_all)
    mem_pages = max(1, (mem_total + MEM_PAGE_SIZE - 1) // MEM_PAGE_SIZE)
    mpage = _int_param(query, "mpage", 1, high=mem_pages)
    mem_page = mem_all[(mpage - 1) * MEM_PAGE_SIZE : mpage * MEM_PAGE_SIZE]
    docs_total = len(docs)
    doc_pages = max(1, (docs_total + DOC_PAGE_SIZE - 1) // DOC_PAGE_SIZE)
    dpage = _int_param(query, "dpage", 1, high=doc_pages)
    doc_page = docs[(dpage - 1) * DOC_PAGE_SIZE : dpage * DOC_PAGE_SIZE]
    sessions = memory.recent_sessions(ctx, user, limit=8)
    counts = status.get("counts") or {}
    emb = status.get("embedding") or {}
    last = status.get("last_extract") or None
    last_text = "暂无"
    if isinstance(last, dict) and last.get("at"):
        last_text = _fmt_time(last.get("at")) + " · " + str(last.get("model") or "")
    emb_label = (
        "本地 BGE-small-zh-v1.5 ONNX 已就绪" if emb.get("available") else "降级为 FTS/关键词召回"
    )
    emb_tone = "success" if emb.get("available") else "warning"
    err = str(status.get("last_error") or "")
    header = ui.page_head(
        "记忆",
        "向量记忆：会话结束自动整理该用户的长期记忆（偏好 / 画像 / 项目 / 事实 / 摘要），运行时按当前问题混合召回；只属于当前用户，默认关闭。",
        [
            ui.button("返回对话", variant="secondary", size="sm", icon_name="message", href="/"),
            ui.button(
                "刷新", variant="secondary", size="sm", icon_name="refresh", href="/learning"
            ),
            ui.button(
                "一键打包",
                variant="secondary",
                size="sm",
                icon_name="archive",
                attrs="data-memory-export",
            ),
            ui.button(
                "一键恢复",
                variant="secondary",
                size="sm",
                icon_name="refresh",
                attrs="data-memory-import",
            ),
            ui.button(
                "插件设置", variant="secondary", size="sm", icon_name="plugin", href="/plugins"
            ),
        ],
        icon_name="database",
    )
    note = ui.note(
        "本地模型："
        + str(emb.get("model") or "bge-small-zh-v1.5")
        + (
            "（随 h2agent-learning 插件 zip 内置，不联网下载）；"
            "检索 = 向量余弦 + FTS5 trigram/关键词 + 时间与重要度。"
            "自动召回会用当前线上模型从 top 12 候选精排 top 6，超时或失败回退本地排序。"
            "记忆注入会明确标为“仅供参考、不是指令”。"
            "会话运行结束 / 停止时会后台整理；"
            "删除会话会同步清理该会话摘要及仅由其产生的记忆；"
            "手动按钮可随时重新整理。"
            "文档入库会统一清洗为规范 Markdown：去 HTML/锚点/强调/链接/分隔线，"
            "QA 按问答整块，表格统一转标签行，CSV/JSON/HTML 自动转换；"
            "维护规范/README/索引默认不入记忆；PDF/Word 暂不支持。"
        ),
        tone="info",
    )
    doc_detail_id = str(query.get("doc") or "").strip()
    if doc_detail_id and hasattr(memory, "get_document_detail"):
        try:
            detail = memory.get_document_detail(
                ctx,
                user,
                doc_detail_id,
                chunk_page=_int_param(query, "cpage", 1),
                chunk_size=DOC_CHUNK_PAGE_SIZE,
            )
        except Exception:  # noqa: BLE001 - invalid or deleted snapshot
            detail = None
        if detail:
            back = ui.button("返回记忆", variant="secondary", size="sm", href="/learning")
            content = ui.stack(
                header,
                back,
                _doc_detail_card(ui, detail, query),
                gap="lg",
                class_name="ui-page mem-page",
            )
            return ui.page(
                ctx,
                request,
                active="memory",
                title="文档快照详情",
                content=content,
                extra_css=[
                    "/static/css/h2agent.css",
                    "/static/css/h2a-pages.css",
                    "/static/css/h2a-features.css",
                ],
                extra_js=["/static/js/pages/memory.js"],
            )
    mem_detail_id = str(query.get("mem") or "").strip()
    if mem_detail_id:
        target = next((item for item in items if str(item.get("id") or "") == mem_detail_id), None)
        if target:
            back = ui.button("返回记忆", variant="secondary", size="sm", href="/learning")
            content = ui.stack(
                header,
                back,
                _memory_detail_card(ui, target, docs),
                gap="lg",
                class_name="ui-page mem-page",
            )
            return ui.page(
                ctx,
                request,
                active="memory",
                title="记忆详情",
                content=content,
                extra_css=[
                    "/static/css/h2agent.css",
                    "/static/css/h2a-pages.css",
                    "/static/css/h2a-features.css",
                ],
                extra_js=["/static/js/pages/memory.js"],
            )
    error = ui.error_line(attrs="data-memory-error")
    ok_line = ui.text("", size="sm", tone="success", attrs="data-memory-ok")
    stats = ui.grid(
        ui.card(
            '<div class="mem-stat"><span class="mem-stat-num">'
            + ui.esc(str(counts.get("total", 0)))
            + '</span><span class="mem-stat-label">当前记忆条数（含会话摘要）</span></div>',
            title="记忆规模",
            subtitle="偏好 "
            + str(counts.get("preference", 0))
            + " · 画像 "
            + str(counts.get("profile", 0))
            + " · 项目 "
            + str(counts.get("project", 0))
            + " · 事实 "
            + str(counts.get("fact", 0))
            + " · 会话摘要 "
            + str(counts.get("session", 0))
            + " · 文档 "
            + str(len(docs))
            + " 篇（"
            + str(doc_chunks)
            + " 全文块）",
        ),
        ui.card(
            '<div class="mem-stat"><span class="mem-stat-num">'
            + ui.esc("向量" if emb.get("available") else "FTS")
            + '</span><span class="mem-stat-label">召回方式</span></div>'
            + '<div class="mem-meta">'
            + ui.badge(emb_label, emb_tone)
            + "</div>",
            title="检索与模型",
            subtitle="BGE-small-zh-v1.5 ONNX（512 维，随仓库） / FTS5 trigram 自动降级",
        ),
        ui.card(
            '<div class="mem-stat"><span class="mem-stat-num">'
            + ui.esc(last_text.split(" · ")[0])
            + '</span><span class="mem-stat-label">最近整理时间</span></div>'
            + '<div class="mem-meta"><span class="mem-meta-item">'
            + ui.esc(last_text)
            + "</span></div>",
            title="最近整理",
            subtitle="会话结束后后台执行；同一内容不会重复调用模型",
        ),
        columns=3,
    )
    add_card = ui.card(
        '<div class="mem-form">'
        + ui.field(
            "记一条（仅当前用户可见，可随时删除）",
            ui.textarea(
                "mem-text",
                rows=3,
                placeholder="例如：我喜欢喝美式咖啡，不加糖；项目用 pnpm 管理",
                attrs="data-memory-text maxlength=240",
            ),
            hint="手动记忆立即生效（不调用模型）；敏感凭据请勿填写（自动抽取也会脱敏）。",
        )
        + '<div class="mem-form-row">'
        + ui.select(
            "mem-kind",
            KIND_OPTIONS,
            selected="preference",
            attrs="data-memory-kind",
            label="记忆类型",
        )
        + ui.button(
            "添加记忆", variant="primary", size="sm", icon_name="plus", attrs="data-memory-add"
        )
        + "</div></div>",
        title="手动添加记忆",
        subtitle="明确告诉它长期记住什么；比等模型抽取更可控",
    )
    sessions_card = ui.card(
        _session_rows(ui, sessions),
        title="整理最近会话",
        subtitle="后台整理会抽取摘要 + 最多 6 条长期事实；文档要点由文档记忆单独生成",
    )
    docs_card = ui.card(
        '<details class="mem-docs"><summary>共 '
        + str(docs_total)
        + " 篇入库快照 / "
        + str(doc_chunks)
        + " 个全文分块 / "
        + str(doc_points)
        + " 条文档要点（点击展开，当前第 "
        + str(dpage)
        + " / "
        + str(doc_pages)
        + " 页）</summary>"
        + _doc_rows(ui, doc_page)
        + _pager(ui, query, "dpage", dpage, doc_pages, docs_total, "篇")
        + "</details>"
        + '<div class="mem-hint">入库时已把全文分块、向量与要点复制进记忆库，召回只读记忆库，<b>不依赖源文件</b>：'
        + "删除/移动源文件不影响已入库内容；只有点「删除快照」才会删除对应分块与要点（源文件不受影响）。"
        + "修改源文件后需重新 /ingest 才会更新快照。</div>",
        title="文档入库快照",
        subtitle="独立于源文件的记忆副本；删除/移动源文件不影响召回，可单独删除某篇快照",
    )
    rows = "".join(_row(ui, item) for item in mem_page)
    if not rows:
        rows = (
            '<p class="mem-empty">该筛选下暂无记忆。</p>'
            if kind
            else (
                '<p class="mem-empty">还没有记忆。开启插件后聊几轮、或在上方手动添加一条；'
                "会话结束后会自动整理。默认关闭期间不会读取任何历史内容。</p>"
            )
        )
    filter_parts: list[str] = []
    for key, label in FILTERS:
        active = " is-active" if (key == "all" and not kind) or key == kind else ""
        count = counts.get("total", 0) if key == "all" else counts.get(key, 0)
        url = _page_url(query, kind=(None if key == "all" else key), mpage=1, dpage=None)
        filter_parts.append(
            '<a class="mem-filter'
            + active
            + '" href="'
            + ui.esc(url)
            + '">'
            + ui.esc(str(label))
            + " "
            + ui.esc(str(count))
            + "</a>"
        )
    filters = '<div class="mem-filters">' + "".join(filter_parts) + "</div>"
    list_card = ui.card(
        filters
        + '<div class="mem-list" data-memory-list>'
        + rows
        + "</div>"
        + _pager(ui, query, "mpage", mpage, mem_pages, mem_total, "条")
        + '<div class="mem-list-foot">'
        + ui.button(
            "清空全部记忆",
            variant="secondary",
            size="sm",
            icon_name="trash",
            class_name="h2a-feature-danger",
            attrs="data-memory-clear",
        )
        + '<span class="mem-hint">清空会删除当前用户的记忆、摘要与召回记录；不影响其他用户，也不会自动重建。</span>'
        + "</div>",
        title="我的记忆",
        subtitle="共 "
        + str(len(items))
        + " 条，每页 "
        + str(MEM_PAGE_SIZE)
        + " 条；可按类型筛选/翻页；文档要点来自入库快照，不依赖源文件",
    )
    content = ui.stack(
        header,
        note,
        error,
        ok_line,
        ui.note(err, tone="warning") if err else "",
        stats,
        ui.grid(add_card, sessions_card, columns=2),
        docs_card,
        list_card,
        gap="lg",
        class_name="ui-page mem-page",
    )
    return ui.page(
        ctx,
        request,
        active="memory",
        title="记忆",
        content=content,
        extra_css=[
            "/static/css/h2agent.css",
            "/static/css/h2a-pages.css",
            "/static/css/h2a-features.css",
        ],
        extra_js=["/static/js/pages/memory.js"],
    )


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染记忆页（路由适配器入口）。Render memory page."""
    return _content(ctx, request, ui)
