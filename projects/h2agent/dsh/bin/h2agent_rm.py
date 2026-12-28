#!/usr/bin/env python3
"""
# h2agent rm 回收站 Shim / h2agent rm recycle-bin shim

默认将 rm 目标移动到 .h2/trash/<user>/<run-id>/<原路径> 并写 manifest；读取
.h2/users/<user>/h2agent-settings.json 的 rm_to_trash（缺失默认 true），关闭时
调用真实 rm。保持常见 -r/-f/-rf/-- 语义与退出码；无法识别的选项失败关闭，不删除。
The shim moves rm targets into per-user trash with a manifest. It reads rm_to_trash from
user settings (default true) and delegates to the real rm when disabled. Unknown or
interactive options fail closed without deleting. Guard core/role checks run before rm;
the shim refuses root, .h2 root/ancestors and trash paths to avoid moving its own state.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_RM_TO_TRASH = True
VERSION = 1
PROTECTED_ANCESTORS: tuple[str, ...] = ()


def _err(message: str) -> None:
    """# 输出错误到 stderr。Write an error line to stderr."""
    sys.stderr.write(f"rm: {message}\n")


def _iso_now() -> str:
    """# 当前 UTC 时间 ISO 字符串。Current UTC timestamp."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def _read_settings(path: str | os.PathLike[str]) -> dict[str, Any]:
    """# 读取用户设置（失败返回空 dict）。Read user settings safely."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def setting_rm_to_trash(settings_path: str | os.PathLike[str], default: bool) -> bool:
    """# 解析 rm_to_trash（缺失/非法使用默认）。Resolve rm_to_trash setting."""
    settings = _read_settings(settings_path)
    for key in ("rm_to_trash", "rmToTrash"):
        if key not in settings:
            continue
        value = settings[key]
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"true", "1", "yes", "on"}:
                return True
            if lowered in {"false", "0", "no", "off"}:
                return False
    return default


def default_paths(user: str, home: str) -> dict[str, str]:
    """# 由 user 与 .h2 根推导设置/回收站路径（兼容两种设置布局）。Derive settings paths."""
    home_path = Path(home).expanduser()
    legacy = home_path / "users" / user / "h2agent-settings.json"
    nested = home_path / "users" / user / "h2agent" / "settings.json"
    settings = legacy if legacy.exists() or not nested.exists() else nested
    return {
        "settings": str(settings),
        "trash": str(home_path / "trash" / user),
    }


def parse_cli(argv: list[str]) -> tuple[dict[str, Any], list[str]]:
    """# 解析 shim 自身选项（仅在 -- 之前；-- 后全部交给 rm）。Parse shim options."""
    options: dict[str, Any] = {
        "user": os.environ.get("H2AGENT_USER", ""),
        "home": os.environ.get("H2AGENT_HOME", ""),
        "settings": os.environ.get("H2AGENT_SETTINGS", ""),
        "trash_dir": os.environ.get("H2AGENT_TRASH_DIR", ""),
        "real_rm": os.environ.get("H2AGENT_REAL_RM", ""),
        "force_trash": None,
        "rm_args": [],
    }
    shim_options = {
        "--user",
        "--home",
        "--settings",
        "--trash-dir",
        "--real-rm",
        "--trash",
        "--no-trash",
    }
    if argv and argv[0] in shim_options:
        if "--" in argv:
            split = argv.index("--")
            own, rm_args = argv[:split], argv[split + 1 :]
        else:
            own, rm_args = argv, []
    else:
        own, rm_args = [], argv
    index = 0
    while index < len(own):
        item = own[index]
        if item in {"--user", "--home", "--settings", "--trash-dir", "--real-rm"}:
            if index + 1 >= len(own):
                raise ValueError(f"missing value for {item}")
            key = item[2:].replace("-", "_")
            options[key] = own[index + 1]
            index += 2
            continue
        if item == "--trash":
            options["force_trash"] = True
        elif item == "--no-trash":
            options["force_trash"] = False
        else:
            raise ValueError(f"unknown shim option {item}")
        index += 1
    options["rm_args"] = rm_args
    return options, rm_args


def parse_rm_args(args: list[str]) -> dict[str, Any]:
    """# 解析常见 rm 选项；未知/交互选项标记 bad。Parse rm flags."""
    targets: list[str] = []
    recursive = False
    force = False
    verbose = False
    dir_flag = False
    help_flag = False
    bad = False
    end = False
    for arg in args:
        if end or not arg.startswith("-") or arg == "-":
            targets.append(arg)
            continue
        if arg == "--":
            end = True
            continue
        if arg.startswith("--"):
            name = arg.split("=", 1)[0]
            if name == "--recursive":
                recursive = True
            elif name == "--force":
                force = True
            elif name == "--verbose":
                verbose = True
            elif name == "--dir":
                dir_flag = True
            elif name in {"--preserve-root", "--no-preserve-root", "--one-file-system"}:
                pass
            elif name in {"--help", "--version"}:
                help_flag = True
            else:
                bad = True
            continue
        for char in arg[1:]:
            if char in {"r", "R"}:
                recursive = True
            elif char == "f":
                force = True
            elif char == "v":
                verbose = True
            elif char == "d":
                dir_flag = True
            else:
                bad = True
    return {
        "targets": targets,
        "recursive": recursive,
        "force": force,
        "verbose": verbose,
        "dir": dir_flag,
        "help": help_flag,
        "bad": bad,
    }


def find_real_rm(shim_path: str | None = None) -> str | None:
    """# 查找真实 rm，避免递归到本 shim。Find a real rm binary avoiding this shim."""
    override = os.environ.get("H2AGENT_REAL_RM", "").strip()
    candidates: list[str] = []
    if override:
        candidates.append(override)
    candidates.extend(["/bin/rm", "/usr/bin/rm"])
    found = shutil.which("rm")
    if found:
        candidates.append(found)
    own = {os.path.realpath(shim_path)} if shim_path else set()
    own.add(os.path.realpath(__file__))
    script_dir = Path(__file__).resolve().parent
    for alias in ("rm", "rm.cmd"):
        alias_path = script_dir / alias
        if alias_path.exists():
            own.add(os.path.realpath(alias_path))
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if not path.is_absolute() or not path.exists() or not os.access(path, os.X_OK):
            continue
        real = os.path.realpath(candidate)
        if real in own:
            continue
        if path.name == "h2agent_rm.py":
            continue
        return candidate
    return None


def run_real_rm(real_rm: str, args: list[str]) -> int:
    """# 调用真实 rm 透传输出与退出码。Run the real rm preserving exit code."""
    try:
        completed = subprocess.run([real_rm, *args], check=False)
    except OSError as exc:
        _err(f"cannot execute real rm {real_rm}: {exc}")
        return 1
    return int(completed.returncode)


def _norm_abs(raw: str) -> str:
    """# 词法规范化绝对路径（不跟随符号链接）。Lexically normalize an absolute target."""
    return os.path.normpath(os.path.abspath(os.path.expanduser(raw)))


def _is_root(path: str) -> bool:
    """# 是否为根目录/盘符根。Return whether path is a filesystem root."""
    return os.path.dirname(path) == path


def _is_protected(path: str, home: str, trash_dir: str) -> bool:
    """# 拒绝移动根目录、.h2 根/祖先、回收站路径所在祖先。Refuse moving protected state."""
    if _is_root(path):
        return True
    home_abs = _norm_abs(home) if home else ""
    trash_abs = _norm_abs(trash_dir)
    for base in (home_abs, trash_abs):
        if not base:
            continue
        if path == base or base == path or base.startswith(path.rstrip(os.sep) + os.sep):
            return True
    if home_abs and (path == home_abs or home_abs.startswith(path.rstrip(os.sep) + os.sep)):
        return True
    return False


def _is_under(path: str, root: str) -> bool:
    """# 判断 path 是否位于 root 下。Return whether path is under root."""
    if path == root:
        return True
    return path.startswith(root.rstrip(os.sep) + os.sep)


def _stored_relative(abs_path: str) -> str:
    """# 将绝对路径转为回收站内相对存储路径（保留原路径结构）。Map abs path into run dir."""
    drive, rest = os.path.splitdrive(abs_path)
    rest = rest.lstrip("/\\")
    if drive:
        drive_name = drive.rstrip(":\\/").replace(":", "_")
        rest = os.path.join(drive_name, rest) if rest else drive_name
    return rest


def _move_to_trash(source: str, destination: Path) -> None:
    """# 移动文件/目录/符号链接到回收站（跨盘时复制后删除）。Move target into trash."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(source, destination)
        return
    except OSError:
        pass
    if os.path.islink(source):
        try:
            link_target = os.readlink(source)
            os.symlink(link_target, destination)
            os.unlink(source)
            return
        except OSError:
            # Windows 无符号链接权限/跨盘：按目标内容复制后删除链接。
            try:
                if os.path.isdir(source):
                    shutil.copytree(source, destination, symlinks=(os.name != "nt"))
                    shutil.rmtree(source)
                else:
                    shutil.copy2(source, destination, follow_symlinks=True)
                    os.unlink(source)
                return
            except OSError:
                pass
    if os.path.isdir(source):
        try:
            shutil.copytree(source, destination, symlinks=(os.name != "nt"))
        except OSError:
            if destination.exists():
                shutil.rmtree(destination, ignore_errors=True)
            shutil.copytree(source, destination, symlinks=False, ignore_dangling_symlinks=True)
        shutil.rmtree(source)
        return
    shutil.copy2(source, destination, follow_symlinks=False)
    os.unlink(source)


def _write_manifest(manifest_path: Path, payload: dict[str, Any]) -> None:
    """# 原子写入 manifest。Atomically write manifest JSON."""
    temp = manifest_path.with_name(manifest_path.name + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, manifest_path)


class TrashRun:
    """# 单次 rm 调用的回收站记录器。One trash run with lazy manifest creation."""

    def __init__(self, user: str, trash_dir: str, original_args: list[str]) -> None:
        """# 初始化 run id 与元数据（首次成功移动时创建目录）。Init lazy run state."""
        self.user = user
        self.trash_root = Path(trash_dir).expanduser()
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.run_id = f"{stamp}-{secrets.token_hex(3)}"
        self.run_dir = self.trash_root / self.run_id
        self.manifest_path = self.run_dir / "manifest.json"
        self.payload: dict[str, Any] = {
            "version": VERSION,
            "user": user,
            "runId": self.run_id,
            "createdAt": _iso_now(),
            "cwd": os.getcwd(),
            "argv": original_args,
            "entries": [],
        }
        self.created = False

    def _ensure(self) -> None:
        """# 首次使用时创建 run 目录与 manifest。Create run dir lazily."""
        if not self.created:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            self.created = True
        _write_manifest(self.manifest_path, self.payload)

    def size(self) -> int:
        """# 已记录条目数。Number of recorded entries."""
        return len(self.payload["entries"])

    def record(self, entry: dict[str, Any]) -> None:
        """# 记录一次成功移动并刷新 manifest。Record one move and persist manifest."""
        self.payload["entries"].append(entry)
        self._ensure()

    def write(self) -> None:
        """# 刷新 manifest。Persist manifest."""
        if self.created:
            _write_manifest(self.manifest_path, self.payload)


def trash_args(
    args: list[str],
    *,
    user: str,
    home: str,
    trash_dir: str,
    run: TrashRun,
    parsed: dict[str, Any],
) -> int:
    """# 执行回收站移动；返回退出码。Move rm targets into trash and return status."""
    status = 0
    cwd = os.getcwd()
    for raw in parsed["targets"]:
        target = _norm_abs(os.path.join(cwd, raw) if not os.path.isabs(raw) else raw)
        if _is_protected(target, home, trash_dir):
            _err(f"refusing to remove protected path '{raw}'")
            status = 1
            continue
        if not os.path.lexists(target):
            if parsed["force"]:
                continue
            _err(f"cannot remove '{raw}': No such file or directory")
            status = 1
            continue
        is_link = os.path.islink(target)
        is_dir = os.path.isdir(target) and not is_link
        if is_dir and not parsed["recursive"]:
            if not parsed["dir"]:
                _err(f"cannot remove '{raw}': Is a directory")
                status = 1
                continue
            try:
                if any(os.scandir(target)):
                    _err(f"cannot remove '{raw}': Directory not empty")
                    status = 1
                    continue
            except OSError as exc:
                _err(f"cannot remove '{raw}': {exc}")
                status = 1
                continue
        try:
            relative = _stored_relative(target)
            if not relative:
                raise OSError("empty target path")
            destination = run.run_dir / relative
            if destination.exists() or destination.is_symlink():
                suffix = 1
                while destination.exists() or destination.is_symlink():
                    destination = run.run_dir / f"{relative}.{suffix}"
                    suffix += 1
            existed = os.path.lexists(target)
            _move_to_trash(target, destination)
            kind = "symlink" if is_link else ("dir" if is_dir else "file")
            entry = {
                "originalPath": target,
                "rawArgument": raw,
                "storedPath": str(destination.relative_to(run.run_dir)),
                "type": kind,
                "existed": existed,
                "removedAt": _iso_now(),
            }
            run.record(entry)
            if parsed["verbose"]:
                sys.stdout.write(f"removed '{raw}'\n")
        except OSError as exc:
            _err(f"cannot remove '{raw}': {exc}")
            status = 1
    return status


def _windows_delete(args: list[str]) -> int:
    """# Windows 无真实 rm 时的直接删除回退。Direct deletion fallback for Windows."""
    parsed = parse_rm_args(args)
    if parsed["bad"]:
        _err("unsupported or interactive option")
        return 2
    status = 0
    for raw in parsed["targets"]:
        target = _norm_abs(raw)
        if not os.path.lexists(target):
            if parsed["force"]:
                continue
            _err(f"cannot remove '{raw}': No such file or directory")
            status = 1
            continue
        try:
            if os.path.islink(target) or not os.path.isdir(target):
                os.unlink(target)
            elif parsed["recursive"] or parsed["dir"]:
                shutil.rmtree(target)
            else:
                _err(f"cannot remove '{raw}': Is a directory")
                status = 1
                continue
        except OSError as exc:
            _err(f"cannot remove '{raw}': {exc}")
            status = 1
    return status


def _derive_home(options: dict[str, Any]) -> str:
    """# 推导 .h2 根：env/选项优先，其次脚本位于 .h2/bin 时取上两级。Derive .h2 root."""
    if options.get("home"):
        return str(options["home"])
    script = Path(__file__).resolve()
    if script.parent.name == "bin" and (script.parent.parent / "users").exists():
        return str(script.parent.parent)
    return ""


def main(argv: list[str] | None = None) -> int:
    """# 入口：解析环境/选项，按设置决定回收站或真实删除。Shim entry point."""
    raw_args = list(sys.argv[1:] if argv is None else argv)
    try:
        options, rm_args = parse_cli(raw_args)
    except ValueError as exc:
        _err(str(exc))
        return 2
    user = str(options.get("user") or "").strip()
    home = _derive_home(options)
    if not user:
        _err("H2AGENT_USER is not set; refusing to run without a user")
        return 1
    if not home:
        _err("H2AGENT_HOME is not set; cannot locate .h2 state")
        return 1
    derived = default_paths(user, home)
    settings_path = options.get("settings") or derived["settings"]
    trash_dir = options.get("trash_dir") or derived["trash"]
    if options.get("force_trash") is None:
        use_trash = setting_rm_to_trash(settings_path, DEFAULT_RM_TO_TRASH)
    else:
        use_trash = bool(options["force_trash"])
    real_rm = options.get("real_rm") or find_real_rm()
    if not use_trash:
        if real_rm:
            return run_real_rm(str(real_rm), rm_args)
        if os.name == "nt":
            return _windows_delete(rm_args)
        _err("real rm not found; refusing to delete")
        return 1
    parsed = parse_rm_args(rm_args)
    if parsed["help"] and not parsed["targets"]:
        if real_rm:
            return run_real_rm(str(real_rm), rm_args)
        return 0
    if parsed["bad"]:
        _err("unsupported or interactive option; nothing removed")
        return 2
    if not parsed["targets"]:
        if real_rm:
            return run_real_rm(str(real_rm), rm_args)
        _err("missing operand")
        return 1
    run = TrashRun(user, trash_dir, rm_args)
    return trash_args(
        rm_args,
        user=user,
        home=home,
        trash_dir=trash_dir,
        run=run,
        parsed=parsed,
    )


if __name__ == "__main__":
    sys.exit(main())
