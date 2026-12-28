"""
# h2agent 自动化默认无人值守 runner / h2agent automation default unattended runner

实现默认 runner：校验任务工作区、构造任务提示、选择/新建任务会话、通过 SessionService + Bridge 以
无人值守方式运行并等待结果；到点仍有活跃工作时自动加时，并消费 agent 写入的加时申请文件；由
CronScheduler 通过 RunnerMixin 调用。
Default runner: validate the task workspace, compose the task prompt, choose/create the task
session, and run it unattended through SessionService + Bridge; auto-extends the deadline when
active work remains and consumes agent extension request files; invoked by CronScheduler via
RunnerMixin.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import math
import time
import uuid
from pathlib import Path
from typing import Any

from . import todo_sync
from .common import (
    _cap,
    _extension_request_path,
    _fmt_seconds,
    _h2,
    _home,
    _one_line,
    _owner_role,
    _safe_id,
    _sessions,
    _store,
    _timeout_error_text,
    _workspaces,
)
from .constants import (
    MAX_EVENTS_READ,
    MAX_EXTEND_REQUEST_SECONDS,
    MIN_EXTEND_REQUEST_SECONDS,
)


class RunnerMixin:
    """# 默认 SessionService + Bridge 无人值守 runner / Default unattended runner."""

    # ---------- default unattended runner (SessionService + Bridge) ----------
    def _resolve_task_workspace(
        self, ctx: Any, owner: str, role: str, task: dict[str, Any]
    ) -> dict[str, Any]:
        """# 运行前校验任务工作区仍属于 owner 可选范围且目录存在。Validate the task workspace."""
        rows = _workspaces(ctx).list(ctx, owner, role)
        ws_id = str(task.get("workspace_id") or "")
        ws_path = str(task.get("workspace_path") or "")
        chosen: dict[str, Any] | None = None
        for row in rows:
            if ws_id and row["id"] == ws_id:
                chosen = row
                break
        if chosen is None and ws_path:
            for row in rows:
                if row["path"] == ws_path:
                    chosen = row
                    break
        if chosen is None:
            raise RuntimeError(
                "任务工作区已不可用（可能已被移除或权限变化）：" + (ws_path or ws_id or "未设置")
            )
        if not chosen.get("writable"):
            raise RuntimeError("任务工作区对 owner 当前角色不可写：" + chosen["path"])
        if not Path(chosen["path"]).is_dir():
            raise RuntimeError("任务工作区目录不存在：" + chosen["path"])
        return chosen

    def _compose_prompt(
        self,
        ctx: Any,
        task: dict[str, Any],
        ws: dict[str, Any],
        run_ctx: dict[str, Any],
        permission: str = "",
    ) -> str:
        """# 构造任务输入（prompt + 工作区约束 + 报告位置 + 无人值守审批说明）。Compose task input."""
        report_dir = (
            _h2(ctx)
            / "automations"
            / "runs"
            / _safe_id(str(task.get("id") or ""))
            / _safe_id(str(run_ctx.get("run_id") or ""))
        )
        full_access = str(permission or task.get("permission") or "") == "danger-full-access"
        if full_access:
            scope_line = (
                f"工作区：{ws['path']}（任务范围请以该工作区为主；完全权限下非核心/越界操作会自动同意，"
                "h2code 等核心/受保护路径操作仍会被自动拒绝）"
            )
            constraints = [
                "运行约束（无人值守，安全级别：完全权限）：本次运行由 h2agent 自动化调度器触发，没有人工在旁审批。",
                "非核心动作（包含越界写入、调用浏览器等）如触发守卫审批会被自动同意并记录事件/审计；h2code 等",
                "核心/受保护文件写入与需要核心审批的动作仍会被自动拒绝并记录到运行报告；请不要尝试绕过审批、",
                "不要修改核心/受保护文件，也不要请求用户输入。若任务无法完成，请说明受阻原因；完成后请给出",
                "简要结果摘要。",
            ]
        else:
            scope_line = f"工作区：{ws['path']}（请仅在该工作区内操作；工作区外写入、核心路径与危险命令会被守卫或审批拦截）"
            constraints = [
                "运行约束（无人值守）：本次运行由 h2agent 自动化调度器触发，没有人工在旁审批。任何需要人工审批的动作",
                "（核心路径写入、越界访问、危险命令、插件/应用授权等）都会被自动拒绝并记录到运行报告；请不要尝试绕过",
                "审批、不要修改核心/受保护文件，也不要请求用户输入。若任务无法完成，请说明受阻原因；完成后请给出简要",
                "结果摘要。",
            ]
        base_timeout, extend_seconds, max_extend = self._timeout_conf(run_ctx)
        extension_path = _extension_request_path(ctx, str(run_ctx.get("run_id") or ""))
        timeout_guidance = [
            "",
            "运行时超时与加时：",
            f"- 本次运行基础超时 {_fmt_seconds(base_timeout)} 秒；到点时若仍在执行（bridge 运行中，"
            f"或仍有运行中的工具、后台任务、子代理），调度器会自动加时（每次 +{_fmt_seconds(extend_seconds)} 秒，"
            f"总加时上限 {_fmt_seconds(max_extend)} 秒），并写入 automation.time_extended 事件与报告。",
            "- 预计会超过基础超时的长任务（如视频渲染、转码、批量生成），请提前申请加时："
            "向以下绝对路径写入 JSON 文件（60–3600 秒，与自动加时共用总加时上限）：",
            f"  {extension_path}",
            '  示例：{"seconds": 600, "reason": "渲染视频预计需要较长时间"}',
            "- 调度器每轮检查并消费该申请文件；若申请后仍到达总加时上限，运行会被取消，"
            "报告会写明已加时与取消原因。",
            "- 工具超时处理：长命令请使用 timeoutMs 或 run_in_background=true，并用 job_output / job_list "
            "查看进度与结果；单次工具调用超时或返回未完成不等于任务失败，请先检查产物文件、进程与后台 job "
            "后再继续推进；不得因一次工具超时直接结束任务。",
        ]
        todo_guidance = [
            "",
            "任务清单（todo）维护（重要）：",
            "- 根任务清单是自动化进度的实时展示；子代理各自维护的 todo 不会自动合并到根清单。",
            "- 每完成/开始一个步骤或子代理，立即调用 todo_write 更新根清单（整表覆盖）：已完成=completed，"
            "进行中/待人工/部分完成=in_progress，未开始/受阻=pending。",
            "- 最终回复前必须再更新一次；不要只写初始清单。运行结束时 h2agent 会按子代理结果与最终回复"
            "兜底同步，但请以你的实时更新为准。",
        ]
        lines = [
            f"[自动化任务] {task.get('name') or task.get('id')}",
            f"任务 ID：{task.get('id')}；运行 ID：{run_ctx.get('run_id')}；"
            f"触发方式：{run_ctx.get('trigger')}",
            scope_line,
            f"运行报告由调度器自动写入：{report_dir}（无需手动创建或修改）",
            "",
            "任务说明：",
            str(task.get("prompt") or "").strip(),
            "",
            "---",
            *constraints,
            *timeout_guidance,
            *todo_guidance,
        ]
        return "\n".join(lines)

    def _create_task_session(
        self,
        ctx: Any,
        owner: str,
        role: str,
        home: Any,
        sessions_svc: Any,
        ws: dict[str, Any],
        preset: str,
        permission: str,
        team: int,
        model: str,
        reasoning: str,
        task: dict[str, Any],
    ) -> str:
        """# 新建任务会话（覆盖项只作用于该会话，不改 owner 默认设置）。Create a task session."""
        settings_before = dict(home.user_settings(ctx, owner))
        llm_before: dict[str, Any] = {"model": "", "reasoning": ""}
        try:
            llm = ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)
            llm_before = llm.load(ctx, owner)
        except Exception:  # noqa: BLE001 - llm defaults are best-effort
            pass
        override_llm = model != str(llm_before.get("model") or model) or reasoning != str(
            llm_before.get("reasoning") or reasoning
        )
        title = "自动化：" + str(task.get("name") or task.get("id") or "任务")
        payload: dict[str, Any] = {
            "workspace_id": ws["id"],
            "preset": preset,
            "permission": permission,
            "team": bool(team),
            "title": title[:80],
            # 自动化任务使用独立会话配置：绝不改写 owner 的默认模式/权限/团队/工作区。
            "remember_defaults": False,
        }
        try:
            created = sessions_svc.create(ctx, owner, role, payload)
        finally:
            try:
                home.save_user_settings(
                    ctx,
                    owner,
                    {
                        "default_preset": settings_before.get("default_preset", "standard"),
                        "default_permission": settings_before.get(
                            "default_permission", "workspace-write"
                        ),
                    },
                )
            except Exception:  # noqa: BLE001 - restore best-effort
                pass
        session_id = str(created["session"]["id"])
        # Apply task model/reasoning to this session only (remember=False keeps owner defaults).
        if override_llm:
            sessions_svc.update(
                ctx,
                owner,
                role,
                {
                    "id": session_id,
                    "model": model,
                    "reasoning": reasoning,
                    "remember": False,
                },
            )
        return session_id

    def _ensure_session(
        self,
        ctx: Any,
        owner: str,
        role: str,
        task: dict[str, Any],
        sessions_svc: Any,
        home: Any,
        ws: dict[str, Any],
        preset: str,
        permission: str,
        team: int,
        model: str,
        reasoning: str,
    ) -> tuple[str, str]:
        """# 选择/复用任务会话；删除/归档/配置变化时回退新建并返回备注。Choose a task session."""
        mode = str(task.get("session_mode") or "new")
        note = ""
        existing_row: dict[str, Any] | None = None
        if mode == "reuse":
            sid = str(task.get("session_id") or "")
            if sid:
                row = _store(ctx).query_one(ctx, "SELECT * FROM sessions WHERE id = ?", (sid,))
                if row is None or row["owner"] != owner:
                    note = "原任务专属会话已删除或不可用，已新建任务专属会话"
                elif bool(row["archived"]):
                    note = "原任务专属会话已归档，已新建任务专属会话"
                elif str(row["workspace_path"]) != str(ws["path"]):
                    note = "任务工作区已变化，已新建任务专属会话"
                elif str(row["preset"]) != preset:
                    note = "任务模式已变化，已新建任务专属会话"
                else:
                    existing_row = row
            else:
                note = "任务尚未建立专属会话，已新建"
        if existing_row is not None:
            session_id = str(existing_row["id"])
            sessions_svc.update(
                ctx,
                owner,
                role,
                {
                    "id": session_id,
                    "permission": permission,
                    "team": bool(team),
                    "model": model,
                    "reasoning": reasoning,
                    "remember": False,
                },
            )
        else:
            session_id = self._create_task_session(
                ctx,
                owner,
                role,
                home,
                sessions_svc,
                ws,
                preset,
                permission,
                team,
                model,
                reasoning,
                task,
            )
        if mode == "reuse":
            _store(ctx).execute(
                ctx,
                "UPDATE automations SET session_id = ?, updated_at = ? WHERE id = ?",
                (session_id, self.clock(), task["id"]),
            )
        return session_id, note

    # ---------- timeout extension / active work ----------
    def _timeout_conf(self, run_ctx: dict[str, Any]) -> tuple[float, float, float]:
        """# 解析本次运行的基础超时、自动加时增量与总加时上限。Resolve per-run timeout config."""
        base_raw = run_ctx.get("timeout_seconds")
        base = self.timeout_seconds if base_raw is None else float(base_raw)
        extend_raw = run_ctx.get("extend_seconds")
        extend = self.extend_seconds if extend_raw is None else float(extend_raw)
        cap_raw = run_ctx.get("max_extend_seconds")
        cap = self.max_extend_seconds if cap_raw is None else float(cap_raw)
        return max(0.0, base), max(0.0, extend), max(0.0, cap)

    def _ensure_timeout_state(self, run_ctx: dict[str, Any]) -> None:
        """# 补齐 runner/scheduler 共用的超时状态字段（兼容旧 run_ctx 与恢复接管）。"""
        base, extend, cap = self._timeout_conf(run_ctx)
        now = time.monotonic()
        if run_ctx.get("timeout_seconds") is None:
            run_ctx["timeout_seconds"] = base
        if run_ctx.get("extend_seconds") is None:
            run_ctx["extend_seconds"] = extend
        if run_ctx.get("max_extend_seconds") is None:
            run_ctx["max_extend_seconds"] = cap
        if run_ctx.get("extended_seconds") is None:
            run_ctx["extended_seconds"] = 0.0
        if not isinstance(run_ctx.get("extensions"), list):
            run_ctx["extensions"] = []
        if run_ctx.get("timeout_message") is None:
            run_ctx["timeout_message"] = ""
        if run_ctx.get("timeout_reason") is None:
            run_ctx["timeout_reason"] = ""
        if not isinstance(run_ctx.get("timeout_work"), dict):
            run_ctx["timeout_work"] = {}
        if run_ctx.get("started_monotonic") is None:
            run_ctx["started_monotonic"] = now
        if not run_ctx.get("deadline_monotonic"):
            run_ctx["deadline_monotonic"] = float(run_ctx["started_monotonic"]) + float(
                run_ctx["timeout_seconds"]
            )

    def _scan_run_events(self, ctx: Any, run_ctx: dict[str, Any]) -> list[dict[str, Any]]:
        """# 读取本次运行相关会话事件（从 start_seq 起；缺失时取最近事件并按开始时间过滤）。"""
        session_id = str(run_ctx.get("session_id") or "")
        if not session_id or ctx is None:
            return []
        store = _store(ctx)
        start_seq = run_ctx.get("start_seq")
        if start_seq is None:
            events = store.events_tail(ctx, session_id, limit=min(MAX_EVENTS_READ, 2000))
            started_at = float(run_ctx.get("started_at") or 0.0)
            if started_at > 0:
                events = [e for e in events if float(e.get("time") or 0.0) >= started_at - 1.0]
            return events
        after = max(0, int(start_seq))
        out: list[dict[str, Any]] = []
        for _ in range(50):
            page = store.events_since(ctx, session_id, after, 500)
            if not page:
                break
            out.extend(page)
            if len(page) < 500:
                break
            after = int(page[-1].get("seq") or 0)
            if after <= 0:
                break
        return out[-MAX_EVENTS_READ * 5 :]

    def _count_pending_work(self, events: list[dict[str, Any]]) -> tuple[int, int, int]:
        """# 统计未结束的工具调用/后台任务/子代理数量。Count unfinished tools/jobs/subagents."""
        tool_ids: set[str] = set()
        tool_anon = 0
        sub_tool_ids: set[str] = set()
        sub_tool_anon = 0
        ptc_ids: set[str] = set()
        ptc_anon = 0
        job_ids: set[str] = set()
        job_anon = 0
        agents: set[str] = set()
        for event in events:
            etype = str(event.get("type") or "")
            data = event.get("data") if isinstance(event.get("data"), dict) else {}
            if etype == "tool.call":
                call_id = str(data.get("callId") or "")
                if call_id:
                    tool_ids.add(call_id)
                else:
                    tool_anon += 1
            elif etype == "tool.result":
                call_id = str(data.get("callId") or "")
                if call_id and call_id in tool_ids:
                    tool_ids.discard(call_id)
                elif tool_anon > 0:
                    tool_anon -= 1
            elif etype == "subagent.tool.call":
                call_id = str(data.get("callId") or "")
                if call_id:
                    sub_tool_ids.add(call_id)
                else:
                    sub_tool_anon += 1
            elif etype == "subagent.tool.result":
                call_id = str(data.get("callId") or "")
                if call_id and call_id in sub_tool_ids:
                    sub_tool_ids.discard(call_id)
                elif sub_tool_anon > 0:
                    sub_tool_anon -= 1
            elif etype == "tool.ptc.start":
                call_id = str(data.get("subCallId") or data.get("callId") or "")
                if call_id:
                    ptc_ids.add(call_id)
                else:
                    ptc_anon += 1
            elif etype == "tool.ptc.result":
                call_id = str(data.get("subCallId") or data.get("callId") or "")
                if call_id and call_id in ptc_ids:
                    ptc_ids.discard(call_id)
                elif ptc_anon > 0:
                    ptc_anon -= 1
            elif etype == "subagent.start":
                agent_id = str(data.get("agentSessionId") or "")
                if agent_id:
                    agents.add(agent_id)
            elif etype == "subagent.status":
                agent_id = str(data.get("agentSessionId") or "")
                status = str(data.get("status") or "").strip().lower()
                if not agent_id:
                    continue
                if status in {"running", "busy", "starting"}:
                    agents.add(agent_id)
                elif status in {
                    "idle",
                    "done",
                    "completed",
                    "error",
                    "failed",
                    "stopped",
                    "cancelled",
                }:
                    agents.discard(agent_id)
            elif etype == "subagent.turn.end":
                agent_id = str(data.get("agentSessionId") or "")
                if agent_id:
                    agents.discard(agent_id)
            elif etype in {"job.registered", "job/registered"}:
                job_id = str(data.get("jobId") or data.get("id") or "")
                if job_id:
                    job_ids.add(job_id)
                else:
                    job_anon += 1
            elif etype in {"job.settled", "job/settled"}:
                job_id = str(data.get("jobId") or data.get("id") or "")
                if job_id and job_id in job_ids:
                    job_ids.discard(job_id)
                elif job_anon > 0:
                    job_anon -= 1
        tools = (
            len(tool_ids) + tool_anon + len(ptc_ids) + ptc_anon + len(sub_tool_ids) + sub_tool_anon
        )
        return tools, len(job_ids) + job_anon, len(agents)

    def _detect_active_work(self, ctx: Any, run_ctx: dict[str, Any]) -> dict[str, Any]:
        """# 判断运行是否仍有活跃工作：bridge 运行中，或存在未结束的工具/后台 job/子代理。"""
        result: dict[str, Any] = {
            "active": False,
            "bridge_running": False,
            "tools": 0,
            "jobs": 0,
            "subagents": 0,
            "details": [],
        }
        session_id = str(run_ctx.get("session_id") or "")
        bridge_running = False
        if session_id and ctx is not None:
            try:
                bridge = ctx.module.load(
                    "h2agent/admin/bridge", class_name="Bridge", singleton=True
                )
            except Exception:  # noqa: BLE001 - bridge optional in isolated tests
                bridge = None
            if bridge is not None and callable(getattr(bridge, "is_running", None)):
                try:
                    bridge_running = bool(bridge.is_running(session_id))
                except Exception:  # noqa: BLE001 - bridge probe best-effort
                    bridge_running = False
        result["bridge_running"] = bridge_running
        details: list[str] = []
        if bridge_running:
            details.append("bridge 运行中")
        tools = jobs = subagents = 0
        if session_id and ctx is not None:
            try:
                events = self._scan_run_events(ctx, run_ctx)
                tools, jobs, subagents = self._count_pending_work(events)
            except Exception:  # noqa: BLE001 - event scan best-effort
                tools = jobs = subagents = 0
        result["tools"] = tools
        result["jobs"] = jobs
        result["subagents"] = subagents
        if tools:
            details.append(f"运行中工具调用 {tools} 个")
        if jobs:
            details.append(f"运行中后台任务 {jobs} 个")
        if subagents:
            details.append(f"运行中子代理 {subagents} 个")
        result["details"] = details
        result["active"] = bool(bridge_running or tools or jobs or subagents)
        return result

    def _bridge_terminal_result(self, ctx: Any, run_ctx: dict[str, Any]) -> dict[str, Any] | None:
        """# 到期判定前确认 bridge 是否已有终态结果（避免刚好完成被误判超时）。"""
        session_id = str(run_ctx.get("session_id") or "")
        bridge_run_id = str(run_ctx.get("bridge_run_id") or "")
        if not session_id or not bridge_run_id or ctx is None:
            return None
        try:
            bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        except Exception:  # noqa: BLE001 - bridge optional in isolated tests
            return None
        if bridge is None or not callable(getattr(bridge, "wait_session", None)):
            return None
        try:
            terminal = bridge.wait_session(ctx, session_id, timeout=0.0, run_id=bridge_run_id)
        except Exception:  # noqa: BLE001 - best-effort completion probe
            return None
        if (
            not isinstance(terminal, dict)
            or terminal.get("timed_out")
            or terminal.get("not_running")
        ):
            return None
        status = str(terminal.get("status") or "")
        if status not in {"ok", "failed", "cancelled", "interrupted"}:
            return None
        return {
            "outcome": "finished",
            "status": status,
            "error": str(terminal.get("error") or ""),
            "finish_reason": str(terminal.get("finish_reason") or ""),
        }

    def _restore_extensions(self, ctx: Any, run_ctx: dict[str, Any]) -> None:
        """# 重启接管时从会话事件恢复本运行的加时记录/累计额度（保持总上限跨重启一致）。"""
        session_id = str(run_ctx.get("session_id") or "")
        run_id = str(run_ctx.get("run_id") or "")
        if not session_id or not run_id or ctx is None:
            return
        store = _store(ctx)
        events: list[dict[str, Any]] = []
        after = 0
        try:
            for _ in range(50):
                page = store.events_since(ctx, session_id, after, 500)
                if not page:
                    break
                events.extend(page)
                if len(page) < 500:
                    break
                after = int(page[-1].get("seq") or 0)
                if after <= 0:
                    break
        except Exception:  # noqa: BLE001 - restore is best-effort
            return
        total = 0.0
        records: list[dict[str, Any]] = []
        for event in events:
            etype = str(event.get("type") or "")
            if etype not in {"automation.time_extended", "automation.time_extend_rejected"}:
                continue
            data = event.get("data") if isinstance(event.get("data"), dict) else {}
            if str(data.get("runId") or "") != run_id:
                continue
            granted = float(data.get("grantedSeconds") or 0.0)
            if etype == "automation.time_extended":
                total += granted
            records.append(
                {
                    "id": str(data.get("id") or ""),
                    "at": float(event.get("time") or 0.0),
                    "kind": str(data.get("kind") or "auto"),
                    "status": "granted" if etype == "automation.time_extended" else "rejected",
                    "requested_seconds": float(data.get("requestedSeconds") or 0.0),
                    "granted_seconds": granted,
                    "extended_seconds": float(data.get("extendedSeconds") or granted),
                    "max_extend_seconds": float(data.get("maxExtendSeconds") or 0.0),
                    "remaining_seconds": float(data.get("remainingExtendSeconds") or 0.0),
                    "reason": str(data.get("reason") or ""),
                    "capped": bool(data.get("capped")),
                    "deadline_at": float(data.get("deadlineAt") or 0.0),
                    "active_work": (
                        data.get("activeWork") if isinstance(data.get("activeWork"), dict) else {}
                    ),
                    "source": str(data.get("source") or ""),
                }
            )
        run_ctx["extended_seconds"] = total
        run_ctx["extensions"] = records

    def _record_extension_event(
        self,
        ctx: Any,
        run_ctx: dict[str, Any],
        record: dict[str, Any],
        *,
        event_type: str,
        source: str,
    ) -> None:
        """# 写加时相关会话事件与审计（失败不影响运行）。Record extension event/audit best-effort."""
        if ctx is None:
            return
        active = record.get("active_work") if isinstance(record.get("active_work"), dict) else {}
        data = {
            "id": str(record.get("id") or ""),
            "runId": str(run_ctx.get("run_id") or ""),
            "taskId": str(run_ctx.get("task_id") or ""),
            "kind": str(record.get("kind") or "auto"),
            "status": str(record.get("status") or "granted"),
            "requestedSeconds": float(record.get("requested_seconds") or 0.0),
            "grantedSeconds": float(record.get("granted_seconds") or 0.0),
            "extendedSeconds": float(record.get("extended_seconds") or 0.0),
            "maxExtendSeconds": float(record.get("max_extend_seconds") or 0.0),
            "remainingExtendSeconds": float(record.get("remaining_seconds") or 0.0),
            "reason": str(record.get("reason") or ""),
            "capped": bool(record.get("capped")),
            "deadlineAt": float(record.get("deadline_at") or 0.0),
            "source": source,
            "activeWork": active,
        }
        store = _store(ctx)
        session_id = str(run_ctx.get("session_id") or "")
        if session_id:
            try:
                store.append_event(ctx, session_id, event_type, data)
            except Exception:  # noqa: BLE001 - event is best-effort
                pass
        owner = str(run_ctx.get("owner") or "")
        try:
            store.audit(
                ctx,
                owner,
                _owner_role(ctx, owner) if owner else "user",
                event_type,
                str(run_ctx.get("task_id") or ""),
                run=run_ctx.get("run_id"),
                kind=data["kind"],
                status=data["status"],
                requested=data["requestedSeconds"],
                granted=data["grantedSeconds"],
                extended=data["extendedSeconds"],
                max_extend=data["maxExtendSeconds"],
                reason=_one_line(data["reason"], 300),
                source=source,
            )
        except Exception:  # noqa: BLE001 - audit is best-effort
            pass

    def _apply_extension(
        self,
        ctx: Any,
        run_ctx: dict[str, Any],
        *,
        kind: str,
        requested_seconds: float,
        granted_seconds: float,
        reason: str,
        active_work: dict[str, Any] | None = None,
        source: str = "runner",
        capped: bool = False,
    ) -> dict[str, Any]:
        """# 应用一次加时：顺延 deadline、累计额度并记录事件/备注/报告记录。Apply an extension."""
        now_mono = time.monotonic()
        now_wall = time.time()
        _base, _extend, cap = self._timeout_conf(run_ctx)
        old_deadline = float(run_ctx.get("deadline_monotonic") or 0.0)
        new_deadline = max(old_deadline, now_mono) + float(granted_seconds)
        total_extended = float(run_ctx.get("extended_seconds") or 0.0) + float(granted_seconds)
        remaining = max(0.0, cap - total_extended)
        run_ctx["extended_seconds"] = total_extended
        run_ctx["deadline_monotonic"] = new_deadline
        is_capped = bool(capped or float(granted_seconds) < float(requested_seconds) - 1e-9)
        record: dict[str, Any] = {
            "id": "ext-" + uuid.uuid4().hex[:10],
            "at": now_wall,
            "kind": kind,
            "status": "granted",
            "requested_seconds": float(requested_seconds),
            "granted_seconds": float(granted_seconds),
            "extended_seconds": total_extended,
            "max_extend_seconds": cap,
            "remaining_seconds": remaining,
            "reason": reason,
            "capped": is_capped,
            "deadline_at": now_wall + max(0.0, new_deadline - now_mono),
            "active_work": dict(active_work or {}),
            "source": source,
        }
        run_ctx.setdefault("extensions", []).append(record)
        label = "超时自动加时" if kind == "auto" else "agent 申请加时"
        cap_note = "，按剩余额度批准" if is_capped else ""
        note = (
            f"{label} +{_fmt_seconds(granted_seconds)} 秒（申请 {_fmt_seconds(requested_seconds)} 秒"
            f"{cap_note}；累计 {_fmt_seconds(total_extended)}/{_fmt_seconds(cap)} 秒）："
            f"{_one_line(reason, 240)}"
        )
        run_ctx.setdefault("notes", []).append(note)
        self._record_extension_event(
            ctx, run_ctx, record, event_type="automation.time_extended", source=source
        )
        return record

    def _reject_extension(
        self,
        ctx: Any,
        run_ctx: dict[str, Any],
        *,
        requested_seconds: float,
        reason: str,
        agent_reason: str = "",
        raw: str = "",
        source: str = "runner",
    ) -> dict[str, Any]:
        """# 拒绝一次 agent 加时申请（非法/超上限）：消费后记录事件、备注与报告记录。"""
        _base, _extend, cap = self._timeout_conf(run_ctx)
        total_extended = float(run_ctx.get("extended_seconds") or 0.0)
        remaining = max(0.0, cap - total_extended)
        record: dict[str, Any] = {
            "id": "ext-" + uuid.uuid4().hex[:10],
            "at": time.time(),
            "kind": "agent",
            "status": "rejected",
            "requested_seconds": float(requested_seconds or 0.0),
            "granted_seconds": 0.0,
            "extended_seconds": total_extended,
            "max_extend_seconds": cap,
            "remaining_seconds": remaining,
            "reason": reason,
            "capped": False,
            "deadline_at": 0.0,
            "active_work": {},
            "source": source,
            "agent_reason": agent_reason,
            "raw": _cap(raw, 300),
        }
        run_ctx.setdefault("extensions", []).append(record)
        run_ctx.setdefault("notes", []).append(f"agent 加时申请未生效：{_one_line(reason, 240)}")
        self._record_extension_event(
            ctx, run_ctx, record, event_type="automation.time_extend_rejected", source=source
        )
        return record

    def _process_extension_request(
        self, ctx: Any, run_ctx: dict[str, Any], *, source: str = "runner"
    ) -> dict[str, Any] | None:
        """# 检查并消费 agent 加时申请文件；合法则加时，非法/超上限记录拒绝（每轮调用）。"""
        if ctx is None:
            return None
        self._ensure_timeout_state(run_ctx)
        if run_ctx.get("finalized") or run_ctx.get("timed_out") or run_ctx.get("stop_requested"):
            return None
        path = _extension_request_path(ctx, str(run_ctx.get("run_id") or ""))
        if not path.is_file():
            return None
        lock = getattr(self, "_lock", None)
        if lock is None:
            return self._consume_extension_request(ctx, run_ctx, path, source=source)
        with lock:
            return self._consume_extension_request(ctx, run_ctx, path, source=source)

    def _consume_extension_request(
        self, ctx: Any, run_ctx: dict[str, Any], path: Path, *, source: str = "runner"
    ) -> dict[str, Any] | None:
        """# 读取并删除申请文件后校验（调用方持锁）。Read, consume and validate one request file."""
        if run_ctx.get("finalized") or run_ctx.get("timed_out") or run_ctx.get("stop_requested"):
            return None
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as exc:
            return {"outcome": "ignored", "reason": f"申请文件读取失败（{type(exc).__name__}）"}
        try:
            path.unlink()
        except OSError:
            pass
        _base, _extend, cap = self._timeout_conf(run_ctx)
        total_extended = float(run_ctx.get("extended_seconds") or 0.0)
        remaining = max(0.0, cap - total_extended)

        def reject(reason: str, requested: float = 0.0, agent_reason: str = "") -> dict[str, Any]:
            record = self._reject_extension(
                ctx,
                run_ctx,
                requested_seconds=requested,
                reason=reason,
                agent_reason=agent_reason,
                raw=raw,
                source=source,
            )
            return {"outcome": "rejected", "reason": reason, "record": record}

        try:
            payload = json.loads(raw)
        except ValueError:
            return reject("申请文件不是合法 JSON")
        if not isinstance(payload, dict):
            return reject("申请内容必须是 JSON 对象")
        reason_raw = payload.get("reason")
        agent_reason = _one_line(reason_raw, 300) if isinstance(reason_raw, str) else ""
        seconds_raw = payload.get("seconds")
        if isinstance(seconds_raw, bool) or not isinstance(seconds_raw, (int, float)):
            return reject("seconds 必须是数字（60–3600）", agent_reason=agent_reason)
        seconds = float(seconds_raw)
        if not math.isfinite(seconds):
            return reject("seconds 必须是有限数字（60–3600）", agent_reason=agent_reason)
        if seconds < MIN_EXTEND_REQUEST_SECONDS or seconds > MAX_EXTEND_REQUEST_SECONDS:
            return reject(
                f"seconds 超出允许范围（{_fmt_seconds(MIN_EXTEND_REQUEST_SECONDS)}–"
                f"{_fmt_seconds(MAX_EXTEND_REQUEST_SECONDS)} 秒）",
                requested=seconds,
                agent_reason=agent_reason,
            )
        if remaining <= 0.0:
            return reject(
                f"总加时已达上限（{_fmt_seconds(cap)} 秒）",
                requested=seconds,
                agent_reason=agent_reason,
            )
        granted = min(seconds, remaining)
        record = self._apply_extension(
            ctx,
            run_ctx,
            kind="agent",
            requested_seconds=seconds,
            granted_seconds=granted,
            reason=agent_reason or "agent 申请加时",
            source=source,
            capped=granted < seconds - 1e-9,
        )
        return {
            "outcome": "granted",
            "requested_seconds": seconds,
            "granted_seconds": granted,
            "capped": bool(granted < seconds - 1e-9),
            "record": record,
        }

    def _record_timeout(
        self,
        ctx: Any,
        run_ctx: dict[str, Any],
        *,
        source: str,
        reason_kind: str,
        message: str,
        work: dict[str, Any],
    ) -> None:
        """# 记录最终超时事件、审计与备注。Record final timeout event/audit/note."""
        run_ctx.setdefault("notes", []).append(
            f"运行超时取消（{reason_kind}）：{_one_line(message, 300)}"
        )
        if ctx is None:
            return
        base, _extend, cap = self._timeout_conf(run_ctx)
        data = {
            "runId": str(run_ctx.get("run_id") or ""),
            "taskId": str(run_ctx.get("task_id") or ""),
            "source": source,
            "reason": reason_kind,
            "message": message,
            "baseSeconds": base,
            "extendedSeconds": float(run_ctx.get("extended_seconds") or 0.0),
            "maxExtendSeconds": cap,
            "activeWork": work,
        }
        store = _store(ctx)
        session_id = str(run_ctx.get("session_id") or "")
        if session_id:
            try:
                store.append_event(ctx, session_id, "automation.timeout", data)
            except Exception:  # noqa: BLE001 - event is best-effort
                pass
        owner = str(run_ctx.get("owner") or "")
        try:
            store.audit(
                ctx,
                owner,
                _owner_role(ctx, owner) if owner else "user",
                "automation.timeout",
                str(run_ctx.get("task_id") or ""),
                run=run_ctx.get("run_id"),
                reason=reason_kind,
                extended=data["extendedSeconds"],
                max_extend=cap,
                message=_one_line(message, 300),
                source=source,
            )
        except Exception:  # noqa: BLE001 - audit is best-effort
            pass

    def _handle_deadline(
        self, ctx: Any, run_ctx: dict[str, Any], *, source: str = "runner"
    ) -> dict[str, Any]:
        """# deadline 到期：消费 agent 申请；仍有活跃工作则自动加时，否则或到上限时取消。"""
        self._ensure_timeout_state(run_ctx)
        timeout_decision: dict[str, Any] | None = None
        abort = False
        with self._lock:
            if run_ctx.get("finalized") or run_ctx.get("stop_requested"):
                return {"outcome": "stopped"}
            if run_ctx.get("timed_out"):
                return {
                    "outcome": "timed_out",
                    "message": str(run_ctx.get("timeout_message") or ""),
                }
            cancel_event = run_ctx.get("cancel")
            if (
                cancel_event is not None
                and cancel_event.is_set()
                and str(run_ctx.get("stop_reason") or "") not in {"", "automation_timeout"}
            ):
                return {"outcome": "stopped"}
            now = time.monotonic()
            deadline = float(run_ctx.get("deadline_monotonic") or 0.0)
            if deadline <= 0.0:
                deadline = float(run_ctx.get("started_monotonic") or now) + float(
                    run_ctx.get("timeout_seconds") or self.timeout_seconds
                )
                run_ctx["deadline_monotonic"] = deadline
            if now < deadline:
                return {"outcome": "pending"}
            # bridge 恰好在 deadline 前完成：交给 runner 读取终态，不误判超时/无需再加时。
            terminal = self._bridge_terminal_result(ctx, run_ctx)
            if terminal is not None:
                return terminal
            # 期限临界点写入的申请仍优先于自动加时/取消。
            request = self._process_extension_request(ctx, run_ctx, source=source)
            if request and request.get("outcome") == "granted":
                if float(run_ctx.get("deadline_monotonic") or 0.0) > now:
                    return {
                        "outcome": "extended",
                        "via": "agent",
                        "record": request.get("record"),
                    }
            work = self._detect_active_work(ctx, run_ctx)
            base, increment, cap = self._timeout_conf(run_ctx)
            extended = float(run_ctx.get("extended_seconds") or 0.0)
            remaining = max(0.0, cap - extended)
            if work.get("active") and remaining > 0.0 and increment > 0.0:
                granted = min(increment, remaining)
                details = "、".join(work.get("details") or []) or "运行中"
                record = self._apply_extension(
                    ctx,
                    run_ctx,
                    kind="auto",
                    requested_seconds=increment,
                    granted_seconds=granted,
                    reason=f"到点仍有活跃工作：{details}",
                    active_work=work,
                    source=source,
                    capped=granted < increment - 1e-9,
                )
                return {"outcome": "extended", "via": "auto", "record": record}
            if work.get("active"):
                reason_kind = "max_extend_reached" if remaining <= 0.0 else "auto_extend_disabled"
            else:
                reason_kind = "no_active_work"
            run_ctx["timed_out"] = True
            run_ctx["timeout_reason"] = reason_kind
            run_ctx["timeout_work"] = work
            if not run_ctx.get("stop_reason"):
                run_ctx["stop_reason"] = "automation_timeout"
            message = _timeout_error_text(run_ctx, base)
            run_ctx["timeout_message"] = message
            self._record_timeout(
                ctx,
                run_ctx,
                source=source,
                reason_kind=reason_kind,
                message=message,
                work=work,
            )
            timeout_decision = {
                "outcome": "timed_out",
                "reason": reason_kind,
                "message": message,
                "work": work,
            }
            abort = True
        if abort:
            self._abort_run(run_ctx, "automation_timeout")
        return timeout_decision or {"outcome": "pending"}

    def _timeout_result(self, run_ctx: dict[str, Any]) -> dict[str, Any]:
        """# 构造统一超时结果（含加时/上限说明）。Build the unified timeout result."""
        self._ensure_timeout_state(run_ctx)
        message = str(run_ctx.get("timeout_message") or "")
        if not message:
            message = _timeout_error_text(run_ctx, float(run_ctx.get("timeout_seconds") or 0.0))
            run_ctx["timeout_message"] = message
        return {"status": "timeout", "error": message, "finish_reason": ""}

    def _wait_bridge_run(
        self,
        ctx: Any,
        owner: str,
        session_id: str,
        run_ctx: dict[str, Any],
        bridge_run_id: str,
    ) -> dict[str, Any]:
        """# 等待无人值守运行结束；到期按活跃工作自动加时/消费 agent 申请；最终超时或停止时取消。"""
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        self._ensure_timeout_state(run_ctx)

        def stop_bridge(reason: str) -> None:
            effective = "shutdown" if run_ctx.get("suspend_on_stop") else reason
            try:
                bridge.stop_session(ctx, owner, session_id, reason=effective)
            except Exception:  # noqa: BLE001 - stop is best-effort
                pass

        run_ctx["cancel_cb"] = stop_bridge
        while True:
            if run_ctx["cancel"].is_set():
                reason = str(run_ctx.get("stop_reason") or "automation_stop")
                suspend = bool(run_ctx.get("suspend_on_stop"))
                stop_bridge("shutdown" if suspend else reason)
                wait = bridge.wait_session(ctx, session_id, timeout=6.0, run_id=bridge_run_id)
                finish = str(wait.get("finish_reason") or "")
                if run_ctx.get("stop_requested"):
                    return {
                        "status": "cancelled",
                        "error": (
                            "h2agent 停止，任务挂起，重启后自动继续"
                            if suspend
                            else "调度器停止，运行被中断"
                        ),
                        "finish_reason": finish,
                    }
                if run_ctx.get("timed_out") or reason == "automation_timeout":
                    out = self._timeout_result(run_ctx)
                    out["finish_reason"] = finish
                    return out
                return {
                    "status": "cancelled",
                    "error": f"运行被取消（{reason or 'stop'}）",
                    "finish_reason": finish,
                }
            try:
                self._process_extension_request(ctx, run_ctx, source="runner")
            except Exception:  # noqa: BLE001 - request polling must not break the run
                pass
            try:
                todo_sync.sync(ctx, session_id, final=False)
            except Exception:  # noqa: BLE001 - todo sync must not break the run
                pass
            remaining = float(run_ctx["deadline_monotonic"]) - time.monotonic()
            if remaining <= 0:
                decision = self._handle_deadline(ctx, run_ctx, source="runner")
                outcome = str(decision.get("outcome") or "")
                if outcome == "extended":
                    continue
                if outcome == "timed_out":
                    stop_bridge("automation_timeout")
                    wait = bridge.wait_session(ctx, session_id, timeout=6.0, run_id=bridge_run_id)
                    result = self._timeout_result(run_ctx)
                    result["finish_reason"] = str(wait.get("finish_reason") or "")
                    return result
                if outcome == "finished":
                    terminal_status = str(decision.get("status") or "ok")
                    terminal_error = str(decision.get("error") or "")
                    terminal_finish = str(decision.get("finish_reason") or "")
                    if terminal_status == "ok":
                        return {"status": "ok", "error": "", "finish_reason": terminal_finish}
                    if terminal_status == "cancelled":
                        return {
                            "status": "cancelled",
                            "error": terminal_error or "运行被取消",
                            "finish_reason": terminal_finish,
                        }
                    return {
                        "status": "failed",
                        "error": terminal_error or "运行失败",
                        "finish_reason": terminal_finish,
                    }
                if outcome == "stopped":
                    if run_ctx["cancel"].is_set():
                        continue
                    return {"status": "cancelled", "error": "运行已停止", "finish_reason": ""}
                continue
            result = bridge.wait_session(
                ctx,
                session_id,
                timeout=min(remaining, 0.25),
                run_id=bridge_run_id,
            )
            if result.get("retrying"):
                # 自动延迟重试等待中：不计入任务超时；延长等待到重试截止时间。
                run_ctx["auto_retrying"] = True
                retry = result.get("retry") or {}
                try:
                    retry_deadline = float(retry.get("deadlineAt") or 0.0)
                except TypeError, ValueError:
                    retry_deadline = 0.0
                if retry_deadline > 0:
                    grace = max(60.0, float(run_ctx.get("timeout_seconds") or self.timeout_seconds))
                    remaining_wait = max(0.0, retry_deadline - time.time())
                    current_deadline = float(run_ctx.get("deadline_monotonic") or 0.0)
                    run_ctx["deadline_monotonic"] = max(
                        current_deadline, time.monotonic() + remaining_wait + grace
                    )
                continue
            run_ctx["auto_retrying"] = False
            if result.get("timed_out"):
                continue
            status = str(result.get("status") or "failed")
            error = str(result.get("error") or "")
            finish = str(result.get("finish_reason") or "")
            if status == "ok":
                return {"status": "ok", "error": "", "finish_reason": finish}
            if status == "cancelled":
                reason = str(run_ctx.get("stop_reason") or result.get("stop_reason") or "")
                if run_ctx.get("stop_requested"):
                    return {
                        "status": "cancelled",
                        "error": "调度器停止，运行被中断",
                        "finish_reason": finish,
                    }
                if run_ctx.get("timed_out") or reason == "automation_timeout":
                    out = self._timeout_result(run_ctx)
                    out["finish_reason"] = finish
                    return out
                return {
                    "status": "cancelled",
                    "error": error or f"运行被取消（{reason or 'stop'}）",
                    "finish_reason": finish,
                }
            return {
                "status": "failed",
                "error": error or "运行失败",
                "finish_reason": finish,
            }

    def _execute_with_bridge(
        self, ctx: Any, task: dict[str, Any], run_ctx: dict[str, Any]
    ) -> dict[str, Any]:
        """# 默认 runner：复用 SessionService/Bridge 以无人值守方式运行 owner 会话。Default runner."""
        owner = str(task.get("owner") or "")
        role = _owner_role(ctx, owner)
        home = _home(ctx)
        home.ensure_user(ctx, owner, role)
        sessions_mod = _sessions(ctx)
        sessions_svc = ctx.module.load(
            "h2agent/admin/sessions", class_name="SessionService", singleton=True
        )
        ws = self._resolve_task_workspace(ctx, owner, role, task)
        llm = ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)
        cfg = llm.load(ctx, owner)
        settings = home.user_settings(ctx, owner)
        preset = str(task.get("preset") or settings.get("default_preset") or "standard")
        permission = str(
            task.get("permission") or settings.get("default_permission") or "workspace-write"
        )
        run_ctx["permission"] = permission
        available = list(sessions_mod.available_presets(ctx, owner, role))
        if preset not in available:
            raise RuntimeError(f"任务模式不可用：{preset}")
        if permission not in sessions_mod.PERMISSIONS:
            raise RuntimeError(f"任务安全级别不可用：{permission}")
        model = str(task.get("model") or cfg.get("model") or "deepseek-flash")
        reasoning = str(task.get("reasoning") or cfg.get("reasoning") or "off")
        if reasoning not in sessions_mod.REASONING:
            reasoning = "off"
        team = 1 if task.get("team") else 0
        session_id, note = self._ensure_session(
            ctx,
            owner,
            role,
            task,
            sessions_svc,
            home,
            ws,
            preset,
            permission,
            team,
            model,
            reasoning,
        )
        if note:
            run_ctx.setdefault("notes", []).append(note)
        run_ctx["session_id"] = session_id
        try:
            _store(ctx).execute(
                ctx,
                "UPDATE automation_runs SET session_id = ? WHERE id = ?",
                (session_id, str(run_ctx.get("run_id") or "")),
            )
        except Exception:  # noqa: BLE001 - best-effort for restart resume lookup
            pass
        rows = _store(ctx).query(
            ctx,
            "SELECT COALESCE(MAX(seq), 0) AS seq FROM session_events WHERE session_id = ?",
            (session_id,),
        )
        run_ctx["start_seq"] = int(rows[0]["seq"]) if rows else 0
        self._ensure_timeout_state(run_ctx)
        try:
            _extension_request_path(ctx, str(run_ctx.get("run_id") or "")).parent.mkdir(
                parents=True, exist_ok=True
            )
        except OSError:
            pass
        text = self._compose_prompt(ctx, task, ws, run_ctx, permission)
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        started = bridge.start_run(
            ctx,
            owner,
            role,
            session_id,
            {
                "text": text,
                "automation_run_id": str(run_ctx.get("run_id") or ""),
                "task_id": str(task.get("id") or ""),
            },
            unattended=True,
        )
        bridge_run_id = str(started.get("run_id") or "")
        run_ctx["bridge_run_id"] = bridge_run_id
        result = self._wait_bridge_run(ctx, owner, session_id, run_ctx, bridge_run_id)
        try:
            todo_sync.sync(
                ctx, session_id, final=True, run_ok=str(result.get("status") or "") == "ok"
            )
        except Exception:  # noqa: BLE001 - final todo sync must not affect run outcome
            pass
        return result
