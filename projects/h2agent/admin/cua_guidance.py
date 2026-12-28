"""
# Computer Use 系统要求与平台提示 / Computer Use system requirements and OS guidance

Pure, read-only builder for the plugin page's CUA status check. Inputs are the detected platform,
whether the plugin is enabled, the helper path, probe output and process elevation. It returns
actionable OS-specific items without changing system state or moving desktop input.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

_SUPPORTED = {"macos", "windows"}
_PLATFORM_LABELS = {"macos": "macOS", "windows": "Windows", "linux": "Linux"}


def _platform_name(value: Any) -> str:
    """# 归一化平台名。Normalize a platform name."""
    text = str(value or "").strip().lower()
    if text in {"macos", "darwin", "darwin-arm64", "darwin-x64"}:
        return "macos"
    if text in {"windows", "win32", "win"}:
        return "windows"
    if text == "linux":
        return "linux"
    return "other"


def _flag(value: Any) -> bool | None:
    """# 把能力标记归一化为三态布尔。Normalize a capability flag to true/false/unknown."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"true", "1", "yes"}:
            return True
        if text in {"false", "0", "no"}:
            return False
    return None


def _entry(
    item_id: str,
    label: str,
    state: str,
    required: bool,
    detail: str,
    steps: list[str] | None = None,
) -> dict[str, Any]:
    """# 构造一个要求项。Build one requirement item."""
    return {
        "id": item_id,
        "label": label,
        "state": state,
        "required": bool(required),
        "detail": detail,
        "steps": list(steps or []),
    }


def _mac_steps(permission: str, app_name: str) -> list[str]:
    """# macOS 权限操作步骤。Authorization steps for one macOS permission."""
    if permission == "screenRecording":
        pane = "系统设置 → 隐私与安全性 → 录屏与系统录音（旧版为“屏幕录制”）"
        restart = "macOS 可能要求退出并重新打开 CUA helper；完成后点击“重新检测”。"
    else:
        pane = "系统设置 → 隐私与安全性 → 辅助功能"
        restart = "授权后点击“重新检测”；必要时退出并重新启动 h2agent 或 CUA helper。"
    return [
        "打开 " + pane + "。",
        "把上面的 " + app_name + " 加入列表并开启；如果已有同名旧项，先移除旧项，再从插件路径重新添加。",
        restart,
    ]


def _mac(
    *,
    enabled: bool,
    helper_path: str,
    probe: dict[str, Any] | None,
    error: str,
) -> dict[str, Any]:
    """# 生成 macOS 的 CUA 权限提示。Build macOS CUA guidance."""
    app_path = Path(helper_path) if helper_path else None
    app_name = app_path.name if app_path is not None else "DSH Computer Use.app"
    capabilities = probe if isinstance(probe, dict) else None
    permissions = (capabilities or {}).get("permissions") or {}
    accessibility = (
        _flag(permissions.get("accessibility")) if isinstance(permissions, dict) else None
    )
    screen_recording = (
        _flag(permissions.get("screenRecording")) if isinstance(permissions, dict) else None
    )
    session_locked = _flag((capabilities or {}).get("session_locked"))
    confirmed = bool(enabled and capabilities is not None)
    unknown = bool(enabled and capabilities is not None and error)

    def state(value: bool | None) -> str:
        if not enabled:
            return "pending"
        if unknown or value is None:
            return "unknown"
        return "ok" if value else "missing"

    access_state = state(accessibility)
    screen_state = state(screen_recording)

    def permission_item(
        item_id: str,
        label: str,
        state_name: str,
        ok_detail: str,
        miss_detail: str,
        pending_detail: str,
    ) -> dict[str, Any]:
        if state_name == "ok":
            detail = ok_detail
        elif state_name == "missing":
            detail = miss_detail
        elif state_name == "pending":
            detail = pending_detail
        else:
            detail = "未能确认" + label + "状态；请点击“重新检测”。"
        steps = [] if state_name == "ok" else _mac_steps(
            "screenRecording" if item_id == "screenRecording" else "accessibility", app_name
        )
        return _entry(item_id, label, state_name, True, detail, steps)

    items = [
        permission_item(
            "accessibility",
            "辅助功能（Accessibility）",
            access_state,
            "CUA helper 已获得辅助功能权限。",
            "CUA helper 尚未获得辅助功能权限；没有它无法读取或操作界面控件。",
            "启用后会自动检测辅助功能权限。macOS 需要把 CUA helper 加入辅助功能。",
        ),
        permission_item(
            "screenRecording",
            "屏幕录制（Screen Recording）",
            screen_state,
            "CUA helper 已获得屏幕录制权限。",
            "CUA helper 尚未获得屏幕录制权限；没有它无法捕获窗口画面。",
            "启用后会自动检测屏幕录制权限。macOS 需要把 CUA helper 加入录屏与系统录音。",
        ),
    ]
    if confirmed and session_locked is True:
        items.append(
            _entry(
                "sessionLocked",
                "桌面会话",
                "warn",
                False,
                "桌面会话当前处于锁定状态；解锁后才能执行界面操作。",
                ["解锁 macOS 桌面后点击“重新检测”。"],
            )
        )

    if not enabled:
        summary = "启用 Computer Use 后将自动检测系统权限；macOS 需要辅助功能与屏幕录制授权。"
    elif error and capabilities is None:
        summary = "未能读取 CUA 权限状态，请查看下方提示。"
    elif error:
        summary = "无法确认系统权限状态；请查看下方提示。"
    else:
        missing = [
            label
            for label in (
                "辅助功能" if access_state == "missing" else "",
                "屏幕录制" if screen_state == "missing" else "",
            )
            if label
        ]
        unknown_permissions = [
            label
            for label, value in (("辅助功能", accessibility), ("屏幕录制", screen_recording))
            if value is None
        ]
        if missing:
            summary = "系统权限不足：" + "、".join(missing) + "。请按下面步骤授权后重新检测。"
        elif unknown_permissions:
            summary = "未能确认以下权限状态：" + "、".join(unknown_permissions) + "。"
        elif session_locked is True:
            summary = "系统权限已满足，但桌面会话当前已锁定；请解锁后再使用 Computer Use。"
        else:
            summary = "系统权限已满足，可以使用 Computer Use。"

    notes = [
        "该检查只读取 CUA 的 cua.getCapabilities()，不会修改系统设置或执行桌面操作。",
        "权限变更后如果重新检测仍失败，请退出并重新启动 h2agent。",
        "CUA 的桌面工具仍受 h2agent guard 的 system 审批约束。",
    ]
    if error:
        notes.insert(0, "CUA 检查进程提示：" + error)
    return {
        "summary": summary,
        "items": items,
        "notes": notes,
        "helper_path": str(app_path) if app_path is not None else "",
    }


def _windows(
    *,
    enabled: bool,
    probe: dict[str, Any] | None,
    error: str,
    elevated: bool | None,
) -> dict[str, Any]:
    """# 生成 Windows 的 CUA 权限/管理员提示。Build Windows CUA guidance."""
    capabilities = probe if isinstance(probe, dict) else None
    admin = _flag(elevated)
    admin_state = "ok" if admin is True else "warn" if admin is False else "unknown"
    if admin is True:
        admin_detail = "当前 h2agent 已以管理员身份运行；可以处理管理员级窗口和 UAC 边界。"
        admin_steps: list[str] = []
    elif admin is False:
        admin_detail = (
            "当前 h2agent 未以管理员身份运行。普通应用自动化可用，但管理员级窗口、"
            "UAC 提示或部分系统界面可能被 Windows 拦截。"
        )
        admin_steps = [
            "如需操作管理员级窗口，退出 h2agent，右键启动入口或终端并选择“以管理员身份运行”。",
            "如果 h2agent 由 Windows 服务或计划任务启动，请为对应任务配置提升权限。",
            "重新打开 h2agent 后再检测。",
        ]
    else:
        admin_detail = "未能确认当前是否以管理员身份运行。"
        admin_steps = ["点击“重新检测”；如果仍无法判断，重启 h2agent 后再试。"]

    items = [
        _entry("elevation", "管理员权限", admin_state, False, admin_detail, admin_steps),
        _entry(
            "systemPermission",
            "系统隐私授权",
            "info",
            False,
            "Windows 不需要像 macOS 那样在系统设置里添加辅助功能或屏幕录制授权；"
            "CUA 会自行管理应用级访问。",
        ),
    ]
    session_locked = _flag((capabilities or {}).get("session_locked"))
    capture_available = _flag((capabilities or {}).get("capture_available"))
    if enabled and capabilities is not None and session_locked is True:
        items.append(
            _entry(
                "sessionLocked",
                "桌面会话",
                "warn",
                False,
                "桌面会话当前处于锁定状态；解锁后才能执行界面操作。",
                ["解锁 Windows 桌面后点击“重新检测”。"],
            )
        )
    if enabled and capabilities is not None and capture_available is False:
        items.append(
            _entry(
                "captureAvailable",
                "屏幕捕获",
                "missing",
                True,
                "CUA helper 报告当前无法捕获屏幕；这可能是因为 h2agent 运行在非交互式桌面会话中，"
                "或桌面会话被锁定。",
                [
                    "在已登录的交互式桌面会话中运行 h2agent。",
                    "解锁桌面后点击“重新检测”。",
                ],
            )
        )

    if not enabled:
        summary = "启用 Computer Use 后将自动检测 CUA helper；Windows 下如需操作管理员级窗口，请以管理员身份运行 h2agent。"
    elif error and capabilities is None:
        summary = "未能检测 CUA helper，请查看下方提示。"
    elif error:
        summary = "无法确认 CUA helper 状态；请查看下方提示。"
    elif capture_available is False:
        summary = "CUA helper 可以使用，但当前无法捕获屏幕。"
    elif session_locked is True:
        summary = "CUA helper 可以使用，但桌面会话当前已锁定。"
    else:
        summary = "CUA helper 可以使用。"
        if admin is False:
            summary += "如需操作管理员级窗口，请以管理员身份运行 h2agent。"
        elif admin is None:
            summary += "未能确认当前是否以管理员身份运行。"

    notes = [
        "该检查只读取 CUA capabilities，不会提升权限或修改系统设置。",
        "管理员权限只在操作管理员级窗口、UAC 提示或部分受保护界面时需要；普通应用无需管理员。",
        "如需使用系统级鼠标和键盘输入，请确认 CUA 的对应设置已开启；该检查不会主动改写设置。",
        "CUA 的桌面工具仍受 h2agent guard 的 system 审批约束。",
    ]
    if error:
        notes.insert(0, "CUA 检查进程提示：" + error)
    return {
        "summary": summary,
        "items": items,
        "notes": notes,
        "helper_path": "",
    }


def _unsupported(platform: str) -> dict[str, Any]:
    """# 生成不支持平台的提示。Build guidance for an unsupported platform."""
    label = _PLATFORM_LABELS.get(platform, "其他系统")
    return {
        "summary": "Computer Use 当前仅支持 macOS 与 Windows；本机系统不受支持。",
        "items": [
            _entry(
                "platform",
                "系统平台",
                "unsupported",
                False,
                "CUA 需要 macOS 或 Windows 原生 provider；当前系统为 " + label + "。",
            )
        ],
        "notes": [
            "Linux 没有 CUA provider；请停用 computer-use 插件或等待上游支持。",
            "该检查只读取本地平台信息，不会启动 CUA helper。",
        ],
        "helper_path": "",
    }


def build_guidance(
    platform: str,
    *,
    enabled: bool,
    helper_path: str = "",
    probe: dict[str, Any] | None = None,
    error: str = "",
    elevated: bool | None = None,
) -> dict[str, Any]:
    """# 根据平台和探测结果生成插件页提示。Build plugin-page guidance for the current platform."""
    name = _platform_name(platform)
    if name == "macos":
        return _mac(enabled=enabled, helper_path=helper_path, probe=probe, error=error)
    if name == "windows":
        return _windows(enabled=enabled, probe=probe, error=error, elevated=elevated)
    return _unsupported(name)


__all__ = ["build_guidance"]
