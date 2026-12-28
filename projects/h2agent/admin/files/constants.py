"""
# h2agent 文件管理常量 / h2agent file manager constants

文件管理、回收站与临时静态文件模块共用的体积/数量上限、内部保留名称、系统隐藏前缀、
媒体扩展名与编辑器语言映射；由 h2agent/admin/files 包统一导出，供子模块与调用方复用。

Shared limits, reserved names, system-hidden prefixes, media extensions and editor
language mappings for the h2agent file manager, trash and temp static files; re-exported
by the h2agent/admin/files package for submodules and callers.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

TMP_DIR = ".tmp"
TEMP_TTL_SECONDS = 1800
TEMP_DIR_NAME = "files-tmp"
MAX_TEXT_BYTES = 1024 * 1024
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_ZIP_BYTES = 200 * 1024 * 1024
MAX_ZIP_FILES = 5000
MAX_LIST_ENTRIES = 500
INTERNAL_NAMES = {
    ".git",
    ".h2",
    ".h2agent",
    ".h2agent-agent-bridge.json",
    ".DS_Store",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    ".mypy_cache",
    ".pnpm-store",
    ".ruff_cache",
}
SYSTEM_HIDDEN_PREFIXES = (
    "run",
    "project/sys/data",
    "project/h2agent/http/static/files-tmp",
    "project/h2agent/logs",
)
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".svg"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".m4v", ".avi", ".mkv", ".flv", ".wmv"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}
LANG_BY_EXT = {
    ".py": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "javascript",
    ".tsx": "javascript",
    ".json": "json",
    ".css": "css",
    ".scss": "css",
    ".less": "css",
    ".html": "htmlmixed",
    ".htm": "htmlmixed",
    ".xml": "xml",
    ".svg": "xml",
    ".md": "markdown",
    ".markdown": "markdown",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".sh": "shell",
    ".bash": "shell",
    ".zsh": "shell",
}
