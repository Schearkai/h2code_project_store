"""
# 每用户 HOME 中可共享缓存的去重 / Share safe per-user caches

DSH 运行时包缓存（.cache/pkg）、corepack、pnpm、uv/pip、Playwright 浏览器等属于可复用缓存，
统一放到 .h2/cache 一份，用户 HOME 下只建链接；记忆/会话/凭据/浏览器资料等私有数据保持每用户独立。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

# (用户 HOME 相对路径, 共享缓存 .h2/cache 下路径)；只列可安全复用的缓存，不含用户私有目录。
CACHE_LINKS: tuple[tuple[str, str], ...] = (
    (".cache/pkg", "dsh-pkg"),
    (".cache/node", "node"),
    (".cache/pnpm", "pnpm-cache"),
    (".local/share/pnpm", "pnpm-data"),
    (".cache/uv", "uv"),
    (".cache/pip", "pip"),
    (".cache/ms-playwright", "ms-playwright"),
)


def _is_link(path: Path) -> bool:
    """# 符号链接或 Windows junction。Symlink or junction."""
    if path.is_symlink():
        return True
    check = getattr(path, "is_junction", None)
    if check is None:
        return False
    try:
        return bool(check())
    except OSError:
        return False


def _merge_into_shared(source: Path, target: Path) -> None:
    """# 将旧用户缓存并入共享缓存；目标已有同名项以共享为准，删用户侧重复。Merge legacy cache."""
    target.mkdir(parents=True, exist_ok=True)
    if not source.is_dir() or _is_link(source):
        return
    for child in list(source.iterdir()):
        dst = target / child.name
        if not dst.exists() and not _is_link(dst):
            shutil.move(str(child), str(dst))
        elif child.is_dir() and not _is_link(child) and dst.is_dir() and not _is_link(dst):
            _merge_into_shared(child, dst)
            shutil.rmtree(child, ignore_errors=True)
        elif child.is_dir() and not _is_link(child):
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)
    try:
        source.rmdir()
    except OSError:
        shutil.rmtree(source, ignore_errors=True)


def ensure_user_caches(ctx: Any, user_home: Path, shared_root: Path) -> dict[str, str]:
    """# 把用户 HOME 下可共享缓存链接到 .h2/cache；旧副本先合并再建链接。Share safe caches."""
    user_home = Path(user_home)
    shared_root = Path(shared_root)
    result: dict[str, str] = {}
    try:
        link_mod = ctx.module.load_module("h2agent/admin/shared_plugin")
    except Exception:  # noqa: BLE001 - test/stand-in contexts
        link_mod = None
    for rel, shared_rel in CACHE_LINKS:
        dst = user_home / rel
        target = shared_root / shared_rel
        try:
            target.mkdir(parents=True, exist_ok=True)
            if _is_link(dst):
                try:
                    if dst.resolve() == target.resolve():
                        result[rel] = "shared"
                        continue
                except OSError:
                    pass
                if link_mod is not None:
                    link_mod.remove_plugin_entry(dst)
                else:
                    _drop_link(dst)
            elif dst.exists():
                if dst.is_dir():
                    _merge_into_shared(dst, target)
                else:
                    dst.unlink(missing_ok=True)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if link_mod is not None:
                outcome = link_mod.link_shared_plugin(target, dst)
            else:
                outcome = "missing"
                try:
                    os.symlink(target, dst, target_is_directory=True)
                    outcome = "symlink"
                except OSError, NotImplementedError:
                    outcome = "missing"
            result[rel] = outcome
        except Exception:  # noqa: BLE001 - cache linking is best effort
            continue
    return result


def _drop_link(path: Path) -> None:
    """# 仅删链接本身。Remove link only."""
    if path.is_symlink():
        try:
            path.unlink(missing_ok=True)
        except OSError:
            os.rmdir(path)
        return
    if _is_link(path):
        os.rmdir(path)
