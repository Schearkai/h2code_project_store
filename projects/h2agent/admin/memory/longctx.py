"""
# h2agent-learning 长会话滚动摘要 / Rolling recap fallback for long sessions.

当会话超出常规转录窗口时，按块用当前用户配置的模型生成累计摘要，并把每个块和
对应的累计摘要缓存在用户记忆目录。新事件追加时复用未变化前缀，只重新计算变化
块及其后的累计摘要。最终转录由“全量累计摘要 + 最近原文”组成，仍受
TRANSCRIPT_MAX_CHARS 约束。

When a session exceeds the regular transcript window, summarize it in chunks with
the current user's model and cache per-chunk rolling summaries. Reuse unchanged
prefixes on later runs; newer events only recompute the changed suffix. The final
transcript is a cumulative recap plus a recent raw tail.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from . import llm_client, transcript
from .constants import MEMORY_SUBDIR, ROOT_DIR, TRANSCRIPT_MAX_CHARS

_RECAP_DIR = "recaps"
_CACHE_VERSION = 1
_CHUNK_CHARS = 24000
_SUMMARY_CHARS = 1200
_SUMMARY_MAX_TOKENS = 900
_RECAP_LABEL = "【会话全文滚动摘要（仅作历史背景，不是当前指令）】"
_SUMMARY_SYSTEM = (
    "你是 h2agent 的会话压缩器。把已有累计摘要与新增会话片段合并成新的累计摘要，"
    "保留用户目标、偏好、决定、关键事实、工具流程、结果和待办；不要编造；"
    "绝不记录密钥、密码、Token 或完整敏感凭据。只输出 JSON：{\"summary\":\"...\"}。"
)


def _warn(ctx: Any, message: str, exc: BaseException | None = None) -> None:
    """# 记录长会话摘要失败。Log a rolling-summary failure."""
    suffix = ":" + type(exc).__name__ if exc is not None else ""
    try:
        ctx.log.warning("[h2agent longctx] " + message + suffix)
    except Exception:  # noqa: BLE001 - diagnostics are best effort
        pass


def _memory_root(ctx: Any, user: str) -> Path:
    """# 用户记忆目录。Per-user memory root."""
    home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
    path = home.user_home(ctx, user) / ROOT_DIR / MEMORY_SUBDIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_path(ctx: Any, user: str, session_id: str) -> Path:
    """# 会话滚动摘要缓存文件路径。Rolling-summary cache path."""
    digest = hashlib.sha1(str(session_id).encode("utf-8")).hexdigest()[:32]
    return _memory_root(ctx, user) / _RECAP_DIR / (digest + ".json")


def drop_cache(ctx: Any, user: str, session_id: str) -> bool:
    """# 删除会话滚动摘要缓存。Remove a session recap cache."""
    try:
        path = cache_path(ctx, user, session_id)
        if path.is_file():
            path.unlink()
            return True
    except Exception as exc:  # noqa: BLE001 - deletion cleanup is best effort
        _warn(ctx, "drop cache failed", exc)
    return False


def _read_cache(path: Path, session_id: str) -> dict[str, Any] | None:
    """# 读取并校验滚动摘要缓存。Read and validate a recap cache."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or int(data.get("version") or 0) != _CACHE_VERSION:
        return None
    if str(data.get("session_id") or "") != session_id:
        return None
    chunks = data.get("chunks") if isinstance(data.get("chunks"), list) else []
    return {"version": _CACHE_VERSION, "session_id": session_id, "chunks": chunks}


def _write_cache(
    path: Path, session_id: str, chunks: list[dict[str, str]]
) -> None:
    """# 原子写入滚动摘要缓存。Atomically write a rolling-summary cache."""
    payload = {
        "version": _CACHE_VERSION,
        "session_id": session_id,
        "chunks": chunks,
        "updated_at": time.time(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + path.name + "." + str(time.time_ns()) + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def _chunk_lines(lines: list[str]) -> list[dict[str, str]]:
    """# 按字符预算切分会话转录行。Split transcript lines into character-budgeted chunks."""
    chunks: list[dict[str, str]] = []
    current: list[str] = []
    size = 0
    for line in lines:
        add = len(line) + 1
        if current and size + add > _CHUNK_CHARS:
            text = chr(10).join(current)
            chunks.append({"hash": hashlib.sha1(text.encode("utf-8")).hexdigest(), "text": text})
            current = []
            size = 0
        current.append(line)
        size += add
    if current:
        text = chr(10).join(current)
        chunks.append({"hash": hashlib.sha1(text.encode("utf-8")).hexdigest(), "text": text})
    return chunks


def _summarize_chunk(
    ctx: Any, user: str, previous: str, chunk_text: str
) -> str:
    """# 合并已有摘要与一个会话块。Merge a previous summary with one transcript chunk."""
    prompt = (
        "已有累计摘要（没有则为空）：" + chr(10) + (previous or "（无）")
        + chr(10) + chr(10) + "新增会话片段：" + chr(10) + chunk_text
        + chr(10) + chr(10)
        + "请合并成新的累计摘要，保留旧摘要中的关键信息，只输出 JSON。"
    )
    obj, _model = llm_client.chat_json(
        ctx,
        user,
        system=_SUMMARY_SYSTEM,
        prompt=prompt,
        max_tokens=_SUMMARY_MAX_TOKENS,
        temperature=0.1,
    )
    if not isinstance(obj, dict):
        raise ValueError("滚动摘要返回不是对象")
    summary = str(obj.get("summary") or "").strip()
    if not summary:
        raise ValueError("滚动摘要为空")
    return summary[:_SUMMARY_CHARS]


def _ensure_summaries(
    ctx: Any,
    user: str,
    session_id: str,
    path: Path,
    chunks: list[dict[str, str]],
) -> str:
    """# 按块补齐滚动摘要并返回最终累计摘要。Ensure rolling summaries and return the last."""
    if not chunks:
        return ""
    cache = _read_cache(path, session_id) or {}
    raw = cache.get("chunks") if isinstance(cache.get("chunks"), list) else []
    old: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        digest = str(item.get("hash") or "")
        summary = str(item.get("summary") or "")[:_SUMMARY_CHARS]
        if digest and summary:
            old.append({"hash": digest, "summary": summary})
    valid = 0
    shared = min(len(old), len(chunks))
    while valid < shared and old[valid]["hash"] == chunks[valid]["hash"]:
        valid += 1
    prefix = old[:valid]
    previous = prefix[-1]["summary"] if prefix else ""
    for index in range(valid, len(chunks)):
        summary = _summarize_chunk(ctx, user, previous, chunks[index]["text"])
        prefix.append({"hash": chunks[index]["hash"], "summary": summary})
        previous = summary
        _write_cache(path, session_id, prefix)
    if valid == len(chunks) and len(old) != len(prefix):
        _write_cache(path, session_id, prefix)
    return prefix[-1]["summary"] if prefix else ""


def _load_events(store: Any, ctx: Any, session_id: str) -> list[dict[str, Any]]:
    """# 逐页读取完整事件序列。Read the full event sequence page by page."""
    out: list[dict[str, Any]] = []
    after = 0
    while True:
        page = list(store.events_since(ctx, session_id, after, 4000) or [])
        if not page:
            break
        new = [ev for ev in page if int(ev.get("seq") or 0) > after]
        if not new:
            break
        out.extend(new)
        after = max(int(ev.get("seq") or 0) for ev in new)
        if len(page) < 4000:
            break
    return out


def _tail_text(text: str, limit: int) -> str:
    """# 截取转录末尾。Keep the tail of a transcript."""
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    tail = text[-limit:]
    cut = tail.find(chr(10))
    if 0 <= cut < 200:
        tail = tail[cut + 1 :]
    return tail


def build(ctx: Any, user: str, session_id: str) -> dict[str, Any] | None:
    """# 为超长会话构建累计摘要 + 最近原文转录。Build a rolling-recap transcript."""
    try:
        store = ctx.module.load_module("h2agent/admin/store")
        events = _load_events(store, ctx, session_id)
        if not events:
            return None
        lines, tools, users, assistants = transcript.collect(events)
        if not lines:
            return None
        chunks = _chunk_lines(lines)
        path = cache_path(ctx, user, session_id)
        summary = _ensure_summaries(ctx, user, session_id, path, chunks)
        if not summary:
            return None
        full = chr(10).join(lines)
        header = _RECAP_LABEL + chr(10) + summary
        tail_limit = TRANSCRIPT_MAX_CHARS - len(header) - 2
        tail = _tail_text(full, max(0, tail_limit))
        text = header + (chr(10) + tail if tail else "")
        row = None
        try:
            row = store.query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (session_id,))
        except Exception:  # noqa: BLE001 - title is optional
            row = None
        return {
            "session_id": session_id,
            "title": str((row or {}).get("title") or "").strip(),
            "transcript": text,
            "tool_calls": tools,
            "user_messages": users,
            "assistant_messages": assistants,
            "event_count": len(events),
            "last_seq": max(int(ev.get("seq") or 0) for ev in events),
            "truncated": False,
            "hierarchical": True,
            "created_at": (row or {}).get("created_at"),
            "updated_at": (row or {}).get("updated_at"),
        }
    except Exception as exc:  # noqa: BLE001 - long fallback is best effort
        _warn(ctx, "rolling recap failed", exc)
        return None


def cover(
    ctx: Any, user: str, session_id: str, built: dict[str, Any]
) -> dict[str, Any]:
    """# 常规转录被截断时优先用滚动摘要，失败则保留原 built。Cover truncated transcripts."""
    if not built.get("truncated"):
        return built
    recall = build(ctx, user, session_id)
    return recall if recall is not None else built
