"""
# h2agent 插件管理页渲染实现 / h2agent plugin manager page renderer

由 http/plugins.py 路由适配器（ctx.module.load_module("h2agent/admin/web/plugins")）加载并渲染
GET /plugins：二级菜单（插件 / 插件市场 / 官方插件）：DSH 插件与 profile 插件增删启停、搜索；
插件市场导入/移除；官方插件列表与 system 一键安装；内置 + 自定义 MCP 服务器
（stdio / streamable-http）增删启停；真实 DSH 工具目录（35 静态内置 + 7 MCP，按模式标注；
插件动态提供的工具以运行时为准，
web_search 依 DeepSeek 路由）搜索与停用（守卫拦截）；共享技能查看/启停。system 管理插件与 MCP；工具
停用与内置 MCP/技能开关按用户生效；所有切换写入用户设置/关闭运行泳道。PAGE 元数据、路由与方法校验
以及 admin/plugins.catalog() 数据装载保留在 http 适配器中。

Renderer for GET /plugins loaded by the http/plugins.py route adapter: tabbed manager (plugins/
market/official) for DSH/profile plugins, market plugins, official plugins, custom MCP servers,
the static DSH tool catalog (35 built-in + 7 MCP; runtime plugin tools are dynamic) and shared
skills; system manages
plugins/MCP; toggles are per-user. PAGE metadata, route/method checks and catalog data loading stay
in the http adapter.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


def _badge(ui: Any, label: str, tone: str = "neutral") -> str:
    return ui.badge(label, tone)


def _tabs(ui: Any, data: dict[str, Any]) -> str:
    """# 二级菜单 tabs。Secondary tabs."""
    counts = data.get("counts") or {}
    items = [
        ("plugins", "插件", "plugin", str(counts.get("profile_plugins", 0))),
        ("market", "插件市场", "compass", ""),
        ("official", "官方插件", "shield-check", ""),
    ]
    btns = []
    for idx, (key, label, icon_name, badge) in enumerate(items):
        active = " is-active" if idx == 0 else ""
        count = f'<span class="plugin-tab-count">{ui.esc(badge)}</span>' if badge else ""
        btns.append(
            f'<button class="plugin-tab{active}" type="button" data-plugin-tab="{key}" '
            f'id="plugin-tab-{key}" role="tab" aria-selected="{"true" if idx == 0 else "false"}" '
            f'aria-controls="plugin-panel-{key}" tabindex="{"0" if idx == 0 else "-1"}">'
            f'{ui.icon(icon_name, "", 16)}<span>{ui.esc(label)}</span>{count}</button>'
        )
    return '<div class="plugin-tabs" data-plugin-tabs role="tablist">' + "".join(btns) + "</div>"


def _panel(name: str, content: str, active: bool = False) -> str:
    """# 单个 tab 面板。One tab panel."""
    hidden = "" if active else " hidden"
    return (
        f'<div class="plugin-panel" data-plugin-panel="{name}" id="plugin-panel-{name}" '
        f'role="tabpanel" aria-labelledby="plugin-tab-{name}"{hidden}>{content}</div>'
    )


def _stats(ui: Any, counts: dict[str, Any], role: str = "system") -> str:
    public = role != "system"
    items = [
        (
            "profile 插件",
            str(counts.get("profile_plugins_enabled", 0)) + " / "
            + str(counts.get("profile_plugins", 0)),
            "可启停自己的插件" if public else "sdk-preset bundles；核心插件受保护",
        ),
        ("MCP 服务器", str(counts.get("mcp_enabled", 0)) + " / " + str(counts.get("mcp_servers", 0)),
         "共享 / 我的自定义；按用户启停" if public else "内置 h2code-dev + 自定义；6 个内置 MCP 工具"),
        ("工具目录", str(counts.get("tools_enabled", 0)) + " / " + str(counts.get("tools", 0)),
         "内置 " + str(counts.get("builtin_tools", 0)) + " + MCP " + str(counts.get("mcp_tools", 0))),
        ("技能", str(counts.get("skills_enabled", 0)) + " / " + str(counts.get("skills", 0)),
         "系统共享 + 我的自定义；按用户启停"),
    ]
    cards = []
    for label, value, sub in items:
        cards.append(
            ui.card(
                ui.stack(
                    ui.text(label, size="xs", tone="muted"),
                    f'<div class="plugin-stat-value">{ui.esc(value)}</div>',
                    ui.text(sub, size="xs", tone="muted"),
                    gap="xs",
                ),
                class_name="plugin-stat",
            )
        )
    return ui.grid(*cards, columns=4)


def _plugin_rows(ui: Any, plugins: list[dict[str, Any]]) -> str:
    esc = ui.esc
    rows: list[str] = []
    for item in plugins:
        enabled = bool(item.get("enabled"))
        state = ui.badge("已启用" if enabled else "未启用", "success" if enabled else "neutral")
        kind = ui.badge(str(item.get("kind") or "插件"), "info")
        rows.append(
            '<div class="plugin-row">'
            '<div class="plugin-row-title"><strong>'
            f'{esc(item.get("name"))}</strong>{kind}{state}</div>'
            f'<p class="plugin-row-desc">{esc(item.get("description"))}</p>'
            f'<p class="plugin-row-detail">{esc(item.get("detail"))}</p>'
            f'<div class="plugin-row-meta"><span>版本 {esc(item.get("version"))}</span>'
            + (
                f'<span>路径 <code>{esc(item.get("path"))}</code></span>'
                if str(item.get("path") or "")
                else ""
            )
            + "</div>"
        )
    return '<div class="plugin-list" data-h2a-plugins>' + "".join(rows) + "</div>"


def _profile_plugins_card(ui: Any, data: dict[str, Any]) -> str:
    """# profile 插件（内置 zip + profile/上传/市场插件同表管理）。Unified profile plugin manager."""
    esc = ui.esc
    role = str(data.get("role") or "user")
    items = data.get("profile_plugins") or []
    builtin_ids = {"h2agent-guard"}
    # guard 与统一学习插件置顶（学习插件由官方插件市场安装）；其后为其它 profile/上传/市场/官方插件。
    order = {"h2agent-guard": 0, "h2agent-learning": 1}
    items = sorted(items, key=lambda it: (order.get(str(it.get("name")), 99), str(it.get("name"))))
    rows: list[str] = []
    for item in items:
        name = str(item.get("name"))
        enabled = bool(item.get("enabled"))
        feature = str(item.get("feature") or "")
        fmt = str(
            item.get("format")
            or ("h2agent" if feature == "whale" or feature.startswith("plugin:") else "dsh")
        )
        is_native = fmt == "h2agent"
        builtin = bool(item.get("builtin")) or name in builtin_ids
        license_id = str(item.get("license") or "Apache-2.0")
        source = str(item.get("source") or "")
        label = str(item.get("label") or "")
        title = label or name
        feature_items = [
            row for row in (item.get("features") or []) if isinstance(row, dict)
        ]
        feature_missing = bool(feature_items) and item.get("available") is False
        feature_text = " ".join(
            str(row.get("label") or "") + " " + str(row.get("feature") or "")
            for row in feature_items
        )
        search = " ".join(
            [
                name,
                label,
                feature_text,
                str(item.get("description") or ""),
                source,
                fmt,
                "内置" if builtin else "",
            ]
        ).lower()
        badges = []
        if item.get("core"):
            badges.append(ui.badge("核心/受保护", "neutral"))
        if builtin:
            badges.append(ui.badge("内置 zip", "info"))
            badges.append(ui.badge("h2agent 格式" if is_native else "DSH 格式", "info"))
        elif is_native:
            badges.append(ui.badge("本地上传", "warning"))
            badges.append(ui.badge("h2agent 格式", "info"))
        elif item.get("managed"):
            badges.append(ui.badge("h2agent 管理", "info"))
        if (feature or feature_items) and not enabled:
            badges.append(ui.badge("默认关闭", "neutral"))
        if (feature or feature_items) and enabled and not (
            item.get("installed") and item.get("bundled")
        ):
            badges.append(ui.badge("已开启（待生效）", "warning"))
        if feature_items:
            on_count = sum(1 for row in feature_items if row.get("enabled"))
            if 0 < on_count < len(feature_items):
                badges.append(ui.badge("部分启用", "neutral"))
        if feature_missing:
            badges.append(ui.badge("需先安装插件", "warning"))
        if enabled:
            badges.append(ui.badge("已启用", "success"))
        else:
            badges.append(ui.badge("已停用", "warning"))
        actions = []
        if item.get("updatable") and not builtin:
            actions.append(
                ui.button(
                    "更新",
                    variant="secondary",
                    size="sm",
                    icon_name="refresh",
                    attrs='data-h2a-plugin-update data-name="' + esc(name) + '"',
                )
            )
        if feature_items:
            for row in feature_items:
                feat_key = str(row.get("feature") or "")
                if not feat_key:
                    continue
                feat_enabled = bool(row.get("enabled"))
                feat_label = str(row.get("label") or feat_key)
                feat_attrs = (
                    'data-feature-toggle="'
                    + esc(feat_key)
                    + '" data-feature-enabled="'
                    + ("true" if feat_enabled else "false")
                    + '"'
                )
                if feature_missing and not feat_enabled:
                    feat_attrs += ' disabled title="请先在官方插件页安装 h2agent-learning"'
                actions.append(
                    ui.button(
                        ("关闭" if feat_enabled else "启用") + feat_label,
                        variant="secondary",
                        size="sm",
                        icon_name="close" if feat_enabled else "check",
                        attrs=feat_attrs,
                    )
                )
        if item.get("toggleable") and not feature_items:
            attrs = (
                "data-h2a-plugin-toggle data-name=\""
                + esc(name)
                + '" data-enabled="'
                + ("true" if enabled else "false")
                + '"'
            )
            actions.append(
                ui.button(
                    "停用" if enabled else "启用",
                    variant="secondary",
                    size="sm",
                    icon_name="close" if enabled else "check",
                    attrs=attrs,
                )
            )
        if item.get("removable"):
            actions.append(
                ui.button(
                    "移除",
                    variant="secondary",
                    size="sm",
                    icon_name="trash",
                    attrs='data-h2a-plugin-remove data-name="' + esc(name) + '"',
                )
            )
        if not actions:
            actions.append(ui.text("核心/受保护插件，不能在此停用或移除", size="xs", tone="muted"))
        meta_parts = [
            "版本 " + esc(item.get("version") or "—"),
            "格式 " + ("h2agent" if is_native else "DSH"),
        ]
        if builtin:
            meta_parts.append("内置 zip")
        elif source:
            meta_parts.append(esc(source))
        if license_id:
            meta_parts.append(esc(license_id))
        if feature or feature_items:
            meta_parts.append("id " + esc(name))
        attrs_row = (
            'class="plugin-row plugin-profile-row" data-profile-row data-plugin="'
            + esc(name)
            + '"'
            + (' data-builtin="1"' if builtin else "")
            + ' data-search="'
            + esc(search)
            + '"'
        )
        meta_html = "".join("<span>" + p + "</span>" for p in meta_parts)
        title_html = f"<strong>{esc(title)}</strong>"
        if label and label != name:
            title_html += f'<span class="plugin-row-id">{esc(name)}</span>'
        rows.append(
            "<div " + attrs_row + ">"
            f'<div class="plugin-row-title">{title_html}{"".join(badges)}</div>'
            f'<p class="plugin-row-desc">{esc(item.get("description") or "（无描述）")}</p>'
            f'<div class="plugin-row-meta">{meta_html}</div>'
            f'<div class="plugin-row-actions">{"".join(actions)}</div></div>'
        )
    list_html = (
        '<div class="plugin-list" data-h2a-profile-plugins>' + "".join(rows) + "</div>"
        if rows
        else ui.note("profile 中暂无插件记录。", tone="muted")
    )
    if role == "system":
        add_row = ui.stack(
            ui.row(
                ui.input(
                    id="h2a-plugin-spec",
                    placeholder=(
                        "npm 包、github:owner/repo、https://github.com/owner/repo、"
                        "link:/本地插件目录 或 file:/…"
                    ),
                    attrs="data-h2a-plugin-spec",
                    label="从 npm / 本地路径添加 DSH 插件",
                ),
                ui.button("检查来源", variant="secondary", size="sm", icon_name="search",
                          attrs="data-h2a-plugin-inspect"),
                ui.button("添加插件", icon_name="plus", attrs="data-h2a-plugin-add"),
                gap="sm",
                class_name="ui-row-wrap plugin-toolbar",
            ),
            '<div class="plugin-preview" data-h2a-plugin-preview hidden></div>',
            gap="xs",
        )
        upload_row = (
            '<div class="plugin-row plugin-profile-row" data-h2a-plugin-upload-row>'
            '<div class="plugin-row-title"><strong>上传本地插件（zip）</strong>'
            + ui.badge("仅 system", "info")
            + ui.badge("h2agent / DSH 格式", "info")
            + ui.badge("不限大小", "neutral")
            + "</div>"
            '<p class="plugin-row-desc">支持 h2agent 格式（package.json 的 h2agent.format=1）与 DSH 格式'
            "（package.json 的 dsh.bundle）；必须含合法 name、SemVer version、Apache-2.0 LICENSE 与入口文件。"
            "上传解压到 .h2/plugins：DSH 格式自动进入共享 profile（其他用户可见并按 profile 启停），"
            "h2agent 格式默认关闭、由各用户在插件列表自行开启；卸载会清理 profile 依赖/bundles、.h2 插件目录与开关。</p>"
            '<div class="plugin-row-actions">'
            '<input type="file" accept=".zip,application/zip" data-h2a-plugin-upload-input hidden>'
            + ui.button("选择 zip", variant="secondary", size="sm", icon_name="upload",
                        attrs="data-h2a-plugin-upload-pick")
            + '<span class="plugin-row-meta" data-h2a-plugin-upload-name>未选择文件</span>'
            + ui.button("上传并安装", variant="primary", size="sm", icon_name="plus",
                        attrs="data-h2a-plugin-upload-btn")
            + "</div></div>"
        )
    else:
        add_row = ui.note(
            "仅 system 可上传/添加/移除/更新插件；你可以启停自己的内置插件与 profile 插件。",
            tone="muted",
        )
        upload_row = ""
    prof = data.get("profile") or {}
    prof_badges = (
        ui.badge("profile 已初始化", "success")
        if prof.get("initialized")
        else ui.badge("profile 未初始化", "warning")
    )
    prof_actions = []
    if role == "system":
        prof_actions.append(
            ui.button(
                "初始化 profile",
                variant="secondary",
                size="sm",
                icon_name="wrench",
                attrs="data-h2a-init-profile",
            )
        )
    prof_row = ui.row(
        ui.text("profile 状态", size="xs", tone="muted"), prof_badges, *prof_actions,
        gap="sm", class_name="ui-row-wrap plugin-toolbar",
    )
    note = (
        "内置插件（guard / 浏览器控制 / h2code-dev / 思考翻译等）与 profile/上传/市场/官方插件在同一列表："
        "每个用户可启停自己的插件（guard 强制启用、不可停用/移除）；内置 zip 来自 project/h2agent/plugins，"
        "初始化解压到 .h2/plugins。h2agent-learning、Browser Use、Computer Use、鲸鱼娘已迁移到"
        "「官方插件」安装/更新；启用记忆/技能学习前需先安装 h2agent-learning。"
        "启停会关闭当前用户运行泳道，新消息/新会话生效。"
        if role != "system"
        else "内置插件（guard / 浏览器控制 / h2code-dev / 思考翻译等，zip 随仓库发布）与 profile/上传/市场/官方插件在同一列表："
        "每个用户可启停自己的插件（guard 强制启用、不可停用/移除）；system 可上传本地 zip、从 npm/本地路径添加、"
        "移除或更新插件。h2agent-learning、Browser Use、Computer Use、鲸鱼娘已迁移到「官方插件」安装/更新；"
        "添加/上传的插件会以运行时权限执行代码，请确认来源可信；启停/安装/卸载会关闭相关运行泳道，"
        "新消息/新会话生效。"
    )
    missing_learning = any(
        str(it.get("name")) == "h2agent-learning" and it.get("available") is False
        for it in items
    )
    notes = [
        ui.note(
            "记忆与技能学习由官方插件 h2agent-learning 提供：请先到「官方插件」标签页安装，"
            "再回到这里启用两个开关。",
            tone="warning",
        )
    ] if missing_learning else []
    notes.append(ui.note(note, tone="info"))
    return ui.card(
        prof_row,
        ui.row(
            ui.input(id="h2a-plugin-profile-search", placeholder="搜索插件名/描述/来源…",
                     attrs="data-h2a-plugin-profile-search", label="搜索插件"),
            ui.text("共 " + str(len(items)) + " 个插件（含内置/官方插件）", size="xs", tone="muted"),
            gap="sm",
            align="between",
            class_name="plugin-toolbar",
        ),
        add_row,
        upload_row,
        ui.stack(list_html, gap="sm"),
        *notes,
        title="profile 插件",
        subtitle=(
            "内置 zip、官方插件与当前用户 profile 插件同表管理（搜索、启用停用；system 可上传/添加/移除/更新）"
            if role != "system"
            else "内置 zip、官方插件与当前用户 sdk-preset profile 插件同表管理"
            "（上传/添加/搜索/启用停用/移除/更新）"
        ),
        attrs="data-h2a-profile-manager",
    )


def _plugin_resource_section(ui: Any, item: dict[str, Any], kind: str, label: str) -> str:
    """# 插件包内一组资源（工具/MCP/Skill/模型/API）。Render one resource section."""
    esc = ui.esc
    rows_raw = (item.get("resources") or {}).get(kind) or []
    if not isinstance(rows_raw, list) or not rows_raw:
        return ""
    plugin = str(item.get("name") or "")
    plugin_on = bool(item.get("enabled"))
    toggle_kinds = {"tools": "tool", "mcp": "mcp", "skills": "skill"}
    html_rows: list[str] = []
    for row in rows_raw:
        if not isinstance(row, dict):
            continue
        if kind == "tools":
            rid = str(row.get("name") or "")
        elif kind == "mcp":
            rid = str(row.get("server_name") or row.get("name") or "")
        elif kind == "skills":
            rid = str(row.get("name") or "")
        else:
            rid = str(row.get("id") or row.get("name") or "")
        if not rid:
            continue
        title = str(row.get("label") or row.get("title") or rid)
        desc = str(row.get("description") or "")
        title_html = '<span class="plugin-resource-title">' + esc(title) + "</span>"
        if rid != title:
            title_html += '<code class="plugin-resource-id">' + esc(rid) + "</code>"
        desc_html = (
            '<span class="plugin-resource-desc">' + esc(desc) + "</span>" if desc else ""
        )
        if kind in toggle_kinds and row.get("toggleable", True):
            attrs = (
                " data-h2a-plugin-resource data-plugin=\""
                + esc(plugin)
                + '" data-kind="'
                + esc(toggle_kinds[kind])
                + '" data-id="'
                + esc(rid)
                + '"'
            )
            if row.get("enabled"):
                attrs += " checked"
            if not plugin_on:
                attrs += " disabled"
            control = (
                '<input type="checkbox" class="plugin-resource-toggle"' + attrs + ">"
            )
            html_rows.append(
                '<label class="plugin-resource-item">'
                + control
                + '<span class="plugin-resource-copy">'
                + title_html
                + desc_html
                + "</span></label>"
            )
        else:
            html_rows.append(
                '<div class="plugin-resource-item"><span class="plugin-resource-copy">'
                + title_html
                + desc_html
                + "</span></div>"
            )
    hint = ""
    if not plugin_on and kind in toggle_kinds:
        hint = '<p class="plugin-hint">启用插件后可逐项启停内部资源。</p>'
    return (
        '<section class="plugin-resource-section">'
        + '<h4 class="plugin-section-title">'
        + esc(label)
        + ' <span class="plugin-count">'
        + str(len(html_rows))
        + "</span></h4>"
        + hint
        + '<div class="plugin-resource-list">'
        + "".join(html_rows)
        + "</div></section>"
    )


def _plugin_config_section(ui: Any, item: dict[str, Any]) -> str:
    """# 当前用户的插件配置表单（secret 不回显）。Per-user plugin config form."""
    esc = ui.esc
    fields = [f for f in (item.get("config_fields") or []) if isinstance(f, dict)]
    if not fields:
        return ""
    blocks: list[str] = []
    for field in fields:
        key = str(field.get("key") or "")
        if not key:
            continue
        kind = str(field.get("type") or "text")
        label = str(field.get("label") or key)
        if field.get("required"):
            label += " *"
        hint_parts: list[str] = []
        if field.get("description"):
            hint_parts.append(str(field.get("description")))
        if field.get("env"):
            hint_parts.append("环境变量 " + str(field.get("env")))
        hint = " · ".join(hint_parts)
        value = field.get("value")
        configured = bool(field.get("configured"))
        attrs = (
            ' data-h2a-plugin-config-field="'
            + esc(key)
            + '" data-kind="'
            + esc(kind)
            + '"'
        )
        if kind == "boolean":
            if isinstance(value, str):
                checked = value.strip().lower() in {"1", "true", "yes", "on"}
            else:
                checked = bool(value)
            control = ui.check(
                "开启",
                attrs=attrs,
                checked=checked,
                class_name="check-pill plugin-config-boolean",
            )
            hint_html = (
                '<span class="ui-field-hint">' + esc(hint) + "</span>" if hint else ""
            )
            block = (
                '<div class="ui-field">'
                '<span class="ui-field-label">'
                + esc(label)
                + "</span>"
                + control
                + hint_html
                + "</div>"
            )
        elif kind == "select":
            options: list[tuple[str, str]] = []
            for opt in field.get("options") or []:
                if isinstance(opt, dict):
                    options.append(
                        (
                            str(opt.get("value") or ""),
                            str(opt.get("label") or opt.get("value") or ""),
                        )
                    )
                else:
                    options.append((str(opt), str(opt)))
            if options:
                control = ui.select(
                    options=options,
                    selected="" if value is None else str(value),
                    attrs=attrs,
                    class_name="select plugin-config-input",
                    label=label,
                )
            else:
                control = ui.input(
                    value="" if value is None else str(value),
                    attrs=attrs,
                    class_name="input plugin-config-input",
                    label=label,
                )
            block = ui.field(label, control, hint=hint)
        elif kind == "secret":
            control = ui.input(
                type="password",
                placeholder="已保存，留空保持不变" if configured else "输入密钥",
                attrs=attrs + ' autocomplete="new-password"',
                class_name="input plugin-config-input",
                label=label,
            )
            block = ui.field(label, control, hint=hint)
            if configured:
                block += '<div class="plugin-config-state">' + ui.badge("已保存", "success") + "</div>"
        elif kind == "number":
            control = ui.input(
                type="number",
                value="" if value is None else str(value),
                attrs=attrs,
                class_name="input plugin-config-input",
                label=label,
            )
            block = ui.field(label, control, hint=hint)
        else:
            control = ui.input(
                value="" if value is None else str(value),
                attrs=attrs,
                class_name="input plugin-config-input",
                label=label,
            )
            block = ui.field(label, control, hint=hint)
        if configured:
            block += ui.check(
                "清除此项",
                attrs='data-h2a-plugin-config-clear="' + esc(key) + '"',
                class_name="check-pill plugin-config-clear",
            )
        blocks.append('<div class="plugin-config-field">' + block + "</div>")
    if not blocks:
        return ""
    return (
        '<section class="plugin-config-section">'
        '<h4 class="plugin-section-title">当前用户配置</h4>'
        '<p class="plugin-hint">配置按用户保存；密钥不会回显。</p>'
        '<form class="plugin-config-form" data-h2a-plugin-config-form data-plugin="'
        + esc(item.get("name"))
        + '">'
        + "".join(blocks)
        + '<div class="plugin-config-actions">'
        + ui.button("保存配置", type="submit", size="sm", icon_name="check")
        + "</div></form></section>"
    )


def _plugin_info_sections(ui: Any, item: dict[str, Any]) -> str:
    """# 依赖、许可证文件与开源协议展示。Dependencies and license information."""
    esc = ui.esc
    deps = [d for d in (item.get("dependencies") or []) if isinstance(d, dict)]
    license_id = str(item.get("license") or "")
    files = [str(f) for f in (item.get("license_files") or []) if str(f)]
    dep_rows: list[str] = []
    for dep in deps:
        name = str(dep.get("name") or "")
        if not name:
            continue
        spec = str(dep.get("spec") or dep.get("version") or "")
        dep_license = str(dep.get("license") or "")
        parts = ["<code>" + esc(name) + "</code>"]
        if spec:
            parts.append('<span class="plugin-dep-spec">' + esc(spec) + "</span>")
        if dep_license:
            parts.append(ui.badge(dep_license, "neutral"))
        dep_rows.append("<li>" + " ".join(parts) + "</li>")
    deps_html = (
        '<ul class="plugin-dependency-list">' + "".join(dep_rows) + "</ul>"
        if dep_rows
        else '<span class="plugin-muted">无第三方依赖</span>'
    )
    license_html = (
        ui.badge(license_id, "info")
        if license_id
        else ui.badge("未声明许可证", "warning")
    )
    files_html = (
        " ".join("<code>" + esc(name) + "</code>" for name in files)
        if files
        else '<span class="plugin-muted">未找到 LICENSE 文件</span>'
    )
    return (
        '<section class="plugin-info-section">'
        '<h4 class="plugin-section-title">依赖与开源协议</h4>'
        '<div class="plugin-info-line"><span class="plugin-info-label">本包许可证</span>'
        + license_html
        + "</div>"
        '<div class="plugin-info-line"><span class="plugin-info-label">许可证文件</span>'
        + files_html
        + "</div>"
        '<div class="plugin-info-line"><span class="plugin-info-label">声明的依赖</span>'
        + "</div>"
        + deps_html
        + "</section>"
    )


def _cua_status_section(ui: Any, item: dict[str, Any], role: str) -> str:
    """# CUA 插件专用的系统权限/运行条件提示区。OS-aware requirement area for CUA."""
    if str(item.get("name") or "") != "computer-use" or str(role) != "system":
        return ""
    enabled = bool(item.get("enabled"))
    button = ui.button(
        "重新检测",
        variant="secondary",
        size="sm",
        icon_name="refresh",
        attrs="data-cua-refresh" + ("" if enabled else " hidden"),
    )
    placeholder = (
        "正在检测当前系统权限与运行条件…"
        if enabled
        else "正在读取当前系统的权限要求…"
    )
    return (
        '<section class="plugin-cua-status" data-cua-status data-enabled="'
        + ("true" if enabled else "false")
        + '" aria-live="polite">'
        + '<div class="plugin-cua-head">'
        + '<div class="plugin-cua-heading">'
        + '<strong class="plugin-cua-title">CUA 系统权限与运行条件</strong>'
        + '<p class="plugin-cua-sub">按当前系统给出启用建议；启用后自动检测，'
        + "检测只读取权限信息，不会执行桌面操作。</p>"
        + "</div>"
        + button
        + "</div>"
        + '<div class="plugin-cua-body" data-cua-body>'
        + '<p class="plugin-cua-muted">'
        + placeholder
        + "</p></div></section>"
    )


def _plugin_bundle_card(ui: Any, item: dict[str, Any], role: str) -> str:
    """# 单个插件包的折叠卡片。One expandable plugin-package card."""
    esc = ui.esc
    name = str(item.get("name") or "")
    label = str(item.get("label") or "")
    title = label or name
    if item.get("format"):
        fmt = str(item.get("format"))
    elif "h2agent" in (item.get("formats") or []):
        fmt = "h2agent"
    else:
        fmt = "dsh"
    is_native = fmt == "h2agent" or "h2agent" in (item.get("formats") or [])
    builtin = bool(item.get("builtin"))
    enabled = bool(item.get("enabled"))
    feature_items = [
        row for row in (item.get("features") or []) if isinstance(row, dict)
    ]
    feature_missing = bool(feature_items) and item.get("available") is False
    roles = [str(x) for x in (item.get("roles") or []) if str(x)]
    resources = item.get("resources") or {}
    counts: list[str] = []
    for key, caption in (
        ("tools", "工具"),
        ("mcp", "MCP"),
        ("skills", "Skill"),
        ("models", "模型"),
        ("apis", "API"),
    ):
        count = len(resources.get(key) or [])
        if count:
            counts.append(caption + " " + str(count))
    counts_html = " · ".join(counts) if counts else "未声明内部资源"
    badges: list[str] = []
    if item.get("core"):
        badges.append(ui.badge("系统默认/核心", "neutral"))
    if builtin:
        badges.append(ui.badge("内置", "info"))
    badges.append(ui.badge("h2agent 格式" if is_native else "DSH 格式", "info"))
    if roles:
        role_label = "仅 system" if roles == ["system"] else "角色 " + "/".join(roles)
        badges.append(ui.badge(role_label, "neutral"))
    if not item.get("core"):
        badges.append(ui.badge("默认开启" if item.get("default_enabled") else "默认关闭", "neutral"))
    if feature_items:
        on_count = sum(1 for row in feature_items if row.get("enabled"))
        if 0 < on_count < len(feature_items):
            badges.append(ui.badge("部分启用", "neutral"))
    if feature_missing:
        badges.append(ui.badge("需先安装插件", "warning"))
    badges.append(ui.badge("已启用" if enabled else "已停用", "success" if enabled else "warning"))
    meta_parts = ["版本 " + esc(item.get("version") or "—")]
    license_id = str(item.get("license") or "")
    if license_id:
        meta_parts.append(esc(license_id))
    source = str(item.get("source") or "")
    if source:
        meta_parts.append(esc(source))
    meta_html = "".join("<span>" + part + "</span>" for part in meta_parts)
    desc = str(item.get("description") or "")
    detail = str(item.get("detail") or "")
    search_parts = [
        name,
        label,
        desc,
        detail,
        str(item.get("license") or ""),
        fmt,
        "内置" if builtin else "",
        source,
        " ".join(roles),
        " ".join(
            str(row.get("label") or row.get("feature") or "") for row in feature_items
        ),
    ]
    for dep in item.get("dependencies") or []:
        if isinstance(dep, dict):
            search_parts.append(str(dep.get("name") or ""))
    search = " ".join(search_parts).lower()
    title_html = "<strong>" + esc(title) + "</strong>"
    if label and label != name:
        title_html += '<span class="plugin-row-id">' + esc(name) + "</span>"
    resource_html = "".join(
        [
            _plugin_resource_section(ui, item, "tools", "工具"),
            _plugin_resource_section(ui, item, "mcp", "MCP 服务器"),
            _plugin_resource_section(ui, item, "skills", "Skill"),
            _plugin_resource_section(ui, item, "models", "模型"),
            _plugin_resource_section(ui, item, "apis", "API"),
        ]
    )
    if not resource_html:
        resource_html = (
            '<p class="plugin-hint">该插件未在 h2agent.resources 中声明工具、MCP、Skill、模型或 API'
            "（可能由 DSH runtime 自行提供）。</p>"
        )
    config_html = _plugin_config_section(ui, item)
    actions: list[str] = []
    if item.get("updatable") and not builtin:
        actions.append(
            ui.button(
                "更新",
                variant="secondary",
                size="sm",
                icon_name="refresh",
                attrs='data-h2a-plugin-update data-name="' + esc(name) + '"',
            )
        )
    if feature_items:
        for row in feature_items:
            feat_key = str(row.get("feature") or "")
            if not feat_key:
                continue
            feat_enabled = bool(row.get("enabled"))
            feat_label = str(row.get("label") or feat_key)
            feat_attrs = (
                'data-feature-toggle="'
                + esc(feat_key)
                + '" data-feature-enabled="'
                + ("true" if feat_enabled else "false")
                + '"'
            )
            if feature_missing and not feat_enabled:
                feat_attrs += ' disabled title="请先在官方插件页安装 h2agent-learning"'
            actions.append(
                ui.button(
                    ("关闭" if feat_enabled else "启用") + feat_label,
                    variant="secondary",
                    size="sm",
                    icon_name="close" if feat_enabled else "check",
                    attrs=feat_attrs,
                )
            )
    if item.get("toggleable") and not feature_items:
        actions.append(
            ui.button(
                "停用" if enabled else "启用",
                variant="secondary",
                size="sm",
                icon_name="close" if enabled else "check",
                attrs=(
                    'data-h2a-plugin-toggle data-name="'
                    + esc(name)
                    + '" data-enabled="'
                    + ("true" if enabled else "false")
                    + '"'
                ),
            )
        )
    if item.get("removable") and role == "system":
        actions.append(
            ui.button(
                "删除",
                variant="secondary",
                size="sm",
                icon_name="trash",
                attrs='data-h2a-plugin-remove data-name="' + esc(name) + '"',
            )
        )
    action_html = (
        '<div class="plugin-row-actions">' + "".join(actions) + "</div>"
        if actions
        else (
            '<div class="plugin-row-actions"><span class="plugin-muted">'
            "核心/受保护插件，不能在这里停用或删除。</span></div>"
        )
    )
    body = (
        (f'<p class="plugin-row-detail">{esc(detail)}</p>' if detail else "")
        + _cua_status_section(ui, item, role)
        + resource_html
        + config_html
        + _plugin_info_sections(ui, item)
        + action_html
    )
    attrs = (
        'class="plugin-package" data-profile-row data-plugin="'
        + esc(name)
        + '" data-search="'
        + esc(search)
        + '"'
        + (' data-builtin="1"' if builtin else "")
    )
    return (
        "<details "
        + attrs
        + "><summary class=\"plugin-package-summary\">"
        + '<div class="plugin-package-main">'
        + '<div class="plugin-row-title">'
        + title_html
        + "".join(badges)
        + "</div>"
        + '<p class="plugin-row-desc">'
        + esc(desc or "（无描述）")
        + "</p>"
        + '<div class="plugin-row-meta">'
        + meta_html
        + '<span class="plugin-resource-summary">'
        + esc(counts_html)
        + "</span></div></div>"
        + '<span class="plugin-package-chevron">'
        + ui.icon("chevron-down", "", 16)
        + "</span></summary>"
        + '<div class="plugin-package-body">'
        + body
        + "</div></details>"
    )


def _plugin_bundles_card(ui: Any, data: dict[str, Any]) -> str:
    """# 插件包管理卡：上传、搜索、启停、展开资源/配置/依赖。Plugin bundle manager."""
    role = str(data.get("role") or "user")
    items = [item for item in (data.get("profile_plugins") or []) if isinstance(item, dict)]
    order = {
        "h2agent-guard": 0,
        "h2code-dev": 1,
        "browser-control": 2,
        "h2agent-learning": 3,
        "h2agent-cot-translation": 4,
    }
    items = sorted(
        items, key=lambda it: (order.get(str(it.get("name")), 99), str(it.get("name")))
    )
    rows = [_plugin_bundle_card(ui, item, role) for item in items]
    enabled_count = len([it for it in items if it.get("enabled")])
    list_html = (
        '<div class="plugin-list plugin-package-list" data-h2a-profile-plugins>'
        + "".join(rows)
        + "</div>"
        if rows
        else ui.note("尚未安装任何插件。system 可上传 zip、从本地/npm 添加，或从插件市场安装。", tone="muted")
    )
    profile = data.get("profile") or {}
    profile_html = ui.row(
        ui.text("profile 状态", size="xs", tone="muted"),
        (
            ui.badge("profile 已初始化", "success")
            if profile.get("initialized")
            else ui.badge("profile 未初始化", "warning")
        ),
        *(
            [
                ui.button(
                    "初始化 profile",
                    variant="secondary",
                    size="sm",
                    icon_name="wrench",
                    attrs="data-h2a-init-profile",
                )
            ]
            if role == "system"
            else []
        ),
        gap="sm",
        class_name="ui-row-wrap plugin-toolbar",
    )
    search_row = ui.row(
        ui.input(
            id="h2a-plugin-profile-search",
            placeholder="搜索插件、工具、Skill、依赖…",
            attrs="data-h2a-plugin-profile-search",
            label="搜索插件",
        ),
        ui.text(
            str(enabled_count) + " / " + str(len(items)) + " 已启用",
            size="xs",
            tone="muted",
        ),
        gap="sm",
        align="between",
        class_name="plugin-toolbar",
    )
    if role == "system":
        add_row = ui.stack(
            ui.row(
                ui.input(
                    id="h2a-plugin-spec",
                    placeholder=(
                        "npm 包、github:owner/repo、https://github.com/owner/repo、"
                        "link:/本地插件目录 或 file:/…"
                    ),
                    attrs="data-h2a-plugin-spec",
                    label="从 npm / 本地路径添加 DSH 插件",
                ),
                ui.button(
                    "检查来源",
                    variant="secondary",
                    size="sm",
                    icon_name="search",
                    attrs="data-h2a-plugin-inspect",
                ),
                ui.button("添加 DSH 插件", icon_name="plus", attrs="data-h2a-plugin-add"),
                gap="sm",
                class_name="ui-row-wrap plugin-toolbar",
            ),
            '<div class="plugin-preview" data-h2a-plugin-preview hidden></div>',
            gap="xs",
        )
        upload_row = (
            '<div class="plugin-row plugin-profile-row" data-h2a-plugin-upload-row>'
            '<div class="plugin-row-title"><strong>上传本地插件（zip）</strong>'
            + ui.badge("仅 system", "info")
            + ui.badge("DSH / h2agent 格式", "info")
            + "</div>"
            '<p class="plugin-row-desc">支持 DSH 格式（package.json 的 dsh.bundle）与 h2agent 格式'
            "（h2agent.format=1）。上传包必须包含合法 name、SemVer version、license 与 LICENSE 文件；"
            "建议在 h2agent.resources 中声明内含工具 / MCP / Skill / 模型 / API，在 h2agent.config 中声明"
            "可配置项，在 dependencies 中记录依赖及其许可证。安装后解压到 .h2/plugins；DSH 插件同时进入"
            "共享 profile。安装者可在本页启用，其他用户默认关闭并需手动启用。</p>"
            '<div class="plugin-row-actions">'
            '<input type="file" accept=".zip,application/zip" data-h2a-plugin-upload-input hidden>'
            + ui.button(
                "选择 zip",
                variant="secondary",
                size="sm",
                icon_name="upload",
                attrs="data-h2a-plugin-upload-pick",
            )
            + '<span class="plugin-row-meta" data-h2a-plugin-upload-name>未选择文件</span>'
            + ui.button(
                "上传并安装",
                variant="primary",
                size="sm",
                icon_name="plus",
                attrs="data-h2a-plugin-upload-btn",
            )
            + "</div></div>"
        )
        permission_note = (
            "上传、安装、删除仅 system 可操作。各用户可启停自己的插件、逐项开关内部工具/MCP/Skill，"
            "并填写自己的插件配置。"
        )
    else:
        add_row = ""
        upload_row = ""
        permission_note = (
            "仅 system 可上传、安装或删除插件；你可以启停自己的插件、逐项开关内部工具/MCP/Skill，"
            "并填写自己的插件配置。"
        )
    rules_note = (
        "系统默认插件（如内置安全壳与默认能力包）默认开启；其他插件按用户启停，"
        "非系统默认插件默认关闭，需要手动启用。启用插件后其内部资源默认全部开启，可按用户逐项关闭。"
        "配置按用户保存，密钥不会回显。"
    )
    lane_note = "启停插件或内部资源、保存配置会关闭当前用户运行泳道，进行中的生成会中断；新消息/新会话按新配置启动。"
    return ui.card(
        profile_html,
        search_row,
        add_row,
        upload_row,
        ui.stack(list_html, gap="sm"),
        ui.note(permission_note, tone="info"),
        ui.note(rules_note, tone="muted"),
        ui.note(lane_note, tone="muted"),
        title="已安装插件",
        subtitle="一个插件包可含工具、MCP、Skill、模型与 API；展开查看依赖、许可证、配置与资源开关",
        attrs="data-h2a-profile-manager",
    )


def _market_card(ui: Any, data: dict[str, Any]) -> str:
    """# 插件市场（搜索 + 导入/移除）。DSH market plugins."""
    esc = ui.esc
    market = data.get("market") or {}
    plugins = market.get("plugins") or []
    rows: list[str] = []
    for item in plugins:
        name = str(item.get("name") or "")
        enabled = bool(item.get("enabled_in_h2agent"))
        managed = bool(item.get("managed_by_h2agent"))
        capable = bool(item.get("agent_capable"))
        if managed:
            state = ui.badge("h2agent 内置", "info")
        elif not capable:
            state = ui.badge("不适用（Web UI）", "neutral")
        elif enabled:
            state = ui.badge("已导入 h2agent", "success")
        else:
            state = ui.badge("未导入", "warning")
        kind = ui.badge(str(item.get("kind_label") or item.get("kind") or "插件"), "info")
        actions: list[str] = []
        if item.get("toggleable"):
            attrs = (
                'data-h2a-market-toggle data-market="' + esc(name)
                + '" data-enabled="' + ("true" if enabled else "false") + '"'
            )
            actions.append(
                ui.button(
                    "从 h2agent 移除" if enabled else "导入到 h2agent",
                    variant="secondary" if enabled else "primary",
                    size="sm",
                    icon_name="trash" if enabled else "download",
                    attrs=attrs,
                )
            )
        else:
            reason = str(item.get("blocked_reason") or "")
            if reason:
                actions.append(ui.text(reason, size="xs", tone="muted"))
        peer = str(item.get("peer_dsh") or "")
        meta = (
            f'<span>版本 {esc(item.get("version"))}</span>'
            f'<span>来源 profile: {esc(", ".join(item.get("source_profiles") or []))}</span>'
            + (f'<span>peer @deepseek-ai/dsh: {esc(peer)}</span>' if peer else "")
        )
        search = (
            name
            + " "
            + str(item.get("description") or "")
            + " "
            + str(item.get("kind_label") or "")
        ).lower()
        rows.append(
            '<div class="plugin-row plugin-market-row" data-market-row '
            f'data-search="{esc(search)}">'
            f'<div class="plugin-row-title"><strong>{esc(name)}</strong>{kind}{state}</div>'
            f'<p class="plugin-row-desc">{esc(item.get("description") or "（无描述）")}</p>'
            f'<p class="plugin-row-detail">{esc(item.get("compat") or "")}</p>'
            f'<div class="plugin-row-meta">{meta}</div>'
            f'<div class="plugin-row-actions">{"".join(actions)}</div></div>'
        )
    if not rows:
        body = ui.note(
            "未检测到插件市场。请先在 DSH Web 的插件市场安装插件（写入 "
            + str(market.get("dsh_home") or "~/.dsh")
            + "/profiles/*），然后点右上角「刷新目录」。",
            tone="muted",
        )
    else:
        body = (
            ui.input(id="h2a-plugin-market-search", placeholder="搜索插件市场…",
                     attrs="data-h2a-plugin-market-search", label="搜索市场插件")
            + '<div class="plugin-list" data-h2a-market-list>' + "".join(rows) + "</div>"
        )
    return ui.card(
        body,
        ui.note(
            "从宿主 DSH profiles 只读发现；仅 system 可导入/移除。Agent 类插件会离线安装到共享 profile 并同步所有用户、"
            "关闭全部运行泳道；与 runtime 0.3.0-rc.2 不兼容（engines.dsh 不满足）的宿主 0.2.x 插件会被拦截；"
            "Web UI 插件（市场/侧栏/挂件/面板）不适用于 h2agent；下载/初始化转后台任务，页面可继续操作。",
            tone="info",
        ),
        title="插件市场",
        subtitle="dsh-market 安装的插件（从 " + str(market.get("dsh_home") or "~/.dsh") + " 发现）",
        attrs="data-h2a-market",
    )


def _mcp_card(ui: Any, data: dict[str, Any]) -> str:
    """# 内置 MCP 服务器卡。Built-in MCP server card."""
    esc = ui.esc
    mcp = data.get("mcp") or {}
    enabled = bool(mcp.get("enabled"))
    toggle_attrs = 'data-h2a-mcp-toggle data-enabled="' + ("true" if enabled else "false") + '"'
    toggle = ui.button(
        "停用 MCP 服务器" if enabled else "启用 MCP 服务器",
        variant="secondary" if enabled else "primary",
        size="sm",
        icon_name="close" if enabled else "check",
        attrs=toggle_attrs,
    )
    tool_rows = []
    for tool in mcp.get("tools") or []:
        cls = "plugin-mcp-tool" + ("" if tool.get("enabled") else " is-off")
        tool_rows.append(
            f'<div class="{cls}"><code>{esc(tool.get("name"))}</code>'
            f'<span>{esc(tool.get("description"))}</span></div>'
        )
    details = ui.kv(
        [
            ("服务器名", ui.text(str(mcp.get("server_name") or "h2codedev"), mono=True)),
            (
                "状态",
                ui.badge(
                    "运行中 / 已启用" if enabled else "已停用",
                    "success" if enabled else "warning",
                ),
            ),
            ("传输", ui.text(str(mcp.get("transport") or "stdio"), mono=True)),
            ("启动脚本", ui.text(str(mcp.get("script") or "dsh/mcp/h2code_dev.py"), mono=True)),
            ("启动超时", ui.text(str(mcp.get("startup_timeout_ms") or 15000) + " ms", mono=True)),
            ("失败策略", ui.text("failOnStartupError=true（MCP 启动失败即会话启动失败）", mono=True)),
        ]
    )
    return ui.card(
        ui.row(details, toggle, align="start", gap="md", class_name="plugin-mcp-head"),
        ui.note(
            "开关只影响当前用户，写入用户设置并关闭运行泳道；停用后模型不再获得 mcp__h2codedev__* 工具，"
            "h2code-dev skill 仍在。",
            tone="info",
        ),
        '<div class="plugin-mcp-tools">' + "".join(tool_rows) + "</div>",
        title="内置 MCP 服务器 · h2codedev",
        subtitle="stdio 方式启动仓库内 h2code_dev.py；只读开发工具，不访问密钥/数据库",
        attrs="data-h2a-mcp",
    )


def _custom_mcp_card(ui: Any, data: dict[str, Any]) -> str:
    """# 自定义 MCP 服务器管理（添加/删除/启停）。Custom MCP servers."""
    esc = ui.esc
    servers = data.get("mcp_servers") or []
    rows: list[str] = []
    for srv in servers:
        name = str(srv.get("name") or "")
        enabled = bool(srv.get("enabled"))
        transport = str(srv.get("transport") or "stdio")
        target = (
            str(srv.get("url") or "")
            if transport == "streamable-http"
            else (str(srv.get("command") or "") + " " + " ".join(srv.get("args") or [])).strip()
        )
        target_html = (
            f'<div class="plugin-row-meta"><code>{esc(target)}</code></div>' if target else ""
        )
        actions = []
        actions.append(
            ui.button(
                "停用" if enabled else "启用",
                variant="secondary",
                size="sm",
                icon_name="close" if enabled else "check",
                attrs=(
                    'data-h2a-custom-mcp-toggle data-name="' + esc(name)
                    + '" data-enabled="' + ("true" if enabled else "false") + '"'
                ),
            )
        )
        if bool(srv.get("removable")):
            actions.append(
                ui.button(
                    "删除",
                    variant="secondary",
                    size="sm",
                    icon_name="trash",
                    attrs='data-h2a-custom-mcp-remove data-name="' + esc(name) + '"',
                )
            )
        source = "系统共享" if str(srv.get("source") or "system") == "system" else "我的工作区"
        rows.append(
            '<div class="plugin-row plugin-profile-row">'
            f'<div class="plugin-row-title"><strong>{esc(name)}</strong>'
            f'{ui.badge(transport, "info")}{ui.badge(source, "neutral")}'
            f'{ui.badge("已启用" if enabled else "已停用", "success" if enabled else "warning")}</div>'
            f'{target_html}'
            f'<div class="plugin-row-actions">{"".join(actions)}</div></div>'
        )
    list_html = (
        '<div class="plugin-list" data-h2a-custom-mcp>' + "".join(rows) + "</div>"
        if rows
        else ui.note("还没有自定义 MCP 服务器；可在上方添加 stdio 或 streamable-http 服务器。", tone="muted")
    )
    if True:
        form = ui.stack(
            ui.grid(
                ui.field(
                    "服务器名（namespace，[A-Za-z0-9_-]{1,32}；保留名不可用）"
                    if str(data.get("role") or "user") != "system"
                    else "服务器名（namespace，[A-Za-z0-9_-]{1,32}，不能是 h2codedev）",
                    ui.input(id="h2a-mcp-name", placeholder="例如 github", attrs="data-h2a-mcp-name"),
                ),
                ui.field("传输", ui.select(
                    id="h2a-mcp-transport",
                    options=[
                        ("stdio", "stdio（本地命令）"),
                        ("streamable-http", "streamable-http（远程 URL）"),
                    ],
                    attrs="data-h2a-mcp-transport",
                )),
                columns=2,
            ),
            '<div class="mcp-stdio-fields">' + ui.grid(
                ui.field(
                    "命令（stdio）",
                    ui.input(
                        id="h2a-mcp-command",
                        placeholder="npx 或 python 或绝对路径",
                        attrs="data-h2a-mcp-command",
                    ),
                ),
                ui.field("参数（stdio，每行一个）", ui.textarea(
                    id="h2a-mcp-args", placeholder="-y @modelcontextprotocol/server-github（每行一个参数）",
                    rows=3, attrs="data-h2a-mcp-args",
                )),
                columns=2,
            ) + "</div>",
            '<div class="mcp-http-fields" hidden>'
            + ui.field(
                "URL（streamable-http）",
                ui.input(
                    id="h2a-mcp-url",
                    placeholder="http://127.0.0.1:3000/mcp",
                    attrs="data-h2a-mcp-url",
                ),
            )
            + "</div>",
            ui.row(
                ui.button("添加 MCP 服务器", icon_name="plus", attrs="data-h2a-mcp-add"),
                gap="sm",
                class_name="ui-row-wrap",
            ),
            gap="sm",
            class_name="mcp-add-form",
        )
    else:
        form = ""
    return ui.card(
        form,
        list_html,
        ui.note(
            (
                "system 共享的 MCP 与你自己添加的 MCP 在这里统一启停；你添加的 MCP 仅自己可见，随工作区迁移。"
                "MCP 进程运行在宿主机器，可能访问工作区外文件与网络，请只添加可信来源。"
                "连接失败不会阻断会话（仅该服务器工具不出现）；工具名 mcp__<服务器名>__<工具>。"
                "添加/删除/切换后关闭当前用户运行泳道，新消息/新会话生效。仅支持 stdio 与 streamable-http。"
                if str(data.get("role") or "user") != "system"
                else "system 添加的 MCP 写入仓库 bootstrap/shared/mcp.json（系统共享，所有用户可见/可启停）；"
                "其他角色添加的 MCP 写入自己工作区 .h2agent/mcp.json（仅自己可见，随工作区迁移）。"
                "MCP 以 @deepseek-ai/dsh-mcp-client 插入当前用户 patch（failOnStartupError=false：连接失败不会"
                "阻断会话，仅该服务器工具不出现）；工具名 mcp__<服务器名>__<工具>。添加/删除后关闭运行泳道，新消息/"
                "新会话生效。仅支持 stdio 与 streamable-http。"
            ),
            tone="info",
        ),
        title="自定义 MCP 服务器",
        subtitle=(
            "共享 MCP 与我的自定义 MCP（stdio / streamable-http）；按用户启停"
            if str(data.get("role") or "user") != "system"
            else "添加外部 MCP（stdio 命令 / streamable-http URL）；system 管理，按用户生效"
        ),
        attrs="data-h2a-custom-mcp-card",
    )


def _tools_card(ui: Any, data: dict[str, Any]) -> str:
    """# 真实 DSH 工具目录（搜索/模式/启停）。Tool catalog card."""
    esc = ui.esc
    tools = data.get("tools") or []
    counts = data.get("counts") or {}
    modes = data.get("mode_counts") or {}
    rows: list[str] = []
    for tool in tools:
        group = str(tool.get("group") or "其他")
        enabled = bool(tool.get("enabled"))
        source = str(tool.get("source") or "内置")
        disabled_by_user = bool(tool.get("disabled_by_user"))
        state = ui.badge("可用" if enabled else ("用户已停用" if disabled_by_user else "MCP 已停用"),
                         "success" if enabled else "warning")
        mode_list = [str(m) for m in (tool.get("modes") or [])]
        team_badge = ui.badge("团队模式", "info") if tool.get("team_only") else ""
        cls = "plugin-tool" + ("" if enabled else " is-off")
        searchable = (
            str(tool.get("name")) + " " + group + " " + source + " " + " ".join(mode_list) + " "
            + str(tool.get("description"))
        ).lower()
        toggle_attrs = (
            'data-h2a-tool-toggle data-name="' + esc(tool.get("name"))
            + '" data-enabled="' + ("true" if enabled else "false") + '"'
        )
        toggle = ui.button("停用" if enabled else "启用", variant="secondary", size="sm",
                           icon_name="close" if enabled else "check", attrs=toggle_attrs)
        tip_meta = (
            "分组 " + group + " · 模式 " + ("/".join(mode_list) if mode_list else "—")
            + (" · 仅团队模式" if tool.get("team_only") else "")
            + " · 来源 "
            + source
            + " · "
            + ("可用" if enabled else ("用户已停用" if disabled_by_user else "MCP 已停用"))
        )
        rows.append(
            f'<div class="{cls}" data-tool-row data-tool-search="{esc(searchable)}">'
            f'<div class="plugin-tool-head" '
            f'data-tip-title="{esc(str(tool.get("name")))}" '
            f'data-tip-desc="{esc(str(tool.get("description") or ""))}" '
            f'data-tip-meta="{esc(tip_meta)}">'
            f'<code class="plugin-tool-name">{esc(tool.get("name"))}</code>'
            f'{state}{team_badge}</div>'
            f'<div class="plugin-tool-desc">{esc(tool.get("description"))}</div>'
            '<div class="plugin-tool-foot"><span class="plugin-tool-meta">分组 '
            f'{esc(group)} · 模式 {esc("/".join(mode_list) if mode_list else "—")} · '
            f'来源：{esc(source)}</span>'
            f'<span class="plugin-tool-actions">{toggle}</span></div></div>'
        )
    search = ui.input(
        id="h2a-plugin-search", placeholder="搜索工具名 / 分组 / 模式 / 说明…",
        attrs="data-h2a-plugin-search", label="搜索工具",
    )
    count_text = (
        "共 " + str(len(tools)) + " 个（内置 " + str(counts.get("builtin_tools", 0))
        + " + MCP " + str(counts.get("mcp_tools", 0)) + "）；标准 " + str(modes.get("standard", "—"))
        + " · 团队 " + str(modes.get("team", "—")) + " · minimal " + str(modes.get("minimal", "—"))
        + " · chat " + str(modes.get("chat", "—")) + " · PTC " + str(modes.get("ptc", "—"))
    )
    return ui.card(
        ui.row(search, ui.text(count_text, size="xs", tone="muted", attrs="data-h2a-tool-count"),
               gap="sm", align="between", class_name="plugin-toolbar"),
        ui.row(
            ui.button("去添加 MCP 服务器", variant="secondary", size="sm", icon_name="link",
                      attrs='data-plugin-goto="mcp"'),
            ui.button("去添加插件", variant="secondary", size="sm", icon_name="plugin",
                      attrs='data-plugin-goto="plugins"'),
            ui.text("新增工具：安装提供工具的 DSH 插件，或添加 MCP 服务器；内置工具由 DSH preset 提供。",
                    size="xs", tone="muted"),
            gap="sm",
            class_name="ui-row-wrap plugin-toolbar",
        ),
        '<div class="plugin-tools" data-h2a-tools>' + "".join(rows) + "</div>",
        ui.note(
            (
                "工具清单按会话模式裁剪；内置工具「停用」只影响当前用户，调用会被拒绝（模型仍可见工具定义）。"
                "要彻底移除请切换 minimal/chat 模式或停用对应插件/MCP。"
                if str(data.get("role") or "user") != "system"
                else (
                    "工具清单来自 DSH runtime 0.3.0-rc.2 sdk-preset 实测采集"
                    "（standard 34 / 团队 38 / minimal 4 / chat 1 / "
                    "PTC 1 个 run_code；MCP 6 个）；按会话模式裁剪。内置工具「停用」会写入守卫配置并由 h2agent-guard "
                    "拒绝调用（模型仍可见工具定义）；要彻底移除请切换 minimal/chat 模式或移除对应插件/MCP。"
                )
            ),
            tone="info",
        ),
        title="工具目录",
        subtitle=(
            "DSH 内置工具 + MCP 工具（按模式裁剪）；可搜索、可停用/启用"
            if str(data.get("role") or "user") != "system"
            else "39 个 DSH 内置工具 + 6 个 MCP 工具（按模式裁剪）；可搜索、可停用/启用"
        ),
        attrs="data-h2a-tool-catalog",
    )


def _skills_card(ui: Any, data: dict[str, Any]) -> str:
    """# 共享技能卡。Skills card."""
    esc = ui.esc
    skills = data.get("skills") or []
    blocks: list[str] = []
    for skill in skills:
        enabled = bool(skill.get("enabled"))
        name = str(skill.get("dir") or skill.get("name") or "")
        path = str(skill.get("path") or "")
        cls = "plugin-skill" + ("" if enabled else " is-off")
        state = ui.badge("已启用" if enabled else "已停用", "success" if enabled else "warning")
        toggle_attrs = (
            'data-h2a-skill-toggle data-skill="' + esc(name) + '" '
            'data-enabled="' + ("true" if enabled else "false") + '"'
        )
        toggle = ui.button(
            "停用技能" if enabled else "启用技能",
            variant="secondary" if enabled else "primary",
            size="sm",
            icon_name="close" if enabled else "check",
            attrs=toggle_attrs,
        )
        copy_btn = ui.button("复制路径", variant="secondary", size="sm", icon_name="copy",
                             attrs='data-h2a-copy data-copy="' + esc(path) + '"')
        kb = round(int(skill.get("bytes") or 0) / 1024, 1)
        source = "系统共享" if str(skill.get("source") or "system") == "system" else "我的工作区"
        blocks.append(
            f'<div class="{cls}" data-skill-card="{esc(name)}">'
            '<div class="plugin-skill-head"><div class="plugin-skill-copy">'
            f'<div class="plugin-skill-title"><strong>{esc(skill.get("name"))}</strong>'
            f'{ui.badge(source, "neutral")}{state}</div>'
            '<p class="plugin-skill-desc">'
            f'{esc(skill.get("description") or "（SKILL.md 未写 description）")}</p>'
            f'<div class="plugin-skill-meta"><code>{esc(path)}</code><span>{kb} KB</span></div>'
            f'</div><div class="plugin-skill-actions">{copy_btn}{toggle}</div></div>'
            f'<details class="plugin-skill-md"><summary>查看 SKILL.md 全文</summary>'
            f'<pre>{esc(skill.get("content") or "")}</pre></details></div>'
        )
    public = str(data.get("role") or "user") != "system"
    if not blocks:
        blocks.append(
            ui.note(
                "暂无技能。" if public else "暂无技能：仓库 dsh/skills 为空，且工作区未添加自定义技能。",
                tone="muted",
            )
        )
    return ui.card(
        "".join(blocks),
        ui.note(
            (
                "技能由系统共享与你工作区的自定义技能组成；停用只影响你自己，模型新运行不再看到对应技能。"
                "自定义技能放在工作区 .h2agent/skills/<name>/SKILL.md，随工作区迁移。切换会关闭当前运行泳道。"
                if public
                else "系统共享技能来自仓库 dsh/skills；用户自定义技能放在工作区 .h2agent/skills/<name>/SKILL.md"
                "（随工作区迁移，可用文件/agent 创建）。停用会从你的用户目录移除该 skill，模型新运行中的"
                " skill 工具不再看到它；切换会关闭当前运行泳道。"
            ),
            tone="info",
        ),
        title="技能（Skills）",
        subtitle="系统共享 + 工作区自定义；SKILL.md 按需加载；查看全文、按用户启停",
        attrs="data-h2a-skills",
    )


def _market_panel(ui: Any, data: dict[str, Any]) -> str:
    """# 插件市场（市场源管理 + 搜索 + 筛选 + 安装）。Market sources/search/install."""
    esc = ui.esc
    market = data.get("market") or {}
    role = str(data.get("role") or "user")
    can_manage = role == "system"
    srcs = market.get("sources") or []
    src_rows: list[str] = []
    for src in srcs:
        is_default = bool(src.get("default"))
        actions = []
        if can_manage and not is_default:
            actions.append(
                ui.button(
                    "删除",
                    variant="secondary",
                    size="sm",
                    icon_name="trash",
                    attrs=(
                        'data-h2a-market-source-remove data-source="'
                        + esc(src.get("id"))
                        + '"'
                    ),
                )
            )
        src_rows.append(
            '<div class="plugin-row plugin-profile-row">'
            f'<div class="plugin-row-title"><strong>{esc(src.get("name"))}</strong>'
            f'{ui.badge("默认", "info") if is_default else ui.badge("自定义", "neutral")}</div>'
            f'<div class="plugin-row-meta"><code>{esc(src.get("url"))}</code></div>'
            f'<div class="plugin-row-actions">{"".join(actions)}</div></div>'
        )
    src_list = (
        '<div class="plugin-list" data-h2a-market-sources>' + "".join(src_rows) + "</div>"
        if src_rows
        else ui.note("暂无市场源。", tone="muted")
    )
    if can_manage:
        add_form = ui.row(
            ui.input(id="h2a-market-source-name", placeholder="市场名称（可选，如 我的市场）",
                     attrs="data-h2a-market-source-name", label="市场名称"),
            ui.input(
                id="h2a-market-source-url",
                placeholder="市场索引 URL（index.json，format=1 + plugins）",
                attrs="data-h2a-market-source-url",
                label="市场索引 URL",
            ),
            ui.button("添加插件市场", icon_name="plus", attrs="data-h2a-market-source-add"),
            ui.button("恢复默认源", variant="secondary", size="sm", icon_name="refresh",
                      attrs="data-h2a-market-source-reset"),
            gap="sm",
            class_name="ui-row-wrap plugin-toolbar",
        )
    else:
        add_form = ui.note("仅 system 可添加/删除插件市场源；当前可搜索已有市场源。", tone="muted")
    cat_select = ui.select(
        id="h2a-market-category",
        options=[("", "全部分类")] + [
            (c["id"], c["title"] + ("" if c.get("agent") else "（Web UI）"))
            for c in (market.get("categories") or [])
        ],
        attrs="data-h2a-market-category",
    )
    search_form = ui.stack(
        ui.row(
            ui.input(id="h2a-market-q", placeholder="搜索插件名 / 中文描述 / 关键词…",
                     attrs="data-h2a-market-q", label="搜索市场插件"),
            cat_select,
            ui.button("搜索", icon_name="search", attrs="data-h2a-market-search-btn"),
            ui.button("加载更多", variant="secondary", size="sm", icon_name="chevron-down",
                      attrs="data-h2a-market-more", class_name="is-hidden"),
            gap="sm",
            class_name="ui-row-wrap plugin-toolbar",
        ),
        ui.row(
            ui.check("包含 Web UI/主题/市场类插件", id="h2a-market-showall",
                     attrs="data-h2a-market-showall"),
            ui.check("包含不兼容当前 runtime 的插件", id="h2a-market-incompat",
                     attrs="data-h2a-market-incompat"),
            ui.text("", size="xs", tone="muted", attrs="data-h2a-market-count"),
            gap="sm",
            class_name="ui-row-wrap plugin-toolbar",
        ),
        ui.text("", size="xs", tone="muted", attrs="data-h2a-market-status"),
        gap="xs",
    )
    return ui.stack(
        ui.card(
            src_list,
            add_form,
            ui.note(
                (
                    "插件市场由 system 维护市场源；仅 system 可导入/移除/更新插件。安装使用 npm spec 到当前用户 "
                    "profile，跨 macOS/Linux/Windows；切换会关闭运行泳道，新消息/新会话生效。"
                    if not can_manage
                    else "插件市场由 h2agent 自己维护市场源（默认 Awesome DSH Plugin index.json，也可添加其它兼容 "
                    "format=1 + plugins 的索引 URL）；服务端拉取并缓存 10 分钟；不读取本机 ~/.dsh。市场源保存在 "
                    ".h2/market_sources.json，可随 .h2 迁移；安装使用 npm spec 到当前用户 "
                    "sdk-preset，跨 macOS/Linux/Windows。"
                ),
                tone="info",
            ),
            title="插件市场源",
            subtitle="添加/删除市场索引；默认 Awesome DSH Plugin；仅 system 可管理",
            attrs="data-h2a-market-sources-card",
        ),
        ui.card(
            search_form,
            '<div class="plugin-list" data-h2a-market-results></div>',
            ui.note(
                "兼容性：默认显示 Agent 相关插件（分类，或描述/关键词含 tool/MCP/skill/agent/preset 的 web 分类）；"
                "安装前校验 npm 元数据含 dsh.bundle、engines.dsh 及 @deepseek-ai/dsh* peers，不兼容/缺 bundle/"
                "Web-only 直接拒绝；安装后同步所有用户 profile（含 node_modules）并关闭全部泳道。"
                "工具兼容：只读命名工具与 ops_* 文件工具、带路径参数的插件文件工具按 guard 路径守卫放行"
                "（工作区内允许、越界拒绝）；无路径参数的未知执行/写工具仍 system 审批、非 system 拒绝；"
                "插件技能/MCP 由 DSH runtime 注入使用（h2agent 目录暂不逐项列出）；插件预设仍仅 system 可用。",
                tone="info",
            ),
            title="搜索插件市场",
            subtitle="按 Agent 分类 + engines.dsh 兼容性筛选；安装后可在「插件」标签启停/移除",
            attrs="data-h2a-market",
        ),
        gap="lg",
    )


def _official_panel(ui: Any, data: dict[str, Any]) -> str:
    """# 官方插件（官网 API 列表 + system 安装/更新 + README 弹窗）。Official plugins panel."""
    role = str(data.get("role") or "user")
    role_attr = "system" if role == "system" else "other"
    can_manage = role == "system"
    toolbar = ui.row(
        ui.text(
            "来源：h2code 官网公开插件 API（仅审批通过条目；安装/更新前核对 sha256，最大 512MB）",
            size="xs",
            tone="muted",
            attrs="data-h2a-official-source",
        ),
        ui.button(
            "刷新",
            variant="secondary",
            size="sm",
            icon_name="refresh",
            attrs="data-h2a-official-refresh",
        ),
        gap="sm",
        class_name="plugin-toolbar",
    )
    status = ui.text(
        "切换到「官方插件」标签后加载官网列表。",
        size="xs",
        tone="muted",
        attrs='data-h2a-official-status role="status" aria-live="polite"',
    )
    updates = ui.note("", tone="warning", attrs="data-h2a-official-updates hidden")
    list_box = (
        '<div class="plugin-list" data-h2a-official-list '
        'data-h2a-official-role="' + role_attr + '"></div>'
    )
    readme_dialog = (
        '<dialog class="plugin-readme-dialog" data-h2a-official-readme-dialog '
        'aria-label="官方插件 README">'
        '<div class="plugin-readme-head">'
        '<div class="plugin-readme-heading">'
        '<strong data-h2a-official-readme-title>README</strong>'
        '<span class="plugin-readme-meta" data-h2a-official-readme-meta></span>'
        "</div>"
        '<button class="btn btn-secondary btn-sm" type="button" data-h2a-official-readme-close>'
        "关闭</button>"
        "</div>"
        '<div class="plugin-readme-body" data-h2a-official-readme-body></div>'
        "</dialog>"
    )
    note = ui.note(
        (
            "官方插件来自 h2code 官网插件 API；仅 system 可安装或更新。可更新条目显示「可更新至 vX」并在"
            "「官方插件」标签上提醒，更新沿用官方安装流程（重新确认条目、下载并核对 sha256、复用现有上传"
            "安装校验/注册/运行泳道刷新/审计）；安装或更新时会自动准备插件声明的 Python 依赖（h2agent.python，"
            "首次需要网络）。有 README 的条目可点「查看 README」（后端代理加载、前端安全渲染）。"
            "h2agent-learning、Browser Use、Computer Use、鲸鱼娘等已迁移至官方插件市场。"
            if can_manage
            else "官方插件来自 h2code 官网插件 API；当前角色可查看列表与 README，仅 system 可安装或更新。"
        ),
        tone="info",
    )
    return ui.card(
        ui.stack(toolbar, status, updates, list_box, note, readme_dialog, gap="sm"),
        title="官方插件",
        subtitle="h2code 官网审批通过的插件；可更新提醒 + README 查看 + 依赖准备；仅 system 可安装/更新",
        attrs='data-h2a-official data-h2a-official-role="' + role_attr + '"',
    )


def _content(ctx: Any, request: Any, ui: Any, data: dict[str, Any]) -> Any:
    """# 生成插件页内容（插件 / 插件市场 / 官方插件三个标签）。Build the plugin page."""
    role = str(data.get("role") or "user")
    public = role != "system"
    header = ui.page_head(
        "插件",
        (
            "插件是能力包：一个包内可含工具、MCP、Skill、模型与 API。展开可查看依赖、开源协议与"
            "当前用户配置，并按用户逐项启停内部资源。"
            if public
            else "插件是能力包：一个包内可含工具、MCP、Skill、模型与 API。展开可查看依赖、开源协议、"
            "配置与内部资源；system 可上传、安装和删除插件。"
        ),
        [
            ui.button("返回对话", variant="secondary", size="sm", icon_name="message", href="/"),
            ui.button("刷新目录", variant="secondary", size="sm", icon_name="refresh", href="/plugins"),
        ],
        icon_name="plugin",
    )
    note = ui.note(
        (
            "系统默认插件默认开启；其他插件按用户启停，非系统默认插件默认关闭，需要手动启用。"
            "启用插件后其内部工具/MCP/Skill 默认全部开启，可按用户逐项关闭。插件配置按用户保存。"
            "普通用户不能上传、安装或删除插件。"
            if public
            else "系统默认插件默认开启；其他插件按用户启停，非系统默认插件默认关闭，需要手动启用。"
            "上传、安装、删除仅 system 可操作；各用户可启停自己的插件、逐项开关内部资源，并填写自己的配置。"
        )
        + " 启停或保存配置会关闭当前用户运行泳道，进行中的生成会中断；新消息/新会话按新配置启动。",
        tone="info",
    )
    error = ui.error_line(attrs="data-h2a-plugin-error")
    ok_line = ui.text("", size="sm", tone="success", attrs="data-h2a-plugin-ok")
    tabs = _tabs(ui, data)
    plugins_panel = ui.stack(_plugin_bundles_card(ui, data), gap="lg")
    market_panel = _market_panel(ui, data)
    official_panel = _official_panel(ui, data)
    panels = (
        _panel("plugins", plugins_panel, active=True)
        + _panel("market", market_panel)
        + _panel("official", official_panel)
    )
    content = ui.stack(
        header,
        note,
        error,
        ok_line,
        tabs,
        panels,
        gap="md",
        class_name="ui-page plugin-page",
    )
    return ui.page(
        ctx,
        request,
        active="plugins",
        title="插件",
        content=content,
        extra_css=[
            "/static/css/h2agent.css",
            "/static/css/h2a-pages.css",
            "/static/css/h2a-features.css",
        ],
        extra_js=["/static/js/pages/plugins.js"],
    )


def render(ctx: Any, request: Any, ui: Any, data: dict[str, Any]) -> Any:
    """# 渲染插件页（路由适配器入口）。Render the plugins page."""
    return _content(ctx, request, ui, data)
