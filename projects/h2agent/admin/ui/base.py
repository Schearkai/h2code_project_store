"""
# h2agent UI 基础工具 / h2agent UI base helpers

h2agent 自有产品 UI 组件库的基础层：HTML 转义、属性拼接与 SafeHtml 标记；不依赖 sys/admin/ui；
仅用标准库，供 components/shell/chat 复用。
Base helpers for h2agent's own product UI library: HTML escaping, attribute assembly and SafeHtml;
stdlib-only, no sys/admin/ui dependency; reused by components/shell/chat.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import html
from typing import Any


class SafeHtml(str):
    """# 已转义/受信任的 HTML 片段标记（str 子类）。Marker for trusted HTML fragments."""


def esc(value: Any) -> str:
    """# HTML 转义文本/属性值。Escape text or attribute value."""
    return html.escape(str(value if value is not None else ""), quote=True)


def raw(value: Any = "") -> SafeHtml:
    """# 标记为受信任 HTML。Mark trusted HTML."""
    return SafeHtml("" if value is None else str(value))


def attrs_line(*, id: str = "", class_name: str = "", attrs: str = "") -> str:
    """# 组装 id/class/额外属性字符串。Assemble id/class/extra attributes."""
    parts: list[str] = []
    if id:
        parts.append(f'id="{esc(id)}"')
    if class_name:
        parts.append(f'class="{esc(class_name)}"')
    if attrs:
        parts.append(attrs.strip())
    return (" " + " ".join(parts)) if parts else ""
