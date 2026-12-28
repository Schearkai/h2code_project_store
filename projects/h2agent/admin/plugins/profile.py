"""
# h2agent 插件 profile 管理与同步 / h2agent plugin profile management and sync

sdk-preset profile 插件/bundle 列表、dsh plugin 命令、bundle 校正、托管插件迁移与同步。
sdk-preset plugin/bundle listing, dsh commands, bundle reconciliation and managed sync.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .common import _pkg
from .constants import (
    BASE_PROFILE_BUNDLES,
    BASE_PROFILE_DEPS,
    CORE_PROFILE_PLUGINS,
    FEATURE_PROFILE_DEPS,
    FEATURE_PROFILE_INFO,
    FEATURE_PROFILE_PLUGINS,
    MANAGED_PROFILE_PLUGINS,
    SYSTEM_DEFAULT_PROFILE_PLUGINS,
)


def _plugins_dir(ctx: Any, home: Any) -> Path:
    """# 插件目录（兼容无 plugins_dir 的测试替身）。Plugin dir with legacy fallback."""
    try:
        return home.plugins_dir(ctx)
    except Exception:  # noqa: BLE001 - test/home stand-ins
        return home.project_dir(ctx) / "dsh" / "plugins"


def _plugins(ctx: Any, home: Any, mcp_enabled: bool) -> list[dict[str, Any]]:
    """# 组装插件/集成列表。Build plugin/integration list."""
    project = home.project_dir(ctx)
    guard_pkg = _pkg()._read_json(_plugins_dir(ctx, home) / "h2agent-guard" / "package.json")
    guard_synced = (_plugins_dir(ctx, home) / "h2agent-guard" / "package.json").is_file()
    browser_cli = bool(shutil.which("browser-control"))
    browser_skill = (project / "dsh" / "skills" / "browser-control" / "SKILL.md").is_file()
    return [
        {
            "id": "h2agent-guard",
            "name": "h2agent-guard",
            "kind": "DSH 插件",
            "enabled": bool(guard_synced),
            "toggleable": False,
            "version": str(guard_pkg.get("version") or "0.3.0"),
            "description": str(guard_pkg.get("description") or "h2agent 守卫策略插件"),
            "detail": "核心路径/读取隐私/git/rm/命令守卫；审批通过 SDK approval 回调与 h2agent 桥接。",
            "path": ".h2/plugins/h2agent-guard",
        },
        {
            "id": "mcp-h2codedev",
            "name": "h2code-dev MCP",
            "kind": "MCP 客户端",
            "enabled": mcp_enabled,
            "toggleable": True,
            "version": "runtime 0.3.0-rc.2 内置",
            "description": "@deepseek-ai/dsh-mcp-client 以 stdio 连接仓库内 h2code_dev.py",
            "detail": (
                "提供 h2code_overview/read/search/docs/check/scaffold 六个只读开发工具 + "
                "h2code_project_control 内部项目生命周期控制（仅 system；无需命令，不经 shell）。"
            ),
            "path": "dsh/mcp/h2code_dev.py",
        },
        {
            "id": "shared-skills",
            "name": "共享技能（skill 工具）",
            "kind": "技能",
            "enabled": True,
            "toggleable": False,
            "version": "仓库 dsh/skills 同步",
            "description": "SKILL.md 驱动的按需指引；模型通过 skill 工具读取",
            "detail": "按用户启停单个技能；停用后该用户新运行不再看到对应 skill 文件。",
            "path": "dsh/skills",
        },
        {
            "id": "browser-control",
            "name": "Browser Control",
            "kind": "CLI + 技能",
            "enabled": browser_cli,
            "toggleable": False,
            "version": "CLI: " + ("已安装" if browser_cli else "未安装"),
            "description": "浏览器控制 CLI 与 browser-control SKILL.md",
            "detail": "宿主 CLI（@opencode-ai/browser-control，npm -g）不会自动安装，换机需手动安装并连接浏览器扩展；skill 文档："
            + ("已同步" if browser_skill else "缺失"),
            "path": "dsh/skills/browser-control",
        },
        {
            "id": "h2agent-automation",
            "name": "h2agent 自动化",
            "kind": "内置",
            "enabled": True,
            "toggleable": False,
            "version": "h2agent",
            "description": "内置 cron 调度、无人值守运行与报告（非 DSH 插件）",
            "detail": "任务与报告在 /automations；每次运行使用任务 owner 的模型与工作区。",
            "path": "admin/automation.py + admin/cron.py",
        },
    ]


def _profile_plugins(ctx: Any, home: Any, user: str, role: str) -> list[dict[str, Any]]:
    """# 当前用户 sdk-preset profile 的插件/bundle 列表。Profile plugin list."""
    prof_dir = home.user_home(ctx, user) / "profiles" / "sdk-preset"
    pkg = _pkg()._read_json(prof_dir / "package.json")
    deps = pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}
    dsh_cfg = pkg.get("dsh") if isinstance(pkg.get("dsh"), dict) else {}
    prof_cfg = dsh_cfg.get("profile") if isinstance(dsh_cfg.get("profile"), dict) else {}
    raw_bundles = prof_cfg.get("bundles")
    bundles = [str(item) for item in raw_bundles] if isinstance(raw_bundles, list) else []
    names = sorted(set(bundles) | set(str(k) for k in deps))
    items: list[dict[str, Any]] = []
    try:
        features = _pkg()._ws_env(ctx).read_features(home.workspace_root(ctx, user))
    except Exception:  # noqa: BLE001 - features default off
        features = {}
    plugin_flags = features.get("plugins") if isinstance(features.get("plugins"), dict) else {}
    for name in names:
        if name in FEATURE_PROFILE_DEPS:
            continue
        meta = _pkg()._read_json(prof_dir / "node_modules" / name / "package.json")
        h2a = meta.get("h2agent") if isinstance(meta.get("h2agent"), dict) else {}
        raw_roles = h2a.get("roles") if isinstance(h2a.get("roles"), list) else []
        roles = [str(x) for x in raw_roles]
        if roles and role not in roles:
            continue
        # core 仅限真正核心/受保护集合；其余 @deepseek-ai/* 可选/实验 bundle 不再视为 core。
        core = name in CORE_PROFILE_PLUGINS
        managed = name in MANAGED_PROFILE_PLUGINS
        builtin = name in {"h2agent-guard"}
        if builtin:
            source = "内置 zip · DSH 格式"
        elif managed:
            source = "h2agent 托管/核心"
        elif core:
            source = "DSH 核心/内置"
        elif name.startswith("@deepseek-ai/"):
            source = "DSH 可选/实验 bundle"
        else:
            source = "profile 插件"
        if core:
            enabled = True
        elif name in SYSTEM_DEFAULT_PROFILE_PLUGINS:
            enabled = bool(plugin_flags.get(name, True))
        else:
            enabled = bool(plugin_flags.get(name, False))
        items.append(
            {
                "name": name,
                "version": str(meta.get("version") or ""),
                "description": str(meta.get("description") or "")[:260],
                "enabled": enabled,
                "default_enabled": bool(core or name in SYSTEM_DEFAULT_PROFILE_PLUGINS),
                "installed": name in deps,
                "core": core,
                "managed": managed,
                "experimental": name.startswith("@deepseek-ai/dsh-experimental-"),
                "toggleable": not core,
                "removable": (not core) and role == "system",
                "source": source,
                "updatable": bool(role == "system" and not core),
                "builtin": builtin,
                "format": "dsh",
                "license": str(meta.get("license") or ("Apache-2.0" if builtin else "")),
            }
        )
    # 统一学习插件 h2agent-learning（官方插件市场分发）：一个插件行内含两个独立开关。
    feature_groups: dict[str, list[str]] = {}
    for feat_key, name in FEATURE_PROFILE_PLUGINS.items():
        feature_groups.setdefault(name, []).append(feat_key)
    for name, feature_keys in feature_groups.items():
        info = FEATURE_PROFILE_INFO.get(name, {})
        meta = _pkg()._read_json(prof_dir / "node_modules" / name / "package.json") or {}
        if not meta:
            meta = _pkg()._read_json(_plugins_dir(ctx, home) / name / "package.json") or {}
        source_dir = _plugins_dir(ctx, home) / name
        available = (source_dir / "package.json").is_file()
        labels = info.get("features") if isinstance(info.get("features"), dict) else {}
        feature_items = [
            {
                "feature": feat_key,
                "label": str(labels.get(feat_key) or feat_key),
                "enabled": bool(features.get(feat_key)),
            }
            for feat_key in feature_keys
        ]
        enabled = any(item["enabled"] for item in feature_items)
        items.append(
            {
                "name": name,
                "version": str(meta.get("version") or ""),
                "description": str(info.get("description") or meta.get("description") or "")[:300],
                "enabled": enabled,
                "installed": name in deps
                or (prof_dir / "node_modules" / name / "package.json").is_file(),
                "available": available,
                "source_synced": available,
                "bundled": name in bundles,
                "feature": feature_keys[0] if len(feature_keys) == 1 else "",
                "features": feature_items,
                "label": str(info.get("label") or ""),
                "default_enabled": False,
                "core": False,
                "managed": True,
                "experimental": False,
                "toggleable": True,
                "removable": False,
                "source": ("官方插件 · DSH 格式" if available else "官方插件市场（未安装）"),
                "updatable": False,
                "builtin": False,
                "format": "dsh",
                "license": str(meta.get("license") or "Apache-2.0"),
            }
        )
    try:
        packages = ctx.module.load_module("h2agent/admin/plugin_packages")
        for meta in packages.native_plugins(ctx, user):
            if meta.get("roles") and role not in meta.get("roles"):
                continue
            pid = str(meta.get("id") or "")
            key = str(meta.get("feature_key") or ("plugin:" + pid))
            items.append(
                {
                    "name": pid,
                    "version": str(meta.get("version") or ""),
                    "description": str(meta.get("summary") or meta.get("description") or "")[:300],
                    "enabled": bool(meta.get("enabled")),
                    "installed": True,
                    "bundled": str(meta.get("source") or "") == "bundled",
                    "feature": key,
                    "label": str(meta.get("title") or pid),
                    "default_enabled": bool(meta.get("default_enabled")),
                    "roles": list(meta.get("roles") or []),
                    "core": bool(meta.get("core")),
                    "managed": True,
                    "experimental": False,
                    "toggleable": not bool(meta.get("core")),
                    "removable": str(meta.get("source") or "") == "upload" and role == "system",
                    "source": "内置 zip · h2agent 格式"
                    if str(meta.get("source") or "") == "bundled"
                    else "本地上传 · h2agent 格式",
                    "updatable": False,
                    "builtin": str(meta.get("source") or "") == "bundled",
                    "format": "h2agent",
                    "license": str(meta.get("license") or ""),
                }
            )
    except Exception:  # noqa: BLE001 - native plugin list best-effort
        pass
    return items


def _system_identity(ctx: Any) -> str:
    """# 查找 system 角色用户名（共享插件安装源）。Find system user."""
    try:
        auth = ctx.module.load_module("sys/admin/auth")
        users = auth.list_users(ctx)
    except Exception:  # noqa: BLE001 - optional auth module
        users = []
    for item in users if isinstance(users, list) else []:
        if isinstance(item, dict) and str(item.get("role") or "") == "system":
            name = str(item.get("username") or item.get("user") or "").strip()
            if name:
                return name
    return ""


def _system_profile(ctx: Any, home: Any) -> Path | None:
    """# 找到 system 角色的 profile（共享插件安装源）。Find system profile."""
    sys_user = _pkg()._system_identity(ctx)
    if not sys_user:
        return None
    prof = home.user_home(ctx, sys_user) / "profiles" / "sdk-preset"
    return prof if (prof / "package.json").is_file() else None


def _run_dsh(ctx: Any, user: str, role: str, args: list[str], timeout: int = 240) -> None:
    """# 在用户 sdk-preset profile 上执行 dsh plugin 命令。Run dsh plugin command for user."""
    home = _pkg()._home(ctx)
    home.ensure_profile(ctx, user, role)
    home_mod = ctx.module.load_module("h2agent/admin/home")
    dsh = home_mod._dsh_bin()
    env = os.environ.copy()
    env["DSH_HOME"] = str(home.user_home(ctx, user))
    install_home = os.environ.get("H2AGENT_INSTALL_HOME", "").strip()
    # 必须与 ensure_profile 安装时一致：使用该用户的 home（pnpm store 位于其下），
    # 否则 dsh plugin add/remove 会因 store 不一致报 ERR_PNPM_UNEXPECTED_STORE。
    home_dir = Path(install_home).expanduser() if install_home else home.user_os_home(ctx, user)
    home_mod._set_home_env(env, home_dir)
    try:
        proc = subprocess.run(
            [dsh, "plugin", "--profile", "sdk-preset", *args],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("dsh plugin 执行超时（" + str(timeout) + "s）") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "plugin command failed").strip()
        detail = re.sub(r"\s+", " ", detail)[-360:]
        raise RuntimeError("dsh plugin " + " ".join(args[:2]) + " 失败: " + detail)


def _ensure_bundle(user_home: Path, name: str, enabled: bool) -> None:
    """# 校正 sdk-preset package.json 的 bundles 列表。Ensure profile bundle list."""
    if not enabled and name in CORE_PROFILE_PLUGINS:
        raise ValueError("核心/受保护插件不可停用: " + name)
    pkg_path = user_home / "profiles" / "sdk-preset" / "package.json"
    data = _pkg()._read_json(pkg_path)
    dsh_cfg = data.get("dsh") if isinstance(data.get("dsh"), dict) else {}
    dsh_cfg = dict(dsh_cfg)
    profile_cfg = dsh_cfg.get("profile") if isinstance(dsh_cfg.get("profile"), dict) else {}
    profile_cfg = dict(profile_cfg)
    raw_bundles = profile_cfg.get("bundles")
    bundles = [str(item) for item in raw_bundles] if isinstance(raw_bundles, list) else []
    if enabled and name not in bundles:
        bundles.append(name)
    if not enabled:
        bundles = [item for item in bundles if item != name]
    profile_cfg["bundles"] = bundles
    dsh_cfg["profile"] = profile_cfg
    data["dsh"] = dsh_cfg
    tmp_path = pkg_path.with_name(pkg_path.name + ".tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    os.replace(tmp_path, pkg_path)


def _all_users(ctx: Any) -> list[tuple[str, str]]:
    """# 列出所有用户名/角色（用于共享插件同步与清理）。List users and roles."""
    try:
        auth = ctx.module.load_module("sys/admin/auth")
        users = auth.list_users(ctx)
    except Exception:  # noqa: BLE001 - optional auth
        users = []
    out: list[tuple[str, str]] = []
    for item in users if isinstance(users, list) else []:
        if isinstance(item, dict):
            name = str(item.get("username") or item.get("user") or "").strip()
            if name:
                out.append((name, str(item.get("role") or "user")))
    return out


def _sync_all_users(ctx: Any, fallback_user: str, fallback_role: str) -> None:
    """# 同步共享插件到所有用户 profile（不存在的 profile 先播种），让新会话/新泳道生效。Sync all users."""
    home = _pkg()._home(ctx)
    seen: set[str] = set()
    users = _all_users(ctx)
    if fallback_user:
        users.append((fallback_user, fallback_role))
    for name, role in users:
        if name in seen:
            continue
        seen.add(name)
        try:
            home.ensure_profile(ctx, name, role)
            _sync_managed_plugins(ctx, name, role)
        except Exception:  # noqa: BLE001 - per-user best effort; next lane sync retries
            continue


def _reload_all_users(ctx: Any, fallback_user: str, fallback_role: str) -> int:
    """# 关闭所有用户泳道（共享插件安装/卸载后让新配置生效）。Close lanes for all users."""
    lanes = 0
    seen: set[str] = set()
    for name, role in _all_users(ctx):
        seen.add(name)
        lanes += _pkg()._reload_user(ctx, name, role)
    if fallback_user and fallback_user not in seen:
        lanes += _pkg()._reload_user(ctx, fallback_user, fallback_role)
    return lanes


def _copy_dir_tree(src: Path, dst: Path) -> None:
    """# 复制插件目录（忽略缓存/依赖目录，链接安全）。Copy plugin dir."""
    src, dst = Path(src), Path(dst)
    if not (src / "package.json").is_file():
        raise ValueError("插件源目录缺少 package.json: " + str(src))
    if dst.is_symlink() or getattr(dst, "is_junction", lambda: False)():
        try:
            dst.unlink(missing_ok=True)
        except OSError:
            os.rmdir(dst)
    elif dst.exists():
        shutil.rmtree(dst, ignore_errors=True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        src, dst, ignore=shutil.ignore_patterns("__pycache__", "node_modules", ".git", ".DS_Store")
    )


def _install_dir_into_profile(
    ctx: Any, home: Any, user: str, role: str, name: str, src: Path, enabled: bool = True
) -> None:
    """# 离线把共享插件链接进用户 profile（node_modules + deps + bundles，不复制源）。Install dir offline."""
    home.ensure_profile(ctx, user, role)
    prof = home.user_home(ctx, user) / "profiles" / "sdk-preset"
    link_mod = ctx.module.load_module("h2agent/admin/shared_plugin")
    link_mod.link_shared_plugin(
        Path(src), prof / "node_modules" / name, ignore_models=(name == "h2agent-learning")
    )
    pkg_path = prof / "package.json"
    pkg = _pkg()._read_json(pkg_path)
    deps = pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}
    deps = dict(deps)
    deps[name] = "file:" + str(Path(src).resolve())
    pkg["dependencies"] = deps
    pkg_path.write_text(json.dumps(pkg, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    if enabled:
        _pkg()._ensure_bundle(home.user_home(ctx, user), name, True)
    _pkg()._sync_managed_plugins(ctx, user, role)


def _remove_plugin_files(ctx: Any, name: str, *, keep_shared: bool = False) -> list[str]:
    """# 清理某插件在所有用户 profile / shared / .h2/plugins 的文件与配置。Clean plugin files everywhere."""
    home = _pkg()._home(ctx)
    removed: list[str] = []
    if not keep_shared:
        try:
            _pkg()._shared_plugin_remove(ctx, name)
        except Exception:  # noqa: BLE001 - test/stand-in contexts
            pass
    targets: list[tuple[str, str]] = _all_users(ctx)
    if not targets:
        sys_user = _pkg()._system_identity(ctx) or "system"
        targets = [(sys_user, "system")]

    def _strip_plugin(obj: Any, target: str) -> Any:
        """# 递归移除 JSON 中与插件同名的键（compatibility.json 豁免等）。Strip plugin keys recursively."""
        if isinstance(obj, dict):
            out = {}
            for key, value in obj.items():
                if str(key) == target:
                    continue
                out[key] = _strip_plugin(value, target)
            return out
        if isinstance(obj, list):
            return [_strip_plugin(item, target) for item in obj]
        return obj

    try:
        _pkg().drop_plugin_disabled_resources(ctx, name, targets)
    except Exception:  # noqa: BLE001 - best-effort resource state cleanup
        pass
    for uname, _role in targets:
        prof = home.user_home(ctx, uname) / "profiles" / "sdk-preset"
        nm = prof / "node_modules" / name
        if nm.is_symlink() or getattr(nm, "is_junction", lambda: False)() or nm.exists():
            try:
                link_mod = ctx.module.load_module("h2agent/admin/shared_plugin")
                link_mod.remove_plugin_entry(nm)
                removed.append(str(nm))
            except Exception:  # noqa: BLE001 - best effort cleanup
                pass
        pkg_path = prof / "package.json"
        pkg = _pkg()._read_json(pkg_path)
        if isinstance(pkg, dict) and pkg:
            deps = pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}
            if name in deps:
                deps = dict(deps)
                deps.pop(name, None)
                pkg["dependencies"] = deps
            dsh = pkg.get("dsh") if isinstance(pkg.get("dsh"), dict) else {}
            prof_cfg = dsh.get("profile") if isinstance(dsh.get("profile"), dict) else {}
            bundles = [str(x) for x in (prof_cfg.get("bundles") or []) if str(x) != name]
            prof_cfg = dict(prof_cfg)
            prof_cfg["bundles"] = bundles
            dsh = dict(dsh)
            dsh["profile"] = prof_cfg
            pkg["dsh"] = dsh
            pkg_path.write_text(
                json.dumps(pkg, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8"
            )
        # 清理插件停用/工具停用记录，避免重装后仍处于停用状态。
        try:
            settings = home.user_settings(ctx, uname)
            patch: dict[str, Any] = {}
            for key in ("plugins_disabled", "tools_disabled"):
                values = settings.get(key) if isinstance(settings.get(key), list) else []
                if name in values:
                    patch[key] = [str(item) for item in values if str(item) != name]
            if patch:
                home.save_user_settings(ctx, uname, patch)
                removed.append("settings:" + uname)
        except Exception:  # noqa: BLE001 - stand-in home / best effort
            pass
        # 清理工作区原生插件开关映射。
        try:
            ws = home.workspace_root(ctx, uname)
            ws_env = _pkg()._ws_env(ctx)
            features = ws_env.read_features(ws)
            raw_map = features.get("plugins")
            plugins_map = raw_map if isinstance(raw_map, dict) else {}
            if name in plugins_map:
                cleaned = {str(k): v for k, v in plugins_map.items() if str(k) != name}
                ws_env.write_features(ws, {"plugins": cleaned})
                removed.append("features:" + uname)
        except Exception:  # noqa: BLE001 - best effort
            pass
        # 清理用户级插件配置（密钥等不回留在磁盘上）。
        try:
            _pkg().drop_plugin_config(ctx, uname, name)
        except Exception:  # noqa: BLE001 - best effort per user
            pass
        # 清理 compatibility.json 中的插件豁免（重装后不再被旧豁免影响）。
        compat_path = prof / "compatibility.json"
        if compat_path.is_file():
            raw = _pkg()._read_json(compat_path)
            if raw:
                cleaned = _strip_plugin(raw, name)
                if cleaned != raw:
                    compat_path.write_text(
                        json.dumps(cleaned, ensure_ascii=False, indent=2) + chr(10),
                        encoding="utf-8",
                    )
                    removed.append(str(compat_path))
        # 清理 h2agent 生成/缓存的 preset 与 lane patch 文件（下次启动按当前插件重生成）。
        try:
            h2_root = home.h2(ctx)
        except Exception:  # noqa: BLE001 - test/stand-in home
            h2_root = home.project_dir(ctx) / ".h2"
        gen_dir = Path(h2_root) / "users" / uname / "h2agent"
        if gen_dir.is_dir():
            for pattern in ("patch-*.json", "*.patch.yml"):
                for item in sorted(gen_dir.glob(pattern)):
                    try:
                        item.unlink()
                        removed.append(str(item))
                    except OSError:
                        continue
    return removed


def _migrate_shared_plugins(ctx: Any, home: Any, sys_user: str) -> list[dict[str, str]]:
    """# 旧 system profile 已装插件导入共享清单。Import legacy system plugins into manifest."""
    manifest = _pkg()._load_shared_plugins(ctx)
    prof = home.user_home(ctx, sys_user) / "profiles" / "sdk-preset"
    pkg = _pkg()._read_json(prof / "package.json")
    deps = pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}
    known = {item["name"] for item in manifest}
    changed = False
    for name, spec in deps.items():
        key = str(name)
        if (
            key in BASE_PROFILE_DEPS
            or key in CORE_PROFILE_PLUGINS
            or key in FEATURE_PROFILE_DEPS
            or key in known
        ):
            continue
        manifest.append({"name": key, "spec": str(spec)})
        changed = True
    if changed:
        manifest.sort(key=lambda item: item["name"])
        _pkg()._save_shared_plugins(ctx, manifest)
    return manifest


def _sync_managed_plugins(ctx: Any, user: str, role: str) -> None:
    """# 由仓库共享清单驱动：确保 system 已安装、同步各用户 profile（保留 plugins_disabled）。"""
    home = _pkg()._home(ctx)
    sys_user = _pkg()._system_identity(ctx)
    if not sys_user:
        return
    sys_prof = home.user_home(ctx, sys_user) / "profiles" / "sdk-preset"
    if not (sys_prof / "package.json").is_file():
        # 共享清单为空时仍须初始化 system profile（guard + auto-review）；其他共享插件按普通插件处理。
        try:
            home.ensure_profile(ctx, sys_user, "system")
        except Exception:  # noqa: BLE001 - profile build may fail in offline env
            return
    manifest = _pkg()._migrate_shared_plugins(ctx, home, sys_user)
    sys_pkg = _pkg()._read_json(sys_prof / "package.json")
    sys_deps = sys_pkg.get("dependencies") if isinstance(sys_pkg.get("dependencies"), dict) else {}
    for entry in manifest:
        name = str(entry.get("name") or "")
        spec = str(entry.get("spec") or name)
        if not name or name in sys_deps:
            continue
        try:
            if spec.startswith("file:"):
                _install_dir_into_profile(
                    ctx, home, sys_user, "system", name, Path(spec[5:]), enabled=True
                )
            else:
                _pkg()._run_dsh(ctx, sys_user, "system", ["add", spec], timeout=300)
                _pkg()._ensure_bundle(home.user_home(ctx, sys_user), name, True)
            sys_deps[name] = spec
        except Exception:  # noqa: BLE001 - offline rebuild retries later
            continue
    sys_pkg = _pkg()._read_json(sys_prof / "package.json")
    sys_deps = sys_pkg.get("dependencies") if isinstance(sys_pkg.get("dependencies"), dict) else {}
    extras = [
        str(name)
        for name in sys_deps
        if str(name) not in BASE_PROFILE_DEPS
        and str(name) not in CORE_PROFILE_PLUGINS
        and str(name) not in FEATURE_PROFILE_DEPS
    ]
    target = home.user_home(ctx, user) / "profiles" / "sdk-preset"
    if not (target / "package.json").is_file():
        try:
            home.ensure_profile(ctx, user, role)
        except Exception:  # noqa: BLE001 - profile build may fail
            return
    pkg = _pkg()._read_json(target / "package.json")
    if not isinstance(pkg, dict) or not pkg:
        return
    deps = pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}
    deps = dict(deps)
    for name in BASE_PROFILE_DEPS:
        if name not in deps and name in sys_deps:
            deps[name] = str(sys_deps[name])
    sys_prof = home.user_home(ctx, sys_user) / "profiles" / "sdk-preset"
    for name in extras:
        dep = str(sys_deps.get(name) or "")
        deps[name] = dep
        nm_target = target / "node_modules" / name
        source = None
        try:
            shared = home.plugins_dir(ctx) / name
        except Exception:  # noqa: BLE001 - test/stand-in home without plugins_dir
            shared = None
        if shared is not None and (shared / "package.json").is_file():
            source = shared
        elif dep.startswith("file:"):
            source = Path(dep[5:])
        elif (sys_prof / "node_modules" / name / "package.json").is_file():
            source = sys_prof / "node_modules" / name
        if source is not None and (source / "package.json").is_file():
            try:
                link_mod = ctx.module.load_module("h2agent/admin/shared_plugin")
                link_mod.link_shared_plugin(
                    source, nm_target, ignore_models=(name == "h2agent-learning")
                )
            except Exception:  # noqa: BLE001 - lazy retry on next access
                pass
    try:
        feature_flags = _pkg()._ws_env(ctx).read_features(home.workspace_root(ctx, user))
    except Exception:  # noqa: BLE001 - features default off
        feature_flags = {}
    feature_on = {
        name for key, name in FEATURE_PROFILE_PLUGINS.items() if bool(feature_flags.get(key))
    }
    for name in FEATURE_PROFILE_DEPS:
        if name in pkg.get("dependencies", {}):
            deps[name] = str(pkg["dependencies"][name])
    for name in feature_on:
        deps.setdefault(name, "file:" + str(home.plugins_dir(ctx) / name))
    for name in list(deps):
        if (
            str(name) not in BASE_PROFILE_DEPS
            and str(name) not in extras
            and str(name) not in FEATURE_PROFILE_DEPS
        ):
            deps.pop(name, None)
    plugin_flags = (
        feature_flags.get("plugins") if isinstance(feature_flags.get("plugins"), dict) else {}
    )
    extra_on = {
        name
        for name in extras
        if bool(plugin_flags.get(name, name in SYSTEM_DEFAULT_PROFILE_PLUGINS))
    }
    bundles = set(BASE_PROFILE_BUNDLES) | extra_on | feature_on
    dsh = pkg.get("dsh") if isinstance(pkg.get("dsh"), dict) else {}
    dsh = dict(dsh)
    prof_cfg = dsh.get("profile") if isinstance(dsh.get("profile"), dict) else {}
    prof_cfg = dict(prof_cfg)
    before = (json.dumps(pkg, ensure_ascii=False, sort_keys=True), sorted(bundles))
    prof_cfg["bundles"] = sorted(bundles)
    dsh["profile"] = prof_cfg
    pkg["dsh"] = dsh
    pkg["dependencies"] = deps
    after = (json.dumps(pkg, ensure_ascii=False, sort_keys=True), sorted(bundles))
    if before == after:
        try:
            ctx.module.load_module("h2agent/admin/feature_plugins").sync_profile(ctx, user, role)
        except Exception:  # noqa: BLE001 - feature plugins best effort
            pass
        return
    (target / "package.json").write_text(
        json.dumps(pkg, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8"
    )
    missing = any(
        not (target / "node_modules" / name / "package.json").is_file() for name in extras
    )
    if missing and (sys_prof / "node_modules").is_dir():
        try:
            home._clone_node_modules(sys_prof / "node_modules", target / "node_modules")
            home._refresh_profile_guard(ctx, target)
        except Exception:  # noqa: BLE001 - next sync retries
            pass
    try:
        ctx.module.load_module("h2agent/admin/feature_plugins").sync_profile(ctx, user, role)
    except Exception:  # noqa: BLE001 - feature plugins best effort
        pass
