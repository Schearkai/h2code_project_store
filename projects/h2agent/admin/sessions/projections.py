"""
# h2agent 会话索引与事件投影 / h2agent session index and event projections

ProjectionsMixin：会话创建/列表/详情/更新、事件读取与分页入口、子代理会话详情与继续发消息；数据由
store 的 sessions/session_events 与 DSH 日志提供。
ProjectionsMixin: create/list/detail/update sessions, event reads/page entry, subagent session
detail and continuation; backed by store sessions/session_events and DSH logs.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
from typing import Any

from .common import _pkg


class ProjectionsMixin:
    """# 会话索引、事件投影与子代理视图。Session index, event projections and subagent views."""

    # ---------- sessions ----------
    def create(self, ctx: Any, user: str, role: str, payload: dict[str, Any]) -> dict[str, Any]:
        """# 新建会话（校验工作区/模式/权限；记住用户默认值）。Create a session."""
        payload = payload if isinstance(payload, dict) else {}
        home = self._home(ctx)
        home.ensure_user(ctx, user, role)
        llm_cfg = self._llm(ctx).load(ctx, user)
        workspaces = self._workspaces(ctx)
        ws = workspaces.resolve(ctx, user, role, str(payload.get("workspace_id") or "") or None)
        prefs = home.user_settings(ctx, user)
        requested = payload.get("preset")
        preset = str(requested or prefs["default_preset"])
        available = list(_pkg().available_presets(ctx, user, role))
        if preset not in available:
            if requested:
                if preset in _pkg().PRESETS:
                    if preset in _pkg().SYSTEM_ONLY_PRESETS and role != "system":
                        raise ValueError(
                            "ptc 模式仅 system 角色可用（非 system 的 run_code 受 workspace-only 护栏限制）"
                        )
                    raise ValueError("unknown preset")
                raise ValueError("未知或当前不可用的模式：" + preset)
            preset = "standard"
        permission = str(
            payload.get("permission") or home.user_settings(ctx, user)["default_permission"]
        )
        if permission not in _pkg().PERMISSIONS:
            raise ValueError("unknown permission preset")
        model = str(payload.get("model") or llm_cfg["model"] or "deepseek-flash").strip()[:120]
        reasoning = str(payload.get("reasoning") or llm_cfg["reasoning"] or "off").strip()
        if reasoning not in _pkg().REASONING:
            raise ValueError("unknown reasoning level")
        requested_team = payload.get("team")
        if requested_team is not None:
            team = 1 if bool(requested_team) else 0
        else:
            team = 1 if bool(prefs.get("default_team")) else 0
        # Remember the user's explicit choices as defaults for future new sessions.
        if payload.get("model") or payload.get("reasoning"):
            try:
                self._llm(ctx).save(ctx, user, {"model": model, "reasoning": reasoning}, role)
            except Exception:  # noqa: BLE001 - remembering defaults is best-effort
                pass
        remember: dict[str, Any] = {}
        # 内部/API 专用会话可传 remember_defaults=False：只创建会话，不改写用户默认模式/权限/团队/工作区。
        if payload.get("remember_defaults") is not False:
            if payload.get("preset"):
                remember["default_preset"] = preset
            if payload.get("permission"):
                remember["default_permission"] = permission
            if requested_team is not None:
                remember["default_team"] = bool(requested_team)
            if payload.get("workspace_id"):
                remember["default_workspace_id"] = ws["id"]
            if remember:
                home.save_user_settings(ctx, user, remember)
        sid = _pkg()._sid()
        now = _pkg()._store(ctx).now()
        title = _pkg()._title_from(str(payload.get("title") or ""))
        _pkg()._store(ctx).execute(
            ctx,
            "INSERT INTO sessions(id, owner, workspace_id, workspace_path, preset, permission, "
            "provider, model, reasoning, team, title, status, archived, core_grant, created_at, "
            "updated_at, last_event_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                sid,
                user,
                ws["id"],
                ws["path"],
                preset,
                permission,
                llm_cfg["provider"],
                model,
                reasoning,
                team,
                title,
                "idle",
                0,
                0,
                now,
                now,
                0.0,
            ),
        )
        _pkg()._store(ctx).audit(
            ctx,
            user,
            role,
            "session.create",
            sid,
            workspace=ws["path"],
            preset=preset,
            permission=permission,
            model=model,
            reasoning=reasoning,
        )
        row = self._row(ctx, user, sid)
        return {"ok": True, "session": self.public(row)}

    def branch(self, ctx: Any, user: str, role: str, payload: dict[str, Any]) -> dict[str, Any]:
        """# 从本人会话分支新会话：复制事件到指定/最新位置，并写入一次性分支上下文。Branch session."""
        source_id = str(payload.get("id") or "")
        source = self._row(ctx, user, source_id)
        store = _pkg()._store(ctx)
        rows = store.query(
            ctx,
            "SELECT seq,type,data,time FROM session_events WHERE session_id=? ORDER BY seq",
            (source_id,),
        )
        if not rows:
            raise ValueError("会话还没有可分支的内容")
        until_raw = payload.get("until_seq")
        if until_raw not in (None, ""):
            try:
                until = int(until_raw)
            except (TypeError, ValueError):
                raise ValueError("until_seq 无效") from None
            if until <= 0:
                raise ValueError("until_seq 无效")
            rows = [row for row in rows if int(row["seq"]) <= until]
            if not rows:
                raise ValueError("until_seq 超出会话事件范围")
        max_seq = int(rows[-1]["seq"])
        branches_mod = ctx.module.load_module("h2agent/admin/branches")
        raw_title = str(source.get("title") or "新会话").strip()
        while raw_title.startswith(branches_mod.TITLE_PREFIX):
            raw_title = raw_title[len(branches_mod.TITLE_PREFIX) :].strip()
        title_base = raw_title[:36] or "新会话"
        title = branches_mod.TITLE_PREFIX + title_base
        created = self.create(
            ctx, user, role, {"title": title, "workspace_id": source.get("workspace_id") or ""}
        )
        new_id = str((created.get("session") or {}).get("id") or "")
        if not new_id:
            raise ValueError("分支会话创建失败")
        stamp = store.now()
        store.execute(
            ctx,
            "UPDATE sessions SET preset = ?, permission = ?, model = ?, reasoning = ?, team = ?, "
            "provider = ?, updated_at = ? WHERE id = ?",
            (
                source.get("preset"),
                source.get("permission"),
                source.get("model"),
                source.get("reasoning"),
                1 if source.get("team") else 0,
                source.get("provider"),
                stamp,
                new_id,
            ),
        )
        copied = store.copy_events(ctx, new_id, rows)
        transcript = branches_mod.transcript_from_events(rows)
        branches_mod.write_context(
            ctx,
            user,
            self._home(ctx),
            new_id,
            source_id,
            title_base,
            max_seq,
            transcript,
        )
        store.audit(
            ctx,
            user,
            role,
            "session.branch",
            new_id,
            source_session_id=source_id,
            until_seq=max_seq,
            copied_events=copied,
        )
        row = self._row(ctx, user, new_id)
        return {
            "ok": True,
            "session": self.public(row),
            "source_session_id": source_id,
            "until_seq": max_seq,
            "copied_events": copied,
        }

    def _profile_marker(self, ctx: Any, user: str) -> dict[str, Any]:
        """# 读 profile 初始化标记。Read the profile marker."""
        marker = self._home(ctx).profile_marker_path(ctx, user)
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except OSError, ValueError:
            return {}

    def list(self, ctx: Any, user: str, *, archived: bool = False) -> list[dict[str, Any]]:
        """# 列出本人会话（按更新时间倒序，可按归档过滤）。List own sessions."""
        rows = (
            _pkg()
            ._store(ctx)
            .query(
                ctx,
                "SELECT * FROM sessions WHERE owner = ? AND archived = ? ORDER BY updated_at DESC",
                (user, 1 if archived else 0),
            )
        )
        return [self.public(row) for row in rows]

    def detail(self, ctx: Any, user: str, session_id: str) -> dict[str, Any]:
        """# 会话详情 + 最近事件（最多 2000 条，保留最新）。Session detail + newest events."""
        row = self._row(ctx, user, session_id)
        data = self.initial(ctx, user, session_id, limit=2000)
        return {
            "ok": True,
            "session": self.public(row),
            "events": data["events"],
            "events_total": data["events_total"],
            "events_truncated": data["events_truncated"],
            "events_first_seq": data["events_first_seq"],
            "has_earlier": data["has_earlier"],
            "approvals": self.pending_approvals(ctx, user, session_id),
            "questions": self.pending_questions(ctx, user, session_id),
        }

    def initial(
        self,
        ctx: Any,
        user: str,
        session_id: str,
        limit: int = 800,
        before: int | None = None,
    ) -> dict[str, Any]:
        """# 打开会话/向前翻页：返回最近 N 条事件与是否还有更早。Newest events page."""
        row = self._row(ctx, user, session_id)
        store = _pkg()._store(ctx)
        page_limit = max(1, min(limit, 2000))
        events = store.events_tail(ctx, session_id, page_limit, before=before)
        total = store.count_events(ctx, session_id)
        first_seq = events[0]["seq"] if events else 0
        has_earlier = bool(events) and first_seq > 1
        outline = self.turn_outline(ctx, user, session_id)
        return {
            "ok": True,
            "session": self.public(row),
            "events": events,
            "events_total": total,
            "events_truncated": total > len(events),
            "events_first_seq": first_seq,
            "has_earlier": has_earlier,
            "paging": "events",
            "turns": outline,
            "turn_total": len(outline),
            "pending_approvals": self.pending_approvals(ctx, user, session_id),
            "pending_questions": self.pending_questions(ctx, user, session_id),
        }

    def update(self, ctx: Any, user: str, role: str, payload: dict[str, Any]) -> dict[str, Any]:
        """# 重命名 / 归档 / 恢复 / 修改权限与模型（仅本人）。Update a session."""
        session_id = str(payload.get("id") or "")
        row = self._row(ctx, user, session_id)
        updates: list[str] = []
        params: list[Any] = []
        if "title" in payload:
            title = _pkg()._title_from(str(payload.get("title") or ""))
            updates.append("title = ?")
            params.append(title)
        if "archived" in payload:
            updates.append("archived = ?")
            params.append(1 if payload.get("archived") else 0)
        remembered: dict[str, Any] = {}
        if "permission" in payload:
            permission = str(payload.get("permission") or "")
            if permission not in _pkg().PERMISSIONS:
                raise ValueError("unknown permission preset")
            updates.append("permission = ?")
            params.append(permission)
            if payload.get("remember") is not False:
                remembered["default_permission"] = permission
        if "model" in payload or "reasoning" in payload:
            model = str(payload.get("model") or row["model"])[:120]
            reasoning = str(payload.get("reasoning") or row["reasoning"])
            if reasoning not in _pkg().REASONING:
                raise ValueError("unknown reasoning level")
            updates.append("model = ?")
            params.append(model)
            updates.append("reasoning = ?")
            params.append(reasoning)
            if payload.get("remember") is not False:
                try:
                    self._llm(ctx).save(ctx, user, {"model": model, "reasoning": reasoning}, role)
                except Exception:  # noqa: BLE001 - best-effort default memory
                    pass
        if "team" in payload:
            updates.append("team = ?")
            params.append(1 if payload.get("team") else 0)
            if payload.get("remember") is not False:
                remembered["default_team"] = bool(payload.get("team"))
        if updates:
            updates.append("updated_at = ?")
            params.append(_pkg()._store(ctx).now())
            params.append(session_id)
            _pkg()._store(ctx).execute(
                ctx, f"UPDATE sessions SET {', '.join(updates)} WHERE id = ?", params
            )
            if "archived" in payload:
                _pkg()._store(ctx).audit(
                    ctx,
                    user,
                    role,
                    "session.archive" if payload.get("archived") else "session.restore",
                    session_id,
                )
        if remembered and payload.get("remember") is not False:
            try:
                home = self._home(ctx)
                home.save_user_settings(ctx, user, remembered)
                home.write_guard_config(ctx, user, role)
            except Exception:  # noqa: BLE001 - remembering defaults is best-effort
                pass
        row = self._row(ctx, user, session_id)
        return {"ok": True, "session": self.public(row)}

    # ---------- events ----------
    def append_event(
        self, ctx: Any, session_id: str, event_type: str, data: dict[str, Any] | None = None
    ) -> int:
        """# 追加会话事件。Append a session event."""
        return _pkg()._store(ctx).append_event(ctx, session_id, event_type, data)

    def events(
        self,
        ctx: Any,
        user: str,
        session_id: str,
        after: int = 0,
        limit: int = 500,
        before: int | None = None,
    ) -> dict[str, Any]:
        """# 轮询事件（仅本人）；after 取后续，before 取更早一页。Poll or page events."""
        row = self._row(ctx, user, session_id)
        if before is not None:
            page = self.initial(ctx, user, session_id, limit=limit, before=before)
            return {
                "ok": True,
                "session": self.public(row),
                "events": page["events"],
                "events_total": page["events_total"],
                "events_truncated": page["events_truncated"],
                "events_first_seq": page["events_first_seq"],
                "has_earlier": page["has_earlier"],
                "pending_approvals": page["pending_approvals"],
                "pending_questions": page["pending_questions"],
            }
        events = (
            _pkg()
            ._store(ctx)
            .events_since(ctx, session_id, max(0, after), max(1, min(limit, 1000)))
        )
        return {
            "ok": True,
            "session": self.public(row),
            "events": events,
            "pending_approvals": self.pending_approvals(ctx, user, session_id),
            "pending_questions": self.pending_questions(ctx, user, session_id),
        }

    # ---------- subagents ----------
    def agent_detail(self, ctx: Any, user: str, session_id: str, agent_id: str) -> dict[str, Any]:
        """# 子代理会话详情（transcript/模式/可继续标记）。Subagent session detail."""
        self._row(ctx, user, session_id)
        agents = ctx.module.load("h2agent/admin/agents", class_name="AgentService", singleton=True)
        return agents.detail(ctx, user, session_id, agent_id)

    def agent_message(
        self, ctx: Any, user: str, role: str, session_id: str, agent_id: str, text: str
    ) -> dict[str, Any]:
        """# 给可复用子代理继续发消息（一次性/未知模式拒绝）。Prompt a continuable subagent."""
        self._row(ctx, user, session_id)
        agents = ctx.module.load("h2agent/admin/agents", class_name="AgentService", singleton=True)
        return agents.message(ctx, user, role, session_id, agent_id, text)
