"""
# h2agent 交付文件临时预览 / h2agent artifact temp preview links

把对话中引用的工作区文件按需复制为 30 分钟有效的临时静态链接（http/static/files-tmp/<user>/<token>/），
供右侧预览面板/视频在线播放使用；同一文件在有效期内复用原链接，源文件变更或过期后重新生成。
严格限制在当前用户可见工作区内，并沿用文件管理的内部/隐藏路径拒绝规则。

Publish workspace files referenced from chat as 30-minute temp static links under
http/static/files-tmp/<user>/<token>/ for the side preview panel and inline video playback;
links are reused within the TTL and regenerated after source changes or expiry. Paths are
restricted to the actor's visible workspaces with the same hidden/internal rules as the file
manager.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import shutil
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

from .common import _home
from .constants import (
    AUDIO_EXTS,
    IMAGE_EXTS,
    MAX_TEXT_BYTES,
    TEMP_DIR_NAME,
    TEMP_TTL_SECONDS,
    VIDEO_EXTS,
)
from .paths import _classify, _hidden_rel, _is_within, _language, _mime, _resolve_entry
from .temp_files import temp_root

_ARTIFACT_LOCK = threading.RLock()
_FALLBACK_SALT = secrets.token_hex(16)
MAX_ARTIFACT_BYTES = 2 * 1024 * 1024 * 1024


def _artifact_salt(ctx: Any) -> str:
    """# 读取或创建持久的链接令牌盐（.h2/artifact-salt）。Load/create persistent token salt."""
    home = _home(ctx)
    path = Path(home.project_dir(ctx)) / ".h2" / "artifact-salt"
    try:
        if path.is_file():
            text = path.read_text(encoding="utf-8").strip()
            if text:
                return text
        path.parent.mkdir(parents=True, exist_ok=True)
        salt = secrets.token_hex(16)
        path.write_text(salt, encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return salt
    except OSError:
        return _FALLBACK_SALT


def _clean_temp_name(name: str) -> str:
    """# 临时文件名净化（保留中文/空格/常见符号）。Sanitize temp file name."""
    clean = re.sub(r"[^A-Za-z0-9_.\- ()@+\u4e00-\u9fff]", "_", Path(name).name) or "file"
    return clean.lstrip(".") or "file"


def _kind_for(path: Path, size: int) -> tuple[str, str]:
    """# 预览类型与语言：image/video/audio/pdf/text/binary。Preview kind and language."""
    ext = path.suffix.lower()
    if ext in IMAGE_EXTS:
        return "image", ""
    if ext in VIDEO_EXTS:
        return "video", ""
    if ext in AUDIO_EXTS:
        return "audio", ""
    if ext == ".pdf":
        return "pdf", ""
    if _classify(path) == "text" and size <= MAX_TEXT_BYTES:
        return "text", _language(path.name)
    return "binary", ""


def _resolve_artifact(
    ctx: Any, user: str, role: str, raw: Any, workspace_id: Any
) -> tuple[Path, str, str, dict[str, Any]]:
    """# 解析并校验交付文件路径（可见工作区内、拒绝隐藏项）。Resolve artifact path."""
    service = ctx.module.load(
        "h2agent/admin/workspaces", class_name="WorkspaceService", singleton=True
    )
    home = _home(ctx)
    service.ensure_default(ctx, user, role)
    text = str(raw or "").strip()
    if not text:
        raise ValueError("缺少文件路径")
    if text.startswith("file://"):
        text = urllib.parse.unquote(urllib.parse.urlparse(text).path)
    if chr(0) in text:
        raise ValueError("路径非法")
    repo_root = home.repo_root(ctx) if role == "system" else None
    probe = Path(text)
    if probe.is_absolute():
        try:
            candidate = probe.resolve(strict=True)
        except OSError as exc:
            raise ValueError("文件不存在或已被移动") from exc
        matches: list[tuple[int, Path, dict[str, Any]]] = []
        for row in service.list(ctx, user, role):
            root_raw = str(row.get("path") or "").strip()
            if not root_raw:
                continue
            root = Path(root_raw).resolve()
            if _is_within(candidate, root):
                matches.append((len(str(root)), root, row))
        if not matches:
            raise ValueError("仅支持打开工作区内的文件")
        _, root, row = max(matches, key=lambda item: item[0])
        if not candidate.is_file():
            raise ValueError("文件不存在或不是普通文件")
        rel = candidate.relative_to(root).as_posix()
        if _hidden_rel(rel, root, repo_root):
            raise ValueError("禁止访问内部文件")
        return candidate, rel, str(row.get("name") or root.name), row
    row = service.resolve(ctx, user, role, str(workspace_id or "").strip() or None)
    root = Path(str(row.get("path") or "")).resolve()
    target = _resolve_entry(root, text.replace(chr(92), "/"), repo_root)
    if not target.is_file():
        raise ValueError("文件不存在或不是普通文件")
    candidate = target.resolve()
    rel = candidate.relative_to(root).as_posix()
    return candidate, rel, str(row.get("name") or root.name), row


def materialize_artifact(
    ctx: Any, user: str, role: str, raw: Any, workspace_id: Any = None
) -> dict[str, Any]:
    """# 按需发布 30 分钟临时预览链接（有效期内复用）。Publish/reuse temp preview link."""
    with _ARTIFACT_LOCK:
        path, rel, workspace, _row = _resolve_artifact(ctx, user, role, raw, workspace_id)
        try:
            stat = path.stat()
        except OSError as exc:
            raise ValueError("文件不存在或已被移动") from exc
        if not stat.st_size and not path.is_file():
            raise ValueError("文件不存在或不是普通文件")
        size = int(stat.st_size)
        if size > MAX_ARTIFACT_BYTES:
            raise ValueError("文件过大，暂不支持在线预览或下载")
        kind, language = _kind_for(path, size)
        name = path.name
        safe_user = re.sub(r"[^A-Za-z0-9_.-]", "_", user) or "user"
        clean_name = _clean_temp_name(name)
        key = chr(0).join((user, str(path), str(stat.st_mtime_ns), str(size)))
        token = hmac.new(
            _artifact_salt(ctx).encode("utf-8"), key.encode("utf-8"), hashlib.sha256
        ).hexdigest()[:24]
        folder = temp_root(ctx) / safe_user / token
        dest = folder / clean_name
        url = (
            "/static/" + TEMP_DIR_NAME + "/" + urllib.parse.quote(safe_user) + "/"
            + token + "/" + urllib.parse.quote(clean_name)
        )
        now = int(time.time())
        reused = False
        expires = 0
        if dest.is_file():
            try:
                made = int(folder.stat().st_mtime)
                if made + TEMP_TTL_SECONDS > now and dest.stat().st_size == size:
                    reused = True
                    expires = made + TEMP_TTL_SECONDS
            except OSError:
                reused = False
        if not reused:
            try:
                if folder.exists():
                    shutil.rmtree(folder, ignore_errors=True)
                folder.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
                os.utime(folder, (now, now))
            except OSError as exc:
                shutil.rmtree(folder, ignore_errors=True)
                raise ValueError("文件复制失败，请稍后重试") from exc
            expires = now + TEMP_TTL_SECONDS
        return {
            "url": url,
            "filename": clean_name,
            "name": name,
            "size": size,
            "mime": _mime(name),
            "kind": kind,
            "language": language,
            "expires_at": expires,
            "ttl_seconds": TEMP_TTL_SECONDS,
            "reused": reused,
            "workspace": workspace,
            "display_path": rel,
        }
