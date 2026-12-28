"""
# h2agent 临时静态文件与过期清理 / h2agent temp static files and sweeper

为下载、图片预览与目录打包提供 30 分钟有效的临时静态链接（http/static/files-tmp/<user>/<token>/），
提供过期清理 sweep_temp 与幂等后台 sweeper 线程（每 60s）。

30-minute temp static links for downloads, image previews and zip archives under
http/static/files-tmp/<user>/<token>/, with sweep_temp cleanup and an idempotent background
sweeper thread (every 60s).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import re
import secrets
import shutil
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

from .common import _home
from .constants import TEMP_DIR_NAME, TEMP_TTL_SECONDS

_SWEEPER_LOCK = threading.Lock()
_SWEEPER_STARTED = False


def temp_root(ctx: Any) -> Path:
    """# 静态临时目录。Temp static root."""
    return _home(ctx).project_dir(ctx) / "http" / "static" / TEMP_DIR_NAME


def sweep_temp(ctx: Any, *, now: float | None = None) -> int:
    """# 清理过期静态临时文件/目录（默认 30 分钟）。Remove expired temp files."""
    root = temp_root(ctx)
    if not root.is_dir():
        return 0
    current = time.time() if now is None else float(now)
    removed = 0
    for user_dir in list(root.iterdir()):
        if not user_dir.is_dir():
            if current - user_dir.stat().st_mtime > TEMP_TTL_SECONDS:
                try:
                    user_dir.unlink()
                    removed += 1
                except OSError:
                    pass
            continue
        for token_dir in list(user_dir.iterdir()):
            try:
                # 以 token 目录创建时间（mtime）为准：30 分钟内有效，文件被读取/更新不延长有效期。
                latest = token_dir.stat().st_mtime
            except OSError:
                continue
            if current - latest > TEMP_TTL_SECONDS:
                shutil.rmtree(token_dir, ignore_errors=True)
                removed += 1
        try:
            if not any(user_dir.iterdir()):
                user_dir.rmdir()
        except OSError:
            pass
    return removed


def _temp_slot(ctx: Any, user: str, filename: str) -> tuple[Path, Path, str, int]:
    """# 新建用户临时目录槽位。Allocate temp dir for a user."""
    sweep_temp(ctx)
    root = temp_root(ctx)
    safe_user = re.sub(r"[^A-Za-z0-9_.-]", "_", user) or "user"
    token = secrets.token_hex(12)
    folder = root / safe_user / token
    folder.mkdir(parents=True, exist_ok=True)
    clean_name = re.sub(r"[^A-Za-z0-9_.\- ()@+\u4e00-\u9fff]", "_", Path(filename).name) or "file"
    clean_name = clean_name.lstrip(".") or "file"
    dest = folder / clean_name
    url = (
        "/static/" + TEMP_DIR_NAME + "/" + urllib.parse.quote(safe_user) + "/"
        + token + "/" + urllib.parse.quote(clean_name)
    )
    return folder, dest, url, int(time.time()) + TEMP_TTL_SECONDS


def _publish_bytes(ctx: Any, user: str, data: bytes, filename: str) -> dict[str, Any]:
    """# 写入临时静态文件并返回 URL/有效期。Publish bytes to temp static."""
    _folder, dest, url, expires = _temp_slot(ctx, user, filename)
    dest.write_bytes(data)
    return {
        "url": url,
        "filename": dest.name,
        "size": len(data),
        "expires_at": expires,
        "ttl_seconds": TEMP_TTL_SECONDS,
    }


def _publish_copy(ctx: Any, user: str, source: Path, filename: str) -> dict[str, Any]:
    """# 复制文件到临时静态目录并返回 URL/有效期。Publish file copy."""
    _folder, dest, url, expires = _temp_slot(ctx, user, filename)
    shutil.copyfile(source, dest)
    return {
        "url": url,
        "filename": dest.name,
        "size": dest.stat().st_size,
        "expires_at": expires,
        "ttl_seconds": TEMP_TTL_SECONDS,
    }


def _mirror_sweeper_state() -> None:
    """# 同步包级 sweeper 状态（保持旧模块级变量语义）。Mirror sweeper state to package."""
    package = sys.modules.get(__package__ or "")
    if package is not None:
        package.__dict__["_SWEEPER_STARTED"] = _SWEEPER_STARTED


def start_sweeper(ctx: Any) -> bool:
    """# 启动后台过期临时文件清理线程（每 60s；幂等）。Start temp sweeper thread."""
    global _SWEEPER_STARTED
    with _SWEEPER_LOCK:
        if _SWEEPER_STARTED:
            return False
        _SWEEPER_STARTED = True
        _mirror_sweeper_state()

    def loop() -> None:
        while True:
            time.sleep(60)
            try:
                sweep_temp(ctx)
            except Exception:  # noqa: BLE001 - best effort cleanup
                pass

    threading.Thread(target=loop, name="h2agent-temp-sweeper", daemon=True).start()
    return True
