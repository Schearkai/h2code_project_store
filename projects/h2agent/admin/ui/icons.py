"""
# h2agent UI 图标 / h2agent UI icons

复用 sys 共享 SVG 图标目录生成内联 sprite 与 <use> 图标；h2agent 自有外壳/组件不加载 sys CSS，
但图标资产与 sys 保持一致（同一视觉语言、零额外依赖）。
Reuses the sys shared SVG icon directory to build an inline sprite and <use> icons; own shell
and components do not load sys CSS, but share icon assets for a consistent visual language with zero
extra dependencies.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

_SPRITE_CACHE: dict[str, str] = {}


def _icon_dir(ctx: Any) -> Path:
    """# sys 共享图标目录。Shared sys icon directory."""
    frame = ctx.module.load_module("sys/admin/frame")
    try:
        return Path(frame.shared_icon_dir())
    except Exception:  # noqa: BLE001 - fallback path
        return Path(ctx.paths.project_dir).parent / "sys" / "http" / "static" / "icons"


def sprite(ctx: Any) -> str:
    """# 生成内联 SVG symbol sprite（复用 sys 图标集）。Build inline icon sprite."""
    folder = _icon_dir(ctx)
    key = str(folder)
    cached = _SPRITE_CACHE.get(key)
    if cached is not None:
        return cached
    parts: list[str] = [
        '<svg xmlns="http://www.w3.org/2000/svg" class="app-sprite" aria-hidden="true">'
    ]
    try:
        files = sorted(folder.glob("*.svg"))
    except OSError:
        files = []
    for path in files:
        name = path.stem
        if name == "favicon":
            continue
        try:
            raw_svg = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        match = re.search(r"<svg[^>]*>(.*)</svg>", raw_svg, re.S)
        if not match:
            continue
        body = match.group(1).replace('stroke="#000"', 'stroke="currentColor"').replace(
            'fill="#000"', 'fill="currentColor"'
        )
        parts.append(
            f'<symbol id="i-{html.escape(name)}" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="1.75" stroke-linecap="round" '
            f'stroke-linejoin="round">{body}</symbol>'
        )
    parts.append("</svg>")
    html_text = "".join(parts)
    _SPRITE_CACHE[key] = html_text
    return html_text


def icon(name: str, cls: str = "", size: int = 18) -> str:
    """# 引用 sprite 图标的 HTML。Return sprite icon markup."""
    extra = f" {html.escape(cls)}" if cls else ""
    return (
        f'<svg class="ico{extra}" width="{int(size)}" height="{int(size)}" aria-hidden="true" '
        f'focusable="false"><use href="#i-{html.escape(str(name or "file"))}"></use></svg>'
    )
