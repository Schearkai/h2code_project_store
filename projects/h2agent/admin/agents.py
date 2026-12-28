"""
# h2agent 子代理会话查看与继续服务 / h2agent subagent session viewer and continuation

读取 DSH 子会话日志（.h2/sessions/<user>/<cwd>/<agentId>/session.v4.jsonl.zstd），解析为统一
transcript（用户提示/思考/回复/工具调用与结果/错误/Token），并区分 DSH 的 one-shot（一次性，
只读、不支持继续输入）与 continuable（可复用，可继续发消息）两种子代理模式；日志缺失时回退到
根会话投影的 subagent.* 事件。继续对话由 Bridge 在父会话所属泳道上调用 DSH session/prompt
并订阅会话树通知，把子代理新事件投影回父会话。

Reads DSH child session logs and parses them into a unified transcript; distinguishes one-shot
(read-only) vs continuable (follow-up input allowed) subagents, falling back to projected
subagent.* events when logs are unavailable. Continuation is delegated to Bridge, which prompts
the child on the parent's lane and projects child notifications back to the parent session.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

try:  # Python 3.14 stdlib zstd (project runtime); keep import optional for older Pythons.
    from compression import zstd as _zstd
except Exception:  # noqa: BLE001 - log parsing degrades gracefully
    _zstd = None  # type: ignore[assignment]

MAX_LOG_BYTES = 16 * 1024 * 1024
MAX_TRANSCRIPT_ITEMS = 1600
MAX_AGENT_TEXT = 20000
_AGENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,95}$")
_IGNORED_SOURCES = {
    "runtime-context",
    "skill-catalog",
    "time-context",
    "agent-message",
    "approval-policy",
    "goal-context",
}
_AUTO_DELIVERY_PREFIX = "Your final answer is delivered automatically"
_LEAD_PREFIX = "Agent lead sent a message:"
_TOKEN_KEYS = ("total", "input", "output", "cacheRead", "cacheWrite", "prompt")
MAX_AGENT_DEPTH = 8
_LOG_SUMMARY_CACHE: dict[str, tuple[int, int, dict[str, Any]]] = {}


def _store(ctx: Any) -> Any:
    """# 经 ctx.module 取 store 模块（热加载）。Load the store module via ctx.module."""
    return ctx.module.load_module("h2agent/admin/store")


def _cap(value: Any, limit: int = 4000) -> str:
    """# 截断文本。Cap text length."""
    text = str(value or "")
    return text if len(text) <= limit else text[: max(1, limit - 1)] + "…"


def _decompress(raw: bytes) -> bytes:
    """# 解压 zstd 字节（兼容 stdlib/第三方）。Decompress zstd bytes."""
    if _zstd is None:
        raise RuntimeError("zstd 不可用，无法读取子代理日志")
    return bytes(_zstd.decompress(raw))


def _read_lines(path: Path) -> list[dict[str, Any]]:
    """# 读取并解析 DSH 会话 JSONL 日志。Read and parse a DSH session JSONL log."""
    size = path.stat().st_size
    if size <= 0 or size > MAX_LOG_BYTES:
        raise ValueError("子代理日志为空或过大")
    raw = _decompress(path.read_bytes())
    out: list[dict[str, Any]] = []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
        if len(out) >= MAX_TRANSCRIPT_ITEMS * 4:
            break
    return out


def _read_header(path: Path) -> dict[str, Any]:
    """# 只读 DSH 会话日志头（前 8KB 解压后取第一行）。Read the session header only."""
    if _zstd is None:
        return {}
    raw = path.read_bytes()
    try:
        data = _decompress(raw)
    except Exception:  # noqa: BLE001 - tolerate partial frames
        data = b""
    for line in data.decode("utf-8", errors="replace").splitlines()[:3]:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("type") == "session":
            return item
    return {}


def _blocks_text(content: Any) -> str:
    """# 提取 content 块的纯文本。Extract plain text from content blocks."""
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            text = str(block.get("text") or "").strip()
            if text:
                parts.append(text)
    return "\n".join(parts).strip()


def _clean_inbox_content(content: Any) -> str:
    """# 清理 lead 注入消息的包装（Agent lead sent a message / 自动交付尾注）。Clean inbox wrapper."""
    if not isinstance(content, list):
        return _blocks_text(content)
    parts: list[str] = []
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        text = str(block.get("text") or "").strip()
        if not text or text == _LEAD_PREFIX or text.startswith(_AUTO_DELIVERY_PREFIX):
            continue
        parts.append(text)
    return "\n".join(parts).strip()


def _clean_user_content(content: Any) -> str:
    """# 提取真实用户输入（跳过系统上下文注入）。Extract human/lead prompt text."""
    if isinstance(content, str):
        return content.strip()
    return _blocks_text(content)


def _append_user(items: list[dict[str, Any]], text: str, at: int = 0) -> None:
    """# 追加用户消息（跳过空文本与连续重复）。Append a user item, skipping empties/dupes."""
    clean = str(text or "").strip()
    if not clean:
        return
    if items and items[-1].get("kind") == "user" and items[-1].get("text") == clean:
        return
    items.append({"kind": "user", "text": clean, "at": int(at or 0)})


def _empty_tokens() -> dict[str, int]:
    """# 空 Token 桶（含 prompt 口径）。Empty token bucket."""
    return {key: 0 for key in _TOKEN_KEYS}


def _to_int(value: Any) -> int:
    """# 安全转非负整数。Safe non-negative int conversion."""
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _usage_tokens(usage: Any) -> dict[str, int]:
    """# 解析 DSH TokenUsage（camel/snake）为统一 Token 桶。Parse DSH TokenUsage."""
    if not isinstance(usage, dict):
        return _empty_tokens()
    inp = _to_int(usage.get("inputTokens", usage.get("input_tokens")))
    out = _to_int(usage.get("outputTokens", usage.get("output_tokens")))
    cache_read = _to_int(usage.get("cacheReadTokens", usage.get("cache_read_input_tokens")))
    cache_write = _to_int(usage.get("cacheWriteTokens", usage.get("cache_creation_input_tokens")))
    total = _to_int(usage.get("totalTokens", usage.get("total_tokens")))
    if total <= 0:
        total = inp + out + cache_read + cache_write
    prompt = total - out
    if prompt <= 0:
        prompt = inp + cache_read + cache_write
    return {
        "total": total,
        "input": inp,
        "output": out,
        "cacheRead": cache_read,
        "cacheWrite": cache_write,
        "prompt": max(0, prompt),
    }


def _add_tokens(dst: dict[str, int], src: dict[str, int] | None) -> None:
    """# 累加 Token 桶。Accumulate token buckets."""
    if not isinstance(src, dict):
        return
    for key in _TOKEN_KEYS:
        dst[key] = _to_int(dst.get(key)) + _to_int(src.get(key))


def _normalize_tokens(tokens: Any) -> dict[str, int]:
    """# 归一化 Token 桶（补齐 prompt）。Normalize token buckets."""
    out = _empty_tokens()
    _add_tokens(out, tokens if isinstance(tokens, dict) else {})
    if out["prompt"] <= 0 and out["total"] > 0:
        out["prompt"] = max(0, out["total"] - out["output"])
    if out["prompt"] <= 0:
        out["prompt"] = out["input"] + out["cacheRead"] + out["cacheWrite"]
    return out


def _event_time_ms(ev: dict[str, Any]) -> int:
    """# 事件时间归一化为毫秒。Normalize event time to epoch ms."""
    try:
        value = float((ev or {}).get("time") or 0)
    except (TypeError, ValueError):
        value = 0.0
    if value <= 0:
        return 0
    return int(value if value >= 1e11 else value * 1000.0)


def _to_ms(value: Any) -> int:
    """# 时间戳归一化到毫秒（毫秒原样，秒×1000）。Normalize timestamp to ms."""
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0
    if number <= 0:
        return 0
    return int(number if number >= 1e11 else number * 1000.0)


def _job_merge(
    jobs: dict[str, dict[str, Any]], etype: str, data: dict[str, Any], at_ms: int
) -> None:
    """# 合并一条 job registered/settled 事件（兼容斜杠/点号类型）。Merge one job event."""
    if etype not in {"job/registered", "job/settled", "job.registered", "job.settled"}:
        return
    jid = str(data.get("jobId") or data.get("id") or "")
    if not jid:
        return
    row = jobs.get(jid)
    if row is None:
        row = {
            "id": jid,
            "kind": str(data.get("kind") or "job"),
            "label": "",
            "status": "running",
            "settled": False,
            "startedAt": 0,
            "finishedAt": 0,
        }
        jobs[jid] = row
    if data.get("kind"):
        row["kind"] = str(data.get("kind"))
    if data.get("label"):
        row["label"] = str(data.get("label"))
    started = _to_ms(data.get("startedAt")) or int(at_ms or 0)
    if started and not row["startedAt"]:
        row["startedAt"] = started
    if etype.endswith("settled"):
        row["settled"] = True
        row["status"] = str(data.get("status") or "completed")
        row["finishedAt"] = _to_ms(data.get("finishedAt")) or int(at_ms or 0)


def _jobs_summary(jobs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """# 汇总 job：running/total/items（按 startedAt 排序）。Summarize jobs."""
    items = sorted(
        jobs.values(),
        key=lambda item: (int(item.get("startedAt") or 0), str(item.get("id") or "")),
    )
    return {
        "running": sum(1 for item in items if not item["settled"]),
        "total": len(items),
        "items": items,
    }


def parse_child_log(lines: list[dict[str, Any]]) -> dict[str, Any]:
    """# 把子会话日志事件解析为 transcript + 元数据。Parse child session events into transcript."""
    header: dict[str, Any] = {}
    descriptor: dict[str, Any] = {}
    model: dict[str, Any] = {}
    items: list[dict[str, Any]] = []
    tools: dict[str, dict[str, Any]] = {}
    usage = _empty_tokens()
    running = False
    last_reason = ""
    stop_reason = ""
    saw_turn_end = False
    log_jobs: dict[str, dict[str, Any]] = {}
    updated_at = 0
    started = 0
    for item in lines:
        etype = str(item.get("type") or "")
        data = item.get("data") if isinstance(item.get("data"), dict) else {}
        at = int(item.get("time") or 0)
        if at:
            updated_at = max(updated_at, at)
        if etype == "session":
            header = item
            started = int(item.get("createdAt") or 0)
        elif etype == "subagent/descriptor":
            descriptor = data
        elif etype == "model/selection":
            model = data
        elif etype == "agent/inbox/spliced":
            for inserted in data.get("inserted") or []:
                if isinstance(inserted, dict):
                    _append_user(items, _clean_inbox_content(inserted.get("content")), at)
        elif etype == "user/message":
            source = data.get("source") if isinstance(data.get("source"), dict) else {}
            kind = str(source.get("kind") or "")
            if kind in _IGNORED_SOURCES:
                continue
            _append_user(items, _clean_user_content(data.get("content")), at)
        elif etype == "assistant/message":
            message = data.get("message") if isinstance(data.get("message"), dict) else {}
            content = message.get("content") if isinstance(message, dict) else []
            turn, step = data.get("turn"), data.get("step")
            if isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    btype = str(block.get("type") or "")
                    if btype == "reasoning":
                        text = str(block.get("text") or "").strip()
                        if text:
                            items.append(
                                {
                                    "kind": "thinking",
                                    "text": _cap(text),
                                    "at": at,
                                    "turn": turn,
                                    "step": step,
                                }
                            )
                    elif btype == "tool-call":
                        call_id = str(block.get("id") or block.get("callId") or "")
                        row = {
                            "kind": "tool",
                            "name": str(block.get("name") or "tool"),
                            "arguments": str(block.get("arguments") or ""),
                            "callId": call_id,
                            "turn": turn,
                            "step": step,
                            "at": at,
                            "result": "",
                            "isError": False,
                        }
                        items.append(row)
                        if call_id:
                            tools[call_id] = row
                    elif btype == "text":
                        text = str(block.get("text") or "").strip()
                        if text:
                            items.append(
                                {
                                    "kind": "assistant",
                                    "text": _cap(text, 8000),
                                    "at": at,
                                    "turn": turn,
                                    "step": step,
                                }
                            )
            used = data.get("usage") if isinstance(data.get("usage"), dict) else {}
            if used:
                _add_tokens(usage, _usage_tokens(used))
        elif etype == "tool/result":
            message = data.get("message") if isinstance(data.get("message"), dict) else {}
            call_id = str(message.get("toolCallId") or data.get("callId") or "")
            content = message.get("content") if isinstance(message, dict) else data.get("content")
            text = _blocks_text(content)
            is_error = bool(message.get("isError")) if isinstance(message, dict) else False
            row = tools.get(call_id)
            if row is not None:
                row["result"] = _cap(text)
                row["isError"] = is_error
            else:
                items.append(
                    {
                        "kind": "tool",
                        "name": str(data.get("name") or "工具结果"),
                        "arguments": "",
                        "callId": call_id,
                        "turn": data.get("turn"),
                        "step": data.get("step"),
                        "at": at,
                        "result": _cap(text),
                        "isError": is_error,
                    }
                )
        elif etype == "turn/start":
            running = True
            last_reason = ""
            stop_reason = ""
            saw_turn_end = False
        elif etype in {"job/registered", "job/settled"}:
            _job_merge(log_jobs, etype, data, at)
        elif etype == "turn/end":
            running = False
            saw_turn_end = True
            reason = data.get("reason")
            kind = str(reason.get("kind") if isinstance(reason, dict) else reason or "")
            last_reason = kind
            stop_reason = kind
            err_obj = reason.get("error") if isinstance(reason, dict) else None
            message = ""
            if isinstance(err_obj, dict):
                message = str(err_obj.get("message") or err_obj.get("code") or "")
            elif err_obj:
                message = str(err_obj)
            if kind == "error":
                items.append(
                    {"kind": "error", "text": _cap(message or "子代理运行失败", 1200), "at": at}
                )
        elif etype in ("agent/error", "run/error"):
            message = str(data.get("message") or data.get("error") or "")
            if message:
                items.append({"kind": "error", "text": _cap(message, 1200), "at": at})
    status = "error" if last_reason == "error" else ("running" if running else "idle")
    return {
        "header": header,
        "descriptor": descriptor,
        "model": model,
        "items": items[:MAX_TRANSCRIPT_ITEMS],
        "tokens": _normalize_tokens(usage),
        "jobs": _jobs_summary(log_jobs),
        "running": running,
        "status": status,
        "terminal": bool(saw_turn_end and not running),
        "stop_reason": stop_reason,
        "created_at": int(header.get("createdAt") or started or updated_at or 0),
        "updated_at": updated_at or int(time.time() * 1000),
        "parent_session": str(header.get("parentSession") or ""),
        "delegation_depth": int(header.get("delegationDepth") or 1),
    }


def _match_spawn_prompt(data: dict[str, Any], catalog: dict[str, Any]) -> str:
    """# 从 subagent 工具的入参匹配并提取派发 prompt（根或子调用）。Extract spawn prompt from tool args."""
    name = str(data.get("name") or "")
    if name not in {"subagent", "subagent_fork", "subagent_process"}:
        return ""
    try:
        args = json.loads(str(data.get("arguments") or "{}"))
    except ValueError:
        return ""
    if not isinstance(args, dict):
        return ""
    wanted_label = str(catalog.get("label") or "")
    wanted_name = str(catalog.get("name") or "")
    if not wanted_name and not wanted_label:
        return ""
    aname = str(args.get("name") or "")
    label = str(args.get("description") or "")
    if aname and wanted_name and aname != wanted_name:
        return ""
    if label and wanted_label and label != wanted_label:
        return ""
    return str(args.get("prompt") or "")


def transcript_from_events(
    events: list[dict[str, Any]], agent_id: str, parent_id: str = ""
) -> dict[str, Any]:
    """# 从父会话投影事件回退构建 transcript（日志缺失时）。Build transcript from parent events."""
    items: list[dict[str, Any]] = []
    tools: dict[str, dict[str, Any]] = {}
    catalog: dict[str, Any] = {}
    status = "idle"
    running = False
    terminal = False
    stop_reason = ""
    prompt = ""
    tokens = _empty_tokens()
    usage_direct = _empty_tokens()
    usage_messages = _empty_tokens()
    has_usage_event = False
    created_at = 0
    updated_at = 0
    for ev in events:
        if str(ev.get("type") or "") != "subagent.catalog":
            continue
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        if str(data.get("agentSessionId") or data.get("childId") or "") == agent_id:
            catalog = data
            created_at = int(data.get("createdAt") or created_at or 0)
    wanted_parent = str(
        catalog.get("parentSessionId") or catalog.get("parentId") or parent_id or ""
    )
    for ev in events:
        etype = str(ev.get("type") or "")
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        at = _event_time_ms(ev)
        if at:
            updated_at = max(updated_at, at)
        if etype in {"tool.call", "subagent.tool.call"}:
            if etype == "subagent.tool.call":
                caller = str(data.get("agentSessionId") or "")
                if not wanted_parent or caller != wanted_parent:
                    continue
            matched = _match_spawn_prompt(data, catalog)
            if matched:
                prompt = matched
            continue
        if not etype.startswith("subagent."):
            continue
        if str(data.get("agentSessionId") or data.get("childId") or "") != agent_id:
            continue
        if etype == "subagent.catalog":
            catalog = data
            created_at = int(data.get("createdAt") or created_at or 0)
        elif etype == "subagent.status":
            status = str(data.get("status") or status)
            running = status == "running"
            if running:
                terminal = False
                stop_reason = ""
            else:
                terminal = True
                if status == "error" and not stop_reason:
                    stop_reason = "error"
        elif etype == "subagent.thinking":
            text = str(data.get("text") or "").strip()
            if text:
                items.append({"kind": "thinking", "text": _cap(text), "at": at})
        elif etype == "subagent.usage":
            used = data.get("usage") if isinstance(data.get("usage"), dict) else {}
            if used:
                has_usage_event = True
                _add_tokens(usage_direct, _usage_tokens(used))
        elif etype == "subagent.message":
            text = str(data.get("text") or "").strip()
            if text:
                items.append({"kind": "assistant", "text": _cap(text, 8000), "at": at})
            used = data.get("usage") if isinstance(data.get("usage"), dict) else {}
            if used:
                _add_tokens(usage_messages, _usage_tokens(used))
        elif etype == "subagent.tool.call":
            call_id = str(data.get("callId") or "")
            row = {
                "kind": "tool",
                "name": str(data.get("name") or "tool"),
                "arguments": str(data.get("arguments") or ""),
                "callId": call_id,
                "at": at,
                "result": "",
                "isError": False,
            }
            items.append(row)
            if call_id:
                tools[call_id] = row
        elif etype == "subagent.tool.result":
            call_id = str(data.get("callId") or "")
            row = tools.get(call_id)
            if row is not None:
                row["result"] = _cap(str(data.get("text") or ""))
                row["isError"] = bool(data.get("isError"))
            else:
                items.append(
                    {
                        "kind": "tool",
                        "name": str(data.get("name") or "工具结果"),
                        "arguments": "",
                        "callId": call_id,
                        "at": at,
                        "result": _cap(str(data.get("text") or "")),
                        "isError": bool(data.get("isError")),
                    }
                )
        elif etype == "subagent.turn.end":
            reason = str(data.get("reason") or "")
            running = False
            terminal = True
            stop_reason = reason
            if reason == "error":
                status = "error"
                message = str(data.get("error") or "")
                if message:
                    items.append({"kind": "error", "text": _cap(message, 1200), "at": at})
            else:
                status = "idle"
    tokens = usage_direct if has_usage_event else usage_messages
    if prompt:
        items.insert(0, {"kind": "user", "text": prompt, "at": created_at or updated_at})
    return {
        "items": items,
        "catalog": catalog,
        "prompt": prompt,
        "status": status,
        "running": running,
        "terminal": terminal,
        "stop_reason": stop_reason,
        "tokens": _normalize_tokens(tokens),
        "created_at": created_at,
        "updated_at": updated_at,
    }


def _parent_events(ctx: Any, root_id: str) -> list[dict[str, Any]]:
    """# 读取父会话的子代理/派生相关事件。Load parent subagent and spawn events."""
    store = _store(ctx)
    rows = store.query(
        ctx,
        "SELECT seq, type, data, time FROM session_events WHERE session_id = ? "
        "AND (type LIKE 'subagent.%' OR type IN ("
        "'tool.call', 'tool.result', 'job.registered', 'job.settled', "
        "'run.start', 'run.end', 'run.cancelled', 'run.error')) ORDER BY seq",
        (root_id,),
    )
    return store._event_items(list(rows))


def _parent_chain_ok(
    parents: dict[str, str], cid: str, root_id: str, max_depth: int = MAX_AGENT_DEPTH
) -> bool:
    """# 父链是否在最大深度内指向根。Whether the parent chain reaches the root within cap."""
    seen: set[str] = set()
    cur = cid
    depth = 0
    while cur and cur != root_id:
        if cur in seen or depth >= max_depth:
            return False
        seen.add(cur)
        cur = str(parents.get(cur) or "")
        depth += 1
    return cur == root_id


def _discover_logs(home: Any, ctx: Any, user: str) -> dict[str, tuple[Path, dict[str, Any]]]:
    """# 列出用户会话根下全部 DSH 会话日志与头。List all DSH session logs and headers."""
    root = home.session_root(ctx, user)
    if not root.is_dir():
        return {}
    logs: dict[str, tuple[Path, dict[str, Any]]] = {}
    try:
        paths = list(root.glob("*/*/session.v4.jsonl.zstd"))
    except OSError:
        return {}
    for path in paths:
        try:
            header = _read_header(path)
        except Exception:  # noqa: BLE001 - skip unreadable/corrupt logs
            continue
        cid = str(header.get("id") or path.parent.name)
        logs[cid] = (path, header)
    return logs


def _tree_logs(
    home: Any, ctx: Any, user: str, root_id: str, event_parents: dict[str, str] | None = None
) -> dict[str, tuple[Path, dict[str, Any]]]:
    """# 仅保留父链指向当前根会话的日志（支持到 MAX_AGENT_DEPTH 层）。Tree logs only."""
    logs = _discover_logs(home, ctx, user)
    if not logs:
        return {}
    parents = {
        cid: str((header or {}).get("parentSession") or "")
        for cid, (_path, header) in logs.items()
    }
    for cid, parent in (event_parents or {}).items():
        if parent:
            parents.setdefault(str(cid), str(parent))
    return {
        cid: pair
        for cid, pair in logs.items()
        if _parent_chain_ok(parents, cid, root_id, MAX_AGENT_DEPTH)
    }


def _find_child_log(home: Any, ctx: Any, user: str, root_id: str, agent_id: str) -> Path | None:
    """# 在用户会话根下查找子代理日志并校验父子链。Locate a child log and verify parent chain."""
    logs = _tree_logs(home, ctx, user, root_id)
    pair = logs.get(agent_id)
    return pair[0] if pair is not None else None


def _log_summary(path: Path) -> dict[str, Any] | None:
    """# 读取并缓存子日志摘要（tokens/descriptor/状态），避免每次轮询全量重解析。Cached log summary."""
    try:
        stat = path.stat()
    except OSError:
        return None
    mtime = int(getattr(stat, "st_mtime_ns", 0) or int(stat.st_mtime * 1e9))
    size = int(stat.st_size)
    key = str(path)
    cached = _LOG_SUMMARY_CACHE.get(key)
    if cached is not None and cached[0] == mtime and cached[1] == size:
        return cached[2]
    try:
        info = parse_child_log(_read_lines(path))
    except Exception:  # noqa: BLE001 - corrupt/oversize logs degrade gracefully
        return None
    summary = {
        "tokens": info["tokens"],
        "descriptor": info["descriptor"],
        "model": info["model"],
        "header": info["header"],
        "status": info["status"],
        "running": info["running"],
        "terminal": info["terminal"],
        "stop_reason": info["stop_reason"],
        "created_at": info["created_at"],
        "updated_at": info["updated_at"],
        "parent_session": info["parent_session"],
        "delegation_depth": info["delegation_depth"],
    }
    if len(_LOG_SUMMARY_CACHE) > 96:
        for old in list(_LOG_SUMMARY_CACHE)[:24]:
            _LOG_SUMMARY_CACHE.pop(old, None)
    _LOG_SUMMARY_CACHE[key] = (mtime, size, summary)
    return summary


def _agent_tree_maps(
    events: list[dict[str, Any]],
) -> tuple[dict[str, str], dict[str, dict[str, Any]], dict[str, str]]:
    """# 汇总子代理父子链、目录与状态（供嵌套会话导航）。Build subagent tree maps."""
    parents: dict[str, str] = {}
    catalogs: dict[str, dict[str, Any]] = {}
    statuses: dict[str, str] = {}
    for ev in events:
        etype = str(ev.get("type") or "")
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        aid = str(data.get("agentSessionId") or data.get("childId") or "")
        if not aid:
            continue
        if etype == "subagent.start":
            parent = str(data.get("parentSessionId") or "")
            if parent:
                parents[aid] = parent
        elif etype == "subagent.catalog":
            catalogs[aid] = data
            parent = str(data.get("parentSessionId") or data.get("parentId") or "")
            if parent:
                parents.setdefault(aid, parent)
        elif etype == "subagent.status":
            statuses[aid] = str(data.get("status") or "")
        elif etype == "subagent.turn.end":
            statuses[aid] = "error" if str(data.get("reason") or "") == "error" else "idle"
    return parents, catalogs, statuses


def _agent_depth(parents: dict[str, str], agent_id: str, root_id: str) -> int:
    """# 按父子链计算子代理深度（根为 0，直接子代理为 1）。Compute child depth."""
    depth = 1
    seen = {agent_id}
    parent = parents.get(agent_id, "")
    while parent and parent != root_id and parent not in seen and depth < 16:
        seen.add(parent)
        depth += 1
        parent = parents.get(parent, "")
    return depth


def _agent_lineage(
    parents: dict[str, str],
    catalogs: dict[str, dict[str, Any]],
    agent_id: str,
    root_id: str,
) -> list[dict[str, Any]]:
    """# 返回从直接父级到根之间（不含根）的祖先，根在前。Return agent ancestors."""
    chain: list[dict[str, Any]] = []
    seen = {agent_id}
    parent = parents.get(agent_id, "")
    while parent and parent != root_id and parent not in seen and len(chain) < MAX_AGENT_DEPTH:
        seen.add(parent)
        info = catalogs.get(parent) or {}
        chain.append(
            {
                "id": parent,
                "name": str(info.get("name") or ""),
                "label": str(info.get("label") or ""),
                "mode": str(info.get("mode") or ""),
            }
        )
        parent = parents.get(parent, "")
    chain.reverse()
    return chain


def _agent_children(
    parents: dict[str, str],
    catalogs: dict[str, dict[str, Any]],
    statuses: dict[str, str],
    agent_id: str,
    root_id: str,
    states: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """# 直接子代理摘要（含模式/状态/深度）。Direct child summaries."""
    children: list[dict[str, Any]] = []
    for child_id, child_parent in parents.items():
        if child_parent != agent_id or child_id == agent_id:
            continue
        info = catalogs.get(child_id) or {}
        state = (states or {}).get(child_id) or {}
        status = str(state.get("status") or statuses.get(child_id) or "idle")
        children.append(
            {
                "id": child_id,
                "name": str(info.get("name") or ""),
                "label": str(info.get("label") or ""),
                "mode": str(info.get("mode") or ""),
                "status": status,
                "running": status == "running",
                "delegation_depth": _agent_depth(parents, child_id, root_id),
            }
        )
    children.sort(
        key=lambda row: (
            int((catalogs.get(row["id"]) or {}).get("createdAt") or 0),
            str(row["id"]),
        )
    )
    return children


def _agent_event_states(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """# 按子代理 ID 汇总事件态（状态/深度/终态/usage）。Aggregate event states per agent."""
    states: dict[str, dict[str, Any]] = {}

    def state_of(aid: str) -> dict[str, Any]:
        item = states.get(aid)
        if item is None:
            item = {
                "status": "idle",
                "running": False,
                "terminal": False,
                "stop_reason": "",
                "updated_at": 0,
                "started_at": 0,
                "created_at": 0,
                "parent": "",
                "usage": _empty_tokens(),
                "message_usage": _empty_tokens(),
                "has_usage": False,
            }
            states[aid] = item
        return item

    for ev in events:
        etype = str(ev.get("type") or "")
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        if not etype.startswith("subagent."):
            continue
        aid = str(data.get("agentSessionId") or data.get("childId") or "")
        if not aid:
            continue
        st = state_of(aid)
        at = max(_event_time_ms(ev), _to_ms(data.get("at")))
        if at:
            st["updated_at"] = max(int(st["updated_at"]), at)
        if etype == "subagent.start":
            if not st["started_at"]:
                st["started_at"] = at
            parent = str(data.get("parentSessionId") or "")
            if parent:
                st["parent"] = parent
        elif etype == "subagent.catalog":
            if not st["created_at"]:
                st["created_at"] = _to_ms(data.get("createdAt")) or at
            parent = str(data.get("parentSessionId") or data.get("parentId") or "")
            if parent:
                st["parent"] = st["parent"] or parent
        elif etype == "subagent.status":
            status = str(data.get("status") or "")
            if status:
                st["status"] = status
                st["running"] = status == "running"
                if st["running"]:
                    st["terminal"] = False
                    st["stop_reason"] = ""
                else:
                    st["terminal"] = True
                    if status == "error" and not st["stop_reason"]:
                        st["stop_reason"] = "error"
        elif etype == "subagent.turn.end":
            reason = str(data.get("reason") or "")
            st["running"] = False
            st["terminal"] = True
            st["stop_reason"] = reason
            st["status"] = "error" if reason == "error" else "idle"
        elif etype == "subagent.usage":
            used = data.get("usage") if isinstance(data.get("usage"), dict) else {}
            if used:
                st["has_usage"] = True
                _add_tokens(st["usage"], _usage_tokens(used))
        elif etype == "subagent.message":
            used = data.get("usage") if isinstance(data.get("usage"), dict) else {}
            if used:
                _add_tokens(st["message_usage"], _usage_tokens(used))
    return states


def _parent_cancel_state(events: list[dict[str, Any]]) -> int:
    """# 最近一次父 run 取消/超时时间（epoch ms；无则 0）。Latest parent run.cancelled time."""
    at = 0
    for ev in events:
        if str(ev.get("type") or "") != "run.cancelled":
            continue
        at = max(at, _event_time_ms(ev))
    return at


def _effective_agent_state(
    ev_state: dict[str, Any] | None,
    log_summary: dict[str, Any] | None,
    parent_cancel_at: int,
) -> dict[str, Any]:
    """# 合成最终状态：日志终态优先于 stale running；父 run 取消/超时后判定中止。Effective state."""
    ev = ev_state or {}
    ev_running = bool(ev.get("running"))
    ev_status = str(ev.get("status") or "idle")
    ev_stop = str(ev.get("stop_reason") or "")
    running = False
    status = "idle"
    stop_reason = ""
    if log_summary is not None and (log_summary.get("terminal") or log_summary.get("running")):
        if log_summary.get("running") and not log_summary.get("terminal"):
            running = True
            status = "running"
        else:
            running = False
            stop_reason = str(log_summary.get("stop_reason") or "")
            if not stop_reason and str(log_summary.get("status") or "") == "error":
                stop_reason = "error"
            status = (
                "error"
                if (stop_reason == "error" or log_summary.get("status") == "error")
                else "idle"
            )
    elif ev_running:
        running = True
        status = "running"
    else:
        stop_reason = ev_stop or ("error" if ev_status == "error" else "")
        status = "error" if (ev_status == "error" or stop_reason == "error") else "idle"
    updated_at = max(
        int(ev.get("updated_at") or 0),
        int((log_summary or {}).get("updated_at") or 0),
        int(ev.get("started_at") or 0),
        int((log_summary or {}).get("created_at") or 0),
    )
    started_at = int(ev.get("started_at") or 0) or int((log_summary or {}).get("created_at") or 0)
    if running and parent_cancel_at > 0 and parent_cancel_at >= max(updated_at, started_at):
        running = False
        status = "idle"
        stop_reason = "aborted"
    return {
        "status": status,
        "running": running,
        "stop_reason": stop_reason,
        "updated_at": updated_at,
        "started_at": started_at,
    }


def _agent_descendants(
    parents: dict[str, str],
    catalogs: dict[str, dict[str, Any]],
    states: dict[str, dict[str, Any]],
    agent_id: str,
    root_id: str,
    token_totals: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """# 递归后代扁平摘要（含相对深度/累计 Token），供前端递归展示。Recursive descendants."""
    children_map: dict[str, list[str]] = {}
    for cid, pid in parents.items():
        if cid and pid and cid != pid:
            children_map.setdefault(pid, []).append(cid)
    base_depth = _agent_depth(parents, agent_id, root_id)
    out: list[dict[str, Any]] = []
    seen: set[str] = {agent_id}
    queue: list[tuple[str, int]] = [(agent_id, 1)]
    while queue:
        parent, rel_depth = queue.pop(0)
        kids = sorted(
            children_map.get(parent, []),
            key=lambda cid: (int((catalogs.get(cid) or {}).get("createdAt") or 0), cid),
        )
        for cid in kids:
            if cid in seen:
                continue
            seen.add(cid)
            info = catalogs.get(cid) or {}
            state = states.get(cid) or {}
            depth = _agent_depth(parents, cid, root_id)
            out.append(
                {
                    "id": cid,
                    "name": str(info.get("name") or ""),
                    "label": str(info.get("label") or ""),
                    "mode": str(info.get("mode") or ""),
                    "status": str(state.get("status") or "idle"),
                    "running": bool(state.get("running")),
                    "parent_session_id": parent,
                    "delegation_depth": depth,
                    "relative_depth": max(1, depth - base_depth) if rel_depth <= 1 else rel_depth,
                    "created_at": int(info.get("createdAt") or state.get("created_at") or 0),
                    "tokens_total": int((token_totals or {}).get(cid) or 0),
                }
            )
            queue.append((cid, rel_depth + 1))
    return out


def _agent_jobs(events: list[dict[str, Any]], agent_id: str) -> dict[str, Any]:
    """# 当前代理自身名下 job 摘要（仅 agentSessionId==当前 id）。Own job summary."""
    jobs: dict[str, dict[str, Any]] = {}
    for ev in events:
        etype = str(ev.get("type") or "")
        if etype not in {"job.registered", "job.settled"}:
            continue
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        if str(data.get("agentSessionId") or "") != agent_id:
            continue
        jid = str(data.get("jobId") or data.get("id") or "")
        if not jid:
            continue
        row = jobs.get(jid)
        if row is None:
            row = {
                "id": jid,
                "kind": str(data.get("kind") or "job"),
                "label": "",
                "status": "running",
                "settled": False,
                "startedAt": 0,
                "finishedAt": 0,
            }
            jobs[jid] = row
        if data.get("kind"):
            row["kind"] = str(data.get("kind"))
        if data.get("label"):
            row["label"] = str(data.get("label"))
        started = _to_ms(data.get("startedAt")) or _event_time_ms(ev)
        if started and not row["startedAt"]:
            row["startedAt"] = started
        if etype == "job.settled":
            row["settled"] = True
            row["status"] = str(data.get("status") or "completed")
            row["finishedAt"] = _to_ms(data.get("finishedAt")) or _event_time_ms(ev)
    items = sorted(
        jobs.values(),
        key=lambda item: (int(item.get("startedAt") or 0), str(item.get("id") or "")),
    )
    return {
        "running": sum(1 for item in items if not item["settled"]),
        "total": len(items),
        "items": items,
    }


class AgentService:
    """# 子代理会话查看/继续服务（单例）。Subagent session viewer/continuation service."""

    def detail(self, ctx: Any, user: str, root_id: str, agent_id: str) -> dict[str, Any]:
        """# 子代理详情：transcript + 终态 + 自身/后代累计 Token + 直接子代 + 自身 jobs。Subagent detail."""
        root_id = str(root_id or "").strip()
        agent_id = str(agent_id or "").strip()
        if not _AGENT_ID_RE.match(agent_id):
            raise ValueError("无效的子代理 ID")
        store = _store(ctx)
        row = store.query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (root_id,))
        if row is None or row["owner"] != user:
            raise LookupError("session not found")
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        events = _parent_events(ctx, root_id)
        parents, catalogs, statuses = _agent_tree_maps(events)
        event_states = _agent_event_states(events)
        for aid, ev_state in event_states.items():
            parent = str(ev_state.get("parent") or "")
            if parent:
                parents[aid] = parent
        logs = _tree_logs(home, ctx, user, root_id, parents)
        log_summaries: dict[str, dict[str, Any]] = {}
        target_path: Path | None = None
        for cid, (path, header) in logs.items():
            parent = str(header.get("parentSession") or "")
            if parent:
                parents[cid] = parent
            summary = _log_summary(path)
            if summary is None:
                continue
            log_summaries[cid] = summary
            if cid == agent_id:
                target_path = path
        target_summary = log_summaries.get(agent_id)
        log_info: dict[str, Any] | None = None
        if target_path is not None:
            try:
                log_info = parse_child_log(_read_lines(target_path))
            except Exception:  # noqa: BLE001 - fall back to projected events
                log_info = None
        if log_info is not None and target_summary is None:
            target_summary = {
                "tokens": log_info["tokens"],
                "descriptor": log_info["descriptor"],
                "model": log_info["model"],
                "header": log_info["header"],
                "status": log_info["status"],
                "running": log_info["running"],
                "terminal": log_info["terminal"],
                "stop_reason": log_info["stop_reason"],
                "created_at": log_info["created_at"],
                "updated_at": log_info["updated_at"],
                "parent_session": log_info["parent_session"],
                "delegation_depth": log_info["delegation_depth"],
            }
        log_parent = str((log_info or target_summary or {}).get("parent_session") or "")
        parent_id = log_parent or parents.get(agent_id) or root_id
        if parent_id:
            parents[agent_id] = parent_id
        ev_info = transcript_from_events(events, agent_id, parent_id=parent_id)
        if (
            log_info is None
            and target_summary is None
            and not ev_info["catalog"]
            and not ev_info["items"]
        ):
            raise LookupError("子代理不存在")
        # 用日志 descriptor 补齐 catalog（尤其孙代理未投影 catalog 时）。
        for cid, summary in log_summaries.items():
            info = catalogs.setdefault(cid, {})
            desc = summary.get("descriptor") if isinstance(summary.get("descriptor"), dict) else {}
            header = summary.get("header") if isinstance(summary.get("header"), dict) else {}
            if not info.get("label") and desc.get("label"):
                info["label"] = str(desc.get("label") or "")
            if not info.get("mode") and desc.get("mode"):
                info["mode"] = str(desc.get("mode") or "")
            if not info.get("provider") and desc.get("provider"):
                info["provider"] = str(desc.get("provider") or "")
            if not info.get("createdAt"):
                info["createdAt"] = summary.get("created_at") or header.get("createdAt") or 0
            info.setdefault("agentSessionId", cid)
            if not info.get("parentSessionId") and summary.get("parent_session"):
                info["parentSessionId"] = summary["parent_session"]
        parent_cancel_at = _parent_cancel_state(events)
        tree_ids: set[str] = {agent_id}
        for aid in set(parents) | set(catalogs) | set(log_summaries):
            if aid == root_id:
                continue
            if _parent_chain_ok(parents, aid, root_id, MAX_AGENT_DEPTH):
                tree_ids.add(aid)
        changed = True
        while changed:
            changed = False
            for aid in set(parents) | set(log_summaries):
                if aid in tree_ids or aid == root_id:
                    continue
                if str(parents.get(aid) or "") in tree_ids:
                    tree_ids.add(aid)
                    changed = True
        states: dict[str, dict[str, Any]] = {}
        for aid in tree_ids:
            states[aid] = _effective_agent_state(
                event_states.get(aid), log_summaries.get(aid), parent_cancel_at
            )
        own_map: dict[str, dict[str, int]] = {}
        for aid in tree_ids:
            summary = log_summaries.get(aid)
            log_tokens = _normalize_tokens((summary or {}).get("tokens"))
            if aid == agent_id and log_info is not None:
                log_tokens = _normalize_tokens(log_info.get("tokens"))
            if any(int(log_tokens.get(key) or 0) for key in _TOKEN_KEYS):
                own_map[aid] = log_tokens
            else:
                ev_state = event_states.get(aid) or {}
                used = (
                    ev_state.get("usage")
                    if ev_state.get("has_usage")
                    else ev_state.get("message_usage")
                )
                own_map[aid] = _normalize_tokens(used)
        children_map: dict[str, list[str]] = {}
        for aid in tree_ids:
            pid = str(parents.get(aid) or "")
            if pid and pid != aid:
                children_map.setdefault(pid, []).append(aid)
        cumulative_cache: dict[str, dict[str, int]] = {}

        def cumulative(aid: str, seen: set[str] | None = None) -> dict[str, int]:
            """# 计算代理自身+全部后代累计 Token（带环保护）。Cumulative tokens."""
            cached = cumulative_cache.get(aid)
            if cached is not None:
                return cached
            visited = set(seen or set())
            if aid in visited:
                return _empty_tokens()
            visited.add(aid)
            total = _empty_tokens()
            _add_tokens(total, own_map.get(aid) or _empty_tokens())
            for child_id in children_map.get(aid, []):
                _add_tokens(total, cumulative(child_id, visited))
            cumulative_cache[aid] = total
            return total

        token_totals = {aid: int(cumulative(aid)["total"]) for aid in tree_ids}
        target_state = states.get(agent_id) or _effective_agent_state(
            event_states.get(agent_id), target_summary, parent_cancel_at
        )
        running = bool(target_state["running"])
        status = str(target_state["status"])
        stop_reason = str(target_state["stop_reason"])
        own_tokens = own_map.get(agent_id) or _empty_tokens()
        tokens = cumulative(agent_id)
        descendants = _agent_descendants(
            parents, catalogs, states, agent_id, root_id, token_totals
        )
        children = _agent_children(parents, catalogs, statuses, agent_id, root_id, states)
        ancestors = _agent_lineage(parents, catalogs, agent_id, root_id)
        event_depth = _agent_depth(parents, agent_id, root_id)
        log_depth = int((log_info or target_summary or {}).get("delegation_depth") or 0)
        delegation_depth = log_depth or event_depth
        jobs = _agent_jobs(events, agent_id)
        raw_jobs = (log_info or {}).get("jobs")
        log_jobs = raw_jobs if isinstance(raw_jobs, dict) else None
        if log_jobs and int(log_jobs.get("total") or 0) > 0:
            jobs = log_jobs
        catalog = ev_info["catalog"] or catalogs.get(agent_id) or {}
        desc_raw = (log_info or {}).get("descriptor") or (target_summary or {}).get("descriptor")
        descriptor = desc_raw if isinstance(desc_raw, dict) else {}
        mode = str(descriptor.get("mode") or catalog.get("mode") or "unknown")
        provider = str(descriptor.get("provider") or catalog.get("provider") or "")
        name = str(catalog.get("name") or descriptor.get("name") or "")
        label = str(catalog.get("label") or descriptor.get("label") or name or "子代理")
        items = (
            list(log_info["items"])
            if log_info and log_info["items"]
            else list(ev_info["items"])
        )
        if log_info and ev_info.get("prompt") and not any(i.get("kind") == "user" for i in items):
            items.insert(
                0,
                {
                    "kind": "user",
                    "text": ev_info["prompt"],
                    "at": int(log_info.get("created_at") or 0),
                },
            )
        model_raw = (log_info or {}).get("model") or (target_summary or {}).get("model") or {}
        model = model_raw if isinstance(model_raw, dict) else {}
        created_at = int(
            (log_info or {}).get("created_at")
            or (target_summary or {}).get("created_at")
            or ev_info.get("created_at")
            or catalog.get("createdAt")
            or 0
        )
        updated_at = int(
            (log_info or {}).get("updated_at")
            or (target_summary or {}).get("updated_at")
            or ev_info.get("updated_at")
            or created_at
            or 0
        )
        readonly = ""
        if mode == "one-shot":
            readonly = "一次性子代理仅可查看会话，不支持继续输入。"
        elif mode == "external":
            readonly = "独立进程子代理仅可查看任务和回传结果，不支持继续输入。"
        elif mode != "continuable":
            readonly = "当前子代理模式不支持继续输入，仅可查看会话。"
        can_message = mode == "continuable"
        source_log = log_info is not None or target_summary is not None
        return {
            "ok": True,
            "agent": {
                "id": agent_id,
                "name": name,
                "label": label,
                "mode": mode,
                "mode_label": {
                    "continuable": "可复用",
                    "one-shot": "一次性",
                    "external": "外部任务",
                }.get(mode, "未知模式"),
                "provider": provider,
                "status": status,
                "running": running,
                "stop_reason": stop_reason,
                "can_message": can_message,
                "can_steer": can_message,
                "readonly_reason": readonly,
                "parent_session_id": parent_id,
                "root_session_id": root_id,
                "ancestors": ancestors,
                "children": children,
                "descendants": descendants,
                "jobs": jobs,
                "model": str(model.get("model") or ""),
                "provider_id": str(model.get("provider") or ""),
                "delegation_depth": delegation_depth,
                "created_at": created_at,
                "updated_at": updated_at,
                "log_available": source_log,
                "source": "log" if source_log else "events",
                "own_tokens": own_tokens,
                "tokens_total": int(tokens["total"]),
                "token_scope": "self+descendants",
            },
            "items": items[:MAX_TRANSCRIPT_ITEMS],
            "tokens": tokens,
            "tokens_self": own_tokens,
            "updated_at": updated_at,
        }

    def message(
        self,
        ctx: Any,
        user: str,
        role: str,
        root_id: str,
        agent_id: str,
        text: str,
        delivery: str = "queue",
    ) -> dict[str, Any]:
        """# 给可复用子代理继续发消息；delivery=queue|steer 透传 Bridge/guard。Send follow-up."""
        clean = str(text or "").strip()
        if not clean:
            raise ValueError("请输入要继续发送给子代理的内容")
        if len(clean) > MAX_AGENT_TEXT:
            raise ValueError("消息过长（最多 20000 字）")
        requested = str(delivery or "queue").strip().lower()
        if requested not in {"queue", "steer"}:
            raise ValueError("delivery 必须是 queue 或 steer")
        detail = self.detail(ctx, user, root_id, agent_id)
        agent = detail["agent"]
        if not agent["can_message"]:
            raise ValueError(agent.get("readonly_reason") or "该子代理不支持继续输入")
        effective = requested
        fallback = ""
        if requested == "steer" and not agent.get("running"):
            effective = "queue"
            fallback = "not_running"
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        try:
            result = bridge.prompt_agent(
                ctx, user, role, root_id, agent_id, clean, delivery=effective
            )
        except TypeError as exc:
            msg = str(exc)
            if "delivery" not in msg and "keyword" not in msg and "positional" not in msg:
                raise
            result = bridge.prompt_agent(ctx, user, role, root_id, agent_id, clean)
        payload = dict(result) if isinstance(result, dict) else {}
        actual = str(payload.get("delivery") or effective)
        if actual not in {"queue", "steer"}:
            actual = effective
        if requested == "steer" and actual != "steer":
            fallback = str(payload.get("fallback") or fallback or "steer")
        payload.setdefault("ok", True)
        payload.setdefault("agentSessionId", agent_id)
        payload.setdefault("messageId", "")
        payload.setdefault("mode", actual)
        payload["delivery"] = actual
        payload["requested_delivery"] = requested
        payload.setdefault("steered", actual == "steer")
        if fallback:
            payload["fallback"] = fallback
        store = _store(ctx)
        store.audit(
            ctx,
            user,
            role,
            "agent.prompt",
            root_id,
            agent=agent_id,
            chars=len(clean),
            delivery=actual,
            requested=requested,
        )
        return payload
