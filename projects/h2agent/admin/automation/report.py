"""
# h2agent 自动化运行报告 / h2agent automation run reports

集中实现运行报告的目录/文件写入、会话事件读取以及 markdown 与 JSON 报告汇总，由 CronScheduler 通过
ReportMixin 调用。
Run report directory/file writes, session-event reads and markdown/JSON report aggregation,
invoked by CronScheduler through ReportMixin.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .common import (
    _atomic_write,
    _cap,
    _fmt_duration,
    _fmt_epoch,
    _fmt_seconds,
    _h2,
    _int,
    _one_line,
    _safe_id,
    _store,
)
from .constants import (
    DEFAULT_EXTEND_SECONDS,
    DEFAULT_MAX_EXTEND_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_TIMEZONE,
    MAX_EVENTS_READ,
)


class ReportMixin:
    """# 运行报告构建与写盘 / Run report building and persistence."""

    # ---------- report building ----------
    def _run_dir(self, ctx: Any, task_id: str, run_id: str) -> Path:
        """# 运行报告目录。Run report directory."""
        return _h2(ctx) / "automations" / "runs" / _safe_id(task_id) / _safe_id(run_id)

    def _write_report_files(
        self,
        ctx: Any,
        task_id: str,
        run_id: str,
        md: str,
        payload: dict[str, Any],
    ) -> str:
        """# 写 report.md 与 report.json，返回 DB 用相对路径。Write report files and return its path."""
        folder = self._run_dir(ctx, task_id, run_id)
        folder.mkdir(parents=True, exist_ok=True)
        _atomic_write(folder / "report.md", md)
        _atomic_write(
            folder / "report.json",
            json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
        )
        return f"automations/runs/{_safe_id(task_id)}/{_safe_id(run_id)}/report.md"

    def _fetch_events(
        self, ctx: Any, session_id: str, start_seq: Any, started_at: float
    ) -> list[dict[str, Any]]:
        """# 读取本次运行相关会话事件（按起始序号或起始时间过滤）。Read run-scoped events."""
        after = int(start_seq) if start_seq is not None else 0
        out: list[dict[str, Any]] = []
        for _ in range(8):
            page = _store(ctx).events_since(ctx, session_id, after, 500)
            if not page:
                break
            for event in page:
                if start_seq is None and float(event.get("time") or 0.0) < started_at - 1.0:
                    continue
                out.append(event)
            if len(page) < 500 or len(out) >= MAX_EVENTS_READ:
                break
            after = int(page[-1]["seq"])
        return out[-MAX_EVENTS_READ:]

    def _build_report(
        self,
        ctx: Any,
        task_row: dict[str, Any] | None,
        run_ctx: dict[str, Any],
        status: str,
        error: str,
        result: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        """# 汇总会话事件/拒绝动作/结果，生成 markdown + JSON 报告。Build run report content."""
        row = task_row or {}
        task = {
            "id": str(row.get("id") or run_ctx.get("task_id") or ""),
            "name": str(row.get("name") or "（任务已删除）"),
            "owner": str(row.get("owner") or ""),
            "cron": str(row.get("cron") or ""),
            "timezone": str(row.get("timezone") or DEFAULT_TIMEZONE),
            "workspace_path": str(row.get("workspace_path") or ""),
            "preset": str(row.get("preset") or ""),
            "permission": str(row.get("permission") or run_ctx.get("permission") or ""),
            "team": bool(row.get("team")),
            "session_mode": str(row.get("session_mode") or "new"),
            "model": str(row.get("model") or ""),
            "reasoning": str(row.get("reasoning") or ""),
        }
        started = float(run_ctx.get("started_at") or 0.0)
        ended = float(run_ctx.get("ended_at") or self.clock())
        session_id = str(run_ctx.get("session_id") or "")
        events: list[dict[str, Any]] = []
        if session_id and run_ctx.get("fetch_events", True):
            try:
                events = self._fetch_events(ctx, session_id, run_ctx.get("start_seq"), started)
            except Exception:  # noqa: BLE001 - report must still be produced
                events = []
        denied: list[dict[str, Any]] = []
        allowed_approvals: list[dict[str, Any]] = []
        questions: list[dict[str, Any]] = []
        errors: list[str] = []
        tools: list[str] = []
        assistant_texts: list[str] = []
        tokens = {"input": 0, "output": 0, "total": 0}
        finish_reason = str(result.get("finish_reason") or "")
        for event in events:
            etype = str(event.get("type") or "")
            data = event.get("data") if isinstance(event.get("data"), dict) else {}
            if etype == "assistant.message":
                text = str(data.get("text") or "").strip()
                if text:
                    assistant_texts.append(text)
                usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
                input_tokens = _int(usage.get("inputTokens"))
                output_tokens = _int(usage.get("outputTokens"))
                raw_total = usage.get("totalTokens")
                total_tokens = (
                    _int(raw_total) if raw_total is not None else (input_tokens + output_tokens)
                )
                tokens["input"] += input_tokens
                tokens["output"] += output_tokens
                tokens["total"] += total_tokens
            elif etype == "tool.call":
                tools.append(str(data.get("name") or ""))
            elif etype == "approval.auto":
                if data.get("auto") and data.get("core") is False:
                    allowed_approvals.append(
                        {
                            "id": str(data.get("id") or ""),
                            "toolName": str(data.get("toolName") or ""),
                            "callId": str(data.get("callId") or ""),
                            "reason": _cap(data.get("reason") or "", 500),
                            "permission": str(data.get("permission") or ""),
                            "unattended": bool(data.get("unattended")),
                            "time": float(event.get("time") or 0.0),
                            "source": "bridge",
                        }
                    )
            elif etype == "approval.auto_rejected":
                denied.append(
                    {
                        "id": str(data.get("id") or ""),
                        "toolName": str(data.get("toolName") or ""),
                        "callId": str(data.get("callId") or ""),
                        "reason": _cap(data.get("reason") or "", 500),
                        "core": bool(data.get("core")),
                        "time": float(event.get("time") or 0.0),
                        "source": "bridge",
                    }
                )
            elif etype == "question.auto_cancelled":
                questions.append(
                    {
                        "time": float(event.get("time") or 0.0),
                        "count": len(data.get("questions") or [])
                        if isinstance(data.get("questions"), list)
                        else 0,
                        "outcome": str(data.get("outcome") or "cancelled"),
                    }
                )
            elif etype == "run.error":
                errors.append(str(data.get("message") or ""))
            elif etype == "run.end" and not finish_reason:
                finish_reason = str(data.get("finishReason") or "")
            elif etype == "turn.end" and not finish_reason:
                finish_reason = str(data.get("reason") or "")
        extra_denied = result.get("denied") if isinstance(result.get("denied"), list) else []
        for item in extra_denied:
            if isinstance(item, dict):
                denied.append(
                    {
                        "id": str(item.get("id") or ""),
                        "toolName": str(item.get("toolName") or item.get("tool") or ""),
                        "callId": str(item.get("callId") or ""),
                        "reason": _cap(item.get("reason") or "", 500),
                        "core": bool(item.get("core")),
                        "time": float(item.get("time") or 0.0),
                        "source": "runner",
                    }
                )
        notes: list[str] = []
        for item in [*(run_ctx.get("notes") or []), *(result.get("notes") or [])]:
            text = _one_line(item, 300)
            if text and text not in notes:
                notes.append(text)
        summary = str(result.get("summary") or "").strip()
        if summary:
            summary = _cap(summary, 4000)
        elif assistant_texts:
            summary = _cap(assistant_texts[-1], 4000)
        tz_name = task["timezone"]
        extensions: list[dict[str, Any]] = []
        seen_ext: set[str] = set()
        for item in run_ctx.get("extensions") or []:
            if not isinstance(item, dict):
                continue
            ext_id = str(item.get("id") or "")
            if ext_id and ext_id in seen_ext:
                continue
            if ext_id:
                seen_ext.add(ext_id)
            extensions.append(
                {
                    "id": ext_id,
                    "at": float(item.get("at") or 0.0),
                    "kind": str(item.get("kind") or "auto"),
                    "status": str(item.get("status") or "granted"),
                    "requested_seconds": float(item.get("requested_seconds") or 0.0),
                    "granted_seconds": float(item.get("granted_seconds") or 0.0),
                    "extended_seconds": float(item.get("extended_seconds") or 0.0),
                    "max_extend_seconds": float(item.get("max_extend_seconds") or 0.0),
                    "remaining_seconds": float(item.get("remaining_seconds") or 0.0),
                    "reason": str(item.get("reason") or ""),
                    "capped": bool(item.get("capped")),
                    "deadline_at": float(item.get("deadline_at") or 0.0),
                    "active_work": (
                        item.get("active_work") if isinstance(item.get("active_work"), dict) else {}
                    ),
                    "source": str(item.get("source") or ""),
                }
            )
        base_timeout = float(
            run_ctx.get("timeout_seconds")
            or getattr(self, "timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
        )
        extend_increment = run_ctx.get("extend_seconds")
        if extend_increment is None:
            extend_increment = getattr(self, "extend_seconds", DEFAULT_EXTEND_SECONDS)
        max_extend = run_ctx.get("max_extend_seconds")
        if max_extend is None:
            max_extend = getattr(self, "max_extend_seconds", DEFAULT_MAX_EXTEND_SECONDS)
        extend_increment = float(extend_increment)
        max_extend = float(max_extend)
        extended_seconds = max(0.0, float(run_ctx.get("extended_seconds") or 0.0))
        timeout_work = (
            run_ctx.get("timeout_work") if isinstance(run_ctx.get("timeout_work"), dict) else {}
        )
        timeout_message = str(run_ctx.get("timeout_message") or "")
        timed_out = bool(run_ctx.get("timed_out")) or status == "timeout"
        if not timeout_message and status == "timeout":
            timeout_message = error
        timeout_reason = str(run_ctx.get("timeout_reason") or "")
        show_timeout = bool(extensions or timed_out or extended_seconds > 0 or timeout_message)
        lines = [
            "# 自动化运行报告",
            "",
            "## 概要",
            f"- 任务：{task['name']}（{task['id']}）",
            f"- 所有者：{task['owner'] or '—'}；触发方式：{run_ctx.get('trigger') or 'schedule'}；"
            f"状态：{status}",
            f"- 开始：{_fmt_epoch(started, tz_name)}；结束：{_fmt_epoch(ended, tz_name)}；"
            f"耗时：{_fmt_duration(ended - started)}",
            f"- 会话：{session_id or '（未创建）'}；工作区：{task['workspace_path'] or '—'}",
            f"- 运行参数：模式 {task['preset'] or '—'}；安全级别 {task['permission'] or '—'}；"
            f"团队 {'是' if task['team'] else '否'}；模型 {task['model'] or '继承默认'}；"
            f"推理 {task['reasoning'] or '继承默认'}",
            f"- 结果：{summary or '（无最终回复）'}",
            f"- 结束原因：{finish_reason or '—'}；工具调用 {len(tools)}；tokens {tokens['total']}",
        ]
        if error:
            lines += ["", "## 错误", error]
        lines += ["", f"## 被自动拒绝的审批（{len(denied)}）"]
        if denied:
            for item in denied:
                stamp = item.get("time")
                when = _fmt_epoch(float(stamp or 0.0), tz_name) if stamp else "—"
                core_flag = "核心" if item.get("core") else "非核心"
                lines.append(
                    f"- [{when}] 工具 {item.get('toolName') or '?'}"
                    f"（callId {item.get('callId') or '—'}，{core_flag}）："
                    f"{_one_line(item.get('reason') or '', 300)}"
                )
        else:
            lines.append("- 无")
        lines += ["", f"## 自动同意的非核心审批（{len(allowed_approvals)}）"]
        if allowed_approvals:
            for item in allowed_approvals:
                stamp = item.get("time")
                when = _fmt_epoch(float(stamp or 0.0), tz_name) if stamp else "—"
                lines.append(
                    f"- [{when}] 工具 {item.get('toolName') or '?'}"
                    f"（callId {item.get('callId') or '—'}，权限 {item.get('permission') or '—'}）："
                    f"{_one_line(item.get('reason') or '', 300)}"
                )
        else:
            lines.append("- 无")
        lines += ["", f"## 被取消的用户提问（{len(questions)}）"]
        if questions:
            for item in questions:
                stamp = item.get("time")
                when = _fmt_epoch(float(stamp or 0.0), tz_name) if stamp else "—"
                lines.append(
                    f"- [{when}] {item.get('count', 0)} 个提问，结果：{item.get('outcome')}"
                )
        else:
            lines.append("- 无")
        if errors:
            lines += ["", "## 运行错误", *[f"- {_one_line(item, 500)}" for item in errors[:10]]]
        if show_timeout:
            lines += ["", "## 超时与加时"]
            lines.append(
                f"- 基础超时：{_fmt_seconds(base_timeout)} 秒；累计加时：{_fmt_seconds(extended_seconds)} 秒"
                f"（总上限 {_fmt_seconds(max_extend)} 秒；自动加时每次 +{_fmt_seconds(extend_increment)} 秒）"
            )
            if extensions:
                for item in extensions:
                    when = (
                        _fmt_epoch(float(item.get("at") or 0.0), tz_name) if item.get("at") else "—"
                    )
                    if item.get("status") == "granted":
                        kind_label = "自动加时" if item.get("kind") == "auto" else "agent 申请加时"
                        req_text = _fmt_seconds(float(item.get("requested_seconds") or 0.0))
                        grant_text = _fmt_seconds(float(item.get("granted_seconds") or 0.0))
                        cap_note = "；按剩余额度批准" if item.get("capped") else ""
                        lines.append(
                            f"- [{when}] {kind_label}：+{grant_text} 秒（申请 {req_text} 秒{cap_note}；"
                            f"累计 {_fmt_seconds(float(item.get('extended_seconds') or 0.0))}/"
                            f"{_fmt_seconds(float(item.get('max_extend_seconds') or max_extend))}"
                            " 秒）；"
                            f"原因：{_one_line(item.get('reason') or '', 300)}"
                        )
                    else:
                        req_text = _fmt_seconds(float(item.get("requested_seconds") or 0.0))
                        lines.append(
                            f"- [{when}] agent 加时申请被拒绝（申请 {req_text} 秒）："
                            f"{_one_line(item.get('reason') or '', 300)}"
                        )
            else:
                lines.append("- 无加时记录")
            if timed_out or timeout_message:
                lines.append(f"- 最终取消：{_one_line(timeout_message or error, 500)}")
        if notes:
            lines += ["", "## 备注", *[f"- {item}" for item in notes]]
        if task["permission"] == "danger-full-access":
            unattended_md = (
                "本次为无人值守运行，安全级别为完全权限：非核心审批已自动同意并记录；"
                "h2code 等核心审批仍自动拒绝并记录；不提供核心写入预授权。"
            )
            unattended_limit = (
                "无人值守（完全权限）：非核心审批自动同意并记录，核心/受保护路径审批自动拒绝；"
                "不提供核心写入预授权"
            )
        else:
            unattended_md = (
                "本次为无人值守运行：需要人工审批的动作均被自动拒绝并记录；不提供核心写入预授权。"
            )
            unattended_limit = "无人值守：审批自动拒绝并记录，不提供核心写入预授权"
        lines += [
            "",
            "## 限制与说明",
            "- " + unattended_md,
            "- 错过的排程槽位不补跑；进程停止期间不触发；调度器停止/重启会中断正在运行的任务。",
            f"- 运行超时：到点仍有活跃工作（bridge/工具/后台任务/子代理）时自动加时（每次 +{_fmt_seconds(extend_increment)} 秒、"
            f"总上限 {_fmt_seconds(max_extend)} 秒）；agent 可按提示写入加时申请；达到总上限或到点无活跃工作时取消并在本报告说明原因。",
            "- 报告由调度器自动生成，位于 .h2/automations/runs/<task-id>/<run-id>/。",
            "",
        ]
        md = "\n".join(lines)
        payload: dict[str, Any] = {
            "version": 1,
            "generated_at": float(self.clock()),
            "task": task,
            "run": {
                "id": str(run_ctx.get("run_id") or ""),
                "task_id": task["id"],
                "trigger": str(run_ctx.get("trigger") or "schedule"),
                "status": status,
                "started_at": started,
                "ended_at": ended,
                "duration_seconds": round(max(0.0, ended - started), 3),
                "error": error,
                "session_id": session_id,
                "unattended": True,
            },
            "result": {
                "summary": summary,
                "finish_reason": finish_reason,
                "assistant_messages": len(assistant_texts),
                "tool_calls": len(tools),
                "tools": tools[:50],
                "tokens": tokens,
            },
            "denied_approvals": denied,
            "auto_allowed_approvals": allowed_approvals,
            "cancelled_questions": questions,
            "errors": errors[:10],
            "notes": notes,
            "extensions": extensions,
            "timeout": {
                "base_seconds": base_timeout,
                "extend_seconds": extend_increment,
                "extended_seconds": extended_seconds,
                "max_extend_seconds": max_extend,
                "timed_out": timed_out,
                "reason": timeout_reason,
                "message": timeout_message,
                "active_work": timeout_work,
            },
            "limits": [
                unattended_limit,
                "错过槽位不补跑；进程停止期间不触发",
                "调度器停止/重启时正在运行的任务标记 interrupted",
                (
                    f"到点仍有活跃工作时自动加时（每次 +{_fmt_seconds(extend_increment)} 秒、"
                    f"总上限 {_fmt_seconds(max_extend)} 秒），达到上限或到点无活跃工作时取消并说明原因"
                ),
            ],
        }
        return md, payload
