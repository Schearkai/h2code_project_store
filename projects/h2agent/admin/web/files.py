"""
# h2agent 文件管理页渲染实现 / h2agent file manager page renderer

由 http/files.py 路由适配器（ctx.module.load_module("h2agent/admin/web/files")）加载并渲染
GET /files：左侧菜单「文件管理」；按当前用户已添加的工作区浏览/编辑/新建/上传/下载/打包/删除，另有
本人回收站（恢复/永久删除/清空）；文本使用本地 CodeMirror 5 + Monokai 主题在线编辑保存，图片与
下载/zip 通过 30 分钟有效的静态临时链接（http/static/files-tmp/<user>/<token>/）访问；隐藏
.git/.h2agent 等内部项，.tmp 可见；视频与二进制仅下载；路径与权限由 /api/files 强制。页面复用
h2agent UI 组件与样式（h2a-files.css 只做文件布局/编辑器补充，资源统一 h2a-* 命名，避免与 sys 旧
文件管理资源冲突）。PAGE 元数据、路由/方法校验、登录守卫与工作区数据装载保留在 http 适配器中。

Renderer for GET /files loaded by the http/files.py route adapter: file manager for the user's
registered workspaces plus personal trash; Monokai editor for text; 30-minute temp static links for
image preview/download/zip; internal paths hidden; video/binary download only. Uses h2agent UI kit;
h2a-* assets only (no sys /files asset reuse). PAGE metadata, route/method checks, auth guard and
workspace loading stay in the http adapter.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

_CM = "/static/vendor/h2a-codemirror"


def _assets() -> tuple[list[str], list[str]]:
    """# 页面样式与脚本（h2a-* 命名空间；CodeMirror Monokai 离线资源）。Page CSS/JS assets."""
    styles = [
        "/static/css/h2agent.css",
        "/static/css/h2a-pages.css",
        _CM + "/codemirror.min.css",
        _CM + "/theme/monokai.min.css",
        _CM + "/addon/dialog/dialog.min.css",
        "/static/css/h2a-files.css",
    ]
    modes = (
        "python/python.min.js",
        "javascript/javascript.min.js",
        "json/json.min.js",
        "css/css.min.js",
        "xml/xml.min.js",
        "htmlmixed/htmlmixed.min.js",
        "markdown/markdown.min.js",
        "yaml/yaml.min.js",
        "shell/shell.min.js",
    )
    addons = (
        "addon/edit/matchbrackets.min.js",
        "addon/edit/closebrackets.min.js",
        "addon/search/searchcursor.min.js",
        "addon/search/search.min.js",
        "addon/dialog/dialog.min.js",
        "addon/selection/active-line.min.js",
    )
    scripts = [
        _CM + "/codemirror.min.js",
        *(_CM + "/mode/" + mode for mode in modes),
        *(_CM + "/" + addon for addon in addons),
        "/static/js/h2a-editor.js",
        "/static/js/pages/h2a-files.js",
    ]
    return styles, scripts


def _workspace_options(rows: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """# 工作区下拉选项（非 system 仅虚拟 display_path）。Workspace select options."""
    options: list[tuple[str, str]] = []
    for row in rows:
        label = str(row.get("display_path") or row.get("name") or "/")
        if row.get("default"):
            label += "（默认）"
        options.append((str(row.get("id") or ""), label))
    return options


def _content(
    ctx: Any, request: Any, ui: Any, role: str, workspaces: list[dict[str, Any]], default_id: str
) -> Any:
    """# 生成文件管理页内容。Build the file manager page."""
    public = role != "system"
    header = ui.page_head(
        "文件管理",
        (
            "浏览/编辑自己的已添加工作区，管理回收站；文本使用 Monokai 编辑器，图片预览与下载走 30 分钟临时链接。"
            if public
            else "浏览/编辑当前用户已添加的工作区（根仓库 + 自有 workspace），管理回收站；文本使用 Monokai 编辑器，"
            "图片预览与下载/打包走 30 分钟临时链接。"
        ),
        [
            ui.button("返回对话", variant="secondary", size="sm", icon_name="message", href="/"),
            ui.button("刷新", variant="secondary", size="sm", icon_name="refresh", href="/files"),
        ],
        icon_name="files",
    )
    note = ui.note(
        (
            "仅可访问自己的已添加工作区与回收站；隐藏 .git / .h2agent，.tmp 可见；不显示真实绝对路径。"
            if public
            else "默认工作区为仓库根与自有 workspace；隐藏 .git / .h2agent / .h2 / run / sys 数据等内部项。"
        )
        + " 删除默认进回收站（rm 关闭则直删）；.tmp 跨轮保留，停止/删除会话时清理，也可手动清理。"
        " 图片/下载/zip 使用 30 分钟临时链接；视频与其他二进制仅下载。",
        tone="info",
    )
    error = ui.error_line(attrs="data-fm-error")
    ok = '<div class="h2a-files-ok" data-fm-ok role="status" hidden></div>'
    tabs = (
        '<div class="plugin-tabs" data-fm-tabs role="tablist">'
        '<button class="plugin-tab is-active" type="button" data-fm-tab="files" role="tab" '
        'aria-selected="true">' + ui.icon("folder", "", 16) + '<span>文件</span></button>'
        '<button class="plugin-tab" type="button" data-fm-tab="trash" role="tab" '
        'aria-selected="false">' + ui.icon("trash", "", 16)
        + '<span>回收站</span><span class="plugin-tab-count" data-fm-trash-count>0</span></button>'
        "</div>"
    )
    ws_select = ui.select(
        id="h2a-files-workspace",
        options=_workspace_options(workspaces),
        selected=default_id,
        attrs="data-fm-workspace",
        label="当前工作区",
        title="选择已添加的工作区",
    )
    toolbar = ui.row(
        ws_select,
        ui.button("上一级", variant="secondary", size="sm", icon_name="arrow-up", attrs="data-fm-up"),
        ui.button(
            "刷新", variant="secondary", size="sm", icon_name="refresh", attrs="data-fm-refresh"
        ),
        '<span class="h2a-files-spacer"></span>',
        ui.button("新建文件", variant="secondary", size="sm", icon_name="file-plus",
                  attrs="data-fm-new-file"),
        ui.button("新建目录", variant="secondary", size="sm", icon_name="folder",
                  attrs="data-fm-new-dir"),
        ui.button("上传", variant="primary", size="sm", icon_name="upload",
                  attrs="data-fm-upload-btn"),
        ui.button("打包当前目录", variant="secondary", size="sm", icon_name="archive",
                  attrs="data-fm-zip"),
        ui.button("清理 .tmp", variant="secondary", size="sm", icon_name="trash",
                  attrs="data-fm-clean-tmp"),
        '<input type="file" class="h2a-files-file-input" data-fm-upload-input aria-hidden="true">',
        gap="sm",
        align="center",
        class_name="ui-row-wrap h2a-files-toolbar",
    )
    crumb = '<div class="h2a-files-crumb" data-fm-breadcrumb aria-label="当前路径"></div>'
    pane_left_head = (
        '<div class="h2a-files-pane-head">'
        '<h3 class="h2a-files-pane-title">目录</h3>'
        '<p class="h2a-files-pane-sub">点击进入目录；文本可编辑、图片可预览、其他可下载；支持打包/删除</p>'
        "</div>"
    )
    pane_right_head = (
        '<div class="h2a-files-pane-head">'
        '<h3 class="h2a-files-pane-title">文件内容</h3>'
        '<p class="h2a-files-pane-sub">文本：Monokai 编辑器，Ctrl/Cmd+S 保存；图片：30 分钟临时预览；'
        "视频/二进制：仅下载</p></div>"
    )
    head = ui.row(
        ui.strong("未选择文件", attrs="data-fm-file-name"),
        ui.text("", size="xs", tone="muted", attrs="data-fm-file-meta"),
        '<span data-fm-dirty hidden>' + ui.badge("未保存", "warning") + "</span>",
        '<span class="h2a-files-spacer"></span>',
        ui.button("保存", variant="primary", size="sm", icon_name="save",
                  attrs="data-fm-save disabled"),
        ui.button("下载", variant="secondary", size="sm", icon_name="download",
                  attrs="data-fm-download disabled"),
        ui.button("删除", variant="secondary", size="sm", icon_name="trash",
                  attrs="data-fm-delete disabled"),
        ui.button("关闭", variant="secondary", size="sm", icon_name="close",
                  attrs="data-fm-close disabled"),
        gap="sm",
        align="center",
        class_name="ui-row-wrap h2a-files-editor-head",
    )
    stage = (
        '<div class="h2a-files-empty" data-fm-empty>从左侧选择文件：文本可在线编辑（Monokai），图片可预览，'
        "视频/其他二进制仅下载；点击目录进入。</div>"
        '<div class="h2a-files-preview" data-fm-image hidden>'
        '<img data-fm-img alt="图片预览">'
        '<div class="h2a-files-hint" data-fm-image-meta></div></div>'
        '<div class="h2a-files-preview" data-fm-downloadonly hidden>'
        '<div class="h2a-files-hint" data-fm-downloadonly-text></div>'
        '<button type="button" class="btn btn-primary btn-sm" data-fm-downloadonly-btn>'
        "下载文件</button></div>"
        '<div class="h2a-files-editor-wrap" data-fm-editor-wrap hidden>'
        '<textarea id="h2a-files-code" class="h2a-files-code" data-fm-textarea '
        'spellcheck="false" hidden></textarea></div>'
        '<div class="h2a-files-status" data-fm-status>就绪</div>'
    )
    left_pane = (
        '<div class="h2a-files-pane h2a-files-list-pane">' + pane_left_head
        + '<div class="h2a-files-list" data-fm-list>'
        '<div class="h2a-files-empty">正在加载…</div></div></div>'
    )
    right_pane = (
        '<div class="h2a-files-pane h2a-files-editor-pane">' + pane_right_head
        + '<div class="h2a-files-editor-body">' + ui.stack(head, stage, gap="sm") + "</div></div>"
    )
    main_card = ui.card(
        '<div class="h2a-files-toolbar-wrap">' + ui.stack(toolbar, crumb, gap="sm") + "</div>"
        + '<div class="h2a-files-split">' + left_pane + right_pane + "</div>",
        class_name="h2a-files-main-card",
        attrs="data-fm-main-card",
    )
    files_view = "<section data-fm-files-view>" + main_card + "</section>"
    trash_head = ui.row(
        ui.text(
            "只显示当前用户回收站；恢复按原路径写回，目标已存在则拒绝；永久删除不可恢复。",
            size="xs",
            tone="muted",
        ),
        '<span class="h2a-files-spacer"></span>',
        ui.button("清空回收站", variant="secondary", size="sm", icon_name="trash",
                  attrs="data-fm-trash-empty disabled"),
        gap="sm",
        align="center",
        class_name="ui-row-wrap h2a-files-trash-head",
    )
    trash_view = (
        "<section data-fm-trash-view hidden>"
        + ui.card(
            ui.stack(
                trash_head,
                '<div class="h2a-files-list" data-fm-trash-list>'
                '<div class="h2a-files-empty">正在加载回收站…</div></div>',
                gap="sm",
            ),
            title="我的回收站",
            subtitle="恢复按原始路径写回（不覆盖同名文件）；支持单条永久删除与清空",
            attrs="data-fm-trash-card",
        )
        + "</section>"
    )
    content = ui.stack(
        header,
        note,
        error,
        ok,
        tabs,
        files_view,
        trash_view,
        gap="md",
        class_name="ui-page h2a-files-page",
    )
    styles, scripts = _assets()
    return ui.page(
        ctx,
        request,
        active="files",
        title="文件管理",
        content=content,
        extra_css=styles,
        extra_js=scripts,
        allowed_roles={"system", "admin", "developer", "user"},
    )


def render(
    ctx: Any,
    request: Any,
    ui: Any,
    role: str,
    workspaces: list[dict[str, Any]],
    default_id: str,
) -> Any:
    """# 渲染文件管理页（路由适配器入口）。Render the file manager page."""
    return _content(ctx, request, ui, role, workspaces, default_id)
