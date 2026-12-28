"""
# h2agent 文件管理、回收站与临时静态文件 / h2agent file manager, trash and temp static files

为 /files 页面与 /api/files 提供按用户已注册工作区限定的文件浏览、文本读取与 Monokai 编辑保存、
新建文件/目录、上传、下载、目录打包 zip、删除（默认移入 .h2/trash/<user>/，rm_to_trash=false 时直接删除）、
回收站列出/恢复/永久删除/清空，以及下载/图片预览/zip 使用的 30 分钟静态临时链接（http/static/files-tmp/
<user>/<token>/，过期自动清理）。所有路径做工作区 realpath 约束、拒绝符号链接与内部目录（.git/.h2agent/
.h2/.h2agent-agent-bridge.json 等），非 system 不返回真实绝对路径。

本包由原 admin/files.py 按职责拆分：constants（常量上限/保留名）、common（Home/工作区解析与快照）、
paths（路径安全、分类与列表条目）、temp_files（临时静态链接与 sweeper）、browse（初始化/列表/读取）、
mutations（写入/新建/上传/删除）、transfers（下载/打包）、trash（回收站与 .tmp 清理）；本入口只做统一
导出，保持原有模块级名称与调用方式，module ref h2agent/admin/files 继续可用（目录包热加载）。

File manager, trash and temp static links for /files and /api/files: workspace-scoped
browse/text edit/create/upload/download/zip/trash-restore; 30-minute temp files under
http/static/files-tmp/<user>/<token>/ with auto cleanup; strict workspace containment,
symlink/hidden-path rejection. Originally a single admin/files.py module, now split into
cohesive submodules (constants, common, paths, temp_files, browse, mutations, transfers,
trash); this __init__ only re-exports the original module-level names so callers and the
h2agent/admin/files module ref keep working unchanged.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import secrets
import shutil
import threading
import time
import urllib.parse
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .artifacts import materialize_artifact
from .browse import init_payload, list_dir, read_file
from .common import _home as _home
from .common import _snapshot as _snapshot
from .common import _utc_iso as _utc_iso
from .common import _workspace as _workspace
from .constants import (
    AUDIO_EXTS,
    IMAGE_EXTS,
    INTERNAL_NAMES,
    LANG_BY_EXT,
    MAX_LIST_ENTRIES,
    MAX_TEXT_BYTES,
    MAX_UPLOAD_BYTES,
    MAX_ZIP_BYTES,
    MAX_ZIP_FILES,
    SYSTEM_HIDDEN_PREFIXES,
    TEMP_DIR_NAME,
    TEMP_TTL_SECONDS,
    TMP_DIR,
    VIDEO_EXTS,
)
from .mutations import create_entry, delete_entry, upload_file, write_file
from .paths import _classify as _classify
from .paths import _entry_public as _entry_public
from .paths import _hidden_rel as _hidden_rel
from .paths import _is_within as _is_within
from .paths import _language as _language
from .paths import _mime as _mime
from .paths import _resolve_entry as _resolve_entry
from .paths import _safe_name as _safe_name
from .paths import _safe_rel as _safe_rel
from .paths import _same_path as _same_path
from .temp_files import _SWEEPER_LOCK as _SWEEPER_LOCK
from .temp_files import _SWEEPER_STARTED as _SWEEPER_STARTED
from .temp_files import _publish_bytes as _publish_bytes
from .temp_files import _publish_copy as _publish_copy
from .temp_files import _temp_slot as _temp_slot
from .temp_files import start_sweeper, sweep_temp, temp_root
from .transfers import download_file, zip_entry
from .trash import _allowed_trash_roots as _allowed_trash_roots
from .trash import _match_root as _match_root
from .trash import _move_paths_to_run as _move_paths_to_run
from .trash import _move_to_trash as _move_to_trash
from .trash import _new_run_id as _new_run_id
from .trash import _trash_root as _trash_root
from .trash import _trash_run as _trash_run
from .trash import _write_manifest as _write_manifest
from .trash import (
    clean_tmp,
    cleanup_tmp_workspace,
    trash_delete,
    trash_empty,
    trash_list,
    trash_restore,
)

__all__ = [
    "AUDIO_EXTS",
    "Any",
    "IMAGE_EXTS",
    "INTERNAL_NAMES",
    "LANG_BY_EXT",
    "MAX_LIST_ENTRIES",
    "MAX_TEXT_BYTES",
    "MAX_UPLOAD_BYTES",
    "MAX_ZIP_BYTES",
    "MAX_ZIP_FILES",
    "Path",
    "SYSTEM_HIDDEN_PREFIXES",
    "TEMP_DIR_NAME",
    "TEMP_TTL_SECONDS",
    "TMP_DIR",
    "UTC",
    "VIDEO_EXTS",
    "annotations",
    "base64",
    "clean_tmp",
    "cleanup_tmp_workspace",
    "create_entry",
    "datetime",
    "delete_entry",
    "download_file",
    "materialize_artifact",
    "init_payload",
    "json",
    "list_dir",
    "mimetypes",
    "os",
    "re",
    "read_file",
    "secrets",
    "shutil",
    "start_sweeper",
    "sweep_temp",
    "temp_root",
    "threading",
    "time",
    "trash_delete",
    "trash_empty",
    "trash_list",
    "trash_restore",
    "upload_file",
    "urllib",
    "write_file",
    "zip_entry",
    "zipfile",
]
