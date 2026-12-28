"""
# h2agent 运行环境与守卫配置 / h2agent runtime env and guard config

RuntimeMixin：每用户 DSH HOME、运行环境变量（PATH/H2AGENT_*/git 隔离配置）及守卫配置 JSON 写入。
RuntimeMixin: per-user DSH HOME, runtime environment (PATH/H2AGENT_*/git isolation) and guard
config JSON writing.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from .common import _pkg


class RuntimeMixin:
    """# 运行环境与守卫配置。Runtime environment and guard config."""

    # ---------- guard config ----------
    def write_guard_config(self, ctx: Any, user: str, role: str) -> dict[str, Any]:
        """# 写守卫配置 JSON（供插件每次读取）。Write the guard config consumed by the plugin."""
        settings = self.user_settings(ctx, user)
        guard_mod = None
        try:
            guard_mod = ctx.module.load_module("h2agent/admin/guard")
        except Exception:  # noqa: BLE001 - guard module may be absent during bootstrap
            guard_mod = None
        config: dict[str, Any] | None = None
        if guard_mod is not None and hasattr(guard_mod, "build_guard_config"):
            try:
                config = guard_mod.build_guard_config(
                    ctx,
                    user,
                    role,
                    home_dir=str(self.h2(ctx)),
                    repo_root=str(self.repo_root(ctx)),
                    h2agent_dir=str(self.project_dir(ctx)),
                    workspace_root=str(self.workspace_root(ctx, user)),
                    trash_dir=str(self.trash_root(ctx, user)),
                    settings_path=str(self.user_settings_path(ctx, user)),
                    user_settings=settings,
                    rm_to_trash=bool(settings.get("rm_to_trash", True)),
                )
            except Exception:  # noqa: BLE001 - fall back to the built-in schema
                config = None
        if not isinstance(config, dict):
            repo = self.repo_root(ctx)
            config = {
                "version": 1,
                "role": role,
                "user": user,
                "repoRoot": str(repo),
                "h2agentDir": str(self.project_dir(ctx)),
                "homeDir": str(self.h2(ctx)),
                "corePaths": [str(p) for p in self.core_paths(ctx)],
                "allowedRoots": [str(p) for p in self.allowed_roots(ctx, user, role)],
                "forbiddenRoots": [str(p) for p in self.admin_forbidden(ctx)],
                "workspaceRoot": str(self.workspace_root(ctx, user)),
                "gitWriteRoles": ["system"],
                "rmToTrash": bool(settings.get("rm_to_trash", True)),
                "settingsPath": str(self.user_settings_path(ctx, user)),
                "trashDir": str(self.trash_root(ctx, user)),
            }
        disabled_tools = list(settings.get("tools_disabled") or [])
        ws_env = self._workspace_env(ctx)
        if ws_env is not None:
            try:
                assets = ws_env.read_assets(self.workspace_root(ctx, user))
                if assets.get("tools_disabled"):
                    disabled_tools = list(assets["tools_disabled"])
            except Exception:  # noqa: BLE001 - fall back to legacy settings
                pass
        config["disabledTools"] = [str(item) for item in disabled_tools]
        path = self.guard_config_path(ctx, user)
        if guard_mod is not None and hasattr(guard_mod, "write_guard_config"):
            try:
                guard_mod.write_guard_config(path, config)
                return config
            except Exception:  # noqa: BLE001 - fall back to plain JSON write
                pass
        _pkg()._write_json(path, config, 0o600)
        return config

    # ---------- runtime env ----------
    def user_os_home(self, ctx: Any, user: str) -> Path:
        """# 每用户可写 HOME（DSH 运行时缓存与插件安装，落在 .h2 内）。Per-user DSH HOME inside .h2."""
        home = self.user_home(ctx, user) / "home"
        (home / ".cache").mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            (home / "AppData" / "Local").mkdir(parents=True, exist_ok=True)
            (home / "AppData" / "Roaming").mkdir(parents=True, exist_ok=True)
        try:
            cache_mod = ctx.module.load_module("h2agent/admin/home/cache")
            cache_mod.ensure_user_caches(ctx, home, self.h2(ctx) / "cache")
        except Exception:  # noqa: BLE001 - cache sharing is best effort
            pass
        return home

    def runtime_env(self, ctx: Any, user: str) -> dict[str, str]:
        """# 构造 DSH 子进程环境（PATH/shim/守卫配置）。Build the DSH subprocess env."""
        bin_dir = self.bin_dir(ctx)
        env: dict[str, str] = {}
        os_home = self.user_os_home(ctx, user)
        _pkg()._set_home_env(env, os_home)
        existing_path = os.environ.get("PATH", "")
        env["PATH"] = str(bin_dir) + os.pathsep + existing_path if existing_path else str(bin_dir)
        env["H2AGENT_HOME"] = str(self.h2(ctx))
        env["H2AGENT_USER"] = user
        env["H2AGENT_PYTHON"] = sys.executable
        env["H2AGENT_RM_PY"] = str(bin_dir / "h2agent_rm.py")
        env["H2AGENT_SETTINGS"] = str(self.user_settings_path(ctx, user))
        env["H2AGENT_TRASH_DIR"] = str(self.trash_root(ctx, user))
        env["H2AGENT_GUARD_CONFIG"] = str(self.guard_config_path(ctx, user))
        env["H2AGENT_REPO_ROOT"] = str(self.repo_root(ctx))
        env["H2AGENT_PROJECT_DIR"] = str(self.project_dir(ctx))
        env["H2AGENT_WORKSPACE"] = str(self.workspace_root(ctx, user))
        env["H2AGENT_BOOTSTRAP"] = str(self.bootstrap_dir(ctx))
        # 工作区 git：隔离全局配置/禁用 hooks 与 gpg，便于非 system 安全使用本地 git。
        gitconfig = self.user_home(ctx, user) / "h2agent" / "gitconfig"
        if not gitconfig.is_file():
            gitconfig.parent.mkdir(parents=True, exist_ok=True)
            gitconfig.write_text(
                "[user]"
                + chr(10)
                + "    name = H2Agent"
                + chr(10)
                + "    email = h2agent@local"
                + chr(10)
                + "[core]"
                + chr(10)
                + "    hooksPath = "
                + os.devnull
                + chr(10)
                + "[commit]"
                + chr(10)
                + "    gpgsign = false"
                + chr(10),
                encoding="utf-8",
            )
        env["GIT_CONFIG_GLOBAL"] = str(gitconfig)
        env["GIT_CONFIG_NOSYSTEM"] = "1"
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GIT_AUTHOR_NAME"] = "H2Agent"
        env["GIT_AUTHOR_EMAIL"] = "h2agent@local"
        env["GIT_COMMITTER_NAME"] = "H2Agent"
        env["GIT_COMMITTER_EMAIL"] = "h2agent@local"
        return env
