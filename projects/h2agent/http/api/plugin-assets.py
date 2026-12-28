"""
# h2agent 插件资产 API / h2agent plugin asset API

GET /api/plugin-assets?id=<plugin>&path=<rel>：仅登录用户可读；只服务原生插件清单声明的 UI/CSS/资源文件
（.h2/plugins/<plugin>/...），用于 shell 注入插件 CSS/JS 与插件自身加载头像等资源；不暴露源码/未声明文件。

GET /api/plugin-assets serves manifest-declared assets of installed native h2agent plugins to
authenticated users; only declared ui/css/assets paths are allowed; no-store.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error
from h2code.server import Response


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/plugin-assets。Handle plugin asset requests."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    http_util.require_actor(ctx, request)
    query = getattr(request, "query", None)
    query = query if isinstance(query, dict) else {}
    plugin_id = str(query.get("id") or "").strip()
    rel = str(query.get("path") or "").strip()
    packages = ctx.module.load_module("h2agent/admin/plugin_packages")
    try:
        target, mime = packages.asset_path(ctx, plugin_id, rel)
    except ValueError as exc:
        raise H2Error("H2-7004", "Asset not found", context={"detail": str(exc)[:120]}) from exc
    data = target.read_bytes()
    headers = {"cache-control": "no-cache", "x-content-type-options": "nosniff"}
    return Response(status=200, headers=headers, body=data, media_type=mime)
