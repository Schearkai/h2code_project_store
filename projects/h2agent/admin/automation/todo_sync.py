"""
# h2agent 自动化任务清单同步 / h2agent automation todo sync

根会话的任务清单（todo.write）是自动化进度的唯一展示；子代理各自维护的 todo 不会投影到根。
本模块按“步骤 N”把根清单项与 subagent catalog/最终消息对应：子代理完成/失败/待人工时实时更新
根清单（prompt 仍要求根代理主动维护）；自动化结束时按根最终回复的状态表兜底定稿；启动时对最近
已结束但清单仍停在 pending/in_progress 的自动化运行做一次修复。只追加 todo.write 事件（source=
automation-sync），不改产物、不执行模型调用。

Maps root todo items to subagents by step number, updates the root todo in real time and finalizes
from the final response table; startup repair for recent stale automation runs. Only appends
todo.write events with source=automation-sync.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

STEP_RE = re.compile(r"步骤\s*(\d+)")
CATALOG_STEP_RE = re.compile(r"(?:步骤|step)\s*(\d+)", re.IGNORECASE)
TABLE_ROW_RE = re.compile(r"^\|\s*(\d+)\s+[^|]*\|\s*([^|]+)\|")
NOTE_RE = re.compile(r"（(?:待人工|部分完成|失败|受阻)[^）]*）\s*$")


def _store(ctx: Any) -> Any:
    """# 主存储模块。Main store module."""
    return ctx.module.load_module("h2agent/admin/store")


def _decode(value: Any) -> Any:
    """# 安全解码事件 data。Decode event data."""
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return {}
    return {}


def _load_events(ctx: Any, session_id: str) -> list[dict[str, Any]]:
    """# 读取根会话事件。Load root session events."""
    rows = _store(ctx).query(
        ctx,
        "SELECT seq,type,data,time FROM session_events WHERE session_id = ? ORDER BY seq ASC",
        (str(session_id),),
    )
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["data"] = _decode(item.get("data"))
        out.append(item)
    return out


def _final_rows(final_response: str) -> dict[int, str]:
    """# 解析最终回复中的步骤状态表：| 11 发布 | NEED_HUMAN |。Parse step status table."""
    rows: dict[int, str] = {}
    for line in str(final_response or "").splitlines():
        match = TABLE_ROW_RE.match(line.strip())
        if not match:
            continue
        num = int(match.group(1))
        cell = match.group(2).replace("*", "").strip()
        rows[num] = cell
    return rows


def _classify(text: str) -> str:
    """# 状态分类：ok/human/partial/unknown。Classify a status text."""
    raw = str(text or "").strip()
    upper = raw.upper()
    if "NEED_HUMAN" in upper or "待人工" in raw or "需要人工" in raw or "LOGIN_REQUIRED" in upper:
        return "human"
    if (
        "FAIL" in upper
        or "部分完成" in raw
        or "未完成" in raw
        or "受阻" in raw
        or "PARTIAL" in upper
    ):
        return "partial"
    if "PASS" in upper or "完成" in raw or "成功" in raw or "OK" in upper:
        return "ok"
    return "unknown"


def _message_kind(text: str) -> str:
    """# 子代理最终消息分类（先看首行状态，避免正文提到的“待人工”误判）。Classify final message."""
    raw = str(text or "").strip()
    head = raw.splitlines()[0] if raw else ""
    token = head.split("｜")[0].split("|")[0].strip().upper()
    if token.startswith("NEED_HUMAN") or token.startswith("待人工"):
        return "human"
    if token.startswith("FAIL") or token.startswith("TTS: FAIL") or token.startswith("PARTIAL"):
        return "partial"
    if token.startswith("PASS") or token.startswith("OK"):
        return "ok"
    upper = raw.upper()
    if "NEED_HUMAN" in upper or "待人工" in raw or "需要人工" in raw:
        return "human"
    if "FAIL" in upper or "部分完成" in raw or "受阻" in raw:
        return "partial"
    if "PASS" in upper or "完成" in raw or "成功" in raw:
        return "ok"
    return "unknown"


def _clean_content(text: str) -> str:
    """# 去掉同步追加的尾注，避免重复。Strip sync notes."""
    return NOTE_RE.sub("", str(text or "")).strip()


def _child_note(label: str, name: str) -> str:
    """# 子代理短名（取标签冒号后）。Short child name."""
    raw = str(label or name or "").strip()
    if "：" in raw:
        raw = raw.rsplit("：", 1)[-1]
    if len(raw) > 16:
        raw = raw[:16]
    return raw


def compute(
    todos: list[dict[str, Any]],
    events: list[dict[str, Any]],
    *,
    final: bool = False,
    run_ok: bool = False,
) -> tuple[list[dict[str, Any]], bool]:
    """# 纯计算：基于事件更新根 todo 列表。Pure root-todo reconciliation."""
    items: list[dict[str, Any]] = []
    originals: list[str] = []
    for item in todos or []:
        if not isinstance(item, dict):
            continue
        original = str(item.get("content") or "").strip()
        originals.append(original)
        items.append(
            {
                "content": original,
                "status": str(item.get("status") or "pending"),
            }
        )
    if not items:
        return items, False
    catalogs: dict[str, dict[str, str]] = {}
    messages: dict[str, str] = {}
    ended: set[str] = set()
    running: set[str] = set()
    final_response = ""
    for ev in events:
        kind = str(ev.get("type") or "")
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        if kind == "subagent.catalog":
            aid = str(data.get("agentSessionId") or "")
            if aid:
                catalogs[aid] = {
                    "name": str(data.get("name") or ""),
                    "label": str(data.get("label") or ""),
                }
        elif kind == "subagent.start":
            aid = str(data.get("agentSessionId") or "")
            if aid:
                running.add(aid)
        elif kind == "subagent.message":
            aid = str(data.get("agentSessionId") or "")
            if aid:
                messages[aid] = str(data.get("text") or "")
        elif kind == "subagent.turn.end":
            aid = str(data.get("agentSessionId") or "")
            if aid:
                ended.add(aid)
                running.discard(aid)
        elif kind == "subagent.status":
            aid = str(data.get("agentSessionId") or "")
            st = str(data.get("status") or "")
            if aid:
                if st == "running":
                    running.add(aid)
                elif st in {"idle", "error", "completed", "cancelled"}:
                    ended.add(aid)
                    running.discard(aid)
        elif kind == "run.end":
            final_response = str(data.get("finalResponse") or "")
    table = _final_rows(final_response) if final else {}
    # 建立 children → step 映射
    children_by_step: dict[int, list[str]] = {}
    for aid, info in catalogs.items():
        label = info.get("label") or ""
        name = info.get("name") or ""
        match = CATALOG_STEP_RE.search(label) or CATALOG_STEP_RE.search(name)
        if not match:
            continue
        step = int(match.group(1))
        children_by_step.setdefault(step, []).append(aid)
    changed = False
    for idx, item in enumerate(items):
        content = _clean_content(item["content"])
        step_match = STEP_RE.search(content)
        step = int(step_match.group(1)) if step_match else None
        status = item["status"]
        note = ""
        target: str | None = None
        if step is not None:
            children = children_by_step.get(step, [])
            final_cell = table.get(step) if final else None
            if final_cell:
                kind = _classify(final_cell)
                if kind == "ok":
                    target = "completed"
                elif kind == "human":
                    target = "in_progress"
                    notes = [
                        _child_note(
                            catalogs.get(c, {}).get("label", ""),
                            catalogs.get(c, {}).get("name", ""),
                        )
                        for c in children
                        if _message_kind(messages.get(c, "")) == "human"
                    ]
                    note = (
                        "（待人工"
                        + ("：" + "、".join(n for n in notes if n) if any(notes) else "")
                        + "）"
                    )
                elif kind == "partial":
                    target = "in_progress"
                    note = (
                        "（" + (final_cell or "部分完成") + "）" if final_cell else "（部分完成）"
                    )
            elif children:
                kinds = [_message_kind(messages.get(c, "")) for c in children]
                pending_children = [c for c in children if c in running and c not in ended]
                if any(k == "human" for k in kinds):
                    target = "in_progress"
                    notes = [
                        _child_note(
                            catalogs.get(c, {}).get("label", ""),
                            catalogs.get(c, {}).get("name", ""),
                        )
                        for c, k in zip(children, kinds)
                        if k == "human"
                    ]
                    if notes:
                        note = "（待人工：" + "、".join(n for n in notes if n) + "）"
                elif any(k == "partial" for k in kinds):
                    target = "in_progress"
                elif pending_children or not all(c in ended for c in children):
                    target = "in_progress"
                else:
                    target = "completed"
            elif final and run_ok:
                target = "completed"
        elif final:
            if "收尾" in content and not run_ok:
                target = "in_progress"
                note = "（部分完成）"
            elif run_ok:
                target = "completed"
        if target is None:
            continue
        if not final and status == "completed" and target != "completed":
            target = "completed"  # 实时同步不回退根代理已标完成项
        new_content = (content + note) if note else content
        if new_content != originals[idx] or target != status:
            items[idx]["content"] = new_content
            items[idx]["status"] = target
            changed = True
    return items, changed


def sync(
    ctx: Any,
    session_id: str,
    *,
    final: bool = False,
    run_ok: bool = False,
) -> dict[str, Any]:
    """# 同步并追加 todo.write（仅在变化时）。Sync and append todo.write if changed."""
    try:
        events = _load_events(ctx, session_id)
    except Exception:  # noqa: BLE001 - sync is best effort
        return {"changed": False}
    latest: dict[str, Any] | None = None
    for ev in events:
        if ev.get("type") in {"todo.write", "todo/write"}:
            data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
            raw = data.get("todos")
            if isinstance(raw, list):
                latest = {"todos": raw, "source": str(data.get("source") or "")}
    if latest is None:
        return {"changed": False}
    items, changed = compute(latest["todos"], events, final=final, run_ok=run_ok)
    if not changed:
        return {"changed": False, "count": len(items)}
    try:
        _store(ctx).append_event(
            ctx,
            session_id,
            "todo.write",
            {"todos": items, "source": "automation-sync", "at": int(time.time() * 1000)},
        )
    except Exception:  # noqa: BLE001 - best effort
        return {"changed": False, "error": "append failed"}
    return {
        "changed": True,
        "count": len(items),
        "done": sum(1 for i in items if i["status"] == "completed"),
    }


def repair_recent(ctx: Any, *, limit: int = 12, days: int = 7) -> dict[str, Any]:
    """# 启动修复：最近已结束自动化中仍停在 pending/in_progress 的根清单。Startup repair."""
    repaired: list[str] = []
    try:
        since = time.time() - max(1, int(days)) * 86400
        runs = _store(ctx).query(
            ctx,
            "SELECT session_id, status, ended_at, started_at FROM automation_runs "
            "WHERE session_id != '' AND status IN ('ok','failed') AND ended_at >= ? "
            "ORDER BY ended_at DESC LIMIT ?",
            (since, max(1, int(limit))),
        )
    except Exception:  # noqa: BLE001 - best effort
        return {"repaired": []}
    seen: set[str] = set()
    for run in runs:
        sid = str(run.get("session_id") or "")
        if not sid or sid in seen:
            continue
        seen.add(sid)
        try:
            row = _store(ctx).query_one(ctx, "SELECT status FROM sessions WHERE id = ?", (sid,))
            if row is None or str(row.get("status") or "") == "running":
                continue
            events = _load_events(ctx, sid)
            latest_todo: list[dict[str, Any]] | None = None
            for ev in events:
                if ev.get("type") in {"todo.write", "todo/write"}:
                    data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
                    if isinstance(data.get("todos"), list):
                        latest_todo = data["todos"]
            if not latest_todo:
                continue
            if all(
                str(i.get("status") or "") == "completed"
                for i in latest_todo
                if isinstance(i, dict)
            ):
                continue
            res = sync(ctx, sid, final=True, run_ok=str(run.get("status") or "") == "ok")
            if res.get("changed"):
                repaired.append(sid)
        except Exception:  # noqa: BLE001 - best effort per session
            continue
    return {"repaired": repaired}
