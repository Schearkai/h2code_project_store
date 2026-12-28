"""
# h2agent 插件后台任务 / h2agent plugin background jobs

插件下载/安装/更新、官方插件安装、profile 初始化与会影响 profile 的开关操作放到后台线程执行；
HTTP 立即返回 job id，前端轮询 job_status，页面刷新后仍可查询进程内任务状态。

Plugin download/install/update, official install, profile setup and profile-mutating toggles run
in background threads. HTTP returns a job id immediately; the UI polls job_status.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any

# 这些操作都可能触发 pnpm 下载、profile 初始化或较长的本地同步，不能在 HTTP 处理线程里等待。
# These actions may run pnpm downloads, profile setup or long local syncs; never run them inline.
BACKGROUND_ACTIONS = frozenset(
    {
        "install_market",
        "add_plugin",
        "update_plugin",
        "upload_plugin",
        "official_install",
        "init_profile",
        "prepare_profile",
        "toggle_plugin",
        "toggle_feature",
    }
)
_SYSTEM_ONLY = frozenset(
    {
        "install_market",
        "add_plugin",
        "update_plugin",
        "upload_plugin",
        "official_install",
        "init_profile",
    }
)
_LABELS = {
    "install_market": "安装市场插件",
    "add_plugin": "添加插件",
    "update_plugin": "更新插件",
    "upload_plugin": "上传安装插件",
    "official_install": "安装官方插件",
    "init_profile": "初始化 profile",
    "prepare_profile": "准备 profile",
    "toggle_plugin": "切换 profile 插件",
    "toggle_feature": "切换内置插件",
}
_JOBS_LOCK = threading.Lock()
_JOBS: dict[str, dict[str, Any]] = {}
_FALLBACK_LOCK = threading.RLock()
_KEEP_SECONDS = 3600
_MAX_FINISHED = 80
_PUBLIC_FIELDS = (
    "id",
    "action",
    "label",
    "target",
    "status",
    "created_at",
    "started_at",
    "finished_at",
    "error",
)


def _now() -> float:
    """# 当前时间戳。Current timestamp."""
    return time.time()


def _public_job(rec: dict[str, Any] | None) -> dict[str, Any] | None:
    """# 只返回任务公开字段，不泄露用户、去重键与上传内容。Public job view."""
    if rec is None:
        return None
    return {key: rec.get(key) for key in _PUBLIC_FIELDS}


def _target(action: str, payload: dict[str, Any]) -> str:
    """# 提取任务显示目标。Extract display target."""
    if action == "install_market":
        name = str(payload.get("name") or "").strip()
        version = str(payload.get("version") or "").strip()
        if version and "@" not in name:
            name += "@" + version
        return name
    if action == "add_plugin":
        return str(payload.get("spec") or "").strip()
    if action == "upload_plugin":
        return str(payload.get("filename") or "upload.zip")
    if action == "official_install":
        return str(payload.get("id") or "").strip()
    if action in {"init_profile", "prepare_profile"}:
        return "sdk-preset"
    if action == "toggle_feature":
        return str(payload.get("feature") or "").strip()
    return str(payload.get("name") or "").strip()


def _dedupe_key(action: str, target: str, payload: dict[str, Any]) -> str:
    """# 正在执行的同目标任务去重键。Dedupe active jobs by target and toggle direction."""
    parts = [action, target]
    if action in {"toggle_plugin", "toggle_feature"}:
        parts.append("1" if payload.get("enabled") else "0")
    if action == "install_market":
        parts.append(str(payload.get("source_id") or ""))
    return "|".join(parts)


def _preflight(ctx: Any, user: str, role: str, action: str, payload: dict[str, Any]) -> None:
    """# 在入队前同步执行快速校验，权限/非法参数立即返回。Validate before queuing."""
    if action in _SYSTEM_ONLY and role != "system":
        raise PermissionError("仅 system 角色可执行插件下载、安装或 profile 初始化")
    if action == "add_plugin" and ctx is not None:
        plugins = ctx.module.load_module("h2agent/admin/plugins")
        validator = getattr(plugins, "validate_plugin_spec", None)
        if callable(validator):
            validator(str(payload.get("spec") or ""))
    if action == "upload_plugin" and not str(payload.get("data_base64") or "").strip():
        raise ValueError("缺少上传文件内容")
    if action == "official_install" and not str(payload.get("id") or "").strip():
        raise ValueError("缺少官方插件 id")


def _prune_locked(now: float) -> None:
    """# 清理过期/超量的已完成任务（调用方需持有 _JOBS_LOCK）。Prune finished jobs."""
    for job_id, rec in list(_JOBS.items()):
        if rec["status"] not in {"success", "error"}:
            continue
        finished = float(rec.get("finished_at") or rec.get("created_at") or now)
        if now - finished > _KEEP_SECONDS:
            _JOBS.pop(job_id, None)
    finished_ids = [
        job_id
        for job_id, rec in _JOBS.items()
        if rec["status"] in {"success", "error"}
    ]
    if len(finished_ids) <= _MAX_FINISHED:
        return
    finished_ids.sort(key=lambda job_id: float(_JOBS[job_id].get("finished_at") or 0))
    for job_id in finished_ids[: len(finished_ids) - _MAX_FINISHED]:
        _JOBS.pop(job_id, None)


def _maintenance_lock(ctx: Any) -> threading.RLock:
    """# 与 profile 初始化共享的维护锁；测试替身环境回退到模块锁。Shared maintenance lock."""
    if ctx is not None:
        try:
            home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
            getter = getattr(home, "maintenance_lock", None)
            if callable(getter):
                lock = getter()
                if lock is not None:
                    return lock
        except Exception:  # noqa: BLE001 - test contexts may not provide Home
            pass
    return _FALLBACK_LOCK


def _error_text(exc: Exception) -> str:
    """# 任务错误摘要。Short job error text."""
    text = str(exc).strip() or exc.__class__.__name__
    if len(text) > 800:
        text = text[:797] + "..."
    return text


def _update(job_id: str, **fields: Any) -> None:
    """# 更新内存任务记录。Update job record."""
    with _JOBS_LOCK:
        rec = _JOBS.get(job_id)
        if rec is not None:
            rec.update(fields)


def _dispatch(
    ctx: Any, user: str, role: str, action: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """# 执行实际插件动作。Run the requested plugin action."""
    if action == "official_install":
        official = ctx.module.load_module("h2agent/admin/official_plugins")
        return official.install_plugin(ctx, user, role, str(payload.get("id") or "").strip())
    plugins = ctx.module.load_module("h2agent/admin/plugins")
    if action == "install_market":
        market = ctx.module.load_module("h2agent/admin/market")
        return market.install(ctx, user, role, payload)
    if action == "add_plugin":
        return plugins.add_plugin(ctx, user, role, str(payload.get("spec") or ""))
    if action == "update_plugin":
        return plugins.update_plugin(ctx, user, role, str(payload.get("name") or ""))
    if action == "upload_plugin":
        return plugins.upload_plugin(
            ctx,
            user,
            role,
            str(payload.get("filename") or "upload.zip"),
            str(payload.get("data_base64") or ""),
        )
    if action == "init_profile":
        return plugins.init_profile(ctx, user, role)
    if action == "prepare_profile":
        home = ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
        home.ensure_profile(ctx, user, role)
        plugins._sync_managed_plugins(ctx, user, role)
        return {"prepared": "sdk-preset"}
    if action == "toggle_plugin":
        return plugins.toggle_plugin(
            ctx, user, role, str(payload.get("name") or ""), bool(payload.get("enabled"))
        )
    if action == "toggle_feature":
        features = ctx.module.load_module("h2agent/admin/feature_plugins")
        return features.toggle(
            ctx,
            user,
            role,
            str(payload.get("feature") or ""),
            bool(payload.get("enabled")),
        )
    raise ValueError("unsupported background action")


def _run_job(
    job_id: str,
    ctx: Any,
    user: str,
    role: str,
    action: str,
    payload: dict[str, Any],
) -> None:
    """# 后台线程入口：串行等待 profile 维护锁后执行。Worker entry."""
    lock = _maintenance_lock(ctx)
    with lock:
        _update(job_id, status="running", started_at=_now())
        try:
            _dispatch(ctx, user, role, action, payload)
        except Exception as exc:  # noqa: BLE001 - job boundary
            _update(job_id, status="error", error=_error_text(exc), finished_at=_now())
        else:
            _update(job_id, status="success", finished_at=_now())


def submit(
    ctx: Any, user: str, role: str, action: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """# 提交后台任务，立即返回 job。Submit a background job."""
    action = str(action or "")
    if action not in BACKGROUND_ACTIONS:
        raise ValueError("unsupported background action")
    payload = payload if isinstance(payload, dict) else {}
    _preflight(ctx, user, role, action, payload)
    target = _target(action, payload)
    key = _dedupe_key(action, target, payload)
    now = _now()
    with _JOBS_LOCK:
        _prune_locked(now)
        for rec in _JOBS.values():
            if (
                rec["user"] == user
                and rec["key"] == key
                and rec["status"] in {"queued", "running"}
            ):
                return _public_job(rec) or {}
        job_id = "job-" + uuid.uuid4().hex[:16]
        rec = {
            "id": job_id,
            "user": user,
            "key": key,
            "action": action,
            "label": _LABELS.get(action, action),
            "target": target,
            "status": "queued",
            "created_at": now,
            "started_at": 0.0,
            "finished_at": 0.0,
            "error": "",
        }
        _JOBS[job_id] = rec
        public = _public_job(rec) or {}
    thread = threading.Thread(
        target=_run_job,
        args=(job_id, ctx, user, role, action, dict(payload)),
        name="h2agent-job-" + action,
        daemon=True,
    )
    try:
        thread.start()
    except Exception:
        with _JOBS_LOCK:
            _JOBS.pop(job_id, None)
        raise
    return public


def status(user: str, job_id: str) -> dict[str, Any] | None:
    """# 查询当前用户的任务状态。Get a job for the owning user."""
    job_id = str(job_id or "").strip()
    if not job_id:
        return None
    with _JOBS_LOCK:
        _prune_locked(_now())
        rec = _JOBS.get(job_id)
        if rec is None or rec["user"] != user:
            return None
        return _public_job(rec)


def list_jobs(user: str, active_only: bool = False) -> list[dict[str, Any]]:
    """# 列出当前用户最近/进行中的任务。List current user's jobs."""
    with _JOBS_LOCK:
        _prune_locked(_now())
        records = [rec for rec in _JOBS.values() if rec["user"] == user]
    if active_only:
        records = [rec for rec in records if rec["status"] in {"queued", "running"}]
    records.sort(key=lambda rec: float(rec.get("created_at") or 0), reverse=True)
    return [job for job in (_public_job(rec) for rec in records[:_MAX_FINISHED]) if job]
