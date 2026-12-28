"""
# h2agent Bridge 工作区快照 / h2agent Bridge workspace snapshot

WorkspaceMixin._finalize_workspace 在每轮结束时对会话工作区执行安全的 git 自动快照并写
workspace.snapshot / workspace.snapshot_error 事件（.tmp 保留到会话结束；system 仓库根会话不快照）。
WorkspaceMixin._finalize_workspace takes a safe git auto-snapshot of the session workspace at the
end of each turn and writes workspace.snapshot / workspace.snapshot_error events (.tmp is kept until
the session ends; system repo-root sessions are not snapshotted).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .helpers import _store


class WorkspaceMixin:
    """# 工作区快照 mixin。Workspace snapshot mixin."""

    def _finalize_workspace(self, ctx: Any, user: str, session_id: str) -> None:
        """# 轮末：工作区自动 git 快照（.tmp 保留到会话结束）。Auto snapshot workspace; keep .tmp."""
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        row = _store(ctx).query_one(
            ctx, "SELECT workspace_path FROM sessions WHERE id = ?", (session_id,)
        )
        if not row:
            return
        ws = Path(str(row["workspace_path"]))
        own = home.workspace_root(ctx, user).resolve()
        try:
            resolved = ws.resolve()
        except OSError:
            return
        if resolved != own and own not in resolved.parents:
            # system 的仓库根会话不自动快照，避免把整个仓库提交进工作区 git。
            return
        ws_env = ctx.module.load_module("h2agent/admin/workspace_env")
        ws_env.ensure_layout(
            resolved,
            settings=home.user_settings(ctx, user),
            bootstrap_dir=home.bootstrap_dir(ctx),
        )
        snap = ws_env.snapshot(
            resolved,
            session_id=session_id,
            settings=home.user_settings(ctx, user),
            bootstrap_dir=home.bootstrap_dir(ctx),
        )
        # .tmp 不再每轮清理：同一会话多轮之间保留；停止/删除会话时由 cleanup_tmp_workspace 移入回收站。
        if snap.get("commit"):
            _store(ctx).append_event(
                ctx,
                session_id,
                "workspace.snapshot",
                {
                    "commit": snap.get("commit"),
                    "files": len(snap.get("files") or []),
                },
            )
        elif not snap.get("ok"):
            _store(ctx).append_event(
                ctx,
                session_id,
                "workspace.snapshot_error",
                {"error": str(snap.get("reason") or "")[:300]},
            )
