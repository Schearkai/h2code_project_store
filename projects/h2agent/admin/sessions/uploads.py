"""
# h2agent 会话上传 / h2agent session uploads

UploadsMixin：保存 base64 JSON 上传（8MB 上限、文件名清洗、落盘上传目录并写 uploads 索引）。
UploadsMixin: persist base64-JSON uploads (8MB cap, sanitized filename, upload folder + DB index).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import base64
from typing import Any

from .common import _pkg


class UploadsMixin:
    """# 会话上传。Session uploads."""

    # ---------- uploads ----------
    def upload(self, ctx: Any, user: str, payload: dict[str, Any]) -> dict[str, Any]:
        """# 保存上传文件（base64 JSON；限 8MB/个）。Save an uploaded file."""
        if not isinstance(payload, dict):
            raise ValueError("invalid payload")
        session_id = str(payload.get("session_id") or "")
        if session_id:
            self._row(ctx, user, session_id)
        filename = _pkg()._safe_filename(str(payload.get("filename") or "file"))
        mime = str(payload.get("mime") or "application/octet-stream")[:100]
        try:
            raw = base64.b64decode(str(payload.get("data") or ""), validate=True)
        except Exception as exc:  # noqa: BLE001 - input validation
            raise ValueError("文件内容不是有效的 base64") from exc
        if not raw:
            raise ValueError("文件为空")
        if len(raw) > _pkg().MAX_UPLOAD_BYTES:
            raise ValueError("文件超过 8MB 上限")
        uid = _pkg()._sid("up")
        folder = self._home(ctx).upload_root(ctx, user) / (session_id or "unassigned")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{uid}_{filename}"
        path.write_bytes(raw)
        _pkg()._store(ctx).execute(
            ctx,
            "INSERT INTO uploads(id, owner, session_id, filename, mime, size, path, created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (uid, user, session_id, filename, mime, len(raw), str(path), _pkg()._store(ctx).now()),
        )
        return {
            "ok": True,
            "upload": {
                "id": uid,
                "filename": filename,
                "mime": mime,
                "size": len(raw),
                "session_id": session_id,
                "is_image": mime.startswith("image/"),
            },
        }
