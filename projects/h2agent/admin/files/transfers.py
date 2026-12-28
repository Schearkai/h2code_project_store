"""
# h2agent 文件下载与目录打包 / h2agent downloads and directory zip packaging

生成文件 30 分钟临时下载链接；将目录打包为 zip（跳过内部项与符号链接，5000 文件 / 200MB 上限）
并发布临时静态链接。

30-minute temp download links for files; directory-to-zip packaging (skipping hidden entries
and symlinks, 5000 files / 200MB limits) published as a temp static link.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import zipfile
from pathlib import Path
from typing import Any

from .common import _workspace
from .constants import MAX_ZIP_BYTES, MAX_ZIP_FILES, TEMP_TTL_SECONDS
from .paths import _hidden_rel, _mime, _resolve_entry, _safe_rel
from .temp_files import _publish_copy, _temp_slot, sweep_temp


def download_file(
    ctx: Any, user: str, role: str, workspace_id: Any, rel: Any
) -> dict[str, Any]:
    """# 生成 30 分钟临时下载链接。Create temp download link."""
    home, root, _row = _workspace(ctx, user, role, workspace_id)
    repo_root = home.repo_root(ctx) if role == "system" else None
    path = _resolve_entry(root, rel, repo_root)
    if not path.is_file():
        raise ValueError("文件不存在或不是普通文件")
    published = _publish_copy(ctx, user, path, path.name)
    return {**published, "path": _safe_rel(rel), "mime": _mime(path.name)}


def zip_entry(ctx: Any, user: str, role: str, workspace_id: Any, rel: Any) -> dict[str, Any]:
    """# 打包目录为 zip 并发布 30 分钟临时链接。Zip a directory to temp static."""
    home, root, row = _workspace(ctx, user, role, workspace_id)
    repo_root = home.repo_root(ctx) if role == "system" else None
    clean = _safe_rel(rel)
    target = _resolve_entry(root, clean, repo_root, allow_root=True)
    if not target.is_dir():
        raise ValueError("仅支持打包目录")
    arc_root = target.name if clean else (row.get("name") or "workspace")
    sweep_temp(ctx)
    _folder, dest, url, expires = _temp_slot(ctx, user, arc_root + ".zip")
    files = 0
    total = 0
    try:
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for dirpath, dirnames, filenames in os.walk(target):
                base = Path(dirpath)
                dirnames[:] = sorted(
                    d for d in dirnames
                    if not _hidden_rel(
                        (base / d).relative_to(root).as_posix(),
                        root,
                        repo_root,
                    )
                    and not (base / d).is_symlink()
                )
                for fname in sorted(filenames):
                    source = base / fname
                    if source.is_symlink() or not source.is_file():
                        continue
                    rel_path = source.relative_to(root).as_posix()
                    if _hidden_rel(rel_path, root, repo_root):
                        continue
                    size = source.stat().st_size
                    if files + 1 > MAX_ZIP_FILES or total + size > MAX_ZIP_BYTES:
                        raise ValueError(
                            "目录过大，超过打包上限（" + str(MAX_ZIP_FILES) + " 文件 / "
                            + str(MAX_ZIP_BYTES // (1024 * 1024)) + " MB）"
                        )
                    arcname = arc_root + "/" + source.relative_to(target).as_posix()
                    zf.write(source, arcname)
                    files += 1
                    total += size
    except Exception:
        if dest.exists():
            dest.unlink()
        raise
    return {
        "url": url,
        "filename": dest.name,
        "size": dest.stat().st_size,
        "files": files,
        "expires_at": expires,
        "ttl_seconds": TEMP_TTL_SECONDS,
        "path": clean,
        "mime": "application/zip",
    }
