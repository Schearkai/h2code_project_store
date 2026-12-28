"""
# h2agent HTTP 公共工具 / h2agent HTTP helpers

鉴权 actor（复用 sys 登录/角色）、同源校验、统一 no-store JSON 响应与错误映射，供 h2agent API 使用。
Shared helpers for h2agent APIs: actor via sys auth/roles, same-origin check, no-store JSON
responses and error mapping.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import traceback
from typing import Any
from urllib.parse import urlparse

from h2code.server import Response

H2_INVALID = "H2-7003"
H2_CONFLICT = "H2-7103"
H2_INTERNAL = "H2-7005"
H2_FORBIDDEN = "H2-7108"
H2_NOT_FOUND = "H2-7111"

_HEADERS = {"cache-control": "no-store"}


def require_actor(ctx: Any, request: Any) -> tuple[str, str, dict[str, Any]]:
    """# 要求登录并返回 (user, role, profile)。Require a signed-in actor."""
    access = ctx.module.load_module("sys/admin/access")
    user, _token = access.require_api(ctx, request)
    auth = ctx.module.load_module("sys/admin/auth")
    profile = auth.get_user(ctx, user) or {}
    role = str(profile.get("role") or "user")
    return user, role, profile if isinstance(profile, dict) else {}


def same_origin(request: Any) -> bool:
    """# 写请求同源校验（Origin/Host + Sec-Fetch-Site）。Same-origin check for writes."""
    if str(getattr(request, "method", "")).upper() in {"GET", "HEAD", "OPTIONS"}:
        return True
    site = str(request.header("sec-fetch-site") or "").strip().lower()
    if site and site not in {"same-origin", "none"}:
        return False
    origin = str(request.header("origin") or "").strip()
    host = str(request.header("host") or "").strip()
    if origin:
        if origin.lower() == "null":
            return False
        try:
            parsed = urlparse(origin)
        except ValueError:
            return False
        if not parsed.netloc or not host or parsed.netloc.lower() != host.lower():
            return False
    return True


def ok(data: dict[str, Any], status: int = 200) -> Response:
    """# 成功 JSON 响应（no-store）。Successful JSON response."""
    payload = dict(data)
    payload.setdefault("ok", True)
    return Response.json(payload, status=status, headers=_HEADERS)


def fail(code: str, message: str, status: int = 400, **extra: Any) -> Response:
    """# 错误 JSON 响应（no-store）。Error JSON response."""
    payload = {"ok": False, "code": code, "message": message}
    payload.update(extra)
    return Response.json(payload, status=status, headers=_HEADERS)


def translate(ctx: Any, exc: Exception, *, action: str) -> Response:
    """# 将服务层异常映射为 H2-7xxx JSON。Map service exceptions to JSON responses."""
    if isinstance(exc, PermissionError):
        return fail(H2_FORBIDDEN, "没有权限执行该操作", 403)
    if isinstance(exc, LookupError):
        return fail(H2_NOT_FOUND, "目标不存在或无权访问", 404)
    if isinstance(exc, ValueError):
        return fail(H2_INVALID, str(exc)[:300] or "请求参数无效", 400)
    try:
        ctx.log.error(
            "h2agent api error",
            action=action,
            error=type(exc).__name__,
            detail=str(exc)[:300],
            trace=" | ".join(traceback.format_exc().splitlines()[-6:]),
        )
    except Exception:  # noqa: BLE001 - logging boundary
        pass
    return fail(H2_INTERNAL, "服务暂时不可用，请查看日志", 500)
