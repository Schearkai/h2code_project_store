"""
# h2agent 设置 API / h2agent settings API

GET /api/settings：本人模型目录/密钥（掩码）/偏好/可用预设/工作区/运行态/运行时配置；POST /api/settings：
action=save_llm（可带 models 富目录、reset_models、retry_policy）|discover（解析元数据并合并）|reset_models|prefs
（prefs 可带 runtime，校验范围后保存）。所有写操作同源校验、按登录用户隔离、no-store；密钥只写不读。
GET /api/settings: own model directory/key(masked)/prefs/presets/workspaces/runtime;
POST /api/settings: action=save_llm (rich models directory, reset_models, retry_policy) |
discover (parse metadata + merge) | reset_models | prefs (prefs may carry runtime, validated and
saved). Same-origin writes, per-user isolation,
no-store; keys write-only.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

from h2code.error import H2Error

_SESSIONS = "h2agent/admin/sessions"
_MISSING = object()


def _preset_info(ctx: Any, user: str, role: str) -> tuple[list[str], dict[str, Any]]:
    """# 可用模式与展示元数据（基础模式 + 已启用插件提供的模式）。Presets and metadata."""
    sessions_mod = ctx.module.load_module(_SESSIONS)
    avail_fn = getattr(sessions_mod, "available_presets", None)
    meta_fn = getattr(sessions_mod, "preset_meta", None)
    if callable(avail_fn):
        presets = list(avail_fn(ctx, user, role))
    else:
        allowed_fn = getattr(sessions_mod, "allowed_presets", None)
        presets = list(
            allowed_fn(role) if callable(allowed_fn) else getattr(sessions_mod, "PRESETS", [])
        )
    meta = dict(meta_fn(ctx, user, role) or {}) if callable(meta_fn) else {}
    return presets, meta


def _profile_info(ctx: Any, user: str) -> dict[str, Any]:
    """# 读取 profile 标记与 dsh 可用性。Read profile marker and dsh availability."""
    home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
    marker_path = home.profile_marker_path(ctx, user)
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - optional marker
        marker = {}
    marker = marker if isinstance(marker, dict) else {}
    dsh_ok = any(
        (parent / name).is_file()
        for parent in (Path(sys.executable).parent, Path(sys.executable).resolve().parent)
        for name in ("dsh", "dsh.exe")  # pip 在 Windows 生成 dsh.exe（Scripts/）
    ) or bool(shutil.which("dsh") or shutil.which("dsh.exe"))
    project = Path(ctx.paths.project_dir)
    skills_dir = project / "dsh" / "skills"
    skills = (
        sorted(item.name for item in skills_dir.iterdir() if item.is_dir())
        if skills_dir.is_dir()
        else []
    )
    skill_details: list[dict[str, str]] = []
    for name in skills:
        skill_file = skills_dir / name / "SKILL.md"
        desc = ""
        try:
            text = skill_file.read_text(encoding="utf-8", errors="replace")[:8000]
        except OSError:
            text = ""
        if text.startswith("---"):
            front = text.split("---", 2)[1] if text.count("---") >= 2 else ""
            for line in front.splitlines():
                line = line.strip()
                if line.lower().startswith("description:"):
                    desc = line.split(":", 1)[1].strip().strip('"').strip("'")
                    break
        skill_details.append({"name": name, "description": desc[:220]})
    return {
        "installed": bool(marker_path.is_file()),
        "sdk": marker.get("sdk", ""),
        "ops": bool(marker.get("ops")),
        "auto_review": bool(marker.get("auto_review")),
        "guard": bool(marker.get("guard")),
        "errors": marker.get("errors", []),
        "dsh_available": dsh_ok,
        "tools": {
            "browser_control": {
                "available": bool(shutil.which("browser-control")),
                "skill": (skills_dir / "browser-control" / "SKILL.md").is_file(),
            },
            "h2code_dev": {
                "available": (project / "dsh" / "mcp" / "h2code_dev.py").is_file(),
                "skill": (skills_dir / "h2code-dev" / "SKILL.md").is_file(),
            },
            "skills": skills,
            "skill_details": skill_details,
        },
    }


def _runtime_update(ctx: Any, body: dict[str, Any]) -> Any:
    """# 提取运行时配置更新（runtime/runtime_config 对象或 5 个平铺键）。Extract runtime update."""
    home_mod = ctx.module.load_module("h2agent/admin/home")
    spec = getattr(home_mod, "RUNTIME_CONFIG_SPEC", {})
    flat = {key: body[key] for key in spec if key in body}
    if "runtime" in body:
        nested = body.get("runtime")
    elif "runtime_config" in body:
        nested = body.get("runtime_config")
    else:
        return flat or _MISSING
    if not flat:
        return nested
    if not isinstance(nested, dict):
        raise ValueError("runtime 必须是对象")
    return {**flat, **nested}


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/settings。Handle /api/settings."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        llm = ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)
        workspaces = ctx.module.load(
            "h2agent/admin/workspaces", class_name="WorkspaceService", singleton=True
        )
        home.ensure_user(ctx, user, role)
        profile = _profile_info(ctx, user)
        if request.method in {"GET", "HEAD"}:
            workspaces.ensure_default(ctx, user, role)
            ws_list = workspaces.list(ctx, user, role)
            default_ws = workspaces.default(ctx, user, role)
            profile = _profile_info(ctx, user)
            if role != "system":
                # 非 system 不展示真实工作区路径、h2codedev / guard / auto-review 等内部信息。
                ws_list = [{**row, "path": ""} for row in ws_list]
                default_ws = {**default_ws, "path": ""}
                tools = dict(profile.get("tools") or {})
                tools.pop("h2code_dev", None)
                tools["skills"] = [n for n in (tools.get("skills") or []) if n != "h2code-dev"]
                details = tools.get("skill_details") or []
                tools["skill_details"] = [
                    item for item in details if item.get("name") != "h2code-dev"
                ]
                profile = {**profile, "tools": tools, "errors": [], "public": True}
                profile.pop("guard", None)
                profile.pop("auto_review", None)
            presets, preset_meta = _preset_info(ctx, user, role)
            prefs = dict(home.user_settings(ctx, user))
            if prefs.get("default_preset") not in presets:
                prefs["default_preset"] = "standard"
            return http_util.ok(
                {
                    "user": user,
                    "role": role,
                    "llm": llm.public(ctx, user),
                    "prefs": prefs,
                    "runtime": home.runtime_config(ctx, user),
                    "workspaces": ws_list,
                    "default_workspace": default_ws,
                    "presets": presets,
                    "preset_meta": preset_meta,
                    "permissions": ["read-only", "workspace-write", "danger-full-access", "auto"],
                    "profile": profile,
                }
            )
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        action = str(body.get("action") or "")
        if action == "save_llm":
            result = llm.save(ctx, user, body, role)
            home.write_guard_config(ctx, user, role)
            return http_util.ok({"llm": result})
        if action == "reset_models":
            result = llm.save(ctx, user, {"reset_models": True}, role)
            home.write_guard_config(ctx, user, role)
            return http_util.ok({"llm": result})
        if action == "discover":
            draft = body.get("draft") if isinstance(body.get("draft"), dict) else None
            result = llm.discover(ctx, user, refresh=bool(body.get("refresh")), draft=draft)
            return http_util.ok({"discovery": result})
        if action == "prefs":
            updates: dict[str, Any] = {}
            if "rm_to_trash" in body:
                updates["rm_to_trash"] = bool(body.get("rm_to_trash"))
            if "default_preset" in body:
                preset = str(body.get("default_preset") or "")
                allowed, _meta = _preset_info(ctx, user, role)
                if preset not in allowed:
                    raise ValueError("未知或当前角色不可用的模式：" + preset)
                updates["default_preset"] = preset
            if "default_permission" in body:
                permission = str(body.get("default_permission") or "")
                if permission not in [
                    "read-only",
                    "workspace-write",
                    "danger-full-access",
                    "auto",
                ]:
                    raise ValueError("unknown permission preset")
                updates["default_permission"] = permission
            runtime_update = _runtime_update(ctx, body)
            if runtime_update is not _MISSING:
                updates["runtime_config"] = runtime_update
            prefs = home.save_user_settings(ctx, user, updates)
            home.write_guard_config(ctx, user, role)
            return http_util.ok({"prefs": prefs, "runtime": home.runtime_config(ctx, user)})
        if action == "composer_defaults":
            updates: dict[str, Any] = {}
            allowed, _meta = _preset_info(ctx, user, role)
            if "default_preset" in body:
                preset = str(body.get("default_preset") or "")
                if preset not in allowed:
                    raise ValueError("未知或当前角色不可用的模式：" + preset)
                updates["default_preset"] = preset
            if "default_permission" in body:
                permission = str(body.get("default_permission") or "")
                if permission not in [
                    "read-only",
                    "workspace-write",
                    "danger-full-access",
                    "auto",
                ]:
                    raise ValueError("unknown permission preset")
                updates["default_permission"] = permission
            if "default_team" in body:
                updates["default_team"] = bool(body.get("default_team"))
            if "default_workspace_id" in body:
                workspace_id = str(body.get("default_workspace_id") or "")
                if workspace_id:
                    row = workspaces.resolve(ctx, user, role, workspace_id)
                    updates["default_workspace_id"] = row["id"]
                else:
                    updates["default_workspace_id"] = ""
            llm_payload: dict[str, Any] = {}
            if body.get("model"):
                llm_payload["model"] = str(body.get("model"))
            if body.get("reasoning"):
                llm_payload["reasoning"] = str(body.get("reasoning"))
            llm_public = None
            if llm_payload:
                # Validate/save LLM defaults before prefs so an invalid reasoning value
                # cannot leave a partially applied defaults update.
                llm_public = llm.save(ctx, user, llm_payload, role)
            prefs = (
                home.save_user_settings(ctx, user, updates)
                if updates
                else home.user_settings(ctx, user)
            )
            home.write_guard_config(ctx, user, role)
            return http_util.ok(
                {"prefs": prefs, "llm": llm_public or llm.public(ctx, user)}
            )
        raise ValueError("unknown action")
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="settings")
