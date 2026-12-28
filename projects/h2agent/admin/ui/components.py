"""
# h2agent UI 内容与控件组件 / h2agent UI content and control components

h2agent 自有组件层（类似 sys/admin/ui 的分层方式）：布局 stack/row/grid、页头 page_head、卡片 card、
按钮/图标按钮、输入类 input/select/textarea/check/field、提示 note/error_line/text/badge/kv。
页面通过 ui = ctx.module.load_module("h2agent/admin/ui") 组合这些组件；认证/账户表单经 form() 复用
sys 既有表单契约，其他 UI 不依赖 sys/admin/ui。
h2agent's own component layer (mirroring sys/admin/ui): layout, page_head, card, buttons, inputs,
note/error_line/text/badge/kv; pages compose them through ui =
ctx.module.load_module("h2agent/admin/ui").
Auth/account forms reuse sys's form contract via form(); other UI does not depend on sys/admin/ui.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .base import attrs_line, esc
from .icons import icon


def _join(children: Iterable[Any]) -> str:
    """# 拼接子节点（过滤 None）。Join children, dropping None."""
    return "".join(str(item) for item in children if item is not None)


def stack(
    *children: Any,
    gap: str = "md",
    attrs: str = "",
    class_name: str = "",
    id: str = "",
) -> str:
    """# 纵向堆叠容器。Vertical stack container."""
    cls = f"ui-stack ui-gap-{gap}" + (f" {class_name}" if class_name else "")
    return f"<div{attrs_line(id=id, class_name=cls, attrs=attrs)}>{_join(children)}</div>"


def row(
    *children: Any,
    gap: str = "sm",
    align: str = "center",
    attrs: str = "",
    class_name: str = "",
    id: str = "",
) -> str:
    """# 横向排列容器。Horizontal row container."""
    cls = f"ui-row ui-gap-{gap} ui-align-{align}" + (f" {class_name}" if class_name else "")
    return f"<div{attrs_line(id=id, class_name=cls, attrs=attrs)}>{_join(children)}</div>"


def grid(
    *children: Any,
    columns: int = 2,
    gap: str = "md",
    attrs: str = "",
    class_name: str = "",
    id: str = "",
) -> str:
    """# 网格布局容器。Grid container."""
    cls = f"ui-grid ui-cols-{int(columns)} ui-gap-{gap}" + (f" {class_name}" if class_name else "")
    return f"<div{attrs_line(id=id, class_name=cls, attrs=attrs)}>{_join(children)}</div>"


def page_head(
    title: str,
    subtitle: str = "",
    actions: Iterable[Any] = (),
    icon_name: str = "",
) -> str:
    """# 页面标题区（图标 + 标题/副标题 + 操作）。Page heading block."""
    ico = f'<span class="ui-page-ico">{icon(icon_name, "", 20)}</span>' if icon_name else ""
    sub = f'<p class="ui-page-sub">{esc(subtitle)}</p>' if subtitle else ""
    acts = f'<div class="ui-page-actions">{_join(actions)}</div>' if actions else ""
    head = f'<h1 class="ui-page-title">{esc(title)}</h1>{sub}'
    return (
        '<div class="ui-page-head">'
        f'<div class="ui-page-head-copy">{ico}<div>{head}</div></div>'
        f"{acts}</div>"
    )


def card(
    *children: Any,
    title: str = "",
    subtitle: str = "",
    footer: Any = "",
    class_name: str = "",
    attrs: str = "",
    id: str = "",
) -> str:
    """# 卡片容器（可选标题/副标题/页脚）。Card container."""
    cls = "ui-card" + (f" {class_name}" if class_name else "")
    head = ""
    if title or subtitle:
        sub = f'<p class="ui-card-sub">{esc(subtitle)}</p>' if subtitle else ""
        title_html = f'<h2 class="ui-card-title">{esc(title)}</h2>' if title else ""
        head = f'<div class="ui-card-head"><div>{title_html}{sub}</div></div>'
    body = f'<div class="ui-card-body">{_join(children)}</div>'
    foot = f'<div class="ui-card-foot">{_join([footer])}</div>' if footer else ""
    return f"<section{attrs_line(id=id, class_name=cls, attrs=attrs)}>{head}{body}{foot}</section>"


def button(
    label: str,
    *,
    variant: str = "primary",
    size: str = "md",
    icon_name: str = "",
    href: str = "",
    attrs: str = "",
    type: str = "button",
    class_name: str = "",
    title: str = "",
) -> str:
    """# 按钮/链接按钮（新设计系统 class）。Button or link-button."""
    cls = f"btn btn-{variant}" + (f" btn-{size}" if size and size != "md" else "")
    if class_name:
        cls += f" {class_name}"
    ico = icon(icon_name, "", 16) if icon_name else ""
    label_html = f"<span>{esc(label)}</span>" if label else ""
    extra = (" " + attrs.strip()) if attrs else ""
    title_attr = f' title="{esc(title)}"' if title else ""
    if href:
        return (
            f'<a class="{esc(cls)}" href="{esc(href)}"{extra}{title_attr}>'
            f"{ico}{label_html}</a>"
        )
    return (
        f'<button class="{esc(cls)}" type="{esc(type)}"{extra}{title_attr}>'
        f"{ico}{label_html}</button>"
    )


def icon_button(
    icon_name: str,
    *,
    attrs: str = "",
    title: str = "",
    label: str = "",
    class_name: str = "",
) -> str:
    """# 图标按钮。Icon-only button."""
    cls = "icon-btn" + (f" {class_name}" if class_name else "")
    title_attr = f' title="{esc(title)}"' if title else ""
    aria = esc(label or title or icon_name)
    extra = (" " + attrs.strip()) if attrs else ""
    return (
        f'<button class="{esc(cls)}" type="button"{title_attr} aria-label="{aria}"{extra}>'
        f"{icon(icon_name, '', 18)}</button>"
    )


def _label_attr(label: str) -> str:
    """# 为控件补充 aria-label。Accessible label attribute."""
    return f' aria-label="{esc(label)}"' if label else ""


def input(
    id: str = "",
    *,
    type: str = "text",
    placeholder: str = "",
    value: str = "",
    attrs: str = "",
    class_name: str = "input",
    label: str = "",
    title: str = "",
) -> str:
    """# 输入框。Text input control."""
    ph = f' placeholder="{esc(placeholder)}"' if placeholder else ""
    val = f' value="{esc(value)}"' if value else ""
    ti = f' title="{esc(title)}"' if title else ""
    return (
        f'<input{attrs_line(id=id, class_name=class_name, attrs=attrs)} type="{esc(type)}"'
        f'{ph}{val}{ti}{_label_attr(label)}>'
    )


def select(
    id: str = "",
    options: Iterable[Any] = (),
    *,
    attrs: str = "",
    class_name: str = "select",
    selected: str = "",
    label: str = "",
    title: str = "",
) -> str:
    """# 下拉选择框。Select control."""
    opts: list[str] = []
    for item in options:
        if isinstance(item, (tuple, list)) and len(item) == 2:
            value, text = item[0], item[1]
        else:
            value, text = item, item
        sel = " selected" if selected and str(value) == str(selected) else ""
        opts.append(f'<option value="{esc(value)}"{sel}>{esc(text)}</option>')
    return (
        f'<select{attrs_line(id=id, class_name=class_name, attrs=attrs)}'
        + (f' title="{esc(title)}"' if title else "")
        + f'{_label_attr(label)}>{"".join(opts)}</select>'
    )


def textarea(
    id: str = "",
    *,
    placeholder: str = "",
    rows: int = 3,
    value: str = "",
    attrs: str = "",
    class_name: str = "input",
    label: str = "",
    title: str = "",
) -> str:
    """# 多行文本框。Textarea control."""
    ph = f' placeholder="{esc(placeholder)}"' if placeholder else ""
    return (
        f'<textarea{attrs_line(id=id, class_name=class_name, attrs=attrs)} rows="{int(rows)}"'
        + (f' title="{esc(title)}"' if title else "")
        + f'{ph}{_label_attr(label)}>{esc(value)}</textarea>'
    )


def check(
    label: str,
    *,
    id: str = "",
    attrs: str = "",
    checked: bool = False,
    class_name: str = "check-pill",
    title: str = "",
) -> str:
    """# 复选开关。Checkbox control."""
    q = chr(34)
    chk = " checked" if checked else ""
    id_attr = (f" id={q}{esc(id)}{q}") if id else ""
    extra = (" " + attrs.strip()) if attrs else ""
    ti = f" title={q}{esc(title)}{q}" if title else ""
    return (
        f"<label class={q}{esc(class_name)}{q}><input type={q}checkbox{q}"
        f"{id_attr}{chk}{extra}{ti}><span>{esc(label)}</span></label>"
    )


def field(label: str, control: Any, *, hint: str = "", class_name: str = "") -> str:
    """# 表单字段（标签 + 控件 + 提示）。Form field wrapper."""
    cls = "ui-field" + (f" {class_name}" if class_name else "")
    hint_html = f'<span class="ui-field-hint">{esc(hint)}</span>' if hint else ""
    label_html = f'<span class="ui-field-label">{esc(label)}</span>'
    return f'<label class="{esc(cls)}">{label_html}{_join([control])}{hint_html}</label>'


def note(text: str, *, tone: str = "info", attrs: str = "", class_name: str = "") -> str:
    """# 提示条。Inline note/alert."""
    cls = f"ui-note ui-note-{tone}" + (f" {class_name}" if class_name else "")
    extra = (" " + attrs.strip()) if attrs else ""
    return f'<div class="{esc(cls)}"{extra}>{esc(text)}</div>'


def error_line(*, attrs: str = "", class_name: str = "") -> str:
    """# 错误提示行（默认隐藏，由 JS 填充）。Hidden error line for JS."""
    cls = "ui-error" + (f" {class_name}" if class_name else "")
    extra = (" " + attrs.strip()) if attrs else ""
    return f'<div class="{esc(cls)}" role="alert" hidden{extra}></div>'


def text(
    value: Any = "",
    *,
    tag: str = "span",
    size: str = "sm",
    tone: str = "",
    mono: bool = False,
    strong: bool = False,
    attrs: str = "",
    class_name: str = "",
) -> str:
    """# 文本节点（大小/语气/等宽/加粗）。Text node with size/tone/mono options."""
    cls = f"ui-text ui-text-{size}"
    if tone:
        cls += f" ui-text-{tone}"
    if mono:
        cls += " ui-text-mono"
    if strong:
        cls += " ui-text-strong"
    if class_name:
        cls += f" {class_name}"
    extra = (" " + attrs.strip()) if attrs else ""
    return f'<{esc(tag)} class="{esc(cls)}"{extra}>{esc(value)}</{esc(tag)}>'


def strong(value: Any = "", *, attrs: str = "", class_name: str = "") -> str:
    """# 加粗文本（可带 data 属性）。Strong text block."""
    cls = "ui-strong" + (f" {class_name}" if class_name else "")
    extra = (" " + attrs.strip()) if attrs else ""
    return f'<strong class="{esc(cls)}"{extra}>{esc(value)}</strong>'


def badge(label: Any, tone: str = "neutral") -> str:
    """# 徽标。Badge."""
    return f'<span class="badge badge-{esc(tone)}">{esc(label)}</span>'


def kv(items: Iterable[tuple[Any, Any]], *, class_name: str = "") -> str:
    """# 键值列表（dl.kv）。Definition-list key/value rows."""
    rows: list[str] = []
    for key, value in items:
        rows.append(f"<dt>{esc(key)}</dt><dd>{_join([value])}</dd>")
    cls = "ui-kv kv" + (f" {class_name}" if class_name else "")
    return f'<dl class="{esc(cls)}">{"".join(rows)}</dl>'


def form(ctx: Any, preset: str, data: dict[str, Any] | None = None, layout: str = "stack") -> str:
    """# 认证/账户表单：复用 sys/admin/ui 既有表单契约（login/profile/password）。Auth/account form."""
    sys_ui = ctx.module.load_module("sys/admin/ui")
    return str(sys_ui.form(preset, data or {}, layout, card=False))


def actor(ctx: Any, request: Any) -> tuple[str, dict[str, Any]]:
    """# 当前登录用户与公开资料。Current actor and public profile."""
    access = ctx.module.load_module("sys/admin/access")
    state = access.page_state(ctx, request)
    profile = state.get("profile") or {}
    return str(state.get("user") or ""), profile if isinstance(profile, dict) else {}


def role_label(profile: dict[str, Any]) -> str:
    """# 角色显示名。Role label."""
    role = str(profile.get("role") or "user")
    labels = {"system": "系统管理员", "admin": "管理员", "developer": "开发者", "user": "用户"}
    return str(profile.get("role_label") or labels.get(role, role))
