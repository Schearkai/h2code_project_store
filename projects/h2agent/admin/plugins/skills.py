"""
# h2agent 技能目录与启停 / h2agent skill catalog and toggles

合并仓库共享技能与工作区自定义技能、解析 SKILL.md frontmatter，并按用户启停单个技能。
Merge repo shared and workspace custom skills, parse SKILL.md frontmatter, and toggle per user.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import _pkg


def _skill_frontmatter(text: str) -> dict[str, str]:
    """# 解析 SKILL.md frontmatter 的 name/description。Parse skill frontmatter."""
    meta: dict[str, str] = {}
    if not text.startswith("---"):
        return meta
    parts = text.split("---", 2)
    if len(parts) < 3:
        return meta
    for line in parts[1].splitlines():
        line = line.strip()
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip().strip('"').strip("'")
        if key in {"name", "description"} and value:
            meta[key] = value
    return meta


def _skill_list(
    ctx: Any, home: Any, user: str, disabled: list[str], role: str = "system"
) -> list[dict[str, Any]]:
    """# 合并系统共享技能 + 工作区自定义技能。List shared + custom skills.

    每用户启停独立；h2code-dev 仅 system。
    """
    sources: list[tuple[Path, str]] = [
        (home.project_dir(ctx) / "dsh" / "skills", "system"),
        (_pkg()._workspace(ctx, user) / ".h2agent" / "skills", "workspace"),
    ]
    merged: dict[str, dict[str, Any]] = {}
    for skills_dir, source in sources:
        if not skills_dir.is_dir():
            continue
        for folder in sorted(skills_dir.iterdir()):
            if not folder.is_dir():
                continue
            if role != "system" and folder.name == "h2code-dev":
                continue
            skill_file = folder / "SKILL.md"
            if not skill_file.is_file():
                continue
            try:
                text = skill_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            meta = _pkg()._skill_frontmatter(text)
            name = meta.get("name") or folder.name
            merged[folder.name] = {
                "name": name,
                "dir": folder.name,
                "description": meta.get("description", "")[:600],
                "path": str(skill_file.relative_to(home.repo_root(ctx)))
                if skill_file.is_relative_to(home.repo_root(ctx))
                else str(skill_file),
                "bytes": len(text.encode("utf-8")),
                "enabled": folder.name not in disabled,
                "source": source,
                "content": text[:60000],
            }
    return [merged[key] for key in sorted(merged)]


def toggle_skill(ctx: Any, user: str, role: str, name: str, enabled: bool) -> dict[str, Any]:
    """# 开关当前用户的单个技能（同步用户 skills 目录）。Toggle one skill for the current user."""
    home = _pkg()._home(ctx)
    available = {item["dir"] for item in _pkg()._skill_list(ctx, home, user, [], role)}
    wanted = str(name or "").strip()
    if wanted not in available:
        raise ValueError("unknown skill: " + wanted)
    disabled = set(_pkg()._assets(ctx, user, role).get("skills_disabled") or [])
    if enabled:
        disabled.discard(wanted)
    else:
        disabled.add(wanted)
    _pkg()._set_assets(ctx, user, role, skills_disabled=sorted(disabled))
    home.ensure_user(ctx, user, role)
    lanes = _pkg()._reload_user(ctx, user, role)
    try:
        store = ctx.module.load_module("h2agent/admin/store")
        store.audit(ctx, user, role, "plugin.skill", wanted, enabled=bool(enabled), lanes=lanes)
    except Exception:  # noqa: BLE001 - best-effort audit
        pass
    result = _pkg().catalog(ctx, user, role)
    result["lanes_closed"] = lanes
    return result
