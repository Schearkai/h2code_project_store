"""
# h2agent 文件路径安全与分类 / h2agent file path safety and classification

相对路径规范化、单级名称校验、工作区 realpath 约束、内部/隐藏路径拒绝、符号链接拒绝，
以及按扩展名/内容分类、MIME/编辑器语言推断与目录列表条目构造。

Relative-path normalization, entry-name validation, workspace realpath containment,
internal/hidden path and symlink rejection, plus extension/content classification,
MIME/editor-language inference and list-entry construction.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import codecs
import mimetypes
from pathlib import Path
from typing import Any

from .constants import (
    AUDIO_EXTS,
    IMAGE_EXTS,
    INTERNAL_NAMES,
    LANG_BY_EXT,
    MAX_TEXT_BYTES,
    SYSTEM_HIDDEN_PREFIXES,
    TMP_DIR,
    VIDEO_EXTS,
)


def _safe_rel(rel: Any) -> str:
    """# 规范化相对路径；拒绝绝对路径/.. /NUL。Normalize relative path; reject escapes."""
    raw = str(rel or "").replace("\\", "/").strip()
    if "\x00" in raw:
        raise ValueError("路径非法")
    raw = raw.strip("/")
    if not raw:
        return ""
    parts = raw.split("/")
    for part in parts:
        if part in {"", ".", ".."}:
            raise ValueError("路径非法")
    return "/".join(parts)


def _safe_name(name: Any) -> str:
    """# 校验单级文件名/目录名。Validate one entry name."""
    text = str(name or "").strip()
    if not text or text in {".", ".."} or "/" in text or "\\" in text or "\x00" in text:
        raise ValueError("名称非法")
    # Windows 非法字符/控制字符/尾随点空格会被文件系统改写或触发 OSError(500)；统一按名称非法拒绝。
    if any(ch in '<>:"|?*' or ord(ch) < 32 for ch in text) or text != text.rstrip(". "):
        raise ValueError("名称非法")
    if text in INTERNAL_NAMES or text.startswith(".~"):
        raise ValueError("名称为内部保留路径")
    if len(text) > 120:
        raise ValueError("名称过长")
    return text


def _is_within(path: Path, root: Path) -> bool:
    """# path 是否位于 root 内（均已解析）。Whether path stays under root."""
    try:
        resolved = path.resolve()
        base = root.resolve()
    except OSError:
        return False
    return resolved == base or base in resolved.parents


def _hidden_rel(rel: str, root: Path, repo_root: Path | None) -> bool:
    """# 是否为内部/敏感路径（隐藏，不允许浏览与操作）。Whether path is internal/hidden."""
    if not rel:
        return False
    parts = rel.split("/")
    if any(part in INTERNAL_NAMES for part in parts):
        return True
    if repo_root is not None and _same_path(root, repo_root):
        for prefix in SYSTEM_HIDDEN_PREFIXES:
            if rel == prefix or rel.startswith(prefix + "/"):
                return True
    return False


def _same_path(a: Path, b: Path) -> bool:
    """# 解析后是否同一路径。Whether two paths resolve equal."""
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return False


def _resolve_entry(
    root: Path, rel: Any, repo_root: Path | None, *, allow_root: bool = False
) -> Path:
    """# 解析工作区内条目：拒绝内部路径、符号链接与越界。Resolve safe entry path."""
    clean = _safe_rel(rel)
    if not clean:
        if allow_root:
            return root
        raise ValueError("缺少路径")
    if _hidden_rel(clean, root, repo_root):
        raise ValueError("禁止访问内部文件或目录")
    current = root
    for part in clean.split("/"):
        current = current / part
        if current.is_symlink():
            raise ValueError("不支持符号链接")
    if not _is_within(current, root):
        raise ValueError("路径越界")
    return current


def _classify(path: Path) -> str:
    """# 按扩展名/内容分类：image/video/audio/text/binary。Classify a file."""
    ext = path.suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    try:
        with path.open("rb") as handle:
            chunk = handle.read(8192)
            eof = handle.read(1) == b""
    except OSError:
        return "binary"
    if bytes([0]) in chunk:
        return "binary"
    # 8192 字节截断可能切断 UTF-8 多字节字符（中文长文常见）；用增量解码器容忍末尾不完整序列，
    # 仅在遇到真正非法 UTF-8 或文件已在截断处结束时才判为二进制。
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        decoder.decode(chunk, final=False)
        if eof:
            decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return "binary"
    return "text"


def _language(rel: str) -> str:
    """# 推断 CodeMirror 语言。Infer editor language."""
    return LANG_BY_EXT.get(Path(rel).suffix.lower(), "text")


def _mime(rel: str) -> str:
    """# 文件 MIME。MIME type by filename."""
    guessed, _ = mimetypes.guess_type(rel)
    return guessed or "application/octet-stream"


def _entry_public(root: Path, rel: str, path: Path, repo_root: Path | None) -> dict[str, Any]:
    """# 构造列表条目。Build list entry."""
    try:
        stat = path.stat()
    except OSError:
        return {}
    is_dir = path.is_dir()
    kind = "dir" if is_dir else _classify(path)
    return {
        "name": path.name,
        "path": rel,
        "is_dir": is_dir,
        "kind": kind,
        "size": 0 if is_dir else int(stat.st_size),
        "mtime": int(stat.st_mtime),
        "editable": (not is_dir) and kind == "text" and stat.st_size <= MAX_TEXT_BYTES,
        "previewable": kind == "image",
        "is_tmp": rel == TMP_DIR or rel.startswith(TMP_DIR + "/"),
        "language": _language(rel),
        "mime": _mime(rel),
    }
