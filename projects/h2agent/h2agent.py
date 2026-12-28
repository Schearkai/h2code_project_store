"""
# h2agent 项目入口 / h2agent project entry

h2agent 是独立项目（默认 HTTP 0.0.0.0:5890），以 DeepSeek Harness SDK 为引擎，提供按用户隔离的
工作区/会话/模型配置、4 安全级别、h2code 开发工具、浏览器与自动化；页面与 API 复用 sys 账号体系
与统一 UI。入口只声明 HTTP 服务器并触发生命周期钩子：启动时初始化 .h2（目录/数据库/技能/守卫/rm
shim）、清理遗留运行态并启动内置自动化调度器（cron）；停止时先停调度器（不启新任务）再关闭 DSH
harness 与后台线程。地址可用 H2CODE_H2AGENT_HOST / H2CODE_H2AGENT_PORT 覆盖（测试用 127.0.0.1 +
端口 0）。
h2agent is a standalone project (default HTTP 0.0.0.0:5890) powered by the DeepSeek Harness SDK:
per-user workspaces/sessions/models, four permission levels, h2code dev tooling, browser and
automation; pages/APIs reuse sys accounts and the unified UI. The entry only declares the HTTP
server and lifecycle hooks: on start it initializes .h2 (dirs/DB/skills/guard/rm shim), clears
stale runtime state and starts the built-in automation scheduler (cron); on stop it stops the
scheduler (no new runs) before closing DSH harnesses and background threads. Bind/port overrides:
H2CODE_H2AGENT_HOST / H2CODE_H2AGENT_PORT (tests use 127.0.0.1 + port 0).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
from typing import Any

from h2code.server import HttpServer

DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 5890


def _binding() -> tuple[str, int]:
    """# 解析 h2agent 监听地址（默认 0.0.0.0:5890）。Resolve h2agent bind host/port."""
    host = os.environ.get("H2CODE_H2AGENT_HOST", DEFAULT_HOST).strip() or DEFAULT_HOST
    raw = os.environ.get("H2CODE_H2AGENT_PORT", str(DEFAULT_PORT)).strip()
    try:
        port = int(raw)
    except ValueError as exc:
        raise ValueError(
            "H2CODE_H2AGENT_PORT/default port must be an integer in [0, 65535]"
        ) from exc
    if not 0 <= port <= 65535:
        raise ValueError("H2CODE_H2AGENT_PORT/default port must be an integer in [0, 65535]")
    return host, port


class H2Agent:
    """# h2agent 项目入口（默认 0.0.0.0:5890）。h2agent project entry (default 0.0.0.0:5890)."""

    def __init__(self, ctx: Any, **kwargs: Any) -> None:
        """# 激活入口（声明 HTTP 服务器）。Activate entry (declare the HTTP server)."""
        self.ctx = ctx
        self.args = dict(kwargs)
        self.host, self.port = _binding()
        self.servers: list[Any] = [
            HttpServer(
                "http",
                host=self.host,
                port=self.port,
                root="http",
                static="/static/",
                # 大插件 zip（如含 BGE 模型的 h2agent-memory）以 JSON base64 上传：放宽请求体上限。
                max_body_bytes=512 * 1024 * 1024,
            ),
        ]

    def on_start(self) -> None:
        """# 启动钩子：初始化 .h2 与本地运行态（失败不阻断页面启动，由健康页提示）。Start hook."""
        self.ctx.log.info("h2agent starting", host=self.host, port=self.port)
        try:
            home = self.ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
            home.ensure(self.ctx)
        except Exception as exc:  # noqa: BLE001 - startup diagnostics must not kill the UI
            self.ctx.log.error(
                "h2agent home init failed", error=type(exc).__name__, detail=str(exc)[:300]
            )
        try:
            files_mod = self.ctx.module.load_module("h2agent/admin/files")
            files_mod.start_sweeper(self.ctx)
        except Exception as exc:  # noqa: BLE001 - temp sweeper is best effort
            self.ctx.log.warning("h2agent temp sweeper skipped", error=type(exc).__name__)
        try:
            bridge = self.ctx.module.load(
                "h2agent/admin/bridge", class_name="Bridge", singleton=True
            )
            bridge.recover(self.ctx)
        except Exception as exc:  # noqa: BLE001 - bridge recovers lazily
            self.ctx.log.warning(
                "h2agent bridge recover skipped",
                error=type(exc).__name__,
                detail=str(exc)[:200],
            )
            self.ctx.log.error(
                "h2agent bridge unavailable; agent/session APIs will fail: ensure runtime runs "
                "with repo .venv (.venv/bin/python init.py; init.py auto re-execs) and "
                "deepseek_harness is installed",
                error=type(exc).__name__,
                detail=str(exc)[:200],
            )
        try:
            scheduler = self.ctx.module.load(
                "h2agent/admin/automation", class_name="CronScheduler", singleton=True
            )
            status = scheduler.start(self.ctx)
            if status.get("running"):
                self.ctx.log.info(
                    "h2agent automation scheduler started",
                    recovered_interrupted=status.get("recovered_interrupted", 0),
                    recovered_skipped=status.get("recovered_skipped", 0),
                )
            else:
                self.ctx.log.warning(
                    "h2agent automation scheduler not running",
                    error=str(status.get("last_error") or "")[:300],
                )
        except Exception as exc:  # noqa: BLE001 - scheduler failure must not kill the UI
            self.ctx.log.warning(
                "h2agent automation scheduler skipped",
                error=type(exc).__name__,
                detail=str(exc)[:300],
            )
        try:
            auto_mod = self.ctx.module.load_module("h2agent/admin/automation")
            repaired = auto_mod.todo_sync.repair_recent(self.ctx)
            if repaired.get("repaired"):
                self.ctx.log.info(
                    "h2agent automation todo repaired",
                    sessions=len(repaired["repaired"]),
                )
        except Exception as exc:  # noqa: BLE001 - todo repair must not block startup
            self.ctx.log.warning(
                "h2agent automation todo repair skipped",
                error=type(exc).__name__,
                detail=str(exc)[:200],
            )
        try:
            longrun = self.ctx.module.load_module("h2agent/admin/longrun")
            lr_status = longrun.get_scheduler(self.ctx).start(self.ctx)
            self.ctx.log.info(
                "h2agent long-run scheduler started",
                running=bool(lr_status.get("running")),
                active_waits=lr_status.get("active_waits", 0),
                live_tasks=lr_status.get("live_tasks", 0),
            )
        except Exception as exc:  # noqa: BLE001 - long-run scheduler must not kill the UI
            self.ctx.log.warning(
                "h2agent long-run scheduler skipped",
                error=type(exc).__name__,
                detail=str(exc)[:300],
            )
        try:
            migrated = self.ctx.module.load_module(
                "h2agent/admin/feature_plugins"
            ).migrate(self.ctx)
            if migrated.get("synced"):
                self.ctx.log.info(
                    "h2agent learning profiles migrated",
                    users=migrated.get("users", 0),
                    synced=migrated.get("synced", 0),
                )
        except Exception as exc:  # noqa: BLE001 - migration must not block startup
            self.ctx.log.warning(
                "h2agent learning profile migration skipped",
                error=type(exc).__name__,
                detail=str(exc)[:300],
            )
        try:
            status = self.ctx.module.load_module(
                "h2agent/admin/feature_hooks"
            ).startup(self.ctx)
            if not status.get("running"):
                self.ctx.log.warning(
                    "h2agent learning worker not running",
                    error=str(status.get("error") or "")[:300],
                )
        except Exception as exc:  # noqa: BLE001 - learning worker must not kill the UI
            self.ctx.log.warning(
                "h2agent learning worker skipped",
                error=type(exc).__name__,
                detail=str(exc)[:300],
            )
        try:
            self._cleanup_sweeper = self.ctx.module.load_module(
                "h2agent/admin/user_cleanup"
            ).start_sweeper(self.ctx)
        except Exception as exc:  # noqa: BLE001 - user cleanup must not block startup
            self.ctx.log.warning(
                "h2agent user cleanup sweeper skipped", error=type(exc).__name__
            )

    def on_stop(self) -> None:
        """# 停止钩子：先停调度器（不启新任务）再关闭 harness 与后台线程。Stop hook."""
        try:
            scheduler = self.ctx.module.load(
                "h2agent/admin/automation", class_name="CronScheduler", singleton=True
            )
            scheduler.stop(self.ctx, reason="project_stop")
        except Exception as exc:  # noqa: BLE001 - stop must not block project shutdown
            self.ctx.log.warning(
                "h2agent automation scheduler stop skipped", error=type(exc).__name__
            )
        try:
            longrun = self.ctx.module.load_module("h2agent/admin/longrun")
            longrun.get_scheduler(self.ctx).stop(self.ctx, reason="project_stop")
        except Exception as exc:  # noqa: BLE001 - stop must not block project shutdown
            self.ctx.log.warning(
                "h2agent long-run scheduler stop skipped", error=type(exc).__name__
            )
        try:
            sweeper = getattr(self, "_cleanup_sweeper", None)
            if isinstance(sweeper, dict):
                stop = sweeper.get("stop")
                if stop is not None:
                    stop.set()
        except Exception:  # noqa: BLE001 - cleanup sweeper stop best effort
            pass
        try:
            self.ctx.module.load_module("h2agent/admin/feature_hooks").shutdown(self.ctx)
        except Exception:  # noqa: BLE001 - feature executors shutdown best effort
            pass
        try:
            bridge = self.ctx.module.load(
                "h2agent/admin/bridge", class_name="Bridge", singleton=True
            )
            bridge.shutdown(self.ctx)
        except Exception as exc:  # noqa: BLE001 - shutdown must not block project stop
            self.ctx.log.warning("h2agent bridge shutdown skipped", error=type(exc).__name__)
        self.ctx.log.info("h2agent stopped")
