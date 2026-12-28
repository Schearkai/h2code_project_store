"""
# Computer Use 运行条件探测 / Computer Use runtime requirement probe

Server-side, system-only helpers for the plugin page's Computer Use status card. The probe starts
the same DSH cua-mcp profile the plugin uses, calls only cua.getCapabilities(), and maps the result
onto OS-specific requirement items. It never requests permissions and never dispatches desktop
input; installation, OS authorization and guard approval stay in their existing layers.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from .bundles import _package_root, bundles_for_user, plugin_mcp_servers
from .common import _home

if os.name == "nt":
    from ctypes import wintypes
else:
    wintypes = None


_PLUGIN_NAME = "computer-use"
_MCP_SERVER_NAME = "cua"
_STATUS_MARKER = "H2A_CUA_STATUS|"
_ERROR_LIMIT = 800
_INIT_TIMEOUT_SECONDS = 30.0
_TOOL_TIMEOUT_SECONDS = 30.0
_PROBE_LOCK = threading.Lock()
_CAPABILITY_CODE = """const c = await cua.getCapabilities();
const p = c.permissions || {};
const v = (x) => (x === undefined || x === null ? "" : String(x));
const fields = [
  "H2A_CUA_STATUS",
  v(c.platform),
  v(p.accessibility ?? c.accessibility),
  v(p.screenRecording ?? c.screenRecording),
  v(c.sessionLocked),
  v(c.elevated ?? p.elevated),
  v(c.captureAvailable ?? p.captureAvailable),
  v(c.appLevelAccessibility),
  v(c.systemInput),
];
inspect(fields.join("|"));
"""


def _platform_name() -> str:
    """# 当前平台归一化名。Normalized host platform."""
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    return "other"


def _arch_name() -> str:
    """# 当前机器架构的 helper 目录后缀。Host architecture directory suffix."""
    machine = platform.machine().lower()
    if machine in {"arm64", "aarch64"}:
        return "arm64"
    if machine in {"x86_64", "amd64", "x64"}:
        return "x64"
    return machine or "arm64"


def _mac_helper_app(root: Path) -> Path:
    """# 取 macOS 内置 helper 应用路径。Locate the bundled macOS helper app."""
    helpers = root / "helpers"
    preferred = helpers / ("darwin-" + _arch_name()) / "DSH Computer Use.app"
    if preferred.is_dir():
        return preferred
    if helpers.is_dir():
        for child in sorted(helpers.glob("darwin-*")):
            candidate = child / "DSH Computer Use.app"
            if candidate.is_dir():
                return candidate
    return preferred


def _windows_elevated() -> bool | None:
    """# 检测当前 Windows 进程是否已提升。Detect whether the current process is elevated."""
    if os.name != "nt":
        return None
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        advapi32.OpenProcessToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.GetTokenInformation.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        advapi32.GetTokenInformation.restype = wintypes.BOOL
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)
        ):
            return None
        try:
            elevation = wintypes.DWORD()
            size = wintypes.DWORD()
            if not advapi32.GetTokenInformation(
                token,
                20,
                ctypes.byref(elevation),
                ctypes.sizeof(elevation),
                ctypes.byref(size),
            ):
                return None
            return bool(elevation.value)
        finally:
            kernel32.CloseHandle(token)
    except Exception:  # noqa: BLE001 - platform API best effort
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:  # noqa: BLE001 - unknown elevation
            return None


def _clean_error(value: Any, limit: int = _ERROR_LIMIT) -> str:
    """# 清理错误文本用于展示。Trim and bound an error message for display."""
    text = str(value or "").strip()
    if len(text) > limit:
        return text[:limit] + "…"
    return text


def _flag_from_token(token: str) -> bool | None:
    """# 把标记布尔值解析为三态。Parse a marker boolean token."""
    text = str(token or "").strip().strip("'\"").lower()
    if text == "true":
        return True
    if text == "false":
        return False
    return None


def _parse_capability_text(text: str) -> tuple[dict[str, Any] | None, str]:
    """# 解析 cua 能力标记。Parse the fixed CUA capability marker."""
    source = str(text or "")
    position = source.find(_STATUS_MARKER)
    if position < 0:
        return None, "CUA MCP 未返回权限检测标记。"
    line = source[position + len(_STATUS_MARKER):].splitlines()[0]
    line = line.strip().strip("'\"")
    fields = [part.strip().strip("'\"") for part in line.split("|")]
    if len(fields) < 8:
        return None, "CUA 能力返回字段不完整。"
    return {
        "platform": fields[0].strip().lower() or None,
        "permissions": {
            "accessibility": _flag_from_token(fields[1]),
            "screenRecording": _flag_from_token(fields[2]),
        },
        "session_locked": _flag_from_token(fields[3]),
        "elevated": _flag_from_token(fields[4]),
        "capture_available": _flag_from_token(fields[5]),
        "app_level_accessibility": _flag_from_token(fields[6]),
        "system_input": _flag_from_token(fields[7]),
    }, ""


def _extract_tool_text(response: dict[str, Any]) -> str:
    """# 提取工具返回文本。Extract tool result text."""
    result = response.get("result")
    if not isinstance(result, dict):
        return ""
    chunks: list[str] = []
    for item in result.get("content") or []:
        if isinstance(item, dict) and item.get("type") == "text":
            chunks.append(str(item.get("text") or ""))
    return "\n".join(chunks)


def _rpc_error(response: dict[str, Any]) -> str:
    """# 取 JSON-RPC 错误文本。Get a JSON-RPC error message."""
    error = response.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error or "")


def _probe_mcp(entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """# 启动 DSH cua-mcp 并只读取 getCapabilities。Probe cua-mcp with a fixed read-only program."""
    command = str(entry.get("command") or "").strip()
    if not command:
        return None, "Computer Use 的 cua MCP 命令为空。"
    args = [str(arg) for arg in (entry.get("args") or [])]
    env = os.environ.copy()
    extra = entry.get("env")
    if isinstance(extra, dict):
        env.update({str(key): str(value) for key, value in extra.items()})
    creation_flags = 0
    if os.name == "nt":
        creation_flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0) or 0)
    with tempfile.TemporaryDirectory(prefix="h2a-cua-check-") as tmp:
        # Reuse the plugin's configured DSH home when present; otherwise isolate a temporary one.
        env.setdefault("DSH_HOME", str(Path(tmp) / "dsh-home"))
        try:
            proc = subprocess.Popen(
                [command, *args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=creation_flags,
                start_new_session=os.name != "nt",
            )
        except Exception as exc:  # noqa: BLE001 - subprocess boundary
            return None, "无法启动 CUA MCP 检查进程：" + _clean_error(exc)
        lines: queue.Queue[str | None] = queue.Queue()
        stderr_tail: list[str] = []

        def read_stdout() -> None:
            """# 读 MCP stdout。Drain MCP stdout."""
            try:
                for line in iter(proc.stdout.readline, ""):
                    lines.put(line)
            except Exception:  # noqa: BLE001 - process teardown
                pass
            finally:
                lines.put(None)

        def read_stderr() -> None:
            """# 收集有限 stderr。Keep a bounded stderr tail."""
            try:
                for line in iter(proc.stderr.readline, ""):
                    stderr_tail.append(line.rstrip())
                    if len(stderr_tail) > 30:
                        del stderr_tail[:10]
            except Exception:  # noqa: BLE001 - process teardown
                pass

        threading.Thread(target=read_stdout, name="h2a-cua-probe-out", daemon=True).start()
        threading.Thread(target=read_stderr, name="h2a-cua-probe-err", daemon=True).start()

        def send(payload: dict[str, Any]) -> None:
            """# 发一行 JSON-RPC。Send one JSON-RPC line."""
            assert proc.stdin is not None
            proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            proc.stdin.flush()

        def wait_for(request_id: int, timeout: float) -> dict[str, Any]:
            """# 等指定 JSON-RPC 响应。Wait for one response id."""
            deadline = time.monotonic() + timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("CUA MCP 响应超时。")
                try:
                    line = lines.get(timeout=min(remaining, 1.0))
                except queue.Empty:
                    if proc.poll() is not None and not lines.qsize():
                        detail = ("\n".join(stderr_tail[-3:]) or "").strip()
                        raise RuntimeError(
                            "CUA MCP 进程提前退出" + ("：" + detail if detail else "")
                        ) from None
                    continue
                if line is None:
                    detail = ("\n".join(stderr_tail[-3:]) or "").strip()
                    raise RuntimeError("CUA MCP 进程已退出" + ("：" + detail if detail else ""))
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict) and message.get("id") == request_id:
                    return message

        try:
            send(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "h2agent-cua-status", "version": "1.0"},
                    },
                }
            )
            try:
                initialized = wait_for(1, _INIT_TIMEOUT_SECONDS)
            except TimeoutError:
                return None, "CUA MCP 初始化超时（" + str(int(_INIT_TIMEOUT_SECONDS)) + " 秒）。"
            if initialized.get("error"):
                return None, "CUA MCP 初始化失败：" + _clean_error(_rpc_error(initialized))
            send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
            send(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "cua_run_code",
                        "arguments": {
                            "description": "Read CUA capabilities for the plugin status page",
                            "code": _CAPABILITY_CODE,
                        },
                    },
                }
            )
            try:
                response = wait_for(2, _TOOL_TIMEOUT_SECONDS)
            except TimeoutError:
                return None, (
                    "CUA MCP getCapabilities 超过 "
                    + str(int(_TOOL_TIMEOUT_SECONDS))
                    + " 秒未响应。"
                )
            if response.get("error"):
                return None, "CUA MCP 调用失败：" + _clean_error(_rpc_error(response))
            result = response.get("result")
            tool_text = _extract_tool_text(response)
            if isinstance(result, dict) and result.get("isError"):
                return None, "CUA capabilities 读取失败：" + _clean_error(tool_text or "未知错误")
            capabilities, parse_error = _parse_capability_text(tool_text)
            if parse_error:
                return None, _clean_error(tool_text or parse_error)
            return capabilities, ""
        except TimeoutError as exc:
            return None, _clean_error(exc)
        except Exception as exc:  # noqa: BLE001 - process boundary
            return None, _clean_error(exc)
        finally:
            try:
                if proc.stdin is not None:
                    proc.stdin.close()
            except Exception:  # noqa: BLE001 - best effort
                pass
            if os.name != "nt":
                try:
                    proc.wait(timeout=1)
                except Exception:  # noqa: BLE001 - best effort
                    pass
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                except Exception:  # noqa: BLE001 - fallback to the direct handle
                    proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:  # noqa: BLE001 - best effort
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except Exception:  # noqa: BLE001 - best effort
                        proc.kill()
                    try:
                        proc.wait(timeout=2)
                    except Exception:  # noqa: BLE001 - best effort
                        pass
            else:
                try:
                    proc.wait(timeout=2)
                except Exception:  # noqa: BLE001 - fallback to the direct handle
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:  # noqa: BLE001 - best effort
                        proc.kill()
                        try:
                            proc.wait(timeout=2)
                        except Exception:  # noqa: BLE001 - best effort
                            pass


def cua_status(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# 返回 CUA 插件页所需的平台权限/运行状态。Build the plugin-page CUA status payload."""
    if str(role) != "system":
        raise PermissionError("Computer Use 状态检测仅对 system 用户开放")
    platform_name = _platform_name()
    supported = platform_name in {"macos", "windows"}
    guidance_module = ctx.module.load_module("h2agent/admin/cua_guidance")
    entries = bundles_for_user(ctx, user, role)
    item = next(
        (entry for entry in entries if str(entry.get("name") or "") == _PLUGIN_NAME),
        None,
    )
    if item is None:
        return {
            "plugin": _PLUGIN_NAME,
            "installed": False,
            "platform": platform_name,
            "supported": supported,
            "enabled": False,
            "probed": False,
            "checked_at": time.time(),
            "probe_error": "",
            "summary": "未安装 Computer Use 插件。",
            "items": [],
            "notes": [],
            "helper_path": "",
        }

    enabled = bool(item.get("enabled"))
    home = _home(ctx)
    try:
        root = _package_root(ctx, home, user, item)
    except Exception:  # noqa: BLE001 - installed plugin path fallback
        root = home.plugins_dir(ctx) / _PLUGIN_NAME
    helper_path = ""
    if platform_name == "macos":
        helper_path = str(_mac_helper_app(root))
    elevated = _windows_elevated() if platform_name == "windows" else None
    capabilities: dict[str, Any] | None = None
    error = ""
    if enabled and supported:
        try:
            servers = plugin_mcp_servers(ctx, user, role)
        except Exception as exc:  # noqa: BLE001 - plugin config boundary
            servers = []
            error = "无法读取 CUA MCP 配置：" + _clean_error(exc)
        entry = next(
            (
                server
                for server in servers
                if str(server.get("server_name") or "") == _MCP_SERVER_NAME
                and str(server.get("transport") or "stdio") == "stdio"
            ),
            None,
        )
        if entry is None:
            if not error:
                error = "Computer Use 的 cua MCP 资源未启用或未加载；请确认插件及其 MCP 资源均已开启。"
        else:
            with _PROBE_LOCK:
                capabilities, error = _probe_mcp(entry)
            if capabilities and isinstance(capabilities.get("elevated"), bool):
                elevated = capabilities["elevated"]
    guidance = guidance_module.build_guidance(
        platform_name,
        enabled=enabled,
        helper_path=helper_path,
        probe=capabilities,
        error=error,
        elevated=elevated,
    )
    return {
        "plugin": _PLUGIN_NAME,
        "installed": True,
        "platform": platform_name,
        "supported": supported,
        "enabled": enabled,
        "probed": capabilities is not None,
        "checked_at": time.time(),
        "probe_error": error,
        "elevated": elevated,
        "helper_path": str(guidance.get("helper_path") or helper_path or ""),
        "summary": str(guidance.get("summary") or ""),
        "items": guidance.get("items") or [],
        "notes": guidance.get("notes") or [],
    }


__all__ = ["cua_status"]
