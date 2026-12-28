"""
# h2agent 用量统计 API / h2agent usage API

GET /api/usage：当前用户用量与轨迹统计（会话/消息/工具/Token/审批/子代理/上传/自动化/近 14 天活动）；
?balance=1 附带 DeepSeek 余额（服务端持 key 查询、超时缓存、绝不回传 key；refresh=1 强制刷新）；
返回 whale：峰谷时段、价目与今日按 token 估算消耗（不保存余额账本）。只读本人数据；no-store。
GET /api/usage: own usage/trajectory stats; ?balance=1 attaches DeepSeek balance (server-side key,
cached, never returned). Read-only own data; no-store.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /api/usage。Handle GET /api/usage."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, _role, _profile = http_util.require_actor(ctx, request)
        service = ctx.module.load("h2agent/admin/usage", class_name="UsageService", singleton=True)
        query = request.query if isinstance(request.query, dict) else {}
        want_balance = str(query.get("balance") or "").strip().lower() in {"1", "true", "yes"}
        want_refresh = str(query.get("refresh") or "").strip().lower() in {"1", "true", "yes"}
        return http_util.ok(
            service.summary(
                ctx,
                user,
                include_balance=want_balance,
                refresh_balance=want_balance and want_refresh,
            )
        )
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="usage")
