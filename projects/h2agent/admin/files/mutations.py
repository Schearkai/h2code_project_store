"""
# h2agent 文件写入、新建、上传与删除 / h2agent file writes, creation, upload and deletion

文本文件原子保存、新建文本文件/目录、base64 上传（8MB 上限、不覆盖已有文件）以及删除条目
（默认移入回收站，rm_to_trash=false 时直接删除），写操作后自动 git 快照。

Atomic text save, text-file/directory creation, base64 upload (8MB limit, no overwrite) and
entry deletion (trash by default; direct removal when rm_to_trash=false), with auto git
snapshots after writes.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import base64
import os
import shutil
from typing import Any

from .common import _snapshot, _workspace
from .constants import MAX_TEXT_BYTES, MAX_UPLOAD_BYTES
from .paths import (
    _classify,
    _hidden_rel,
    _language,
    _resolve_entry,
    _safe_name,
    _safe_rel,
)
from .trash import _move_to_trash


def write_file(
    ctx: Any, user: str, role: str, workspace_id: Any, rel: Any, content: Any
) -> dict[str, Any]:
    """# 保存文本文件（原子写入；拒绝图片/视频/二进制/内部路径）。Save text file."""
    home, root, _row = _workspace(ctx, user, role, workspace_id)
    repo_root = home.repo_root(ctx) if role == "system" else None
    path = _resolve_entry(root, rel, repo_root)
    if not path.is_file():
        raise ValueError("文件不存在（新建请用「新建文件」）")
    if not isinstance(content, str):
        raise ValueError("content 必须是字符串")
    data = content.encode("utf-8")
    if len(data) > MAX_TEXT_BYTES:
        raise ValueError("文本超过 " + str(MAX_TEXT_BYTES // 1024) + " KB 上限")
    if _classify(path) != "text":
        raise ValueError("仅支持编辑文本文件")
    temp = path.with_name(path.name + ".h2a-tmp")
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()
    commit = _snapshot(ctx, user, root, "h2agent file edit: " + _safe_rel(rel))
    return {
        "path": _safe_rel(rel),
        "size": len(data),
        "mtime": int(path.stat().st_mtime),
        "language": _language(str(rel)),
        "saved": True,
        "commit": commit,
    }


def create_entry(
    ctx: Any,
    user: str,
    role: str,
    workspace_id: Any,
    rel_dir: Any,
    name: Any,
    kind: Any = "file",
    content: Any = "",
) -> dict[str, Any]:
    """# 新建文本文件或目录。Create text file or directory."""
    home, root, _row = _workspace(ctx, user, role, workspace_id)
    repo_root = home.repo_root(ctx) if role == "system" else None
    parent_rel = _safe_rel(rel_dir)
    parent = _resolve_entry(root, parent_rel, repo_root, allow_root=True)
    if not parent.is_dir():
        raise ValueError("父目录不存在")
    entry_name = _safe_name(name)
    target = parent / entry_name
    child_rel = (parent_rel + "/" + entry_name) if parent_rel else entry_name
    if _hidden_rel(child_rel, root, repo_root):
        raise ValueError("禁止创建内部保留名称")
    if target.exists() or target.is_symlink():
        raise ValueError("目标已存在")
    if kind == "dir":
        target.mkdir()
    elif kind == "file":
        if not isinstance(content, str):
            raise ValueError("content 必须是字符串")
        data = content.encode("utf-8")
        if len(data) > MAX_TEXT_BYTES:
            raise ValueError("文本超过 " + str(MAX_TEXT_BYTES // 1024) + " KB 上限")
        target.write_bytes(data)
    else:
        raise ValueError("kind 仅支持 file 或 dir")
    commit = _snapshot(ctx, user, root, "h2agent file create: " + child_rel)
    return {"path": child_rel, "is_dir": kind == "dir", "name": entry_name, "commit": commit}


def upload_file(
    ctx: Any,
    user: str,
    role: str,
    workspace_id: Any,
    rel_dir: Any,
    name: Any,
    content_base64: Any,
) -> dict[str, Any]:
    """# 上传二进制/文本文件（base64，8MB 上限，不覆盖已有文件）。Upload a file."""
    home, root, _row = _workspace(ctx, user, role, workspace_id)
    repo_root = home.repo_root(ctx) if role == "system" else None
    parent_rel = _safe_rel(rel_dir)
    parent = _resolve_entry(root, parent_rel, repo_root, allow_root=True)
    if not parent.is_dir():
        raise ValueError("目标目录不存在")
    entry_name = _safe_name(name)
    child_rel = (parent_rel + "/" + entry_name) if parent_rel else entry_name
    if _hidden_rel(child_rel, root, repo_root):
        raise ValueError("禁止上传到内部保留名称")
    target = parent / entry_name
    if target.exists() or target.is_symlink():
        raise ValueError("目标已存在")
    raw = str(content_base64 or "")
    if "," in raw and raw.lower().startswith("data:"):
        raw = raw.split(",", 1)[1]
    try:
        data = base64.b64decode(raw, validate=True)
    except Exception as exc:  # noqa: BLE001 - invalid base64
        raise ValueError("上传内容不是合法 base64") from exc
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("单文件超过 8MB 上限")
    target.write_bytes(data)
    commit = _snapshot(ctx, user, root, "h2agent file upload: " + child_rel)
    return {"path": child_rel, "name": entry_name, "size": len(data), "commit": commit}


def delete_entry(ctx: Any, user: str, role: str, workspace_id: Any, rel: Any) -> dict[str, Any]:
    """# 删除工作区条目：默认进回收站（rm_to_trash=false 直接删）。Delete a file/dir."""
    home, root, row = _workspace(ctx, user, role, workspace_id)
    repo_root = home.repo_root(ctx) if role == "system" else None
    clean = _safe_rel(rel)
    if not clean:
        raise ValueError("不能删除工作区根目录")
    target = _resolve_entry(root, clean, repo_root)
    if not target.exists() and not target.is_symlink():
        raise ValueError("文件或目录不存在")
    if target.is_symlink():
        raise ValueError("不支持删除符号链接")
    rm_to_trash = home.user_settings(ctx, user).get("rm_to_trash", True) is not False
    run_id = ""
    if rm_to_trash:
        moved = _move_to_trash(ctx, user, root, [(target, clean)], ["delete", clean])
        run_id = moved["run_id"]
    else:
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
    commit = _snapshot(ctx, user, root, "h2agent file delete: " + clean)
    return {
        "deleted": clean,
        "trashed": rm_to_trash,
        "run_id": run_id,
        "commit": commit,
    }
