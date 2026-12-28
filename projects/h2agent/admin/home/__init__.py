"""
# h2agent 主目录与运行时包入口 / h2agent home and runtime package entry

原 admin/home.py 按职责拆分为本包：constants（版本/规格/白名单/默认设置）、common（_pkg、JSON/日志/
profile 就绪/运行时配置校验/dsh 定位）、layout（路径/策略/用户设置）、workspaces（.h2 与每用户工作区/
技能/守卫与功能插件同步）、runtime（运行环境与守卫配置）、profile（DSH profile 播种/安装）、service（Home
组合）。本入口只做 re-export，保持原模块全部公开/私有名称、方法与调用方，ModuleLoader ref
h2agent/admin/home 继续可用；子模块通过 _pkg() 读取包级名称，包属性 monkeypatch 语义不变。
Former admin/home.py split into constants, common, layout, workspaces, runtime, profile and
service; this entry only re-exports every original public/private module-level name so callers,
tests and the h2agent/admin/home ModuleLoader ref keep working. Submodules resolve package
attributes through _pkg() to preserve package-level monkeypatch semantics.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

from .common import (
    _dsh_bin,
    _one_line,
    _profile_ready,
    _read_json,
    _runtime_value,
    _set_home_env,
    _spec_version,
    _store,
    _write_json,
    normalize_runtime_config,
    validate_runtime_config,
)
from .constants import (
    _FALLBACK_MODEL,
    AUTO_REVIEW_SPEC,
    DEFAULT_USER_SETTINGS,
    GUARD_VERSION,
    PROFILE_AUTO_REVIEW,
    PROFILE_GUARD,
    PROFILE_VERSION,
    RUNTIME_CONFIG_DEFAULTS,
    RUNTIME_CONFIG_SPEC,
    SDK_VERSION,
    SUBAGENT_DSH_SDK_PKG,
    SUBAGENT_DSH_SDK_SPEC,
)
from .service import Home

__all__ = [
    "AUTO_REVIEW_SPEC",
    "Any",
    "DEFAULT_USER_SETTINGS",
    "GUARD_VERSION",
    "Home",
    "PROFILE_AUTO_REVIEW",
    "PROFILE_GUARD",
    "PROFILE_VERSION",
    "Path",
    "RUNTIME_CONFIG_DEFAULTS",
    "RUNTIME_CONFIG_SPEC",
    "SDK_VERSION",
    "SUBAGENT_DSH_SDK_PKG",
    "SUBAGENT_DSH_SDK_SPEC",
    "_FALLBACK_MODEL",
    "_dsh_bin",
    "_one_line",
    "_profile_ready",
    "_read_json",
    "_runtime_value",
    "_set_home_env",
    "_spec_version",
    "_store",
    "_write_json",
    "json",
    "normalize_runtime_config",
    "os",
    "shutil",
    "stat",
    "subprocess",
    "sys",
    "validate_runtime_config",
]
