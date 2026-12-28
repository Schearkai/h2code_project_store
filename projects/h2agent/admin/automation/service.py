"""
# h2agent 自动化任务服务 / h2agent automation task service

实现 AutomationService：任务字段校验、工作区角色校验、CRUD/启停、owner 隔离与 ?all=1 审计、运行历史与
报告读取、表单选项及调度器状态；调度器实例经 ctx.module 单例获取，未启动时回退新建。
Implements AutomationService: task validation, workspace-role checks, CRUD/toggle, owner
isolation and ?all=1 audit, run history/report reading, form options and scheduler status;
the scheduler singleton is resolved via ctx.module, with a fresh instance as fallback.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from .common import (
    _cron,
    _h2,
    _home,
    _int,
    _now,
    _read_json,
    _sessions,
    _store,
    _workspaces,
)
from .constants import (
    DEFAULT_RUNS_LIMIT,
    DEFAULT_TIMEZONE,
    MAX_DESCRIPTION,
    MAX_MODEL,
    MAX_NAME,
    MAX_PROMPT,
    MAX_REPORT_READ,
    MAX_RUNS_LIMIT,
    SESSION_MODES,
)
from .models import run_public, task_public
from .scheduler import CronScheduler


class AutomationService:
    """# 自动化任务 CRUD/校验/运行历史/报告服务（单例）。Task CRUD, validation, runs and reports."""

    # ---------- helpers ----------
    def _scheduler(self, ctx: Any) -> Any | None:
        """# 取调度器单例（未加载返回 None）。Load the scheduler singleton when available."""
        try:
            scheduler = ctx.module.load(
                "h2agent/admin/automation", class_name="CronScheduler", singleton=True
            )
            return scheduler if isinstance(scheduler, CronScheduler) else None
        except Exception:  # noqa: BLE001 - scheduler may not be started in isolated unit tests
            return None

    def _active_task_ids(self, ctx: Any) -> set[str]:
        """# 当前运行中的任务 id 集合。Task ids with active runs."""
        scheduler = self._scheduler(ctx)
        if scheduler is None:
            return set()
        try:
            return set(scheduler.active_task_ids())
        except Exception:  # noqa: BLE001 - status is best-effort
            return set()

    def _owned_task(self, ctx: Any, user: str, task_id: str) -> dict[str, Any]:
        """# 取本人任务（不存在/他人抛 LookupError）。Get an owned task or raise LookupError."""
        row = _store(ctx).query_one(ctx, "SELECT * FROM automations WHERE id = ?", (task_id,))
        if row is None or row["owner"] != user:
            raise LookupError("自动化任务不存在或无权访问")
        return row

    def _task_id(self, payload: dict[str, Any]) -> str:
        """# 从请求体取任务 id。Extract a task id from a payload."""
        task_id = str(payload.get("id") or payload.get("task_id") or "").strip()
        if not task_id:
            raise ValueError("缺少任务 id")
        return task_id

    def _resolve_workspace(self, ctx: Any, user: str, role: str, value: Any) -> dict[str, Any]:
        """# 解析并校验任务工作区（复用 WorkspaceService 的角色范围）。Resolve a task workspace."""
        raw = str(value or "").strip()
        if not raw:
            raise ValueError("请选择任务工作区")
        rows = _workspaces(ctx).list(ctx, user, role)
        match: dict[str, Any] | None = None
        for row in rows:
            if row["id"] == raw:
                match = row
                break
        if match is None:
            try:
                wanted = str(Path(raw).expanduser().resolve())
            except OSError:
                wanted = raw
            for row in rows:
                try:
                    candidate = str(Path(row["path"]).resolve())
                except OSError:
                    candidate = str(row["path"])
                if row["path"] == raw or candidate == wanted:
                    match = row
                    break
        if match is None:
            raise ValueError("工作区不存在或无权使用（只能选择自己可选的工作区）")
        if not match.get("writable"):
            raise ValueError(
                "该工作区对当前角色不可写（admin 禁止 sys/example/h2agent；user 仅限自有工作区）"
            )
        return match

    def _validate(
        self,
        ctx: Any,
        owner: str,
        role: str,
        payload: Any,
        *,
        existing: dict[str, Any] | None = None,
        creating: bool = False,
    ) -> dict[str, Any]:
        """# 校验并归一化任务字段（中文错误）。Validate and normalize task fields."""
        if not isinstance(payload, dict):
            raise ValueError("请求参数无效")
        data: dict[str, Any] = {}
        if creating or "name" in payload:
            name = " ".join(str(payload.get("name") or "").split())
            if not name:
                raise ValueError("任务名称不能为空")
            if len(name) > MAX_NAME:
                raise ValueError(f"任务名称过长（最多 {MAX_NAME} 字符）")
            data["name"] = name
        if creating or "description" in payload:
            desc = str(payload.get("description") or "").strip()
            if len(desc) > MAX_DESCRIPTION:
                raise ValueError(f"任务描述过长（最多 {MAX_DESCRIPTION} 字符）")
            data["description"] = desc
        if creating or "cron" in payload or "timezone" in payload:
            cron_raw = payload.get("cron") if "cron" in payload else (existing or {}).get("cron")
            if not str(cron_raw or "").strip():
                raise ValueError("cron 表达式不能为空")
            expr = _cron(ctx).parse(cron_raw)
            data["cron"] = expr.expression
            tz_raw = (
                payload.get("timezone")
                if "timezone" in payload
                else (existing or {}).get("timezone")
            )
            data["timezone"] = _cron(ctx).validate_timezone(tz_raw or DEFAULT_TIMEZONE)
        if creating or "workspace_id" in payload or "workspace" in payload:
            raw_ws = (
                payload.get("workspace_id")
                if "workspace_id" in payload
                else payload.get("workspace")
            )
            if not str(raw_ws or "").strip():
                raise ValueError("请选择任务工作区")
            ws = self._resolve_workspace(ctx, owner, role, raw_ws)
            data["workspace_id"] = ws["id"]
            data["workspace_path"] = ws["path"]
        if creating or "prompt" in payload:
            prompt = str(payload.get("prompt") or "").strip()
            if not prompt:
                raise ValueError("任务提示词不能为空")
            if len(prompt) > MAX_PROMPT:
                raise ValueError(f"任务提示词过长（最多 {MAX_PROMPT} 字符）")
            data["prompt"] = prompt
        if creating or "preset" in payload:
            preset = str(payload.get("preset") or "standard").strip()
            presets = list(_sessions(ctx).available_presets(ctx, owner, role))
            if preset not in presets:
                raise ValueError(f"未知模式：「{preset}」（可选：{', '.join(presets)}）")
            data["preset"] = preset
        if creating or "permission" in payload or "permission_mode" in payload:
            raw_perm = (
                payload.get("permission")
                if "permission" in payload
                else payload.get("permission_mode")
            )
            perm = str(raw_perm or ("workspace-write" if creating else "")).strip()
            perms = list(_sessions(ctx).PERMISSIONS)
            if perm not in perms:
                raise ValueError(f"未知安全级别：「{perm}」（可选：{', '.join(perms)}）")
            data["permission"] = perm
        if creating or "team" in payload:
            data["team"] = 1 if payload.get("team") is True or payload.get("team") == 1 else 0
        if creating or "session_mode" in payload or "session" in payload:
            raw_mode = payload.get("session_mode")
            if raw_mode is None and isinstance(payload.get("session"), dict):
                raw_mode = payload["session"].get("mode")
            mode = str(raw_mode or ("new" if creating else "")).strip()
            if mode not in SESSION_MODES:
                raise ValueError("会话模式只能是 new 或 reuse")
            data["session_mode"] = mode
        if creating or "model" in payload:
            model = str(payload.get("model") or "").strip()
            if len(model) > MAX_MODEL:
                raise ValueError(f"模型名称过长（最多 {MAX_MODEL} 字符）")
            if any(ch in model for ch in ("\n", "\r", "\t", "\x00")):
                raise ValueError("模型名称不能包含换行或控制字符")
            data["model"] = model
        if creating or "reasoning" in payload:
            reasoning = str(payload.get("reasoning") or "").strip()
            if reasoning:
                levels = list(_sessions(ctx).REASONING)
                if reasoning not in levels:
                    raise ValueError(
                        f"未知推理等级：「{reasoning}」（可选：{', '.join(levels)}，或留空继承默认）"
                    )
            data["reasoning"] = reasoning
        if creating or "enabled" in payload:
            data["enabled"] = bool(payload.get("enabled", True))
        return data

    def _next_run(self, ctx: Any, cron: str, tz_name: str, now: float) -> float:
        """# 计算下一个未来槽位（无未来槽位抛中文错误）。Compute the next future slot."""
        expr = _cron(ctx).parse(cron)
        nxt = expr.next_after(now, tz_name)
        if nxt is None:
            raise ValueError("cron 表达式在未来没有可触发时间，请检查日期与月份组合")
        return float(nxt)

    # ---------- task CRUD ----------
    def list_tasks(
        self, ctx: Any, user: str, role: str, *, all_: bool = False
    ) -> list[dict[str, Any]]:
        """# 列出任务（默认仅本人；system ?all=1 审计全部）。List automation tasks."""
        if all_:
            if role != "system":
                raise PermissionError("仅 system 可查看全部自动化任务")
            rows = _store(ctx).query(ctx, "SELECT * FROM automations ORDER BY created_at DESC", ())
        else:
            rows = _store(ctx).query(
                ctx,
                "SELECT * FROM automations WHERE owner = ? ORDER BY created_at DESC",
                (user,),
            )
        active = self._active_task_ids(ctx)
        return [task_public(row, running=row["id"] in active) for row in rows]

    def create(self, ctx: Any, user: str, role: str, payload: Any) -> dict[str, Any]:
        """# 创建任务（校验 owner 工作区/字段并计算 next_run_at）。Create a task."""
        fields = self._validate(ctx, user, role, payload, creating=True)
        now = _now()
        task_id = "task-" + uuid.uuid4().hex[:16]
        enabled = 1 if fields.get("enabled", True) else 0
        next_run_at = 0.0
        if enabled:
            next_run_at = self._next_run(ctx, fields["cron"], fields["timezone"], now)
        _store(ctx).execute(
            ctx,
            "INSERT INTO automations(id, owner, name, description, enabled, cron, timezone, "
            "workspace_id, workspace_path, prompt, preset, permission, team, session_mode, "
            "session_id, model, reasoning, next_run_at, last_run_at, last_status, created_at, "
            "updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                task_id,
                user,
                fields["name"],
                fields.get("description", ""),
                enabled,
                fields["cron"],
                fields["timezone"],
                fields["workspace_id"],
                fields["workspace_path"],
                fields["prompt"],
                fields.get("preset", "standard"),
                fields.get("permission", "workspace-write"),
                int(fields.get("team", 0)),
                fields.get("session_mode", "new"),
                "",
                fields.get("model", ""),
                fields.get("reasoning", ""),
                next_run_at,
                0.0,
                "",
                now,
                now,
            ),
        )
        _store(ctx).audit(
            ctx,
            user,
            role,
            "automation.create",
            task_id,
            name=fields["name"],
            cron=fields["cron"],
            timezone=fields["timezone"],
            workspace=fields["workspace_path"],
            preset=fields.get("preset", "standard"),
            permission=fields.get("permission", "workspace-write"),
            enabled=bool(enabled),
        )
        row = self._owned_task(ctx, user, task_id)
        return {"ok": True, "task": task_public(row)}

    def update(self, ctx: Any, user: str, role: str, payload: Any) -> dict[str, Any]:
        """# 更新任务（部分字段；cron/时区/启停变化时重算 next_run_at）。Update a task."""
        if not isinstance(payload, dict):
            raise ValueError("请求参数无效")
        task_id = self._task_id(payload)
        row = self._owned_task(ctx, user, task_id)
        fields = self._validate(ctx, user, role, payload, existing=row, creating=False)
        now = _now()
        updates: dict[str, Any] = {}
        for key in (
            "name",
            "description",
            "cron",
            "timezone",
            "workspace_id",
            "workspace_path",
            "prompt",
            "preset",
            "permission",
            "team",
            "session_mode",
            "model",
            "reasoning",
        ):
            if key in fields:
                updates[key] = fields[key]
        new_enabled = bool(fields.get("enabled", bool(row["enabled"])))
        updates["enabled"] = 1 if new_enabled else 0
        if "session_mode" in updates and updates["session_mode"] == "new":
            updates["session_id"] = ""
        schedule_changed = (
            "cron" in fields or "timezone" in fields or new_enabled != bool(row["enabled"])
        )
        if not new_enabled:
            updates["next_run_at"] = 0.0
        elif schedule_changed:
            cron_value = str(fields.get("cron", row["cron"]))
            tz_value = str(fields.get("timezone", row["timezone"] or DEFAULT_TIMEZONE))
            updates["next_run_at"] = self._next_run(ctx, cron_value, tz_value, now)
        updates["updated_at"] = now
        assignments = ", ".join(f"{key} = ?" for key in updates)
        params = [*updates.values(), task_id]
        _store(ctx).execute(ctx, f"UPDATE automations SET {assignments} WHERE id = ?", params)
        _store(ctx).audit(
            ctx,
            user,
            role,
            "automation.update",
            task_id,
            fields=sorted(updates.keys()),
            cron=str(updates.get("cron", row["cron"])),
            enabled=new_enabled,
        )
        return {"ok": True, "task": task_public(self._owned_task(ctx, user, task_id))}

    def delete(self, ctx: Any, user: str, role: str, payload: Any) -> dict[str, Any]:
        """# 删除任务定义（保留运行历史与报告，供审计/追溯）。Delete a task, keep runs/reports."""
        if not isinstance(payload, dict):
            raise ValueError("请求参数无效")
        task_id = self._task_id(payload)
        self._owned_task(ctx, user, task_id)
        runs = _store(ctx).query(
            ctx, "SELECT COUNT(*) AS n FROM automation_runs WHERE task_id = ?", (task_id,)
        )
        kept = int(runs[0]["n"]) if runs else 0
        _store(ctx).execute(ctx, "DELETE FROM automations WHERE id = ?", (task_id,))
        _store(ctx).audit(ctx, user, role, "automation.delete", task_id, runs_kept=kept)
        return {
            "ok": True,
            "id": task_id,
            "runs_kept": kept,
            "message": "任务已删除；历史运行与报告保留",
        }

    def toggle(self, ctx: Any, user: str, role: str, payload: Any) -> dict[str, Any]:
        """# 启用/停用任务（启用重算未来槽位；停用保留最近运行状态）。Toggle a task."""
        if not isinstance(payload, dict):
            raise ValueError("请求参数无效")
        task_id = self._task_id(payload)
        row = self._owned_task(ctx, user, task_id)
        raw = payload.get("enabled")
        enabled = (not bool(row["enabled"])) if raw is None else bool(raw)
        now = _now()
        next_run_at = 0.0
        if enabled:
            next_run_at = self._next_run(ctx, row["cron"], row["timezone"] or DEFAULT_TIMEZONE, now)
        _store(ctx).execute(
            ctx,
            "UPDATE automations SET enabled = ?, next_run_at = ?, updated_at = ? WHERE id = ?",
            (1 if enabled else 0, next_run_at, now, task_id),
        )
        _store(ctx).audit(
            ctx,
            user,
            role,
            "automation.toggle",
            task_id,
            enabled=enabled,
            next_run_at=next_run_at,
        )
        return {"ok": True, "task": task_public(self._owned_task(ctx, user, task_id))}

    def run_now(self, ctx: Any, user: str, role: str, payload: Any) -> dict[str, Any]:
        """# 立即运行任务（不改排程；占用并发/不重入约束）。Run a task immediately."""
        if not isinstance(payload, dict):
            raise ValueError("请求参数无效")
        task_id = self._task_id(payload)
        row = self._owned_task(ctx, user, task_id)
        scheduler = self._scheduler(ctx)
        if scheduler is None:
            scheduler = CronScheduler()
        info = scheduler.trigger_now(ctx, row)
        _store(ctx).audit(
            ctx,
            user,
            role,
            "automation.run_now",
            task_id,
            run=info.get("run_id"),
            trigger="run-now",
        )
        return {"ok": True, "run": info, "task": task_public(self._owned_task(ctx, user, task_id))}

    # ---------- runs / report ----------
    def _runs_rows(
        self,
        ctx: Any,
        user: str,
        role: str,
        *,
        task_id: str | None = None,
        all_: bool = False,
        limit: int = DEFAULT_RUNS_LIMIT,
    ) -> list[dict[str, Any]]:
        """# 查询运行历史（owner/审计校验）。Query run history with owner checks."""
        limit = max(1, min(int(limit or DEFAULT_RUNS_LIMIT), MAX_RUNS_LIMIT))
        if all_ and role != "system":
            raise PermissionError("仅 system 可查看全部自动化运行记录")
        if task_id:
            task_row = _store(ctx).query_one(
                ctx, "SELECT * FROM automations WHERE id = ?", (task_id,)
            )
            if (
                task_row is not None
                and task_row["owner"] != user
                and not (all_ and role == "system")
            ):
                raise LookupError("自动化任务不存在或无权访问")
            if all_ and role == "system":
                return _store(ctx).query(
                    ctx,
                    "SELECT * FROM automation_runs WHERE task_id = ? "
                    "ORDER BY started_at DESC LIMIT ?",
                    (task_id, limit),
                )
            return _store(ctx).query(
                ctx,
                "SELECT * FROM automation_runs WHERE task_id = ? AND owner = ? "
                "ORDER BY started_at DESC LIMIT ?",
                (task_id, user, limit),
            )
        if all_ and role == "system":
            return _store(ctx).query(
                ctx,
                "SELECT * FROM automation_runs ORDER BY started_at DESC LIMIT ?",
                (limit,),
            )
        return _store(ctx).query(
            ctx,
            "SELECT * FROM automation_runs WHERE owner = ? ORDER BY started_at DESC LIMIT ?",
            (user, limit),
        )

    def runs(self, ctx: Any, user: str, role: str, payload: Any) -> dict[str, Any]:
        """# 返回运行历史（可带任务名/报告是否可用）。List automation runs."""
        payload = payload if isinstance(payload, dict) else {}
        task_id = str(payload.get("task_id") or "").strip() or None
        all_ = bool(payload.get("all"))
        limit = _int(payload.get("limit") or DEFAULT_RUNS_LIMIT)
        rows = self._runs_rows(ctx, user, role, task_id=task_id, all_=all_, limit=limit)
        names: dict[str, str] = {}
        if rows:
            ids = sorted({str(row["task_id"]) for row in rows})
            marks = ",".join("?" for _ in ids)
            for task in _store(ctx).query(
                ctx, f"SELECT id, name FROM automations WHERE id IN ({marks})", ids
            ):
                names[str(task["id"])] = str(task["name"])
        out: list[dict[str, Any]] = []
        for row in rows:
            report_ok = False
            path = self._report_path(ctx, str(row.get("report") or ""))
            if path is not None:
                try:
                    report_ok = path.is_file()
                except OSError:
                    report_ok = False
            out.append(
                run_public(
                    row,
                    task_name=names.get(str(row["task_id"]), "（任务已删除）"),
                    report_available=report_ok,
                )
            )
        return {"ok": True, "runs": out, "count": len(out)}

    def _report_path(self, ctx: Any, rel: str) -> Path | None:
        """# 把 DB 中的报告相对路径解析到 .h2 内（越界返回 None）。Resolve a report path safely."""
        raw = str(rel or "").strip()
        if not raw:
            return None
        runs_root = (_h2(ctx) / "automations" / "runs").resolve()
        candidate = Path(raw)
        if candidate.is_absolute():
            target = candidate.resolve()
        else:
            target = (_h2(ctx) / candidate).resolve()
        try:
            target.relative_to(runs_root)
        except ValueError:
            return None
        return target

    def report(self, ctx: Any, user: str, role: str, payload: Any) -> dict[str, Any]:
        """# 读取某次运行报告（owner 校验；system 可 ?all=1 审计）。Read a run report."""
        if not isinstance(payload, dict):
            raise ValueError("请求参数无效")
        run_id = str(payload.get("run_id") or payload.get("id") or "").strip()
        if not run_id:
            raise ValueError("缺少运行 id")
        all_ = bool(payload.get("all"))
        if all_ and role != "system":
            raise PermissionError("仅 system 可查看全部自动化运行记录")
        row = _store(ctx).query_one(ctx, "SELECT * FROM automation_runs WHERE id = ?", (run_id,))
        if row is None or (row["owner"] != user and not (all_ and role == "system")):
            raise LookupError("运行记录不存在或无权访问")
        task_row = _store(ctx).query_one(
            ctx, "SELECT * FROM automations WHERE id = ?", (row["task_id"],)
        )
        task_name = str(task_row["name"]) if task_row is not None else "（任务已删除）"
        md = ""
        data: Any = None
        available = False
        path = self._report_path(ctx, str(row.get("report") or ""))
        if path is not None:
            try:
                if path.is_file():
                    available = True
                    md = path.read_text(encoding="utf-8", errors="replace")[:MAX_REPORT_READ]
                    json_path = path.with_name("report.json")
                    if json_path.is_file():
                        try:
                            data = json.loads(json_path.read_text(encoding="utf-8"))
                        except OSError, ValueError:
                            data = None
            except OSError:
                available = False
        return {
            "ok": True,
            "run": run_public(row, task_name=task_name, report_available=available),
            "available": available,
            "report_md": md,
            "report_json": data if isinstance(data, dict) else None,
        }

    # ---------- form options / scheduler status ----------
    def form_options(self, ctx: Any, user: str, role: str) -> dict[str, Any]:
        """# 表单选项（工作区/模式/权限/默认值/限制）。Form options for the automation page."""
        home = _home(ctx)
        home.ensure_user(ctx, user, role)
        workspaces = _workspaces(ctx)
        workspaces.ensure_default(ctx, user, role)
        ws_list = workspaces.list(ctx, user, role)
        default_ws = workspaces.default(ctx, user, role)
        settings = home.user_settings(ctx, user)
        sessions_mod = _sessions(ctx)
        presets = list(sessions_mod.available_presets(ctx, user, role))
        preset_meta = sessions_mod.preset_meta(ctx, user, role)
        default_preset = str(settings.get("default_preset") or "standard")
        if default_preset not in presets:
            default_preset = "standard"
        model = ""
        reasoning = ""
        try:
            llm = ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)
            cfg = llm.load(ctx, user)
            model = str(cfg.get("model") or "")
            reasoning = str(cfg.get("reasoning") or "")
        except Exception:  # noqa: BLE001 - defaults are optional
            pass
        return {
            "workspaces": ws_list,
            "default_workspace": default_ws,
            "presets": presets,
            "preset_meta": preset_meta,
            "permissions": list(sessions_mod.PERMISSIONS),
            "reasoning": list(sessions_mod.REASONING),
            "session_modes": list(SESSION_MODES),
            "defaults": {
                "workspace_id": default_ws["id"],
                "preset": default_preset,
                "permission": settings.get("default_permission", "workspace-write"),
                "model": model,
                "reasoning": reasoning,
                "timezone": DEFAULT_TIMEZONE,
            },
            "limits": {
                "name": MAX_NAME,
                "description": MAX_DESCRIPTION,
                "prompt": MAX_PROMPT,
                "model": MAX_MODEL,
                "runs": MAX_RUNS_LIMIT,
            },
            "cron_presets": [
                {"label": "每小时整点", "cron": "0 * * * *"},
                {"label": "每天 01:00", "cron": "0 1 * * *"},
                {"label": "工作日 09:00", "cron": "0 9 * * 1-5"},
                {"label": "每周一 01:00", "cron": "0 1 * * 1"},
                {"label": "每月 1 日 01:00", "cron": "0 1 1 * *"},
            ],
        }

    def scheduler_status(self, ctx: Any) -> dict[str, Any]:
        """# 调度器状态（供 API/页面展示）。Scheduler status for API/page."""
        scheduler = self._scheduler(ctx)
        if scheduler is None:
            state_file = _h2(ctx) / "automations" / "scheduler.json"
            persisted = _read_json(state_file, {})
            return {
                "running": False,
                "pid": 0,
                "active_count": 0,
                "active": [],
                "stop_requested": False,
                "lock_held": False,
                "persisted": persisted,
                "note": "调度器尚未初始化",
            }
        data = scheduler.status(ctx)
        data["persisted"] = _read_json(_h2(ctx) / "automations" / "scheduler.json", {})
        return data
