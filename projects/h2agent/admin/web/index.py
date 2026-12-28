"""
# h2agent 对话页渲染实现 / h2agent chat page renderer

由 http/index.py 路由适配器（ctx.module.load_module("h2agent/admin/web/index")）加载并渲染 GET /：
DSH 风格对话页的布局/控件/外壳由 admin/ui 维护，本模块只作为路由适配器与 admin/ui 之间的渲染入口。
PAGE 元数据、路由与方法校验保留在 http 适配器中。

Renderer for GET / loaded by the http/index.py route adapter: the DSH-style chat layout,
controls and shell live in admin/ui; this module is only the render entry between the route
adapter and admin/ui.
PAGE metadata and route/method checks stay in the http adapter.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染 DSH 风格对话页（路由适配器入口）。Render the DSH-style chat page."""
    return ui.chat_page(ctx, request)
