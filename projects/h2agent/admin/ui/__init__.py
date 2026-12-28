"""
# h2agent UI 组件库 / h2agent UI component library

h2agent 自有产品 UI（对应 sys/admin/ui 的分层方式，但视觉/外壳/组件归 h2agent）：页面统一
ui = ctx.module.load_module("h2agent/admin/ui")，组合外壳（page/login_page/not_found_page）、
内容控件（page_head/card/button/input/select/textarea/check/field/note/text/badge/kv）、
对话页组件（chat_page）与图标。复用 sys 账号/会话/角色/登录与图标资产；不加载 sys 后台壳/CSS；
认证/账户表单经 form() 复用 sys 表单契约。
h2agent's own product UI (mirroring sys/admin/ui layering, with h2agent-owned visuals/shell):
pages call ui = ctx.module.load_module("h2agent/admin/ui") and compose page/login/404 shells,
components, chat page and icons. Reuses sys accounts/sessions/roles/login and icon assets; does not
load the sys admin frame/CSS; auth/account forms reuse sys form contract via form().

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from .base import SafeHtml, attrs_line, esc, raw
from .chat import chat_page
from .components import (
    actor,
    badge,
    button,
    card,
    check,
    error_line,
    field,
    form,
    grid,
    icon_button,
    input,
    kv,
    note,
    page_head,
    role_label,
    row,
    select,
    stack,
    strong,
    text,
    textarea,
)
from .icons import icon, sprite
from .shell import guard, login_page, not_found_page, page

__all__ = [
    "SafeHtml",
    "actor",
    "attrs_line",
    "badge",
    "button",
    "card",
    "chat_page",
    "check",
    "error_line",
    "esc",
    "field",
    "form",
    "grid",
    "guard",
    "icon",
    "icon_button",
    "input",
    "kv",
    "login_page",
    "not_found_page",
    "note",
    "page",
    "page_head",
    "raw",
    "role_label",
    "row",
    "select",
    "sprite",
    "stack",
    "strong",
    "text",
    "textarea",
]
