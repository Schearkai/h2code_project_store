"""
# h2agent API 接入与 Token 管理 / h2agent API access and token management

每用户一份 API 接入配置（.h2/users/<user>/h2agent/api.json，0600）：
- token：h2a_ 前缀的随机 Token，用于 Authorization: Bearer 或 X-API-Key；支持生成/轮换/吊销；
- api_session_id：该用户唯一的 API 专用会话（首次调用自动创建，后续所有 API 调用复用它）；
- 会话模式（preset）创建时固定；Web 可查看/调整模型与推理；API 显式参数只影响 API 会话；
- 也提供 API 会话快照、模型/模式默认值、Token 鉴权与用户角色解析，供 API 路由与配置页复用。

Per-user API access config (0600) with token, dedicated reusable API session mapping, session
snapshot, defaults, token auth and role resolution.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

TOKEN_PREFIX = "h2a_"
ACCESS_SUBDIR = "h2agent"
ACCESS_NAME = "api.json"
API_SESSION_TITLE = "API 会话"
MAX_TOKEN_LEN = 200
_UPDATE_KEYS = ("model", "reasoning", "permission")


class ApiError(Exception):
    """# API 层可预期错误（带 HTTP 状态与稳定错误码）。API error with status/code."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = int(status)
        self.code = code
        self.message = message
        self.details = dict(details or {})


def _home(ctx: Any) -> Any:
    """# Home 单例。Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _sessions(ctx: Any) -> Any:
    """# SessionService 单例。SessionService singleton."""
    return ctx.module.load("h2agent/admin/sessions", class_name="SessionService", singleton=True)


def _llm(ctx: Any) -> Any:
    """# LlmService 单例。LlmService singleton."""
    return ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)


def _auth(ctx: Any) -> Any:
    """# sys 账号模块。Sys auth module."""
    return ctx.module.load_module("sys/admin/auth")


def _constants(ctx: Any) -> Any:
    """# 会话常量模块（PRESETS/PERMISSIONS/REASONING）。Session constants module."""
    return ctx.module.load_module("h2agent/admin/sessions")


def _release_lane_keep(ctx: Any, user: str, session_id: str = "") -> None:
    """# 释放 API 会话的 DSH 泳道保活标记（桥接不可用时忽略）。Release API lane keep."""
    try:
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        release = getattr(bridge, "release_api_keep", None)
        if callable(release):
            release(user, session_id)
    except Exception:  # noqa: BLE001 - optional bridge integration
        pass


def _users_root(ctx: Any) -> Path:
    """# 用户目录根。Users root."""
    return _home(ctx).h2(ctx) / "users"


def access_path(ctx: Any, user: str) -> Path:
    """# 当前用户 API 配置文件路径。Per-user API config path."""
    return _home(ctx).user_home(ctx, user) / ACCESS_SUBDIR / ACCESS_NAME


def _read(path: Path) -> dict[str, Any]:
    """# 读取 JSON 对象，失败返回空字典。Read JSON object safely."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data: dict[str, Any]) -> None:
    """# 原子写入 0600 JSON（目录 0700）。Atomic write with private permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_name("." + path.name + "." + secrets.token_hex(4) + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def _new_token() -> str:
    """# 生成新 Token。Generate a new API token."""
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def _digest(token: str) -> str:
    """# Token 摘要（用于常量时间比较后的日志/索引）。Token digest."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def mask_token(token: str) -> str:
    """# Token 掩码。Mask a token for logs/UI hints."""
    value = str(token or "")
    if len(value) <= 12:
        return value[:2] + "…" if value else ""
    return value[:8] + "…" + value[-4:]


def load(ctx: Any, user: str) -> dict[str, Any]:
    """# 读取 API 配置（不自动生成）。Load API config without creating token."""
    data = _read(access_path(ctx, user))
    out = {
        "version": 1,
        "token": str(data.get("token") or ""),
        "created_at": float(data.get("created_at") or 0),
        "rotated_at": float(data.get("rotated_at") or 0),
        "revoked_at": float(data.get("revoked_at") or 0),
        "last_used_at": float(data.get("last_used_at") or 0),
        "api_session_id": str(data.get("api_session_id") or ""),
        "api_session_created_at": float(data.get("api_session_created_at") or 0),
    }
    return out


def save(ctx: Any, user: str, data: dict[str, Any]) -> None:
    """# 保存 API 配置。Save API config."""
    _write(access_path(ctx, user), data)


def ensure(ctx: Any, user: str) -> dict[str, Any]:
    """# 确保当前用户有 Token（首次自动生成）。Ensure token exists."""
    data = load(ctx, user)
    if not data["token"]:
        now = time.time()
        data["token"] = _new_token()
        data["created_at"] = data["created_at"] or now
        data["rotated_at"] = now
        data["revoked_at"] = 0.0
        save(ctx, user, data)
    return data


def rotate(ctx: Any, user: str) -> dict[str, Any]:
    """# 轮换 Token（旧 Token 立即失效）。Rotate token, invalidating the old one."""
    data = ensure(ctx, user)
    now = time.time()
    data["token"] = _new_token()
    data["created_at"] = data["created_at"] or now
    data["rotated_at"] = now
    data["revoked_at"] = 0.0
    save(ctx, user, data)
    return data


def revoke(ctx: Any, user: str) -> dict[str, Any]:
    """# 吊销 Token（API 立即不可用；保留 API 会话映射）。Revoke token, keep session mapping."""
    data = ensure(ctx, user)
    sid = str(data.get("api_session_id") or "")
    data["token"] = ""
    data["revoked_at"] = time.time()
    save(ctx, user, data)
    _release_lane_keep(ctx, user, sid)
    return data


def role_for(ctx: Any, user: str) -> str:
    """# 解析用户角色；失败时退回 user。Resolve user role from sys auth."""
    try:
        for item in _auth(ctx).list_users(ctx):
            if isinstance(item, dict) and str(item.get("username") or "") == user:
                return str(item.get("role") or "user")
    except Exception:  # noqa: BLE001 - auth bridge best effort
        pass
    return "user"


def resolve(ctx: Any, token: str) -> dict[str, Any] | None:
    """# Token 鉴权：返回 {user, role, data} 并刷新 last_used_at；失败 None。Resolve token."""
    value = str(token or "").strip()
    if not value or len(value) > MAX_TOKEN_LEN or not value.startswith(TOKEN_PREFIX):
        return None
    for entry in sorted(_users_root(ctx).iterdir() if _users_root(ctx).is_dir() else []):
        if not entry.is_dir():
            continue
        data = load(ctx, entry.name)
        stored = str(data.get("token") or "")
        if not stored or len(stored) != len(value):
            continue
        if not secrets.compare_digest(stored, value):
            continue
        data["last_used_at"] = time.time()
        try:
            save(ctx, entry.name, data)
        except OSError:
            pass
        return {"user": entry.name, "role": role_for(ctx, entry.name), "data": data}
    return None


def auth_from_request(ctx: Any, request: Any) -> dict[str, Any]:
    """# 从 Authorization: Bearer / X-API-Key 解析 Token 并鉴权。Authenticate API request."""
    raw = str(request.header("authorization", "") or "").strip()
    token = ""
    if raw.lower().startswith("bearer "):
        token = raw[7:].strip()
    if not token:
        token = str(request.header("x-api-key", "") or "").strip()
    if not token:
        raise ApiError(
            401,
            "unauthorized",
            "缺少 API Token：请使用 Authorization: Bearer <token> 或 X-API-Key",
        )
    resolved = resolve(ctx, token)
    if resolved is None:
        raise ApiError(401, "invalid_token", "API Token 无效或已吊销；请在 更多→API配置 查看/轮换 Token")
    return resolved


def _presets(ctx: Any, user: str, role: str = "user") -> list[str]:
    """# 当前用户可用会话模式（基础模式 + 已启用插件提供的模式）。Available presets."""
    try:
        sessions_mod = ctx.module.load_module("h2agent/admin/sessions")
        avail_fn = getattr(sessions_mod, "available_presets", None)
        if callable(avail_fn):
            return list(avail_fn(ctx, user, role))
    except Exception:  # noqa: BLE001 - fallback to role base presets
        pass
    constants = _constants(ctx)
    allowed_fn = getattr(constants, "allowed_presets", None)
    return list(allowed_fn(role) if callable(allowed_fn) else constants.PRESETS)


def defaults(ctx: Any, user: str, role: str = "user") -> dict[str, Any]:
    """# 用户默认与可选项（模型/推理/模式/权限）。User defaults and options."""
    llm_pub = _llm(ctx).public(ctx, user)
    cfg = _llm(ctx).load(ctx, user)
    settings = _home(ctx).user_settings(ctx, user)
    models = [item for item in (llm_pub.get("models") or []) if isinstance(item, str)]
    directory = [item for item in (llm_pub.get("model_directory") or []) if isinstance(item, dict)]
    presets = _presets(ctx, user, role)
    preset = str(settings.get("default_preset") or "standard")
    if preset not in presets:
        preset = "standard"
    return {
        "model": str(cfg.get("model") or settings.get("default_model") or ""),
        "reasoning": str(cfg.get("reasoning") or "off"),
        "preset": preset,
        "permission": str(settings.get("default_permission") or "workspace-write"),
        "models": models,
        "model_directory": directory,
        "reasoning_levels": list(llm_pub.get("reasoning_levels") or _constants(ctx).REASONING),
        "presets": presets,
        "permissions": list(_constants(ctx).PERMISSIONS),
        "api_session_title": API_SESSION_TITLE,
    }


def _session_row(ctx: Any, user: str, session_id: str) -> dict[str, Any] | None:
    """# 读取本人会话行；不存在/已归档返回 None。Load own session row."""
    if not session_id:
        return None
    sessions = _sessions(ctx)
    try:
        row = sessions._row(ctx, user, session_id)
    except Exception:  # noqa: BLE001 - missing session
        return None
    if not isinstance(row, dict) or row.get("archived"):
        return None
    return row


def _api_session_workspace(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# API 会话固定使用用户自有工作区根 .h2/workspace/<user>/（不随当前/默认工作区变化）。"""
    home = _home(ctx)
    service = ctx.module.load(
        "h2agent/admin/workspaces", class_name="WorkspaceService", singleton=True
    )
    root = Path(home.workspace_root(ctx, user)).resolve()
    service.ensure_default(ctx, user, role)
    for row in service.list(ctx, user, role):
        raw = str(row.get("path") or "").strip()
        if not raw:
            continue
        try:
            resolved = Path(raw).resolve()
        except OSError:
            continue
        if resolved == root:
            return row
    root.mkdir(parents=True, exist_ok=True)
    return service.add(
        ctx, user, role, path=str(root), name=root.name or "workspace", scope="user"
    )


def _create_api_session(
    ctx: Any, user: str, role: str, preset: str | None, permission: str | None
) -> dict[str, Any]:
    """# 创建 API 专用会话（固定 .h2/workspace/<user>/，不改写用户默认模式/权限/工作区）。"""
    home = _home(ctx)
    sessions = _sessions(ctx)
    before = home.user_settings(ctx, user)
    workspace = _api_session_workspace(ctx, user, role)
    payload: dict[str, Any] = {
        "title": API_SESSION_TITLE,
        "workspace_id": str(workspace.get("id") or ""),
        "remember_defaults": False,
    }
    if preset:
        payload["preset"] = preset
    if permission:
        payload["permission"] = permission
    try:
        result = sessions.create(ctx, user, role, payload)
    except ValueError as exc:
        raise ApiError(400, "invalid_option", str(exc)) from exc
    try:
        home.save_user_settings(
            ctx,
            user,
            {
                "default_preset": before.get("default_preset"),
                "default_permission": before.get("default_permission"),
                "default_workspace_id": before.get("default_workspace_id"),
            },
        )
    except Exception:  # noqa: BLE001 - restoring defaults best effort
        pass
    row = result.get("session") if isinstance(result, dict) else None
    if not isinstance(row, dict) or not row.get("id"):
        raise ApiError(500, "session_create_failed", "API 会话创建失败")
    return row


def ensure_session(
    ctx: Any,
    user: str,
    role: str,
    *,
    preset: str | None = None,
    permission: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """# 确保 API 会话存在并复用；显式 preset 与已固定模式不同时报 409。Ensure API session."""
    home = _home(ctx)
    home.ensure_user(ctx, user, role)
    data = ensure(ctx, user)
    current = _session_row(ctx, user, str(data.get("api_session_id") or ""))
    if current is not None:
        fixed = str(current.get("preset") or "")
        if preset and preset != fixed:
            raise ApiError(
                409,
                "preset_fixed",
                "API 会话已固定模式 " + fixed + "，不能切换为 " + preset + "；请先重建 API 会话",
                {
                    "session_id": str(current.get("id") or ""),
                    "preset": fixed,
                    "requested": preset,
                    "hint": "POST /api/v1/session {action:reset, preset:...} 或在 更多→API配置 重建 API 会话",
                },
            )
        return current, data
    if preset and preset not in _presets(ctx, user, role):
        raise ApiError(400, "invalid_option", "未知或当前不可用的模式：" + preset)
    if permission and permission not in _constants(ctx).PERMISSIONS:
        raise ApiError(400, "invalid_option", "未知权限模式：" + permission)
    row = _create_api_session(ctx, user, role, preset, permission)
    data = load(ctx, user)
    data["api_session_id"] = str(row.get("id") or "")
    data["api_session_created_at"] = time.time()
    save(ctx, user, data)
    return row, data


def reset_session(
    ctx: Any,
    user: str,
    role: str,
    *,
    preset: str | None = None,
    permission: str | None = None,
) -> dict[str, Any]:
    """# 重建 API 会话（保留旧会话历史，新会话重新固定模式）。Reset API session."""
    home = _home(ctx)
    home.ensure_user(ctx, user, role)
    data = ensure(ctx, user)
    if preset and preset not in _presets(ctx, user, role):
        raise ApiError(400, "invalid_option", "未知或当前不可用的模式：" + preset)
    if permission and permission not in _constants(ctx).PERMISSIONS:
        raise ApiError(400, "invalid_option", "未知权限模式：" + permission)
    old_sid = str(data.get("api_session_id") or "")
    row = _create_api_session(ctx, user, role, preset, permission)
    data = load(ctx, user)
    data["api_session_id"] = str(row.get("id") or "")
    data["api_session_created_at"] = time.time()
    save(ctx, user, data)
    _release_lane_keep(ctx, user, old_sid)
    return session_snapshot(ctx, user, role)


def update_session(ctx: Any, user: str, role: str, payload: dict[str, Any]) -> dict[str, Any]:
    """# 更新 API 会话的模型/推理/权限（不写入用户默认值）。Update API session options."""
    home = _home(ctx)
    home.ensure_user(ctx, user, role)
    data = ensure(ctx, user)
    sid = str(data.get("api_session_id") or "")
    row = _session_row(ctx, user, sid)
    if row is None:
        raise ApiError(409, "no_api_session", "尚未创建 API 会话；请先调用 /api/v1/chat 或重建 API 会话")
    patch: dict[str, Any] = {"id": sid, "remember": False}
    for key in _UPDATE_KEYS:
        if key in payload and payload[key] not in (None, ""):
            patch[key] = payload[key]
    if len(patch) <= 2:
        return session_snapshot(ctx, user, role)
    try:
        _sessions(ctx).update(ctx, user, role, patch)
    except ValueError as exc:
        raise ApiError(400, "invalid_option", str(exc)) from exc
    _release_lane_keep(ctx, user, sid)
    return session_snapshot(ctx, user, role)


def _last_reply(ctx: Any, user: str, session_id: str) -> dict[str, Any]:
    """# 读取 API 会话最近一条助手回复与事件位置。Latest assistant message."""
    sessions = _sessions(ctx)
    try:
        data = sessions.events(ctx, user, session_id, after=0, limit=500)
    except Exception:  # noqa: BLE001 - snapshot best effort
        return {"last_reply": "", "last_seq": 0}
    events = data.get("events") if isinstance(data, dict) else []
    events = events if isinstance(events, list) else []
    reply = ""
    last_seq = 0
    for event in events:
        if not isinstance(event, dict):
            continue
        last_seq = max(last_seq, int(event.get("seq") or 0))
        if str(event.get("type") or "") == "assistant.message":
            text = str((event.get("data") or {}).get("text") or "").strip()
            if text:
                reply = text
    return {"last_reply": reply, "last_seq": last_seq}


def session_snapshot(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# API 会话快照（供配置页与 /api/v1/session）；不自动创建。Snapshot API session."""
    data = load(ctx, user)
    sid = str(data.get("api_session_id") or "")
    row = _session_row(ctx, user, sid)
    base = {
        "exists": row is not None,
        "session_id": sid,
        "title": API_SESSION_TITLE,
        "url": ("/?session=" + sid) if sid else "",
        "token_configured": bool(data.get("token")),
    }
    if row is None:
        base.update({"preset": "", "model": "", "reasoning": "", "permission": ""})
        return base
    sessions = _sessions(ctx)
    public = sessions.public(row) if hasattr(sessions, "public") else dict(row)
    extra = _last_reply(ctx, user, sid)
    approvals = []
    questions = []
    try:
        approvals = sessions.pending_approvals(ctx, user, sid)
        questions = sessions.pending_questions(ctx, user, sid)
    except Exception:  # noqa: BLE001 - pending best effort
        pass
    base.update(public)
    base.update(
        {
            "exists": True,
            "session_id": sid,
            "title": str(public.get("title") or API_SESSION_TITLE),
            "url": "/?session=" + sid,
            "last_reply": extra.get("last_reply") or "",
            "last_seq": extra.get("last_seq") or 0,
            "pending_approvals": len(approvals),
            "pending_questions": len(questions),
        }
    )
    return base


def base_url(request: Any) -> str:
    """# 从请求推导对外 Base URL（兼容反代头）。Public base URL from request."""
    headers = getattr(request, "headers", {}) or {}
    proto = str(headers.get("x-forwarded-proto") or "http").split(",")[0].strip()
    host = str(headers.get("x-forwarded-host") or headers.get("host") or "127.0.0.1:5890")
    host = host.split(",")[0].strip()
    return proto + "://" + host


def status(ctx: Any, user: str, role: str, request: Any | None = None) -> dict[str, Any]:
    """# API 配置页/配置 API 的完整状态（含明文 Token，仅供本人）。Config status for owner."""
    data = ensure(ctx, user)
    token = str(data.get("token") or "")
    out = {
        "token": token,
        "token_masked": mask_token(token),
        "token_configured": bool(token),
        "created_at": data["created_at"],
        "rotated_at": data["rotated_at"],
        "revoked_at": data["revoked_at"],
        "last_used_at": data["last_used_at"],
        "session": session_snapshot(ctx, user, role),
        "defaults": defaults(ctx, user, role),
        "endpoints": {
            "chat": "/api/v1/chat",
            "session": "/api/v1/session",
            "models": "/api/v1/models",
            "upload": "/api/v1/upload",
        },
    }
    if request is not None:
        out["base_url"] = base_url(request)
    return out
