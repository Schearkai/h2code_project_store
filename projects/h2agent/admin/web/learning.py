"""
# h2agent 学习页渲染 / h2agent learning page renderer

把记忆页与技能学习页的内容组合到 /learning；两个功能开关仍相互独立，页面只装配已开启部分。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


class _PageCapture:
    """# 捕获子页面内容而不渲染整页外壳。Capture subpage content without the shell."""

    def __init__(self, ui: Any) -> None:
        self._ui = ui
        self.calls: list[dict[str, Any]] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._ui, name)

    def page(self, *args: Any, **kwargs: Any) -> str:
        self.calls.append({"args": args, "kwargs": kwargs})
        return ""


def _uniq(items: list[str]) -> list[str]:
    """# 去重保序。Deduplicate while preserving order."""
    out: list[str] = []
    for item in items:
        if item and item not in out:
            out.append(item)
    return out


def render(ctx: Any, request: Any, ui: Any) -> Any:
    """# 渲染统一学习页（只装配已开启的功能面板）。Render the unified learning page."""
    user, _profile = ui.actor(ctx, request)
    modules: list[str] = []
    memory = ctx.module.load_module("h2agent/admin/memory")
    if memory.feature_enabled(ctx, user):
        modules.append("h2agent/admin/web/memory")
    skills = ctx.module.load_module("h2agent/admin/skills_learn")
    if skills.feature_enabled(ctx, user):
        modules.append("h2agent/admin/web/skill_learning")
    parts: list[str] = []
    css: list[str] = []
    js: list[str] = []
    for module_name in modules:
        web = ctx.module.load_module(module_name)
        capture = _PageCapture(ui)
        builder = getattr(web, "_content", None)
        if not callable(builder):
            continue
        builder(ctx, request, capture)
        if not capture.calls:
            continue
        page_kwargs = capture.calls[-1].get("kwargs") or {}
        body = page_kwargs.get("content")
        if body:
            parts.append(str(body))
        css.extend(str(item) for item in (page_kwargs.get("extra_css") or []) if item)
        js.extend(str(item) for item in (page_kwargs.get("extra_js") or []) if item)
    intro = ui.note(
        "记忆与技能学习同属一个学习插件，但两个开关相互独立；本页只展示已开启的部分。"
        "可在插件页分别开启或关闭。",
        tone="info",
    )
    if not parts:
        parts.append(
            ui.note(
                "当前没有可展示的学习内容，请先在插件页开启至少一个学习开关。",
                tone="warning",
            )
        )
    content = ui.stack(
        intro, *parts, gap="md", class_name="ui-page learning-page"
    )
    return ui.page(
        ctx,
        request,
        active="learning",
        title="学习",
        content=content,
        extra_css=_uniq(
            [
                "/static/css/h2agent.css",
                "/static/css/h2a-pages.css",
                "/static/css/h2a-features.css",
                *css,
            ]
        ),
        extra_js=_uniq(js),
    )
