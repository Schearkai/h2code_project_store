"""
# h2agent 插件来源检查 / h2agent plugin source inspection

解析本地路径、GitHub 仓库与 npm 包来源，返回插件元数据、文件列表与 README 摘要。
Resolve local, GitHub and npm plugin sources, returning metadata, files and README excerpt.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path
from typing import Any

from .common import _pkg
from .constants import PLUGIN_SPEC_RE


def _github_repo(spec: str) -> tuple[str, str] | None:
    """# 解析 github:owner/repo 或 github.com URL。Parse GitHub repo spec."""
    raw = spec.strip()
    if raw.startswith("github:"):
        raw = raw[len("github:") :]
    m = re.search(r"github\.com/([^/\s]+)/([^/\s#?]+)", raw)
    if m:
        return m.group(1), m.group(2).removesuffix(".git")
    m = re.match(r"^([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", raw)
    if m and not raw.startswith("@"):
        return m.group(1), m.group(2).removesuffix(".git")
    return None


def _fetch_text(url: str, limit: int = 2 * 1024 * 1024) -> str:
    """# 抓取远程文本（限长、20s 超时）。Fetch remote text with limit and timeout."""
    req = urllib.request.Request(url, headers={"User-Agent": "h2agent/1.0", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read(limit).decode("utf-8", errors="replace")


def inspect_source(ctx: Any, user: str, role: str, spec: str) -> dict[str, Any]:
    """# 检查仓库/本地路径/npm 插件来源并返回元数据与目录。Inspect a plugin source."""
    if role != "system":
        raise PermissionError("仅 system 角色可检查插件来源")
    raw = str(spec or "").strip()
    if not raw or not PLUGIN_SPEC_RE.match(raw):
        raise ValueError(
            "来源格式非法：支持 npm 包、github:owner/repo、https://github.com/owner/repo、link:/路径、file:/路径"
        )
    kind = "npm"
    files: list[str] = []
    readme = ""
    meta: dict[str, Any] = {}
    path_text = raw
    if raw.startswith(("link:", "file:")):
        path_text = raw.split(":", 1)[1]
    local = Path(path_text).expanduser()
    if raw.startswith(("link:", "file:")) or local.exists():
        kind = "local"
        target = local if local.is_dir() else local.parent
        pkg = target / "package.json"
        if not pkg.is_file():
            raise ValueError("本地路径下未找到 package.json: " + str(target))
        meta = _pkg()._read_json(pkg)
        try:
            files = sorted(item.name for item in target.iterdir())[:80]
        except OSError:
            files = []
        for name in ("README.md", "README.zh.md", "readme.md"):
            if (target / name).is_file():
                readme = (target / name).read_text(encoding="utf-8", errors="replace")[:2500]
                break
    elif (
        raw.startswith(("github:", "https://github.com/", "http://github.com/"))
        or "github.com/" in raw
    ):
        kind = "repo"
        repo = _pkg()._github_repo(raw)
        if repo is None:
            raise ValueError("无法解析 GitHub 仓库地址: " + raw)
        owner, name = repo
        base = "https://raw.githubusercontent.com/" + owner + "/" + name + "/HEAD/"
        try:
            meta = json.loads(_pkg()._fetch_text(base + "package.json"))
        except Exception as exc:  # noqa: BLE001 - repo fetch
            raise ValueError("读取仓库 package.json 失败: " + str(exc)[:140]) from exc
        for readme_name in ("README.md", "README.zh.md", "readme.md"):
            try:
                readme = _pkg()._fetch_text(base + readme_name, 512 * 1024)[:2500]
                break
            except Exception:  # noqa: BLE001 - optional readme
                continue
        try:
            listing = json.loads(
                _pkg()._fetch_text(
                    "https://api.github.com/repos/" + owner + "/" + name + "/contents?ref=HEAD",
                    512 * 1024,
                )
            )
            if isinstance(listing, list):
                files = [str(item.get("name")) for item in listing if isinstance(item, dict)][:80]
        except Exception:  # noqa: BLE001 - optional listing
            files = []
    else:
        name = raw
        version = ""
        if "@" in raw and not raw.startswith("@"):
            name, version = raw.rsplit("@", 1)
        market_mod = ctx.module.load_module("h2agent/admin/market")
        meta = market_mod._npm_manifest(name, version)
    dsh = meta.get("dsh") if isinstance(meta.get("dsh"), dict) else {}
    client = dsh.get("client") if isinstance(dsh.get("client"), dict) else {}
    return {
        "ok": True,
        "kind": kind,
        "name": str(meta.get("name") or raw),
        "version": str(meta.get("version") or ""),
        "description": str(meta.get("description") or "")[:400],
        "has_bundle": isinstance(dsh.get("bundle"), dict),
        "client_platform": str(client.get("platform") or ""),
        "engines_dsh": str((meta.get("engines") or {}).get("dsh") or "")
        if isinstance(meta.get("engines"), dict)
        else "",
        "peer": meta.get("peerDependencies")
        if isinstance(meta.get("peerDependencies"), dict)
        else {},
        "files": files,
        "readme": readme,
        "install_spec": raw,
    }
