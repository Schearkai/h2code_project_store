"""
# h2agent 文件管理公共上下文 / h2agent file manager shared context

Home/Workspace 服务解析、工作区可见性校验、操作后自动 git 快照与 UTC 时间戳等公共辅助；
各子模块复用同一套解析与快照语义，避免重复实现。

Shared helpers for Home/Workspace resolution, workspace visibility checks, post-operation
git snapshots and UTC timestamps; every submodule reuses the same resolution and snapshot
semantics.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _home(ctx: Any) -> Any:
    """# Home 单例。Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _utc_iso() -> str:
    """# 当前 UTC ISO 时间。Current UTC ISO timestamp."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _workspace(
    ctx: Any, user: str, role: str, workspace_id: Any
) -> tuple[Any, Path, dict[str, Any]]:
    """# 按 id 解析当前用户可见的工作区（含权限校验）。Resolve a visible workspace."""
    home = _home(ctx)
    service = ctx.module.load(
        "h2agent/admin/workspaces", class_name="WorkspaceService", singleton=True
    )
    service.ensure_default(ctx, user, role)
    row = service.resolve(ctx, user, role, str(workspace_id or "").strip() or None)
    root = Path(str(row["path"]))
    if not root.is_dir():
        raise ValueError("工作区目录不存在")
    return home, root.resolve(), row


def _snapshot(ctx: Any, user: str, root: Path, message: str) -> str:
    """# 工作区文件操作后自动 git 快照（仅自有 workspace，系统仓库根跳过）。Auto snapshot."""
    home = _home(ctx)
    own = home.workspace_root(ctx, user).resolve()
    if not (root == own or own in root.parents):
        return ""
    if not (own / ".git").is_dir():
        return ""
    ws_env = ctx.module.load_module("h2agent/admin/workspace_env")
    result = ws_env.snapshot(
        own,
        message=message,
        settings=home.user_settings(ctx, user),
        bootstrap_dir=home.bootstrap_dir(ctx),
    )
    return str(result.get("commit") or "")
