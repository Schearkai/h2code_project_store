"""
# h2agent 工作区环境：.h2agent 资产、.tmp 临时区、.git 自动快照与手动 git / workspace env

每个用户工作区 .h2/workspace/<user>/ 内维护：
- .h2agent/assets.json：本用户启用/关闭的系统资产（skills/tools/plugins/mcp）；
- .h2agent/mcp.json：用户自定义 MCP 服务器定义；
- .h2agent/skills/<name>/SKILL.md：用户自定义技能；
- .tmp/：临时文件与删除区，每轮结束自动清空，git 忽略；
- .git/ + .gitignore：自动快照代码/文档（排除图片/视频/.tmp/缓存），也允许工作区内安全手动 git。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

AGENT_DIR = ".h2agent"
ASSETS_FILE = "assets.json"
USER_MCP_FILE = "mcp.json"
CUSTOM_SKILLS_DIR = "skills"
TMP_DIR = ".tmp"
ASSET_KEYS = ("skills_disabled", "tools_disabled", "plugins_disabled", "mcp_disabled")
FEATURES_FILE = "features.json"
FEATURE_KEYS = ("memory", "skill_learning", "whale")
GITIGNORE_MARKER = "# h2agent workspace ignores (managed)"
MEDIA_PATTERNS = (
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.webp",
    "*.bmp",
    "*.ico",
    "*.tif",
    "*.tiff",
    "*.svg",
    "*.heic",
    "*.avif",
    "*.mp4",
    "*.mov",
    "*.webm",
    "*.avi",
    "*.mkv",
    "*.flv",
    "*.wmv",
    "*.m4v",
    "*.mpg",
    "*.mpeg",
    "*.3gp",
    "*.mp3",
    "*.wav",
    "*.flac",
    "*.aac",
    "*.ogg",
)
GITIGNORE_LINES = (
    GITIGNORE_MARKER,
    ".tmp/",
    ".h2agent-agent-bridge.json",
    ".DS_Store",
    "node_modules/",
    ".venv/",
    "__pycache__/",
    "*.pyc",
    "*.log",
    "*.sqlite3*",
    "*.db",
    "dist/",
    "build/",
    "*.tmp",
) + MEDIA_PATTERNS


def _write_json(path: Path, data: Any) -> None:
    """# 原子写 JSON。Write JSON atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + path.name + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    os.replace(temp, path)


def _read_json(path: Path) -> dict[str, Any]:
    """# 读 JSON（失败返回空 dict）。Read JSON or empty dict."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - optional workspace config
        return {}
    return data if isinstance(data, dict) else {}


def default_assets() -> dict[str, list[str]]:
    """# 默认资产状态（全部启用）。Default asset toggles (all enabled)."""
    return {key: [] for key in ASSET_KEYS}


def _clean_list(value: Any) -> list[str]:
    """# 规范化禁用清单。Normalize a disabled-name list."""
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = str(item).strip()
        if text and text not in out:
            out.append(text)
    return out


def read_assets(workspace: Path) -> dict[str, list[str]]:
    """# 读工作区资产开关；缺省为空（启用）。Read workspace asset toggles."""
    data = _read_json(workspace / AGENT_DIR / ASSETS_FILE)
    out = default_assets()
    for key in ASSET_KEYS:
        out[key] = _clean_list(data.get(key))
    return out


def write_assets(workspace: Path, assets: Mapping[str, Any]) -> dict[str, list[str]]:
    """# 写工作区资产开关。Write workspace asset toggles."""
    out = default_assets()
    for key in ASSET_KEYS:
        out[key] = _clean_list(assets.get(key))
    _write_json(workspace / AGENT_DIR / ASSETS_FILE, out)
    return out


def migrate_assets(workspace: Path, settings: Mapping[str, Any] | None) -> dict[str, list[str]]:
    """# 旧 settings 的开关迁移到 .h2agent/assets.json（已存在则不覆盖）。Migrate legacy toggles."""
    path = workspace / AGENT_DIR / ASSETS_FILE
    if path.is_file():
        return read_assets(workspace)
    legacy = settings if isinstance(settings, Mapping) else {}
    assets = default_assets()
    for key in ("skills_disabled", "tools_disabled", "plugins_disabled"):
        assets[key] = _clean_list(legacy.get(key))
    mcp_disabled = _clean_list(legacy.get("mcp_disabled"))
    if legacy.get("mcp_enabled") is False and "h2codedev" not in mcp_disabled:
        mcp_disabled.append("h2codedev")
    assets["mcp_disabled"] = mcp_disabled
    return write_assets(workspace, assets)


def read_user_mcp(workspace: Path) -> list[dict[str, Any]]:
    """# 读工作区自定义 MCP 定义。Read workspace custom MCP servers."""
    data = _read_json(workspace / AGENT_DIR / USER_MCP_FILE)
    servers = data.get("servers")
    if not isinstance(servers, list):
        return []
    return [dict(item) for item in servers if isinstance(item, dict)]


def write_user_mcp(workspace: Path, servers: list[dict[str, Any]]) -> None:
    """# 写工作区自定义 MCP 定义。Write workspace custom MCP servers."""
    _write_json(workspace / AGENT_DIR / USER_MCP_FILE, {"version": 1, "servers": servers})


def custom_skill_names(workspace: Path) -> list[str]:
    """# 用户自定义技能目录名。Custom skill folder names."""
    root = workspace / AGENT_DIR / CUSTOM_SKILLS_DIR
    if not root.is_dir():
        return []
    return sorted(
        item.name
        for item in root.iterdir()
        if item.is_dir() and (item / "SKILL.md").is_file()
    )


def default_features() -> dict[str, Any]:
    """# 默认功能开关：记忆与技能学习均默认关闭。Default user feature flags (off)."""
    return {"version": 1, "memory": False, "skill_learning": False, "whale": False, "plugins": {}}


def _features_path(workspace: Path) -> Path:
    """# 用户功能开关文件路径。Feature flags path in workspace."""
    return workspace / AGENT_DIR / FEATURES_FILE


def read_features(workspace: Path) -> dict[str, Any]:
    """# 读取用户功能开关，缺失键按默认关闭补齐。Read per-user feature flags."""
    out = default_features()
    data = _read_json(_features_path(workspace))
    for key in FEATURE_KEYS:
        if key in data:
            out[key] = bool(data[key])
    raw_plugins = data.get("plugins")
    if isinstance(raw_plugins, dict):
        out["plugins"] = {str(k): bool(v) for k, v in raw_plugins.items()}
    if isinstance(data.get("updated_at"), str):
        out["updated_at"] = data["updated_at"]
    return out


def write_features(workspace: Path, patch: Mapping[str, Any]) -> dict[str, Any]:
    """# 更新用户功能开关（memory/skill_learning/whale 布尔值 + 原生插件 plugins 映射）。Update features."""
    out = read_features(workspace)
    for key in FEATURE_KEYS:
        if key in patch:
            out[key] = bool(patch[key])
    if isinstance(patch.get("plugins"), Mapping):
        # 原生插件开关映射按完整 map 替换（调用方传入当前 map + 修改），否则无法删除键
        # （卸载插件时清理 plugins[id] 会被旧值合并回来）。
        out["plugins"] = {str(key): bool(value) for key, value in patch["plugins"].items()}
    out["version"] = 1
    out["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    path = _features_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    return out


def ensure_layout(
    workspace: Path,
    *,
    settings: Mapping[str, Any] | None = None,
    init_git: bool = True,
    bootstrap_dir: Path | None = None,
) -> dict[str, Any]:
    """# 幂等准备工作区布局：bootstrap 模板、.tmp/.h2agent/.gitignore/.git 与资产迁移。Ensure layout."""
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / TMP_DIR).mkdir(parents=True, exist_ok=True)
    agent_dir = workspace / AGENT_DIR
    agent_dir.mkdir(parents=True, exist_ok=True)
    (agent_dir / CUSTOM_SKILLS_DIR).mkdir(parents=True, exist_ok=True)
    _apply_bootstrap(workspace, bootstrap_dir, settings)
    assets = migrate_assets(workspace, settings)
    if not (agent_dir / FEATURES_FILE).is_file():
        write_features(workspace, {})
    if not (agent_dir / USER_MCP_FILE).is_file():
        _write_json(agent_dir / USER_MCP_FILE, {"version": 1, "servers": []})
    _ensure_gitignore(workspace)
    git_ready = False
    if init_git:
        git_ready = _ensure_git(workspace)
    return {"workspace": str(workspace), "assets": assets, "git": git_ready}


def _apply_bootstrap(
    workspace: Path,
    bootstrap_dir: Path | None,
    settings: Mapping[str, Any] | None,
) -> None:
    """# 从 bootstrap/workspace 模板补齐缺失文件（不覆盖用户已有内容）。Apply bootstrap templates."""
    if bootstrap_dir is None:
        return
    template = bootstrap_dir / "workspace"
    if not template.is_dir():
        return
    ignore_src = template / ".gitignore"
    if ignore_src.is_file() and not (workspace / ".gitignore").is_file():
        shutil.copy2(ignore_src, workspace / ".gitignore")
    agent_src = template / AGENT_DIR
    if agent_src.is_dir():
        for item in agent_src.iterdir():
            target = workspace / AGENT_DIR / item.name
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                for child in item.iterdir():
                    if child.is_file() and not (target / child.name).exists():
                        shutil.copy2(child, target / child.name)
            elif item.is_file() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
    assets_path = workspace / AGENT_DIR / ASSETS_FILE
    if assets_path.is_file() and settings:
        data = _read_json(assets_path)
        legacy_has = any(
            settings.get(key)
            for key in ("skills_disabled", "tools_disabled", "plugins_disabled", "mcp_disabled")
        )
        if legacy_has and not any(
            data.get(key)
            for key in ("skills_disabled", "tools_disabled", "plugins_disabled", "mcp_disabled")
        ):
            assets_path.unlink(missing_ok=True)


def _ensure_gitignore(workspace: Path) -> None:
    """# 写/补充托管 .gitignore 段（不破坏用户已有规则）。Ensure managed .gitignore block."""
    path = workspace / ".gitignore"
    existing = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    if GITIGNORE_MARKER in existing:
        present = set(existing.splitlines())
        missing = [line for line in GITIGNORE_LINES if line not in present]
        if missing:
            prefix = "" if existing.endswith(chr(10)) else chr(10)
            path.write_text(existing + prefix + chr(10).join(missing) + chr(10), encoding="utf-8")
        return
    prefix = "" if not existing or existing.endswith(chr(10)) else chr(10)
    block = GITIGNORE_LINES
    if existing:
        block = (GITIGNORE_MARKER,) + GITIGNORE_LINES[1:]
    else:
        block = GITIGNORE_LINES
    path.write_text(existing + prefix + chr(10).join(block) + chr(10), encoding="utf-8")


def _git_env() -> dict[str, str]:
    """# 隔离且禁用 hooks/gpg/全局配置的 git 环境。Safe isolated git env."""
    env = os.environ.copy()
    env.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_AUTHOR_NAME": "H2Agent",
            "GIT_AUTHOR_EMAIL": "h2agent@local",
            "GIT_COMMITTER_NAME": "H2Agent",
            "GIT_COMMITTER_EMAIL": "h2agent@local",
            "GIT_CONFIG_NOSYSTEM": "1",
        }
    )
    return env


def _git(
    workspace: Path, args: list[str], *, timeout: int = 30
) -> subprocess.CompletedProcess[str]:
    """# 在工作区内运行 git（无 hooks/全局配置）。Run git inside workspace."""
    safe_args = [
        "-c",
        "core.hooksPath=" + os.devnull,
        "-c",
        "commit.gpgsign=false",
        "-c",
        "user.name=H2Agent",
        "-c",
        "user.email=h2agent@local",
        *args,
    ]
    return subprocess.run(
        ["git", *safe_args],
        cwd=str(workspace),
        env=_git_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def _ensure_git(workspace: Path) -> bool:
    """# 无 .git 时初始化工作区仓库。Init workspace git repo when missing."""
    if shutil.which("git") is None:
        return False
    git_dir = workspace / ".git"
    if (git_dir / "HEAD").is_file():
        return True
    proc = _git(workspace, ["init", "-q"])
    return proc.returncode == 0 and (git_dir / "HEAD").is_file()


def clean_tmp(workspace: Path) -> dict[str, Any]:
    """# 清空 workspace/.tmp（保留目录）。Clean workspace .tmp contents."""
    tmp = workspace / TMP_DIR
    if not tmp.is_dir():
        return {"removed": 0, "bytes": 0}
    removed = 0
    total = 0
    for item in list(tmp.iterdir()):
        try:
            if item.is_dir() and not item.is_symlink():
                total += sum(f.stat().st_size for f in item.rglob("*") if f.is_file())
                shutil.rmtree(item, ignore_errors=True)
            else:
                total += item.stat().st_size if item.exists() else 0
                item.unlink(missing_ok=True)
            removed += 1
        except OSError:
            continue
    return {"removed": removed, "bytes": total}


def snapshot(
    workspace: Path,
    *,
    message: str = "",
    session_id: str = "",
    settings: Mapping[str, Any] | None = None,
    bootstrap_dir: Path | None = None,
) -> dict[str, Any]:
    """# 自动快照：初始化 + git add -A + commit（.gitignore 排除媒体/.tmp）。Auto snapshot workspace."""
    try:
        ensure_layout(workspace, settings=settings, init_git=True, bootstrap_dir=bootstrap_dir)
    except OSError as exc:
        return {"ok": False, "reason": "layout:" + str(exc)[:120]}
    if not (workspace / ".git" / "HEAD").is_file():
        return {"ok": False, "reason": "git-unavailable"}
    status = _git(workspace, ["status", "--porcelain"])
    if status.returncode != 0:
        return {"ok": False, "reason": "status:" + (status.stderr or "").strip()[:160]}
    if not status.stdout.strip():
        return {"ok": True, "commit": "", "files": []}
    added = _git(workspace, ["add", "-A"])
    if added.returncode != 0:
        return {"ok": False, "reason": "add:" + (added.stderr or "").strip()[:160]}
    # 运行期回环桥接文件（含临时 token）永不入库；已误入库的历史索引在这里清理。
    bridge_file = ".h2agent-agent-bridge.json"
    tracked_bridge = _git(workspace, ["ls-files", "--", bridge_file])
    if tracked_bridge.stdout.strip():
        _git(workspace, ["rm", "--cached", "-q", "--ignore-unmatch", "--", bridge_file])
    staged = _git(workspace, ["diff", "--cached", "--name-only"])
    files = [line for line in staged.stdout.splitlines() if line.strip()]
    if not files:
        return {"ok": True, "commit": "", "files": []}
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    text = message.strip() or (
        "h2agent snapshot " + stamp + ((" · " + session_id) if session_id else "")
    )
    committed = _git(workspace, ["commit", "--no-verify", "-q", "-m", text[:300]])
    if committed.returncode != 0:
        detail = (committed.stderr or committed.stdout or "").strip()[:200]
        return {"ok": False, "reason": "commit:" + detail, "files": files}
    rev = _git(workspace, ["rev-parse", "--short", "HEAD"])
    return {"ok": True, "commit": rev.stdout.strip(), "files": files, "message": text[:300]}
