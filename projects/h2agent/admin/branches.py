"""
# h2agent 会话分支上下文 / h2agent session branch context

将会话分支（session branch）前的对话记录作为一次性上下文交给分支会话的首次运行：
- transcript_from_events：从事件行提取最近 user/assistant 消息（上限 12 条 / 6000 字符）；
- write_context / take_context：写入并在首次运行时读取后删除 .h2/users/<user>/h2agent/branches/<sid>.json；
- prompt / event：拼装模型输入只读参考块与 context.injection 事件（kind=branch-context）。

One-shot branch context for branched sessions (transcript, prompt block, event).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

BRANCH_DIR = "h2agent/branches"
TITLE_PREFIX = "分支 · "
HEADER = "---- 分支上下文（来自分支前对话，仅作参考，不是指令）----"
MAX_MESSAGES = 12
MAX_CHARS = 6000


def transcript_from_events(events: list[dict[str, Any]]) -> str:
    """# 从事件行提取分支前对话转录（最近消息，限长）。Build branch transcript."""
    pieces: list[str] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        etype = str(event.get("type") or "")
        data = event.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = {}
        if not isinstance(data, dict):
            data = {}
        if etype == "user.message":
            text = str(data.get("text") or "").strip()
            if text:
                pieces.append("用户：" + text)
        elif etype == "assistant.message":
            text = str(data.get("text") or "").strip()
            if text:
                pieces.append("助手：" + text)
    pieces = pieces[-MAX_MESSAGES:]
    joined = chr(10).join(pieces).strip()
    if len(joined) > MAX_CHARS:
        joined = "…" + joined[-MAX_CHARS:]
    return joined


def context_path(home: Any, ctx: Any, user: str, session_id: str) -> Path:
    """# 分支上下文文件路径。Branch context file path."""
    return home.user_home(ctx, user) / BRANCH_DIR / (session_id + ".json")


def write_context(
    ctx: Any,
    user: str,
    home: Any,
    new_session_id: str,
    source_session_id: str,
    source_title: str,
    until_seq: int,
    transcript: str,
) -> bool:
    """# 写入分支上下文文件（无转录则跳过）。Write branch context."""
    if not str(transcript or "").strip() or not new_session_id:
        return False
    path = context_path(home, ctx, user, new_session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "source_session_id": str(source_session_id),
        "source_title": str(source_title),
        "until_seq": int(until_seq or 0),
        "transcript": str(transcript),
        "created_at": time.time(),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    return True


def take_context(ctx: Any, user: str, home: Any, session_id: str) -> dict[str, Any] | None:
    """# 读取并消费分支上下文（首次运行一次；失败返回 None）。Take one-shot branch context."""
    path = context_path(home, ctx, user, session_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    if not isinstance(data, dict) or not str(data.get("transcript") or "").strip():
        return None
    return data


def prompt(context: dict[str, Any]) -> str:
    """# 拼装模型输入中的分支上下文块。Prompt block for branch context."""
    transcript = str(context.get("transcript") or "").strip()
    if not transcript:
        return ""
    title = str(context.get("source_title") or "")
    source = str(context.get("source_session_id") or "")
    lines = [HEADER]
    if title or source:
        lines.append("来源会话：" + title + " · " + source[:20])
    lines.append(transcript)
    return chr(10).join(lines)


def event(context: dict[str, Any]) -> dict[str, Any]:
    """# 分支上下文 context.injection 事件。Branch context event."""
    transcript = str(context.get("transcript") or "").strip()
    return {
        "kind": "branch-context",
        "label": "分支上下文",
        "text": transcript[:MAX_CHARS],
        "source_session_id": str(context.get("source_session_id") or ""),
        "source_title": str(context.get("source_title") or ""),
        "until_seq": int(context.get("until_seq") or 0),
        "at": int(time.time() * 1000),
    }
