"""
# h2agent 共享侧栏与工作区目录选择器 / h2agent shared sidebar and workspace picker

所有 h2agent 外壳页面共用的侧栏工作区/会话树标记（新会话 + 工作区标题/搜索/视图/添加 + 树容器）
与目录选择器模态标记（浏览/面包屑/新建/删除空目录/选择当前目录）。chat 页仍由 h2agent.js
初始化，其余页面由 sidebar.js 初始化；picker 模态由 workspace-picker.js 绑定。
Shared sidebar workspace/session tree markup (new session + workspace header/search/view/add +
tree host) and the directory picker modal markup (browse / breadcrumbs / new folder / delete empty
/ select). The chat page is still initialized by h2agent.js; other pages use sidebar.js; the
picker modal is wired by workspace-picker.js.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from .icons import icon


def workspace_sidebar() -> str:
    """# 侧栏工作区/会话树（DSH 风格：搜索/视图/添加 + 分组会话）。Workspace/session tree."""
    return (
        '<div class="side-block side-ws">'
        '<div class="side-block-head"><span class="side-block-title">工作区</span>'
        '<div class="side-block-actions">'
        f'<button class="icon-btn xs" type="button" data-h2a-search-toggle title="搜索会话" '
        f'aria-label="搜索会话">{icon("search")}</button>'
        f'<button class="icon-btn xs" type="button" data-h2a-view-toggle title="视图选项" '
        f'aria-label="视图选项">{icon("sliders")}</button>'
        f'<button class="icon-btn xs" type="button" data-h2a-workspace-more title="管理工作区" '
        f'aria-label="管理工作区" aria-haspopup="menu" aria-expanded="false" '
        f'aria-controls="h2a-workspace-more-menu">{icon("more")}</button>'
        f'<button class="icon-btn xs" type="button" data-h2a-workspace-add title="添加工作区" '
        f'aria-label="添加工作区">{icon("plus")}</button>'
        "</div></div>"
        '<div class="side-search side-search-pop" data-h2a-search-wrap hidden>'
        f'{icon("search", "", 15)}'
        '<input type="search" data-h2a-search placeholder="搜索会话" aria-label="搜索会话"></div>'
        '<div class="side-view-menu" data-h2a-view-menu hidden>'
        '<label class="switch-line"><input type="checkbox" data-h2a-archived>'
        "<span>显示归档会话</span></label>"
        f'<button class="side-view-action" type="button" data-h2a-workspace-default '
        f'title="将当前工作区设为新会话默认">{icon("bookmark", "", 14)}'
        "<span>设为默认工作区</span></button>"
        "</div>"
        '<div class="side-view-menu side-ws-more-menu" id="h2a-workspace-more-menu" '
        'data-h2a-workspace-more-menu role="menu" aria-label="管理工作区" hidden>'
        '<div class="side-ws-more-title">管理工作区</div>'
        '<div class="side-ws-more-list" data-h2a-workspace-more-list></div>'
        "</div>"
        '<div class="side-ws-tree" data-h2a-sessions></div>'
        '<select class="side-select" data-h2a-workspace aria-label="工作区" hidden></select>'
        '<div class="side-hint" data-h2a-workspace-hint hidden></div>'
        "</div>"
    )


def workspace_picker() -> str:
    """# 工作区目录选择器模态标记（全页共用；JS 按角色调用 browse/mkdir/delete_dir/add）。"""
    close_ico = icon("close", "", 18)
    up_ico = icon("arrow-up", "", 17)
    refresh_ico = icon("refresh", "", 17)
    plus_ico = icon("plus", "", 15)
    folder_ico = icon("folder", "", 15)
    return (
        '<div class="wsp" data-h2a-wsp hidden>'
        '<div class="wsp-scrim" data-h2a-wsp-scrim></div>'
        '<div class="wsp-dialog" data-h2a-wsp-dialog role="dialog" aria-modal="true" '
        'aria-labelledby="h2a-wsp-title">'
        '<div class="wsp-head"><div class="wsp-head-copy">'
        '<h2 class="wsp-title" id="h2a-wsp-title" data-h2a-wsp-title>添加工作区</h2>'
        '<p class="wsp-role" data-h2a-wsp-role></p></div>'
        f'<button class="icon-btn" type="button" data-h2a-wsp-close title="关闭" '
        f'aria-label="关闭">{close_ico}</button></div>'
        '<div class="wsp-path-row">'
        f'<button class="icon-btn wsp-up" type="button" data-h2a-wsp-up title="上一级目录" '
        f'aria-label="上一级目录">{up_ico}</button>'
        '<div class="wsp-path" data-h2a-wsp-path title="当前目录">/</div>'
        f'<button class="icon-btn" type="button" data-h2a-wsp-refresh title="刷新目录" '
        f'aria-label="刷新目录">{refresh_ico}</button></div>'
        '<nav class="wsp-crumbs" data-h2a-wsp-breadcrumb aria-label="目录路径"></nav>'
        '<div class="wsp-tools">'
        f'<button class="btn btn-secondary btn-sm" type="button" data-h2a-wsp-new>'
        f'{plus_ico}<span>新建文件夹</span></button>'
        '<span class="wsp-tools-hint" data-h2a-wsp-tools-hint></span></div>'
        '<form class="wsp-new-form" data-h2a-wsp-new-form hidden>'
        '<input class="input" type="text" data-h2a-wsp-new-name '
        'placeholder="新文件夹名称（单层目录）" maxlength="80" autocomplete="off" '
        'aria-label="新文件夹名称">'
        '<button class="btn btn-primary btn-sm" type="submit" data-h2a-wsp-new-ok>创建</button>'
        '<button class="btn btn-secondary btn-sm" type="button" '
        'data-h2a-wsp-new-cancel>取消</button></form>'
        '<div class="wsp-error" data-h2a-wsp-error role="alert" hidden></div>'
        '<div class="wsp-body">'
        '<div class="wsp-loading" data-h2a-wsp-loading hidden>正在读取目录…</div>'
        '<div class="wsp-empty" data-h2a-wsp-empty hidden></div>'
        '<div class="wsp-list" data-h2a-wsp-list role="list"></div></div>'
        '<div class="wsp-foot">'
        '<div class="wsp-foot-hint" data-h2a-wsp-hint></div>'
        '<div class="wsp-foot-actions">'
        '<button class="btn btn-secondary" type="button" data-h2a-wsp-cancel>取消</button>'
        f'<button class="btn btn-primary" type="button" data-h2a-wsp-select>{folder_ico}'
        "<span>添加为工作区</span></button></div></div>"
        "</div></div>"
    )
