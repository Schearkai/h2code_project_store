"""
# h2agent 会话彻底删除与孤儿清理 / h2agent thorough session delete and orphan cleanup

CleanupMixin：停止运行、清理 DSH 会话目录/投影缓存/workspace.json 引用/上传与 DB、触发会话结束钩子，
以及 system 孤儿会话目录/缓存/缺失日志探测与清理。
CleanupMixin: stop runs, remove DSH session dirs/projection caches/workspace.json refs/uploads/DB,
fire session-end hooks, and system orphan dir/cache/missing-log scan and cleanup.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from .common import _pkg


class CleanupMixin:
    """# 会话彻底删除与孤儿清理。Thorough session delete and orphan cleanup."""

    # ---------- delete / orphan cleanup ----------
    def delete(self, ctx: Any, user: str, role: str, session_id: str) -> dict[str, Any]:
        """# 彻底删除会话（停止运行 + 清理 DSH 与 h2agent 产物 + 校验）。Thorough delete."""
        row = self._row(ctx, user, session_id)
        home = self._home(ctx)
        bridge = self._bridge(ctx)
        report: dict[str, Any] = {
            "session": session_id,
            "removed": [],
            "warnings": [],
        }
        try:
            bridge.stop_session(ctx, user, session_id, reason="delete")
        except Exception as exc:  # noqa: BLE001 - deletion continues after stop attempt
            report["warnings"].append(f"stop: {type(exc).__name__}")
        try:
            _pkg()._store(ctx).execute(
                ctx, "DELETE FROM auto_resumes WHERE session_id = ?", (session_id,)
            )
        except Exception:  # noqa: BLE001 - auto-resume cleanup best-effort
            pass
        try:
            lr_store = ctx.module.load_module("h2agent/admin/longrun").store
            lr_store.purge_session(ctx, session_id)
            shutil.rmtree(lr_store.requests_dir(ctx, session_id), ignore_errors=True)
        except Exception:  # noqa: BLE001 - long-run cleanup best-effort
            pass
        try:
            files_mod = ctx.module.load_module("h2agent/admin/files")
            report["tmp_cleanup"] = files_mod.cleanup_tmp_workspace(
                ctx, user, row.get("workspace_path"), reason="session_delete"
            )
        except Exception as exc:  # noqa: BLE001 - cleanup must not block delete
            report["warnings"].append(f"tmp cleanup: {type(exc).__name__}")
        user_root = home.session_root(ctx, user)
        removed_dirs: list[str] = []
        if user_root.is_dir():
            for path in list(user_root.glob(f"*/*{session_id}*")):
                if path.name != session_id and not path.is_dir():
                    continue
                try:
                    if path.is_dir():
                        shutil.rmtree(path)
                        removed_dirs.append(str(path))
                    else:
                        path.unlink()
                        removed_dirs.append(str(path))
                except OSError as exc:
                    report["warnings"].append(f"session dir: {type(exc).__name__}")
            for parent in list(user_root.glob("*")):
                if parent.is_dir():
                    try:
                        if not any(parent.iterdir()):
                            parent.rmdir()
                            removed_dirs.append(str(parent))
                    except OSError:
                        pass
        report["removed"].extend(removed_dirs)
        # Projection cache + workspace index.
        storages = home.user_home(ctx, user) / "storages"
        cache_dir = storages / "session_projcache" / "sessions"
        if cache_dir.is_dir():
            for pattern in (f"{session_id}.json", f".{session_id}*"):
                for path in cache_dir.glob(pattern):
                    try:
                        path.unlink()
                        report["removed"].append(str(path))
                    except OSError as exc:
                        report["warnings"].append(f"projection cache: {type(exc).__name__}")
        ws_index = storages / "workspace.json"
        try:
            if ws_index.is_file():
                data = json.loads(ws_index.read_text(encoding="utf-8"))
                changed = False
                glob = data.get("global") if isinstance(data, dict) else None
                if isinstance(glob, dict):
                    for key in ("archivedSessionIds", "pinnedSessionIds"):
                        values = glob.get(key)
                        if isinstance(values, list) and session_id in values:
                            glob[key] = [v for v in values if v != session_id]
                            changed = True
                tables = data.get("tables") if isinstance(data, dict) else None
                if isinstance(tables, dict):
                    workspaces = tables.get("workspaces")
                    if isinstance(workspaces, dict):
                        for entry in workspaces.values():
                            if isinstance(entry, dict):
                                for key in ("archivedSessionIds", "pinnedSessionIds"):
                                    values = entry.get(key)
                                    if isinstance(values, list) and session_id in values:
                                        entry[key] = [v for v in values if v != session_id]
                                        changed = True
                if changed:
                    tmp = ws_index.with_name(ws_index.name + ".tmp")
                    tmp.write_text(
                        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                    )
                    ws_index.replace(tmp)
                    report["removed"].append(str(ws_index) + " (entry)")
        except (OSError, ValueError) as exc:
            report["warnings"].append(f"workspace index: {type(exc).__name__}")
        # 删除钩子：清理该会话的派生记忆并取消待处理学习任务。
        try:
            report["learning"] = ctx.module.load_module(
                "h2agent/admin/feature_hooks"
            ).on_session_end(ctx, user, session_id, reason="session_delete")
        except Exception:  # noqa: BLE001 - hooks must not block delete
            pass
        # Uploads + DB rows.
        uploads = (
            _pkg()
            ._store(ctx)
            .query(ctx, "SELECT * FROM uploads WHERE session_id = ?", (session_id,))
        )
        for item in uploads:
            path = Path(item["path"])
            try:
                if path.is_file():
                    path.unlink()
                    report["removed"].append(str(path))
            except OSError:
                report["warnings"].append("upload unlink failed")
        upload_dir = home.upload_root(ctx, user) / session_id
        if upload_dir.is_dir():
            try:
                if not any(upload_dir.iterdir()):
                    upload_dir.rmdir()
                    report["removed"].append(str(upload_dir))
            except OSError:
                report["warnings"].append("upload dir cleanup failed")
        # 先删 sessions 行：store.append_event 只允许写入仍存在的会话，之后迟到的子代理/run 事件会被丢弃；
        # 再删事件/审批等残留，避免删除与迟到事件竞态产生孤儿 session_events。
        for table in ("sessions", "session_events", "approvals", "questions", "uploads"):
            id_col = "id" if table == "sessions" else "session_id"
            _pkg()._store(ctx).execute(
                ctx, f"DELETE FROM {table} WHERE {id_col} = ?", (session_id,)
            )
        _pkg()._store(ctx).audit(
            ctx,
            user,
            role,
            "session.delete",
            session_id,
            workspace=row["workspace_path"],
            removed=len(report["removed"]),
            warnings=report["warnings"][:8],
        )
        report["ok"] = True
        return report

    def orphan_scan(self, ctx: Any, user: str, role: str) -> dict[str, Any]:
        """# system：扫描孤儿会话目录/缓存/失效索引（只读）。Scan for orphan session artifacts."""
        if role != "system":
            raise PermissionError("仅 system 可扫描孤儿会话")
        home = self._home(ctx)
        known = {row["id"] for row in _pkg()._store(ctx).query(ctx, "SELECT id FROM sessions", ())}
        # DSH 子代理会话由根会话运行产生，不写入 sessions 表；根会话仍在时其子会话目录/缓存
        # 不是孤儿。Subagent children live under DSH session roots without a sessions row;
        # while the root exists their dirs/caches are valid and must not be cleaned.
        valid_children: set[str] = set()
        for ev in (
            _pkg()
            ._store(ctx)
            .query(
                ctx,
                "SELECT session_id, data FROM session_events WHERE type LIKE 'subagent.%'",
                (),
            )
        ):
            if ev["session_id"] not in known:
                continue
            try:
                data = json.loads(ev["data"] or "{}")
            except ValueError:
                continue
            agent = str(data.get("agentSessionId") or "") if isinstance(data, dict) else ""
            if agent and agent != ev["session_id"]:
                valid_children.add(agent)
        orphan_dirs: list[dict[str, Any]] = []
        sessions_root = home.h2(ctx) / "sessions"
        if sessions_root.is_dir():
            for user_dir in sorted(p for p in sessions_root.iterdir() if p.is_dir()):
                for ws_dir in sorted(p for p in user_dir.iterdir() if p.is_dir()):
                    for sess_dir in sorted(p for p in ws_dir.iterdir() if p.is_dir()):
                        if sess_dir.name not in known and sess_dir.name not in valid_children:
                            orphan_dirs.append(
                                {
                                    "session": sess_dir.name,
                                    "user": user_dir.name,
                                    "path": str(sess_dir),
                                    "kind": "session-dir",
                                }
                            )
        orphan_caches: list[dict[str, Any]] = []
        users_root = home.h2(ctx) / "users"
        if users_root.is_dir():
            for user_dir in sorted(p for p in users_root.iterdir() if p.is_dir()):
                cache_dir = user_dir / "storages" / "session_projcache" / "sessions"
                if not cache_dir.is_dir():
                    continue
                for path in sorted(cache_dir.glob("*.json")):
                    if path.stem not in known and path.stem not in valid_children:
                        orphan_caches.append(
                            {
                                "session": path.stem,
                                "user": user_dir.name,
                                "path": str(path),
                                "kind": "projection-cache",
                            }
                        )
        missing_logs: list[dict[str, Any]] = []
        for row in _pkg()._store(ctx).query(ctx, "SELECT id, owner FROM sessions", ()):
            user_dir = sessions_root / row["owner"]
            found = False
            if user_dir.is_dir():
                found = any(user_dir.glob(f"*/{row['id']}"))
            if not found:
                missing_logs.append(
                    {"session": row["id"], "user": row["owner"], "kind": "missing-log"}
                )
        return {
            "ok": True,
            "orphan_dirs": orphan_dirs,
            "orphan_caches": orphan_caches,
            "missing_logs": missing_logs,
            "counts": {
                "orphan_dirs": len(orphan_dirs),
                "orphan_caches": len(orphan_caches),
                "missing_logs": len(missing_logs),
            },
        }

    def orphan_cleanup(
        self, ctx: Any, user: str, role: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """# system：清理孤儿目录/缓存（不删工作区文件/有效会话）。Clean orphans."""
        if role != "system":
            raise PermissionError("仅 system 可清理孤儿会话")
        scan = self.orphan_scan(ctx, user, role)
        applied = bool(payload.get("apply"))
        targets = [*scan["orphan_dirs"], *scan["orphan_caches"]]
        removed: list[str] = []
        warnings: list[str] = []
        if applied:
            for item in targets:
                path = Path(item["path"])
                try:
                    if item["kind"] == "session-dir" and path.is_dir():
                        shutil.rmtree(path)
                        removed.append(str(path))
                        try:
                            if path.parent.is_dir() and not any(path.parent.iterdir()):
                                path.parent.rmdir()
                        except OSError:
                            pass
                    elif item["kind"] == "projection-cache" and path.is_file():
                        path.unlink()
                        removed.append(str(path))
                except OSError as exc:
                    warnings.append(f"{item['kind']}: {type(exc).__name__}")
            _pkg()._store(ctx).audit(
                ctx, user, role, "session.orphan_cleanup", "h2", removed=len(removed)
            )
        return {
            "ok": True,
            "applied": applied,
            "would_remove": [item["path"] for item in targets],
            "removed": removed,
            "warnings": warnings,
            "scan": scan,
        }
