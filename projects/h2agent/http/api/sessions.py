"""
# h2agent 会话 API / h2agent sessions API

GET /api/sessions：本人会话列表（?archived=1）；GET /api/sessions?id=&after=：会话详情 + 增量事件 +
待决审批/提问；GET ?id=&agent= 查看子代理会话（一次性只读/可复用可继续）；POST /api/sessions：
action=create|update|delete|message|stop|agent_message。所有操作按 owner 校验、写操作同源校验、
no-store；message 会记住模型/推理默认值并启动后台运行。
GET /api/sessions: own session list (?archived=1); GET /api/sessions?id=&after=: detail +
incremental events + pending approvals/questions; GET ?id=&agent=: subagent session transcript
(one-shot read-only / continuable); POST /api/sessions: create|update|delete|message|stop|
agent_message. Owner enforced, same-origin writes, no-store; message remembers model/reasoning
defaults and starts a run.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from h2code.error import H2Error


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/sessions。Handle /api/sessions."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        sessions = ctx.module.load(
            "h2agent/admin/sessions", class_name="SessionService", singleton=True
        )
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_user(ctx, user, role)
        bridge = ctx.module.load("h2agent/admin/bridge", class_name="Bridge", singleton=True)
        if request.method in {"GET", "HEAD"}:
            sid = str((request.query or {}).get("id") or "")
            if sid:

                def with_queue(payload: Any, include_context: bool = False) -> Any:
                    """# 附带队列、自动续跑、上下文构成与实时输出。Attach queue/resume/context/live."""
                    if isinstance(payload, dict):
                        payload["queued_messages"] = bridge.queue_state(sid)
                        try:
                            resume_info = bridge.auto_resume_state(ctx, sid)
                            if resume_info:
                                payload["auto_resume"] = resume_info
                        except Exception:  # noqa: BLE001 - best-effort
                            pass
                        try:
                            timing = bridge.run_timing(sid)
                            if timing:
                                payload["run_timing"] = timing
                        except Exception:  # noqa: BLE001 - best-effort
                            pass
                        try:
                            payload["live"] = bridge.live_stream(user, sid)
                        except Exception:  # noqa: BLE001 - live stream is best-effort
                            payload["live"] = None
                        # 初始页/较早页总是带完整历史的上下文元数据；增量轮询仅在新到事件
                        # 含上下文元事件时附带，避免每次轮询扫历史。
                        if not include_context and isinstance(payload.get("events"), list):
                            include_context = any(
                                str(ev.get("type") or "")
                                in {"system.message", "request.header", "request.context"}
                                for ev in payload["events"]
                            )
                        if include_context:
                            try:
                                payload["context"] = sessions.context_summary(ctx, user, sid)
                            except Exception:  # noqa: BLE001 - summary is best-effort
                                pass
                    return payload

                query = request.query or {}
                agent_id = str(query.get("agent") or "").strip()
                if agent_id:
                    return http_util.ok(sessions.agent_detail(ctx, user, sid, agent_id))
                after_raw = str(query.get("after") or "0")
                try:
                    after = max(0, int(after_raw))
                except ValueError:
                    after = 0
                before_raw = query.get("before")
                paging_turns = str(query.get("paging") or "").lower() in {"turns", "turn"}
                try:
                    turn_window = max(1, min(int(str(query.get("turns") or "8")), 40))
                except ValueError:
                    turn_window = 8
                limit_raw = str(query.get("limit") or "800")
                try:
                    page_limit = max(1, min(int(limit_raw), 2000))
                except ValueError:
                    page_limit = 800
                before: int | None = None
                if before_raw is not None and str(before_raw) != "":
                    try:
                        before = max(0, int(str(before_raw)))
                    except ValueError:
                        raise ValueError("invalid before cursor") from None
                if before is not None:
                    if paging_turns:
                        return http_util.ok(
                            with_queue(
                                sessions.turn_page(
                                    ctx, user, sid, before=before, turns=turn_window
                                ),
                                include_context=True,
                            )
                        )
                    return http_util.ok(
                        with_queue(
                            sessions.initial(ctx, user, sid, limit=page_limit, before=before),
                            include_context=True,
                        )
                    )
                # after=0 without explicit cursor: return the newest page so long sessions
                # never hide their latest events; paging=turns returns latest N turns.
                if after == 0:
                    if paging_turns:
                        return http_util.ok(
                            with_queue(
                                sessions.turn_page(ctx, user, sid, turns=turn_window),
                                include_context=True,
                            )
                        )
                    return http_util.ok(
                        with_queue(
                            sessions.initial(ctx, user, sid, limit=page_limit), include_context=True
                        )
                    )
                row = sessions._row(ctx, user, sid)
                return http_util.ok(
                    with_queue(
                        {
                            "session": sessions.public(row),
                            "events": sessions.events(
                                ctx, user, sid, after=after, limit=page_limit
                            )["events"],
                            "pending_approvals": sessions.pending_approvals(ctx, user, sid),
                            "pending_questions": sessions.pending_questions(ctx, user, sid),
                        }
                    )
                )
            archived = str((request.query or {}).get("archived") or "") in {"1", "true", "yes"}
            return http_util.ok({"sessions": sessions.list(ctx, user, archived=archived)})
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        action = str(body.get("action") or "")
        if action == "warm":
            # 预启动当前/默认泳道；网络与 SDK 启动在后台线程进行，避免阻塞事件循环。
            try:
                result = await asyncio.to_thread(bridge.warm_lane, ctx, user, role, body)
            except Exception as exc:  # noqa: BLE001 - prewarm is best-effort
                result = {"ok": True, "warmed": False, "reason": "warm: " + str(exc)[:160]}
            return http_util.ok(result)
        if action == "create":
            return http_util.ok(sessions.create(ctx, user, role, body))
        if action == "update":
            return http_util.ok(sessions.update(ctx, user, role, body))
        if action == "delete":
            sid = str(body.get("id") or "")
            return http_util.ok(sessions.delete(ctx, user, role, sid))
        if action == "branch":
            return http_util.ok(sessions.branch(ctx, user, role, body))
        if action == "message":
            sid = str(body.get("id") or "")
            sessions._row(ctx, user, sid)
            text = str(body.get("text") or "")
            if re.match(r"^\s*/(?:ingest|remember-doc|memory-ingest)\s+", text):
                memory = ctx.module.load_module("h2agent/admin/memory")
                if not memory.feature_enabled(ctx, user):
                    return http_util.fail(
                        http_util.H2_FORBIDDEN, "记忆插件未启用，请先开启 memory", 403
                    )
                paths = memory.documents.paths_from_message(text)
                result = await asyncio.to_thread(memory.ingest_documents, ctx, user, role, paths)
                store = ctx.module.load_module("h2agent/admin/store")
                store.append_event(ctx, sid, "user.message", {"text": text})
                docs = result.get("documents") or []
                note = "已写入文档记忆：" + str(len(docs)) + " 篇"
                if result.get("errors"):
                    note += (
                        "；"
                        + str(len(result["errors"]))
                        + " 个错误："
                        + str(result["errors"][0])[:120]
                    )
                store.append_event(ctx, sid, "assistant.message", {"text": note})
                return http_util.ok(
                    {
                        "ok": True,
                        "command": "ingest",
                        "session_id": sid,
                        "ingest": result,
                        "reply": note,
                    }
                )
            patch: dict[str, Any] = {"id": sid}
            for key in ("permission", "model", "reasoning", "team"):
                if key in body:
                    patch[key] = body[key]
            if len(patch) > 1:
                sessions.update(ctx, user, role, patch)
            try:
                result = bridge.start_run(ctx, user, role, sid, body)
            except ValueError as exc:
                if "正在运行" not in str(exc):
                    raise
                result = bridge.enqueue_run(ctx, user, role, sid, body)
                bridge._kick_queue(ctx, user, role, sid)
            return http_util.ok(result)
        if action == "stop":
            sid = str(body.get("id") or "")
            row = sessions._row(ctx, user, sid)
            result = bridge.stop_session(ctx, user, sid, reason="user")
            automation = False
            try:
                store_mod = ctx.module.load_module("h2agent/admin/store")
                automation = bool(
                    store_mod.query_one(
                        ctx,
                        "SELECT id FROM automation_runs WHERE session_id = ? LIMIT 1",
                        (sid,),
                    )
                )
                if not automation:
                    automation = bool(
                        store_mod.query_one(
                            ctx,
                            "SELECT id FROM automations WHERE session_id = ? LIMIT 1",
                            (sid,),
                        )
                    )
            except Exception:  # noqa: BLE001 - automation lookup must not break stop
                automation = False
            try:
                ctx.module.load_module("h2agent/admin/feature_hooks").on_session_end(
                    ctx, user, sid, reason="stop", automation=automation
                )
            except Exception:  # noqa: BLE001 - hooks must not break stop
                pass
            try:
                files_mod = ctx.module.load_module("h2agent/admin/files")
                result["tmp_cleanup"] = files_mod.cleanup_tmp_workspace(
                    ctx, user, row.get("workspace_path"), reason="session_stop"
                )
            except Exception:  # noqa: BLE001 - cleanup must not break stop
                pass
            return http_util.ok(result)
        if action in {"steer", "queue_steer"}:
            sid = str(body.get("id") or "")
            sessions._row(ctx, user, sid)
            if action == "steer":
                patch = {"id": sid}
                for key in ("permission", "model", "reasoning", "team"):
                    if key in body:
                        patch[key] = body[key]
                if len(patch) > 1:
                    sessions.update(ctx, user, role, patch)
                result = bridge.steer_run(ctx, user, role, sid, body)
            else:
                qid = str(body.get("queue_id") or "")
                result = bridge.steer_run(ctx, user, role, sid, queue_id=qid)
            return http_util.ok(result)
        if action == "queue_remove":
            sid = str(body.get("id") or "")
            sessions._row(ctx, user, sid)
            return http_util.ok(bridge.remove_queued(sid, str(body.get("queue_id") or "")))
        if action == "agent_message":
            sid = str(body.get("id") or "")
            agent_id = str(body.get("agent") or "")
            delivery = str(body.get("delivery") or "queue").strip().lower()
            if delivery not in {"queue", "steer"}:
                raise ValueError("delivery 必须是 queue 或 steer")
            sessions._row(ctx, user, sid)
            agents = ctx.module.load(
                "h2agent/admin/agents", class_name="AgentService", singleton=True
            )
            return http_util.ok(
                agents.message(
                    ctx,
                    user,
                    role,
                    sid,
                    agent_id,
                    str(body.get("text") or ""),
                    delivery=delivery,
                )
            )
        if action == "events":
            sid = str(body.get("id") or "")
            after = int(body.get("after") or 0)
            before_raw = body.get("before")
            before = int(before_raw) if before_raw not in (None, "") else None
            limit = int(body.get("limit") or 500)
            return http_util.ok(
                sessions.events(ctx, user, sid, after=after, limit=limit, before=before)
            )
        raise ValueError("unknown action")
    except H2Error:
        raise
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="sessions")
