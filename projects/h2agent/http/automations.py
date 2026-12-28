"""
# h2agent 自动化页路由 / h2agent automation page route

GET /automations 路由适配器：保留 PAGE 元数据与 handler 方法校验；通过
ctx.module.load_module("h2agent/admin/web/automations") 调用页面渲染实现并传入 ui。调度器/任务/
表单/历史/报告卡片位于 admin/web/automations.py。

Route adapter for GET /automations: keeps PAGE metadata and the handler method check; loads the
renderer via ctx.module.load_module("h2agent/admin/web/automations") and passes ui.
Scheduler/task/form/history/report cards live in admin/web/automations.py.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {"name": "自动化", "icon": "clock", "order": 10}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /automations。Handle GET /automations."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    ui = ctx.module.load_module("h2agent/admin/ui")
    web = ctx.module.load_module("h2agent/admin/web/automations")
    return web.render(ctx, request, ui)
