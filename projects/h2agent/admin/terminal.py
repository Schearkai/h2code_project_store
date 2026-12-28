"""
# h2agent 终端命令执行 / h2agent terminal command runner

在会话所属工作区内以当前用户身份执行单条非交互式 shell 命令；仅 system 用户且 danger-full-access 会话可用，
执行前重新校验会话归属、权限与可见工作区。每次命令独立进程（POSIX 优先 bash，Windows 使用
cmd.exe），有超时、进程树清理、合并输出、输出/命令长度上限与 ANSI 清洗；不保存命令正文。

Run one non-interactive shell command in a session workspace as the current user. Only system users
with danger-full-access sessions may use it; ownership, permission and workspace visibility are
rechecked per request. Each command gets its own process (bash on POSIX when available, cmd.exe
on Windows) with a timeout, process-tree cleanup, combined output, bounded command/output sizes and
ANSI stripping. Command text is not written to the audit detail.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import ctypes
import locale
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

DEFAULT_TIMEOUT = 60.0
MIN_TIMEOUT = 1.0
MAX_TIMEOUT = 300.0
MAX_COMMAND_CHARS = 4000
MAX_OUTPUT_BYTES = 256 * 1024
MAX_OUTPUT_CHARS = 200_000
REQUIRED_PERMISSION = "danger-full-access"

_ANSI_CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_ANSI_OSC = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")


def _decode_output(data: bytes) -> str:
    """# 解码命令输出（UTF-8 → 本地编码 → Windows OEM → 替换）。Decode terminal output."""
    if not data:
        return ""
    encodings: list[str] = ["utf-8"]
    try:
        encodings.append(locale.getpreferredencoding(False))
    except Exception:  # noqa: BLE001 - locale lookup is best-effort
        pass
    if os.name == "nt":
        try:
            encodings.append("cp" + str(ctypes.windll.kernel32.GetOEMCP()))
        except Exception:  # noqa: BLE001 - best-effort Windows code page
            pass
    seen: set[str] = set()
    for encoding in encodings:
        if not encoding or encoding.lower() in seen:
            continue
        seen.add(encoding.lower())
        try:
            return data.decode(encoding, "strict")
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", "replace")


def _clean_output(text: str) -> str:
    """# 清洗终端控制序列并统一换行。Strip ANSI controls and normalize newlines."""
    text = _ANSI_OSC.sub("", _ANSI_CSI.sub("", text))
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")


def _terminal_env() -> dict[str, str]:
    """# 构造终端子进程环境（禁用分页/颜色，避免等待输入）。Build shell environment."""
    env = os.environ.copy()
    env.setdefault("TERM", "dumb")
    env.setdefault("NO_COLOR", "1")
    env.setdefault("PAGER", "cat")
    env.setdefault("GIT_PAGER", "cat")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _posix_shell() -> str | None:
    """# POSIX 优先使用 bash，否则交给系统默认 shell。Prefer bash on POSIX."""
    if os.name == "nt":
        return None
    return shutil.which("bash") or shutil.which("sh")


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """# 尽力终止命令进程树。Best-effort process-tree termination."""
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except Exception:  # noqa: BLE001 - cleanup is best-effort
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
    try:
        proc.kill()
    except OSError:
        pass


def _resolve_timeout(value: Any) -> float:
    """# 规范化超时秒数（默认 60s，允许 1..300s）。Normalize command timeout."""
    if value is None or value == "":
        return DEFAULT_TIMEOUT
    try:
        timeout = float(value)
    except (TypeError, ValueError):
        raise ValueError("timeout 必须是数字") from None
    if timeout != timeout or timeout in (float("inf"), float("-inf")):
        raise ValueError("timeout 必须是有限数字")
    return max(MIN_TIMEOUT, min(MAX_TIMEOUT, timeout))


def _execute(command: str, cwd: Path, timeout: float) -> dict[str, Any]:
    """# 执行一条命令并收集合并后的输出。Run one command with bounded output."""
    kwargs: dict[str, Any] = {
        "shell": True,
        "cwd": str(cwd),
        "env": _terminal_env(),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
    }
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
            subprocess, "CREATE_NO_WINDOW", 0
        )
        if flags:
            kwargs["creationflags"] = flags
    else:
        shell = _posix_shell()
        if shell:
            kwargs["executable"] = shell
        kwargs["start_new_session"] = True

    started = time.monotonic()
    try:
        proc = subprocess.Popen(command, **kwargs)
    except OSError as exc:
        raise RuntimeError("无法启动终端进程：" + str(exc)[:180]) from exc

    chunks = bytearray()
    lock = threading.Lock()
    truncated = {"value": False}

    def _read_output() -> None:
        stream = proc.stdout
        if stream is None:
            return
        try:
            while True:
                chunk = stream.read(8192)
                if not chunk:
                    break
                with lock:
                    chunks.extend(chunk)
                    if len(chunks) > MAX_OUTPUT_BYTES:
                        del chunks[: len(chunks) - MAX_OUTPUT_BYTES]
                        truncated["value"] = True
        except (OSError, ValueError):
            return

    reader = threading.Thread(target=_read_output, name="h2agent-terminal-reader", daemon=True)
    reader.start()
    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(proc)
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            pass
    reader.join(timeout=2.0)
    if reader.is_alive():
        # 后台子进程仍持有输出管道：清理并标记不完整，避免请求悬挂或泄漏进程。
        _kill_tree(proc)
        truncated["value"] = True
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except OSError:
                pass
        reader.join(timeout=1.0)
    with lock:
        raw = bytes(chunks)
        was_truncated = bool(truncated["value"])
    if proc.stdout is not None and not proc.stdout.closed:
        try:
            proc.stdout.close()
        except OSError:
            pass
    duration_ms = int(max(0.0, time.monotonic() - started) * 1000)
    output = _clean_output(_decode_output(raw))
    if len(output) > MAX_OUTPUT_CHARS:
        output = output[-MAX_OUTPUT_CHARS:]
        was_truncated = True
    return {
        "output": output,
        "exit_code": proc.returncode,
        "timed_out": timed_out,
        "duration_ms": duration_ms,
        "truncated": was_truncated,
        "timeout_seconds": timeout,
    }


def _workspace_path(ctx: Any, user: str, role: str, row: dict[str, Any]) -> Path:
    """# 校验会话工作区仍存在且位于用户允许范围内。Validate the session workspace."""
    raw = str(row["workspace_path"] or "")
    if not raw:
        raise ValueError("会话没有可用工作区")
    target = Path(raw)
    if not target.is_dir():
        raise ValueError("会话工作区不存在")
    if role == "system":
        return target
    try:
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        root = Path(str(home.workspace_root(ctx, user))).resolve()
        resolved = target.resolve()
    except OSError as exc:
        raise ValueError("会话工作区不可用") from exc
    if resolved != root and root not in resolved.parents:
        raise PermissionError("会话工作区不在当前用户允许范围内")
    return resolved


def _audit(
    ctx: Any,
    user: str,
    role: str,
    session_id: str,
    command: str,
    result: dict[str, Any],
) -> None:
    """# 记录终端运行审计（不记录命令正文）。Audit terminal run without command text."""
    try:
        store = ctx.module.load_module("h2agent/admin/store")
        store.audit(
            ctx,
            user,
            role,
            "terminal.run",
            session_id,
            chars=len(command),
            exit_code=result.get("exit_code"),
            timed_out=bool(result.get("timed_out")),
            truncated=bool(result.get("truncated")),
            duration_ms=int(result.get("duration_ms") or 0),
        )
    except Exception:  # noqa: BLE001 - audit must not hide terminal output
        pass


def run(
    ctx: Any,
    user: str,
    role: str,
    session_id: Any,
    command: Any,
    timeout: Any = None,
) -> dict[str, Any]:
    """# 在会话工作区执行终端命令（权限/归属/工作区校验后）。Run a terminal command."""
    if str(role or "") != "system":
        raise PermissionError("终端仅 system 用户可用")
    sid = str(session_id or "")
    if not sid:
        raise ValueError("缺少会话 ID")
    text = str(command if command is not None else "").strip()
    if not text:
        raise ValueError("请输入要执行的命令")
    if len(text) > MAX_COMMAND_CHARS:
        raise ValueError("命令过长（最多 " + str(MAX_COMMAND_CHARS) + " 个字符）")
    if "\x00" in text:
        raise ValueError("命令包含非法字符")
    sessions = ctx.module.load(
        "h2agent/admin/sessions", class_name="SessionService", singleton=True
    )
    row = sessions._row(ctx, user, sid)
    if str(row["permission"] or "") != REQUIRED_PERMISSION:
        raise PermissionError("终端仅在 danger-full-access 会话中可用，请先切换会话权限")
    workspace = _workspace_path(ctx, user, role, row)
    timeout_value = _resolve_timeout(timeout)
    result = _execute(text, workspace, timeout_value)
    _audit(ctx, user, role, sid, text, result)
    return result
