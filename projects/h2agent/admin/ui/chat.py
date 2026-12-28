"""
# h2agent UI 对话页 / h2agent UI chat page

h2agent 独立产品外壳下的对话页组件：侧栏工作区/会话区、顶栏会话标题/配置/团队、Hero 空态容器、
Markdown/工具时间线消息区、加载配置 popover、输入区（附件/发送/停止）、团队抽屉与提示容器。
页面 index.py 只负责 ui = ctx.module.load_module("h2agent/admin/ui") 并调用 chat_page。
Chat page component for h2agent's standalone shell: header/sidebar slots, hero/messages containers,
config popover, composer, team drawer and toast/drop hosts; index.py only calls ui.chat_page.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from .icons import icon as _icon
from .shell import guard as shell_guard
from .shell import page as shell_page
from .sidebar import workspace_sidebar

PAGE = {"name": "对话", "icon": "message", "order": 0}

_CM = "/static/vendor/h2a-codemirror"
_CM_MODES = (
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
_CM_ADDONS = (
    "addon/edit/matchbrackets.min.js",
    "addon/edit/closebrackets.min.js",
    "addon/search/searchcursor.min.js",
    "addon/search/search.min.js",
    "addon/dialog/dialog.min.js",
    "addon/selection/active-line.min.js",
)


def _code_preview_assets() -> tuple[list[str], list[str]]:
    """# 右侧代码预览的 CodeMirror Monokai 资源。CodeMirror assets for right-side previews."""
    styles = [
        _CM + "/codemirror.min.css",
        _CM + "/theme/monokai.min.css",
        _CM + "/addon/dialog/dialog.min.css",
    ]
    scripts = [
        _CM + "/codemirror.min.js",
        *(_CM + "/mode/" + mode for mode in _CM_MODES),
        *(_CM + "/" + addon for addon in _CM_ADDONS),
        "/static/js/h2a-editor.js",
    ]
    return styles, scripts


def _is_system_page(ctx: Any, request: Any) -> bool:
    """# 当前页面角色是否 system。Whether the current page actor is system."""
    actor, _redirect = shell_guard(ctx, request)
    if actor is None:
        return False
    profile = actor[1] or {}
    return str(profile.get("role") or "user") == "system"



def _topbar_extra(icon: Any, is_system: bool = True) -> str:
    """# 顶栏会话标题、计数 chip 与侧栏切换。Topbar title, count chips and sidebar toggle.

    0.17 UI 调整：保留侧栏切换按钮（打开文件/变更/终端/诊断 4 个功能），仅移除其后的分支/导出/命令面板/新会话图标；
    新会话在侧栏 .side-new，导出/分支/命令面板仍可在 Ctrl+K 命令面板与 /export、/branch 使用。
    """
    side_title = "会话侧栏（文件 / 变更 / 终端 / 诊断）" if is_system else "会话侧栏（文件 / 变更 / 诊断）"
    return (
        '<div class="chat-head">'
        '<div class="chat-head-copy"><div class="chat-title-row"><div class="chat-title" data-h2a-title>新会话</div>'
        '<span class="chat-mode-chip" data-h2a-mode-chip>standard</span></div>'
        '<div class="chat-meta" data-h2a-meta>选择工作区与模式后发送消息</div></div>'
        '<div class="chat-head-actions">'
        f'<button class="chat-count-chip" type="button" data-h2a-subagents-chip hidden '
        f'title="查看子智能体">{icon("users", "", 14)}<span data-h2a-subagents-count>0</span><span class="chip-label"> 个子智能体</span></button>'
        f'<button class="chat-count-chip" type="button" data-h2a-jobs-chip hidden '
        f'title="查看后台任务">{icon("layers", "", 14)}<span data-h2a-jobs-count>0</span><span class="chip-label"> 个后台任务</span></button>'
        f'<button class="chat-count-chip longrun-chip" type="button" data-h2a-longrun-chip hidden '
        f'title="查看长任务" aria-haspopup="dialog" aria-expanded="false">'
        f'{icon("clock", "", 14)}<span data-h2a-longrun-label>长任务</span>'
        f'<span class="longrun-chip-status" data-h2a-longrun-status hidden></span>'
        f'<span class="chip-label" data-h2a-longrun-detail hidden></span></button>'
        f'<button class="icon-btn" type="button" data-h2a-side-toggle aria-controls="h2a-side" '
        f'aria-expanded="false" title="{side_title}" aria-label="切换会话侧栏">'
        f'{icon("sidebar", "", 17)}</button>'
        "</div></div>"
    )


def _config_popover(icon: Any) -> str:
    """# 会话设置 popover（只保留团队与 rm 回收站；其余在输入区芯片/菜单）。Compact session settings."""
    return (
        '<div class="config-pop" data-h2a-config hidden>'
        '<div class="pop-head"><strong>会话设置</strong>'
        f'<button class="icon-btn xs" type="button" data-h2a-config-close '
        f'aria-label="关闭">{icon("close", "", 16)}</button></div>'
        '<div class="pop-row pop-row-stack">'
        '<label class="check-pill"><input type="checkbox" data-h2a-team>'
        "<span>团队模式（子代理 / 团队工具）</span></label>"
        '<label class="check-pill"><input type="checkbox" data-h2a-rm>'
        "<span>rm 进回收站（删除可恢复）</span></label>"
        "</div>"
        '<div class="pop-note">团队与 rm 在发送时同步；rm 默认开启。模式、工作区、安全级别、'
        "模型与推理请用输入区的对应芯片/菜单调整；核心写入与删除仍需单次或本会话授权。</div>"
        "</div>"
    )


def _composer(icon: Any) -> str:
    """# 输入区（DSH 风格：上下文/权限/模型/状态/菜单）。DSH-like composer markup."""
    return (
        '<div class="chat-dock">'
        '<button class="chat-to-bottom" type="button" data-h2a-to-bottom aria-label="回到底部" '
        'data-tip-title="回到底部" data-tip-desc="返回最新信息：一键回到对话底部并恢复自动跟随" hidden>'
        f'{icon("chevron-down", "", 18)}</button>'
        '<div class="chat-dock-inner">'
        f"{_config_popover(icon)}"
        '<div class="composer-hidden-state" hidden aria-hidden="true">'
        '<select data-h2a-preset></select>'
        '<select data-h2a-permission></select>'
        '<select data-h2a-model></select>'
        '<select data-h2a-reasoning></select>'
        "</div>"
        '<div class="pending-zone" data-h2a-approvals></div>'
        '<div class="pending-zone" data-h2a-questions></div>'
        '<section class="h2a-goal-dock" data-h2a-goal-dock hidden aria-label="目标"></section>'
        '<section class="h2a-todo-dock" data-h2a-todo-dock hidden aria-label="任务"></section>'
        '<div class="composer-context">'
        '<button class="ctx-chip" type="button" data-h2a-ws-toggle title="切换工作区">'
        f'{icon("folder", "", 15)}<span data-h2a-ctx-ws>工作区</span>'
        f'{icon("chevron-down", "chip-chevron", 12)}</button>'
        '<button class="ctx-chip" type="button" data-h2a-mode-toggle title="切换模式">'
        f'{icon("layers", "", 15)}<span data-h2a-ctx-mode>Standard</span>'
        f'{icon("chevron-down", "chip-chevron", 12)}</button>'
        f'<button class="composer-chip team-trigger" type="button" data-h2a-team-toggle '
        f'title="团队与子代理">{icon("users", "", 15)}<span>团队</span>'
        '<span class="count-badge" data-h2a-team-count hidden>0</span></button>'
        f'<button class="icon-btn ctx-more" type="button" data-h2a-config-toggle '
        f'title="会话设置（团队 / rm 回收站）" aria-label="会话设置">{icon("sliders", "", 15)}</button>'
        '<span data-h2a-config-summary hidden></span>'
        '</div>'
        '<div class="composer" data-h2a-composer>'
        '<div class="queue-dock" data-h2a-queue hidden></div>'
        '<div class="composer-files" data-h2a-files></div>'
        '<textarea class="composer-input" data-h2a-input rows="1" '
        'placeholder="发消息或创建任务，/ 调用指令，@ 文件或对话" '
        'aria-label="发消息或创建任务，/ 调用指令，@ 文件或对话"></textarea>'
        '<div class="composer-bar">'
        '<div class="composer-tools">'
        f'<button class="icon-btn composer-attach plus-trigger" type="button" data-h2a-plus-toggle '
        f'title="添加文件或调用指令" aria-label="添加文件或调用指令">{icon("plus", "", 18)}</button>'
        '<input type="file" data-h2a-file multiple hidden>'
        f'<button class="composer-chip perm-trigger" type="button" data-h2a-perm-toggle '
        f'title="访问模式（沙箱与审批）">{icon("shield-check", "", 15)}'
        '<span data-h2a-perm-label>工作区内修改</span>'
        f'{icon("chevron-down", "chip-chevron", 12)}</button>'
        "</div>"
        '<div class="composer-send">'
        f'<button class="composer-chip model-trigger" type="button" data-h2a-model-toggle '
        f'title="选择模型与推理等级">{icon("cpu", "", 15)}'
        '<span data-h2a-model-label>deepseek-flash</span>'
        '<span class="model-effort" data-h2a-reasoning-label></span>'
        f'{icon("chevron-down", "chip-chevron", 12)}</button>'
        '<span class="composer-stats" data-h2a-stats></span>'
        f'<button class="icon-btn stop-btn" type="button" data-h2a-stop title="停止本轮" '
        f'aria-label="停止" hidden>{icon("pause", "", 16)}</button>'
        '<button class="icon-btn steer-btn" type="button" data-h2a-steer '
        'title="补充插队：不停止当前轮，把新指令交给模型在下一步调整" aria-label="补充插队" hidden>&#8593;</button>'
        f'<button class="send-btn" type="button" data-h2a-send title="发送（Enter）" '
        f'aria-label="发送">{icon("send", "", 17)}</button>'
        "</div></div></div>"
        '<div class="composer-foot"><span class="composer-hint-desk">'
        '<span class="kbd">Enter</span> 发送 · '
        '<span class="kbd">Shift</span>+<span class="kbd">Enter</span> 换行 · '
        '<span class="kbd">/</span> 指令 · <span class="kbd">@</span> 对话/文件 · '
        '<span class="kbd">Ctrl</span>+<span class="kbd">K</span> 命令</span>'
        '<span data-h2a-file-hint></span></div>'
        '<div class="chat-status" data-h2a-status>'
        '<span class="status-item status-step"><span class="status-dot" data-h2a-status-dot></span>'
        '<span data-h2a-status-step>就绪</span></span>'
        f'<button class="status-item stat-pill" type="button" data-h2a-status-progress data-h2a-stat="activity" aria-haspopup="dialog" aria-expanded="false" title="会话统计（点击查看）">'
        f'{icon("gauge", "stat-ico", 14)}<span class="stat-label" data-h2a-status-progress-text>0 轮 0 步</span></button>'
        f'<button class="status-item stat-pill" type="button" data-h2a-status-tokens data-h2a-stat="usage" aria-haspopup="dialog" aria-expanded="false" title="Token 用量（点击查看）">'
        f'{icon("database", "stat-ico", 14)}<span class="stat-label" data-h2a-status-tokens-text>Token —</span></button>'
        '<button class="status-item stat-pill stat-context" type="button" data-h2a-status-context data-h2a-stat="context" aria-haspopup="dialog" aria-expanded="false" title="上下文占用（点击查看）">'
        '<svg class="ctx-ring" viewBox="0 0 14 14" width="14" height="14" aria-hidden="true">'
        '<circle class="ctx-ring-track" cx="7" cy="7" r="5.5"></circle>'
        '<circle class="ctx-ring-fill" data-h2a-context-ring cx="7" cy="7" r="5.5" transform="rotate(-90 7 7)"></circle>'
        '</svg><span class="stat-label" data-h2a-status-context-text>—</span></button>'
        '<span class="status-spacer"></span>'
        '<span class="status-item status-elapsed" data-h2a-status-elapsed></span>'
        '</div>'
        '<div class="stat-dialog" data-h2a-stat-dialog role="dialog" aria-label="会话统计" hidden></div>'
        '<div class="slash-menu" data-h2a-slash hidden></div>'
        '<div class="composer-menu mode-menu" data-h2a-mode-menu hidden></div>'
        '<div class="composer-menu ws-menu" data-h2a-workspace-menu hidden></div>'
        '<div class="composer-menu plus-menu" data-h2a-plus-menu hidden></div>'
        '<div class="composer-menu perm-menu" data-h2a-perm-menu hidden></div>'
        '<div class="composer-menu model-menu" data-h2a-model-menu hidden></div>'
        '<div class="composer-menu at-menu" data-h2a-at-menu hidden></div>'
        "</div></div>"
    )


def _team_drawer(icon: Any) -> str:
    """# 团队与子代理抽屉。Team drawer markup."""
    return (
        '<div class="team-scrim" data-h2a-team-scrim hidden></div>'
        '<aside class="team-drawer" data-h2a-team-panel hidden aria-label="团队与子代理">'
        '<div class="team-head"><div class="team-head-copy"><strong>团队与子代理</strong>'
        "<span>来自 DSH 会话树的子代理活动与 team_task 任务板</span></div>"
        f'<button class="icon-btn" type="button" data-h2a-team-close aria-label="关闭">'
        f'{icon("close", "", 18)}</button></div>'
        '<div class="team-body" data-h2a-team-body></div></aside>'
    )


def _longrun_drawer(icon: Any) -> str:
    """# 长任务抽屉（状态/等待/检查点/预算/确认/控制）。Long-run task drawer markup."""
    return (
        '<div class="team-scrim longrun-scrim" data-h2a-longrun-scrim hidden></div>'
        '<aside class="team-drawer longrun-drawer" data-h2a-longrun-panel hidden aria-label="长任务">'
        '<div class="team-head"><div class="team-head-copy"><strong>长任务</strong>'
        '<span data-h2a-longrun-head-sub>等待 / 唤醒 / 检查点 / 预算</span></div>'
        '<div class="longrun-head-actions">'
        f'<button class="icon-btn xs" type="button" data-h2a-longrun-refresh title="刷新长任务" '
        f'aria-label="刷新长任务">{icon("refresh", "", 16)}</button>'
        f'<button class="icon-btn" type="button" data-h2a-longrun-close aria-label="关闭">'
        f'{icon("close", "", 18)}</button></div></div>'
        '<div class="team-body longrun-body" data-h2a-longrun-body></div></aside>'
    )


def _agent_view(icon: Any) -> str:
    """# 子代理会话查看层（一次性只读 / 可复用带输入框）。Subagent session viewer overlay."""
    return (
        '<section class="agent-view" data-h2a-agent-view hidden aria-label="子代理会话">'
        '<header class="agent-view-head">'
        f'<button class="icon-btn" type="button" data-h2a-agent-back title="返回主会话" '
        f'aria-label="返回主会话">{icon("chevron-left", "", 18)}</button>'
        '<div class="agent-view-copy"><div class="agent-view-title-row">'
        '<span class="agent-view-dot" data-h2a-agent-dot></span>'
        '<strong class="agent-view-title" data-h2a-agent-title>子代理</strong>'
        '<span class="agent-mode-tag" data-h2a-agent-mode></span>'
        '<span class="agent-view-status" data-h2a-agent-status></span>'
        '</div><div class="agent-view-meta" data-h2a-agent-meta></div>'
        '<div class="agent-view-stats" data-h2a-agent-stats></div></div>'
        f'<button class="icon-btn" type="button" data-h2a-agent-close title="关闭" '
        f'aria-label="关闭子代理会话">{icon("close", "", 18)}</button>'
        '</header>'
        '<div class="agent-view-path" data-h2a-agent-path hidden></div>'
        '<div class="agent-view-children" data-h2a-agent-children hidden></div>'
        '<div class="agent-view-body" data-h2a-agent-scroll><div class="agent-view-inner">'
        '<div class="agent-view-loading" data-h2a-agent-loading hidden>正在加载子代理会话…</div>'
        '<div class="agent-view-error" data-h2a-agent-error role="alert" hidden></div>'
        '<div class="agent-view-items" data-h2a-agent-items></div>'
        '</div></div>'
        '<div class="agent-view-readonly" data-h2a-agent-readonly hidden></div>'
        '<div class="queue-dock agent-dock" data-h2a-agent-queue hidden></div>'
        '<form class="agent-view-composer" data-h2a-agent-composer hidden>'
        '<textarea class="composer-input" data-h2a-agent-input rows="1" '
        'placeholder="继续给子代理发消息…（Enter 排队，Ctrl+Enter 插队，Shift+Enter 换行）" '
        'aria-label="继续给子代理发消息"></textarea>'
        '<button class="icon-btn steer-btn" type="button" data-h2a-agent-steer '
        'title="补充插队：不停止当前轮，把新指令交给模型在下一步调整" aria-label="补充插队" hidden>&#8593;</button>'
        f'<button class="send-btn" type="submit" data-h2a-agent-send title="发送给子代理" '
        f'aria-label="发送给子代理">{icon("send", "", 17)}</button>'
        '</form>'
        '</section>'
    )


def chat_page(ctx: Any, request: Any) -> Any:
    """# 生成对话页并交给独立外壳。Build chat page through standalone shell."""
    icon = _icon
    is_system = _is_system_page(ctx, request)
    terminal_hidden = "" if is_system else " hidden"
    preview_css, preview_js = _code_preview_assets()
    content = (
        '<div class="chat-layout">'
        '<div class="chat-shell">'
        '<div class="chat-error" data-h2a-error hidden></div>'
        '<div class="chat-tabs" data-h2a-tabs hidden role="tablist" aria-label="会话视图">'
        '<button class="chat-tab is-active" type="button" role="tab" data-h2a-tab="chat" aria-selected="true" '
        'title="对话：消息、思考、代码、命令、读取图片与工具流" '
        'data-tip-title="对话" data-tip-desc="消息流：用户气泡、助手 Markdown、思考/代码/运行命令/读取图片/工具行">对话</button>'
        '<button class="chat-tab" type="button" role="tab" data-h2a-tab="trajectory" '
        'title="轨迹：步骤泳道与时间线" '
        'data-tip-title="轨迹" data-tip-desc="输入/模型/工具/子工具/后台泳道 + 按时间排列的完整事件（含子智能体与后台任务）">轨迹</button>'
        '<button class="chat-tab" type="button" role="tab" data-h2a-tab="stats" '
        'title="统计：Token、缓存命中、上下文、速度与每轮明细" '
        'data-tip-title="统计" data-tip-desc="轮次/步骤、Token ↑prompt ↓output、缓存命中率、上下文占比、输出速度与每轮表">统计</button>'
        '</div>'
        '<div class="chat-earlier-bar" data-h2a-earlier hidden></div>'
        '<div class="chat-panel chat-panel-trajectory" data-h2a-panel="trajectory" hidden></div>'
        '<div class="chat-panel chat-panel-stats" data-h2a-panel="stats" hidden></div>'
        '<div class="chat-width-handle" data-chat-width-handle="left" data-side="left" role="separator" '
        'aria-orientation="vertical" aria-label="调整会话宽度（拖动或方向键，双击恢复默认）" '
        'tabindex="0"></div>'
        '<div class="chat-width-handle" data-chat-width-handle="right" data-side="right" role="separator" '
        'aria-orientation="vertical" aria-label="调整会话宽度（拖动或方向键，双击恢复默认）" '
        'tabindex="0"></div>'
        '<div class="chat-scroll" data-h2a-scroll><div class="chat-inner">'
        '<div class="chat-messages" data-h2a-messages></div>'
        "</div></div>"
        '<nav class="turn-rail" data-h2a-turn-rail hidden aria-label="会话轮次导航"></nav>'
        f"{_composer(icon)}"
        f"{_team_drawer(icon)}"
        f"{_longrun_drawer(icon)}"
        f"{_agent_view(icon)}"
        '<div class="drop-overlay" data-h2a-drop hidden>松开以添加文件</div>'
        '<div class="cmdk-scrim" data-h2a-cmdk-scrim hidden></div>'
        '<div class="cmdk" data-h2a-cmdk hidden role="dialog" aria-modal="true" '
        'aria-label="命令面板">'
        f'<div class="cmdk-input-row">{icon("search", "", 18)}'
        '<input class="cmdk-input" data-h2a-cmdk-input type="text" '
        'placeholder="搜索命令或会话…" autocomplete="off" aria-label="搜索命令或会话"></div>'
        '<div class="cmdk-list" data-h2a-cmdk-list></div>'
        '<div class="cmdk-foot"><span><span class="kbd">↑↓</span> 选择</span>'
        '<span><span class="kbd">Enter</span> 执行</span>'
        '<span><span class="kbd">Esc</span> 关闭</span>'
        '<span>输入 <span class="kbd">/</span> 使用快捷命令</span></div>'
        "</div>"
        '<div class="chat-popover subagents-pop" data-h2a-subagents-pop hidden></div>'
        '<div class="chat-popover jobs-pop" data-h2a-jobs-pop hidden></div>'
        '<div class="img-lightbox" data-h2a-lightbox hidden><img data-h2a-lightbox-img alt="图片预览"></div>'
        "</div>"
        '<aside class="chat-side" id="h2a-side" data-h2a-side hidden aria-label="会话侧栏">'
        '<div class="chat-side-resizer" data-h2a-side-resizer role="separator" aria-orientation="vertical" '
        'aria-label="调整侧栏宽度（拖动或方向键，双击恢复默认）" aria-controls="h2a-side" tabindex="0" '
        'title="拖动调整侧栏宽度，双击恢复默认"></div>'
        '<div class="chat-side-head">'
        '<div class="chat-side-tabs" role="tablist" aria-label="侧栏视图">'
        '<button class="chat-side-tab is-active" type="button" role="tab" id="h2a-side-tab-files" '
        'aria-controls="h2a-side-files" aria-selected="true" data-h2a-side-tab="files">文件</button>'
        '<button class="chat-side-tab" type="button" role="tab" id="h2a-side-tab-changes" '
        'aria-controls="h2a-side-changes" aria-selected="false" tabindex="-1" data-h2a-side-tab="changes">变更</button>'
        '<button class="chat-side-tab" type="button" role="tab" id="h2a-side-tab-terminal" '
        'aria-controls="h2a-side-terminal" aria-selected="false" tabindex="-1" '
        f'data-h2a-side-tab="terminal"{terminal_hidden}>终端</button>'
        '<button class="chat-side-tab" type="button" role="tab" id="h2a-side-tab-diagnostics" '
        'aria-controls="h2a-side-diagnostics" aria-selected="false" tabindex="-1" data-h2a-side-tab="diagnostics">诊断</button>'
        "</div>"
        f'<button class="icon-btn chat-side-close" type="button" data-h2a-side-close title="收起侧栏" '
        f'aria-label="收起侧栏">{icon("close", "", 16)}</button>'
        "</div>"
        '<div class="chat-side-body">'
        '<section class="chat-side-panel" id="h2a-side-files" role="tabpanel" aria-labelledby="h2a-side-tab-files" data-h2a-side-panel="files">'
        '<div class="chat-side-file-host" data-h2a-side-file-host></div>'
        '<div class="chat-side-file-hint" data-h2a-side-file-hint>'
        f'<span class="chat-side-file-ico">{icon("file-text", "", 28)}</span>'
        '<div class="chat-side-file-hint-title">文件预览</div>'
        '<div class="chat-side-file-hint-desc">点击对话中的文件、代码或图片链接，会在这里打开预览，不再遮挡对话。</div>'
        "</div>"
        "</section>"
        '<section class="chat-side-panel" id="h2a-side-changes" role="tabpanel" '
        'aria-labelledby="h2a-side-tab-changes" data-h2a-side-panel="changes" hidden>'
        '<div class="chat-side-diff-host" data-h2a-side-diff-host></div>'
        '<div class="chat-side-file-hint" data-h2a-side-changes-hint>'
        f'<span class="chat-side-file-ico">{icon("file-text", "", 28)}</span>'
        '<div class="chat-side-file-hint-title">变更详情</div>'
        '<div class="chat-side-file-hint-desc">点击消息底部“已编辑 N 个文件”中的文件，在此查看 diff。</div>'
        "</div>"
        "</section>"
        '<section class="chat-side-panel" id="h2a-side-terminal" role="tabpanel" '
        'aria-labelledby="h2a-side-tab-terminal" data-h2a-side-panel="terminal" hidden>'
        '<div class="terminal-locked" data-h2a-terminal-locked>先创建或打开会话，再在侧栏使用终端。</div>'
        '<div class="terminal-console" data-h2a-terminal-console hidden>'
        '<div class="terminal-note"><span>单条命令 · 非交互 · 最长 60 秒<br>'
        "以 h2agent 运行账户的系统权限直接执行，不受会话审批约束</span>"
        '<button class="terminal-clear" type="button" data-h2a-terminal-clear title="清空终端输出">清空</button></div>'
        '<div class="terminal-cwd">工作区：<code data-h2a-terminal-cwd></code></div>'
        '<div class="terminal-output" data-h2a-terminal-output></div>'
        '<div class="terminal-status" data-h2a-terminal-status aria-live="polite"></div>'
        '<form class="terminal-form" data-h2a-terminal-form>'
        '<span class="terminal-prompt" aria-hidden="true">$</span>'
        '<input class="terminal-input" data-h2a-terminal-input type="text" maxlength="4000" '
        'autocomplete="off" spellcheck="false" placeholder="输入命令，回车执行" aria-label="终端命令">'
        '<button class="terminal-run" type="submit" data-h2a-terminal-run>运行</button>'
        "</form></div></section>"
        '<section class="chat-side-panel" id="h2a-side-diagnostics" role="tabpanel" '
        'aria-labelledby="h2a-side-tab-diagnostics" data-h2a-side-panel="diagnostics" hidden>'
        '<div class="chat-side-panel-head"><strong>会话诊断</strong>'
        f'<button class="icon-btn chat-side-refresh" type="button" data-h2a-side-diag-refresh '
        f'title="刷新诊断" aria-label="刷新诊断">{icon("refresh", "", 15)}</button></div>'
        '<div class="chat-side-diag" data-h2a-side-diag></div>'
        "</section>"
        "</div>"
        "</aside>"
        "</div>"
    )
    return shell_page(
        ctx,
        request,
        active="dialogue",
        title="对话",
        body_class="page-chat is-chat-empty",
        content=content,
        sidebar_extra=workspace_sidebar(),
        topbar_extra=_topbar_extra(icon, is_system),
        extra_css=[*preview_css, "/static/css/h2a-pages.css"],
        extra_js=[
            *preview_js,
            "/static/js/h2a-markdown.js",
            "/static/js/pages/h2agent.js",
        ],
    )
