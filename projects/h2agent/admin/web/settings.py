"""
# h2agent 设置页渲染实现 / h2agent settings page renderer

由 http/settings.py 路由适配器（ctx.module.load_module("h2agent/admin/web/settings")）加载并渲染
GET /settings：模型与密钥（每用户独立、写后不回显）、默认偏好、运行时配置（Agent 循环/子代理/Bash
沙箱）、工作区管理、工具与技能、账户与运行状态；所有登录角色可访问，数据经 /api/settings 与
/api/workspaces 由 settings.js 读写。PAGE 元数据、路由与方法校验、ops 可用性探测保留在 http 适配器中。

Renderer for GET /settings loaded by the http/settings.py route adapter: model/key (per-user,
write-only), defaults, runtime config (loop/subagent/bash), workspaces, tools/skills and status;
all signed-in roles; data via /api/settings and /api/workspaces driven by settings.js. PAGE
metadata, route/method checks and the ops availability probe stay in the http adapter.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

# 运行时配置卡片字段：键、标签、单位、说明、tooltip；默认值/范围取自 home.RUNTIME_CONFIG_SPEC。
_RUNTIME_FIELDS = (
    (
        "max_parallel_tool_calls",
        "最大并行工具调用数",
        "个",
        "单轮中可并行执行的工具调用上限；越大吞吐越高，并发写文件冲突风险也更高。",
        "对应 DSH agent-loop.maxParallelToolCalls；默认 10，范围 1–64；新会话/新运行生效",
    ),
    (
        "subagent_max_depth",
        "子代理最大嵌套深度",
        "层",
        "子代理继续派生下级子代理的最大层数；1 表示只允许一层子代理。",
        "对应 DSH subagent.maxDepth；默认 1，范围 1–8；新会话/新运行生效",
    ),
    (
        "subagent_max_active_subagents",
        "子代理最大并发数",
        "个",
        "同一会话同时运行的子代理数量上限；超过上限的新委派会等待或失败。",
        "对应 DSH subagent.maxActiveSubagents；默认 8，范围 1–32；新会话/新运行生效",
    ),
    (
        "bash_timeout_ms",
        "命令超时（毫秒）",
        "ms",
        "单条 Bash 命令默认超时；超时后命令转入后台任务（Windows 同步到 pwsh-sandbox）。",
        "对应 DSH bash-sandbox.timeoutMs（Windows 同步 pwsh-sandbox）；默认 60000，范围 1000–3600000；新会话/新运行生效",
    ),
    (
        "bash_max_output_bytes",
        "命令输出上限（字节）",
        "bytes",
        "单条命令 stdout/stderr 采集上限；超出会截断并提示溢出文件路径（Windows 同步到 pwsh-sandbox）。",
        "对应 DSH bash-sandbox.maxOutputBytes（Windows 同步 pwsh-sandbox）；"
        "默认 64000，范围 1024–10485760；新会话/新运行生效",
    ),
)


def _runtime_card(ctx: Any, ui: Any) -> str:
    """# 构建“运行时配置”卡片（5 个数字输入；范围/默认值来自 home 白名单）。Build runtime card."""
    home_mod = ctx.module.load_module("h2agent/admin/home")
    spec = getattr(home_mod, "RUNTIME_CONFIG_SPEC", {})
    spec = spec if isinstance(spec, dict) else {}
    fields: list[str] = []
    for key, label, unit, desc, tip in _RUNTIME_FIELDS:
        item = spec.get(key) if isinstance(spec.get(key), dict) else {}
        low = int(item.get("min", 0))
        high = int(item.get("max", 0))
        default = int(item.get("default", 0))
        attrs = (
            f'data-h2a-runtime="{key}" data-h2a-runtime-label="{label}" '
            f'data-h2a-runtime-min="{low}" data-h2a-runtime-max="{high}" '
            f'min="{low}" max="{high}" step="1"'
        )
        fields.append(
            ui.field(
                label,
                ui.input(id="h2a-r-" + key, type="number", attrs=attrs, title=tip),
                hint=f"{desc} 范围 {low}–{high}；默认 {default}；单位：{unit}。",
            )
        )
    return ui.card(
        ui.note(
            "仅当前登录用户生效；保存后对下次新会话/新运行生效，已在运行的会话不热更新。"
            "越界或非整数会被服务端拒绝，且不会改动已保存的旧值。",
            tone="info",
        ),
        ui.grid(*fields, columns=2),
        ui.row(
            ui.button(
                "保存运行时配置",
                icon_name="save",
                attrs="data-h2a-save-runtime",
                title="校验并保存当前用户的 5 项运行时配置（循环并行/子代理/命令超时与输出上限）",
            ),
            ui.text("仅本人生效；保存后下次新会话/新运行生效", size="xs", tone="muted"),
            gap="sm",
            align="between",
            class_name="ui-row-wrap",
        ),
        title="运行时配置",
        subtitle="Agent 循环 / 子代理 / Bash 沙箱；仅本人生效，新会话或新运行生效",
    )


def _content(ctx: Any, request: Any, ui: Any) -> Any:
    """# 生成设置页内容。Build the settings page."""
    user = ""
    role = "user"
    try:
        actor = ui.actor(ctx, request)
        if actor and len(actor) > 0:
            user = str(actor[0] or "")
        if actor and len(actor) > 1 and isinstance(actor[1], dict):
            role = str(actor[1].get("role") or "user")
    except Exception:  # noqa: BLE001 - role best effort
        role = "user"
    base_labels = {
        "standard": "standard（标准）",
        "chat": "chat",
        "ptc": "ptc（仅 system；run_code 全工具面）",
        "minimal": "minimal（最小）",
        "cordis": "cordis（创造）",
    }
    try:
        sessions_mod = ctx.module.load_module("h2agent/admin/sessions")
        presets = list(
            sessions_mod.available_presets(ctx, user, role)
            if user
            else sessions_mod.allowed_presets(role)
        )
        preset_meta = sessions_mod.preset_meta(ctx, user, role) if user else {}
    except Exception:  # noqa: BLE001 - fallback base presets
        presets = (
            ["standard", "chat"]
            + (["ptc"] if role == "system" else [])
            + ["minimal", "cordis"]
        )
        preset_meta = {}
    preset_options = []
    for pid in presets:
        if pid in base_labels:
            preset_options.append((pid, base_labels[pid]))
        else:
            meta = preset_meta.get(pid) or {}
            preset_options.append((pid, str(meta.get("name") or pid) + "（插件提供）"))
    header = ui.page_head(
        "设置",
        "每个用户独立配置自己的模型服务与 API Key；推理默认关闭，开启后新会话记住模型与推理等级。",
        [ui.button("返回对话", variant="secondary", size="sm", icon_name="message", href="/")],
        icon_name="settings",
    )
    error = ui.error_line(attrs="data-h2a-settings-error")
    ok_line = ui.text("", size="sm", tone="success", attrs="data-h2a-settings-ok")
    model_card = ui.card(
        ui.note(
            "默认 DeepSeek API；也可填写 OpenAI 兼容 Base URL。模型目录可逐项设置模型 ID、显示名称、"
            "上下文窗口、最大输出 token 数（支持 1M / 128K / 1B 等写法，落盘为整数）与输入类型（文本/图片）；"
            "“获取可用模型”请求 /models 并保留已有编辑；“恢复默认模型”回到内置目录。"
            "API Key 只写不读，保存后仅显示掩码。",
            tone="info",
        ),
        ui.grid(
            ui.field(
                "服务类型",
                ui.select(
                    id="h2a-s-provider",
                    options=[("deepseek", "DeepSeek API"), ("openai", "OpenAI 兼容 API")],
                    attrs="data-h2a-provider",
                    title="服务类型：DeepSeek 官方 API 或 OpenAI 兼容端点；切换后模型目录会切到对应服务默认值，请确认 Base URL 与模型",
                ),
            ),
            ui.field(
                "Base URL（可选；OpenAI 兼容必填）",
                ui.input(
                    id="h2a-s-base",
                    placeholder="https://api.deepseek.com 或 http://127.0.0.1:8000/v1",
                    attrs="data-h2a-base",
                    title=(
                        "留空使用官方默认；OpenAI 兼容端点填完整 Base URL"
                        "（如 http://127.0.0.1:8000/v1）；服务端随后请求 /models 与 /chat/completions"
                    ),
                ),
            ),
            columns=2,
        ),
        ui.grid(
            ui.stack(
                ui.field(
                    "API Key",
                    ui.input(
                        id="h2a-s-key",
                        type="password",
                        placeholder="留空表示保持当前/未配置",
                        attrs="data-h2a-key autocomplete=off",
                        title="API Key 只写不读；保存后仅显示掩码；清除 Key 不影响历史会话；密钥不会回传到页面或日志",
                    ),
                ),
                ui.text("", size="xs", tone="muted", attrs="data-h2a-key-hint"),
                gap="xs",
            ),
            ui.stack(
                ui.field(
                    "默认模型（从模型目录选择）",
                    ui.select(
                        id="h2a-s-model",
                        options=[],
                        attrs="data-h2a-model",
                        title="模型列表来自下方模型目录（显示名称）；选择后保存即可作为新会话默认模型；若目录为空会按默认值自动补入",
                    ),
                ),
                ui.input(
                    id="h2a-s-model-manual",
                    placeholder="手动覆盖模型名（可选；留空用上方选择；输入后自动加入模型目录）",
                    attrs="data-h2a-model-manual",
                    title=(
                        "手动输入模型 ID（如 my-local-model）；非空时优先于下拉选择，"
                        "并自动在模型目录中补一行（支持图片等元数据可在下方调整）；"
                        "适用于端点不提供 /models 或尚未发现的模型"
                    ),
                ),
                ui.text(
                    "默认模型 = 上方下拉选择；手动输入非空时优先；自动补入目录后按默认元数据保存。",
                    size="xs",
                    tone="muted",
                ),
                gap="xs",
            ),
            columns=2,
        ),
        ui.grid(
            ui.field(
                "默认推理等级（off 时新会话默认关闭；记住所选）",
                ui.select(
                    id="h2a-s-reasoning",
                    options=[
                        ("off", "off（关闭）"),
                        ("low", "low"),
                        ("high", "high"),
                        ("max", "max"),
                    ],
                    attrs="data-h2a-reasoning",
                    title="新会话默认推理等级；off 关闭；会话内可在输入区模型菜单中覆盖",
                ),
            ),
            ui.field(
                "重试策略（对应 DSH retryPolicy）",
                ui.select(
                    id="h2a-s-retry-policy",
                    options=[("normal", "默认（仅临时错误）"), ("always", "总是重试")],
                    attrs="data-h2a-retry-policy",
                    title="模型请求失败时的重试策略：默认仅对临时错误（限流/超时/网络/服务端错误等）重试；总是重试会持续重试直到成功或本轮被停止",
                ),
            ),
            columns=2,
        ),
        ui.stack(
            ui.row(
                ui.strong("模型目录"),
                ui.row(
                    ui.button(
                        "恢复默认模型",
                        variant="secondary",
                        size="sm",
                        icon_name="refresh",
                        attrs="data-h2a-models-reset",
                        title="将模型目录恢复为当前服务的默认模型（DeepSeek 内置两类；OpenAI 保留当前所选模型一行）；点击“保存模型配置”后生效",
                    ),
                    ui.button(
                        "获取可用模型",
                        variant="secondary",
                        size="sm",
                        icon_name="refresh",
                        attrs="data-h2a-discover",
                        title=(
                            "携带当前草稿（Provider / Base URL / 新 Key / 当前模型）请求 /models；"
                            "解析显示名、上下文窗口、最大输出与输入模态，并保留已有条目的编辑；"
                            "失败会回退缓存/内置并在下方显示原因"
                        ),
                    ),
                    gap="sm",
                    class_name="ui-row-wrap",
                ),
                gap="sm",
                align="between",
                class_name="ui-row-wrap h2a-model-dir-head",
            ),
            ui.text(
                "已自定义模型目录：每行设置模型 ID、显示名称、上下文窗口、最大输出 token 数与输入类型（文本/图片）；"
                "修改后点击“保存模型配置”生效；删除/恢复默认只改草稿，保存后落盘。",
                size="xs",
                tone="muted",
                attrs="data-h2a-model-dir-hint",
            ),
            ui.stack(attrs="data-h2a-model-dir", class_name="h2a-model-dir", gap="sm"),
            ui.row(
                ui.button(
                    "添加模型",
                    variant="secondary",
                    size="sm",
                    icon_name="plus",
                    attrs="data-h2a-model-add",
                    title="添加一行模型；填写模型 ID 后自动带出该模型默认值，可继续修改显示名称、上下文窗口、最大输出与输入类型",
                ),
                gap="sm",
                class_name="ui-row-wrap",
            ),
            ui.text("", size="xs", tone="muted", attrs="data-h2a-discover-status"),
            gap="sm",
        ),
        ui.row(
            ui.button(
                "保存模型配置",
                icon_name="save",
                attrs="data-h2a-save-llm",
                title="校验并保存 Provider、Base URL、Key（留空保持）、默认模型、推理等级、重试策略与模型目录；新会话与未指定模型的会话生效",
            ),
            ui.button(
                "清除 Key",
                variant="secondary",
                size="sm",
                icon_name="trash",
                attrs="data-h2a-clear-key",
                title="清除当前用户已保存的 API Key；历史会话保留；下次发送需重新配置",
            ),
            gap="sm",
            align="between",
            class_name="ui-row-wrap",
        ),
        title="模型与密钥",
        subtitle="DeepSeek / OpenAI 兼容；模型目录（上下文窗口 / 输出 token / 输入类型）；密钥只写不读",
    )
    prefs_card = ui.card(
        ui.grid(
            ui.field(
                "新会话默认模式",
                ui.select(
                    id="h2a-p-default-preset",
                    options=preset_options,
                    attrs="data-h2a-default-preset",
                    title="新会话默认模式；可在对话页输入区模式菜单临时覆盖；已创建会话模式不可改",
                ),
            ),
            ui.field(
                "新会话默认安全级别",
                ui.select(
                    id="h2a-p-default-permission",
                    options=[
                        ("read-only", "read-only（仅可观看）"),
                        ("workspace-write", "workspace-write（工作区内修改）"),
                        ("danger-full-access", "danger-full-access（完全权限，核心仍需审批）"),
                        ("auto", "auto（自动审查，实验）"),
                    ],
                    attrs="data-h2a-default-permission",
                    title="新会话默认访问模式；发送时可在输入区权限菜单覆盖；核心写入/删除始终需单次或本会话授权",
                ),
            ),
            columns=2,
        ),
        ui.row(
            ui.check(
                "rm 默认进回收站（关闭则 rm 直接删除）",
                checked=True,
                id="h2a-p-rm",
                attrs="data-h2a-rm",
                title="开启后 rm/删除进入 .h2/trash 回收站；关闭后直接删除；核心路径始终受保护",
            ),
            ui.button("保存偏好", icon_name="save", attrs="data-h2a-save-prefs"),
            gap="sm",
            align="between",
            class_name="ui-row-wrap",
        ),
        title="默认偏好",
        subtitle="新会话默认值；随时可在对话页会话设置中覆盖",
    )
    runtime_card = _runtime_card(ctx, ui)
    workspaces_card = ui.card(
        ui.stack(attrs="data-h2a-workspaces", class_name="h2a-ws-list"),
        ui.row(
            ui.button(
                "浏览并添加工作区…",
                variant="secondary",
                size="sm",
                icon_name="folder",
                attrs="data-h2a-ws-add data-h2a-wsp-open",
                title="打开目录选择器：按角色浏览并选择目录（system 全盘；admin 项目目录/自有工作区；user/developer 虚拟工作区 /）",
            ),
            gap="sm",
            class_name="ui-row-wrap",
        ),
        ui.row(
            ui.input(
                id="h2a-ws-path",
                placeholder="工作区绝对路径（仅 system 可选；角色允许范围内）",
                attrs="data-h2a-ws-path",
                title="手动输入绝对路径；仅 system 角色显示，普通添加请用上方目录选择器",
            ),
            ui.button(
                "手动添加",
                variant="secondary",
                size="sm",
                icon_name="plus",
                attrs="data-h2a-ws-add-manual",
                title="按绝对路径手动添加工作区（仅 system）",
            ),
            gap="sm",
            class_name="ui-row-wrap",
            attrs="data-h2a-ws-manual hidden",
        ),
        ui.text("", size="xs", tone="muted", attrs="data-h2a-ws-hint"),
        title="工作区",
        subtitle="按角色添加/设默认/移除；点击「浏览并添加工作区…」在目录选择器中选择，system 仍可手动输入绝对路径",
    )
    tools_card = ui.card(
        ui.text("", size="sm", attrs="data-h2a-tools"),
        ui.row(
            ui.button(
                "打开插件管理（工具 / MCP / 技能）",
                variant="secondary",
                size="sm",
                icon_name="plugin",
                href="/plugins",
            ),
            gap="sm",
            class_name="ui-row-wrap",
        ),
        title="工具与技能",
        subtitle="Browser Control / 共享与自定义技能；启停与详情在「插件」页管理",
    )
    profile_card = ui.card(
        ui.text("", size="sm", attrs="data-h2a-profile"),
        ui.row(
            ui.button(
                "账户与密码", variant="secondary", size="sm", icon_name="user", href="/account"
            ),
            ui.button(
                "系统维护",
                variant="secondary",
                size="sm",
                icon_name="server",
                href="/system",
                attrs="data-h2a-system-link",
            ),
            gap="sm",
            class_name="ui-row-wrap",
        ),
        title="账户与运行状态",
        subtitle="当前登录、模型配置、DSH profile 与插件状态",
    )
    content = ui.stack(
        header,
        error,
        ok_line,
        model_card,
        prefs_card,
        runtime_card,
        workspaces_card,
        tools_card,
        profile_card,
        gap="lg",
        class_name="ui-page",
    )
    return ui.page(
        ctx,
        request,
        active="settings",
        title="设置",
        content=content,
        extra_css=["/static/css/h2agent.css", "/static/css/h2a-pages.css"],
        extra_js=["/static/js/pages/settings.js"],
    )


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染设置页（路由适配器入口）。Render the settings page."""
    return _content(ctx, request, ui)
