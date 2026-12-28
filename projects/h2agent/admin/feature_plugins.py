"""
# h2agent 功能插件管理：记忆 / 技能学习（h2agent-learning DSH 插件）/ Feature plugins

h2agent-learning 自 2026-12-26 起改由官网官方插件市场分发，不再随 h2agent 内置 zip；安装后源码位于
.h2/plugins/h2agent-learning。用户在工作区 .h2agent/features.json 中通过 memory / skill_learning
两个独立开关控制（默认 false）。启用前插件必须已安装；系统只在 .h2/plugins 保留一份，启用任一开关时
在用户 profile 只建共享链接，两个均关闭时移除链接；记忆与技能数据位于 .h2/users/<user>/h2agent/，互不通用。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

FEATURE_PLUGINS: dict[str, str] = {
    "memory": "h2agent-learning",
    "skill_learning": "h2agent-learning",
}
LEGACY_FEATURE_PLUGINS = ("h2agent-memory", "h2agent-skill-learn")
FEATURE_STATE_FILE = "learning-features.json"
FEATURE_META: dict[str, dict[str, str]] = {
    "memory": {
        "label": "向量记忆",
        "icon": "database",
        "summary": (
            "每个会话自动整理长期记忆（偏好/画像/项目/事实 + 会话摘要），"
            "运行时按当前问题混合召回并注入 DSH。"
        ),
        "detail": (
            "本地 BGE-small-zh-v1.5 ONNX（随统一学习插件 zip 内置）+ FTS5 trigram 混合检索；"
            "数据在该用户 .h2/users/<user>/h2agent/memory/；不跨用户。"
        ),
        "nav": "记忆",
    },
    "skill_learning": {
        "label": "技能学习",
        "icon": "lightbulb",
        "summary": (
            "从带工具调用的会话与长期记忆中提炼、合并可复用 SKILL.md；"
            "安全技能跨会话验证后自动启用，高风险技能自动隔离。"
        ),
        "detail": (
            "BGE 语义去重/合并；跨会话证据 + 置信度自动启用；高风险隔离可由管理员放行；"
            "30 天休眠（低权重 14 天）、休眠 90 天回收；用户自建/共享技能永不自动删；"
            "数据在该用户 h2agent/auto-skills/。"
        ),
        "nav": "技能学习",
    },
}


def _home(ctx: Any) -> Any:
    """# Home 单例。Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _ws_env(ctx: Any) -> Any:
    """# workspace_env 模块。Workspace env module."""
    return ctx.module.load_module("h2agent/admin/workspace_env")


def _plugins(ctx: Any) -> Any:
    """# plugins 模块。Plugins module."""
    return ctx.module.load_module("h2agent/admin/plugins")


def _learning_source(ctx: Any) -> Path:
    """# 统一学习插件源码目录（官方安装后位于 .h2/plugins）。Learning plugin source dir."""
    return _home(ctx).plugins_dir(ctx) / "h2agent-learning"


def _learning_available(ctx: Any) -> bool:
    """# 学习插件是否已从官方插件市场安装。Whether learning plugin source is installed."""
    try:
        return (_learning_source(ctx) / "package.json").is_file()
    except Exception:  # noqa: BLE001 - missing home/test context
        return False


def read_features(ctx: Any, user: str) -> dict[str, Any]:
    """# 当前用户功能开关（默认全部关闭）。Read per-user feature flags."""
    try:
        home = _home(ctx)
        return _ws_env(ctx).read_features(home.workspace_root(ctx, user))
    except Exception:  # noqa: BLE001 - missing workspace means off
        return {
            "version": 1,
            "memory": False,
            "skill_learning": False,
            "whale": False,
            "plugins": {},
        }


def sync_sources(ctx: Any) -> None:
    """# 确保内置 zip 插件已解压到 .h2/plugins（0.11.0 起无源码目录）。Ensure bundled zip plugins."""
    try:
        home = _home(ctx)
        ctx.module.load_module("h2agent/admin/plugin_packages").ensure_bundled(
            home.project_dir(ctx), home.h2(ctx)
        )
    except Exception:  # noqa: BLE001 - best effort; status exposes missing sources
        pass


def _profile_dir(ctx: Any, user: str) -> Path:
    """# 用户 sdk-preset profile 目录。User profile dir."""
    return _home(ctx).user_home(ctx, user) / "profiles" / "sdk-preset"


def _read_json(path: Path) -> dict[str, Any]:
    """# 读 JSON 对象。Read JSON object."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """# 原子写 JSON。Atomic JSON write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    tmp.replace(path)


def _feature_groups() -> dict[str, list[str]]:
    """# 按插件聚合独立功能开关。Group independent features by plugin."""
    groups: dict[str, list[str]] = {}
    for feature, name in FEATURE_PLUGINS.items():
        groups.setdefault(name, []).append(feature)
    return groups


def _write_learning_state(ctx: Any, home: Any, user: str, features: dict[str, Any]) -> None:
    """# 写 DSH 插件读取的独立开关清单。Write the plugin feature-state manifest."""
    path = home.user_home(ctx, user) / "h2agent" / FEATURE_STATE_FILE
    try:
        _write_json(
            path,
            {
                "version": 1,
                "memory": bool(features.get("memory")),
                "skill_learning": bool(features.get("skill_learning")),
            },
        )
    except Exception:  # noqa: BLE001 - manifest is best effort
        pass


def sync_profile(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# 按功能开关校正用户 profile 的合并学习插件依赖/副本/bundle。Sync merged learning plugin."""
    home = _home(ctx)
    features = read_features(ctx, user)
    target = _profile_dir(ctx, user)
    any_on = any(bool(features.get(key)) for key in FEATURE_PLUGINS)
    if any_on or (target / "package.json").is_file():
        _write_learning_state(ctx, home, user, features)
    if not (target / "package.json").is_file():
        if not any_on:
            return {"installed": {}, "bundles": {}, "created": False}
        try:
            home.ensure_profile(ctx, user, role)
        except Exception:  # noqa: BLE001 - profile may be unavailable offline
            return {"installed": {}, "bundles": {}, "created": False}
    pkg = _read_json(target / "package.json")
    if not pkg:
        return {"installed": {}, "bundles": {}, "created": False}
    deps = dict(pkg.get("dependencies") or {}) if isinstance(pkg.get("dependencies"), dict) else {}
    dsh = dict(pkg.get("dsh") or {}) if isinstance(pkg.get("dsh"), dict) else {}
    prof_cfg = dict(dsh.get("profile") or {}) if isinstance(dsh.get("profile"), dict) else {}
    bundles = {str(item) for item in (prof_cfg.get("bundles") or [])}
    changed = False
    installed: dict[str, bool] = {}
    bundle_state: dict[str, bool] = {}
    link_mod = ctx.module.load_module("h2agent/admin/shared_plugin")
    for name, feature_keys in _feature_groups().items():
        enabled = any(bool(features.get(feature)) for feature in feature_keys)
        src = home.plugins_dir(ctx) / name
        dst = target / "node_modules" / name
        if enabled and src.is_dir():
            try:
                link_mod.link_shared_plugin(src, dst, ignore_models=(name == "h2agent-learning"))
            except Exception:  # noqa: BLE001 - link failure leaves system source intact
                pass
            desired = "file:" + str(src)
            if deps.get(name) != desired:
                deps[name] = desired
                changed = True
            if name not in bundles:
                bundles.add(name)
                changed = True
        else:
            try:
                link_mod.remove_plugin_entry(dst)
            except Exception:  # noqa: BLE001 - best effort cleanup
                pass
            if name in deps:
                deps.pop(name, None)
                changed = True
            if name in bundles:
                bundles.discard(name)
                changed = True
        installed[name] = (dst / "package.json").is_file()
        bundle_state[name] = name in bundles
    for legacy in LEGACY_FEATURE_PLUGINS:
        if legacy in deps:
            deps.pop(legacy, None)
            changed = True
        if legacy in bundles:
            bundles.discard(legacy)
            changed = True
        legacy_dir = target / "node_modules" / legacy
        try:
            link_mod.remove_plugin_entry(legacy_dir)
        except Exception:  # noqa: BLE001 - best effort cleanup
            pass
    if changed:
        prof_cfg["bundles"] = sorted(bundles)
        dsh["profile"] = prof_cfg
        pkg["dsh"] = dsh
        pkg["dependencies"] = deps
        _write_json(target / "package.json", pkg)
    return {"installed": installed, "bundles": bundle_state, "created": False}


def _cleanup_legacy_installed(ctx: Any) -> list[str]:
    """# 合并后清理旧内置学习插件目录与注册表记录。Remove legacy installed learning plugins."""
    home = _home(ctx)
    plugins = home.plugins_dir(ctx)
    if not (plugins / "h2agent-learning" / "package.json").is_file():
        return []
    registry_path = home.h2(ctx) / "plugins" / "registry.json"
    registry = _read_json(registry_path)
    if isinstance(registry, dict) and isinstance(registry.get("plugins"), dict):
        changed = False
        for legacy in LEGACY_FEATURE_PLUGINS:
            if legacy in registry["plugins"]:
                registry["plugins"].pop(legacy, None)
                changed = True
        if changed:
            _write_json(registry_path, registry)
    removed: list[str] = []
    for legacy in LEGACY_FEATURE_PLUGINS:
        target = plugins / legacy
        if not target.exists():
            continue
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target, ignore_errors=True)
        else:
            try:
                target.unlink()
            except OSError:
                pass
        if not target.exists():
            removed.append(legacy)
    return removed


def migrate(ctx: Any) -> dict[str, Any]:
    """# 启动迁移：用户 profile 的旧记忆/技能插件统一换为合并学习插件。Migrate profiles."""
    users: list[tuple[str, str]] = []
    try:
        auth = ctx.module.load_module("sys/admin/auth")
        rows = auth.list_users(ctx)
    except Exception:  # noqa: BLE001 - auth may be unavailable in standalone tests
        rows = []
    for item in rows if isinstance(rows, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("username") or item.get("user") or "").strip()
        if name:
            users.append((name, str(item.get("role") or "user")))
    synced = 0
    skipped = 0
    for name, role in users:
        try:
            target = _profile_dir(ctx, name)
            features = read_features(ctx, name)
            has_profile = (target / "package.json").is_file()
            if not has_profile and not any(bool(features.get(key)) for key in FEATURE_PLUGINS):
                skipped += 1
                continue
            sync_profile(ctx, name, role)
            if has_profile:
                try:
                    _home(ctx)._refresh_profile_guard(ctx, target)
                except Exception:  # noqa: BLE001 - guard shared-link refresh is best effort
                    pass
            synced += 1
        except Exception:  # noqa: BLE001 - per-user migration is best effort
            skipped += 1
    cleaned = _cleanup_legacy_installed(ctx)
    return {
        "users": len(users),
        "synced": synced,
        "skipped": skipped,
        "cleaned": cleaned,
    }


def status(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# 功能插件状态（插件页「插件」tab 与 API）。Feature plugin status."""
    home = _home(ctx)
    features = read_features(ctx, user)
    target = _profile_dir(ctx, user)
    pkg = _read_json(target / "package.json")
    deps = pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}
    dsh = pkg.get("dsh") if isinstance(pkg.get("dsh"), dict) else {}
    prof_cfg = dsh.get("profile") if isinstance(dsh.get("profile"), dict) else {}
    bundles = {str(item) for item in (prof_cfg.get("bundles") or [])}
    items: list[dict[str, Any]] = []
    for feature, name in FEATURE_PLUGINS.items():
        meta = FEATURE_META.get(feature, {})
        src = home.plugins_dir(ctx) / name
        src_available = (src / "package.json").is_file()
        installed = bool((target / "node_modules" / name / "package.json").is_file())
        enabled = bool(features.get(feature))
        pkg_meta = _read_json(src / "package.json")
        items.append(
            {
                "feature": feature,
                "plugin": name,
                "label": meta.get("label", feature),
                "icon": meta.get("icon", "plugin"),
                "summary": meta.get("summary", ""),
                "detail": meta.get("detail", ""),
                "nav": meta.get("nav", meta.get("label", feature)),
                "enabled": enabled,
                "installed": installed,
                "in_profile": name in deps,
                "bundled": name in bundles,
                "source": (
                    "官方插件 · .h2/plugins/" + name if src_available else "官方插件市场（未安装）"
                ),
                "source_synced": src_available,
                "available": src_available,
                "install_hint": (
                    ""
                    if src_available
                    else "请先在「官方插件」标签页安装 h2agent-learning，再启用记忆/技能学习"
                ),
                "active": bool(enabled and installed and name in bundles),
                "default_enabled": False,
                "builtin": False,
                "format": "dsh",
                "version": str(pkg_meta.get("version") or ""),
                "license": str(pkg_meta.get("license") or ""),
                "core": False,
                "toggleable": True,
                "removable": False,
                "auto_archive_days": 30,
                "auto_trash_days": 90,
            }
        )
    try:
        packages = ctx.module.load_module("h2agent/admin/plugin_packages")
        for meta in packages.native_plugins(ctx, user):
            roles = [str(x) for x in (meta.get("roles") or []) if str(x)]
            if roles and role not in roles:
                continue
            pid = str(meta.get("id") or "")
            key = str(meta.get("feature_key") or ("plugin:" + pid))
            items.append(
                {
                    "feature": key,
                    "plugin": pid,
                    "label": meta.get("title") or pid,
                    "icon": meta.get("icon") or "plugin",
                    "summary": meta.get("summary") or "",
                    "detail": meta.get("detail") or "",
                    "nav": "",
                    "enabled": bool(meta.get("enabled")),
                    "installed": True,
                    "in_profile": False,
                    "bundled": bool(meta.get("source") == "bundled"),
                    "source": ".h2/plugins/" + pid,
                    "source_synced": True,
                    "active": bool(meta.get("enabled")),
                    "default_enabled": bool(meta.get("default_enabled")),
                    "builtin": str(meta.get("source") or "") == "bundled",
                    "format": "h2agent",
                    "version": str(meta.get("version") or ""),
                    "license": str(meta.get("license") or ""),
                    "core": bool(meta.get("core")),
                    "toggleable": not bool(meta.get("core")),
                    "removable": str(meta.get("source") or "") == "upload",
                    "auto_archive_days": 0,
                    "auto_trash_days": 0,
                }
            )
    except Exception:  # noqa: BLE001 - native plugin status best effort
        pass
    return {
        "features": features,
        "items": items,
        "paths": {"profile": str(target)},
    }


def toggle(ctx: Any, user: str, role: str, feature: str, enabled: bool) -> dict[str, Any]:
    """# 开启/关闭用户功能插件：写 features.json、同步 profile 本地插件、关闭旧泳道。Toggle feature."""
    feature = str(feature or "").strip()
    if feature == "whale":
        home = _home(ctx)
        _ws_env(ctx).write_features(home.workspace_root(ctx, user), {"whale": bool(enabled)})
        data = status(ctx, user, role)
        data["ok"] = True
        return data
    if feature.startswith("plugin:"):
        packages = ctx.module.load_module("h2agent/admin/plugin_packages")
        packages.toggle_native(ctx, user, role, feature.split(":", 1)[1], bool(enabled))
        data = status(ctx, user, role)
        data["ok"] = True
        return data
    if feature not in FEATURE_PLUGINS:
        raise ValueError("未知功能插件: " + feature)
    home = _home(ctx)
    if enabled and not _learning_available(ctx):
        raise ValueError(
            "h2agent-learning 未安装：请先在「官方插件」标签页安装该插件，再启用记忆/技能学习"
        )
    _ws_env(ctx).write_features(home.workspace_root(ctx, user), {feature: bool(enabled)})
    sync_sources(ctx)
    sync_profile(ctx, user, role)
    if feature == "skill_learning":
        try:
            ctx.module.load_module("h2agent/admin/skills_learn").sync_user_skills(ctx, user)
        except Exception:  # noqa: BLE001 - best effort
            pass
    if feature == "memory" and not enabled:
        try:
            ctx.module.load_module("h2agent/admin/memory").clear_recalls(ctx, user)
        except Exception:  # noqa: BLE001 - best effort
            pass
    try:
        _plugins(ctx)._reload_user(ctx, user, role)
    except Exception:  # noqa: BLE001 - lane reload best effort
        pass
    data = status(ctx, user, role)
    data["ok"] = True
    return data
