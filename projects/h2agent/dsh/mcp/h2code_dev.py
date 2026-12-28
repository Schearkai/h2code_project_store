"""
# h2code-dev MCP 工具服务 / h2code-dev MCP tool server

纯标准库、newline-delimited JSON-RPC 2.0 stdio MCP server，为 h2agent 会话提供只读的 h2code 开发工具：
仓库/项目/路由/页面/文档概览、安全读取与搜索、受限检查（ruff/node/pytest）与脚手架模板。
不写文件、不执行任意命令；敏感路径（.h2、.env*、密钥/配置、DB、备份、截图、运行日志）一律拒绝；
所有路径限制在仓库内（拒绝绝对路径、.. 越界与符号链接）；检查仅 allowlist 且超时/输出截断。
Stdlib-only newline-delimited JSON-RPC 2.0 stdio MCP server exposing read-only h2code dev tools:
overview, safe read/search, docs, allowlisted checks and scaffold templates. It never writes files
or runs arbitrary commands; sensitive paths (.h2, env, keys/configs, DBs, backups, screenshots,
runtime logs) are denied, all paths stay inside the repo (no absolute paths, .. escapes or
symlinks), and checks are allowlisted with timeouts and truncated output.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import ast
import ctypes
import fnmatch
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

SERVER_NAME = "h2code-dev"
SERVER_VERSION = "0.2.0"
LATEST_PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")

MAX_READ_BYTES = 200 * 1024
MAX_READ_LINES = 1000
DEFAULT_READ_LINES = 400
MAX_READ_OUTPUT_CHARS = 60_000
MAX_SEARCH_FILE_BYTES = 512 * 1024
MAX_SEARCH_TOTAL_BYTES = 16 * 1024 * 1024
MAX_SEARCH_FILES = 1500
MAX_SEARCH_SECONDS = 12.0
DEFAULT_SEARCH_RESULTS = 50
MAX_SEARCH_RESULTS = 200
MAX_SEARCH_OUTPUT_CHARS = 30_000
MAX_OVERVIEW_CHARS = 12_000
MAX_DOCS_LIST_CHARS = 8_000
MAX_CHECK_OUTPUT_CHARS = 10_000
DEFAULT_CHECK_TIMEOUT = 120
MAX_CHECK_TIMEOUT = 120
MAX_NODE_FILES = 40
MAX_PYTEST_PATHS = 12
MAX_QUERY_CHARS = 200
MAX_INCLUDE_CHARS = 100
MAX_PATH_CHARS = 300
MAX_TITLE_CHARS = 40
MAX_NAME_CHARS = 31
MAX_PROJECT_ID_CHARS = 48
MAX_PROJECT_CONFIG_BYTES = 64 * 1024
MAX_PAGE_SOURCE_BYTES = 256 * 1024

HARD_EXCLUDED_DIRS = frozenset(
    {
        ".h2",
        ".git",
        ".venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".vscode",
    }
)
PROTECTED_CONFIG_NAMES = frozenset({"llm.json", "guard.json", "profile.json", "settings.json"})
SENSITIVE_BASENAMES = frozenset(
    {
        ".env",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".DS_Store",
        "id_rsa",
        "id_ed25519",
        "id_ecdsa",
        "id_dsa",
    }
)
CREDENTIAL_SUFFIXES = frozenset(
    {".pem", ".key", ".p12", ".pfx", ".crt", ".cer", ".der", ".jks", ".keystore", ".kdbx", ".gpg"}
)
BACKUP_SUFFIXES = frozenset({".bak", ".orig", ".rej", ".old", ".tmp", ".swp", ".swo", ".backup"})
BINARY_SUFFIXES = frozenset(
    {
        ".pyc",
        ".pyo",
        ".pyd",
        ".so",
        ".dylib",
        ".dll",
        ".exe",
        ".bin",
        ".o",
        ".a",
        ".class",
        ".jar",
        ".zip",
        ".gz",
        ".tgz",
        ".tar",
        ".zst",
        ".zstd",
        ".7z",
        ".rar",
        ".pdf",
        ".mp3",
        ".mp4",
        ".mov",
        ".webm",
        ".wav",
        ".ogg",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
        ".log",
        ".out",
        ".err",
    }
)
IMAGE_SUFFIXES = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".tiff", ".tif", ".heic"}
)
SQLITE_RE = re.compile(r"\.(?:sqlite|sqlite3|db)(?:-(?:wal|shm|journal))?$")
PROJECT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
PROJECT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,30}$")
NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,30}$")
TITLE_RE = re.compile(r"^[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff _.-]{0,39}$")
NODE_ID_RE = re.compile(
    r"[A-Za-z_][A-Za-z0-9_]*(?:\[[A-Za-z0-9_.,\- ]{1,80}\])?"
    r"(?:::[A-Za-z_][A-Za-z0-9_]*(?:\[[A-Za-z0-9_.,\- ]{1,80}\])?)*"
)
EXPRESSION_RE = re.compile(r"[A-Za-z0-9_ .&|!~()\[\]=<>+\-*/:']{1,200}")
ROOT_FILE_NAMES = ("init.py", "README.md", "pyproject.toml", "LICENSE", "NOTICE", ".gitignore")
DOC_FILES = ("docs/README.md",)

INSTRUCTIONS = (
    "h2code development tools. Start with h2code_overview and h2code_docs; use "
    "h2code_read/h2code_search for repo inspection and h2code_check for allowlisted ruff/node/"
    "pytest checks. Filesystem tools remain read-only: create or edit files with the normal "
    "fs/bash "
    "tools so h2agent-guard applies. For project lifecycle (restart/reload/start/stop/status of "
    "projects such as sys/example) use h2code_project_control: it calls the runtime's INTERNAL "
    "control channel directly (run/control request -> runtime supervisor) and never runs a shell; "
    "do NOT use bash init.py for ordinary reloads. Reloading the h2agent project itself cannot be "
    "done from this MCP server (it would terminate the call); use the h2agent System page/API "
    "restart or ask an admin. Check the h2code-dev skill for project rules and workflow."
)


class ToolError(Exception):
    """# 工具级错误（映射为 isError 结果）。Tool-level error returned as an isError result."""

    def __init__(self, code: str, message: str) -> None:
        """# 保存错误码与消息。Store the error code and message."""
        super().__init__(message)
        self.code = code
        self.message = message


# ---------- generic helpers ----------


def _clip(text: Any, limit: int) -> str:
    """# 压缩为单行并截断。Collapse to one line and truncate."""
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def _clip_line(line: str, limit: int = 240) -> str:
    """# 截断单行文本。Truncate one line of text."""
    clean = line.rstrip("\r")
    if len(clean) <= limit:
        return clean
    return clean[: limit - 3] + "..."


def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    """# 构造 JSON-RPC 错误响应。Build a JSON-RPC error response."""
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _ok_result(text: str) -> dict[str, Any]:
    """# 构造成功工具结果。Build a successful tool result."""
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _error_result(text: str) -> dict[str, Any]:
    """# 构造 isError 工具结果。Build an isError tool result."""
    return {"content": [{"type": "text", "text": text}], "isError": True}


def _check_args(args: dict[str, Any], allowed: set[str], *, tool: str) -> None:
    """# 拒绝未知参数（防止参数注入/拼错）。Reject unknown arguments."""
    extra = sorted(set(args) - allowed)
    if extra:
        raise ToolError("invalid_argument", f"unknown argument(s) for {tool}: {', '.join(extra)}")


def _str_arg(
    args: dict[str, Any],
    name: str,
    *,
    required: bool = False,
    default: str | None = None,
    max_len: int = MAX_PATH_CHARS,
) -> str | None:
    """# 读取字符串参数并做长度/控制字符校验。Read and validate a string argument."""
    if name not in args or args[name] is None:
        if required:
            raise ToolError("invalid_argument", f"missing required argument: {name}")
        return default
    value = args[name]
    if not isinstance(value, str):
        raise ToolError("invalid_argument", f"argument {name} must be a string")
    if len(value) > max_len:
        raise ToolError("invalid_argument", f"argument {name} is too long (max {max_len} chars)")
    if not value.strip():
        raise ToolError("invalid_argument", f"argument {name} must not be empty")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ToolError("invalid_argument", f"argument {name} contains control characters")
    return value


def _int_arg(args: dict[str, Any], name: str, *, default: int, minimum: int, maximum: int) -> int:
    """# 读取整数参数并做范围校验。Read and range-check an integer argument."""
    if name not in args or args[name] is None:
        return default
    value = args[name]
    if type(value) is not int:
        raise ToolError("invalid_argument", f"argument {name} must be an integer")
    if value < minimum or value > maximum:
        raise ToolError(
            "invalid_argument", f"argument {name} must be between {minimum} and {maximum}"
        )
    return value


def _bool_arg(args: dict[str, Any], name: str, *, default: bool) -> bool:
    """# 读取布尔参数。Read a boolean argument."""
    if name not in args or args[name] is None:
        return default
    value = args[name]
    if not isinstance(value, bool):
        raise ToolError("invalid_argument", f"argument {name} must be a boolean")
    return value


def _list_arg(
    args: dict[str, Any], name: str, *, max_items: int, max_len: int = 240
) -> list[str] | None:
    """# 读取字符串数组参数。Read and validate a string-list argument."""
    if name not in args or args[name] is None:
        return None
    value = args[name]
    if not isinstance(value, list):
        raise ToolError("invalid_argument", f"argument {name} must be a list of strings")
    if len(value) > max_items:
        raise ToolError("invalid_argument", f"argument {name} accepts at most {max_items} items")
    items: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item) > max_len:
            raise ToolError(
                "invalid_argument",
                f"argument {name} items must be non-empty strings (max {max_len} chars)",
            )
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in item):
            raise ToolError("invalid_argument", f"argument {name} contains control characters")
        items.append(item)
    return items


def _within(path: Path, root: Path) -> bool:
    """# 判断路径是否位于根内。Return whether a path stays inside the root."""
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


# ---------- path safety ----------


def _rel_parts(raw: Any, *, allow_dot: bool = False) -> tuple[str, ...]:
    """# 把输入规范化为 repo-relative 路径段；拒绝绝对路径与 ..。Normalize a repo-relative path."""
    if not isinstance(raw, str):
        raise ToolError("invalid_argument", "path must be a string")
    text = raw.strip()
    if not text:
        raise ToolError("invalid_argument", "path must not be empty")
    if len(text) > MAX_PATH_CHARS:
        raise ToolError("invalid_argument", f"path is too long (max {MAX_PATH_CHARS} chars)")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ToolError("invalid_argument", "path contains control characters")
    if text == ".":
        if allow_dot:
            return ()
        raise ToolError("invalid_argument", "path must name a file or directory inside the repo")
    norm = text.replace("\\", "/")
    if norm.startswith("/") or norm.startswith("~") or re.match(r"^[A-Za-z]:", norm):
        raise ToolError("path_escape", "absolute paths are not allowed; use a repo-relative path")
    parts: list[str] = []
    for part in norm.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ToolError("path_escape", "path traversal (..) is not allowed")
        parts.append(part)
    if not parts:
        raise ToolError("invalid_argument", "path must name a file or directory inside the repo")
    return tuple(parts)


def _exclusion(parts: tuple[str, ...]) -> tuple[str, str] | None:
    """# 判断路径是否被排除；返回 (code, reason) 或 None。Return exclusion info for a path."""
    if not parts:
        return None
    name = parts[-1]
    low = name.lower()
    if ".h2" in parts:
        return ("sensitive_path", "path is inside .h2 runtime data")
    for part in parts:
        if part in HARD_EXCLUDED_DIRS:
            return ("excluded_path", f"directory is excluded: {part}")
        if part == "logs":
            return ("excluded_path", "log directories are excluded")
    if parts[0] == "run" or ("project" in parts and "run" in parts[parts.index("project") :]):
        return ("excluded_path", "runtime run directories are excluded")
    if "data" in parts and (parts[0] == "data" or "project" in parts):
        return ("excluded_path", "project/runtime data directories are excluded")
    if low in PROTECTED_CONFIG_NAMES:
        return ("sensitive_path", f"protected config file is not readable: {name}")
    if low in SENSITIVE_BASENAMES or low.startswith(".env") or low.endswith(".env"):
        return ("sensitive_path", f"env/secret file is not readable: {name}")
    if ".env." in low:
        return ("sensitive_path", f"env/secret file is not readable: {name}")
    if SQLITE_RE.search(low):
        return ("sensitive_path", f"database file is not readable: {name}")
    suffix = Path(low).suffix
    if low.endswith("~") or suffix in BACKUP_SUFFIXES:
        return ("excluded_path", f"backup/temporary file is excluded: {name}")
    if suffix in CREDENTIAL_SUFFIXES:
        return ("sensitive_path", f"credential file is not readable: {name}")
    if suffix in IMAGE_SUFFIXES or suffix in BINARY_SUFFIXES:
        return ("excluded_path", f"binary/asset/log file is excluded: {name}")
    return None


def _dir_excluded(parts: tuple[str, ...]) -> bool:
    """# 判断目录是否应跳过（搜索/遍历用）。Return whether a directory must be skipped."""
    if not parts:
        return False
    if parts[-1] in HARD_EXCLUDED_DIRS or parts[-1] == "logs":
        return True
    if parts[0] == "run" or ("project" in parts and "run" in parts[parts.index("project") :]):
        return True
    return "data" in parts and (parts[0] == "data" or "project" in parts)


def _check_path(
    root: Path, raw: Any, *, allow_dot: bool = False, kind: str | None = None
) -> tuple[str, Path]:
    """# 校验并解析 repo 内路径（拒绝越界/符号链接/敏感路径）。Resolve an allowed repo path."""
    parts = _rel_parts(raw, allow_dot=allow_dot)
    rel = "/".join(parts) if parts else "."
    excluded = _exclusion(parts)
    if excluded is not None:
        raise ToolError(excluded[0], f"{excluded[1]}: {rel}")
    target = root if not parts else root.joinpath(*parts)
    if parts:
        probe = root
        for part in parts:
            probe = probe / part
            if probe.is_symlink():
                raise ToolError("path_escape", f"symlinks are not allowed: {rel}")
    if not target.exists():
        raise ToolError("not_found", f"path does not exist: {rel}")
    resolved = target.resolve(strict=True)
    if not _within(resolved, root):
        raise ToolError("path_escape", f"path escapes the repository: {rel}")
    if kind == "file" and not resolved.is_file():
        raise ToolError("not_a_file", f"path is not a regular file: {rel}")
    if kind == "dir" and not resolved.is_dir():
        raise ToolError("not_a_directory", f"path is not a directory: {rel}")
    return rel, resolved


# ---------- project/doc helpers ----------


def _project_id(raw: str) -> str:
    """# 规范化项目 id（支持 project/<id> 前缀）。Normalize a project id."""
    text = raw.strip()
    if text.startswith("project/"):
        text = text[len("project/") :]
    if not PROJECT_ID_RE.fullmatch(text):
        raise ToolError("invalid_argument", f"invalid project id: {raw!r}")
    return text


def _project_ids(root: Path) -> list[str]:
    """# 列出 project/ 下的项目目录。List project directories."""
    base = root / "project"
    if base.is_symlink() or not base.is_dir():
        return []
    out: list[str] = []
    for child in sorted(base.iterdir()):
        if child.is_symlink() or not child.is_dir() or child.name.startswith("."):
            continue
        if child.name in HARD_EXCLUDED_DIRS or child.name in {"data", "logs", "run"}:
            continue
        out.append(child.name)
    return out


def _project_readmes(root: Path) -> list[str]:
    """# 列出各项目 README。List per-project README files."""
    out: list[str] = []
    for pid in _project_ids(root):
        path = root / "project" / pid / "README.md"
        if path.is_file() and not path.is_symlink():
            out.append(f"project/{pid}/README.md")
    return out


def _doc_names(root: Path, folder: str) -> list[str]:
    """# 列出 docs 目录下的 Markdown 文件。List Markdown docs in a docs folder."""
    base = root / folder
    if base.is_symlink() or not base.is_dir():
        return []
    return sorted(
        item.name
        for item in base.iterdir()
        if item.is_file() and not item.is_symlink() and item.suffix.lower() == ".md"
    )


def _doc_title_and_lines(path: Path) -> tuple[str, int]:
    """# 读取文档标题与行数（只读展示用）。Read a doc title and line count."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "", 0
    lines = text.splitlines()
    title = ""
    for line in lines[:20]:
        if line.startswith("# "):
            title = _clip(line[2:], 80)
            break
    return title, len(lines)


def _page_metadata(path: Path) -> dict[str, Any] | None:
    """# 安全解析 PAGE 字面量（不执行页面代码）。Safely parse the literal PAGE dict."""
    try:
        if path.stat().st_size > MAX_PAGE_SOURCE_BYTES:
            return None
        source = path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return None
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for node in tree.body:
        value: ast.expr | None = None
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "PAGE":
                    value = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "PAGE"
        ):
            value = node.value
        if value is not None:
            try:
                parsed = ast.literal_eval(value)
            except ValueError, SyntaxError:
                return None
            return parsed if isinstance(parsed, dict) else None
    return None


def _page_meta_text(meta: dict[str, Any] | None) -> str:
    """# 渲染 PAGE 元数据摘要。Render a compact PAGE metadata summary."""
    if not meta:
        return ""
    bits: list[str] = []
    name = meta.get("name")
    if isinstance(name, str) and name:
        bits.append(f'name="{_clip(name, 40)}"')
    roles = meta.get("roles")
    if isinstance(roles, list):
        safe_roles = [_clip(role, 20) for role in roles if isinstance(role, str)]
        bits.append("roles=" + ",".join(safe_roles))
    if meta.get("menu") is False:
        bits.append("menu=false")
    sub = meta.get("sub")
    if isinstance(sub, list) and sub:
        bits.append("sub=" + ",".join(_clip(item, 20) for item in sub if isinstance(item, str)))
    order = meta.get("order")
    if isinstance(order, int | float) and not isinstance(order, bool):
        bits.append(f"order={order}")
    return " ".join(bits)


def _page_route(rel_http: str) -> str | None:
    """# 由 http/ 下相对路径推导页面路由。Derive a page route from a file under http/."""
    if not rel_http.endswith(".py") or rel_http.split("/")[-1].startswith("_"):
        return None
    stem = rel_http[:-3]
    if stem == "index":
        return "/"
    if stem.endswith("/index"):
        return "/" + stem[: -len("/index")]
    return "/" + stem


def _api_route(rel_http: str) -> str | None:
    """# 由 http/api/ 下相对路径推导 API 路由。Derive an API route from a file under http/api/."""
    if not rel_http.startswith("api/") or not rel_http.endswith(".py"):
        return None
    stem = rel_http[len("api/") : -3]
    if stem.endswith("/index"):
        stem = stem[: -len("/index")]
    if stem == "index":
        return "/api"
    return "/api/" + stem


def _project_routes(root: Path, pid: str) -> tuple[list[tuple[str, str, str]], list[str]]:
    """# 扫描项目 http/ 下的页面与 API 路由。Scan page and API routes of a project."""
    http_dir = root / "project" / pid / "http"
    pages: list[tuple[str, str, str]] = []
    apis: list[str] = []
    if http_dir.is_symlink() or not http_dir.is_dir():
        return pages, apis
    for dirpath, dirnames, filenames in os.walk(http_dir, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in HARD_EXCLUDED_DIRS and not (current / name).is_symlink()
        )
        for fname in sorted(filenames):
            if not fname.endswith(".py") or fname.startswith("."):
                continue
            fpath = current / fname
            if fpath.is_symlink():
                continue
            rel_http = fpath.relative_to(http_dir).as_posix()
            if rel_http.startswith("static/"):
                continue
            if rel_http.startswith("api/"):
                route = _api_route(rel_http)
                if route:
                    apis.append(route)
                continue
            route = _page_route(rel_http)
            if route is None:
                continue
            meta = _page_metadata(fpath)
            pages.append((route, f"project/{pid}/http/{rel_http}", _page_meta_text(meta)))
    pages.sort(key=lambda item: item[0])
    apis.sort()
    return pages, apis


def _load_project_config(root: Path, pid: str) -> dict[str, Any] | None:
    """# 安全读取项目 config.json（仅返回字典，不外泄 settings）。Read project config safely."""
    path = root / "project" / pid / "config.json"
    if path.is_symlink() or not path.is_file():
        return None
    resolved = path.resolve(strict=True)
    if not _within(resolved, root):
        return None
    try:
        if resolved.stat().st_size > MAX_PROJECT_CONFIG_BYTES:
            return None
        data = json.loads(resolved.read_text(encoding="utf-8"))
    except OSError, ValueError, UnicodeDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _config_summary(config: dict[str, Any]) -> str:
    """# 渲染项目配置的 allowlist 字段。Render allowlisted project config fields."""
    bits: list[str] = []
    name = config.get("name")
    if isinstance(name, str) and name:
        bits.append(f"name={_clip(name, 80)}")
    enabled = config.get("enabled")
    if isinstance(enabled, bool):
        bits.append(f"enabled={str(enabled).lower()}")
    entry = config.get("entry")
    if isinstance(entry, dict):
        module = entry.get("module")
        cls = entry.get("class")
        if isinstance(module, str) and isinstance(cls, str):
            bits.append(f"entry={_clip(module, 40)}:{_clip(cls, 40)}")
    version = config.get("version")
    if isinstance(version, str) and version:
        bits.append(f"version={_clip(version, 20)}")
    description = config.get("description")
    if isinstance(description, str) and description:
        bits.append(f"description={_clip(description, 120)}")
    return " ".join(bits) if bits else "(no allowlisted fields)"


# ---------- file rendering ----------


def _load_text(rel: str, resolved: Path, *, max_bytes: int = MAX_READ_BYTES) -> tuple[str, int]:
    """# 读取 UTF-8 文本并校验大小/二进制。Load UTF-8 text with size and binary checks."""
    try:
        size = resolved.stat().st_size
    except OSError as exc:
        raise ToolError("not_found", f"cannot stat file: {rel}") from exc
    if size > max_bytes:
        raise ToolError(
            "too_large", f"file is too large ({size} bytes > {max_bytes} byte limit): {rel}"
        )
    try:
        data = resolved.read_bytes()
    except OSError as exc:
        raise ToolError("not_found", f"cannot read file: {rel}") from exc
    if len(data) > max_bytes:
        raise ToolError(
            "too_large", f"file is too large ({len(data)} bytes > {max_bytes} byte limit): {rel}"
        )
    if b"\x00" in data:
        raise ToolError("binary_file", f"binary files are not supported: {rel}")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ToolError("binary_file", f"file is not valid UTF-8 text: {rel}") from exc
    return text, len(data)


def _render_file(
    rel: str, text: str, size: int, start_line: int, line_count: int, numbers: bool
) -> str:
    """# 渲染带行号/分页的文件内容。Render file content with line numbers and pagination."""
    lines = text.splitlines()
    total = len(lines)
    if total == 0:
        return f"File: {rel} (0 lines, {size} bytes)\n(empty file)"
    if start_line > total:
        return (
            f"File: {rel} ({total} lines, {size} bytes)\n"
            f"(start_line {start_line} is beyond the end of file)"
        )
    end = min(total, start_line + line_count - 1)
    selected = lines[start_line - 1 : end]
    if numbers:
        width = len(str(end))
        rendered = [
            f"{str(start_line + idx).rjust(width)}\t{line}" for idx, line in enumerate(selected)
        ]
    else:
        rendered = list(selected)
    output = f"File: {rel} ({total} lines, {size} bytes)\n" + "\n".join(rendered)
    notes: list[str] = []
    if end < total:
        notes.append(
            f"showing lines {start_line}-{end} of {total}; use start_line/line_count to read more"
        )
    truncated = False
    if len(output) > MAX_READ_OUTPUT_CHARS:
        output = output[:MAX_READ_OUTPUT_CHARS]
        truncated = True
    if truncated:
        notes.append(
            f"output truncated at {MAX_READ_OUTPUT_CHARS} chars; narrow with start_line/line_count"
        )
    if notes:
        output += "\n\n[" + "; ".join(notes) + "]"
    return output


# ---------- check helpers ----------


def _check_env() -> dict[str, str]:
    """# 构造最小检查环境（防止密钥/无关环境泄漏）。Build a minimal, scrubbed check env."""
    keep = (
        "PATH",
        "HOME",
        "USERPROFILE",
        "SYSTEMROOT",
        "COMSPEC",
        "PATHEXT",
        "TMPDIR",
        "TEMP",
        "TMP",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
    )
    env = {key: os.environ[key] for key in keep if os.environ.get(key)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["NO_COLOR"] = "1"
    return env


def _find_executable(name: str, root: Path) -> str | None:
    """# 定位 allowlist 工具的可执行文件。Locate an allowlisted executable."""
    env_key = {"ruff": "H2CODE_RUFF", "node": "H2CODE_NODE"}.get(name, "")
    if env_key:
        explicit = os.environ.get(env_key, "").strip()
        if explicit:
            candidate = Path(explicit).expanduser()
            if candidate.is_file():
                return str(candidate)
    exe = name + (".exe" if os.name == "nt" else "")
    candidates = [
        Path(sys.executable).parent / exe,
        root / ".venv" / "bin" / exe,
        Path(sys.base_prefix) / "bin" / exe,
        Path(sys.base_prefix) / "Scripts" / exe,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return shutil.which(name)


def _run_command(
    argv: list[str], *, cwd: Path, timeout: int
) -> tuple[int | None, str, str, bool, float]:
    """# 以 argv 列表运行固定命令（无 shell），返回退出码/输出/超时/耗时。Run a fixed argv."""
    started = time.monotonic()
    try:
        proc = subprocess.run(
            argv,
            cwd=str(cwd),
            env=_check_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return (
            proc.returncode,
            proc.stdout or "",
            proc.stderr or "",
            False,
            time.monotonic() - started,
        )
    except subprocess.TimeoutExpired as exc:
        raw_out = exc.stdout or ""
        raw_err = exc.stderr or ""
        stdout = raw_out.decode("utf-8", "replace") if isinstance(raw_out, bytes) else raw_out
        stderr = raw_err.decode("utf-8", "replace") if isinstance(raw_err, bytes) else raw_err
        return None, stdout, stderr, True, time.monotonic() - started
    except OSError as exc:
        raise ToolError("tool_unavailable", f"failed to run {Path(argv[0]).name}: {exc}") from exc


def _format_check_output(
    label: str,
    command: str,
    exit_code: int | None,
    timed_out: bool,
    duration: float,
    stdout: str,
    stderr: str,
) -> str:
    """# 格式化检查结果（退出码、耗时、截断输出）。Format a check result."""
    lines = [f"Check: {label}", f"Command: {command}"]
    if timed_out:
        lines.append("Exit code: timeout (process killed)")
    else:
        lines.append(f"Exit code: {exit_code}")
    lines.append(f"Duration: {duration:.2f}s")
    parts: list[str] = []
    out = stdout.strip("\n")
    err = stderr.strip("\n")
    if out:
        parts.append("--- stdout ---\n" + out)
    if err:
        parts.append("--- stderr ---\n" + err)
    if not parts:
        parts.append("(no output)")
    body = "\n".join(parts)
    if len(body) > MAX_CHECK_OUTPUT_CHARS:
        keep_head = MAX_CHECK_OUTPUT_CHARS // 2
        keep_tail = MAX_CHECK_OUTPUT_CHARS - keep_head
        omitted = len(body) - MAX_CHECK_OUTPUT_CHARS
        body = (
            body[:keep_head]
            + f"\n[... {omitted} chars truncated at {MAX_CHECK_OUTPUT_CHARS} ...]\n"
            + body[-keep_tail:]
        )
    lines.append(body)
    return "\n".join(lines)


def _command_label(argv: list[str]) -> str:
    """# 生成可展示的命令摘要（隐藏解释器绝对路径）。Build a safe display label for argv."""
    if not argv:
        return ""
    first = Path(argv[0]).name
    if first.startswith("python"):
        first = "python"
    return " ".join([first, *argv[1:]])


# ---------- scaffold templates ----------

PROJECT_ENTRY_TEMPLATE = '''"""
# __TITLE__ 项目入口 / __TITLE__ project entry

入口只声明 servers；端口默认 0（系统分配），不要占用 sys 的 5888。页面/API 修改热加载；
入口或 config.json 修改由 watcher 重载项目或执行 init.py reload __NAME__。
The entry only declares servers; port 0 lets the runtime assign one (never use sys port 5888).
Entry/config changes reload via the watcher or init.py reload __NAME__.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.server import HttpServer


class __PASCAL__:
    """# __TITLE__ 项目入口。__TITLE__ project entry."""

    def __init__(self, ctx: Any, **kwargs: Any) -> None:
        """# 声明 HTTP 服务器。Declare the HTTP server."""
        self.ctx = ctx
        self.servers: list[Any] = [
            HttpServer("http", host="0.0.0.0", port=0, root="http", static="/static/"),
        ]
'''

PROJECT_404_TEMPLATE = '''"""
# __TITLE__ 共享壳 404 / __TITLE__ shared-shell 404

未命中页面时由核心调用；转交 sys/http/404，复用本项目菜单、角色与账号状态。
Called by the core on a missing page; delegates to sys/http/404 (project menu/roles/account).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


async def handler(ctx: Any, request: Any) -> Any:
    """# 转交 sys 的共享壳 404。Delegate to the shared sys 404 page."""
    shared = ctx.module.load_module("sys/http/404")
    return await shared.handler(ctx, request)
'''

PROJECT_LOGIN_TEMPLATE = '''"""
# __TITLE__ 登录页 / __TITLE__ login page

复用 sys 登录页（settings.ui.local_auth 默认 false）：302 到 sys 登录；如需本地登录页，
参考 project/example/http/login.py 并把 config.json 的 settings.ui.local_auth 设为 true。
Redirects to the sys login page (local_auth defaults to false); copy project/example/http/login.py
for a local login page and set settings.ui.local_auth=true.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error
from h2code.server import Response

PAGE = {"name": "登录", "icon": "login", "menu": False}


async def handler(ctx: Any, request: Any) -> Any:
    """# 302 到 sys 登录页。Redirect to the sys login page."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    frame = ctx.module.load_module("sys/admin/frame")
    return Response.redirect(frame.login_url(ctx, request, target="/"), status=302)
'''

PROJECT_LOGOUT_TEMPLATE = '''"""
# __TITLE__ 退出登录 / __TITLE__ logout

转交 sys/http/logout：清理会话与 Cookie 后回登录页（复用 sys 统一退出实现）。
Delegates to sys/http/logout: clears the session/cookie and returns to the login page.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any


async def handler(ctx: Any, request: Any) -> Any:
    """# 转交 sys 退出登录。Delegate logout to sys."""
    shared = ctx.module.load_module("sys/http/logout")
    return await shared.handler(ctx, request)
'''

PROJECT_ACCOUNT_TEMPLATE = '''"""
# __TITLE__ 账户页 / __TITLE__ account page

复用 sys 账户页：302 到 sys 账户（资料/改密/账号管理都在 sys）。
Redirects to the sys account page (profile/password/account management stay in sys).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error
from h2code.server import Response

PAGE = {"name": "账户", "icon": "user", "order": 900}


async def handler(ctx: Any, request: Any) -> Any:
    """# 302 到 sys 账户页。Redirect to the sys account page."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    frame = ctx.module.load_module("sys/admin/frame")
    return Response.redirect(frame.account_url(ctx, request), status=302)
'''

PROJECT_INDEX_TEMPLATE = '''"""
# __TITLE__ 首页 / __TITLE__ home page

GET /：首页。使用 sys/admin/ui 分层组件；页面经 ctx.module 热加载。
GET /: home page using the layered sys/admin/ui components; pages hot-reload via ctx.module.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {"name": "首页", "icon": "home", "order": 0}


def _content(ctx: Any, request: Any) -> str:
    """# 生成首页内容。Build the home page content."""
    ui = ctx.module.load_module("sys/admin/ui")
    return ui.stack(
        ui.page_header("__TITLE__", subtitle="__SUBTITLE__", icon_name="home"),
        ui.card(ui.text("把业务内容放在这里；动态文本用组件/kv/table 自动转义。"), title="概览"),
        gap="lg",
    )


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 GET /。Handle GET /."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    page = ctx.module.load_module("sys/admin/page")
    return page.render(ctx, request, PAGE, _content)
'''

PROJECT_REQUIREMENTS_TEMPLATE = '''# __TITLE__ 项目依赖（project/__NAME__/requirements.txt）
# 规则：项目内如果含有依赖库，必须写在这里（锁定实跑版本；必要时平台 marker）。
# 根 requirements.txt 只聚合 h2code 官方核心 + example + sys；非官方项目不需要写入根文件。
# install.py 会自动扫描 project/*/requirements.txt 并安装；--sync-root 只维护官方聚合。
# tests/unit/test_docs.py 会校验每个项目的 requirements.txt 与官方聚合范围。
# 无第三方 pip 依赖时保留本注释文件即可；install.py 会自动扫描本文件（只装当前存在/指定的项目）。
# 非 pip 依赖（Node/pnpm/Chrome 等）写在注释/项目 README，不要写成 pip 包。
# 示例：httpx==0.28.1
'''

PROJECT_README_TEMPLATE = '''# __TITLE__（project/__NAME__）

> 作者 / Author：Schear.kai <Schear.kai@gmail.com>；许可：Apache License 2.0（[LICENSE](LICENSE)）。
> 先写文档再开发：本文件是项目长期说明；同步维护 requirements.txt、LICENSE/NOTICE/OPEN_SOURCE.md 与测试。

## 定位与入口

- 项目 ID：`__NAME__`；入口 `project/__NAME__/__NAME__.py`；默认端口由 `config.json` / 入口声明（不要占用 sys 的 5888）。
- 页面：`/`（首页）；登录/退出/账户/404 复用 sys（或按需参考 example 本地登录）；
  新页面放 `http/`，API 放 `http/api/`，静态资源放 `http/static/`。

## 依赖与安装

- 项目第三方 pip 依赖只写 `project/__NAME__/requirements.txt`（无依赖保留注释）；
  不需要写入根 `requirements.txt`（根文件只聚合官方核心 + example + sys）；
  `install.py` 会自动扫描当前 `project/*` 并安装。
- 安装：`python3 install.py __NAME__`（核心 + 本项目；Windows `py -3.14 install.py __NAME__`）；
  全项目机器 `python3 install.py`；测试工具加 `--dev`。不需要 `.venv`。
- 新增/升级依赖必须同步项目 requirements、项目 NOTICE/OPEN_SOURCE/THIRD_PARTY_LICENSES、
  文档与测试；根 NOTICE 只记录 h2code 官方项目 example/sys；
  规则见 [docs/project/README.md §0.1](../../docs/project/README.md)。

## 开源文件

- 本项目采用 Apache-2.0：`LICENSE`、`NOTICE`、`OPEN_SOURCE.md` 已随骨架生成；
  引入第三方代码/模型/素材/协议实现时更新本项目 OPEN_SOURCE/NOTICE 与许可文本
  （`THIRD_PARTY_LICENSES/` 或 vendor 目录）；根 NOTICE 只记录 h2code 官方项目 example/sys。

## 运行与测试

- 启动（仓库根）：`python3 init.py`（Windows `py -3.14 init.py`）；
  状态 `python3 init.py status`；重载 `python3 init.py reload __NAME__`。
- 测试：在 `tests/unit/` 增加本项目测试，并跑 `python3 -m pytest tests/unit -q`（含 `test_docs.py` 项目骨架/开源/依赖校验）。
'''

PROJECT_NOTICE_TEMPLATE = '''h2code · __TITLE__ (project/__NAME__)
Copyright 2026 Schear.kai <Schear.kai@gmail.com>

Licensed under the Apache License, Version 2.0. See LICENSE for the full text and
project/__NAME__/OPEN_SOURCE.md for the open-source / derivative-work statement.

Third-party / upstream attributions:
- (none yet — when adding third-party code/assets/models/protocols, list them here and in
  OPEN_SOURCE.md; runtime pip dependencies are recorded in requirements.txt, this project's
  OPEN_SOURCE.md and THIRD_PARTY_LICENSES)

The repository root NOTICE records only the official h2code projects; keep this project's
third-party notices in this directory.
'''

PROJECT_OPEN_SOURCE_TEMPLATE = '''# __TITLE__ · 开源与二次改动声明 / Open-source & Derivative Works Statement

- 项目 / Project：h2code · __TITLE__（project/__NAME__）
- 作者 / Author：Schear.kai <Schear.kai@gmail.com>
- 版权 / Copyright：Copyright 2026 Schear.kai
- 许可 / License：Apache License 2.0（全文见 [LICENSE](LICENSE)）
- 声明日期：YYYY-MM-DD（创建时填写）

## 1. 本项目自有部分

除第 2 节列出的第三方/上游内容外，project/__NAME__ 下的全部代码、页面、静态资源、测试与文档均为 Schear.kai 原创，采用 Apache-2.0。

## 2. 第三方 GitHub 开源组件 / 二次改动清单

| 组件 | 上游 GitHub | 许可 | 本仓库位置 | 版本/来源 | 是否含二次改动 | 本地改动与说明 | 许可文件 |
|---|---|---|---|---|---|---|---|
| （暂无；引入 GitHub/第三方代码、模型、素材或协议实现时在此登记，并保留上游许可文本） | https://github.com/ | — | — | — | — | — | — |

## 3. 运行期依赖

pip 依赖见 requirements.txt；不随仓库分发的运行期依赖在本项目 NOTICE/THIRD_PARTY_LICENSES 登记。
根 NOTICE 只记录 h2code 官方项目 example/sys。

## 4. 维护规则

1. 先确认上游许可与 Apache-2.0 兼容；保留上游版权、许可文本与文件头，不删除/改写。
2. 同步更新本文件、NOTICE、根 NOTICE、vendor/README 或 THIRD_PARTY_LICENSES、requirements 与
   tests/unit/test_docs.py。
3. 作者/版权统一：Schear.kai <Schear.kai@gmail.com>。
'''

PAGE_TEMPLATE = '''"""
# __TITLE__ 页面 / __TITLE__ page

路由 __ROUTE__：由 project/__PROJECT__/http/__NAME__.py 自动生成菜单/面包屑。
Route __ROUTE__: menu and breadcrumb are auto-generated from the page file.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from h2code.error import H2Error

PAGE = {
    "name": __TITLE_LIT__,
    "icon": "dashboard",
    "order": 10,
    # "roles": ["system", "admin"],  # 精确匹配；省略 = 四角色可见
    # "sub": ["child"],  # 子菜单需同目录 <name>/index.py
}


def _content(ctx: Any, request: Any) -> str:
    """# 生成页面内容。Build the page content."""
    ui = ctx.module.load_module("sys/admin/ui")
    return ui.stack(
        ui.page_header(__TITLE_LIT__, subtitle="__SUBTITLE__", icon_name="dashboard"),
        ui.card(ui.text("页面只做组件组装与传数据；数据/文件/密码逻辑放服务或 API。"), title="内容"),
        gap="lg",
    )


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理页面请求。Handle the page request."""
    if request.method not in {"GET", "HEAD"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    page = ctx.module.load_module("sys/admin/page")
    return page.render(ctx, request, PAGE, _content)
'''

API_TEMPLATE = '''"""
# __TITLE__ API / __TITLE__ API

__ROUTE__（JSON API；不进菜单）。鉴权复用 sys/admin/access；写请求必须做同源校验与服务端角色校验。
__ROUTE__ (JSON API, not in menus). Authenticate via sys/admin/access; writes require a
same-origin check and server-side role checks.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from h2code.error import H2Error
from h2code.server import Response

_HEADERS = {"cache-control": "no-store"}


def _same_origin(request: Any) -> bool:
    """# 写请求同源校验（Origin/Host + Sec-Fetch-Site）。Same-origin check for writes."""
    site = request.header("sec-fetch-site")
    if site and site.lower() == "cross-site":
        return False
    origin = request.header("origin")
    host = request.header("host")
    if origin and host:
        try:
            parsed = urlparse(origin)
        except ValueError:
            return False
        if parsed.netloc and parsed.netloc.lower() != host.lower():
            return False
    return True


def _fail(code: str, message: str, status: int) -> Response:
    """# 统一错误 JSON。Unified error JSON."""
    payload = {"ok": False, "code": code, "message": message}
    return Response.json(payload, status=status, headers=_HEADERS)


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 __ROUTE__。Handle __ROUTE__."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    access = ctx.module.load_module("sys/admin/access")
    user, _token = access.require_api(ctx, request)
    if request.method == "POST":
        if not _same_origin(request):
            return _fail("H2-7108", "跨站请求被拒绝", 403)
        try:
            body = request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return _fail("H2-7003", "请求体必须是 JSON 对象", 400)
        return Response.json({"ok": True, "user": user, "echo": body}, headers=_HEADERS)
    return Response.json({"ok": True, "user": user}, headers=_HEADERS)
'''


def _default_title(name: str) -> str:
    """# 由 name 生成默认显示标题。Derive a default title from a name."""
    return " ".join(part.capitalize() for part in re.split(r"[_-]", name) if part)


def _pascal_name(name: str) -> str:
    """# 由项目 id 生成入口类名。Derive a PascalCase entry class name."""
    return "".join(part.capitalize() for part in re.split(r"[_-]", name) if part) or "Project"


def _fill(template: str, mapping: dict[str, str]) -> str:
    """# 替换模板占位符。Replace template placeholders."""
    text = template
    for key, value in mapping.items():
        text = text.replace(key, value)
    return text


# ---------- project lifecycle control (internal runtime control channel) ----------

PROJECT_CONTROL_ACTIONS = ("status", "reload", "start", "stop")
PROJECT_CONTROL_TIMEOUT = 20.0
PROJECT_CONTROL_MAX_TIMEOUT = 30.0
PROJECT_TERMINAL = {
    "reload": {"RUNNING", "FAILED"},
    "start": {"RUNNING", "FAILED"},
    "stop": {"STOPPED", "FAILED"},
}
PROJECT_BLOCK_STATES = {"STOPPED", "FAILED", "DISABLED"}


def _read_json_object(path: Path) -> dict[str, Any] | None:
    """# 读取 JSON 对象（失败返回 None）。Read a JSON object; None on failure."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    return raw if isinstance(raw, dict) else None


def _pid_alive(pid: Any) -> bool:
    """# 判断 PID 是否存活（Windows 用 OpenProcess；不可用 os.kill(pid, 0)）。Best-effort liveness check.

    Windows 的 os.kill(pid, 0) 等价于 CTRL_C_EVENT=0：会向控制台发送 Ctrl+C（可能停止同控制台的
    runtime）而非探测存活；这里改用 OpenProcess+GetExitCodeProcess。POSIX 仍用 kill 0。
    """
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        try:
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            handle = kernel32.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return False
            try:
                code = ctypes.c_ulong()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                return int(code.value) == 259
            finally:
                kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001 - platform probe failure
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _runtime_snapshot(root: Path) -> dict[str, Any]:
    """# 读取 runtime/项目运行态快照（仅安全字段）。Read runtime/project status snapshot."""
    lock = _read_json_object(root / "run" / "h2code.lock") or {}
    status = _read_json_object(root / "run" / "status.json") or {}
    pid = lock.get("pid") if isinstance(lock.get("pid"), int) else status.get("pid")
    alive = _pid_alive(pid)
    phase = str(status.get("phase") or ("RUNNING" if alive else "STOPPED"))
    if not alive:
        phase = "STOPPED"
    return {
        "running": bool(alive),
        "phase": phase,
        "pid": pid if isinstance(pid, int) else None,
        "instance_id": str(lock.get("instance_id") or status.get("instance_id") or ""),
        "root": str(root),
        "updated_at": status.get("updated_at")
        if isinstance(status.get("updated_at"), (int, float))
        else None,
    }


def _project_snapshot(root: Path, project_id: str | None = None) -> list[dict[str, Any]]:
    """# 读取项目运行态（白名单字段）。Read project states with allowlisted fields."""
    status = _read_json_object(root / "run" / "status.json") or {}
    runtime_projects = status.get("projects") if isinstance(status.get("projects"), dict) else {}
    ids: list[str] = []
    for raw_id in list(runtime_projects.keys()) + _project_ids(root):
        pid = str(raw_id or "")
        if pid and pid not in ids:
            ids.append(pid)
    if project_id is not None and project_id not in ids:
        ids.append(project_id)
    out: list[dict[str, Any]] = []
    for pid in ids:
        if project_id is not None and pid != project_id:
            continue
        raw = runtime_projects.get(pid) if isinstance(runtime_projects.get(pid), dict) else None
        if raw is None:
            raw = _read_json_object(root / "run" / "projects" / f"{pid}.json") or {}
        item: dict[str, Any] = {
            "id": pid,
            "state": str(raw.get("state") or "STOPPED"),
            "pid": raw.get("pid") if isinstance(raw.get("pid"), int) else None,
            "desired": bool(raw.get("desired", False)),
            "restarts": int(raw.get("restarts") or 0),
            "crashes": int(raw.get("crashes") or 0),
        }
        for key in ("started_at", "updated_at", "exit_code"):
            if raw.get(key) is not None:
                item[key] = raw[key]
        error = raw.get("error")
        if isinstance(error, dict) and error:
            item["error"] = {
                "code": str(error.get("code") or ""),
                "message": str(error.get("message") or "")[:300],
            }
        out.append(item)
    return out


def _project_exists(root: Path, pid: str) -> bool:
    base = root / "project" / pid
    return base.is_dir() and not base.is_symlink()


def _submit_control_request(root: Path, action: str, project: str) -> str:
    """# 写入 runtime 内部控制请求（原子）。Submit internal run/control request."""
    control_dir = root / "run" / "control"
    control_dir.mkdir(parents=True, exist_ok=True)
    request_id = "req-mcp-" + secrets.token_hex(8)
    target = control_dir / (request_id + ".json")
    temp = control_dir / ("." + request_id + ".tmp")
    payload = {"id": request_id, "action": action, "project": project, "created_at": time.time()}
    temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, target)
    return request_id


def _wait_control_response(root: Path, request_id: str, deadline: float) -> dict[str, Any] | None:
    """# 等待 runtime 控制响应。Wait for the runtime control response."""
    response_path = root / "run" / "control" / "responses" / (request_id + ".json")
    while time.monotonic() < deadline:
        if response_path.is_file():
            raw = _read_json_object(response_path)
            if raw is not None:
                try:
                    response_path.unlink()
                except OSError:
                    pass
                return raw
        time.sleep(0.05)
    return None


def _wait_project_terminal(
    root: Path, action: str, project_id: str, pid_before: int | None, deadline: float
) -> dict[str, Any]:
    """# 等待项目进入终态（reload/start 需新 PID 或终态；stop 需 STOPPED）。Wait for terminal state."""
    terminal = PROJECT_TERMINAL.get(action, {"RUNNING", "FAILED", "STOPPED"})
    latest: dict[str, Any] = {}
    while True:
        items = _project_snapshot(root, project_id)
        latest = items[0] if items else {"id": project_id, "state": "STOPPED", "pid": None}
        state = str(latest.get("state") or "")
        pid = latest.get("pid") if isinstance(latest.get("pid"), int) else None
        if state in terminal:
            if action in {"reload", "start"}:
                if state == "FAILED" or pid is None or pid != pid_before or state == "RUNNING":
                    return latest
            else:
                return latest
        if time.monotonic() >= deadline:
            return latest
        time.sleep(0.08)


def project_status(root: Path, project: str | None = None) -> dict[str, Any]:
    """# 查询 runtime/项目运行态。Return runtime and project status."""
    runtime = _runtime_snapshot(root)
    wanted: str | None = None
    if project is not None and str(project).strip():
        wanted = _project_id(str(project).strip())
        if not _project_exists(root, wanted):
            raise ToolError("not_found", f"project does not exist: project/{wanted}")
    items = _project_snapshot(root, wanted)
    return {"ok": True, "runtime": runtime, "projects": items, "project": wanted}


def project_control(
    root: Path,
    action: str = "status",
    project: str = "",
    *,
    timeout: float = PROJECT_CONTROL_TIMEOUT,
) -> dict[str, Any]:
    """# 通过内部 run/control 通道控制项目生命周期。Control project lifecycle internally."""
    act = str(action or "status").strip().lower()
    if act not in PROJECT_CONTROL_ACTIONS:
        raise ToolError(
            "invalid_argument", "action must be one of: " + ", ".join(PROJECT_CONTROL_ACTIONS)
        )
    if act == "status":
        return project_status(root, project or None)
    raw_project = str(project or "").strip()
    if not raw_project:
        raise ToolError("invalid_argument", f"project is required for action {act}")
    if raw_project in {"*", "all"}:
        raise ToolError(
            "self_reload_blocked",
            "reload all from inside h2agent would reload h2agent itself; reload projects "
            "individually "
            "(e.g. sys, example) or use the h2agent system page",
        )
    pid = _project_id(raw_project)
    if not _project_exists(root, pid):
        raise ToolError("not_found", f"project does not exist: project/{pid}")
    if pid == "h2agent":
        raise ToolError(
            "self_reload_blocked",
            "the h2agent project cannot be reloaded/stopped from its own MCP server "
            "(the call would be "
            "terminated); use the h2agent 系统维护 page or project-control UI/API, which schedules the "
            "restart, or ask an admin",
        )
    runtime = _runtime_snapshot(root)
    if not runtime.get("running"):
        raise ToolError(
            "runtime_not_running", "h2code runtime is not running (no live run/h2code.lock)"
        )
    before_items = _project_snapshot(root, pid)
    before = before_items[0] if before_items else {}
    pid_before = before.get("pid") if isinstance(before.get("pid"), int) else None
    start_at = time.monotonic()
    limit = max(1.0, min(float(timeout or PROJECT_CONTROL_TIMEOUT), PROJECT_CONTROL_MAX_TIMEOUT))
    response_deadline = start_at + limit
    request_id = _submit_control_request(root, act, pid)
    response = _wait_control_response(root, request_id, response_deadline)
    final_deadline = start_at + min(limit + 6.0, 32.0)
    if response is None:
        final = _wait_project_terminal(
            root, act, pid, pid_before, min(time.monotonic() + 1.0, final_deadline)
        )
        result = {
            "ok": False,
            "action": act,
            "project": pid,
            "state": final.get("state"),
            "pid_before": pid_before,
            "pid_after": final.get("pid"),
            "runtime": _runtime_snapshot(root),
            "duration_ms": int((time.monotonic() - start_at) * 1000),
            "code": "H2-6001",
            "message": (
                "runtime did not answer the control request in time "
                "(reload may still be in progress)"
            ),
        }
        return result
    payload_ok = bool(response.get("ok"))
    error = response.get("error") if isinstance(response.get("error"), dict) else {}
    code = str(response.get("code") or error.get("code") or "")
    message = str(response.get("message") or error.get("message") or "")
    final = _wait_project_terminal(root, act, pid, pid_before, final_deadline)
    state = str(final.get("state") or response.get("state") or "")
    pid_after = final.get("pid") if isinstance(final.get("pid"), int) else None
    ok = (
        payload_ok and state not in {"FAILED", "STOPPED"}
        if act in {"reload", "start"}
        else payload_ok and state != "FAILED"
    )
    if act == "stop" and payload_ok and state in {"STOPPED", "FAILED", "DISABLED"}:
        ok = True
    if not ok:
        err = final.get("error") if isinstance(final.get("error"), dict) else {}
        code = code or str(err.get("code") or "H2-4002")
        message = message or str(err.get("message") or f"project {act} failed (state={state})")
    result: dict[str, Any] = {
        "ok": bool(ok),
        "action": act,
        "project": pid,
        "state": state,
        "pid_before": pid_before,
        "pid_after": pid_after,
        "runtime": _runtime_snapshot(root),
        "duration_ms": int((time.monotonic() - start_at) * 1000),
    }
    if code:
        result["code"] = code
    if message:
        result["message"] = message
    return result


def submit_control_request(root: Path, action: str, project: str) -> str:
    """# 供 h2agent API 异步自重启使用：只写请求不等待。Submit request without waiting."""
    act = str(action or "").strip().lower()
    if act not in {"reload", "start", "stop"}:
        raise ToolError("invalid_argument", "invalid action")
    pid = _project_id(str(project or "").strip())
    if not _project_exists(root, pid):
        raise ToolError("not_found", f"project does not exist: project/{pid}")
    runtime = _runtime_snapshot(root)
    if not runtime.get("running"):
        raise ToolError("runtime_not_running", "h2code runtime is not running")
    return _submit_control_request(root, act, pid)


# ---------- tool schemas ----------


def _tool_schemas() -> list[dict[str, Any]]:
    """# 返回 MCP tools/list 的工具定义。Return MCP tool schemas."""
    return [
        {
            "name": "h2code_overview",
            "description": (
                "Summarize h2code repo: projects (allowlisted config fields), pages/routes/APIs "
                "from project/*/http, and docs/project + docs/h2code listings. Read-only; never "
                "returns secrets, settings values or user data; output is length-limited."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {
                        "type": "string",
                        "description": "Optional project id (e.g. h2agent) or project/<id>.",
                    }
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "h2code_read",
            "description": (
                "Read an allowed UTF-8 text file in the repo. repo-relative paths only; rejects "
                ".. escapes, absolute paths, symlinks, .h2/.env*/secrets/configs/DBs/data/logs/run/"
                "backups/screenshots/node_modules/__pycache__; max 200 KB; numbered, paginated."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Repo-relative file path."},
                    "start_line": {"type": "integer", "minimum": 1, "default": 1},
                    "line_count": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_READ_LINES,
                        "default": DEFAULT_READ_LINES,
                    },
                    "with_line_numbers": {"type": "boolean", "default": True},
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        },
        {
            "name": "h2code_search",
            "description": (
                "Search repo text files with the same sensitive/runtime exclusions as h2code_read. "
                "Fixed-string or regex query, case-insensitive by default; max 200 results; skips "
                "binary/large files and enforces file/byte/time budgets; output is truncated."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Text or regex to search for."},
                    "path": {
                        "type": "string",
                        "description": "Optional repo-relative file or dir (default repo root).",
                        "default": ".",
                    },
                    "case_sensitive": {"type": "boolean", "default": False},
                    "regex": {"type": "boolean", "default": False},
                    "include": {
                        "type": "string",
                        "description": "Optional fnmatch glob on repo-relative path or filename.",
                    },
                    "max_results": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_SEARCH_RESULTS,
                        "default": DEFAULT_SEARCH_RESULTS,
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
        {
            "name": "h2code_docs",
            "description": (
                "List or read docs/project and docs/h2code Markdown docs (plus docs/README.md). "
                "action=list (default when path is omitted) or action=read; read accepts "
                "docs/project/README.md, project/README.md or UI_GUIDE.md style paths. For other "
                "files use h2code_read."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "read"]},
                    "path": {"type": "string", "description": "Doc path for action=read."},
                    "area": {
                        "type": "string",
                        "enum": ["all", "project", "h2code"],
                        "default": "all",
                    },
                    "start_line": {"type": "integer", "minimum": 1, "default": 1},
                    "line_count": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_READ_LINES,
                        "default": DEFAULT_READ_LINES,
                    },
                    "with_line_numbers": {"type": "boolean", "default": True},
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "h2code_check",
            "description": (
                "Run one allowlisted read-only check: ruff-check, ruff-format, node-check (JS in "
                "project/<id>/http/static) or pytest (tests/unit only; fixed args; max 120s; "
                "output truncated). No arbitrary commands, flags or shell; timeouts are reported."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": ["ruff-check", "ruff-format", "node-check", "pytest"],
                    },
                    "project": {
                        "type": "string",
                        "description": "Project id for ruff targets / required for node-check.",
                    },
                    "paths": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "Optional targets: repo-relative paths for ruff; static .js files for "
                            "node-check; tests/unit paths or file::node ids for pytest."
                        ),
                    },
                    "expression": {
                        "type": "string",
                        "description": "Optional pytest -k expression (pytest only, max 200 chars)",
                    },
                    "timeout_seconds": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_CHECK_TIMEOUT,
                        "default": DEFAULT_CHECK_TIMEOUT,
                    },
                },
                "required": ["kind"],
                "additionalProperties": False,
            },
        },
        {
            "name": "h2code_scaffold",
            "description": (
                "Return skeleton template text for a new h2code project, page or API. Templates "
                "only: nothing is written. Create files with fs bash/write tools under "
                "h2agent-guard; core paths need system approval, tests and docs updates."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["project", "page", "api"]},
                    "name": {
                        "type": "string",
                        "description": "Project id, page name or API name ([a-z][a-z0-9_-]*).",
                    },
                    "project": {
                        "type": "string",
                        "description": "Existing project id (required for page/api templates).",
                    },
                    "title": {"type": "string", "description": "Optional 1-40 char display title."},
                },
                "required": ["kind", "name"],
                "additionalProperties": False,
            },
        },
        {
            "name": "h2code_project_control",
            "description": (
                "Inspect or control h2code project lifecycle through the runtime's INTERNAL "
                "control channel (run/control request handled in-process by the runtime "
                "supervisor; no shell, no init.py). Actions: status (runtime + project "
                "states/pids; optional project filter), reload, start, stop. Use this instead of "
                "bash for restarting/reloading projects such as sys or example. The h2agent "
                "project itself cannot be reloaded from inside its own MCP server; use the "
                "h2agent System page/API restart or ask an admin. Never exposes "
                "secrets or log contents."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["status", "reload", "start", "stop"],
                        "description": "Lifecycle action; defaults to status.",
                    },
                    "project": {
                        "type": "string",
                        "description": (
                            "Project id (sys, example, ...). Required for reload/start/stop; "
                            "optional filter for status. 'all'/'*' is rejected from this tool."
                        ),
                    },
                    "timeout_ms": {
                        "type": "integer",
                        "description": "Max wait for the runtime response (1000-30000).",
                        "minimum": 1000,
                        "maximum": 30000,
                    },
                },
                "additionalProperties": False,
            },
        },
    ]


TOOL_NAMES = frozenset(item["name"] for item in _tool_schemas())


# ---------- server ----------


class H2CodeDevServer:
    """# h2code-dev 工具实现。Implementation of the h2code-dev tools."""

    def __init__(self, root: Path | None, root_error: str = "") -> None:
        """# 保存仓库根（或错误信息）。Store the repository root or its error."""
        self.root = root
        self.root_error = root_error

    def _require_root(self) -> Path:
        """# 返回仓库根，不可用时抛出 ToolError。Return the repo root or raise ToolError."""
        if self.root is None:
            raise ToolError("invalid_root", self.root_error or "repository root is not available")
        return self.root

    def _existing_project(self, root: Path, raw: str) -> str:
        """# 校验项目存在并返回 id。Validate and return an existing project id."""
        pid = _project_id(raw)
        base = root / "project" / pid
        if base.is_symlink() or not base.is_dir():
            raise ToolError("not_found", f"project does not exist: project/{pid}")
        return pid

    def call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """# 执行工具并把错误映射为 isError 结果。Run a tool and map errors to isError."""
        try:
            text = self._dispatch(name, args)
            return _ok_result(text)
        except ToolError as exc:
            return _error_result(f"Error [{exc.code}]: {exc.message}")
        except Exception as exc:  # noqa: BLE001 - tool boundary must not crash the server
            return _error_result(f"Error [internal]: {type(exc).__name__}: {exc}")

    def _dispatch(self, name: str, args: dict[str, Any]) -> str:
        """# 按名称分发工具。Dispatch one tool by name."""
        if name == "h2code_overview":
            return self._tool_overview(args)
        if name == "h2code_read":
            return self._tool_read(args)
        if name == "h2code_search":
            return self._tool_search(args)
        if name == "h2code_docs":
            return self._tool_docs(args)
        if name == "h2code_check":
            return self._tool_check(args)
        if name == "h2code_scaffold":
            return self._tool_scaffold(args)
        if name == "h2code_project_control":
            return self._tool_project_control(args)
        raise ToolError("unknown_tool", f"unknown tool: {name}")

    # ---------- project lifecycle ----------

    def _tool_project_control(self, args: dict[str, Any]) -> str:
        """# 工具：通过内部 run/control 通道控制项目（无需命令）。Tool: internal project lifecycle."""
        _check_args(args, {"action", "project", "timeout_ms"}, tool="h2code_project_control")
        root = self._require_root()
        action = _str_arg(args, "action", default="status", max_len=16).strip().lower() or "status"
        raw_project = args.get("project")
        if raw_project is not None and not isinstance(raw_project, str):
            raise ToolError("invalid_argument", "project must be a string")
        project = (raw_project or "").strip()
        timeout_ms = _int_arg(args, "timeout_ms", default=20000, minimum=1000, maximum=30000)
        payload = project_control(root, action, project, timeout=timeout_ms / 1000.0)
        if action == "status":
            runtime = payload.get("runtime") or {}
            lines = [
                "runtime: "
                + str(runtime.get("phase") or "UNKNOWN")
                + ((" pid=" + str(runtime.get("pid"))) if runtime.get("pid") else "")
                + (" (running)" if runtime.get("running") else " (not running)")
            ]
            projects = payload.get("projects") or []
            if not projects:
                lines.append("projects: (none)")
            for item in projects:
                line = "- " + str(item.get("id")) + ": " + str(item.get("state") or "UNKNOWN")
                if item.get("pid"):
                    line += " pid=" + str(item.get("pid"))
                err = item.get("error") if isinstance(item.get("error"), dict) else {}
                if err:
                    line += (
                        " error=" + str(err.get("code") or "") + " " + str(err.get("message") or "")
                    )
                lines.append(line)
            lines.append(
                "internal control channel: run/control (no shell); h2agent self-reload "
                "is intentionally blocked here."
            )
            return chr(10).join(lines)
        ok = bool(payload.get("ok"))
        summary = (
            "ok="
            + ("true" if ok else "false")
            + " action="
            + str(payload.get("action") or action)
            + " project="
            + str(payload.get("project") or project)
            + " state="
            + str(payload.get("state") or "?")
            + " runtime="
            + str((payload.get("runtime") or {}).get("phase") or "?")
        )
        if payload.get("pid_before") is not None or payload.get("pid_after") is not None:
            summary += (
                " pid=" + str(payload.get("pid_before")) + "->" + str(payload.get("pid_after"))
            )
        summary += " duration_ms=" + str(payload.get("duration_ms") or 0)
        lines = [summary]
        if payload.get("code") or payload.get("message"):
            lines.append(
                "error: "
                + str(payload.get("code") or "control_failed")
                + " "
                + str(payload.get("message") or "")
            )
        lines.append("detail: " + json.dumps(payload, ensure_ascii=False, sort_keys=True))
        if not ok:
            raise ToolError(
                str(payload.get("code") or "control_failed"),
                lines[0] + ("; " + lines[1] if len(lines) > 1 else ""),
            )
        return chr(10).join(lines)

    # ---------- overview ----------

    def _tool_overview(self, args: dict[str, Any]) -> str:
        """# 工具：仓库/项目/路由/文档概览。Tool: repository/project/route/docs overview."""
        _check_args(args, {"project"}, tool="h2code_overview")
        root = self._require_root()
        only_raw = _str_arg(args, "project", default=None, max_len=64)
        projects = _project_ids(root)
        if only_raw is not None:
            only = _project_id(only_raw)
            if only not in projects:
                available = ", ".join(projects) or "(none)"
                raise ToolError("not_found", f"unknown project: {only}; available: {available}")
            projects = [only]
        lines: list[str] = ["# h2code overview", ""]
        top_dirs = [
            child.name + "/"
            for child in sorted(root.iterdir())
            if child.is_dir()
            and not child.is_symlink()
            and not _dir_excluded((child.name,))
            and child.name not in {"dist"}
        ]
        root_files = [
            name
            for name in ROOT_FILE_NAMES
            if (root / name).is_file() and not (root / name).is_symlink()
        ]
        lines.append("Top-level dirs: " + (", ".join(top_dirs) or "(none)"))
        lines.append("Root files: " + (", ".join(root_files) or "(none)"))
        lines.append("")
        if not projects:
            lines.append("No projects found under project/.")
        else:
            lines.append(f"## Projects ({len(projects)})")
        for pid in projects:
            config = _load_project_config(root, pid)
            lines.append("")
            lines.append(f"### {pid}")
            if config is None:
                lines.append("- config: missing or invalid JSON (project/<id>/config.json)")
            else:
                lines.append("- config: " + _config_summary(config))
            readme = root / "project" / pid / "README.md"
            lines.append(
                f"- README: {'project/' + pid + '/README.md' if readme.is_file() else 'none'}"
            )
            pages, apis = _project_routes(root, pid)
            if not pages and not apis:
                lines.append("- pages/apis: none found under http/")
            if pages:
                lines.append(f"- pages ({len(pages)}):")
                for route, rel, meta in pages[:40]:
                    short = rel.removeprefix(f"project/{pid}/")
                    suffix = f" {meta}" if meta else ""
                    lines.append(f"  - {route} ({short}){suffix}")
                if len(pages) > 40:
                    lines.append(f"  - ... {len(pages) - 40} more")
            if apis:
                lines.append(f"- apis ({len(apis)}):")
                for route in apis[:40]:
                    lines.append(f"  - {route}")
                if len(apis) > 40:
                    lines.append(f"  - ... {len(apis) - 40} more")
        doc_project = _doc_names(root, "docs/project")
        doc_h2code = _doc_names(root, "docs/h2code")
        readmes = _project_readmes(root)
        lines.append("")
        lines.append("## Docs")
        lines.append("- docs/project: " + (", ".join(doc_project) or "(none)"))
        h2code_shown = ", ".join(doc_h2code[:20])
        if len(doc_h2code) > 20:
            h2code_shown += f", ... ({len(doc_h2code)} total)"
        lines.append("- docs/h2code: " + (h2code_shown or "(none)"))
        lines.append("- project READMEs: " + (", ".join(readmes) or "(none)"))
        lines.append("")
        lines.append(
            "Next: h2code_docs for docs, h2code_read for content, h2code_search for text, "
            "h2code_check for allowlisted checks. Nothing here writes files."
        )
        output = "\n".join(lines)
        if len(output) > MAX_OVERVIEW_CHARS:
            output = output[:MAX_OVERVIEW_CHARS] + f"\n[truncated at {MAX_OVERVIEW_CHARS} chars]"
        return output

    # ---------- read ----------

    def _tool_read(self, args: dict[str, Any]) -> str:
        """# 工具：安全读取仓库文本文件。Tool: safe repo text file read."""
        allowed = {"path", "start_line", "line_count", "with_line_numbers"}
        _check_args(args, allowed, tool="h2code_read")
        root = self._require_root()
        raw_path = _str_arg(args, "path", required=True)
        start_line = _int_arg(args, "start_line", default=1, minimum=1, maximum=10_000_000)
        line_count = _int_arg(
            args, "line_count", default=DEFAULT_READ_LINES, minimum=1, maximum=MAX_READ_LINES
        )
        numbers = _bool_arg(args, "with_line_numbers", default=True)
        rel, resolved = _check_path(root, raw_path, kind="file")
        text, size = _load_text(rel, resolved)
        return _render_file(rel, text, size, start_line, line_count, numbers)

    # ---------- search ----------

    def _tool_search(self, args: dict[str, Any]) -> str:
        """# 工具：安全文本搜索。Tool: safe repo text search."""
        allowed = {"query", "path", "case_sensitive", "regex", "include", "max_results"}
        _check_args(args, allowed, tool="h2code_search")
        root = self._require_root()
        query = _str_arg(args, "query", required=True, max_len=MAX_QUERY_CHARS)
        raw_path = _str_arg(args, "path", default=".", max_len=MAX_PATH_CHARS) or "."
        case_sensitive = _bool_arg(args, "case_sensitive", default=False)
        use_regex = _bool_arg(args, "regex", default=False)
        include = _str_arg(args, "include", default=None, max_len=MAX_INCLUDE_CHARS)
        max_results = _int_arg(
            args,
            "max_results",
            default=DEFAULT_SEARCH_RESULTS,
            minimum=1,
            maximum=MAX_SEARCH_RESULTS,
        )
        if use_regex:
            flags = 0 if case_sensitive else re.IGNORECASE
            try:
                pattern = re.compile(query, flags)
            except re.error as exc:
                raise ToolError("invalid_regex", f"invalid regular expression: {exc}") from exc

            def match_line(line: str) -> bool:
                """# 判定单行是否匹配。Return whether one line matches."""
                return pattern.search(line) is not None

        else:
            needle = query if case_sensitive else query.lower()

            def match_line(line: str) -> bool:
                """# 判定单行是否包含固定字符串。Return whether one line contains the query."""
                return needle in (line if case_sensitive else line.lower())

        if raw_path == ".":
            start_rel = "."
            start = root
        else:
            start_rel, start = _check_path(root, raw_path)

        candidates: list[Path] = []
        if start.is_file():
            candidates.append(start)
        else:
            for dirpath, dirnames, filenames in os.walk(start, followlinks=False):
                current = Path(dirpath)
                rel_dir = current.relative_to(root).as_posix()
                dir_parts = tuple(part for part in rel_dir.split("/") if part and part != ".")
                dirnames[:] = sorted(
                    name
                    for name in dirnames
                    if not _dir_excluded(dir_parts + (name,)) and not (current / name).is_symlink()
                )
                for fname in sorted(filenames):
                    fpath = current / fname
                    if fpath.is_symlink() or not fpath.is_file():
                        continue
                    rel = fpath.relative_to(root).as_posix()
                    if _exclusion(tuple(rel.split("/"))) is not None:
                        continue
                    if include and not (
                        fnmatch.fnmatch(rel, include) or fnmatch.fnmatch(fname, include)
                    ):
                        continue
                    candidates.append(fpath)

        deadline = time.monotonic() + MAX_SEARCH_SECONDS
        scanned = 0
        skipped = 0
        total_bytes = 0
        results: list[str] = []
        hit_files: set[str] = set()
        truncated = False
        stop_reason = ""
        for fpath in candidates:
            if scanned >= MAX_SEARCH_FILES:
                stop_reason = f"file budget {MAX_SEARCH_FILES}"
                break
            if total_bytes >= MAX_SEARCH_TOTAL_BYTES:
                stop_reason = f"byte budget {MAX_SEARCH_TOTAL_BYTES}"
                break
            if time.monotonic() > deadline:
                stop_reason = f"time budget {MAX_SEARCH_SECONDS:.0f}s"
                break
            try:
                resolved = fpath.resolve(strict=True)
            except OSError:
                skipped += 1
                continue
            if not _within(resolved, root) or not resolved.is_file():
                skipped += 1
                continue
            try:
                size = resolved.stat().st_size
            except OSError:
                skipped += 1
                continue
            if size > MAX_SEARCH_FILE_BYTES:
                skipped += 1
                continue
            try:
                data = resolved.read_bytes()
            except OSError:
                skipped += 1
                continue
            if b"\x00" in data:
                skipped += 1
                continue
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                skipped += 1
                continue
            scanned += 1
            total_bytes += len(data)
            rel = fpath.relative_to(root).as_posix()
            for lineno, line in enumerate(text.splitlines(), 1):
                if not match_line(line):
                    continue
                if len(results) >= max_results:
                    truncated = True
                    break
                hit_files.add(rel)
                results.append(f"{rel}:{lineno}: {_clip_line(line)}")
            if truncated:
                break
        mode = "regex" if use_regex else "fixed"
        case = "case-sensitive" if case_sensitive else "case-insensitive"
        target = start_rel
        if include:
            target += f" (include={include})"
        lines = [
            f'Search: "{query}" ({mode}, {case}) in {target}',
            (
                f"Matches: {len(results)} shown in {len(hit_files)} file(s); "
                f"scanned {scanned} file(s), skipped {skipped} file(s)."
            ),
        ]
        if not results:
            lines.append("No matches found.")
        lines.extend(results)
        if truncated:
            lines.append(
                f"[Truncated at max_results={max_results}; narrow path/include or raise "
                f"max_results up to {MAX_SEARCH_RESULTS}.]"
            )
        if stop_reason:
            lines.append(f"[Scan stopped early ({stop_reason}); results may be incomplete.]")
        output = "\n".join(lines)
        if len(output) > MAX_SEARCH_OUTPUT_CHARS:
            output = (
                output[:MAX_SEARCH_OUTPUT_CHARS]
                + f"\n[output truncated at {MAX_SEARCH_OUTPUT_CHARS} chars]"
            )
        return output

    # ---------- docs ----------

    def _tool_docs(self, args: dict[str, Any]) -> str:
        """# 工具：列出/读取 docs/project 与 docs/h2code。Tool: list/read project docs."""
        allowed = {
            "action",
            "path",
            "area",
            "start_line",
            "line_count",
            "with_line_numbers",
        }
        _check_args(args, allowed, tool="h2code_docs")
        root = self._require_root()
        action = _str_arg(args, "action", default=None, max_len=16)
        path_arg = _str_arg(args, "path", default=None, max_len=MAX_PATH_CHARS)
        if action is None:
            action = "read" if path_arg is not None else "list"
        if action not in {"list", "read"}:
            raise ToolError("invalid_argument", "action must be 'list' or 'read'")
        if action == "list":
            extra = [key for key in ("path", "start_line", "line_count") if key in args]
            if extra:
                raise ToolError(
                    "invalid_argument",
                    f"action=list does not accept: {', '.join(sorted(extra))}",
                )
            area = _str_arg(args, "area", default="all", max_len=16) or "all"
            if area not in {"all", "project", "h2code"}:
                raise ToolError("invalid_argument", "area must be 'all', 'project' or 'h2code'")
            return self._docs_list(root, area)
        if "area" in args:
            raise ToolError("invalid_argument", "area is only valid for action=list")
        if path_arg is None:
            raise ToolError("invalid_argument", "action=read requires path")
        start_line = _int_arg(args, "start_line", default=1, minimum=1, maximum=10_000_000)
        line_count = _int_arg(
            args, "line_count", default=DEFAULT_READ_LINES, minimum=1, maximum=MAX_READ_LINES
        )
        numbers = _bool_arg(args, "with_line_numbers", default=True)
        raw = path_arg.strip()
        normalized = raw.replace("\\", "/")
        if normalized.startswith("docs/"):
            candidates = [normalized]
        else:
            candidates = [
                f"docs/project/{normalized}",
                f"docs/h2code/{normalized}",
                f"docs/{normalized}",
            ]
        last_error: ToolError | None = None
        for candidate in candidates:
            try:
                rel, resolved = _check_path(root, candidate, kind="file")
            except ToolError as exc:
                if exc.code == "not_found":
                    last_error = exc
                    continue
                raise
            if not _is_doc_path(rel):
                raise ToolError(
                    "invalid_argument",
                    "h2code_docs only reads docs/project/*.md, docs/h2code/*.md or docs/README.md; "
                    "use h2code_read for other files",
                )
            if resolved.suffix.lower() != ".md":
                raise ToolError("invalid_argument", f"h2code_docs only reads Markdown docs: {rel}")
            text, size = _load_text(rel, resolved)
            return _render_file(rel, text, size, start_line, line_count, numbers)
        tried = ", ".join(candidates)
        raise ToolError("not_found", f"docs file not found: {raw} (tried: {tried})") from last_error

    def _docs_list(self, root: Path, area: str) -> str:
        """# 列出 docs/project 与 docs/h2code。List docs in the two docs folders."""
        lines = ["# h2code docs", ""]
        for label, folder in (("project", "docs/project"), ("h2code", "docs/h2code")):
            if area not in {"all", label}:
                continue
            base = root / folder
            entries: list[str] = []
            if not base.is_symlink() and base.is_dir():
                for item in sorted(base.iterdir()):
                    if item.is_symlink() or not item.is_file() or item.suffix.lower() != ".md":
                        continue
                    title, count = _doc_title_and_lines(item)
                    size = item.stat().st_size
                    suffix = f" — {title}" if title else ""
                    entries.append(f"- {folder}/{item.name}{suffix} ({count} lines, {size} bytes)")
            lines.append(f"## {folder} ({len(entries)} files)")
            lines.extend(entries or ["- (none)"])
            lines.append("")
        index = root / "docs" / "README.md"
        if index.is_file() and not index.is_symlink():
            lines.append("- docs/README.md (docs index; readable via action=read)")
        lines.append(
            "Note: docs/project is fixed to 4 files (README, SYS, EXAMPLE, UI_GUIDE); do not add "
            "new docs there. Read with action=read, path=docs/project/README.md (or "
            "project/README.md / UI_GUIDE.md shorthand)."
        )
        output = "\n".join(lines)
        if len(output) > MAX_DOCS_LIST_CHARS:
            output = output[:MAX_DOCS_LIST_CHARS] + f"\n[truncated at {MAX_DOCS_LIST_CHARS} chars]"
        return output

    # ---------- check ----------

    def _tool_check(self, args: dict[str, Any]) -> str:
        """# 工具：仅 allowlist 检查。Tool: allowlisted checks only."""
        allowed = {"kind", "project", "paths", "expression", "timeout_seconds"}
        _check_args(args, allowed, tool="h2code_check")
        root = self._require_root()
        kind = _str_arg(args, "kind", required=True, max_len=32) or ""
        if kind not in {"ruff-check", "ruff-format", "node-check", "pytest"}:
            raise ToolError(
                "invalid_argument",
                "kind must be one of: ruff-check, ruff-format, node-check, pytest",
            )
        project_raw = _str_arg(args, "project", default=None, max_len=64)
        paths = _list_arg(args, "paths", max_items=MAX_NODE_FILES, max_len=240)
        expression = _str_arg(args, "expression", default=None, max_len=MAX_QUERY_CHARS)
        timeout = _int_arg(
            args,
            "timeout_seconds",
            default=DEFAULT_CHECK_TIMEOUT,
            minimum=1,
            maximum=MAX_CHECK_TIMEOUT,
        )
        if kind == "pytest":
            if project_raw is not None:
                raise ToolError("invalid_argument", "project is not valid for pytest")
            raw_targets = paths or ["tests/unit"]
            if len(raw_targets) > MAX_PYTEST_PATHS:
                raise ToolError(
                    "invalid_argument", f"pytest accepts at most {MAX_PYTEST_PATHS} paths"
                )
            return self._check_pytest(root, raw_targets, expression, timeout)
        if expression is not None:
            raise ToolError("invalid_argument", "expression is only valid for pytest")
        if kind == "node-check":
            if project_raw is None:
                raise ToolError("invalid_argument", "node-check requires project")
            project = self._existing_project(root, project_raw)
            return self._check_node(root, project, paths, timeout)
        project = self._existing_project(root, project_raw) if project_raw is not None else None
        return self._check_ruff(root, kind, project, paths, timeout)

    def _ruff_targets(self, root: Path, project: str | None, paths: list[str] | None) -> list[str]:
        """# 校验 ruff 目标路径。Validate ruff target paths."""
        targets: list[str] = []
        if paths:
            for raw in paths:
                rel, resolved = _check_path(root, raw)
                if project is not None:
                    prefix = f"project/{project}/"
                    if rel != f"project/{project}" and not rel.startswith(prefix):
                        raise ToolError(
                            "invalid_argument", f"path is outside project {project}: {rel}"
                        )
                if resolved.is_file() and resolved.suffix != ".py":
                    raise ToolError(
                        "invalid_argument", f"ruff target must be a .py file or directory: {rel}"
                    )
                targets.append(rel)
            return targets
        if project is not None:
            return [f"project/{project}"]
        return ["."]

    def _check_ruff(
        self, root: Path, kind: str, project: str | None, paths: list[str] | None, timeout: int
    ) -> str:
        """# 运行 ruff check / ruff format --check。Run allowlisted ruff checks."""
        ruff = _find_executable("ruff", root)
        if ruff is None:
            raise ToolError(
                "tool_unavailable",
                "ruff executable not found; install ruff>=0.17 or set H2CODE_RUFF",
            )
        targets = self._ruff_targets(root, project, paths)
        if kind == "ruff-check":
            argv = [ruff, "check", "--no-cache", *targets]
        else:
            argv = [ruff, "format", "--check", "--no-cache", *targets]
        exit_code, stdout, stderr, timed_out, duration = _run_command(
            argv, cwd=root, timeout=timeout
        )
        label = _command_label(argv)
        text = _format_check_output(kind, label, exit_code, timed_out, duration, stdout, stderr)
        if timed_out:
            raise ToolError("timeout", f"{kind} timed out after {timeout}s\n{text}")
        return text

    def _check_node(self, root: Path, project: str, paths: list[str] | None, timeout: int) -> str:
        """# 对项目静态 JS 运行 node --check。Run node --check on project static JS."""
        node = _find_executable("node", root)
        if node is None:
            raise ToolError("tool_unavailable", "node executable not found")
        static_rel = f"project/{project}/http/static"
        js_files: list[str] = []
        limited = False
        if paths:
            for raw in paths:
                rel, resolved = _check_path(root, raw, kind="file")
                if not rel.startswith(static_rel + "/"):
                    raise ToolError(
                        "invalid_argument",
                        f"node-check only accepts files under {static_rel}/: {rel}",
                    )
                if resolved.suffix != ".js":
                    raise ToolError("invalid_argument", f"node-check only accepts .js files: {rel}")
                js_files.append(rel)
        else:
            static_root = root / "project" / project / "http" / "static"
            if static_root.is_symlink() or not static_root.is_dir():
                raise ToolError("not_found", f"no static directory: {static_rel}")
            for dirpath, dirnames, filenames in os.walk(static_root, followlinks=False):
                current = Path(dirpath)
                dirnames[:] = sorted(
                    name
                    for name in dirnames
                    if name not in HARD_EXCLUDED_DIRS and not (current / name).is_symlink()
                )
                for fname in sorted(filenames):
                    if not fname.endswith(".js"):
                        continue
                    fpath = current / fname
                    if fpath.is_symlink() or not fpath.is_file():
                        continue
                    rel = fpath.relative_to(root).as_posix()
                    if _exclusion(tuple(rel.split("/"))) is not None:
                        continue
                    if len(js_files) >= MAX_NODE_FILES:
                        limited = True
                        break
                    js_files.append(rel)
                if limited:
                    break
        if not js_files:
            raise ToolError("not_found", f"no static JS files found under {static_rel}")
        started = time.monotonic()
        per_timeout = min(timeout, 20)
        ok = 0
        failures: list[str] = []
        details: list[str] = []
        overall = 0
        for rel in js_files:
            elapsed = time.monotonic() - started
            if elapsed >= timeout:
                raise ToolError(
                    "timeout",
                    f"node-check timed out after {timeout}s (checked {ok + len(failures)} "
                    f"of {len(js_files)} files)",
                )
            remaining = max(1, int(timeout - elapsed))
            exit_code, stdout, stderr, timed_out, _duration = _run_command(
                [node, "--check", rel], cwd=root, timeout=min(per_timeout, remaining)
            )
            if timed_out:
                raise ToolError("timeout", f"node --check timed out for {rel}")
            if exit_code == 0:
                ok += 1
            else:
                overall = 1
                failures.append(rel)
                details.append(f"--- {rel} (exit {exit_code}) ---\n{(stderr or stdout).strip()}")
        duration = time.monotonic() - started
        summary = f"node --check: {ok}/{len(js_files)} files OK"
        if failures:
            summary += "; failed: " + ", ".join(failures)
        if limited:
            summary += f"; discovery capped at {MAX_NODE_FILES} files"
        if details:
            summary += "\n\n" + "\n\n".join(details)
        command = f"node --check <{len(js_files)} static JS files under {static_rel}>"
        return _format_check_output("node-check", command, overall, False, duration, summary, "")

    def _check_pytest(
        self, root: Path, raw_targets: list[str], expression: str | None, timeout: int
    ) -> str:
        """# 在 tests/unit 范围内运行 pytest（固定参数）。Run pytest on tests/unit targets."""
        targets = [_pytest_target(root, raw) for raw in raw_targets]
        expr = _validate_expression(expression) if expression is not None else None
        argv = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--color=no",
            "-p",
            "no:cacheprovider",
        ]
        if expr is not None:
            argv += ["-k", expr]
        argv += targets
        exit_code, stdout, stderr, timed_out, duration = _run_command(
            argv, cwd=root, timeout=timeout
        )
        label = _command_label(argv)
        text = _format_check_output("pytest", label, exit_code, timed_out, duration, stdout, stderr)
        if timed_out:
            raise ToolError("timeout", f"pytest timed out after {timeout}s\n{text}")
        return text

    # ---------- scaffold ----------

    def _tool_scaffold(self, args: dict[str, Any]) -> str:
        """# 工具：返回脚手架模板文本（不写文件）。Tool: return skeleton templates only."""
        _check_args(args, {"kind", "name", "project", "title"}, tool="h2code_scaffold")
        root = self._require_root()
        kind = _str_arg(args, "kind", required=True, max_len=16) or ""
        if kind not in {"project", "page", "api"}:
            raise ToolError("invalid_argument", "kind must be one of: project, page, api")
        name = _str_arg(args, "name", required=True, max_len=MAX_NAME_CHARS) or ""
        project_raw = _str_arg(args, "project", default=None, max_len=64)
        title_raw = _str_arg(args, "title", default=None, max_len=MAX_TITLE_CHARS)
        project: str | None = None
        if kind == "project":
            if project_raw is not None:
                raise ToolError("invalid_argument", "project is only valid for page/api templates")
            if not PROJECT_NAME_RE.fullmatch(name):
                raise ToolError("invalid_argument", "project name must match [a-z][a-z0-9_]{0,30}")
        else:
            if project_raw is None:
                raise ToolError("invalid_argument", f"{kind} template requires project")
            project = self._existing_project(root, project_raw)
            if kind == "page" and (not NAME_RE.fullmatch(name) or name in {"api", "static"}):
                raise ToolError(
                    "invalid_argument",
                    "page name must match [a-z][a-z0-9_-]{0,30} and not be api/static",
                )
            if kind == "api" and not PROJECT_NAME_RE.fullmatch(name):
                raise ToolError("invalid_argument", "api name must match [a-z][a-z0-9_]{0,30}")
        title = title_raw if title_raw is not None else _default_title(name)
        if not TITLE_RE.fullmatch(title):
            raise ToolError(
                "invalid_argument",
                "title must be 1-40 chars of letters, digits, Chinese, spaces, '.', '_' or '-'",
            )
        header = [
            f"# h2code scaffold: {kind} {name}",
            "# Templates only — nothing was written. Use fs write/edit or bash to create files;",
            "# h2agent-guard applies (role/workspace/core). user/developer: own workspace only;",
            "# admin: own workspace + non-core project/<other>; core paths (sys/example/h2agent,",
            "# h2code/**, root files, .git/**) need system approval; git writes are system-only.",
            "# After writing: run h2code_check, add tests/unit tests and update docs (docs/project",
            "# is fixed to 4 files; project docs go to project/<id>/README.md); no commits without",
            "# authorization.",
            "",
        ]
        if kind == "project":
            files, notes = self._scaffold_project(root, name, title)
        elif kind == "page":
            assert project is not None
            files, notes = self._scaffold_page(root, project, name, title)
        else:
            assert project is not None
            files, notes = self._scaffold_api(root, project, name, title)
        body = header + notes + [""]
        for rel, content in files:
            body.append(f"===== {rel} =====")
            body.append(content.rstrip("\n"))
            body.append("")
        return "\n".join(body).rstrip("\n") + "\n"

    def _scaffold_project(
        self, root: Path, name: str, title: str
    ) -> tuple[list[tuple[str, str]], list[str]]:
        """# 生成项目骨架模板。Build project skeleton templates."""
        pascal = _pascal_name(name)
        mapping = {
            "__NAME__": name,
            "__TITLE__": title,
            "__PASCAL__": pascal,
            "__SUBTITLE__": f"{title} 首页",
        }
        config = {
            "name": title,
            "version": "0.1.0",
            "description": f"{title} project",
            "enabled": True,
            "entry": {"module": name, "class": pascal},
            "settings": {},
        }
        config_text = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
        license_path = root / "LICENSE"
        try:
            license_text = license_path.read_text(encoding="utf-8")
        except OSError:
            license_text = (
                "Apache License, Version 2.0 — copy the repository root LICENSE into "
                f"project/{name}/LICENSE.\n"
            )
        files = [
            (f"project/{name}/config.json", config_text),
            (f"project/{name}/{name}.py", _fill(PROJECT_ENTRY_TEMPLATE, mapping)),
            (f"project/{name}/http/404.py", _fill(PROJECT_404_TEMPLATE, mapping)),
            (f"project/{name}/http/login.py", _fill(PROJECT_LOGIN_TEMPLATE, mapping)),
            (f"project/{name}/http/logout.py", _fill(PROJECT_LOGOUT_TEMPLATE, mapping)),
            (f"project/{name}/http/account.py", _fill(PROJECT_ACCOUNT_TEMPLATE, mapping)),
            (f"project/{name}/http/index.py", _fill(PROJECT_INDEX_TEMPLATE, mapping)),
            (f"project/{name}/http/api/.gitkeep", ""),
            (f"project/{name}/http/static/.gitkeep", ""),
            (f"project/{name}/LICENSE", license_text),
            (f"project/{name}/NOTICE", _fill(PROJECT_NOTICE_TEMPLATE, mapping)),
            (f"project/{name}/OPEN_SOURCE.md", _fill(PROJECT_OPEN_SOURCE_TEMPLATE, mapping)),
            (f"project/{name}/README.md", _fill(PROJECT_README_TEMPLATE, mapping)),
            (f"project/{name}/requirements.txt", _fill(PROJECT_REQUIREMENTS_TEMPLATE, mapping)),
        ]
        notes: list[str] = []
        target = root / "project" / name
        if target.exists():
            notes.append(f"Note: target directory already exists: project/{name}")
        notes.append(
            "Standard skeleton included = http/{404,login,logout,account,index}.py + "
            "api/ + static/ (.gitkeep placeholders; keep or replace with real files); do not write "
            "head/menu/tail or login markup yourself (reuse sys)."
        )
        notes.append(
            "Compliance files generated: LICENSE (copied from repo root), NOTICE, OPEN_SOURCE.md, "
            "README.md, requirements.txt — review/fill date + third-party table before delivery; "
            "test_docs requires these + skeleton + requirements for every project."
        )
        notes.append(
            f"After writing: add project-specific pip deps to project/{name}/requirements.txt; "
            "installer auto-scans project/* (do not append non-official projects to root "
            "requirements.txt or root NOTICE). Keep third-party/license statements in "
            f"project/{name}/ (NOTICE/OPEN_SOURCE.md/THIRD_PARTY_LICENSES)."
        )
        notes.append(
            "Also add tests/unit coverage and run python3 -m pytest tests/unit -q "
            "(includes test_docs)."
        )
        return files, notes

    def _scaffold_page(
        self, root: Path, project: str, name: str, title: str
    ) -> tuple[list[tuple[str, str]], list[str]]:
        """# 生成页面模板。Build a page template."""
        route = "/" if name == "index" else f"/{name}"
        mapping = {
            "__PROJECT__": project,
            "__NAME__": name,
            "__TITLE__": title,
            "__TITLE_LIT__": json.dumps(title, ensure_ascii=False),
            "__SUBTITLE__": f"{title} 页面",
            "__ROUTE__": route,
        }
        rel = f"project/{project}/http/{name}.py"
        notes: list[str] = []
        if (root / rel).exists():
            notes.append(f"Note: target file already exists: {rel} (do not overwrite blindly).")
        if name == "index":
            notes.append("Note: name=index targets the project home page route /.")
        notes.append(
            "Page route/menu/breadcrumb are derived from the file path; PAGE must be a literal "
            "dict. Use sys/admin/ui components only; no raw layout HTML/inline style/innerHTML."
        )
        return [(rel, _fill(PAGE_TEMPLATE, mapping))], notes

    def _scaffold_api(
        self, root: Path, project: str, name: str, title: str
    ) -> tuple[list[tuple[str, str]], list[str]]:
        """# 生成 API 模板。Build an API template."""
        route = "/api" if name == "index" else f"/api/{name}"
        mapping = {
            "__PROJECT__": project,
            "__NAME__": name,
            "__TITLE__": title,
            "__TITLE_LIT__": json.dumps(title, ensure_ascii=False),
            "__SUBTITLE__": f"{title} API",
            "__ROUTE__": route,
        }
        rel = f"project/{project}/http/api/{name}.py"
        notes: list[str] = []
        if (root / rel).exists():
            notes.append(f"Note: target file already exists: {rel} (do not overwrite blindly).")
        notes.append(
            "API routes under http/api/ are not in menus. Authenticate with sys/admin/access; "
            "writes need a same-origin check and server-side role/owner checks."
        )
        return [(rel, _fill(API_TEMPLATE, mapping))], notes


def _is_doc_path(rel: str) -> bool:
    """# 判断路径是否属于 docs 工具范围。Return whether a path is within docs scope."""
    return rel.startswith("docs/project/") or rel.startswith("docs/h2code/") or rel in DOC_FILES


def _pytest_target(root: Path, raw: str) -> str:
    """# 校验 pytest 目标（限定 tests/unit，支持 file::nodeid）。Validate a pytest target."""
    text = raw.strip()
    base, separator, node = text.partition("::")
    if not base or base.startswith("-"):
        raise ToolError("invalid_argument", f"invalid pytest target: {raw!r}")
    parts = _rel_parts(base)
    rel = "/".join(parts)
    if rel != "tests/unit" and not rel.startswith("tests/unit/"):
        raise ToolError("invalid_argument", f"pytest targets must stay under tests/unit: {raw!r}")
    if _exclusion(parts) is not None:
        raise ToolError("invalid_argument", f"pytest target is excluded: {rel}")
    target = root.joinpath(*parts)
    probe = root
    for part in parts:
        probe = probe / part
        if probe.is_symlink():
            raise ToolError("path_escape", f"symlinks are not allowed: {rel}")
    if not target.exists():
        raise ToolError("not_found", f"pytest target does not exist: {rel}")
    resolved = target.resolve(strict=True)
    if not _within(resolved, root):
        raise ToolError("path_escape", f"pytest target escapes the repository: {rel}")
    if resolved.is_file():
        if not rel.endswith(".py"):
            raise ToolError("invalid_argument", f"pytest file target must be a .py file: {rel}")
    elif resolved.is_dir():
        if separator and node:
            raise ToolError("invalid_argument", "pytest node ids require a .py file target")
    else:
        raise ToolError("invalid_argument", f"unsupported pytest target: {rel}")
    if node:
        if len(node) > 160 or not NODE_ID_RE.fullmatch(node):
            raise ToolError("invalid_argument", f"invalid pytest node id: {node!r}")
        return f"{rel}::{node}"
    return rel


def _validate_expression(value: str) -> str:
    """# 校验 pytest -k 表达式（作为独立 argv 传入，不走 shell）。Validate a -k expression."""
    if not EXPRESSION_RE.fullmatch(value) or value.lstrip().startswith("-"):
        raise ToolError(
            "invalid_argument",
            "invalid -k expression: use letters, digits, spaces and ()[]&|!~=<>+-*/:' only",
        )
    return value


def _resolve_root(argv: list[str]) -> tuple[Path | None, str]:
    """# 解析仓库根（--root / 环境变量 / 脚本位置）。Resolve the repository root."""
    raw = ""
    for index, arg in enumerate(argv):
        if arg == "--root" and index + 1 < len(argv):
            raw = argv[index + 1]
            break
        if arg.startswith("--root="):
            raw = arg.split("=", 1)[1]
            break
    if not raw:
        raw = (
            os.environ.get("H2CODE_DEV_ROOT", "").strip()
            or os.environ.get("H2AGENT_REPO_ROOT", "").strip()
        )
    if raw:
        try:
            resolved = Path(raw).expanduser().resolve(strict=True)
        except OSError as exc:
            return None, f"invalid repository root {raw!r}: {exc}"
        if not resolved.is_dir():
            return None, f"repository root is not a directory: {raw}"
        return resolved, ""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (
            (parent / "project").is_dir()
            and (parent / "h2code").is_dir()
            and (parent / "docs").is_dir()
        ):
            return parent, ""
    return None, "repository root not found; pass --root <repo> or set H2AGENT_REPO_ROOT"


def _initialize_result(params: dict[str, Any]) -> dict[str, Any]:
    """# 构造 MCP initialize 响应。Build the MCP initialize result."""
    requested = params.get("protocolVersion")
    version = LATEST_PROTOCOL_VERSION
    if isinstance(requested, str) and requested in SUPPORTED_PROTOCOL_VERSIONS:
        version = requested
    return {
        "protocolVersion": version,
        "capabilities": {"tools": {}},
        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        "instructions": INSTRUCTIONS,
    }


def _handle_line(server: H2CodeDevServer, line: str) -> dict[str, Any] | None:
    """# 处理一行 JSON-RPC 消息；通知返回 None。Handle one JSON-RPC line."""
    try:
        request = json.loads(line)
    except json.JSONDecodeError as exc:
        return _rpc_error(None, -32700, f"Parse error: {exc.msg}")
    if not isinstance(request, dict):
        return _rpc_error(None, -32600, "Invalid Request: expected a JSON object")
    has_id = "id" in request
    req_id = request.get("id")
    method = request.get("method")
    if isinstance(method, str) and method.startswith("notifications/"):
        return {"jsonrpc": "2.0", "id": req_id, "result": {}} if has_id else None
    if not has_id:
        return None
    if not isinstance(method, str) or not method:
        return _rpc_error(req_id, -32600, "Invalid Request: missing method")
    if request.get("jsonrpc") not in (None, "2.0"):
        return _rpc_error(req_id, -32600, "Invalid Request: jsonrpc must be '2.0'")
    params: Any = request.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return _rpc_error(req_id, -32602, "Invalid params: expected an object")
    try:
        if method == "initialize":
            return {"jsonrpc": "2.0", "id": req_id, "result": _initialize_result(params)}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": _tool_schemas()}}
        if method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in TOOL_NAMES:
                return _rpc_error(req_id, -32602, f"Invalid params: unknown tool {name!r}")
            arguments = params.get("arguments")
            if arguments is None:
                arguments = {}
            if not isinstance(arguments, dict):
                return _rpc_error(req_id, -32602, "Invalid params: arguments must be an object")
            result = server.call_tool(name, arguments)
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        return _rpc_error(req_id, -32601, f"Method not found: {method}")
    except Exception as exc:  # noqa: BLE001 - protocol boundary must stay alive
        return _rpc_error(req_id, -32603, f"Internal error: {type(exc).__name__}: {exc}")


def serve(server: H2CodeDevServer) -> int:
    """# 逐行读取 stdin 并写回 stdout（stdio MCP 主循环）。Run the stdio JSON-RPC loop."""
    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    except AttributeError, OSError, ValueError:
        pass
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        response = _handle_line(server, line)
        if response is None:
            continue
        try:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except BrokenPipeError, OSError:
            return 0
    return 0


def main(argv: list[str] | None = None) -> int:
    """# 程序入口：解析 --root 并启动 stdio 服务。CLI entry: resolve root and serve stdio."""
    args = list(sys.argv[1:] if argv is None else argv)
    if "--help" in args or "-h" in args:
        sys.stdout.write(
            "usage: h2code_dev.py [--root <repo>]\n"
            "newline-delimited JSON-RPC 2.0 stdio MCP server (tools: "
            + ", ".join(sorted(TOOL_NAMES))
            + ")\n"
        )
        return 0
    root, error = _resolve_root(args)
    return serve(H2CodeDevServer(root, error))


if __name__ == "__main__":
    raise SystemExit(main())
