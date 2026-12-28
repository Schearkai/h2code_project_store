"""
# 共享插件目录链接工具 / Shared plugin directory link helpers

系统安装的插件只保存在 .h2/plugins/<name> 一份；用户 profile 的 node_modules 只建符号链接
（Windows 回退 junction/复制），避免每个用户复制插件、模型与更新不同步。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

_COPY_IGNORE = ("node_modules", "__pycache__", ".git", ".DS_Store")


def _is_junction(path: Path) -> bool:
    """# 判断 Windows 目录 junction（Python 3.12+）；其它平台恒 False。Is directory junction."""
    check = getattr(path, "is_junction", None)
    if check is None:
        return False
    try:
        return bool(check())
    except OSError:
        return False


def _is_link(path: Path) -> bool:
    """# 符号链接或 Windows junction。Symlink or junction."""
    return path.is_symlink() or _is_junction(path)


def _remove_link(path: Path) -> None:
    """# 只删链接本身，不跟随到共享目录。Remove symlink/junction only."""
    if path.is_symlink():
        try:
            path.unlink(missing_ok=True)
        except OSError:
            os.rmdir(path)
        return
    if _is_junction(path):
        os.rmdir(path)
        return
    if path.is_file():
        path.unlink(missing_ok=True)
        return
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)


def remove_plugin_entry(path: Path) -> None:
    """# 删除 profile 里的插件链接/旧副本（不跟随 symlink/junction，不伤共享源）。Remove plugin entry."""
    _remove_link(Path(path))


def link_shared_plugin(src: Path, dst: Path, *, ignore_models: bool = False) -> str:
    """# 把系统插件目录链接到 profile；不支持符号链接时回退 junction/复制。Link plugin.

    Returns:
        symlink / junction / copy / same / missing
    """
    src = Path(src)
    dst = Path(dst)
    if not src.is_dir():
        return "missing"
    try:
        target = src.resolve()
    except OSError:
        target = src
    try:
        if _is_link(dst):
            try:
                if dst.resolve() == target:
                    return "same"
            except OSError:
                pass
            _remove_link(dst)
        elif dst.exists():
            _remove_link(dst)
    except OSError:
        pass
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target, dst, target_is_directory=True)
        return "symlink"
    except OSError, NotImplementedError:
        pass
    if os.name == "nt":
        try:
            proc = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(dst), str(target)],
                capture_output=True,
                timeout=60,
                check=False,
            )
            if proc.returncode == 0 and dst.is_dir():
                return "junction"
        except OSError, subprocess.SubprocessError:
            pass
        remove_plugin_entry(dst)
    ignore = list(_COPY_IGNORE)
    if ignore_models:
        ignore.append("models")
    try:
        shutil.copytree(target, dst, ignore=shutil.ignore_patterns(*ignore))
        return "copy"
    except OSError:
        return "missing"
