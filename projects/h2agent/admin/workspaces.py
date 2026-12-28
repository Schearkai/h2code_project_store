"""
# h2agent 工作区服务 / h2agent workspace service

按角色管理工作区注册表与目录浏览：user/developer 只可在 .h2/workspace/<user>/ 下添加，并使用
虚拟路径 /；admin / developer / user 均只能使用自己的 .h2/workspace/<user>/（项目开发仅 system）；目录
选择器显示 project 下除 sys/example 外的目录（h2agent 仅暴露 .h2 → workspace → <自己> 链与
自有子树，其余 h2agent 源码不可见），并可在 project 允许目录与自有工作区内新建/选择/删除空
目录；system 可添加/浏览任意目录。删除工作区只移除注册项，不删文件或会话。
列表按真实路径去重：同一路径优先保留 owner 为当前用户的行，其次保留先出现者；默认工作区标记随去重
归并到保留行，数据库行本身不删除。
全局工作区：system 全部可见；admin/developer/user 只看到自己的（admin 不再拥有 project 权限）。
Role-scoped workspace registry and directory browsing: user/developer may only add under
.h2/workspace/<user>/ and see virtual paths rooted at /; admin may add own workspace and project
dirs except sys/example/h2agent; the picker lists project dirs except sys/example (h2agent
only exposes the .h2 -> workspace -> <self> chain plus the own subtree, other h2agent sources
never listed) and allows mkdir/select/empty-delete inside allowed project dirs and the own
workspace; system may add/browse any directory. Removing a workspace only drops the registry row
(files/sessions remain). Listings dedupe by resolved real path (prefer the current user's row,
then the earliest one) and remap a default id pointing at a dropped duplicate; database rows stay.
Global workspaces: system sees all; admin sees only globals inside the allowed project range;
regular users only see their own.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

MAX_BROWSE_DIRS = 200
_MAX_DIR_NAME = 80

_ROLE_LABELS = {
    "system": "system（系统管理员）",
    "admin": "admin（管理员）",
    "developer": "developer（开发者）",
    "user": "user（用户）",
}


def _store(ctx: Any) -> Any:
    """# 经 ctx.module 取 store 模块（热加载）。Load the store module via ctx.module."""
    return ctx.module.load_module("h2agent/admin/store")


def _is_within(path: Path, parent: Path) -> bool:
    """# 判断路径是否位于根内（含相等）。Whether path is within root (inclusive)."""
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _under_any(path: Path, roots: list[Path]) -> bool:
    """# 是否位于任一允许根内。Whether within any allowed root."""
    return any(_is_within(path, root) for root in roots)


def _safe_resolve(value: Any) -> Path | None:
    """# 安全解析真实路径（失败返回 None）。Safely resolve a real path or return None."""
    raw = str(value or "")
    if not raw:
        return None
    try:
        return Path(raw).resolve()
    except (OSError, ValueError, RuntimeError):
        return None


def _resolve_key(value: Any) -> str:
    """# 真实路径去重键（解析失败回退原文）。Resolved path key for dedupe."""
    resolved = _safe_resolve(value)
    return str(resolved) if resolved is not None else str(value or "")


def _resolve_dir(candidate: Path) -> Path:
    """# 解析为已存在的目录（软链/不存在/非目录抛 ValueError）。Resolve an existing dir."""
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, ValueError, RuntimeError) as exc:
        raise ValueError("目录不存在或路径无效") from exc
    if not resolved.is_dir():
        raise ValueError("目标不是目录")
    return resolved


def _dir_is_empty(path: Path) -> bool:
    """# 目录是否为空（隐藏文件也算内容）。Whether a directory has no entries."""
    with os.scandir(path) as entries:
        return next(entries, None) is None


def _clean_dir_name(value: Any) -> str:
    """# 校验并清理新目录名（单段、无分隔符/控制字符）。Validate a single directory name."""
    name = str(value or "").strip()
    if not name:
        raise ValueError("请输入新目录名称")
    if name in {".", ".."}:
        raise ValueError("目录名称不能为 . 或 ..")
    if len(name) > _MAX_DIR_NAME:
        raise ValueError("目录名称过长（最多 80 字符）")
    if any(ch in name for ch in ("/", "\\", "\x00")) or any(ord(ch) < 32 for ch in name):
        raise ValueError("目录名称不能包含路径分隔符或控制字符")
    return name


class WorkspaceService:
    """# 工作区注册/角色校验/目录浏览服务（单例）。Workspace registry, role checks and browser."""

    def _home(self, ctx: Any) -> Any:
        """# 取 Home 单例。Load Home singleton."""
        return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)

    # ---------- role scope helpers ----------
    def _project(self, ctx: Any) -> Path:
        """# project/ 目录（已解析）。The project/ directory."""
        return (self._home(ctx).repo_root(ctx) / "project").resolve()

    def _own(self, ctx: Any, user: str) -> Path:
        """# 用户自有工作区根（已解析）。Per-user workspace root."""
        return self._home(ctx).workspace_root(ctx, user).resolve()

    def _admin_allowed_path(self, ctx: Any, path: Path, user: str) -> bool:
        """# admin 允许的工作区路径：自有子树 + project 非禁止目录。Admin allowed paths."""
        home = self._home(ctx)
        if _is_within(path, self._own(ctx, user)):
            return True
        if _under_any(path, home.admin_forbidden(ctx)):
            return False
        return _is_within(path, self._project(ctx))

    def _admin_browse_allowed(self, ctx: Any, user: str, resolved: Path) -> bool:
        """# admin 选择器允许浏览：project 除 sys/example；h2agent 仅 own 链；自有子树。"""
        home = self._home(ctx)
        own = self._own(ctx, user)
        project = self._project(ctx)
        if _is_within(resolved, own):
            return True
        if not _is_within(resolved, project):
            return False
        if _under_any(resolved, [project / "sys", project / "example"]):
            return False
        h2agent = home.project_dir(ctx).resolve()
        if _is_within(resolved, h2agent):
            chain = (h2agent, home.h2(ctx).resolve(), own.parent)
            return resolved in chain
        return True

    def _browse_allowed(self, ctx: Any, user: str, role: str, resolved: Path) -> bool:
        """# 角色是否可浏览该目录。Whether the role may browse a directory."""
        if role == "system":
            return True
        return _is_within(resolved, self._own(ctx, user))

    def _selectable(self, ctx: Any, user: str, role: str, resolved: Path) -> bool:
        """# 可选为工作区：system 全部；admin 自有子树 + project 允许目录；user 自有子树。"""
        if role == "system":
            return True
        return _is_within(resolved, self._own(ctx, user))

    def _can_mkdir(self, ctx: Any, user: str, role: str, resolved: Path) -> bool:
        """# 可新建子目录：system 任意；admin 自有子树 + project 允许目录；user 自有子树。"""
        if role == "system":
            return True
        return _is_within(resolved, self._own(ctx, user))

    def _protected_dirs(self, ctx: Any, user: str) -> set[Path]:
        """# 禁止删除的根/核心/工作区根目录集合。Protected roots that can never be deleted."""
        home = self._home(ctx)
        repo = home.repo_root(ctx).resolve()
        project = self._project(ctx)
        h2 = home.h2(ctx).resolve()
        workspace_parent = self._own(ctx, user).parent
        own = self._own(ctx, user)
        items: set[Path] = {
            Path("/").resolve(),
            repo,
            project,
            home.project_dir(ctx).resolve(),
            h2,
            workspace_parent,
            own,
            own / ".git",
            own / ".tmp",
            own / ".h2agent",
        }
        items.update(path.resolve() for path in home.core_paths(ctx))
        items.update(path.resolve() for path in home.admin_forbidden(ctx))
        try:
            for child in workspace_parent.iterdir():
                items.add(child.resolve())
        except OSError:
            pass
        return items

    def _registered_paths(self, ctx: Any) -> set[str]:
        """# 已注册工作区的真实路径集合。Resolved paths of registered workspaces."""
        rows = _store(ctx).query(ctx, "SELECT path FROM workspaces", ())
        out: set[str] = set()
        for row in rows:
            try:
                out.add(str(Path(row["path"]).resolve()))
            except OSError:
                out.add(str(row["path"]))
        return out

    def _display_path(self, ctx: Any, user: str, role: str, path: Path) -> str:
        """# 角色安全展示路径：system 真实路径；admin 去 project/ 前缀；user 虚拟路径。"""
        if role == "system":
            return str(path)
        own = self._own(ctx, user)
        rel = self._relative_or_none(path, own)
        if rel is None:
            return path.name or "/"
        return "/" if rel.as_posix() == "." else "/" + rel.as_posix()

    @staticmethod
    def _relative_or_none(path: Path, parent: Path) -> Path | None:
        """# 取 path 相对 parent 的路径；不在其内返回 None。Relative path or None."""
        try:
            return path.relative_to(parent)
        except ValueError:
            try:
                return path.resolve().relative_to(parent)
            except (OSError, ValueError):
                return None

    def _virtual_path(self, ctx: Any, user: str, path: Path) -> str:
        """# user/developer 虚拟路径（/ 为自有工作区根）。Virtual path for user/developer."""
        own = self._own(ctx, user)
        rel = self._relative_or_none(path, own)
        if rel is None:
            return "/"
        return "/" if rel.as_posix() == "." else "/" + rel.as_posix()

    def _api_path(self, ctx: Any, user: str, role: str, path: Path) -> str:
        """# 返回给 API 的路径：user/developer 虚拟路径，其余真实路径。API path value."""
        if role == "system":
            return str(path)
        return self._virtual_path(ctx, user, path)

    @staticmethod
    def _role_hint(role: str, user: str) -> str:
        """# 选择器角色提示文案。Picker role hint copy."""
        if role == "system":
            return "system：可浏览整个文件系统并选择任意目录；显示真实绝对路径。"
        return (
            "admin / user / developer：仅可浏览自己的虚拟工作区 /，只能选择 / 下的子目录；"
            "不显示真实绝对路径；项目开发与全局修改仅 system。"
        )

    # ---------- registry ----------
    def list(self, ctx: Any, user: str, role: str) -> list[dict[str, Any]]:
        """# 列出当前用户可见工作区（同真实路径去重，优先本人行）。List visible workspaces."""
        if role == "system":
            rows = _store(ctx).query(
                ctx,
                "SELECT * FROM workspaces WHERE owner = ? OR scope = 'global' "
                "ORDER BY created_at ASC, rowid ASC",
                (user,),
            )
        else:
            rows = _store(ctx).query(
                ctx,
                "SELECT * FROM workspaces WHERE owner = ? ORDER BY created_at ASC, rowid ASC",
                (user,),
            )
            own = self._own(ctx, user)
            rows = [
                row
                for row in rows
                if (resolved := _safe_resolve(row["path"])) is not None
                and _is_within(resolved, own)
            ]
        kept, aliases = self._dedupe_rows(rows, user)
        home = self._home(ctx)
        wanted = str(home.user_settings(ctx, user).get("default_workspace_id") or "")
        if wanted and wanted in aliases:
            wanted = aliases[wanted]
        visible_ids = {str(row.get("id") or "") for row in kept}
        if wanted and wanted not in visible_ids:
            # 默认 id 已失效（如默认工作区被删除）：按未设置处理，回退到系统仓库根/自有根。
            wanted = ""
        return [self._public(ctx, row, user, role, default_id=wanted) for row in kept]

    def _dedupe_rows(
        self, rows: list[dict[str, Any]], user: str
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        """# 按真实路径去重并返回保留行与别名。Dedupe rows by resolved real path."""
        order: list[str] = []
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            key = _resolve_key(row["path"])
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(row)
        kept: list[dict[str, Any]] = []
        aliases: dict[str, str] = {}
        for key in order:
            group = groups[key]
            chosen = next((row for row in group if row.get("owner") == user), group[0])
            kept.append(chosen)
            chosen_id = str(chosen.get("id") or "")
            for row in group:
                row_id = str(row.get("id") or "")
                if row_id and row_id != chosen_id:
                    aliases[row_id] = chosen_id
        return kept, aliases

    def _public(
        self,
        ctx: Any,
        row: dict[str, Any],
        user: str,
        role: str,
        *,
        default_id: str | None = None,
    ) -> dict[str, Any]:
        """# 工作区公开字段 + 是否可编辑/默认/角色安全展示路径。Public workspace fields."""
        home = self._home(ctx)
        path = Path(row["path"])
        resolved = _safe_resolve(row["path"]) or path
        if default_id is None:
            wanted = str(home.user_settings(ctx, user).get("default_workspace_id") or "")
        else:
            wanted = default_id
        if wanted:
            is_default = row["id"] == wanted
        else:
            is_default = (role == "system" and resolved == home.repo_root(ctx)) or (
                role != "system" and resolved == self._own(ctx, user)
            )
        return {
            "id": row["id"],
            "owner": row["owner"],
            "scope": row["scope"],
            "name": row["name"] or path.name or str(path),
            "path": str(path),
            "display_path": self._display_path(ctx, user, role, path),
            "writable": self._writable(ctx, path, user, role),
            "default": is_default,
        }

    def _writable(self, ctx: Any, path: Path, user: str, role: str) -> bool:
        """# 路径对角色是否可写（与守卫同规则）。Whether path is writable for the role."""
        home = self._home(ctx)
        if role == "system":
            return True
        return _is_within(path, home.workspace_root(ctx, user))

    def ensure_default(self, ctx: Any, user: str, role: str) -> dict[str, Any]:
        """# 确保默认工作区存在（user/admin 自有；system 仓库根）。Ensure default workspace."""
        home = self._home(ctx)
        if role == "system":
            default_row = _store(ctx).query_one(
                ctx,
                "SELECT * FROM workspaces WHERE owner = ? AND scope = 'global' LIMIT 1",
                (user,),
            )
            if default_row:
                return self._public(ctx, default_row, user, role)
            path = home.repo_root(ctx)
            scope = "global"
        else:
            default_row = _store(ctx).query_one(
                ctx, "SELECT * FROM workspaces WHERE owner = ? AND scope = 'user' LIMIT 1", (user,)
            )
            if default_row:
                return self._public(ctx, default_row, user, role)
            path = home.workspace_root(ctx, user)
            scope = "user"
        path.mkdir(parents=True, exist_ok=True)
        return self.add(ctx, user, role, path=str(path), name=path.name or "workspace", scope=scope)

    def default(self, ctx: Any, user: str, role: str) -> dict[str, Any]:
        """# 当前用户默认工作区（基于去重后列表；重复默认归并到保留行）。Default workspace."""
        home = self._home(ctx)
        settings = home.user_settings(ctx, user)
        wanted = str(settings.get("default_workspace_id") or "")
        rows = self.list(ctx, user, role)
        if wanted:
            for row in rows:
                if row["id"] == wanted:
                    return row
        # list 已把指向被去重行或失效工作区的默认 id 归并/回退，并标记 default=True。
        for row in rows:
            if row["default"]:
                return row
        created = self.ensure_default(ctx, user, role)
        for row in self.list(ctx, user, role):
            if row["id"] == created["id"] or row["path"] == created["path"]:
                return row
        return created

    def resolve(self, ctx: Any, user: str, role: str, workspace_id: str | None) -> dict[str, Any]:
        """# 按 id 取工作区（不存在则默认）；越权抛 ValueError。Resolve workspace by id."""
        rows = self.list(ctx, user, role)
        if workspace_id:
            for row in rows:
                if row["id"] == workspace_id:
                    return row
            raise ValueError("workspace not found")
        return self.default(ctx, user, role)

    def add(
        self,
        ctx: Any,
        user: str,
        role: str,
        *,
        path: str,
        name: str = "",
        scope: str = "",
    ) -> dict[str, Any]:
        """# 添加工作区（严格角色/路径校验；user 支持虚拟路径 /sub）。Add a workspace."""
        home = self._home(ctx)
        raw = str(path or "").strip()
        if not raw:
            raise ValueError("工作区路径不能为空")
        own = home.workspace_root(ctx, user)
        candidate = Path(raw).expanduser()
        if role != "system":
            if not (candidate.is_absolute() and _is_within(candidate, own)):
                rel = raw.lstrip("/")
                candidate = own / rel if rel else own
        elif not candidate.is_absolute():
            candidate = home.repo_root(ctx) / candidate
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise ValueError("工作区目录不存在") from exc
        if not resolved.is_dir():
            raise ValueError("工作区必须是目录")
        if role != "system":
            if not _is_within(resolved, own):
                raise ValueError("非 system 只能使用自己的 .h2/workspace/<user> 目录；项目开发仅 system")
            final_scope = "user"
        elif role == "system":
            final_scope = "user" if _is_within(resolved, own) else "global"
        else:
            raise ValueError("unknown role")
        existing = _store(ctx).query_one(
            ctx,
            "SELECT * FROM workspaces WHERE owner = ? AND scope = ? AND path = ?",
            (user, final_scope, str(resolved)),
        )
        if existing:
            return self._public(ctx, existing, user, role)
        wid = "ws-" + uuid.uuid4().hex[:16]
        label = str(name or "").strip()[:80] or resolved.name or str(resolved)
        _store(ctx).execute(
            ctx,
            "INSERT INTO workspaces(id, owner, scope, path, name, created_at) VALUES(?,?,?,?,?,?)",
            (wid, user, final_scope, str(resolved), label, _store(ctx).now()),
        )
        _store(ctx).audit(ctx, user, role, "workspace.add", str(resolved), scope=final_scope)
        row = _store(ctx).query_one(ctx, "SELECT * FROM workspaces WHERE id = ?", (wid,))
        assert row is not None
        self._home(ctx).write_guard_config(ctx, user, role)
        return self._public(ctx, row, user, role)

    def remove(self, ctx: Any, user: str, role: str, workspace_id: str) -> dict[str, Any]:
        """# 删除工作区注册项（不删文件/会话）。Remove a workspace registry row."""
        row = _store(ctx).query_one(ctx, "SELECT * FROM workspaces WHERE id = ?", (workspace_id,))
        if row is None:
            raise ValueError("workspace not found")
        if row["owner"] != user:
            raise PermissionError("只能删除自己的工作区")
        home = self._home(ctx)
        own_root = home.workspace_root(ctx, user).resolve()
        try:
            is_own_root = Path(row["path"]).resolve() == own_root
        except (OSError, ValueError, RuntimeError):
            is_own_root = Path(row["path"]) == home.workspace_root(ctx, user)
        if is_own_root:
            raise ValueError("默认自有工作区不可删除")
        _store(ctx).execute(ctx, "DELETE FROM workspaces WHERE id = ?", (workspace_id,))
        _store(ctx).audit(ctx, user, role, "workspace.remove", row["path"])
        if str(home.user_settings(ctx, user).get("default_workspace_id") or "") == workspace_id:
            home.save_user_settings(ctx, user, {"default_workspace_id": ""})
        home.write_guard_config(ctx, user, role)
        return {"ok": True, "id": workspace_id}

    def set_default(self, ctx: Any, user: str, role: str, workspace_id: str) -> dict[str, Any]:
        """# 设置用户默认工作区。Set the user's default workspace."""
        row = self.resolve(ctx, user, role, workspace_id)
        self._home(ctx).save_user_settings(ctx, user, {"default_workspace_id": row["id"]})
        return row

    # ---------- role-scoped directory browser ----------
    def _scan_dir_entry(
        self, ctx: Any, user: str, role: str, entry: os.DirEntry[str]
    ) -> tuple[str, Path, Path] | None:
        """# 判断 scandir 条目是否为当前角色可见的目录（软链逃逸跳过）。Classify an entry."""
        requested = Path(entry.path)
        try:
            if entry.is_symlink():
                target = requested.resolve(strict=True)
                if not target.is_dir():
                    return None
                if not self._browse_allowed(ctx, user, role, target):
                    return None
                return entry.name, requested, target
            if not entry.is_dir(follow_symlinks=False):
                return None
            target = requested.resolve(strict=True)
            if not self._browse_allowed(ctx, user, role, target):
                return None
            return entry.name, requested, target
        except (OSError, ValueError, RuntimeError):
            return None

    def _can_delete_dir(
        self,
        ctx: Any,
        user: str,
        role: str,
        target: Path,
        protected: set[Path],
        registered: set[str],
    ) -> bool:
        """# 目标目录是否允许删除（范围 + 保护 + 未注册；空由接口校验）。Deletable check."""
        try:
            resolved = target.resolve()
        except OSError:
            resolved = target
        if resolved in protected or target in protected:
            return False
        if str(resolved) in registered or str(target) in registered:
            return False
        if role == "system":
            return True
        own = self._own(ctx, user)
        if resolved == own:
            return False
        return _is_within(resolved, own)

    def _entry_info(
        self,
        ctx: Any,
        user: str,
        role: str,
        requested: Path,
        target: Path,
        *,
        protected: set[Path],
        registered: set[str],
        name: str = "",
    ) -> dict[str, Any]:
        """# 构造单个目录条目（角色安全路径 + 可选/可删/空标记）。Build a directory entry."""
        if role != "system" and requested.name in {".git", ".tmp", ".h2agent"}:
            return None
        selectable = self._selectable(ctx, user, role, target)
        deletable = self._can_delete_dir(ctx, user, role, target, protected, registered)
        empty = False
        if deletable:
            try:
                empty = _dir_is_empty(target)
            except OSError:
                empty = False
        return {
            "name": name or requested.name,
            "path": self._api_path(ctx, user, role, requested),
            "display_path": self._display_path(ctx, user, role, requested),
            "selectable": selectable,
            "deletable": deletable,
            "empty": empty,
        }

    def _list_dirs(
        self, ctx: Any, user: str, role: str, resolved: Path
    ) -> tuple[list[dict[str, Any]], int]:
        """# 列出目录下的可见子目录（仅目录、角色过滤、条目上限）。List visible child dirs."""
        protected = self._protected_dirs(ctx, user)
        registered = self._registered_paths(ctx)
        pairs = self._real_dir_pairs(ctx, user, role, resolved)
        pairs.sort(key=lambda item: (item[0].startswith("."), item[0].casefold()))
        total = len(pairs)
        entries = []
        for name, requested, target in pairs[:MAX_BROWSE_DIRS]:
            info = self._entry_info(
                ctx,
                user,
                role,
                requested,
                target,
                protected=protected,
                registered=registered,
                name=name,
            )
            if info is not None:
                entries.append(info)
        return entries, total

    def _real_dir_pairs(
        self, ctx: Any, user: str, role: str, resolved: Path
    ) -> list[tuple[str, Path, Path]]:
        """# 真实目录列表（scandir + 角色过滤）。Real directory listing with role filter."""
        pairs: list[tuple[str, Path, Path]] = []
        try:
            with os.scandir(resolved) as scan:
                for entry in scan:
                    item = self._scan_dir_entry(ctx, user, role, entry)
                    if item is not None:
                        pairs.append(item)
        except OSError as exc:
            raise ValueError("无法读取该目录（权限不足或目录不可访问）") from exc
        return pairs

    def _resolve_browse_path(self, ctx: Any, user: str, role: str, raw: Any) -> Path:
        """# 解析并校验浏览路径（角色作用域 + 软链防逃逸 + 路径穿越拒绝）。Resolve browse path."""
        text = str(raw or "").strip()
        if role == "system":
            if not text:
                return Path("/").resolve()
            candidate = Path(text).expanduser()
            if not candidate.is_absolute():
                raise ValueError("system 角色请使用绝对路径")
            return _resolve_dir(candidate)
        if role != "system":
            own = self._own(ctx, user)
            own.mkdir(parents=True, exist_ok=True)
            if text in {"", "/"}:
                return own
            if "\\" in text or "\x00" in text:
                raise PermissionError("路径不合法")
            if ".." in Path(text).parts:
                raise PermissionError("路径不允许包含 ..")
            if text.startswith("/"):
                parts = [part for part in text.lstrip("/").split("/") if part not in {"", "."}]
                virtual = own.joinpath(*parts) if parts else own
                # 虚拟路径优先；真实外部路径（如 /etc、repo、project）一律隐藏为 403。
                if not (str(own) == text or text.startswith(str(own) + "/") or virtual.exists()):
                    real = Path(text)
                    try:
                        exists_real = real.exists()
                    except OSError:
                        exists_real = False
                    if exists_real:
                        raise PermissionError("路径超出自有工作区范围")
                candidate = virtual
            else:
                parts = [part for part in text.split("/") if part not in {"", "."}]
                candidate = own.joinpath(*parts) if parts else own
            resolved = _resolve_dir(candidate)
            if not _is_within(resolved, own):
                raise PermissionError("路径超出自有工作区范围")
            return resolved
        raise ValueError("unknown role")

    def _breadcrumb(
        self, ctx: Any, user: str, role: str, root: Path, root_label: str, resolved: Path
    ) -> list[dict[str, str]]:
        """# 面包屑（根 → 当前；path 为 API 值，display_path 为展示值）。Breadcrumb trail."""
        crumbs = [
            {
                "label": root_label,
                "path": self._api_path(ctx, user, role, root),
                "display_path": self._display_path(ctx, user, role, root),
            }
        ]
        if resolved == root:
            return crumbs
        if role == "system":
            parts = resolved.parts[1:]
            current = Path("/")
        else:
            parts = resolved.relative_to(self._own(ctx, user)).parts
            current = self._own(ctx, user)
        for part in parts:
            current = current / part
            crumbs.append(
                {
                    "label": part,
                    "path": self._api_path(ctx, user, role, current),
                    "display_path": self._display_path(ctx, user, role, current),
                }
            )
        return crumbs

    def browse(self, ctx: Any, user: str, role: str, path: Any = "") -> dict[str, Any]:
        """# 角色作用域目录浏览（目录列表/面包屑/可选与创建标记）。Role-scoped browse."""
        if role not in _ROLE_LABELS:
            raise ValueError("unknown role")
        if role != "system":
            self._own(ctx, user).mkdir(parents=True, exist_ok=True)
        resolved = self._resolve_browse_path(ctx, user, role, path)
        if role == "system":
            root = Path("/").resolve()
            root_label = "/"
        else:
            root = self._own(ctx, user)
            root_label = "工作区 /"
        parent_api: str | None = None
        parent_display: str | None = None
        if resolved != root:
            parent = resolved.parent
            parent_api = self._api_path(ctx, user, role, parent)
            parent_display = self._display_path(ctx, user, role, parent)
        dirs, total = self._list_dirs(ctx, user, role, resolved)
        return {
            "role": role,
            "role_label": _ROLE_LABELS[role],
            "hint": self._role_hint(role, user),
            "path": self._api_path(ctx, user, role, resolved),
            "display_path": self._display_path(ctx, user, role, resolved),
            "root": self._api_path(ctx, user, role, root),
            "root_label": root_label,
            "parent": parent_api,
            "parent_display": parent_display,
            "breadcrumb": self._breadcrumb(ctx, user, role, root, root_label, resolved),
            "selectable": self._selectable(ctx, user, role, resolved),
            "can_mkdir": self._can_mkdir(ctx, user, role, resolved),
            "dirs": dirs,
            "total": total,
            "truncated": total > len(dirs),
        }

    def mkdir(
        self, ctx: Any, user: str, role: str, *, parent: Any = "", name: Any = ""
    ) -> dict[str, Any]:
        """# 在角色允许目录下创建单个子目录（不递归、不覆盖）。Create one child directory."""
        if role not in _ROLE_LABELS:
            raise ValueError("unknown role")
        dir_name = _clean_dir_name(name)
        resolved_parent = self._resolve_browse_path(ctx, user, role, parent)
        if not self._can_mkdir(ctx, user, role, resolved_parent):
            raise PermissionError("当前角色只能在自有工作区内创建目录")
        target = resolved_parent / dir_name
        if target.exists() or target.is_symlink():
            raise ValueError("同名目录或文件已存在")
        try:
            target.mkdir()
        except FileExistsError as exc:
            raise ValueError("同名目录或文件已存在") from exc
        except PermissionError as exc:
            raise PermissionError("没有权限在该目录下创建目录") from exc
        except OSError as exc:
            raise ValueError("无法创建目录（请检查名称与父目录权限）") from exc
        resolved = target.resolve()
        _store(ctx).audit(ctx, user, role, "workspace.mkdir", str(resolved))
        return {
            "name": dir_name,
            "path": self._api_path(ctx, user, role, target),
            "display_path": self._display_path(ctx, user, role, target),
            "selectable": self._selectable(ctx, user, role, resolved),
        }

    def delete_dir(self, ctx: Any, user: str, role: str, *, path: Any = "") -> dict[str, Any]:
        """# 删除空目录（根/自有根/受保护/已注册/非空均拒绝）。Delete an empty directory."""
        if role not in _ROLE_LABELS:
            raise ValueError("unknown role")
        resolved = self._resolve_browse_path(ctx, user, role, path)
        protected = self._protected_dirs(ctx, user)
        registered = self._registered_paths(ctx)
        if resolved in protected:
            raise ValueError("该目录为根目录、工作区根或受保护目录，不可删除")
        if str(resolved) in registered:
            raise ValueError("该目录已注册为工作区，请先从工作区列表移除")
        if not self._can_delete_dir(ctx, user, role, resolved, protected, registered):
            if role != "system" and not _is_within(resolved, self._own(ctx, user)):
                raise PermissionError("只能删除自有工作区内的空目录")
            raise ValueError("该目录不可删除")
        try:
            empty = _dir_is_empty(resolved)
        except OSError as exc:
            raise ValueError("无法读取该目录，删除已取消") from exc
        if not empty:
            raise ValueError("目录非空，只能删除空目录")
        try:
            resolved.rmdir()
        except OSError as exc:
            raise ValueError("删除失败（目录可能非空或权限不足）") from exc
        _store(ctx).audit(ctx, user, role, "workspace.delete_dir", str(resolved))
        return {
            "name": resolved.name,
            "path": self._api_path(ctx, user, role, resolved),
            "display_path": self._display_path(ctx, user, role, resolved),
        }
