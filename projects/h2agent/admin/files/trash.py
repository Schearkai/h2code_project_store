"""
# h2agent 回收站与 .tmp 清理 / h2agent trash lifecycle and .tmp cleanup

删除条目移入 .h2/trash/<user>/<run>/ 并写 rm 兼容 manifest；回收站列表（脱敏、可恢复判定）、
恢复、永久删除、清空；工作区 .tmp 清理在 rm_to_trash 开启时进回收站、关闭时直接删除。

Deletion moves entries into .h2/trash/<user>/<run>/ with an rm-compatible manifest; trash
listing (sanitized, restorability), restore, permanent delete and empty; workspace .tmp
cleanup moves into trash when rm_to_trash is on, otherwise deletes directly.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import Any

from .common import _home, _snapshot, _utc_iso, _workspace
from .constants import TMP_DIR
from .paths import _hidden_rel, _is_within


def _trash_root(ctx: Any, user: str) -> Path:
    """# 用户回收站根目录。User trash root."""
    root = _home(ctx).trash_root(ctx, user)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _new_run_id() -> str:
    """# 生成回收站 run id。New trash run id."""
    return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)


def _write_manifest(path: Path, payload: dict[str, Any]) -> None:
    """# 原子写 manifest。Atomically write manifest."""
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    os.replace(temp, path)


def _move_paths_to_run(run_dir: Path, paths: list[tuple[Path, str]]) -> list[dict[str, Any]]:
    """# 将路径移入 run 目录并返回 entries（失败时清理已移动项）。Move paths into run dir."""
    moved: list[tuple[Path, Path]] = []
    entries: list[dict[str, Any]] = []
    at = _utc_iso()
    try:
        for path, raw in paths:
            absolute = Path(os.path.abspath(path))
            # 回收站内部相对路径：不能直接把绝对路径拼到 run_dir 下（Windows 盘符会把 dest 变回绝对路径，
            # 导致 shutil.move 原地自移动、文件未删、restore 找不到）。Windows 用 drive-<X>/...，POSIX 去掉前导 /。
            if absolute.drive:
                drive = absolute.drive.rstrip(":\\/")
                rel_parts = [
                    part
                    for part in absolute.parts
                    if part not in {absolute.anchor, absolute.drive, "/", "\\"}
                ]
                stored_rel = str(Path("drive-" + drive, *(rel_parts or ["item"])))
            else:
                stored_rel = absolute.as_posix().lstrip("/") or "item"
            dest = run_dir / stored_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(absolute), str(dest))
            moved.append((absolute, dest))
            entries.append(
                {
                    "originalPath": str(absolute),
                    "rawArgument": raw,
                    "storedPath": stored_rel,
                    "type": "dir" if dest.is_dir() else "file",
                    "existed": True,
                    "removedAt": at,
                }
            )
    except Exception:
        for absolute, dest in reversed(moved):
            try:
                absolute.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dest), str(absolute))
            except OSError:
                pass
        raise
    return entries


def _move_to_trash(
    ctx: Any,
    user: str,
    cwd: Path,
    paths: list[tuple[Path, str]],
    argv: list[str],
) -> dict[str, Any]:
    """# 移入用户回收站并写 manifest（rm 兼容格式）。Move paths into user trash."""
    root = _trash_root(ctx, user)
    run_id = _new_run_id()
    run_dir = root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    try:
        entries = _move_paths_to_run(run_dir, paths)
    except Exception:
        shutil.rmtree(run_dir, ignore_errors=True)
        raise
    manifest = {
        "version": 1,
        "user": user,
        "runId": run_id,
        "createdAt": _utc_iso(),
        "cwd": str(cwd),
        "argv": list(argv),
        "entries": entries,
    }
    _write_manifest(run_dir / "manifest.json", manifest)
    return {"run_id": run_id, "entries": len(entries)}


def _allowed_trash_roots(ctx: Any, user: str, role: str) -> list[tuple[Path, str]]:
    """# 用户回收站允许恢复的根（自有 workspace；system 额外含仓库根）。Allowed restore roots."""
    home = _home(ctx)
    roots: list[tuple[Path, str]] = [(home.workspace_root(ctx, user).resolve(), "workspace")]
    # 允许恢复自动清理移入回收站的用户私有 AI 技能（.h2/users/<user>/h2agent/auto-skills*）。
    try:
        roots.append((home.user_home(ctx, user).resolve() / "h2agent", "user-h2agent"))
    except AttributeError:  # 测试 stub 可能只实现 workspace_root
        pass
    if role == "system":
        roots.append((home.repo_root(ctx).resolve(), "repo"))
    return roots


def _match_root(original: Path, roots: list[tuple[Path, str]]) -> tuple[Path, str, str] | None:
    """# 找到 original 所属允许根与相对路径。Match allowed root for original path."""
    for root, scope in roots:
        try:
            rel = original.resolve().relative_to(root).as_posix()
        except (OSError, ValueError):
            continue
        if rel == ".":
            continue
        return root, scope, rel
    return None


def trash_list(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# 列出当前用户回收站（只含自己的 trash）。List current user trash."""
    home = _home(ctx)
    trash = _trash_root(ctx, user)
    roots = _allowed_trash_roots(ctx, user, role)
    repo_root = home.repo_root(ctx).resolve() if role == "system" else None
    runs: list[dict[str, Any]] = []
    total = 0
    for run_dir in sorted(trash.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not run_dir.is_dir():
            continue
        manifest_path = run_dir / "manifest.json"
        data: Any = {}
        if manifest_path.is_file():
            try:
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        if not isinstance(data, dict):
            data = {}
        entries = data.get("entries") if isinstance(data.get("entries"), list) else []
        items: list[dict[str, Any]] = []
        for idx, raw in enumerate(entries):
            if not isinstance(raw, dict):
                continue
            original = Path(str(raw.get("originalPath") or ""))
            stored = run_dir / str(raw.get("storedPath") or "")
            match = _match_root(original, roots) if str(original) else None
            display = match[2] if match else original.name
            restorable = bool(
                match
                and _is_within(stored, run_dir)
                and stored.exists()
                and not _hidden_rel(match[2], match[0], repo_root)
            )
            size = None
            try:
                if stored.exists():
                    size = stored.stat().st_size if stored.is_file() else None
            except OSError:
                size = None
            items.append(
                {
                    "index": idx,
                    "name": original.name or "(未知)",
                    "original": display,
                    "scope": match[1] if match else "",
                    "type": str(raw.get("type") or ("dir" if stored.is_dir() else "file")),
                    "size": size,
                    "removed_at": str(raw.get("removedAt") or ""),
                    "restorable": restorable,
                    "exists": stored.exists(),
                }
            )
        if not items:
            continue
        total += len(items)
        runs.append(
            {
                "run_id": run_dir.name,
                "created_at": str(data.get("createdAt") or ""),
                "argv": [str(x) for x in (data.get("argv") or [])],
                "entries": items,
            }
        )
    return {
        "runs": runs,
        "total": total,
        "rm_to_trash": home.user_settings(ctx, user).get("rm_to_trash", True) is not False,
        "note": "回收站只包含当前用户；恢复按原始路径写回（目标已存在时拒绝）；永久删除不可恢复。",
    }


def _trash_run(ctx: Any, user: str, run_id: Any) -> tuple[Path, dict[str, Any]]:
    """# 定位用户回收站 run 与 manifest。Load trash run manifest."""
    rid = str(run_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{4,80}", rid):
        raise ValueError("回收站记录 id 非法")
    trash = _trash_root(ctx, user)
    run_dir = trash / rid
    if not run_dir.is_dir() or not _is_within(run_dir, trash):
        raise ValueError("回收站记录不存在")
    manifest_path = run_dir / "manifest.json"
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("回收站记录损坏") from exc
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise ValueError("回收站记录损坏")
    return run_dir, data


def trash_restore(ctx: Any, user: str, role: str, run_id: Any, index: Any) -> dict[str, Any]:
    """# 恢复回收站条目到原始路径（拒绝目标已存在/越界/内部路径）。Restore trash entry."""
    run_dir, data = _trash_run(ctx, user, run_id)
    entries = data["entries"]
    try:
        idx = int(index)
    except (TypeError, ValueError) as exc:
        raise ValueError("条目索引非法") from exc
    if idx < 0 or idx >= len(entries) or not isinstance(entries[idx], dict):
        raise ValueError("回收站条目不存在")
    entry = entries[idx]
    original = Path(str(entry.get("originalPath") or ""))
    stored = run_dir / str(entry.get("storedPath") or "")
    if not _is_within(stored, run_dir) or not stored.exists():
        raise ValueError("回收站文件不存在")
    roots = _allowed_trash_roots(ctx, user, role)
    match = _match_root(original, roots)
    if not match:
        raise ValueError("原路径不在当前用户工作区/仓库范围内，无法恢复")
    root, scope, rel = match
    repo_root = _home(ctx).repo_root(ctx).resolve() if role == "system" else None
    if _hidden_rel(rel, root, repo_root):
        raise ValueError("原路径为内部保留路径，无法恢复")
    target = root / rel
    if target.exists() or target.is_symlink():
        raise ValueError("目标路径已存在，无法恢复")
    parent = target.parent
    if not _is_within(parent, root):
        raise ValueError("目标路径越界")
    parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(stored), str(target))
    entries.pop(idx)
    if entries:
        data["entries"] = entries
        _write_manifest(run_dir / "manifest.json", data)
    else:
        shutil.rmtree(run_dir, ignore_errors=True)
    commit = (
        _snapshot(ctx, user, root, "h2agent trash restore: " + rel)
        if scope == "workspace"
        else ""
    )
    return {"restored": rel, "scope": scope, "run_id": str(run_id), "commit": commit}


def trash_delete(ctx: Any, user: str, role: str, run_id: Any, index: Any) -> dict[str, Any]:
    """# 永久删除回收站条目。Permanently delete one trash entry."""
    run_dir, data = _trash_run(ctx, user, run_id)
    entries = data["entries"]
    try:
        idx = int(index)
    except (TypeError, ValueError) as exc:
        raise ValueError("条目索引非法") from exc
    if idx < 0 or idx >= len(entries) or not isinstance(entries[idx], dict):
        raise ValueError("回收站条目不存在")
    stored = run_dir / str(entries[idx].get("storedPath") or "")
    if _is_within(stored, run_dir) and stored.exists():
        if stored.is_dir() and not stored.is_symlink():
            shutil.rmtree(stored)
        else:
            stored.unlink()
    entries.pop(idx)
    if entries:
        data["entries"] = entries
        _write_manifest(run_dir / "manifest.json", data)
    else:
        shutil.rmtree(run_dir, ignore_errors=True)
    return {"deleted": True, "run_id": str(run_id), "remaining": len(entries)}


def trash_empty(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# 清空当前用户回收站。Empty current user trash."""
    trash = _trash_root(ctx, user)
    runs = 0
    entries = 0
    for run_dir in list(trash.iterdir()):
        if not run_dir.is_dir():
            continue
        try:
            data = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
            entries += len(data.get("entries") or []) if isinstance(data, dict) else 0
        except (OSError, ValueError):
            pass
        shutil.rmtree(run_dir, ignore_errors=True)
        runs += 1
    return {"emptied": True, "runs": runs, "entries": entries}


def cleanup_tmp_workspace(
    ctx: Any, user: str, workspace_path: Any, *, reason: str = "session_end"
) -> dict[str, Any]:
    """# 清理工作区 .tmp：rm_to_trash 开则移入回收站，否则直接删（仅自有 workspace）。Clean .tmp."""
    home = _home(ctx)
    try:
        resolved = Path(str(workspace_path)).resolve()
    except OSError:
        return {"removed": 0, "trashed": False, "skipped": "bad-path"}
    own = home.workspace_root(ctx, user).resolve()
    if not (resolved == own or own in resolved.parents):
        return {"removed": 0, "trashed": False, "skipped": "not-own-workspace"}
    if not resolved.is_dir():
        return {"removed": 0, "trashed": False, "skipped": "missing-workspace"}
    tmp = resolved / TMP_DIR
    if not tmp.is_dir():
        return {"removed": 0, "trashed": False}
    children = sorted(tmp.iterdir(), key=lambda p: p.name)
    if not children:
        return {"removed": 0, "trashed": False}
    rm_to_trash = home.user_settings(ctx, user).get("rm_to_trash", True) is not False
    if not rm_to_trash:
        removed = 0
        for child in children:
            try:
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()
                removed += 1
            except OSError:
                pass
        return {"removed": removed, "trashed": False, "reason": reason}
    moved = _move_to_trash(
        ctx,
        user,
        resolved,
        [(child, child.name) for child in children],
        ["tmp-cleanup", reason],
    )
    return {
        "removed": moved["entries"],
        "trashed": True,
        "run_id": moved["run_id"],
        "reason": reason,
    }


def clean_tmp(ctx: Any, user: str, role: str, workspace_id: Any) -> dict[str, Any]:
    """# 手动清理当前工作区 .tmp。Manually clean .tmp."""
    _home_mod, root, row = _workspace(ctx, user, role, workspace_id)
    return cleanup_tmp_workspace(ctx, user, root, reason="manual")
