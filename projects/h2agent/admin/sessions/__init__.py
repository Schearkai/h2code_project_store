"""
# h2agent 会话/审批/上传/清理包入口 / h2agent sessions, approvals, uploads and cleanup entry

原 admin/sessions.py 按职责拆分为本包：constants、common、history、projections、approvals、cleanup、
uploads、service（SessionService 由各 mixin 组合）。本入口只做 re-export，保持全部公开/私有名称、
方法、调用方与 ModuleLoader ref h2agent/admin/sessions；子模块通过 _pkg() 读取包级名称以保持包属性
monkeypatch 兼容。
Former admin/sessions.py split into constants, common, history, projections, approvals, cleanup,
uploads and service; this entry only re-exports every original public/private module-level name
so callers, tests and the h2agent/admin/sessions ModuleLoader ref keep working. Submodules resolve
package attributes through _pkg() to preserve monkeypatch semantics.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

from .approvals import _clean_question_answer
from .common import _safe_filename, _sid, _store, _title_from
from .constants import (
    _SAFE_NAME,
    _TURN_PREVIEW_PROMPT,
    _TURN_PREVIEW_RESPONSE,
    MAX_TEXT,
    MAX_UPLOAD_BYTES,
    PERMISSIONS,
    PRESETS,
    REASONING,
    SYSTEM_ONLY_PRESETS,
    TURN_PAGE_MAX_EVENTS,
    TURN_PAGE_TURNS,
    allowed_presets,
)
from .history import _preview_text, build_turn_outline
from .presets import available_presets, plugin_presets, preset_meta, preset_patch_path
from .service import SessionService

__all__ = [
    "Any",
    "MAX_TEXT",
    "MAX_UPLOAD_BYTES",
    "PERMISSIONS",
    "PRESETS",
    "Path",
    "REASONING",
    "SYSTEM_ONLY_PRESETS",
    "SessionService",
    "TURN_PAGE_MAX_EVENTS",
    "TURN_PAGE_TURNS",
    "_SAFE_NAME",
    "_TURN_PREVIEW_PROMPT",
    "_TURN_PREVIEW_RESPONSE",
    "_clean_question_answer",
    "allowed_presets",
    "available_presets",
    "plugin_presets",
    "preset_meta",
    "preset_patch_path",
    "_preview_text",
    "_safe_filename",
    "_sid",
    "_store",
    "_title_from",
    "base64",
    "build_turn_outline",
    "json",
    "re",
    "shutil",
    "uuid",
]
