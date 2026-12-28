"""
# h2agent 工作区未提交改动与文件 diff / h2agent uncommitted changes and file diff

为对话消息底部卡片提供只读数据：在会话工作区 git 仓库根执行固定参数 git status/diff
（无 shell、无写操作、超时 5s），列出未提交（暂存/未暂存/未跟踪）文件与增删行数；
并按文件返回统一 diff（相对 HEAD；未跟踪文件整体计为新增；二进制/过大有明确标记）；
仅本人会话可查；工作区不是 git 仓库时 available=false。

Read-only uncommitted git changes and per-file unified diff for the chat footer card.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

MAX_FILES = 200
MAX_UNTRACKED_BYTES = 2 * 1024 * 1024
MAX_DIFF_LINES = 400
MAX_DIFF_BYTES = 64 * 1024
GIT_TIMEOUT = 5.0
_IGNORE_PREFIXES = (".ptc-repl-", "h2agent-agent-bridge.json", "ScreenShot_")


def _git(root: Path, args: list[str]) -> subprocess.CompletedProcess[bytes] | None:
    """# 执行只读 git 命令（固定参数、无 shell）。Run read-only git command."""
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            timeout=GIT_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _line_count(path: Path) -> int:
    """# 统计未跟踪文件行数（二进制/过大按 0 计）。Count lines of an untracked file."""
    try:
        if not path.is_file() or path.stat().st_size > MAX_UNTRACKED_BYTES:
            return 0
        data = path.read_bytes()
    except OSError:
        return 0
    if 0 in data[:4096]:
        return 0
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def _parse_status(raw: bytes) -> list[tuple[str, str]]:
    """# 解析 git status --porcelain=v1 -z（返回 [(status, path)]）。Parse porcelain."""
    out: list[tuple[str, str]] = []
    tokens = raw.split(b"\x00")
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if len(token) < 4:
            continue
        code = token[:2].decode("utf-8", "replace")
        path = token[3:].decode("utf-8", "replace")
        if code[:1] in {"R", "C"} or code[1:2] in {"R", "C"}:
            index += 1  # 原路径 token
        if path:
            out.append((code, path))
    return out


def _parse_numstat(raw: bytes) -> dict[str, tuple[int, int]]:
    """# 解析 git diff --numstat -z。Parse numstat output."""
    stats: dict[str, tuple[int, int]] = {}
    tokens = raw.split(b"\x00")
    for token in tokens:
        if not token:
            continue
        parts = token.split(b"\t", 2)
        if len(parts) != 3:
            continue
        adds_raw, dels_raw, path_raw = parts
        try:
            adds = int(adds_raw) if adds_raw != b"-" else 0
            dels = int(dels_raw) if dels_raw != b"-" else 0
        except ValueError:
            adds, dels = 0, 0
        path = path_raw.decode("utf-8", "replace")
        if path:
            stats[path] = (adds, dels)
    return stats


def _ignored(path: str) -> bool:
    """# 过滤运行时临时文件。Filter runtime temp files."""
    name = path.rsplit("/", 1)[-1]
    return name.startswith(_IGNORE_PREFIXES)


def _analyze(
    ctx: Any, user: str, session_id: str
) -> tuple[Path | None, list[dict[str, Any]], str]:
    """# 计算工作区未提交条目（root、files、错误）。Analyze uncommitted entries."""
    sessions = ctx.module.load(
        "h2agent/admin/sessions", class_name="SessionService", singleton=True
    )
    row = sessions._row(ctx, user, session_id)
    ws = Path(str(row.get("workspace_path") or ""))
    if not ws.is_dir():
        return None, [], "workspace missing"
    top = _git(ws, ["rev-parse", "--show-toplevel"])
    if top is None or top.returncode != 0:
        return None, [], "not a git repository"
    root = Path(top.stdout.decode("utf-8", "replace").strip() or str(ws))
    status_proc = _git(root, ["status", "--porcelain=v1", "-z", "--untracked-files=all"])
    if status_proc is None or status_proc.returncode != 0:
        return None, [], "git status failed"
    diff_proc = _git(root, ["diff", "--numstat", "-z", "HEAD", "--"])
    diff_stats = (
        _parse_numstat(diff_proc.stdout)
        if diff_proc is not None and diff_proc.returncode == 0
        else {}
    )
    files: list[dict[str, Any]] = []
    for code, path in _parse_status(status_proc.stdout):
        if _ignored(path):
            continue
        adds, dels = diff_stats.get(path, (0, 0))
        status = "modified"
        if code == "??":
            status = "untracked"
            adds = _line_count(root / path)
            dels = 0
        elif "D" in code:
            status = "deleted"
        elif "A" in code:
            status = "added"
        elif "R" in code:
            status = "renamed"
        files.append({"path": path, "status": status, "adds": adds, "dels": dels})
    return root, files, ""


def workspace_changes(
    ctx: Any, user: str, session_id: str, *, limit: int = MAX_FILES
) -> dict[str, Any]:
    """# 计算会话工作区未提交改动摘要（仅本人）。Workspace uncommitted changes."""
    root, files, error = _analyze(ctx, user, session_id)
    base: dict[str, Any] = {
        "available": False,
        "files": [],
        "total": 0,
        "additions": 0,
        "deletions": 0,
        "truncated": False,
        "reason": "",
    }
    if error:
        base["reason"] = error
        return base
    files.sort(key=lambda item: str(item["path"]))
    total_adds = sum(int(item["adds"]) for item in files)
    total_dels = sum(int(item["dels"]) for item in files)
    available = bool(files)
    return {
        "available": available,
        "files": files[: max(1, int(limit))],
        "total": len(files),
        "additions": total_adds,
        "deletions": total_dels,
        "truncated": len(files) > limit,
        "reason": "" if available else "no uncommitted changes",
    }


def _safe_rel(path: str) -> str:
    """# 规范化并校验相对路径（禁止绝对路径/..）。Validate repo-relative path."""
    value = str(path or "").strip().replace("\\", "/")
    if not value or len(value) > 400 or value.startswith("/"):
        raise ValueError("无效的文件路径")
    parts = [part for part in value.split("/") if part not in {"", "."}]
    if not parts or any(part == ".." for part in parts):
        raise ValueError("无效的文件路径")
    return "/".join(parts)


def file_diff(
    ctx: Any,
    user: str,
    session_id: str,
    path: str,
    *,
    max_lines: int = MAX_DIFF_LINES,
) -> dict[str, Any]:
    """# 返回未提交文件相对 HEAD 的统一 diff（仅本人会话）。Unified diff for one file."""
    requested = _safe_rel(path)
    root, files, error = _analyze(ctx, user, session_id)
    if error or root is None:
        raise ValueError(error or "工作区不可用")
    entry = next((item for item in files if item["path"] == requested), None)
    if entry is None:
        raise ValueError("该文件不在未提交改动中")
    status = str(entry["status"])
    out: dict[str, Any] = {
        "available": True,
        "path": requested,
        "status": status,
        "adds": int(entry["adds"]),
        "dels": int(entry["dels"]),
        "diff": "",
        "truncated": False,
        "binary": False,
        "reason": "",
    }
    if status == "untracked":
        target = root / requested
        try:
            if not target.is_file():
                out.update(available=False, reason="file missing")
                return out
            size = target.stat().st_size
            with target.open("rb") as handle:
                data = handle.read(MAX_UNTRACKED_BYTES)
        except OSError:
            out.update(available=False, reason="read failed")
            return out
        if 0 in data[:8192]:
            out.update(binary=True, reason="binary")
            return out
        text = data.decode("utf-8", "replace")
        lines = text.splitlines()
        shown = lines[: max(1, int(max_lines))]
        out["adds"] = len(lines)
        out["dels"] = 0
        out["truncated"] = len(lines) > len(shown) or size > len(data)
        if lines:
            out["diff"] = (
                "@@ -0,0 +1," + str(len(lines)) + " @@" + chr(10)
                + chr(10).join("+" + line for line in shown)
            )
        return out
    proc = _git(root, ["diff", "--no-color", "--unified=3", "HEAD", "--", requested])
    if proc is None or proc.returncode != 0:
        out.update(available=False, reason="git diff failed")
        return out
    raw = proc.stdout.decode("utf-8", "replace")
    lines = raw.splitlines()
    # 只认 git 的二进制标记行（行首）；diff 内容/源码里出现这些词不算二进制。
    if any(
        line.startswith("Binary files ") or line.startswith("GIT binary patch")
        for line in lines
    ):
        out.update(binary=True, reason="binary")
        return out
    start = next((index for index, line in enumerate(lines) if line.startswith("@@")), None)
    if start is None:
        return out
    lines = lines[start:]
    kept: list[str] = []
    total_bytes = 0
    truncated = False
    for line in lines:
        if len(kept) >= max(1, int(max_lines)) or total_bytes + len(line) + 1 > MAX_DIFF_BYTES:
            truncated = True
            break
        kept.append(line)
        total_bytes += len(line) + 1
    out["diff"] = chr(10).join(kept)
    out["truncated"] = truncated
    return out
