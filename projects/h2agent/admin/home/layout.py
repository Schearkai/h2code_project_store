"""
# h2agent 主目录布局、路径策略与用户设置 / h2agent home layout, path policy and settings

LayoutMixin：project/repo/.h2 及各用户目录路径、核心保护/禁止/可写根路径、用户偏好读写与运行时配置读取。
LayoutMixin: project/repo/.h2 and per-user paths, core/forbidden/allowed roots, user settings
read/write and normalized runtime config access.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import _pkg


class LayoutMixin:
    """# 路径布局、策略输入与用户设置。Path layout, policy inputs and user settings."""

    # ---------- path helpers ----------
    def project_dir(self, ctx: Any) -> Path:
        """# 项目目录（project/h2agent）。Project directory."""
        return Path(ctx.paths.project_dir).resolve()

    def repo_root(self, ctx: Any) -> Path:
        """# h2code 仓库根。h2code repository root."""
        return Path(ctx.paths.root).resolve()

    def h2(self, ctx: Any) -> Path:
        """# .h2 目录。The .h2 directory."""
        return self.project_dir(ctx) / ".h2"

    def user_home(self, ctx: Any, user: str) -> Path:
        """# 用户 DSH_HOME。Per-user DSH home."""
        return self.h2(ctx) / "users" / user

    def session_root(self, ctx: Any, user: str) -> Path:
        """# 用户 DSH 会话根。Per-user DSH session log root."""
        return self.h2(ctx) / "sessions" / user

    def workspace_root(self, ctx: Any, user: str) -> Path:
        """# 用户自有工作区根。Per-user workspace root."""
        return self.h2(ctx) / "workspace" / user

    def upload_root(self, ctx: Any, user: str) -> Path:
        """# 用户上传根。Per-user upload root."""
        return self.h2(ctx) / "uploads" / user

    def trash_root(self, ctx: Any, user: str) -> Path:
        """# 用户回收站根。Per-user trash root."""
        return self.h2(ctx) / "trash" / user

    def bin_dir(self, ctx: Any) -> Path:
        """# 共享 bin（rm shim）。Shared bin directory."""
        return self.h2(ctx) / "bin"

    def shared_skills(self, ctx: Any) -> Path:
        """# 共享 skills 源。Shared skills source."""
        return self.h2(ctx) / "skills"

    def plugins_dir(self, ctx: Any) -> Path:
        """# 预装本地插件副本目录。Local plugin copy directory."""
        return self.h2(ctx) / "plugins"

    def repo_guard_plugin(self, ctx: Any) -> Path:
        """# 仓库内守卫插件源。Guard plugin source in the repo."""
        return self.project_dir(ctx) / "dsh" / "plugins" / "h2agent-guard"

    def repo_rm_script(self, ctx: Any) -> Path:
        """# 仓库内 rm 回收站脚本。rm recycle script source in the repo."""
        return self.project_dir(ctx) / "dsh" / "bin" / "h2agent_rm.py"

    def repo_skills(self, ctx: Any) -> Path:
        """# 仓库内共享 skill 源。Shared skill source in the repo."""
        return self.project_dir(ctx) / "dsh" / "skills"

    def user_settings_path(self, ctx: Any, user: str) -> Path:
        """# 用户偏好文件。Per-user preferences file."""
        return self.user_home(ctx, user) / "h2agent" / "settings.json"

    def guard_config_path(self, ctx: Any, user: str) -> Path:
        """# 守卫配置 JSON 路径（通过 env 传给插件）。Guard config path (passed via env)."""
        return self.user_home(ctx, user) / "h2agent" / "guard.json"

    def profile_marker_path(self, ctx: Any, user: str) -> Path:
        """# DSH profile 初始化标记。Profile initialization marker."""
        return self.user_home(ctx, user) / "h2agent" / "profile.json"

    # ---------- policy inputs ----------
    def core_paths(self, ctx: Any) -> list[Path]:
        """# 核心保护路径（绝对路径）。Protected core paths (absolute)."""
        repo = self.repo_root(ctx)
        names = [
            "h2code",
            "init.py",
            "tests",
            "docs",
            "LICENSE",
            "NOTICE",
            "pyproject.toml",
            "README.md",
            ".gitignore",
            "project/sys",
            "project/example",
            "project/h2agent",
            ".git",
        ]
        return [repo / name for name in names]

    def admin_forbidden(self, ctx: Any) -> list[Path]:
        """# admin 硬禁止目录。Admin hard-forbidden paths."""
        repo = self.repo_root(ctx)
        return [repo / "project" / name for name in ("sys", "example", "h2agent")]

    def allowed_roots(self, ctx: Any, user: str, role: str) -> list[Path]:
        """# 角色可写根目录。Role write roots."""
        repo = self.repo_root(ctx)
        if role == "system":
            return [Path("/")]
        own = self.workspace_root(ctx, user)
        if role == "admin":
            return [own, repo / "project"]
        return [own]

    # ---------- settings ----------
    def user_settings(self, ctx: Any, user: str) -> dict[str, Any]:
        """# 读用户偏好（补默认值；运行时配置按白名单规范化）。Read preferences with defaults."""
        path = self.user_settings_path(ctx, user)
        data = _pkg()._read_json(path, {})
        merged = dict(_pkg().DEFAULT_USER_SETTINGS)
        if isinstance(data, dict):
            merged.update({k: v for k, v in data.items() if k in _pkg().DEFAULT_USER_SETTINGS})
        merged["runtime_config"] = _pkg().normalize_runtime_config(merged.get("runtime_config"))
        return merged

    def save_user_settings(self, ctx: Any, user: str, updates: dict[str, Any]) -> dict[str, Any]:
        """# 合并保存用户偏好（运行时配置先校验，非法时不写入）。Merge-save preferences."""
        current = self.user_settings(ctx, user)
        pending: dict[str, Any] = {}
        for key, value in updates.items():
            if key not in _pkg().DEFAULT_USER_SETTINGS:
                continue
            if key == "runtime_config":
                runtime = dict(current["runtime_config"])
                runtime.update(_pkg().validate_runtime_config(value))
                pending[key] = runtime
            else:
                pending[key] = value
        current.update(pending)
        _pkg()._write_json(self.user_settings_path(ctx, user), current, 0o600)
        return current

    def runtime_config(self, ctx: Any, user: str) -> dict[str, int]:
        """# 读取用户运行时配置（已按默认值/范围白名单规范化）。Read normalized runtime config."""
        return dict(self.user_settings(ctx, user)["runtime_config"])
