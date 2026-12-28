"""
# h2agent Bridge 通用辅助与常量 / h2agent Bridge shared helpers and constants

Bridge 包共享的低层工具与常量：经 ctx.module 取 store、生成/截断 ID 与文本、路径包含判断、回环端口、
环境变量读取、泳道/审批/提问/子代理超时常量与推理档位映射；供各 mixin 子模块复用。
Low-level helpers and constants shared by the Bridge package: ctx.module store access, id/text
truncation, path containment, loopback port and env parsing, lane/approval/question/agent timeouts
and the reasoning map reused by every mixin submodule.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import socket
import uuid
from pathlib import Path
from typing import Any

APPROVAL_TIMEOUT = 900.0
QUESTION_TIMEOUT = 300.0
MAX_TOOL_TEXT = 8000
REASONING_MAP = {"off": None, "low": "low", "high": "high", "max": "max"}
LANE_IDLE_SECONDS = 900.0
AGENT_PROMPT_TIMEOUT = 300.0
LANE_MAX = 6
LANE_REAP_INTERVAL = 30.0


def _store(ctx: Any) -> Any:
    """# 经 ctx.module 取 store 模块（热加载）。Load the store module via ctx.module."""
    return ctx.module.load_module("h2agent/admin/store")


def _free_loopback_port() -> int:
    """# 为泳道子代理输入通道挑选本机回环端口。Pick a loopback port for the agent bridge."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def _env_positive_float(name: str, fallback: float) -> float:
    """# 读取正浮点环境变量（缺失/非法回退默认）。Positive float env var with fallback."""
    raw = os.environ.get(name, "").strip()
    try:
        value = float(raw)
    except ValueError:
        return fallback
    return value if value > 0 else fallback


def _env_positive_int(name: str, fallback: int) -> int:
    """# 读取正整数环境变量（缺失/非法回退默认）。Positive int env var with fallback."""
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return fallback
    return value if value > 0 else fallback


def _positive_int(value: Any, fallback: int) -> int:
    """# 取正整数（非法回退默认）。Positive integer with fallback."""
    if isinstance(value, bool):
        return fallback
    try:
        parsed = int(value)
    except TypeError, ValueError:
        return fallback
    return parsed if parsed > 0 else fallback


def _uid(prefix: str) -> str:
    """# 生成资源 ID。Generate an id."""
    return f"{prefix}-{uuid.uuid4().hex[:20]}"


def _cap(text: Any, limit: int = MAX_TOOL_TEXT) -> str:
    """# 截断文本。Truncate text."""
    value = str(text or "")
    return value if len(value) <= limit else value[:limit] + "…"


def _within(path: Path, root: Path) -> bool:
    """# 路径是否在根内（含相等）。Whether path is within root."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False
