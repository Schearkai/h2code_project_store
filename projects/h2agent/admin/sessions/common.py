"""
# h2agent 会话共享辅助 / h2agent session shared helpers

_pkg() 延迟包查找、store 访问、会话/资源 ID、标题与文件名清洗。
Lazy _pkg() lookup, store access, session/resource ids, title and filename sanitizing.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

_PACKAGE: Any = sys.modules.get(__package__) if __package__ else None


def _pkg() -> Any:
    """# 取当前 sessions 包模块（共享调用与单测 monkeypatch 查找）。Sessions package module."""
    if _PACKAGE is not None:
        return _PACKAGE
    return sys.modules[__package__]


def _store(ctx: Any) -> Any:
    """# 经 ctx.module 取 store 模块（热加载）。Load the store module via ctx.module."""
    return ctx.module.load_module("h2agent/admin/store")


def _sid(prefix: str = "session") -> str:
    """# 生成会话/资源 ID。Generate a session/resource id."""
    return f"{prefix}-{uuid.uuid4().hex[:20]}"


def _title_from(text: str) -> str:
    """# 从首条消息生成标题。Derive a title from the first message."""
    clean = " ".join(str(text or "").split())
    return (clean[:40] + "…") if len(clean) > 40 else (clean or "新会话")


def _safe_filename(name: str) -> str:
    """# 清洗上传文件名。Sanitize an upload filename."""
    base = Path(str(name or "file")).name
    base = _pkg()._SAFE_NAME.sub("_", base).strip("._") or "file"
    return base[:120]
