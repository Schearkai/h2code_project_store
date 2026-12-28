"""
# h2agent 用量与轨迹统计 / h2agent usage and trajectory statistics

按用户聚合会话/消息/工具/Token/审批/子代理/上传/自动化等用量（来自 h2agent SQLite 事件与索引），
提供近 14 天活动序列与最近会话明细。Token 优先取 assistant.usage/subagent.usage（含主会话与全部后代
子代理）；仅旧会话/旧子代理回退 assistant.message/subagent.message usage，并按
(session,turn,step,agentSessionId) 去重、不与 usage 事件双计。已删除会话的遗留事件按
learning.sqlite3.deleted_sessions 归属用户计入 totals/daily/whale，但不重建 sessions 行、不伪造会话明细。
近 14 天按北京时间自然日聚合；当日计费 token（未缓存输入+缓存读+输出）与鲸鱼娘 today.tokens 同口径。
可选查询 DeepSeek 余额（服务端持 key 调用 /user/balance，并发对冲刺（最多 2 轮 × 2 路，超时 4.5s）
失败回退上次成功余额、结果缓存 60s，绝不回传或记录 key；refresh=1 可强制刷新），并附带鲸鱼娘挂件
数据（由已启用的 h2agent 原生插件 hook 提供，如鲸鱼娘；见 admin/plugin_packages.py）。OpenAI 兼容或
未配置 key 时明确返回不支持/未配置。
Per-user usage aggregation (sessions, messages, tools, tokens, approvals, subagents, uploads,
automations) from h2agent SQLite; 14-day activity series and recent session breakdown. Tokens prefer
assistant.usage/subagent.usage (root + all descendants); legacy sessions fall back to message usage,
deduped by (session, turn, step, agentSessionId) without double counting. Events of deleted sessions
are attributed via learning.sqlite3.deleted_sessions into totals/daily/whale without recreating session
rows. Daily buckets use Beijing dates; billed tokens match the whale widget's today.tokens. Optional
DeepSeek balance query (server-side /user/balance with 4.5s timeout, hedged retries, stale fallback,
60s cache; never returns/logs the key). OpenAI-compatible or missing-key setups report explicitly.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import socket
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEEPSEEK_BASE = "https://api.deepseek.com"
BALANCE_TIMEOUT = 4.5
BALANCE_TTL = 60.0
BALANCE_ERROR_TTL = 10.0
BALANCE_STALE_MAX = 900.0
BALANCE_HEDGE = 2
BALANCE_ROUNDS = 2
DAILY_DAYS = 14
SESSION_LIMIT = 60
BEIJING = timezone(timedelta(hours=8))
_USAGE_EVENT_TYPES = frozenset({"assistant.usage", "subagent.usage"})
_MESSAGE_USAGE_TYPES = frozenset({"assistant.message", "subagent.message"})
_TOKEN_EVENT_TYPES = _USAGE_EVENT_TYPES | _MESSAGE_USAGE_TYPES
_BALANCE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _balance_diag(payload: dict[str, Any]) -> None:
    """# 余额查询诊断日志（不记录 key；仅追加 JSON 行，超过 400KB 截断）。Append redacted balance diagnostics."""
    try:
        log_dir = Path(__file__).resolve().parents[1] / ".h2" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        path = log_dir / "balance-diag.log"
        try:
            if path.exists() and path.stat().st_size > 400_000:
                path.write_text("", encoding="utf-8")
        except OSError:
            pass
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False, default=str) + chr(10))
    except Exception:  # noqa: BLE001 - diagnostics must never break balance
        pass


def _balance_probe(url: str, headers: dict[str, str], timeout: float) -> dict[str, Any]:
    """# 单次余额请求（线程内执行，不抛异常）。One hedged balance HTTP attempt; never raises."""
    started = time.monotonic()
    try:
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            raw = resp.read(256 * 1024)
        data = json.loads(raw.decode("utf-8", errors="replace"))
        infos = data.get("balance_infos") if isinstance(data, dict) else None
        balances: list[dict[str, Any]] = []
        if isinstance(infos, list):
            for info in infos[:8]:
                if isinstance(info, dict):
                    balances.append(
                        {
                            "currency": str(info.get("currency") or ""),
                            "total": str(info.get("total_balance") or ""),
                            "granted": str(info.get("granted_balance") or ""),
                            "topped_up": str(info.get("topped_up_balance") or ""),
                        }
                    )
        result = {
            "ok": True,
            "supported": True,
            "available": bool(data.get("is_available")) if isinstance(data, dict) else False,
            "balances": balances,
            "checked_at": time.time(),
            "cached": False,
        }
        return {"ok": True, "elapsed": round(time.monotonic() - started, 3), "result": result}
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = exc.read(4096).decode("utf-8", errors="replace")
            parsed = json.loads(body)
            if isinstance(parsed, dict):
                err_obj = parsed.get("error") if isinstance(parsed.get("error"), dict) else {}
                detail = str(err_obj.get("message") or parsed.get("message") or "")[:160]
        except Exception:  # noqa: BLE001 - best-effort body
            detail = ""
        return {
            "ok": False,
            "http": int(exc.code),
            "detail": detail,
            "elapsed": round(time.monotonic() - started, 3),
        }
    except Exception as exc:  # noqa: BLE001 - network/diagnostic boundary
        reason = str(getattr(exc, "reason", exc))[:160]
        return {
            "ok": False,
            "error": type(exc).__name__,
            "reason": reason,
            "elapsed": round(time.monotonic() - started, 3),
        }


def _usage_parts(usage: Any) -> tuple[int, int, int, int, int, int]:
    """# 解析 usage（uncached input / output / total / cacheRead / cacheWrite / prompt）。Parse DSH TokenUsage."""
    if not isinstance(usage, dict):
        return 0, 0, 0, 0, 0, 0
    inp = int(usage.get("inputTokens") or usage.get("input_tokens") or 0)
    out = int(usage.get("outputTokens") or usage.get("output_tokens") or 0)
    cre = int(usage.get("cacheReadTokens") or usage.get("cache_read_input_tokens") or 0)
    cwr = int(usage.get("cacheWriteTokens") or usage.get("cache_creation_input_tokens") or 0)
    total = int(usage.get("totalTokens") or usage.get("total_tokens") or 0)
    inp, out, cre, cwr = max(0, inp), max(0, out), max(0, cre), max(0, cwr)
    if total <= 0:
        total = inp + out + cre + cwr
    prompt = total - out
    if prompt <= 0:
        prompt = inp + cre + cwr
    return inp, out, max(0, total), cre, cwr, max(0, prompt)


def _beijing_day(ts: Any) -> str:
    """# 时间戳对应的北京时间日期键（YYYY-MM-DD；非法返回空串）。Beijing day key for a timestamp."""
    try:
        return datetime.fromtimestamp(float(ts), BEIJING).date().isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def _deleted_session_ids(ctx: Any, user: str) -> set[str]:
    """# 读 learning.sqlite3.deleted_sessions，返回该用户已删除会话 id（只读；缺失/异常空集）。Deleted ids."""
    try:
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        h2_dir = Path(home.h2(ctx))
    except Exception:  # noqa: BLE001 - fallback for fake/unit contexts
        h2_dir = Path(__file__).resolve().parents[1] / ".h2"
    path = h2_dir / "learning.sqlite3"
    if not path.is_file():
        return set()
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2.0)
        rows = conn.execute(
            "SELECT session_id FROM deleted_sessions WHERE user = ?", (user,)
        ).fetchall()
        return {str(row[0]) for row in rows if row and row[0]}
    except (sqlite3.Error, OSError, ValueError):
        return set()
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def _orphan_event_rows(st: Any, ctx: Any, session_ids: list[str]) -> list[dict[str, Any]]:
    """# 分块读取已删除会话的遗留事件（每块 400 个参数，避开 SQLite 变量上限）。Read orphan events."""
    rows: list[dict[str, Any]] = []
    for start in range(0, len(session_ids), 400):
        chunk = session_ids[start : start + 400]
        marks = ",".join("?" for _ in chunk)
        rows.extend(
            st.query(
                ctx,
                "SELECT e.session_id AS session_id, e.seq AS seq, e.type AS type, "
                "e.data AS data, e.time AS time FROM session_events e "
                f"WHERE e.session_id IN ({marks}) ORDER BY e.seq",
                tuple(chunk),
            )
        )
    return rows


def _effective_token_events(token_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """# 选有效 token 事件：优先 usage；旧会话/旧代理回退 message 并按 (session,turn,step,agent) 去重。"""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in token_rows:
        etype = str(row.get("type") or "")
        if etype not in _TOKEN_EVENT_TYPES:
            continue
        try:
            data = json.loads(row.get("data") or "{}")
        except (TypeError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        kind = "subagent" if etype.startswith("subagent.") else "root"
        agent = str(data.get("agentSessionId") or "") if kind == "subagent" else ""
        sid = str(row.get("session_id") or "")
        groups.setdefault((sid, kind, agent), []).append(
            {"row": row, "type": etype, "data": data}
        )
    selected: list[dict[str, Any]] = []
    seen_message_keys: set[tuple[Any, ...]] = set()
    for (sid, kind, agent), items in groups.items():
        usage_items = [item for item in items if item["type"] in _USAGE_EVENT_TYPES]
        if usage_items:
            chosen = usage_items
            fallback = False
        else:
            chosen = []
            fallback = True
            for item in items:
                if item["type"] not in _MESSAGE_USAGE_TYPES:
                    continue
                data = item["data"]
                inp, out, total, cre, cwr, _prompt = _usage_parts(data.get("usage"))
                if inp + out + total + cre + cwr <= 0:
                    continue
                key = (sid, data.get("turn"), data.get("step"), agent)
                if key in seen_message_keys:
                    continue
                seen_message_keys.add(key)
                chosen.append(item)
        for item in chosen:
            data = item["data"]
            parts = _usage_parts(data.get("usage"))
            inp, out, total, cre, cwr, _prompt = parts
            selected.append(
                {
                    "session_id": sid,
                    "kind": kind,
                    "agent": agent,
                    "type": item["type"],
                    "fallback": fallback,
                    "usage": data.get("usage") if isinstance(data.get("usage"), dict) else {},
                    "time": float(item["row"].get("time") or 0),
                    "parts": parts,
                    "billed": inp + out + cre,
                    "turn": data.get("turn"),
                    "step": data.get("step"),
                    "at": data.get("at"),
                }
            )
    selected.sort(key=lambda e: (e["time"], e["session_id"], e["kind"], e["agent"]))
    return selected


def _plugin_usage_events(
    events: list[dict[str, Any]], effective: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """# 为 usage hook 补齐旧会话回退用量（合成 usage 行，不改原事件；whale 只认 usage 事件）。"""
    merged = list(events)
    for item in effective:
        if not item["fallback"]:
            continue
        inp, out, total, _cre, _cwr, _prompt = item["parts"]
        if inp + out + total <= 0:
            continue
        payload: dict[str, Any] = {
            "usage": item["usage"],
            "at": item["at"] or int(item["time"] * 1000),
        }
        if item["turn"] is not None:
            payload["turn"] = item["turn"]
        if item["step"] is not None:
            payload["step"] = item["step"]
        if item["kind"] == "subagent":
            payload["agentSessionId"] = item["agent"]
        merged.append(
            {
                "session_id": item["session_id"],
                "type": "assistant.usage" if item["kind"] == "root" else "subagent.usage",
                "data": json.dumps(payload, ensure_ascii=False),
                "time": item["time"],
            }
        )
    return merged


def _tuple_tokens(usage: Any) -> tuple[int, int, int]:
    """# 解析 usage 三元组（input/output/total）。Parse usage tokens."""
    inp, out, total, _cre, _cwr, _prompt = _usage_parts(usage)
    return inp, out, total


def _cache_rate(cache_read: int, prompt: int) -> float:
    """# 缓存命中率（与 DSH 同口径，0-100）。Cache hit rate (DSH formula)."""
    if prompt <= 0:
        return 0.0
    return round(max(0.0, min(100.0, cache_read / prompt * 100.0)), 1)


class UsageService:
    """# 用户用量统计与 DeepSeek 余额服务（单例）。Per-user usage/balance service."""

    def _store(self, ctx: Any) -> Any:
        """# 经 ctx.module 取 store。Load store module."""
        return ctx.module.load_module("h2agent/admin/store")

    def summary(
        self, ctx: Any, user: str, *, include_balance: bool = False, refresh_balance: bool = False
    ) -> dict[str, Any]:
        """# 聚合当前用户用量；可选附带余额。Aggregate usage for one user."""
        st = self._store(ctx)
        sessions = st.query(
            ctx,
            "SELECT id, title, preset, permission, model, reasoning, status, archived, "
            "workspace_path, created_at, updated_at FROM sessions WHERE owner = ? "
            "ORDER BY updated_at DESC",
            (user,),
        )
        session_ids = [row["id"] for row in sessions]
        known = set(session_ids)
        deleted_ids = _deleted_session_ids(ctx, user)
        orphan_ids = sorted(deleted_ids - known)

        def rows(sql: str) -> list[dict[str, Any]]:
            """# 执行按 owner 关联查询。Run owner-scoped join query."""
            return st.query(ctx, sql, (user,))

        approval_counts = rows(
            "SELECT a.session_id AS session_id, a.status AS status, COUNT(*) AS n FROM approvals a "
            "JOIN sessions s ON s.id = a.session_id WHERE s.owner = ? "
            "GROUP BY a.session_id, a.status"
        )
        question_counts = rows(
            "SELECT q.session_id AS session_id, q.status AS status, COUNT(*) AS n FROM questions q "
            "JOIN sessions s ON s.id = q.session_id WHERE s.owner = ? "
            "GROUP BY q.session_id, q.status"
        )
        session_events: list[dict[str, Any]] = list(
            rows(
                "SELECT e.session_id AS session_id, e.seq AS seq, e.type AS type, "
                "e.data AS data, e.time AS time FROM session_events e "
                "JOIN sessions s ON s.id = e.session_id WHERE s.owner = ? ORDER BY e.seq"
            )
        )
        orphan_events = _orphan_event_rows(st, ctx, orphan_ids)
        orphan_event_sids = {str(row.get("session_id") or "") for row in orphan_events}
        orphan_event_sids.discard("")
        all_events = session_events + orphan_events
        uploads = st.query_one(
            ctx,
            "SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS bytes FROM uploads WHERE owner = ?",
            (user,),
        ) or {"n": 0, "bytes": 0}
        task_rows = st.query(
            ctx,
            "SELECT id, name, enabled, cron, timezone, next_run_at, last_status, session_mode, "
            "workspace_path, updated_at FROM automations WHERE owner = ? ORDER BY updated_at DESC",
            (user,),
        )
        run_rows = st.query(
            ctx,
            "SELECT status, COUNT(*) AS n FROM automation_runs WHERE owner = ? GROUP BY status",
            (user,),
        )
        breakdown_sids = list(dict.fromkeys([*session_ids, *sorted(orphan_event_sids)]))
        breakdown: dict[str, dict[str, Any]] = {
            sid: {
                "user_messages": 0,
                "assistant_messages": 0,
                "thinking": 0,
                "tool_calls": 0,
                "tool_results": 0,
                "tool_errors": 0,
                "approval_requests": 0,
                "approvals_allowed": 0,
                "approvals_rejected": 0,
                "approvals_pending": 0,
                "approvals_auto_rejected": 0,
                "subagent_messages": 0,
                "subagents": 0,
                "questions": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "root_total_tokens": 0,
                "subagent_total_tokens": 0,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "prompt_tokens": 0,
                "cache_hit_rate": 0.0,
            }
            for sid in breakdown_sids
        }
        agents: dict[str, set[str]] = {sid: set() for sid in breakdown_sids}
        token_rows: list[dict[str, Any]] = []
        for row in all_events:
            sid = str(row.get("session_id") or "")
            if sid not in breakdown:
                continue
            etype = str(row.get("type") or "")
            b = breakdown[sid]
            if etype == "user.message":
                b["user_messages"] += 1
            elif etype == "assistant.message":
                b["assistant_messages"] += 1
            elif etype == "thinking.message":
                b["thinking"] += 1
            elif etype in {"tool.call", "subagent.tool.call"}:
                b["tool_calls"] += 1
            elif etype in {"tool.result", "subagent.tool.result"}:
                b["tool_results"] += 1
                try:
                    data = json.loads(row.get("data") or "{}")
                except ValueError:
                    data = {}
                if isinstance(data, dict) and bool(data.get("isError")):
                    b["tool_errors"] += 1
            if etype == "subagent.message":
                b["subagent_messages"] += 1
            if etype in _TOKEN_EVENT_TYPES:
                token_rows.append(row)
            if etype.startswith("subagent."):
                try:
                    data = json.loads(row.get("data") or "{}")
                except ValueError:
                    data = {}
                agent = str(data.get("agentSessionId") or "") if isinstance(data, dict) else ""
                if agent:
                    agents[sid].add(agent)
        effective_tokens = _effective_token_events(token_rows)
        for item in effective_tokens:
            b = breakdown.get(item["session_id"])
            if b is None:
                continue
            inp, out, total, cre, cwr, prompt = item["parts"]
            b["input_tokens"] += inp
            b["output_tokens"] += out
            b["total_tokens"] += total
            b["cache_read_tokens"] += cre
            b["cache_write_tokens"] += cwr
            b["prompt_tokens"] += prompt
            if item["kind"] == "root":
                b["root_total_tokens"] += total
            else:
                b["subagent_total_tokens"] += total
        for row in approval_counts:
            sid = row["session_id"]
            if sid not in breakdown:
                continue
            status = str(row["status"] or "")
            n = int(row["n"] or 0)
            b = breakdown[sid]
            if status == "allowed":
                b["approvals_allowed"] += n
            elif status == "rejected":
                b["approvals_rejected"] += n
            elif status == "pending":
                b["approvals_pending"] += n
            elif status == "expired":
                b["approvals_auto_rejected"] += n
        for row in question_counts:
            sid = row["session_id"]
            if sid in breakdown:
                breakdown[sid]["questions"] += int(row["n"] or 0)
        for sid, values in agents.items():
            breakdown[sid]["subagents"] = len(values)

        for b in breakdown.values():
            b["cache_hit_rate"] = _cache_rate(b["cache_read_tokens"], b["prompt_tokens"])
        session_items: list[dict[str, Any]] = []
        for row in sessions[:SESSION_LIMIT]:
            item = dict(row)
            item.update(breakdown.get(row["id"], {}))
            item["archived"] = bool(row["archived"])
            session_items.append(item)

        orphan_sessions = sorted(orphan_event_sids)
        totals: dict[str, Any] = {
            "sessions": len(sessions),
            "sessions_active": sum(1 for row in sessions if not row["archived"]),
            "sessions_archived": sum(1 for row in sessions if row["archived"]),
            "user_messages": 0,
            "assistant_messages": 0,
            "subagent_messages": 0,
            "tool_calls": 0,
            "tool_errors": 0,
            "approvals_allowed": 0,
            "approvals_rejected": 0,
            "approvals_pending": 0,
            "approvals_auto_rejected": 0,
            "questions": 0,
            "subagents": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "root_total_tokens": 0,
            "subagent_total_tokens": 0,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "prompt_tokens": 0,
            "cache_hit_rate": 0.0,
            "orphan_sessions": len(orphan_sessions),
            "orphan_total_tokens": 0,
        }
        for b in breakdown.values():
            totals["user_messages"] += b["user_messages"]
            totals["assistant_messages"] += b["assistant_messages"]
            totals["subagent_messages"] += b["subagent_messages"]
            totals["tool_calls"] += b["tool_calls"]
            totals["tool_errors"] += b["tool_errors"]
            totals["approvals_allowed"] += b["approvals_allowed"]
            totals["approvals_rejected"] += b["approvals_rejected"]
            totals["approvals_pending"] += b["approvals_pending"]
            totals["approvals_auto_rejected"] += b["approvals_auto_rejected"]
            totals["questions"] += b["questions"]
            totals["subagents"] += b["subagents"]
            totals["input_tokens"] += b["input_tokens"]
            totals["output_tokens"] += b["output_tokens"]
            totals["total_tokens"] += b["total_tokens"]
            totals["root_total_tokens"] += b["root_total_tokens"]
            totals["subagent_total_tokens"] += b["subagent_total_tokens"]
            totals["cache_read_tokens"] += b["cache_read_tokens"]
            totals["cache_write_tokens"] += b["cache_write_tokens"]
            totals["prompt_tokens"] += b["prompt_tokens"]
        totals["orphan_total_tokens"] = sum(
            breakdown[sid]["total_tokens"] for sid in orphan_sessions
        )
        totals["cache_hit_rate"] = _cache_rate(totals["cache_read_tokens"], totals["prompt_tokens"])
        totals["messages"] = (
            totals["user_messages"] + totals["assistant_messages"] + totals["subagent_messages"]
        )
        totals["uploads"] = int(uploads.get("n") or 0)
        totals["upload_bytes"] = int(uploads.get("bytes") or 0)
        totals["automation_tasks"] = len(task_rows)
        totals["automation_enabled"] = sum(1 for row in task_rows if row["enabled"])
        runs_by_status = {str(row["status"]): int(row["n"] or 0) for row in run_rows}
        totals["automation_runs"] = sum(runs_by_status.values())
        totals["automation_runs_ok"] = int(runs_by_status.get("ok", 0))
        totals["automation_runs_failed"] = int(
            runs_by_status.get("failed", 0)
            + runs_by_status.get("timeout", 0)
            + runs_by_status.get("interrupted", 0)
        )

        # 14-day activity (Beijing dates, aligned with the whale widget's today key).
        today = datetime.now(BEIJING).date()
        days = [today - timedelta(days=offset) for offset in range(DAILY_DAYS - 1, -1, -1)]
        daily: dict[str, dict[str, float]] = {
            day.isoformat(): {
                "tokens": 0,
                "total_tokens": 0,
                "messages": 0,
                "tools": 0,
                "cache_read": 0,
                "cache_write": 0,
                "prompt": 0,
            }
            for day in days
        }
        for row in all_events:
            key = _beijing_day(row.get("time"))
            if key not in daily:
                continue
            etype = str(row.get("type") or "")
            if etype in {"user.message", "assistant.message", "subagent.message"}:
                daily[key]["messages"] += 1
            if etype in {"tool.call", "subagent.tool.call"}:
                daily[key]["tools"] += 1
        for item in effective_tokens:
            key = _beijing_day(item["time"])
            if key not in daily:
                continue
            inp, out, total, cre, cwr, prompt = item["parts"]
            # 与 whale usage_tokens 同口径：未缓存输入 + 缓存读 + 输出（不含缓存写）。
            daily[key]["tokens"] += inp + out + cre
            daily[key]["total_tokens"] += total
            daily[key]["cache_read"] += cre
            daily[key]["cache_write"] += cwr
            daily[key]["prompt"] += prompt
        for day in days:
            row = daily[day.isoformat()]
            row["cache_hit_rate"] = _cache_rate(int(row["cache_read"]), int(row["prompt"]))
        daily_list = [{"date": day.isoformat(), **daily[day.isoformat()]} for day in days]

        automations = {
            "tasks": len(task_rows),
            "enabled": totals["automation_enabled"],
            "runs": runs_by_status,
            "next": [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "enabled": bool(row["enabled"]),
                    "cron": row["cron"],
                    "timezone": row["timezone"],
                    "next_run_at": row["next_run_at"],
                    "last_status": row["last_status"],
                }
                for row in task_rows[:10]
            ],
        }
        balance = (
            self.balance(ctx, user, force=refresh_balance) if include_balance else None
        )
        plugin_events = _plugin_usage_events(all_events, effective_tokens)
        extras: dict[str, Any] = {}
        try:
            packages = ctx.module.load_module("h2agent/admin/plugin_packages")
            extras = packages.usage_extras(ctx, user, sessions, plugin_events)
        except Exception:  # noqa: BLE001 - native plugin hooks are best-effort
            extras = {}
        out: dict[str, Any] = {
            "ok": True,
            "user": user,
            "generated_at": time.time(),
            "totals": totals,
            "sessions": session_items,
            "daily": daily_list,
            "automations": automations,
            "balance": balance,
        }
        out.update(extras)
        return out

    def balance(self, ctx: Any, user: str, *, force: bool = False) -> dict[str, Any]:
        """# 查询 DeepSeek 余额（并发对冲刺+重试；失败回退上次成功余额；缓存；不回传 key）。Balance."""
        llm = ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)
        cfg = llm.load(ctx, user)
        if cfg.get("provider") != "deepseek":
            return {
                "ok": False,
                "supported": False,
                "reason": "余额查询仅支持 DeepSeek API；当前为 OpenAI 兼容配置",
            }
        key = str(cfg.get("api_key") or "")
        if not key:
            return {"ok": False, "supported": True, "reason": "尚未配置 DeepSeek API Key"}
        base = str(cfg.get("base_url") or DEEPSEEK_BASE).rstrip("/")
        cache_key = hashlib.sha256((user + "|" + base + "|" + key).encode("utf-8")).hexdigest()[:24]
        now = time.monotonic()
        cached = _BALANCE_CACHE.get(cache_key)
        if not force and cached is not None and now - cached[0] < cached[1].get("_ttl", BALANCE_TTL):
            result = dict(cached[1])
            result.pop("_ttl", None)
            result["cached"] = True
            return result
        prev_good = cached if (cached is not None and cached[1].get("ok") and not cached[1].get("stale")) else None
        url = base + "/user/balance"
        headers = {"Accept": "application/json", "x-api-key": key, "User-Agent": "h2agent/0.1"}
        started = time.monotonic()
        results: list[dict[str, Any]] = []
        winner: dict[str, Any] | None = None
        permanent: dict[str, Any] | None = None
        # 并发对冲刺：同一时刻最多 2 路；某一路成功立即返回，避免单连接偶发卡住拖慢整次查询。
        for _round in range(BALANCE_ROUNDS):
            q: queue.Queue[dict[str, Any]] = queue.Queue()
            workers = [
                threading.Thread(
                    target=lambda queue_ref=q: queue_ref.put(
                        _balance_probe(url, headers, BALANCE_TIMEOUT)
                    ),
                    daemon=True,
                )
                for _ in range(BALANCE_HEDGE)
            ]
            for worker in workers:
                worker.start()
            deadline = time.monotonic() + BALANCE_TIMEOUT + 0.6
            round_results: list[dict[str, Any]] = []
            while time.monotonic() < deadline and len(round_results) < BALANCE_HEDGE:
                try:
                    item = q.get(timeout=0.12)
                except queue.Empty:
                    continue
                round_results.append(item)
                results.append(item)
                if item.get("ok"):
                    winner = item
                    break
                if item.get("http") in (400, 401, 403, 404):
                    permanent = item
                    break
            if winner or permanent:
                break
        elapsed = round(time.monotonic() - started, 3)
        result: dict[str, Any]
        ttl = BALANCE_TTL
        if winner:
            result = winner["result"]
            result["attempts"] = len(results) + (BALANCE_HEDGE - 1 if len(results) == 1 else 0)
            result["elapsed"] = elapsed
            _BALANCE_CACHE[cache_key] = (now, {**result, "_ttl": ttl})
        else:
            if permanent:
                code = int(permanent.get("http") or 0)
                detail = str(permanent.get("detail") or "")
                reason = f"余额查询失败（HTTP {code}）" + ("：" + detail if detail else "") + "；请检查 Key、Base URL 或网络"
            else:
                errs = []
                for item in results:
                    err = item.get("error") or ""
                    why = item.get("reason") or ""
                    label = (err + (": " if err and why else "") + why).strip() or "未知网络错误"
                    if label not in errs:
                        errs.append(label)
                summary = "；".join(errs[:2]) or "未知网络错误"
                reason = f"余额查询失败（{summary}；已并发重试 {len(results)} 次，耗时 {elapsed}s）"
            stale = None
            if prev_good is not None:
                age = now - prev_good[0]
                if age <= BALANCE_STALE_MAX:
                    stale = dict(prev_good[1])
                    stale.pop("_ttl", None)
                    stale["cached"] = True
                    stale["stale"] = True
                    stale["warning"] = (
                        "实时刷新失败，沿用上次余额（" + time.strftime("%H:%M", time.localtime(stale.get("checked_at") or time.time())) + "）；"
                        + reason
                    )
                    stale["checked_at"] = stale.get("checked_at") or time.time()
                    _BALANCE_CACHE[cache_key] = (now, {**stale, "_ttl": BALANCE_ERROR_TTL})
                    _balance_diag(
                        {
                            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "outcome": "stale",
                            "elapsed": elapsed,
                            "attempts": results,
                            "dns": _diag_dns(),
                            "proxy_env": [k for k in os.environ if "proxy" in k.lower()],
                        }
                    )
                    return stale
            result = {
                "ok": False,
                "supported": True,
                "reason": reason,
                "checked_at": time.time(),
                "cached": False,
                "attempts": len(results),
                "elapsed": elapsed,
            }
            ttl = BALANCE_ERROR_TTL
            _BALANCE_CACHE[cache_key] = (now, {**result, "_ttl": ttl})
        if results and (len(results) > 1 or elapsed > 1.0 or any(not r.get("ok") for r in results)):
            _balance_diag(
                {
                    "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "outcome": "ok" if result.get("ok") else "error",
                    "elapsed": elapsed,
                    "attempts": results,
                    "dns": _diag_dns(),
                    "proxy_env": [k for k in os.environ if "proxy" in k.lower()],
                }
            )
        return result


def _diag_dns() -> list[str]:
    """# 诊断用：解析 DeepSeek 域名地址（不含 key）。Resolve DeepSeek host addresses for diagnostics."""
    try:
        host = DEEPSEEK_BASE.split("://", 1)[-1].split("/", 1)[0]
        return sorted({item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
    except Exception:  # noqa: BLE001
        return []
