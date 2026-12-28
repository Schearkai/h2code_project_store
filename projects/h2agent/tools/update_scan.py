#!/usr/bin/env python3
"""
# h2agent 更新扫描工具 / h2agent update scanner

给后续 agent 只读扫描当前更新范围内的事项：DSH SDK（pin/已安装/runtime dsh/最新预发布版）、h2agent 自带
插件（plugins/index.json 的 zip/版本/sha 校验）、官方插件目录（--check-official，仅 4 个官方插件；第三方
市场插件不检查）、MCP 工具目录一致性、关键文档；可选更新 config.json 版本号。
官方插件（h2agent-learning、h2agent-whale、browser-use、computer-use）的兼容性检查/更新/重传按
docs/UPDATE_GUIDE.md §3；第三方插件市场下载的插件不在范围。旧版官方插件/模型/Gaps 检查仍保留在 --legacy 或旧参数下。

用法：
  python3 project/h2agent/tools/update_scan.py
  python3 project/h2agent/tools/update_scan.py --check-sdk
  python3 project/h2agent/tools/update_scan.py --check-sdk --check-official
  python3 project/h2agent/tools/update_scan.py --json
  python3 project/h2agent/tools/update_scan.py --legacy
  python3 project/h2agent/tools/update_scan.py --bump-version 0.2.0
  # 旧范围（官方插件/模型）仅保留兼容：
  python3 project/h2agent/tools/update_scan.py --check-model
  python3 project/h2agent/tools/update_scan.py --check-browser-use
  python3 project/h2agent/tools/update_scan.py --update-model
  python3 project/h2agent/tools/update_scan.py --strict

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

MODEL_NAME = "bge-small-zh-v1.5"
MODEL_API = "https://huggingface.co/api/models/Xenova/" + MODEL_NAME
MODEL_BASE = "https://huggingface.co/Xenova/" + MODEL_NAME + "/resolve/main/"
MODEL_FILES = [
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "vocab.txt",
    "onnx/model.onnx",
]
SEMVER = re.compile(r"^[0-9]+[.][0-9]+[.][0-9]+(?:-[0-9A-Za-z.-]+)?$")
TIMEOUT = 25
BROWSER_USE_PLUGIN_ID = "browser-use"
BROWSER_USE_LATEST_API = "https://api.github.com/repos/browser-use/browser-use/releases/latest"
BROWSER_USE_LATEST_WEB = "https://github.com/browser-use/browser-use/releases/latest"
OFFICIAL_PLUGIN_IDS = ("h2agent-learning", "h2agent-whale", "browser-use", "computer-use")
OFFICIAL_PLUGIN_BASE = "https://schear.cn/api"
OFFICIAL_PLUGIN_ENV = "H2CODE_OFFICIAL_PLUGIN_BASE"


def project_root() -> Path:
    """# h2agent 项目目录。h2agent project directory."""
    return Path(__file__).resolve().parents[1]


def model_dir(project: Path) -> Path:
    """# 统一学习插件解压后的 BGE 模型目录。Extracted memory model dir."""
    return project / ".h2" / "plugins" / "h2agent-learning" / "models" / MODEL_NAME


def repo_root(project: Path) -> Path:
    """# 仓库根目录。Repository root."""
    return project.parents[1]


def read_json(path: Path, default: Any = None) -> Any:
    """# 读 JSON；失败返回默认值。Read JSON safely."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return default


def write_json(path: Path, data: Any) -> None:
    """# 原子写 JSON。Atomic JSON write."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    tmp.replace(path)


def run_cmd(cmd: list[str], timeout: int = 20) -> dict[str, Any]:
    """# 运行只读命令并返回退出码/输出。Run a read-only command."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return {
            "ok": proc.returncode == 0,
            "code": proc.returncode,
            "stdout": (proc.stdout or "").strip()[:400],
            "stderr": (proc.stderr or "").strip()[:300],
        }
    except Exception as exc:  # noqa: BLE001 - diagnostics best effort
        return {"ok": False, "code": -1, "stdout": "", "stderr": type(exc).__name__}


def scan_config(project: Path) -> dict[str, Any]:
    """# 扫描 config.json 与 requirements。Scan config and pinned SDK."""
    config = read_json(project / "config.json", {}) or {}
    req_path = project / "requirements.txt"
    req_lines = []
    sdk_pin = ""
    if req_path.is_file():
        for line in req_path.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            req_lines.append(text)
            if "deepseek-harness-sdk" in text:
                sdk_pin = text
    return {
        "name": str(config.get("name") or ""),
        "version": str(config.get("version") or ""),
        "requirements": req_lines,
        "sdk_pin": sdk_pin,
    }


def _dist_version(dist_name: str) -> str:
    """# 从当前 Python 的 site-packages 读取已安装发行版版本（不依赖 importlib）。Installed dist version."""
    normalized = dist_name.replace("-", "_")
    bases: list[Path] = []
    for key in ("purelib", "platlib"):
        try:
            bases.append(Path(sysconfig.get_path(key)))
        except Exception:  # noqa: BLE001 - sysconfig best effort
            pass
    for entry in sys.path:
        if entry:
            bases.append(Path(entry))
    for base in bases:
        for match in sorted(base.glob(normalized + "-*.dist-info")):
            version = match.name[len(normalized) + 1 :].split(".dist-info", 1)[0]
            if version:
                return version
    return ""


def scan_installed_sdk(project: Path, repo: Path) -> dict[str, Any]:
    """# 扫描当前 Python 环境中的 SDK/runtime 与 bundled dsh。Scan installed SDK/runtime."""
    out: dict[str, Any] = {
        "sdk_installed": "",
        "sdk_dist": "",
        "runtime_installed": "",
        "dsh_bin": "",
        "dsh_version": "",
    }
    out["sdk_installed"] = _dist_version("deepseek-harness-sdk")
    out["runtime_installed"] = _dist_version("deepseek-harness-runtime-bin")
    if not out["sdk_installed"]:
        for base in (repo / ".venv", project / ".venv"):
            matches = sorted(
                (base / "lib").glob("python*/site-packages/deepseek_harness-*.dist-info")
            )
            if matches:
                name = matches[0].name
                out["sdk_dist"] = str(matches[0])
                out["sdk_installed"] = name.split("deepseek_harness-", 1)[-1].split(".dist-info")[0]
                break
    candidates: list[str] = []
    explicit = os.environ.get("H2AGENT_DSH_BIN", "").strip()
    if explicit:
        candidates.append(explicit)
    try:
        scripts = Path(sysconfig.get_path("scripts"))
        candidates.extend([str(scripts / "dsh"), str(scripts / "dsh.exe")])
    except Exception:  # noqa: BLE001 - sysconfig best effort
        pass
    candidates.extend(
        [
            str(repo / ".venv" / "bin" / "dsh"),
            str(repo / ".venv" / "Scripts" / "dsh.exe"),
            shutil.which("dsh") or "",
            str(Path.home() / ".npm-global" / "bin" / "dsh"),
        ]
    )
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            out["dsh_bin"] = candidate
            res = run_cmd([candidate, "--version"], timeout=15)
            if res.get("ok"):
                out["dsh_version"] = str(res.get("stdout") or "").splitlines()[0][:160]
            break
    return out


def _sha256_file(path: Path) -> str:
    """# 计算文件 SHA-256（读取失败返回空串）。Compute file SHA-256."""
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()


def scan_bundled_plugins(project: Path) -> dict[str, Any]:
    """# 扫描自带插件 zip 与 plugins/index.json 的版本/sha 一致性。Scan bundled plugins."""
    index_path = project / "plugins" / "index.json"
    index = read_json(index_path, {}) or {}
    raw_plugins = index.get("plugins") if isinstance(index.get("plugins"), list) else []
    items: list[dict[str, Any]] = []
    for raw in raw_plugins:
        if not isinstance(raw, dict):
            continue
        file_name = str(raw.get("file") or "")
        path = project / "plugins" / file_name
        exists = path.is_file()
        actual = _sha256_file(path) if exists else ""
        expected = str(raw.get("sha256") or "")
        items.append(
            {
                "id": str(raw.get("id") or ""),
                "name": str(raw.get("name") or ""),
                "version": str(raw.get("version") or ""),
                "format": str(raw.get("format") or ""),
                "core": bool(raw.get("core")),
                "defaultEnabled": bool(raw.get("defaultEnabled")),
                "file": file_name,
                "exists": exists,
                "sha256": actual,
                "sha_ok": bool(actual and expected and actual == expected),
            }
        )
    bad = [item["id"] or item["file"] for item in items if not (item["exists"] and item["sha_ok"])]
    return {
        "index": "plugins/index.json",
        "index_exists": index_path.is_file(),
        "plugins": items,
        "count": len(items),
        "mismatched": bad,
        "ok": bool(items) and not bad,
    }


def scan_plugins(project: Path) -> dict[str, Any]:
    """# 扫描本地/共享插件与技能。Scan local/shared plugins and skills."""
    plugins = []
    plugin_root = project / "dsh" / "plugins"
    if plugin_root.is_dir():
        for directory in sorted(plugin_root.iterdir()):
            if not directory.is_dir():
                continue
            pkg = read_json(directory / "package.json", {}) or {}
            plugins.append(
                {
                    "name": str(pkg.get("name") or directory.name),
                    "version": str(pkg.get("version") or ""),
                    "description": str(pkg.get("description") or "")[:160],
                    "patch": (directory / "cordis.patch.yml").is_file(),
                    "entry": (directory / "lib" / "index.js").is_file(),
                    "source": str(directory.relative_to(project)),
                }
            )
    shared = read_json(project / "bootstrap" / "shared" / "plugins.json", {}) or {}
    skills = []
    skills_root = project / "dsh" / "skills"
    if skills_root.is_dir():
        for directory in sorted(skills_root.iterdir()):
            if directory.is_dir() and (directory / "SKILL.md").is_file():
                skills.append(directory.name)
    local_plugins = (
        [path.name for path in (project / ".h2" / "plugins").iterdir()]
        if (project / ".h2" / "plugins").is_dir()
        else []
    )
    return {
        "plugins": plugins,
        "shared_manifest": shared.get("plugins") or [],
        "skills": skills,
        "h2_plugins_synced": sorted(local_plugins),
    }


def scan_mcp(project: Path) -> dict[str, Any]:
    """# 扫描 h2code-dev MCP 工具与前端目录常量是否一致。Scan MCP tools consistency."""
    tools: list[str] = []
    server = project / "dsh" / "mcp" / "h2code_dev.py"
    if server.is_file():
        raw = server.read_text(encoding="utf-8")
        names = re.findall(r"""["']name["']\s*:\s*["'](h2code_[a-z_]+)["']""", raw)
        if not names:
            names = re.findall(r"h2code_[a-z_]+", raw)
        tools = sorted(set(names))
    catalog = project / "admin" / "plugins" / "constants.py"
    listed: list[str] = []
    if catalog.is_file():
        listed = sorted(set(re.findall(r"h2code_[a-z_]+", catalog.read_text(encoding="utf-8"))))
    return {
        "server": str(server.relative_to(project)) if server.is_file() else "",
        "server_tools": tools,
        "catalog_tools": listed,
        "missing_in_catalog": sorted(set(tools) - set(listed)),
        "missing_in_server": sorted(set(listed) - set(tools)),
    }


def scan_model(project: Path) -> dict[str, Any]:
    """# 扫描本地模型文件与 manifest。Scan vendored model."""
    directory = model_dir(project)
    manifest = read_json(directory / "manifest.json", {}) or {}
    files: dict[str, Any] = {}
    expected = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    for key, meta in expected.items():
        local = directory / key.replace("onnx/", "")
        exists = local.is_file()
        size = local.stat().st_size if exists else 0
        files[key] = {
            "exists": exists,
            "size": size,
            "expected_size": int(meta.get("size") or 0) if isinstance(meta, dict) else 0,
        }
    return {
        "name": MODEL_NAME,
        "directory": str(directory.relative_to(project)),
        "manifest": manifest,
        "files": files,
        "ok": all(item["exists"] for item in files.values()) if files else False,
    }


def scan_docs(project: Path) -> dict[str, Any]:
    """# 扫描 docs/ 与关键文档。Scan docs."""
    docs_dir = project / "docs"
    docs = sorted(path.name for path in docs_dir.glob("*.md")) if docs_dir.is_dir() else []
    gaps: list[str] = []
    done: list[str] = []
    guide = docs_dir / "UPDATE_GUIDE.md"
    if guide.is_file():
        for line in guide.read_text(encoding="utf-8").splitlines():
            if line.startswith("- [ ] "):
                gaps.append(line[6:].strip())
            elif line.startswith("- [x] ") or line.startswith("- [X] "):
                done.append(line[6:].strip())
    key_docs = ["README.md"]
    return {
        "docs": docs,
        "key_docs": {name: (project / name).is_file() for name in key_docs},
        "open_gaps": gaps,
        "done_gaps": done,
    }


def check_model_remote(project: Path, timeout: int = TIMEOUT) -> dict[str, Any]:
    """# 查询 HuggingFace 上游 revision 与 manifest 对比。Check upstream model revision."""
    manifest = read_json(model_dir(project) / "manifest.json", {}) or {}
    local_rev = str(manifest.get("upstream_revision") or "")
    out: dict[str, Any] = {
        "local_revision": local_rev,
        "upstream_revision": "",
        "update_available": False,
        "checked": False,
        "error": "",
    }
    try:
        req = urllib.request.Request(MODEL_API, headers={"User-Agent": "h2agent-update-scan/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed upstream
            data = json.loads(resp.read(512 * 1024).decode("utf-8", errors="replace"))
        upstream = str(data.get("sha") or "")
        out["upstream_revision"] = upstream
        out["checked"] = bool(upstream)
        out["update_available"] = bool(upstream and upstream != local_rev)
        if not upstream:
            out["error"] = "上游未返回 revision"
    except urllib.error.URLError as exc:
        out["error"] = "网络不可达：" + str(exc.reason)[:160]
    except Exception as exc:  # noqa: BLE001 - network diagnostic boundary
        out["error"] = type(exc).__name__ + "：" + str(exc)[:160]
    return out


def update_model(project: Path, timeout: int = 300) -> dict[str, Any]:
    """# 下载上游模型到临时目录、校验后替换仓库模型目录并更新 manifest。Update vendored model."""
    directory = model_dir(project)
    manifest_path = directory / "manifest.json"
    manifest = read_json(manifest_path, {}) or {}
    result: dict[str, Any] = {"ok": False, "files": {}, "revision": "", "error": ""}
    temp = Path(tempfile.mkdtemp(prefix="h2a-model-"))
    try:
        downloaded: dict[str, Any] = {}
        for remote in MODEL_FILES:
            url = MODEL_BASE + remote
            local_name = remote.replace("onnx/", "")
            target = temp / local_name
            req = urllib.request.Request(url, headers={"User-Agent": "h2agent-update-scan/1.0"})
            with urllib.request.urlopen(  # noqa: S310 - fixed upstream
                req, timeout=timeout
            ) as resp:
                data = resp.read()
            target.write_bytes(data)
            downloaded[remote] = {
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
            result["files"][remote] = len(data)
        remote_info = check_model_remote(project, timeout=min(timeout, 30))
        revision = str(remote_info.get("upstream_revision") or "")
        directory.mkdir(parents=True, exist_ok=True)
        for remote in MODEL_FILES:
            local_name = remote.replace("onnx/", "")
            shutil.copy2(temp / local_name, directory / local_name)
        manifest.update(
            {
                "upstream_revision": revision or str(manifest.get("upstream_revision") or ""),
                "files": downloaded,
                "vendored_at": time.strftime("%Y-%m-%d", time.localtime()),
                "note": manifest.get("note")
                or "Vendored ONNX + tokenizer; update via tools/update_scan.py.",
            }
        )
        write_json(manifest_path, manifest)
        result["revision"] = str(manifest.get("upstream_revision") or "")
        result["ok"] = True
    except Exception as exc:  # noqa: BLE001 - network/IO boundary
        result["error"] = type(exc).__name__ + "：" + str(exc)[:200]
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return result


def bump_version(project: Path, version: str) -> dict[str, Any]:
    """# 更新 config.json 的 version（不修改其他字段）。Bump config.json version."""
    version = str(version or "").strip()
    if not SEMVER.match(version):
        raise ValueError("版本号需为语义化版本（如 0.2.0 / 0.3.0-rc.1）")
    path = project / "config.json"
    data = read_json(path, {})
    if not isinstance(data, dict):
        raise ValueError("config.json 格式非法")
    old = str(data.get("version") or "")
    data["version"] = version
    write_json(path, data)
    return {"ok": True, "old": old, "new": version}


def _clean_version(value: Any) -> str:
    """# 从 tag/依赖 spec 提取版本号。Extract a version from a tag or spec."""
    text = str(value or "").strip()
    match = re.search(r"v?([0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?)", text)
    return match.group(1) if match else ""


def _version_key(value: str) -> tuple[int, int, int, int, str]:
    """# 版本排序键（正式版高于预发布）。Sort key for browser-use versions."""
    text = (_clean_version(value) or str(value or "")).split("+", 1)[0]
    base, _, pre = text.partition("-")
    nums: list[int] = []
    for part in base.split(".")[:3]:
        nums.append(int(part) if part.isdigit() else 0)
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2], 0 if pre else 1, pre)


def _requirement_versions(text: str) -> dict[str, str]:
    """# 解析 requirements 的 == 固定版本。Parse exact requirement pins."""
    out: dict[str, str] = {}
    for line in str(text or "").splitlines():
        item = line.strip()
        if not item or item.startswith("#") or "==" not in item:
            continue
        name, _, rest = item.partition("==")
        key = name.strip().lower().replace("_", "-")
        version = _clean_version(rest.split(";", 1)[0])
        if key and version:
            out[key] = version
    return out


def _dependency_versions(pkg: dict[str, Any]) -> dict[str, str]:
    """# 解析 package.json h2agent.dependencies 的固定版本。Parse plugin dependencies."""
    h2a = pkg.get("h2agent") if isinstance(pkg.get("h2agent"), dict) else {}
    raw = h2a.get("dependencies")
    rows: list[dict[str, Any]] = []
    if isinstance(raw, dict):
        rows = [
            {"name": name, **(value if isinstance(value, dict) else {"version": value})}
            for name, value in raw.items()
        ]
    elif isinstance(raw, list):
        rows = [item for item in raw if isinstance(item, dict)]
    out: dict[str, str] = {}
    for item in rows:
        name = str(item.get("name") or "").strip().lower().replace("_", "-")
        version = _clean_version(item.get("version") or item.get("spec") or "")
        if name and version:
            out[name] = version
    return out


def scan_browser_use(project: Path) -> dict[str, Any]:
    """# 读取 browser-use 插件 zip 内的上游 pin 并核对一致性。Scan browser-use pin."""
    out: dict[str, Any] = {
        "id": BROWSER_USE_PLUGIN_ID,
        "plugin_version": "",
        "release": "",
        "tag": "",
        "commit": "",
        "browser_harness": "",
        "requirements": {},
        "dependencies": {},
        "archive": "",
        "available": False,
        "migrated": False,
        "note": "",
        "consistent": False,
        "error": "",
    }
    index = read_json(project / "plugins" / "index.json", {}) or {}
    entry = next(
        (
            item
            for item in index.get("plugins") or []
            if isinstance(item, dict) and str(item.get("id") or "") == BROWSER_USE_PLUGIN_ID
        ),
        None,
    )
    if entry is None:
        # browser-use 已迁移至官网官方插件市场：不再视为错误；更新由 h2agent「官方插件」页提醒。
        out["migrated"] = True
        out["note"] = (
            "browser-use 已迁移至官方插件市场（通过 h2agent「官方插件」页安装/更新），不再随仓库内置"
        )
        return out
    archive = project / "plugins" / str(entry.get("file") or "")
    if not archive.is_file():
        out["error"] = "未找到插件 zip：" + archive.name
        return out
    out["archive"] = str(archive.relative_to(project))
    try:
        with zipfile.ZipFile(archive) as zf:
            prefix = BROWSER_USE_PLUGIN_ID + "/"
            upstream = json.loads(zf.read(prefix + "UPSTREAM.json").decode("utf-8"))
            package = json.loads(zf.read(prefix + "package.json").decode("utf-8"))
            requirements = _requirement_versions(
                zf.read(prefix + "requirements.txt").decode("utf-8", errors="replace")
            )
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        out["error"] = "读取插件元数据失败：" + type(exc).__name__ + "：" + str(exc)[:160]
        return out
    upstream_meta = upstream.get("upstream") if isinstance(upstream.get("upstream"), dict) else {}
    dependencies = _dependency_versions(package)
    release = _clean_version(upstream_meta.get("release") or upstream_meta.get("version") or "")
    tag = _clean_version(upstream_meta.get("tag") or "")
    harness = _clean_version(upstream_meta.get("browser_harness") or "")
    req_use = _clean_version(requirements.get(BROWSER_USE_PLUGIN_ID))
    req_harness = _clean_version(requirements.get("browser-harness"))
    dep_use = dependencies.get(BROWSER_USE_PLUGIN_ID, "")
    dep_harness = dependencies.get("browser-harness", "")
    use_versions = [item for item in (release, tag, req_use, dep_use) if item]
    harness_versions = [item for item in (harness, req_harness, dep_harness) if item]
    out.update(
        {
            "available": True,
            "plugin_version": str(package.get("version") or ""),
            "release": release,
            "tag": tag,
            "commit": str(upstream_meta.get("commit") or ""),
            "browser_harness": harness,
            "requirements": {
                BROWSER_USE_PLUGIN_ID: req_use,
                "browser-harness": req_harness,
            },
            "dependencies": {
                BROWSER_USE_PLUGIN_ID: dep_use,
                "browser-harness": dep_harness,
            },
            "consistent": bool(
                use_versions
                and harness_versions
                and release
                and req_use
                and dep_use
                and len(set(use_versions)) == 1
                and len(set(harness_versions)) == 1
            ),
        }
    )
    return out


def _fetch_browser_use_latest_web(timeout: int = TIMEOUT) -> tuple[str, str]:
    """# 从 GitHub release 页面重定向取 latest tag（API 限流 fallback）。Web fallback."""
    req = urllib.request.Request(
        BROWSER_USE_LATEST_WEB,
        headers={"User-Agent": "Mozilla/5.0 h2agent-update-scan"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed upstream
        final = str(resp.geturl() or "")
    match = re.search(r"/releases/tag/([^/?#]+)", final)
    if not match:
        raise RuntimeError("未找到 release tag: " + final[:160])
    return _clean_version(match.group(1)), final


def check_browser_use_remote(project: Path, timeout: int = TIMEOUT) -> dict[str, Any]:
    """# 对比 browser-use GitHub latest release 与插件固定 pin。Check latest release."""
    pin = scan_browser_use(project)
    out: dict[str, Any] = {
        "checked": False,
        "available": bool(pin.get("available")),
        "migrated": bool(pin.get("migrated")),
        "note": str(pin.get("note") or ""),
        "current": str(pin.get("release") or ""),
        "current_tag": str(pin.get("tag") or ""),
        "current_commit": str(pin.get("commit") or ""),
        "current_plugin_version": str(pin.get("plugin_version") or ""),
        "latest": "",
        "latest_url": "",
        "published_at": "",
        "update_available": False,
        "source": BROWSER_USE_LATEST_API,
        "error": str(pin.get("error") or ""),
    }
    if not pin.get("available"):
        return out
    if out["error"]:
        return out
    headers = {"User-Agent": "h2agent-update-scan/1.0", "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = "token " + token
    latest = ""
    try:
        req = urllib.request.Request(BROWSER_USE_LATEST_API, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed upstream
            data = json.loads(resp.read(512 * 1024).decode("utf-8", errors="replace"))
        latest = _clean_version(data.get("tag_name") or data.get("name") or "")
        out["latest_url"] = str(data.get("html_url") or "")
        out["published_at"] = str(data.get("published_at") or "")
    except urllib.error.HTTPError as exc:
        out["error"] = "GitHub HTTP " + str(exc.code)
    except urllib.error.URLError as exc:
        out["error"] = "网络不可达：" + str(exc.reason)[:160]
    except Exception as exc:  # noqa: BLE001 - network diagnostic boundary
        out["error"] = type(exc).__name__ + "：" + str(exc)[:160]
    if not latest and out["error"]:
        try:
            latest, final_url = _fetch_browser_use_latest_web(timeout)
            out["latest_url"] = final_url
            out["published_at"] = ""
            out["source"] = BROWSER_USE_LATEST_WEB
            out["error"] = ""
        except Exception as exc:  # noqa: BLE001 - fallback diagnostic boundary
            out["error"] = (
                out["error"] + "；网页 fallback 失败：" + type(exc).__name__ + "：" + str(exc)[:120]
            )
    out["latest"] = latest
    if latest:
        out["checked"] = True
        out["update_available"] = bool(
            out["current"] and _version_key(latest) > _version_key(out["current"])
        )
    elif not out["error"]:
        out["error"] = "GitHub 未返回 release tag"
    return out


def check_sdk_remote(project: Path, timeout: int = 45) -> dict[str, Any]:
    """# 查询 PyPI 最新预发布 SDK 并与 pin/已安装对比（只读）。Check latest SDK pre-release."""
    config = scan_config(project)
    installed = str(scan_installed_sdk(project, repo_root(project)).get("sdk_installed") or "")
    pin_line = str(config.get("sdk_pin") or "")
    pinned = pin_line.split("==", 1)[-1].strip() if "==" in pin_line else ""
    out: dict[str, Any] = {
        "checked": False,
        "latest": "",
        "current": installed or pinned,
        "installed": installed,
        "pinned": pinned,
        "update_available": False,
        "error": "",
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "index", "versions", "--pre", "deepseek-harness-sdk"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        match = re.search(r"LATEST:\s*([^\s(]+)", output)
        if not match:
            raise ValueError("pip index did not report LATEST")
        latest = match.group(1).strip()
        out["latest"] = latest
        out["checked"] = True
        out["update_available"] = bool(latest and latest not in {installed, pinned})
    except Exception as exc:  # noqa: BLE001 - network/pip best effort
        out["error"] = type(exc).__name__ + ": " + str(exc)[:200]
    return out


def scan_official_plugins(project: Path, timeout: int = TIMEOUT) -> dict[str, Any]:
    """# 查询官网官方插件目录，只保留 4 个官方插件；第三方市场插件不检查。Scan official catalog."""
    config = read_json(project / "config.json", {}) or {}
    settings = config.get("settings") if isinstance(config.get("settings"), dict) else {}
    official = (
        settings.get("official_plugins")
        if isinstance(settings.get("official_plugins"), dict)
        else {}
    )
    base = str(official.get("base_url") or OFFICIAL_PLUGIN_BASE).strip().rstrip("/")
    override = str(os.environ.get(OFFICIAL_PLUGIN_ENV) or "").strip().rstrip("/")
    if override:
        base = override
    out: dict[str, Any] = {
        "checked": False,
        "base": base,
        "plugins": [],
        "excluded_third_party": 0,
        "error": "",
    }
    if not base.startswith(("http://", "https://")):
        out["error"] = "official plugin base must be http/https"
        return out
    try:
        req = urllib.request.Request(base + "/plugins", headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(2 * 1024 * 1024)
        data = json.loads(raw.decode("utf-8"))
        items = data.get("items") if isinstance(data, dict) else []
        if not isinstance(items, list):
            raise ValueError("official plugins response missing items")
        official_items: list[dict[str, Any]] = []
        skipped = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            pid = str(item.get("plugin_id") or "")
            if pid not in OFFICIAL_PLUGIN_IDS:
                skipped += 1
                continue
            official_items.append(
                {
                    "plugin_id": pid,
                    "id": item.get("id"),
                    "name": item.get("name"),
                    "version": item.get("version"),
                    "sha256": item.get("sha256"),
                    "size": item.get("size"),
                    "filename": item.get("filename"),
                    "source": item.get("source"),
                    "approved_at": item.get("approved_at"),
                }
            )
        out["plugins"] = official_items
        out["excluded_third_party"] = skipped
        out["checked"] = True
    except Exception as exc:  # noqa: BLE001 - network best effort
        out["error"] = type(exc).__name__ + ": " + str(exc)[:200]
    return out


def build_report(project: Path, repo: Path) -> dict[str, Any]:
    """# 汇总只读扫描报告。Build read-only report."""
    config = scan_config(project)
    installed = scan_installed_sdk(project, repo)
    plugins = scan_plugins(project)
    bundled = scan_bundled_plugins(project)
    browser_use = scan_browser_use(project)
    mcp = scan_mcp(project)
    model = scan_model(project)
    docs = scan_docs(project)
    warnings: list[str] = []
    pin_line = str(config.get("sdk_pin") or "")
    pinned = pin_line.split("==", 1)[-1].strip() if "==" in pin_line else ""
    if pinned and installed.get("sdk_installed") and pinned != installed["sdk_installed"]:
        warnings.append(
            "requirements 固定 "
            + pinned
            + " 与已安装 "
            + str(installed["sdk_installed"])
            + " 不一致"
        )
    if not bundled.get("ok"):
        warnings.append(
            "自带插件 zip 与 plugins/index.json 不一致："
            + ", ".join(bundled.get("mismatched") or [])
        )
    if mcp.get("missing_in_catalog") or mcp.get("missing_in_server"):
        warnings.append(
            "MCP 工具清单与目录常量不一致，请核对 plugins/constants.py 与 h2code_dev.py"
        )
    if not docs.get("key_docs", {}).get("README.md"):
        warnings.append("缺少 README.md")
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "git": run_cmd(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], timeout=10),
        "config": config,
        "installed": installed,
        "plugins": plugins,
        "bundled_plugins": bundled,
        "browser_use": browser_use,
        "mcp": mcp,
        "model": model,
        "docs": docs,
        "warnings": warnings,
    }


def print_report(report: dict[str, Any], *, legacy: bool = False) -> None:
    """# 以可读文本输出扫描报告（默认只输出本次范围）。Print readable report."""
    config = report["config"]
    installed = report["installed"]
    print("== h2agent update scan ==")
    print("time: " + report["generated_at"])
    print("git: " + (str(report["git"].get("stdout") or "unknown")))
    print("config: " + str(config.get("name") or "") + " v" + str(config.get("version") or "?"))
    print("sdk pin: " + str(config.get("sdk_pin") or "未固定"))
    print(
        "installed sdk: "
        + str(installed.get("sdk_installed") or "未发现")
        + " | runtime-bin: "
        + str(installed.get("runtime_installed") or "未发现")
        + " | dsh: "
        + str(installed.get("dsh_version") or installed.get("dsh_bin") or "未发现")
    )
    bundled = report.get("bundled_plugins") or {}
    bundled_head = (
        "bundled plugins ("
        + str(bundled.get("count") or 0)
        + ", sha_ok="
        + str(bundled.get("ok"))
        + "):"
    )
    print(bundled_head)
    for item in bundled.get("plugins") or []:
        print(
            "  - "
            + str(item.get("id") or "?")
            + " "
            + str(item.get("version") or "?")
            + " ("
            + str(item.get("format") or "?")
            + ", core="
            + str(item.get("core"))
            + ", sha_ok="
            + str(item.get("sha_ok"))
            + ")"
        )
    mcp = report["mcp"]
    print(
        "mcp tools: "
        + ", ".join(mcp["server_tools"])
        + (
            " | mismatch " + str(mcp["missing_in_catalog"] + mcp["missing_in_server"])
            if mcp["missing_in_catalog"] or mcp["missing_in_server"]
            else ""
        )
    )
    if legacy:
        print("legacy local plugins:")
        for item in report["plugins"]["plugins"]:
            row = (
                "  - "
                + item["name"]
                + " "
                + item["version"]
                + " (patch="
                + str(item["patch"])
                + ", entry="
                + str(item["entry"])
                + ")"
            )
            print(row)
        shared = json.dumps(report["plugins"]["shared_manifest"], ensure_ascii=False)
        print("legacy shared manifest: " + shared)
        print("legacy skills: " + ", ".join(report["plugins"]["skills"]))
        browser_use = report.get("browser_use") or {}
        if browser_use.get("migrated"):
            print("legacy browser-use: migrated to official plugin market (separate update)")
        elif browser_use:
            print("legacy browser-use: plugin v" + str(browser_use.get("plugin_version") or "?"))
        model = report["model"]
        manifest = model.get("manifest") or {}
        print(
            "legacy model: "
            + str(model.get("name"))
            + " files_ok="
            + str(model.get("ok"))
            + " revision="
            + str(manifest.get("upstream_revision") or "?")
        )
        docs = report["docs"]
        print("legacy docs: " + ", ".join(docs["docs"]))
        print("legacy open gaps (" + str(len(docs["open_gaps"])) + "):")
        for item in docs["open_gaps"]:
            print("  - [ ] " + item)
        if docs["done_gaps"]:
            print("legacy done gaps: " + str(len(docs["done_gaps"])))
    if report["warnings"]:
        print("warnings:")
        for item in report["warnings"]:
            print("  ! " + item)
    print(
        "note: 默认查 SDK 更新 + 自带插件 + 框架一致性；--check-official 只查 4 个官方插件"
        "（第三方市场插件不检查）。更新 config.json 版本用 --bump-version X.Y.Z。"
    )


def main(argv: list[str] | None = None) -> int:
    """# CLI 入口。CLI entrypoint."""
    parser = argparse.ArgumentParser(description="h2agent update scanner")
    parser.add_argument("--project", default="", help="h2agent project dir (default: auto)")
    parser.add_argument("--json", action="store_true", help="print JSON report")
    parser.add_argument("--check-sdk", action="store_true", help="check latest pre-release DSH SDK")
    parser.add_argument(
        "--legacy", action="store_true", help="also print legacy official-plugin/model/gaps scan"
    )
    parser.add_argument(
        "--check-model", action="store_true", help="legacy: check upstream BGE revision"
    )
    parser.add_argument(
        "--check-official",
        action="store_true",
        help="check official plugin catalog (4 official plugins; third-party excluded)",
    )
    parser.add_argument(
        "--check-browser-use",
        action="store_true",
        help="legacy: check GitHub latest browser-use release",
    )
    parser.add_argument(
        "--update-model", action="store_true", help="download and replace vendored model"
    )
    parser.add_argument("--bump-version", default="", help="update config.json version (semver)")
    parser.add_argument("--strict", action="store_true", help="exit 1 when open gaps exist")
    parser.add_argument(
        "--gap-limit", type=int, default=0, help="also fail when open gaps >= N (0=off)"
    )
    args = parser.parse_args(argv)
    project = Path(args.project).resolve() if args.project else project_root()
    repo = repo_root(project)
    report = build_report(project, repo)
    if args.check_sdk:
        report["sdk_check"] = check_sdk_remote(project)
    if args.check_official:
        report["official_check"] = scan_official_plugins(project)
    if args.check_model:
        report["model_check"] = check_model_remote(project)
    if args.check_browser_use:
        report["browser_use_check"] = check_browser_use_remote(project)
    if args.update_model:
        report["model_update"] = update_model(project)
        report["model"] = scan_model(project)
    if args.bump_version:
        try:
            report["version_bump"] = bump_version(project, args.bump_version)
            report["config"] = scan_config(project)
        except ValueError as exc:
            report["version_bump"] = {"ok": False, "error": str(exc)}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report, legacy=args.legacy)
        if "sdk_check" in report:
            item = report["sdk_check"]
            print(
                "sdk check: checked="
                + str(item.get("checked"))
                + " current="
                + str(item.get("current"))
                + " pinned="
                + str(item.get("pinned"))
                + " latest="
                + str(item.get("latest"))
                + " available="
                + str(item.get("update_available"))
                + " "
                + str(item.get("error") or "")
            )
        if "official_check" in report:
            item = report["official_check"]
            print(
                "official plugins (catalog; third-party excluded): checked="
                + str(item.get("checked"))
                + " base="
                + str(item.get("base"))
                + " third_party_skipped="
                + str(item.get("excluded_third_party"))
                + " "
                + str(item.get("error") or "")
            )
            for plugin in item.get("plugins") or []:
                print(
                    "  - "
                    + str(plugin.get("plugin_id"))
                    + " "
                    + str(plugin.get("version"))
                    + " sha256="
                    + str(plugin.get("sha256") or "?")[:16]
                    + " source="
                    + str(plugin.get("source"))
                )
        if "model_check" in report:
            item = report["model_check"]
            print(
                "model check: checked="
                + str(item.get("checked"))
                + " local="
                + str(item.get("local_revision"))
                + " upstream="
                + str(item.get("upstream_revision"))
                + " available="
                + str(item.get("update_available"))
                + " "
                + str(item.get("error") or "")
            )
        if "browser_use_check" in report:
            item = report["browser_use_check"]
            print(
                "browser-use update check: checked="
                + str(item.get("checked"))
                + " current="
                + str(item.get("current"))
                + " latest="
                + str(item.get("latest"))
                + " available="
                + str(item.get("update_available"))
                + " "
                + str(item.get("error") or item.get("note") or "")
            )
        if "model_update" in report:
            item = report["model_update"]
            print(
                "model update: ok="
                + str(item.get("ok"))
                + " files="
                + str(item.get("files"))
                + " "
                + str(item.get("error") or "")
            )
        if "version_bump" in report:
            item = report["version_bump"]
            if item.get("ok"):
                print("version bumped: " + str(item.get("old")) + " -> " + str(item.get("new")))
            else:
                print("version bump failed: " + str(item.get("error")))
    failures = 0
    if args.strict and report["docs"]["open_gaps"]:
        failures += 1
    if args.gap_limit > 0 and len(report["docs"]["open_gaps"]) >= args.gap_limit:
        failures += 1
    if isinstance(report.get("version_bump"), dict) and report["version_bump"].get("ok") is False:
        failures += 1
    if isinstance(report.get("model_update"), dict) and report["model_update"].get("ok") is False:
        failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
