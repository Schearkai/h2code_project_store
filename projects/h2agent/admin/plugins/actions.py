"""
# h2agent 插件写操作 / h2agent plugin write actions

插件/bundle 添加、移除、启停、工具开关、更新、profile 初始化与刷新。
Add/remove/toggle plugin bundles, tool toggles, updates, profile init and refresh.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import base64
from typing import Any

from .common import _pkg
from .constants import CORE_PROFILE_PLUGINS, FEATURE_PROFILE_PLUGINS, PLUGIN_SPEC_RE


def _refresh(
    ctx: Any, user: str, role: str, action: str, target: str, **extra: Any
) -> dict[str, Any]:
    """# 关闭用户泳道、审计并返回最新 catalog。Reload lanes, audit, return catalog."""
    lanes = _pkg()._reload_user(ctx, user, role)
    _pkg()._audit(ctx, user, role, action, target, lanes=lanes, **extra)
    result = _pkg().catalog(ctx, user, role)
    result["lanes_closed"] = lanes
    return result


def validate_plugin_spec(spec: str) -> str:
    """# 校验插件 spec（入队前/动作内共用）。Validate plugin spec."""
    value = str(spec or "").strip()
    if not value or not PLUGIN_SPEC_RE.match(value):
        raise ValueError(
            "插件 spec 非法：请输入包名[@版本]、link:/绝对路径 或 file:/绝对路径（不含空格/参数）"
        )
    if value.startswith("-"):
        raise ValueError("插件 spec 不能以 - 开头")
    return value


def add_plugin(ctx: Any, user: str, role: str, spec: str) -> dict[str, Any]:
    """# system 添加 DSH 插件（npm/link/file spec）。Add a plugin bundle (system only)."""
    if role != "system":
        raise PermissionError("仅 system 角色可添加/移除插件")
    spec = validate_plugin_spec(spec)
    name = _pkg()._spec_name(spec)
    _pkg()._run_dsh(ctx, user, role, ["add", spec], timeout=300)
    _pkg()._shared_plugin_add(ctx, name, spec)
    try:
        _pkg()._sync_all_users(ctx, user, role)
    except Exception:  # noqa: BLE001 - sync best-effort after add
        pass
    return _pkg()._refresh(ctx, user, role, "plugin.add", spec)


def _clean_native_features(ctx: Any, plugin_id: str) -> None:
    """# 清理各用户 features 中该原生插件的开关记录。Clean per-user native plugin feature flags."""
    if ctx is None:
        return
    home = _pkg()._home(ctx)
    ws_env = _pkg()._ws_env(ctx)
    for uname, _role in _pkg()._all_users(ctx):
        try:
            ws = home.workspace_root(ctx, uname)
            features = ws_env.read_features(ws)
            plugins = features.get("plugins") if isinstance(features.get("plugins"), dict) else {}
            if plugin_id in plugins:
                plugins = dict(plugins)
                plugins.pop(plugin_id, None)
                ws_env.write_features(ws, {"plugins": plugins})
        except Exception:  # noqa: BLE001 - best effort per user
            continue


def upload_plugin(
    ctx: Any, user: str, role: str, filename: str, data_base64: str
) -> dict[str, Any]:
    """# system 上传本地插件 zip；校验/解压/登记，并自动安装声明的 Python 依赖。Upload zip."""
    if role != "system":
        raise PermissionError("仅 system 角色可上传本地插件")
    text = str(data_base64 or "").strip()
    if not text:
        raise ValueError("缺少上传文件内容")
    try:
        data = base64.b64decode(text, validate=False)
    except Exception as exc:  # noqa: BLE001 - bad payload
        raise ValueError("上传文件 base64 非法") from exc
    home = _pkg()._home(ctx)
    packages = ctx.module.load_module("h2agent/admin/plugin_packages")
    result = packages.install_upload(
        home.project_dir(ctx), home.h2(ctx), data, str(filename or "upload.zip")
    )
    pid = str(result["id"])
    dependency_result: dict[str, Any] = {}
    if "h2agent" in (result.get("formats") or []):
        try:
            dependency_result = packages.ensure_plugin_python(ctx, pid)
        except Exception as exc:  # noqa: BLE001 - surface a clear, bounded dependency error
            raise ValueError(
                "插件 " + pid + " 已安装，但 Python 依赖安装失败: " + str(exc)[:600]
            ) from exc
    lanes = 0
    if "dsh" in result["formats"]:
        sys_user = _pkg()._system_identity(ctx)
        if not sys_user:
            raise ValueError("缺少 system 用户，无法安装共享 DSH 插件")
        src = home.plugins_dir(ctx) / pid
        _pkg()._install_dir_into_profile(ctx, home, sys_user, "system", pid, src, enabled=True)
        _pkg()._shared_plugin_add(ctx, pid, "file:" + str(src))
        _pkg()._sync_all_users(ctx, user, role)
        lanes = _pkg()._reload_all_users(ctx, user, role)
    _pkg()._audit(
        ctx,
        user,
        role,
        "plugin.upload",
        pid,
        version=result["version"],
        format=result["format"],
        license=result["license"],
        lanes=lanes,
    )
    catalog = _pkg().catalog(ctx, user, role)
    catalog["installed"] = {
        "id": pid,
        "name": result["name"],
        "version": result["version"],
        "format": result["format"],
        "formats": result["formats"],
        "license": result["license"],
    }
    catalog["lanes_closed"] = lanes
    if dependency_result:
        catalog["dependencies"] = dependency_result
    return catalog


def remove_plugin(ctx: Any, user: str, role: str, name: str) -> dict[str, Any]:
    """# system 卸载上传/市场/profile 插件并清理文件；内置插件不可卸载（可停用）。Remove uploaded/market plugin."""
    if role != "system":
        raise PermissionError("仅 system 角色可添加/移除插件")
    name = str(name or "").strip()
    home = _pkg()._home(ctx)
    entry = None
    packages = None
    try:
        if ctx is not None and hasattr(home, "h2"):
            packages = ctx.module.load_module("h2agent/admin/plugin_packages")
            entry = packages.get_installed(home.h2(ctx), name)
    except Exception:  # noqa: BLE001 - test contexts without registry
        entry = None
    removed: list[str] = []
    if entry is not None and packages is not None:
        if str(entry.get("source") or "") == "bundled":
            raise ValueError("内置插件不可卸载（可在插件列表停用；内置 zip 由打包/升级流程维护）")
        removed += _pkg()._remove_plugin_files(ctx, name)
        cleaned = packages.remove_uploaded(home.h2(ctx), name)
        removed += [str(x) for x in (cleaned.get("removed") or [])]
        try:
            removed += packages.remove_plugin_python_env(home.h2(ctx), name)
        except Exception:  # noqa: BLE001 - venv cleanup is best-effort
            pass
        try:
            _clean_native_features(ctx, name)
        except Exception:  # noqa: BLE001 - test contexts
            pass
    else:
        items = _pkg()._profile_plugins(ctx, home, user, role)
        item = next((i for i in items if i["name"] == name), None)
        if item is None:
            raise ValueError("未找到插件: " + name)
        if item.get("core"):
            raise ValueError("核心/受保护插件不可移除: " + name)
        try:
            _pkg()._run_dsh(ctx, user, role, ["remove", name], timeout=240)
        except Exception:  # noqa: BLE001 - offline cleanup continues
            pass
        removed += _pkg()._remove_plugin_files(ctx, name)
        _pkg()._ensure_bundle(home.user_home(ctx, user), name, False)
    try:
        _pkg()._sync_all_users(ctx, user, role)
    except Exception:  # noqa: BLE001 - cleanup already applied per profile
        pass
    lanes = _pkg()._reload_all_users(ctx, user, role)
    _pkg()._audit(ctx, user, role, "plugin.remove", name, lanes=lanes, removed=len(removed))
    result = _pkg().catalog(ctx, user, role)
    result["lanes_closed"] = lanes
    result["removed"] = removed
    return result


def toggle_plugin(ctx: Any, user: str, role: str, name: str, enabled: bool) -> dict[str, Any]:
    """# 启用/停用当前用户自己的 profile 插件（不改依赖；安装/移除仍仅 system）。Enable/disable own plugin."""
    name = str(name or "").strip()
    feature = next(
        (key for key, plugin in FEATURE_PROFILE_PLUGINS.items() if plugin == name), ""
    )
    if feature:
        ctx.module.load_module("h2agent/admin/feature_plugins").toggle(
            ctx, user, role, feature, bool(enabled)
        )
        return _pkg()._refresh(ctx, user, role, "plugin.toggle", name, enabled=bool(enabled))
    home = _pkg()._home(ctx)
    native_entry = None
    packages = None
    try:
        if ctx is not None and hasattr(home, "h2"):
            packages = ctx.module.load_module("h2agent/admin/plugin_packages")
            native_entry = packages.get_installed(home.h2(ctx), name)
    except Exception:  # noqa: BLE001 - test contexts without registry
        native_entry = None
    if native_entry is not None and "h2agent" in (native_entry.get("formats") or []):
        native_meta = packages.entry_meta(native_entry)
        if native_meta.get("roles") and role not in native_meta["roles"]:
            raise PermissionError("当前角色不可操作该插件: " + name)
        if enabled:
            packages.ensure_plugin_python(ctx, name)
        packages.toggle_native(ctx, user, role, name, bool(enabled))
        if "dsh" not in (native_entry.get("formats") or []):
            return _pkg()._refresh(ctx, user, role, "plugin.toggle", name, enabled=bool(enabled))
    _pkg()._sync_managed_plugins(ctx, user, role)
    items = _pkg()._profile_plugins(ctx, home, user, role)
    item = next((i for i in items if i["name"] == name), None)
    if item is None:
        raise ValueError("profile 中未找到插件: " + name)
    if item["core"]:
        raise ValueError("核心/受保护插件不可停用: " + name)
    if enabled and not item["installed"]:
        raise ValueError("插件包未安装，请先添加: " + name)
    features = _pkg()._ws_env(ctx).read_features(home.workspace_root(ctx, user))
    plugins_map = (
        dict(features.get("plugins") or {})
        if isinstance(features.get("plugins"), dict)
        else {}
    )
    plugins_map[name] = bool(enabled)
    _pkg()._ws_env(ctx).write_features(home.workspace_root(ctx, user), {"plugins": plugins_map})
    _pkg()._sync_managed_plugins(ctx, user, role)
    return _pkg()._refresh(ctx, user, role, "plugin.toggle", name, enabled=bool(enabled))




def toggle_plugin_resource(
    ctx: Any, user: str, role: str, name: str, kind: str, rid: str, enabled: bool
) -> dict[str, Any]:
    """# 开启/关闭插件内的单个工具、MCP 或 Skill 资源。Toggle one plugin resource."""
    plugin = str(name or "").strip()
    item = _pkg().get_bundle(ctx, user, role, plugin)
    if item is None:
        raise ValueError("未找到插件: " + plugin)
    if not item.get("enabled"):
        raise ValueError("请先启用插件: " + plugin)
    section = {
        "tool": "tools",
        "tools": "tools",
        "mcp": "mcp",
        "skill": "skills",
        "skills": "skills",
    }.get(str(kind or "").strip().lower())
    if section is None:
        raise ValueError("插件资源类型仅支持 tool / mcp / skill")
    resources = (item.get("resources") or {}).get(section) or []
    id_key = "server_name" if section == "mcp" else "name"
    resource_id = str(rid or "").strip()
    if not any(str(row.get(id_key) or "") == resource_id for row in resources):
        raise ValueError("插件未声明该资源: " + resource_id)
    asset_key = {
        "tools": "tools_disabled",
        "mcp": "mcp_disabled",
        "skills": "skills_disabled",
    }[section]
    home = _pkg()._home(ctx)
    disabled = set(_pkg()._assets(ctx, user, role).get(asset_key) or [])
    if enabled:
        disabled.discard(resource_id)
    else:
        disabled.add(resource_id)
    _pkg()._set_assets(ctx, user, role, **{asset_key: sorted(disabled)})
    if section == "tools":
        try:
            home.write_guard_config(ctx, user, role)
        except Exception:  # noqa: BLE001 - best-effort guard sync
            pass
    elif section == "skills":
        try:
            home.ensure_user(ctx, user, role)
        except Exception:  # noqa: BLE001 - best-effort skill sync
            pass
    return _pkg()._refresh(
        ctx,
        user,
        role,
        "plugin.resource",
        plugin + ":" + section + ":" + resource_id,
        enabled=bool(enabled),
    )


def set_plugin_config(
    ctx: Any, user: str, role: str, name: str, values: Any, clear: Any = None
) -> dict[str, Any]:
    """# 保存当前用户的插件配置。Save per-user plugin configuration."""
    plugin = str(name or "").strip()
    _pkg().save_plugin_config(ctx, user, role, plugin, values, clear)
    return _pkg()._refresh(ctx, user, role, "plugin.config", plugin)


def toggle_tool(ctx: Any, user: str, role: str, name: str, enabled: bool) -> dict[str, Any]:
    """# 停用/启用单个工具（通过用户守卫配置拦截调用）。Disable/enable a tool via guard."""
    name = str(name or "").strip()
    data = _pkg().catalog(ctx, user, role)
    names = {t["name"] for t in (data.get("tools") or [])}
    if not name or name not in names:
        raise ValueError("未知工具: " + name)
    home = _pkg()._home(ctx)
    disabled = set(_pkg()._assets(ctx, user, role).get("tools_disabled") or [])
    if enabled:
        disabled.discard(name)
    else:
        disabled.add(name)
    _pkg()._set_assets(ctx, user, role, tools_disabled=sorted(disabled))
    try:
        home.write_guard_config(ctx, user, role)
    except Exception:  # noqa: BLE001 - best-effort guard sync
        pass
    return _pkg()._refresh(ctx, user, role, "tool.toggle", name, enabled=bool(enabled))


def update_plugin(ctx: Any, user: str, role: str, name: str) -> dict[str, Any]:
    """# system 更新插件（git/link 重新拉取，npm 取 latest）。Update plugin."""
    if role != "system":
        raise PermissionError("仅 system 角色可更新插件")
    name = str(name or "").strip()
    home = _pkg()._home(ctx)
    prof_dir = home.user_home(ctx, user) / "profiles" / "sdk-preset"
    pkg = _pkg()._read_json(prof_dir / "package.json")
    deps = pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}
    items = _pkg()._profile_plugins(ctx, home, user, role)
    item = next((i for i in items if i["name"] == name), None)
    if item is None:
        raise ValueError("profile 中未找到插件: " + name)
    if item["core"]:
        raise ValueError("核心/受保护插件不可更新: " + name)
    dep = str(deps.get(name) or "")
    if dep.startswith(("link:", "file:", "github:", "git+", "http://", "https://")):
        spec = dep
    else:
        spec = name + "@latest"
    _pkg()._run_dsh(ctx, user, role, ["add", spec], timeout=300)
    _pkg()._shared_plugin_add(ctx, name, spec)
    # core/托管插件更新后保持启用；可选/实验 bundle 保持更新前的启停状态。
    keep_enabled = name in CORE_PROFILE_PLUGINS or bool(item["enabled"])
    _pkg()._ensure_bundle(home.user_home(ctx, user), name, keep_enabled)
    lanes = _pkg()._reload_user(ctx, user, role)
    _pkg()._audit(ctx, user, role, "plugin.update", name, spec=spec, lanes=lanes)
    result = _pkg().catalog(ctx, user, role)
    result["lanes_closed"] = lanes
    result["updated_plugin"] = {"name": name, "spec": spec}
    return result


def init_profile(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# system 初始化 profile（guard/auto-review；其他插件按需安装）。Initialize profile."""
    if role != "system":
        raise PermissionError("仅 system 角色可初始化 profile")
    home = _pkg()._home(ctx)
    marker = home.ensure_profile(ctx, user, role)
    lanes = _pkg()._reload_user(ctx, user, role)
    _pkg()._audit(
        ctx,
        user,
        role,
        "profile.init",
        "sdk-preset",
        lanes=lanes,
    )
    result = _pkg().catalog(ctx, user, role)
    result["lanes_closed"] = lanes
    result["profile_marker"] = marker
    return result
