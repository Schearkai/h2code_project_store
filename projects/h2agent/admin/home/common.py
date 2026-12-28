"""
# h2agent 主目录共享辅助 / h2agent home shared helpers

包内共享的 _pkg() 延迟包查找、store 访问、单行日志/JSON 读写、profile 就绪检查、运行时配置校验与
dsh 可执行文件定位；子模块经 _pkg() 读取包级名称以保持单测 monkeypatch 兼容。
Shared _pkg() lookup, store access, one-line/JSON IO, profile readiness, runtime config
validation and dsh executable discovery. Submodules resolve package attributes via _pkg() so
caller/test monkeypatches on the package entry keep working.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

_PACKAGE: Any = sys.modules.get(__package__) if __package__ else None


def _pkg() -> Any:
    """# 取当前 home 包模块（共享调用与单测 monkeypatch 查找）。Home package module."""
    if _PACKAGE is not None:
        return _PACKAGE
    return sys.modules[__package__]


def _store(ctx: Any) -> Any:
    """# 经 ctx.module 取 store 模块（热加载）。Load the store module via ctx.module."""
    return ctx.module.load_module("h2agent/admin/store")


def _set_home_env(env: dict[str, str], home: Path, *, nt: bool | None = None) -> None:
    """# 跨平台设置每用户 HOME 环境（Windows 同步 USERPROFILE/APPDATA/LOCALAPPDATA 等）。
    Set per-user HOME env; on Windows also USERPROFILE/HOMEDRIVE/HOMEPATH/APPDATA/LOCALAPPDATA."""
    resolved = Path(home)
    home_text = str(resolved)
    env["HOME"] = home_text
    env.setdefault("XDG_CACHE_HOME", str(resolved / ".cache"))
    env.setdefault("XDG_DATA_HOME", str(resolved / ".local" / "share"))
    env.setdefault("XDG_CONFIG_HOME", str(resolved / ".config"))
    if (os.name == "nt") if nt is None else nt:
        env["USERPROFILE"] = home_text
        drive, rest = os.path.splitdrive(home_text)
        if drive:
            env["HOMEDRIVE"] = drive
            env["HOMEPATH"] = rest or "\\"
        env["APPDATA"] = str(resolved / "AppData" / "Roaming")
        env["LOCALAPPDATA"] = str(resolved / "AppData" / "Local")


def _one_line(text: Any, limit: int = 240) -> str:
    """# 截断为单行日志文本。Truncate to a single-line log text."""
    return " ".join(str(text or "").split())[:limit]


def _write_json(path: Path, data: Any, mode: int | None = None) -> None:
    """# 原子写 JSON（可选 0600）。Atomically write JSON with optional mode."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if mode is not None:
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
    os.replace(tmp, path)


def _read_json(path: Path, default: Any) -> Any:
    """# 读 JSON（失败返回默认）。Read JSON or return a default."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return default
    return data if isinstance(data, type(default)) else default


def _spec_version(spec: str) -> str:
    """# 从 npm spec 取版本号（name@version）。Version part of an npm spec."""
    return spec.rsplit("@", 1)[-1] if "@" in spec else spec


def _profile_ready(profile_dir: Path) -> bool:
    """# profile 必需插件是否已就绪（package.json + node_modules）。Whether required profile plugins exist."""
    pkg_path = profile_dir / "package.json"
    if not pkg_path.is_file():
        return False
    pkg = _pkg()._read_json(pkg_path, {})
    if not isinstance(pkg, dict):
        return False
    deps = pkg.get("dependencies")
    if not isinstance(deps, dict):
        return False
    # profile 仅硬依赖 guard + auto-review；其他插件按普通可选插件处理。
    required = [_pkg().PROFILE_GUARD, _pkg().PROFILE_AUTO_REVIEW]
    for name in required:
        if name not in deps:
            return False
        if not (profile_dir / "node_modules" / name / "package.json").is_file():
            return False
    return True


def _runtime_value(key: str, value: Any, *, strict: bool) -> int:
    """# 校验单个运行时配置项；strict 非法抛 ValueError，否则回退默认。Validate one value."""
    item = _pkg().RUNTIME_CONFIG_SPEC[key]
    low, high = int(item["min"]), int(item["max"])
    if isinstance(value, bool) or not isinstance(value, int):
        if strict:
            raise ValueError(f"{key} 必须是整数")
        return int(item["default"])
    if value < low or value > high:
        if strict:
            raise ValueError(f"{key} 必须在 {low}–{high} 之间")
        return int(item["default"])
    return int(value)


def normalize_runtime_config(value: Any) -> dict[str, int]:
    """# 按白名单规范化运行时配置：未知键忽略、非法值回退默认。Normalize runtime config."""
    raw = value if isinstance(value, dict) else {}
    out = dict(_pkg().RUNTIME_CONFIG_DEFAULTS)
    for key in _pkg().RUNTIME_CONFIG_SPEC:
        if key in raw:
            out[key] = _pkg()._runtime_value(key, raw[key], strict=False)
    return out


def validate_runtime_config(updates: Any) -> dict[str, int]:
    """# 严格校验运行时配置更新（白名单 + 整数 + 范围）；非法抛 ValueError。Validate updates."""
    if not isinstance(updates, dict):
        raise ValueError("runtime_config 必须是对象")
    out: dict[str, int] = {}
    for key, value in updates.items():
        if key not in _pkg().RUNTIME_CONFIG_SPEC:
            raise ValueError(f"未知运行时配置项：{key}")
        out[key] = _pkg()._runtime_value(key, value, strict=True)
    return out


def _dsh_bin() -> str:
    """# 定位 dsh 可执行文件（SDK runtime）。Locate the dsh executable from the SDK runtime."""
    explicit = os.environ.get("H2AGENT_DSH_BIN", "").strip()
    if explicit:
        return explicit
    candidates: list[Path] = []
    exe = Path(sys.executable)
    for directory in (
        exe.parent,
        exe.resolve().parent,
        exe.parent / "Scripts",
        exe.resolve().parent / "Scripts",
        Path(sys.base_prefix) / "Scripts",
        Path(sys.base_prefix) / "bin",
    ):
        for name in ("dsh", "dsh.exe"):  # pip 在 Windows 生成 dsh.exe（Scripts/）
            candidates.append(directory / name)
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("dsh")
    if found:
        return found
    raise RuntimeError(
        "deepseek-harness-sdk 未安装：未找到 dsh（请安装 project/h2agent/requirements.txt 或设置 "
        "H2AGENT_DSH_BIN）"
    )
