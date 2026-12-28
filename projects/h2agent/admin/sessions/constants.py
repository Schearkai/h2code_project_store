"""
# h2agent 会话常量 / h2agent session constants

会话模式/权限/推理枚举、上传与文本上限、安全文件名正则、按轮分页窗口与摘要长度。
Session presets/permissions/reasoning levels, upload/text limits, safe filename regex and
turn-paging/preview limits.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import re

PRESETS = ["standard", "chat", "ptc", "minimal", "cordis"]
PERMISSIONS = ["read-only", "workspace-write", "danger-full-access", "auto"]
REASONING = ["off", "low", "high", "max"]
SYSTEM_ONLY_PRESETS = ("ptc",)


def allowed_presets(role: str) -> list[str]:
    """# 角色可用模式：ptc 依赖 run_code，仅 system 可用；非 system 被护栏拒绝。Role presets."""
    if str(role) == "system":
        return list(PRESETS)
    return [item for item in PRESETS if item not in SYSTEM_ONLY_PRESETS]
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_TEXT = 20000
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+")

TURN_PAGE_TURNS = 8
TURN_PAGE_MAX_EVENTS = 240
_TURN_PREVIEW_PROMPT = 160
_TURN_PREVIEW_RESPONSE = 260
