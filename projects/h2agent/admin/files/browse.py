"""
# h2agent 文件浏览与读取 / h2agent file browsing and reading

页面初始化数据（工作区列表与回收站计数）、目录列表（内部项/符号链接过滤、面包屑、500 项截断）
与文件读取（文本内容、图片 30 分钟临时链接、音视频/二进制仅下载提示）。

Page init payload (workspace list and trash counts), directory listing (hidden/symlink
filtering, breadcrumbs, 500-entry truncation) and file reading (text content, 30-minute
temp URL for images, download-only hints for media/binary).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from .common import _home, _workspace
from .constants import MAX_LIST_ENTRIES, MAX_TEXT_BYTES, MAX_UPLOAD_BYTES, TEMP_TTL_SECONDS
from .paths import (
    _classify,
    _entry_public,
    _hidden_rel,
    _language,
    _mime,
    _resolve_entry,
    _safe_rel,
)
from .temp_files import _publish_copy
from .trash import trash_list


def init_payload(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# 页面初始化数据：工作区列表（非 system 无绝对路径）+ 回收站数量。Init payload."""
    home = _home(ctx)
    service = ctx.module.load(
        "h2agent/admin/workspaces", class_name="WorkspaceService", singleton=True
    )
    service.ensure_default(ctx, user, role)
    rows = service.list(ctx, user, role)
    default = service.default(ctx, user, role)
    workspaces = [
        {
            "id": row["id"],
            "name": row.get("name") or "",
            "display_path": row.get("display_path") or "/",
            "default": bool(row.get("default")),
        }
        for row in rows
    ]
    trash = trash_list(ctx, user, role)
    return {
        "workspaces": workspaces,
        "default_id": default.get("id") or (workspaces[0]["id"] if workspaces else ""),
        "trash_total": trash.get("total", 0),
        "rm_to_trash": home.user_settings(ctx, user).get("rm_to_trash", True) is not False,
        "max_text_bytes": MAX_TEXT_BYTES,
        "max_upload_bytes": MAX_UPLOAD_BYTES,
        "temp_ttl_seconds": TEMP_TTL_SECONDS,
    }


def list_dir(
    ctx: Any, user: str, role: str, workspace_id: Any = "", rel: Any = ""
) -> dict[str, Any]:
    """# 列出工作区目录。List workspace directory."""
    home, root, row = _workspace(ctx, user, role, workspace_id)
    repo_root = home.repo_root(ctx)
    clean = _safe_rel(rel)
    if _hidden_rel(clean, root, repo_root if role == "system" else None):
        raise ValueError("禁止访问内部文件或目录")
    target = _resolve_entry(root, clean, repo_root if role == "system" else None, allow_root=True)
    if not target.is_dir():
        raise ValueError("不是目录")
    entries: list[dict[str, Any]] = []
    truncated = False
    for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        child_rel = (clean + "/" + child.name) if clean else child.name
        if _hidden_rel(child_rel, root, repo_root if role == "system" else None):
            continue
        if child.is_symlink():
            continue
        entry = _entry_public(root, child_rel, child, repo_root)
        if entry:
            entries.append(entry)
        if len(entries) >= MAX_LIST_ENTRIES:
            truncated = True
            break
    display = str(row.get("display_path") or "")
    crumbs = [{"name": display or "工作区", "path": ""}]
    acc = ""
    for part in clean.split("/") if clean else []:
        acc = (acc + "/" + part) if acc else part
        crumbs.append({"name": part, "path": acc})
    return {
        "workspace": {
            "id": row["id"],
            "name": row.get("name") or "",
            "display_path": display,
            "default": bool(row.get("default")),
        },
        "path": clean,
        "parent": clean.rsplit("/", 1)[0] if "/" in clean else ("" if clean else None),
        "breadcrumb": crumbs,
        "entries": entries,
        "truncated": truncated,
    }


def read_file(ctx: Any, user: str, role: str, workspace_id: Any, rel: Any) -> dict[str, Any]:
    """# 读取文件：文本返回内容；图片发布 30 分钟临时 URL；视频/二进制仅提示下载。Read a file."""
    home, root, _row = _workspace(ctx, user, role, workspace_id)
    repo_root = home.repo_root(ctx) if role == "system" else None
    path = _resolve_entry(root, rel, repo_root)
    if not path.is_file():
        raise ValueError("文件不存在或不是普通文件")
    size = path.stat().st_size
    mtime = int(path.stat().st_mtime)
    kind = _classify(path)
    base = {
        "name": path.name,
        "path": _safe_rel(rel),
        "size": size,
        "mtime": mtime,
        "mime": _mime(path.name),
    }
    if kind == "image":
        published = _publish_copy(ctx, user, path, path.name)
        return {**base, "kind": "image", **published}
    if kind in {"video", "audio"}:
        return {**base, "kind": kind, "download_only": True, "reason": "视频/音频文件请下载后查看"}
    if kind == "text" and size <= MAX_TEXT_BYTES:
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError("文件无法按 UTF-8 文本读取") from exc
        return {
            **base,
            "kind": "text",
            "editable": True,
            "content": content,
            "language": _language(str(rel)),
        }
    reason = (
        "文本文件超过 " + str(MAX_TEXT_BYTES // 1024) + " KB 上限，请下载后查看"
        if kind == "text"
        else "二进制文件不支持在线预览，请下载"
    )
    return {**base, "kind": "binary", "download_only": True, "reason": reason}
