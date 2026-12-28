"""
# h2agent 插件 API / h2agent plugins API

GET /api/plugins：当前用户可见的插件/集成、MCP 服务器、工具目录、共享技能与启用状态；
目录只读；profile 未初始化时启动后台 prepare_profile，不在 GET 内同步跑 pnpm/插件同步。
POST /api/plugins：下载/安装/更新/上传/初始化/切换、官方插件安装等慢动作进入后台任务，立即返回
{ok,queued,job}；官方插件列表/README（official_list/official_readme）同步拉取但转到线程；用
action=job_status|job_list 轮询；其余写操作同源校验、按用户隔离、no-store。
GET /api/plugins: per-user catalog; catalog reads start background profile prep when needed.
POST: slow plugin/profile actions run as background jobs (job_status/job_list); official_list and
official_readme fetch in a worker thread; other writes are same-origin, per-user, no-store.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import asyncio
from typing import Any

from h2code.error import H2Error


async def handler(ctx: Any, request: Any) -> Any:
    """# 处理 /api/plugins。Handle /api/plugins."""
    if request.method not in {"GET", "HEAD", "POST"}:
        raise H2Error("H2-7006", "Method not allowed", context={"method": request.method})
    http_util = ctx.module.load_module("h2agent/admin/http_util")
    try:
        user, role, _profile = http_util.require_actor(ctx, request)
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        plugins = ctx.module.load_module("h2agent/admin/plugins")
        home.ensure_user(ctx, user, role)
        if request.method in {"GET", "HEAD"}:
            return http_util.ok(plugins.catalog(ctx, user, role))
        if not http_util.same_origin(request):
            return http_util.fail(http_util.H2_FORBIDDEN, "跨站请求被拒绝", 403)
        body = request.json()
        if not isinstance(body, dict):
            raise ValueError("invalid payload")
        action = str(body.get("action") or "")
        jobs_mod = ctx.module.load_module("h2agent/admin/plugin_jobs")
        if action == "job_list":
            jobs = jobs_mod.list_jobs(user, active_only=bool(body.get("active")))
            return http_util.ok({"jobs": jobs})
        if action == "job_status":
            job = jobs_mod.status(user, str(body.get("id") or ""))
            return http_util.ok({"job": job})
        if action == "official_list":
            # 官方列表需要访问官网 API，放到线程避免阻塞事件循环；失败由 translate 转明确业务错误。
            official = ctx.module.load_module("h2agent/admin/official_plugins")
            result = await asyncio.to_thread(official.list_plugins, ctx)
            return http_util.ok(result)
        if action == "official_readme":
            # 由后端代理拉取官网 README 避免浏览器跨域；仅审批通过条目，失败转明确业务错误。
            official = ctx.module.load_module("h2agent/admin/official_plugins")
            result = await asyncio.to_thread(official.readme, ctx, str(body.get("id") or ""))
            return http_util.ok(result)
        if action in jobs_mod.BACKGROUND_ACTIONS:
            # 下载/安装/更新/官方插件安装/profile 初始化可能跑 pnpm 或网络；入队后立即返回并轮询。
            job = jobs_mod.submit(ctx, user, role, action, body)
            return http_util.ok({"queued": True, "job": job})
        if action == "cua_status":
            # CUA 权限检测可能启动一次短生命周期的 cua-mcp；别阻塞事件循环。
            result = await asyncio.to_thread(plugins.cua_status, ctx, user, role)
            return http_util.ok(result)
        if action == "toggle_mcp":
            enabled = bool(body.get("enabled"))
            return http_util.ok(plugins.toggle_mcp(ctx, user, role, enabled))
        if action == "toggle_skill":
            name = str(body.get("name") or "")
            enabled = bool(body.get("enabled"))
            return http_util.ok(plugins.toggle_skill(ctx, user, role, name, enabled))
        if action == "market_search":
            # 索引较大且需要网络拉取，放到线程避免阻塞 h2code 事件循环。
            market = ctx.module.load_module("h2agent/admin/market")
            result = await asyncio.to_thread(market.search, ctx, user, role, body)
            return http_util.ok(result)
        if action == "add_market_source":
            market = ctx.module.load_module("h2agent/admin/market")
            return http_util.ok(market.add_source(ctx, user, role, body))
        if action == "remove_market_source":
            market = ctx.module.load_module("h2agent/admin/market")
            sid = str(body.get("source_id") or "")
            return http_util.ok(market.remove_source(ctx, user, role, sid))
        if action == "reset_market_sources":
            market = ctx.module.load_module("h2agent/admin/market")
            return http_util.ok(market.reset_sources(ctx, user, role))
        if action == "inspect_source":
            spec = str(body.get("spec") or "")
            result = await asyncio.to_thread(plugins.inspect_source, ctx, user, role, spec)
            return http_util.ok(result)
        if action == "toggle_tool":
            name = str(body.get("name") or "")
            enabled = bool(body.get("enabled"))
            return http_util.ok(plugins.toggle_tool(ctx, user, role, name, enabled))
        if action == "remove_plugin":
            return http_util.ok(plugins.remove_plugin(ctx, user, role, str(body.get("name") or "")))
        if action == "add_mcp":
            return http_util.ok(plugins.add_mcp(ctx, user, role, body))
        if action == "remove_mcp":
            return http_util.ok(plugins.remove_mcp(ctx, user, role, str(body.get("name") or "")))
        if action == "toggle_mcp_custom":
            return http_util.ok(
                plugins.toggle_mcp_custom(
                    ctx, user, role, str(body.get("name") or ""), bool(body.get("enabled"))
                )
            )
        if action == "toggle_plugin_resource":
            return http_util.ok(
                plugins.toggle_plugin_resource(
                    ctx,
                    user,
                    role,
                    str(body.get("name") or ""),
                    str(body.get("kind") or ""),
                    str(body.get("id") or ""),
                    bool(body.get("enabled")),
                )
            )
        if action == "save_plugin_config":
            return http_util.ok(
                plugins.set_plugin_config(
                    ctx,
                    user,
                    role,
                    str(body.get("name") or ""),
                    body.get("values"),
                    body.get("clear"),
                )
            )
        if action == "refresh":
            home.ensure_user(ctx, user, role)
            return http_util.ok(plugins.catalog(ctx, user, role))
        raise ValueError("unknown action")
    except H2Error:
        raise
    except PermissionError as exc:
        return http_util.fail(http_util.H2_FORBIDDEN, str(exc), 403)
    except Exception as exc:  # noqa: BLE001 - API boundary
        return http_util.translate(ctx, exc, action="plugins")
