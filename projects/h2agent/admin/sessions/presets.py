"""
# h2agent 插件提供的会话模式发现 / Generic plugin-provided session presets

不写死任何第三方插件或模式名：扫描当前用户已启用 DSH profile 插件包内的
presets/<id>.patch.yml，把插件自带的模式加入可用模式，并把对应 patch 交给 DSH 泳道。
Discover presets/<id>.patch.yml shipped by enabled profile plugin packages and expose them as
available session presets (generic; no plugin-specific hardcoding).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .constants import PRESETS, SYSTEM_ONLY_PRESETS, allowed_presets

BASE_META: dict[str, dict[str, str]] = {
    "standard": {
        "name": "标准模式",
        "description": (
            "处理代码、文件和资料，适合大多数任务。Agent 会按需使用检索、编辑、终端等工具。"
        ),
    },
    "chat": {
        "name": "仅对话",
        "description": "只进行纯对话，不调用工具；适合问答、草稿与纯文本任务。",
    },
    "ptc": {
        "name": "PTC 模式（仅 system）",
        "description": (
            "请求头仅 run_code，SDK 内可调用全部 host 工具（含 h2code MCP、memory_search、"
            "bash、skill 等）；适合批量调用与结果加工。"
        ),
    },
    "minimal": {
        "name": "极简模式",
        "description": "Agent 使用终端和图片读取工具，并支持上下文压缩，适合测试和对比基础表现。",
    },
    "cordis": {
        "name": "创造模式",
        "description": (
            "用对话定制 H2Agent / DSH：让 Agent 编写插件、添加新功能或界面；"
            "也能组合工具和提示词，创建自己的模式。"
        ),
    },
}


def _home(ctx: Any) -> Any:
    """# 读取 Home 单例；测试/无上下文时返回 None。Home singleton if available."""
    try:
        return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)
    except Exception:  # noqa: BLE001 - discovery degrades to base presets
        return None


def _profile_dir(ctx: Any, user: str) -> Path | None:
    """# 当前用户 sdk-preset profile 目录。Current user profile dir."""
    home = _home(ctx)
    if home is None or not user:
        return None
    try:
        return Path(home.user_home(ctx, user)) / "profiles" / "sdk-preset"
    except Exception:  # noqa: BLE001 - base presets only
        return None


def _enabled_packages(profile: Path) -> set[str]:
    """# profile 已启用的 bundles（缺失时退回依赖集合）。Enabled bundles (fallback deps)."""
    try:
        pkg = json.loads((profile / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(pkg, dict):
        return set()
    dsh = pkg.get("dsh") if isinstance(pkg.get("dsh"), dict) else {}
    prof = dsh.get("profile") if isinstance(dsh.get("profile"), dict) else {}
    bundles = prof.get("bundles")
    if isinstance(bundles, list):
        return {str(item) for item in bundles}
    deps = pkg.get("dependencies")
    return {str(item) for item in deps} if isinstance(deps, dict) else set()


def _package_dirs(node_modules: Path) -> list[tuple[str, Path]]:
    """# 枚举 node_modules 包目录（含 @scope/name）。Enumerate package dirs."""
    out: list[tuple[str, Path]] = []
    if not node_modules.is_dir():
        return out
    for child in sorted(node_modules.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if child.name.startswith("@"):
            for sub in sorted(child.iterdir()):
                if sub.is_dir():
                    out.append((child.name + "/" + sub.name, sub))
        else:
            out.append((child.name, child))
    return out


def _strip_quotes(value: str) -> str:
    """# 去掉 YAML 标量两端引号。Strip surrounding quotes."""
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        return text[1:-1]
    return text


def _parse_preset_meta(patch: Path, preset_id: str) -> dict[str, Any]:
    """# 从预设 patch 提取展示用 name/description/order；失败回退 id。Parse display meta."""
    try:
        text = patch.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    name = ""
    desc = ""
    order = 99
    pattern = r"(?m)^\s+id:\s*['\"]?" + re.escape(preset_id) + r"['\"]?\s*$"
    m = re.search(pattern, text)
    if m:
        tail = text[m.end() :]
        mn = re.search(r"(?m)^\s+name:\s*(.+?)\s*$", tail)
        md = re.search(r"(?m)^\s+description:\s*(.+?)\s*$", tail)
        mo = re.search(r"(?m)^\s+order:\s*(\d+)\s*$", tail)
        if mn:
            name = _strip_quotes(mn.group(1))
        if md:
            desc = _strip_quotes(md.group(1))
        if mo:
            try:
                order = int(mo.group(1))
            except ValueError:
                order = 99
    return {
        "id": preset_id,
        "name": name or preset_id,
        "description": desc,
        "order": order,
    }


def plugin_presets(ctx: Any, user: str) -> list[dict[str, Any]]:
    """# 发现当前用户已启用插件提供的模式。Discover plugin-provided presets."""
    profile = _profile_dir(ctx, user)
    if profile is None or not profile.is_dir():
        return []
    enabled = _enabled_packages(profile)
    if not enabled:
        return []
    out: list[dict[str, Any]] = []
    for pkg_name, pkg_dir in _package_dirs(profile / "node_modules"):
        if pkg_name not in enabled:
            continue
        presets_dir = pkg_dir / "presets"
        if not presets_dir.is_dir():
            continue
        for patch in sorted(presets_dir.glob("*.patch.yml")):
            preset_id = patch.name[: -len(".patch.yml")]
            if not preset_id or preset_id in PRESETS:
                continue
            meta = _parse_preset_meta(patch, preset_id)
            meta["plugin"] = pkg_name
            meta["patch"] = str(patch)
            out.append(meta)
    out.sort(key=lambda item: (int(item.get("order") or 99), str(item.get("id") or "")))
    return out


def available_presets(ctx: Any, user: str, role: str = "user") -> list[str]:
    """# 可用模式 = 基础模式（按角色）+ 已启用插件提供的模式（仅 system）。Available presets."""
    base = allowed_presets(role)
    if str(role) != "system":
        return base
    out = list(base)
    for item in plugin_presets(ctx, user):
        pid = str(item.get("id") or "")
        if pid and pid not in out:
            out.append(pid)
    return out


def preset_meta(ctx: Any, user: str, role: str = "user") -> dict[str, dict[str, Any]]:
    """# 模式展示元数据：基础模式 + 当前角色可用的插件模式。Preset display metadata."""
    out: dict[str, dict[str, Any]] = {}
    for pid in PRESETS:
        meta = dict(BASE_META.get(pid) or {"name": pid, "description": ""})
        meta.update(
            {
                "id": pid,
                "plugin": "",
                "system_only": pid in SYSTEM_ONLY_PRESETS,
                "description": meta.get("description", ""),
            }
        )
        out[pid] = meta
    if str(role) != "system":
        return out
    for item in plugin_presets(ctx, user):
        pid = str(item.get("id") or "")
        if not pid or pid in out:
            continue
        out[pid] = {
            "id": pid,
            "name": str(item.get("name") or pid),
            "description": str(item.get("description") or ""),
            "order": int(item.get("order") or 99),
            "plugin": str(item.get("plugin") or ""),
            "system_only": True,
        }
    return out


def preset_patch_path(ctx: Any, user: str, preset: str) -> str:
    """# 选定模式对应的插件预设 patch 路径；基础模式返回空串。Plugin preset patch path."""
    if preset in PRESETS:
        return ""
    for item in plugin_presets(ctx, user):
        if str(item.get("id") or "") == preset:
            return str(item.get("patch") or "")
    return ""
