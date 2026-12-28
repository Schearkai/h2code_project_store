"""
# 思考过程翻译 API / thinking translation API

POST /api/cot-translation：读取“思考过程机器翻译”原生插件的用户配置，调用 Bing（默认）或
Google 翻译一段思考文本。插件未启用时 403；文本过长/配置非法 400；上游不可用 502。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import asyncio
from typing import Any

from h2code.error import H2Error


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/cot-translation。Handle thinking translation API."""
    if request.method != "POST":
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    service = None
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_user(ctx, user, role)
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        service = ctx.module.load_module("h2agent/admin/cot_translation")
        packages = ctx.module.load_module("h2agent/admin/plugin_packages")
        plugin = next(
            (
                item
                for item in packages.native_plugins(ctx, user)
                if str(item.get("id") or "") == service.PLUGIN_ID
            ),
            None,
        )
        if not plugin or not plugin.get("enabled"):
            return http_util.fail(
                http_util.H2_FORBIDDEN, "请先在插件页启用“思考过程机器翻译”插件", 403
            )
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("请求格式无效")
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("缺少需要翻译的思考内容")
        plugins = ctx.module.load_module("h2agent/admin/plugins")
        stored = plugins.read_plugin_config(ctx, user).get("plugins") or {}
        provider, target = service.resolve_settings(stored.get(service.PLUGIN_ID))
        result = await asyncio.to_thread(service.translate_text, text, provider, target)
        return http_util.ok(result)
    except H2Error:
        raise
    except PermissionError as exc:
        return http_util.fail(http_util.H2_FORBIDDEN, str(exc) or "没有权限", 403)
    except Exception as exc:  # noqa: BLE001 - API boundary
        if service is not None and isinstance(exc, service.TranslationError):
            return http_util.fail(
                http_util.H2_INTERNAL, str(exc)[:300] or "翻译服务暂时不可用", 502
            )
        return http_util.translate(ctx, exc, action="cot-translation")
