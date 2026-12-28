"""
# h2agent 会话服务组合 / h2agent session service composition

SessionService 组合 Projections/History/Approvals/Cleanup/Uploads 各 mixin，并保留 Home/Llm/Bridge/
WorkspaceService 延迟访问与 _row/public 辅助；不新增状态。
SessionService composes the Projections/History/Approvals/Cleanup/Uploads mixins and keeps the
Home/Llm/Bridge/WorkspaceService accessors plus _row/public helpers; no new state.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from .approvals import ApprovalsMixin
from .cleanup import CleanupMixin
from .common import _pkg
from .history import HistoryMixin
from .projections import ProjectionsMixin
from .uploads import UploadsMixin


class SessionService(
    ProjectionsMixin,
    HistoryMixin,
    ApprovalsMixin,
    CleanupMixin,
    UploadsMixin,
):
    """# 会话/审批/上传/清理服务（单例）。Session/approval/upload/cleanup service."""

    def _home(self, ctx: Any) -> Any:
        """# 取 Home 单例。Load Home singleton."""
        return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)

    def _llm(self, ctx: Any) -> Any:
        """# 取 LlmService 单例。Load LlmService singleton."""
        return ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)

    def _bridge(self, ctx: Any) -> Any:
        """# 取 Bridge 单例。Load Bridge singleton."""
        return ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)

    def _workspaces(self, ctx: Any) -> Any:
        """# 取 WorkspaceService 单例。Load WorkspaceService singleton."""
        return ctx.module.load(
            "h2agent/admin/workspaces", class_name="WorkspaceService", singleton=True
        )

    # ---------- helpers ----------
    def _row(self, ctx: Any, user: str, session_id: str) -> dict[str, Any]:
        """# 取本人会话（不存在抛 LookupError）。Get an owned session or raise LookupError."""
        row = (
            _pkg()._store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
        )
        if row is None or row["owner"] != user:
            raise LookupError("session not found")
        return row

    def public(self, row: dict[str, Any]) -> dict[str, Any]:
        """# 会话公开字段。Public session fields."""
        return {
            "id": row["id"],
            "owner": row["owner"],
            "workspace_id": row["workspace_id"],
            "workspace_path": row["workspace_path"],
            "preset": row["preset"],
            "permission": row["permission"],
            "provider": row["provider"],
            "model": row["model"],
            "reasoning": row["reasoning"],
            "team": bool(row["team"]),
            "title": row["title"] or "新会话",
            "status": row["status"],
            "archived": bool(row["archived"]),
            "core_grant": bool(row["core_grant"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "last_event_at": row["last_event_at"],
        }
