"""
# h2agent 自动化页渲染实现 / h2agent automation page renderer

由 http/automations.py 路由适配器（ctx.module.load_module("h2agent/admin/web/automations")）加载并
渲染 GET /automations：调度状态、任务列表、新建/编辑表单、运行历史与报告查看；全角色可用；逻辑与
数据由 automations.js 与 /api/automations 驱动（保留 data-h2a-auto-* 钩子）。PAGE 元数据、路由与
方法校验保留在 http 适配器中。

Renderer for GET /automations loaded by the http/automations.py route adapter: scheduler status,
task list, form, run history and report viewer; all roles; logic/data driven by automations.js and
/api/automations (data-h2a-auto-* hooks kept). PAGE metadata and route/method checks stay in the
http adapter.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


def _schedule_controls(ui: Any) -> str:
    """# 执行计划控件（可视化频率/星期/日期/时间 + 可编辑 cron）。Visual schedule builder."""
    freq_tabs = ui.row(
        *[
            ui.button(
                label,
                variant="secondary",
                size="sm",
                class_name="h2a-sched-tab" + (" is-active" if key == "daily" else ""),
                attrs=(
                    f'data-h2a-auto-freq="{key}" role="tab" '
                    f'aria-selected="{"true" if key == "daily" else "false"}"'
                ),
            )
            for key, label in (
                ("daily", "每天"),
                ("weekly", "每周"),
                ("monthly", "每月"),
                ("custom", "自定义"),
            )
        ],
        gap="xs",
        class_name="h2a-sched-tabs",
    )
    weekdays = ui.row(
        *[
            ui.button(
                label,
                variant="secondary",
                size="sm",
                class_name="h2a-sched-weekday",
                attrs=f'data-h2a-auto-weekday="{value}" aria-pressed="false"',
            )
            for value, label in (
                ("0", "日"),
                ("1", "一"),
                ("2", "二"),
                ("3", "三"),
                ("4", "四"),
                ("5", "五"),
                ("6", "六"),
            )
        ],
        gap="xs",
        class_name="h2a-sched-weekdays",
    )
    return ui.stack(
        ui.field(
            "执行计划",
            freq_tabs,
            hint="选择每天/每周/每月会自动生成下方 Cron；选择「自定义」或直接编辑 Cron 表达式。",
        ),
        ui.stack(
            ui.field("星期几", weekdays, hint="可多选"),
            attrs='data-h2a-auto-freq-panel="weekly" hidden',
            gap="xs",
        ),
        ui.stack(
            ui.field(
                "每月几号",
                ui.input(
                    id="h2a-auto-monthday",
                    type="number",
                    attrs='min="1" max="31" inputmode="numeric" data-h2a-auto-monthday',
                    label="每月几号（1-31）",
                ),
                hint="取值 1–31",
            ),
            attrs='data-h2a-auto-freq-panel="monthly" hidden',
            gap="xs",
        ),
        ui.stack(
            ui.field(
                "时间",
                ui.grid(
                    ui.input(
                        id="h2a-auto-hour",
                        type="number",
                        placeholder="时",
                        attrs='min="0" max="23" inputmode="numeric" data-h2a-auto-hour',
                        label="时（0-23）",
                    ),
                    ui.input(
                        id="h2a-auto-minute",
                        type="number",
                        placeholder="分",
                        attrs='min="0" max="59" inputmode="numeric" data-h2a-auto-minute',
                        label="分（0-59）",
                    ),
                    columns=2,
                    gap="sm",
                    class_name="h2a-sched-time-grid",
                ),
                hint="24 小时制，依次为「时」「分」",
            ),
            attrs='data-h2a-auto-freq-panel="time"',
            gap="xs",
        ),
        ui.field(
            "Cron 表达式（可直接编辑，与上方联动）",
            ui.input(
                id="h2a-auto-cron",
                placeholder="0 9 * * *",
                attrs="data-h2a-auto-cron",
                title="5 段 cron：分 时 日 月 周；支持 * , - /；上方选择会自动生成，也可直接修改",
            ),
        ),
        ui.text("", size="xs", tone="muted", attrs="data-h2a-auto-cron-hint"),
        gap="sm",
        class_name="h2a-sched",
    )


def _form_card(ui: Any) -> str:
    """# 新建/编辑任务表单卡。Task form card."""
    cron_grid = ui.grid(
        _schedule_controls(ui),
        ui.stack(
            ui.field(
                "时区（IANA，如 Asia/Shanghai）",
                ui.input(
                    id="h2a-auto-tz",
                    placeholder="Asia/Shanghai",
                    attrs="data-h2a-auto-tz",
                    title=(
                        "IANA 时区名（如 Asia/Shanghai）；"
                        "用于解释 cron 与展示下次触发时间"
                    ),
                ),
            ),
            ui.field(
                "快捷预设（可选）",
                ui.select(
                    id="h2a-auto-cron-preset",
                    options=[
                        ("", "选择 cron 预设…"), ("0 * * * *", "每小时整点"),
                        ("0 1 * * *", "每天 01:00"), ("0 9 * * 1-5", "工作日 09:00"),
                        ("0 1 * * 1", "每周一 01:00"), ("0 1 1 * *", "每月 1 日 01:00"),
                    ],
                    attrs="data-h2a-auto-cron-preset",
                ),
            ),
            gap="sm",
        ),
        columns=2,
        class_name="h2a-sched-grid",
    )
    selects = ui.grid(
        ui.field(
            "工作区（仅自己可选范围）",
            ui.select(
                id="h2a-auto-workspace",
                options=[],
                attrs="data-h2a-auto-workspace",
                title=(
                    "任务运行时使用的工作区；"
                    "只能选择自己有权限的工作区"
                ),
            ),
        ),
        ui.field("会话模式", ui.select(
            id="h2a-auto-session-mode",
            options=[("new", "每次运行新建会话"), ("reuse", "复用任务专属会话")],
            attrs="data-h2a-auto-session-mode",
            title="会话方式：每次运行新建会话（留档便于对比），或复用该任务专属会话（延续上下文）",
        )),
        columns=2,
    )
    overrides = ui.grid(
        ui.field("运行模式", ui.select(id="h2a-auto-preset", options=[],
                                     attrs="data-h2a-auto-preset",
                                     title="任务会话使用的模式；留空/默认标准")),
        ui.field("安全级别（访问模式）", ui.select(id="h2a-auto-permission", options=[],
                                               attrs="data-h2a-auto-permission",
                                               title=(
                                                   "任务运行时使用的访问模式；无人值守不弹审批：完全权限下非核心审批自动同意，"
                                                   "h2code/核心及其他级别需审批的动作自动拒绝"
                                               ))),
        ui.field("模型（留空继承 owner 默认）", ui.input(
            id="h2a-auto-model", placeholder="继承 owner 默认模型", attrs="data-h2a-auto-model",
            title="模型覆写：留空则继承 owner 默认模型；模型 Key 始终使用 owner 的 Key",
        )),
        ui.field("推理（留空继承默认）", ui.select(
            id="h2a-auto-reasoning",
            options=[
                ("", "继承 owner 默认"),
                ("off", "关闭 (off)"),
                ("low", "低 (low)"),
                ("high", "高 (high)"),
                ("max", "最高 (max)"),
            ],
            attrs="data-h2a-auto-reasoning",
            title="推理等级覆写：留空继承 owner 默认；无人值守时高推理可能更慢",
        )),
        columns=2,
    )
    card = ui.card(
        ui.strong("新建任务", attrs="data-h2a-auto-form-title"),
        ui.grid(
            ui.field(
                "任务名称（必填，最多 80 字符）",
                ui.input(
                    id="h2a-auto-name",
                    placeholder="例如：每日代码巡检",
                    attrs="data-h2a-auto-name",
                    title="任务名称：便于识别；最多 80 字符",
                ),
            ),
            ui.field(
                "描述（可选，最多 2000 字符）",
                ui.input(
                    id="h2a-auto-desc",
                    placeholder="任务用途/备注",
                    attrs="data-h2a-auto-desc",
                    title="任务描述/备注：可选，最多 2000 字符",
                ),
            ),
            columns=2,
        ),
        cron_grid,
        selects,
        overrides,
        ui.row(
            ui.check("启用（保存后按 cron 排程）", checked=True, id="h2a-auto-enabled",
                     attrs="data-h2a-auto-enabled", title="保存后按 cron 排程；停用后不再自动触发，仍可“立即运行”"),
            ui.check("团队模式", id="h2a-auto-team", attrs="data-h2a-auto-team",
                     title="开启后该任务的会话使用团队模式（子智能体协作）；无人值守时审批按安全级别处理（完全权限仅非核心自动同意，核心仍拒绝）"),
            gap="sm",
            class_name="ui-row-wrap",
        ),
        ui.stack(
            ui.field(
                "任务提示词（必填；最多 16000 字符）",
                ui.textarea(
                    id="h2a-auto-prompt",
                    placeholder=(
                        "描述任务目标、范围与期望输出；可引用工作区路径与 skill 文档。"
                    ),
                    title=(
                        "任务提示词：描述目标、范围与期望输出；"
                        "可引用工作区路径与 skill 文档（最多 16000 字符）"
                    ),
                    rows=6,
                    attrs="data-h2a-auto-prompt",
                ),
            ),
            ui.text("", size="xs", tone="muted", attrs="data-h2a-auto-prompt-hint"),
            gap="xs",
        ),
        ui.strong("", attrs="data-h2a-auto-form-error"),
        ui.row(
            ui.button("保存任务", icon_name="save", attrs="data-h2a-auto-save"),
            ui.button("取消编辑", variant="secondary", size="sm", icon_name="close",
                      attrs="data-h2a-auto-cancel"),
            gap="sm",
            class_name="ui-row-wrap",
        ),
        subtitle="覆盖项仅作用于该任务的会话，不修改 owner 默认设置；模型仍使用 owner 的 Key",
    )
    return '<div class="h2a-auto-form-wrap" data-h2a-auto-form-wrap hidden>' + card + "</div>"


def _content(ctx: Any, request: Any, ui: Any) -> Any:
    """# 生成自动化页内容。Build the automation page."""
    header = ui.page_head(
        "自动化",
        "按 cron 在 h2agent 进程内定时运行自己的 agent 任务：无人值守、审批按安全级别自动同意/拒绝并写报告。",
        [ui.button("返回对话", variant="secondary", size="sm", icon_name="message", href="/")],
        icon_name="clock",
    )
    note = ui.note(
        "任务仅在 h2agent 进程存活期间触发；进程停止不触发、错过的槽位不补跑（标记 skipped），"
        "调度器重启会把未完成运行标记 interrupted。无人值守运行不弹审批：完全权限（danger-full-access）下"
        "非核心审批自动同意并写审计，h2code 等核心/受保护路径审批仍自动拒绝并写入报告；其他安全级别下"
        "需审批的动作自动拒绝；不提供核心写入预授权。",
        tone="info",
    )
    error = ui.error_line(attrs="data-h2a-auto-error")
    ok_line = ui.text("", size="sm", tone="success", attrs="data-h2a-auto-ok")
    scheduler_card = ui.card(
        ui.row(
            ui.text("", size="sm", attrs="data-h2a-auto-scheduler"),
            ui.button("刷新状态", variant="secondary", size="sm", icon_name="refresh",
                      attrs="data-h2a-auto-refresh"),
            gap="sm",
            align="between",
            class_name="ui-row-wrap",
        ),
        title="调度器状态",
        subtitle="内置 cron 线程（默认每 1 秒 tick、全局并发 ≤2、每任务不重入、超时取消）",
    )
    tasks_card = ui.card(
        ui.row(
            ui.button("新建任务", icon_name="plus", size="sm", attrs="data-h2a-auto-new"),
            ui.check("显示全部任务（system 审计）", id="h2a-auto-all", attrs="data-h2a-auto-all"),
            ui.text("", size="xs", tone="muted", attrs="data-h2a-auto-task-count"),
            gap="sm",
            align="between",
            class_name="ui-row-wrap",
        ),
        ui.stack(attrs="data-h2a-auto-tasks", class_name="h2a-auto-list"),
        id="auto-tasks",
        title="任务列表",
        subtitle="仅本人任务；system 勾选“显示全部任务”可只读审计全部任务/运行/报告",
    )
    runs_card = ui.card(
        ui.row(
            ui.select(id="h2a-auto-run-filter", options=[("", "全部任务")],
                      attrs="data-h2a-auto-run-filter"),
            ui.button("刷新历史", variant="secondary", size="sm", icon_name="refresh",
                      attrs="data-h2a-auto-runs-refresh"),
            gap="sm",
            align="between",
            class_name="ui-row-wrap",
        ),
        ui.stack(attrs="data-h2a-auto-runs", class_name="h2a-auto-runs"),
        title="运行历史",
        subtitle="最近 30 次运行；删除任务后历史与报告仍保留",
    )
    report_card = ui.card(
        ui.text("", size="sm", attrs="data-h2a-auto-report-meta"),
        ui.stack(attrs="data-h2a-auto-report", class_name="h2a-auto-report"),
        title="运行报告",
        subtitle="被自动拒绝/自动同意的审批、被取消的提问与结果摘要都会写入报告",
    )
    content = ui.stack(
        header,
        note,
        error,
        ok_line,
        scheduler_card,
        tasks_card,
        _form_card(ui),
        runs_card,
        report_card,
        gap="lg",
        class_name="ui-page",
    )
    return ui.page(
        ctx,
        request,
        active="automations",
        title="自动化",
        content=content,
        extra_css=["/static/css/h2agent.css", "/static/css/h2a-pages.css"],
        extra_js=["/static/js/pages/automations.js"],
    )


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染自动化页（路由适配器入口）。Render the automation page."""
    return _content(ctx, request, ui)
