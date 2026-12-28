"""
# h2agent .h2 初始化与每用户工作区准备 / h2agent .h2 init and workspace setup

WorkspacesMixin：幂等重建 .h2 目录/DB/共享技能/守卫与功能插件副本/rm shim、陈旧运行恢复，以及每用户目录、
默认设置、共享/自定义/技能学习技能同步；ensure_user 同时调用 skills_learn.sync_user_skills。
WorkspacesMixin: idempotent .h2 layout/DB/shared skills/guard+feature plugin copies/rm shim,
stale-run recovery, and per-user dirs/settings/shared+custom+learned skill sync; ensure_user also
calls skills_learn.sync_user_skills.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import secrets
import shutil
import stat
import threading
import time
from pathlib import Path
from typing import Any

from .common import _pkg

_ENSURE_LOCKS: dict[str, threading.RLock] = {}
_ENSURE_LOCKS_GUARD = threading.Lock()
_TREE_LOCKS: dict[str, threading.RLock] = {}
_TREE_LOCKS_GUARD = threading.Lock()


def _ensure_lock(user: str) -> threading.RLock:
    """# 每用户 ensure_user 串行锁（并发请求/运行/抽取不再互相删建 skills）。Per-user ensure lock."""
    with _ENSURE_LOCKS_GUARD:
        lock = _ENSURE_LOCKS.get(user)
        if lock is None:
            lock = threading.RLock()
            _ENSURE_LOCKS[user] = lock
        return lock


def _tree_lock(target: Path) -> threading.RLock:
    """# 目标目录替换锁（同进程并发/直接调用也安全）。Per-target tree swap lock."""
    key = str(target)
    with _TREE_LOCKS_GUARD:
        lock = _TREE_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _TREE_LOCKS[key] = lock
        return lock


def _replace_tree(src: Path, target: Path) -> None:
    """# 原子替换技能目录副本：临时目录 + 交换 + 重试，避免并发 FileExists/半成品。Atomic tree sync."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with _tree_lock(target):
        last_exc: OSError | None = None
        for attempt in range(5):
            token = secrets.token_hex(4)
            temp = target.parent / ("." + target.name + ".new-" + token)
            old = target.parent / ("." + target.name + ".old-" + token)
            try:
                shutil.copytree(src, temp)
                if target.exists():
                    os.replace(target, old)
                os.replace(temp, target)
                last_exc = None
                break
            except OSError as exc:
                last_exc = exc
                time.sleep(0.02 * (attempt + 1))
            finally:
                if temp.exists():
                    shutil.rmtree(temp, ignore_errors=True)
                if old.exists():
                    shutil.rmtree(old, ignore_errors=True)
        if last_exc is not None:
            raise last_exc


class WorkspacesMixin:
    """# .h2 初始化与每用户工作区准备。h2 init and per-user workspace setup."""

    # ---------- init ----------
    def bootstrap_dir(self, ctx: Any) -> Path:
        """# 仓库内初始化模板/共享清单目录。Repo bootstrap assets directory."""
        return self.project_dir(ctx) / "bootstrap"

    def _workspace_env(self, ctx: Any) -> Any:
        """# 载入工作区环境模块（失败返回 None）。Load workspace_env module."""
        try:
            return ctx.module.load_module("h2agent/admin/workspace_env")
        except Exception:  # noqa: BLE001 - optional during bootstrap/unit tests
            return None

    def ensure(self, ctx: Any) -> dict[str, Any]:
        """# 幂等初始化 .h2（目录/DB/技能/插件/rm shim/运行态恢复）。Initialize .h2."""
        h2 = self.h2(ctx)
        for sub in (
            "workspace",
            "sessions",
            "users",
            "uploads",
            "trash",
            "skills",
            "automations",
            "plugins",
            "bin",
            "logs",
            "cache",
        ):
            (h2 / sub).mkdir(parents=True, exist_ok=True)
        _pkg()._store(ctx).init(ctx)
        self._sync_skills(ctx)
        self._sync_guard_plugin(ctx)
        self._sync_rm_shim(ctx)
        marker = {"layout": 1, "sdk": _pkg().SDK_VERSION, "profile_version": _pkg().PROFILE_VERSION}
        _pkg()._write_json(h2 / ".version", marker)
        self._recover_stale(ctx)
        try:
            self._ensure_user_workspaces(ctx)
        except Exception:  # noqa: BLE001 - rebuild is best-effort; first login retries
            pass
        try:
            cache_mod = ctx.module.load_module("h2agent/admin/home/cache")
            for user_dir in sorted((h2 / "users").iterdir()):
                if user_dir.is_dir() and (user_dir / "home").is_dir():
                    cache_mod.ensure_user_caches(ctx, user_dir / "home", h2 / "cache")
        except Exception:  # noqa: BLE001 - migrate existing user caches best effort
            pass
        return {"root": str(h2), "layout": 1, "sdk": _pkg().SDK_VERSION}

    def _ensure_user_workspaces(self, ctx: Any) -> None:
        """# .h2 重建：为系统账号补齐工作区布局/注册/资产。Rebuild per-user workspaces after .h2 deletion."""
        try:
            auth = ctx.module.load_module("sys/admin/auth")
            users = auth.list_users(ctx)
        except Exception:  # noqa: BLE001 - auth unavailable during early bootstrap
            return
        try:
            workspaces_mod = ctx.module.load_module("h2agent/admin/workspaces")
            service = workspaces_mod.WorkspaceService()
        except Exception:  # noqa: BLE001 - workspaces module missing
            return
        for item in users if isinstance(users, list) else []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("username") or item.get("user") or "").strip()
            role = str(item.get("role") or "").strip()
            if not name or role not in {"system", "admin", "developer", "user"}:
                continue
            try:
                self.ensure_user(ctx, name, role)
                if role == "system":
                    service.ensure_default(ctx, name, role)
                    own = self.workspace_root(ctx, name)
                    existing = service.list(ctx, name, role)
                    if all(Path(row["path"]).resolve() != own.resolve() for row in existing):
                        service.add(ctx, name, role, path=str(own), name="workspace", scope="user")
                else:
                    service.ensure_default(ctx, name, role)
            except Exception:  # noqa: BLE001 - continue other users
                continue

    def _sync_skills(self, ctx: Any) -> None:
        """# 同步仓库共享 skills 到 .h2/skills。Sync shared skills."""
        src = self.repo_skills(ctx)
        dst = self.shared_skills(ctx)
        if not src.is_dir():
            return
        for item in src.iterdir():
            target = dst / item.name
            if item.is_dir():
                if target.exists():
                    shutil.rmtree(target, ignore_errors=True)
                shutil.copytree(item, target)
            else:
                shutil.copy2(item, target)

    def _sync_guard_plugin(self, ctx: Any) -> None:
        """# 从仓库 zip 插件包解压/升级 .h2/plugins（无源码目录；.h2 删除后重建，保留修改）。Seed bundled zips."""
        try:
            packages = ctx.module.load_module("h2agent/admin/plugin_packages")
            self._bundled_plugin_state = packages.ensure_bundled(
                self.project_dir(ctx), self.h2(ctx)
            )
        except Exception as exc:  # noqa: BLE001 - startup stays alive; /plugins shows errors
            self._bundled_plugin_state = {"errors": [{"id": "*", "error": str(exc)[:300]}]}
        self.last_bundled_plugin_state = getattr(self, "_bundled_plugin_state", {})

    def _sync_rm_shim(self, ctx: Any) -> None:
        """# 安装 rm 回收站脚本与包装。Install the rm recycle script and wrappers."""
        src = self.repo_rm_script(ctx)
        if not src.is_file():
            return
        bin_dir = self.bin_dir(ctx)
        dst = bin_dir / "h2agent_rm.py"
        shutil.copy2(src, dst)
        posix = bin_dir / "rm"
        posix.write_text(
            '#!/bin/sh\nexec "$H2AGENT_PYTHON" "$H2AGENT_RM_PY" "$@"\n', encoding="utf-8"
        )
        try:
            os.chmod(posix, os.stat(posix).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError:
            pass
        (bin_dir / "rm.cmd").write_text(
            '@echo off\r\n"%H2AGENT_PYTHON%" "%H2AGENT_RM_PY%" %*\r\n', encoding="utf-8"
        )

    def _recover_stale(self, ctx: Any) -> None:
        """# 启动恢复：到期审批/提问失效；running 会话留给 bridge 自动续跑。Recover stale state."""
        # running 会话不再直接标 error：bridge.recover 会读取 auto_resumes 或为 running 会话
        # 创建自动续跑记录（重启恢复）；若 bridge 恢复失败，管理员仍可手动停止/清理。
        try:
            rows = (
                _pkg()
                ._store(ctx)
                .query(ctx, "SELECT id FROM sessions WHERE status = 'running'", ())
            )
            _ = rows  # 保留查询便于诊断/后续扩展；不修改状态
            _pkg()._store(ctx).execute(
                ctx,
                "UPDATE approvals SET status = 'expired', required_scope = scope WHERE status = "
                "'pending'",
                (),
            )
        except Exception:  # noqa: BLE001 - recovery is best-effort
            pass
        try:
            _pkg()._store(ctx).execute(
                ctx, "UPDATE questions SET status = 'expired' WHERE status = 'pending'", ()
            )
        except Exception:  # noqa: BLE001 - recovery is best-effort
            pass
        live = self._live_users(ctx)
        if live is not None:
            _pkg()._store(ctx).execute(
                ctx,
                "UPDATE approvals SET status = 'expired' WHERE status = 'pending'",
                (),
            )

    def _live_users(self, ctx: Any) -> int | None:
        """# 辅助：返回用户数（用于恢复流程占位）。Helper returning the user count."""
        try:
            rows = _pkg()._store(ctx).query(ctx, "SELECT COUNT(*) AS n FROM sessions", ())
            return int(rows[0]["n"]) if rows else 0
        except Exception:  # noqa: BLE001 - best-effort
            return None

    def ensure_user(self, ctx: Any, user: str, role: str) -> dict[str, Any]:
        """# 幂等准备每用户目录/偏好/工作区/守卫配置（同用户串行，避免并发删建技能）。Ensure user."""
        with _ensure_lock(str(user)):
            return self._ensure_user_impl(ctx, user, role)

    def _ensure_user_impl(self, ctx: Any, user: str, role: str) -> dict[str, Any]:
        """# ensure_user 实现体（调用方须持 _ensure_lock(user)）。Ensure user body."""
        home = self.user_home(ctx, user)
        for sub in ("profiles", "storages", "skills", "attachments", "h2agent"):
            (home / sub).mkdir(parents=True, exist_ok=True)
        try:
            self.user_os_home(ctx, user)
        except Exception:  # noqa: BLE001 - cache sharing is best effort
            pass
        self.session_root(ctx, user).mkdir(parents=True, exist_ok=True)
        self.upload_root(ctx, user).mkdir(parents=True, exist_ok=True)
        self.trash_root(ctx, user).mkdir(parents=True, exist_ok=True)
        own_ws = self.workspace_root(ctx, user)
        own_ws.mkdir(parents=True, exist_ok=True)
        settings = self.user_settings(ctx, user)
        ws_env = self._workspace_env(ctx)
        assets: dict[str, Any] = {}
        if ws_env is not None:
            try:
                layout = ws_env.ensure_layout(
                    own_ws, settings=settings, bootstrap_dir=self.bootstrap_dir(ctx)
                )
                assets = layout.get("assets") or {}
            except Exception:  # noqa: BLE001 - layout failure must not block login
                assets = {}
        disabled = set(assets.get("skills_disabled") or settings.get("skills_disabled") or [])
        if role != "system":
            disabled.update({"h2code-dev"})
        skills = self.shared_skills(ctx)
        try:
            installed_plugins = self.plugins_dir(ctx)
        except Exception:  # noqa: BLE001 - test/stand-in home
            installed_plugins = self.project_dir(ctx) / ".h2" / "plugins"
        if skills.is_dir():
            for item in skills.iterdir():
                target = home / "skills" / item.name
                if item.name in disabled:
                    if target.is_dir():
                        shutil.rmtree(target, ignore_errors=True)
                    elif target.exists():
                        target.unlink()
                    continue
                # browser-control / h2code-dev 已迁入插件包，由 sync_plugin_skills 管理；
                # 仅在插件包尚未解压时保留共享技能兜底（兼容旧环境与测试）。
                if (
                    item.name in {"browser-control", "h2code-dev"}
                    and (installed_plugins / item.name / "package.json").is_file()
                ):
                    continue
                if item.is_dir():
                    _replace_tree(item, target)
                else:
                    shutil.copy2(item, target)
        # 插件包声明的 skill：暂存到 home/skills（带 marker；自定义 skill 仍优先覆盖）。
        try:
            plugins_mod = ctx.module.load_module("h2agent/admin/plugins")
            plugins_mod.sync_plugin_skills(ctx, user, role)
        except Exception:  # noqa: BLE001 - plugin skill sync is best-effort
            pass
        # 用户自定义 skill：workspace/.h2agent/skills/<name>/SKILL.md（覆盖同名共享 skill）。
        custom_root = own_ws / ".h2agent" / "skills"
        if custom_root.is_dir():
            for item in sorted(custom_root.iterdir()):
                if not item.is_dir() or not (item / "SKILL.md").is_file():
                    continue
                name = item.name
                if not name or name.startswith(".") or "/" in name or chr(92) in name:
                    continue
                if name in disabled or (role != "system" and name == "h2code-dev"):
                    continue
                target = home / "skills" / name
                _replace_tree(item, target)
        # AI 提炼技能：仅在技能学习插件启用时同步 active skills；停用/归档则移出。
        try:
            skills_learn = ctx.module.load_module("h2agent/admin/skills_learn")
            skills_learn.sync_user_skills(ctx, user)
        except Exception:  # noqa: BLE001 - feature best effort
            pass
        settings_path = self.user_settings_path(ctx, user)
        if not settings_path.is_file():
            _pkg()._write_json(settings_path, dict(_pkg().DEFAULT_USER_SETTINGS), 0o600)
        self.write_guard_config(ctx, user, role)
        return {
            "home": str(home),
            "workspace": str(own_ws),
            "settings": self.user_settings(ctx, user),
        }
