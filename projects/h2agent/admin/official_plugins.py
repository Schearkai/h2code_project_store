"""
# h2agent 官方插件市场客户端 / h2agent official plugin marketplace client

从 h2code 官网公开插件 API 拉取审批通过的插件列表，并补充本机已安装状态与可更新状态（比较远端版本与
已安装版本）；system 可一键安装或更新：重新拉取列表确认条目，下载 zip 并核对 sha256，再复用现有插件
上传安装流程（校验/解压/注册/泳道刷新/审计）。另提供 README 代理拉取，避免浏览器跨域。
官网 API 基地址优先级：H2CODE_OFFICIAL_PLUGIN_BASE > config settings.official_plugins.base_url >
https://schear.cn/api；仅允许 http/https，限制请求超时与下载/响应大小。

Fetch approved official plugins from the h2code website API and annotate installed and update
state (remote vs installed version). System users install/update by re-fetching the list,
downloading the zip, verifying sha256 and reusing the existing upload_plugin flow
(validation/extract/registry/lane refresh/audit). Also proxies README fetches to avoid browser
CORS issues. Base URL priority: H2CODE_OFFICIAL_PLUGIN_BASE > config
settings.official_plugins.base_url > https://schear.cn/api; http/https only, with timeouts and
size limits.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import http.client
import io
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_BASE_URL = "https://schear.cn/api"
ENV_BASE_URL = "H2CODE_OFFICIAL_PLUGIN_BASE"
LIST_TIMEOUT = 30.0
DOWNLOAD_TIMEOUT = 300.0
README_TIMEOUT = 60.0
LIST_MAX_BYTES = 4 * 1024 * 1024
README_MAX_BYTES = 4 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_ALLOWED_SCHEMES = frozenset({"http", "https"})


def _home(ctx: Any) -> Any:
    """# 加载 h2agent Home 单例。Load the h2agent Home singleton."""
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _settings(ctx: Any) -> dict[str, Any]:
    """# 读取项目 settings（兼容 ctx.settings 与 ctx.config.settings）。Read project settings."""
    settings = getattr(ctx, "settings", None)
    if isinstance(settings, dict):
        return settings
    config = getattr(ctx, "config", None)
    raw = getattr(config, "settings", None) if config is not None else None
    return raw if isinstance(raw, dict) else {}


def _clean_base(raw: Any) -> str:
    """# 校验并规范化官网 API 基地址（仅 http/https，无查询/片段）。Validate API base URL."""
    value = str(raw or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in _ALLOWED_SCHEMES or not parsed.netloc:
        raise ValueError("官方插件 API 基地址仅支持 http/https: " + value[:160])
    if parsed.query or parsed.fragment:
        raise ValueError("官方插件 API 基地址不能包含查询参数或片段")
    return value


def base_url(ctx: Any) -> str:
    """# 解析官网 API 基地址：环境变量 > 配置 > 默认。Resolve the official API base URL."""
    env = str(os.environ.get(ENV_BASE_URL) or "").strip()
    official = _settings(ctx).get("official_plugins")
    configured = ""
    if isinstance(official, dict):
        configured = str(official.get("base_url") or "").strip()
    return _clean_base(env or configured or DEFAULT_BASE_URL)


def _api_url(base: str, path: str) -> str:
    """# 拼接 API 地址（基地址已校验）。Join an API URL on a validated base."""
    return base.rstrip("/") + "/" + str(path or "").lstrip("/")


class _HttpOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """# 仅允许 http/https 重定向，拒绝其它协议。Follow http/https redirects only."""

    def redirect_request(
        self,
        req: Any,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Any:
        """# 校验重定向目标协议后再交给 urllib。Validate redirect scheme."""
        parsed = urllib.parse.urlparse(str(newurl))
        if parsed.scheme not in _ALLOWED_SCHEMES:
            raise ValueError("官方插件 API 只允许 http/https 重定向: " + str(newurl)[:160])
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _http_get(url: str, *, timeout: float, limit: int, accept: str = "*/*") -> bytes:
    """# 安全 GET：仅 http/https、超时、大小上限与 gzip；失败转友好 ValueError。Safe GET."""
    parsed = urllib.parse.urlparse(str(url))
    if parsed.scheme not in _ALLOWED_SCHEMES or not parsed.netloc:
        raise ValueError("官方插件 API 地址仅支持 http/https")
    opener = urllib.request.build_opener(_HttpOnlyRedirectHandler())
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "h2agent/1.0 (official-plugins)",
            "Accept": accept,
            "Accept-Encoding": "gzip",
        },
        method="GET",
    )
    try:
        with opener.open(request, timeout=timeout) as resp:
            raw = resp.read(limit + 1)
            encoding = str(resp.headers.get("Content-Encoding") or "").strip().lower()
    except urllib.error.HTTPError as exc:
        raise ValueError("官方插件 API 返回 HTTP " + str(exc.code)) from exc
    except urllib.error.URLError as exc:
        raise ValueError("无法连接官方插件 API: " + str(exc.reason)[:160]) from exc
    except (TimeoutError, OSError, http.client.HTTPException) as exc:
        raise ValueError("官方插件 API 请求失败: " + str(exc)[:160]) from exc
    if len(raw) > limit:
        raise ValueError("响应超过大小上限（" + _fmt_bytes(limit) + "）")
    if encoding == "gzip":
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                raw = stream.read(limit + 1)
        except (OSError, EOFError) as exc:
            raise ValueError("官方插件 API 响应解压失败") from exc
        if len(raw) > limit:
            raise ValueError("响应超过大小上限（" + _fmt_bytes(limit) + "）")
    elif encoding not in ("", "identity"):
        raise ValueError("不支持的 Content-Encoding: " + encoding[:40])
    return raw


def _fetch_list(ctx: Any, base: str) -> dict[str, Any]:
    """# 拉取官网插件列表 JSON；网络/格式问题转友好 ValueError。Fetch the official list JSON."""
    url = _api_url(base, "plugins")
    try:
        raw = _http_get(url, timeout=LIST_TIMEOUT, limit=LIST_MAX_BYTES, accept="application/json")
    except ValueError as exc:
        raise ValueError("拉取官方插件列表失败: " + str(exc)[:240]) from exc
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise ValueError("官方插件列表响应格式错误（不是有效 JSON）") from exc
    if not isinstance(data, dict):
        raise ValueError("官方插件列表响应格式错误（应为 JSON 对象）")
    if data.get("ok") is False:
        message = str(data.get("message") or data.get("error") or "未知错误")
        raise ValueError("官方插件列表接口返回失败: " + message[:200])
    if not isinstance(data.get("items"), list):
        raise ValueError("官方插件列表响应格式错误（缺少 items 列表）")
    return data


def _as_int(value: Any) -> int:
    """# 安全转非负整数。Coerce to a non-negative integer."""
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _as_float(value: Any) -> float:
    """# 安全转浮点数。Coerce to a float."""
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _fmt_bytes(value: int) -> str:
    """# 字节数展示。Human-readable byte size."""
    size = max(0, int(value or 0))
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} B"


def _text(value: Any, limit: int = 400) -> str:
    """# 去空白并截断文本。Trim and bound text values."""
    return str(value or "").strip()[:limit]


def _normalize_item(raw: dict[str, Any]) -> dict[str, Any] | None:
    """# 规范化官网条目字段（缺 id 的条目丢弃）。Normalize one official API item."""
    item_id = _text(raw.get("id"), 160)
    plugin_id = _text(raw.get("plugin_id"), 160) or item_id
    if not item_id or not plugin_id:
        return None
    download_url = _text(raw.get("download_url"), 500)
    if not download_url:
        download_url = "/api/plugins/download?id=" + urllib.parse.quote(item_id, safe="")
    readme_url = _text(raw.get("readme_url"), 500)
    raw_has_readme = raw.get("has_readme")
    has_readme = bool(raw_has_readme) if raw_has_readme is not None else bool(readme_url)
    return {
        "id": item_id,
        "kind": _text(raw.get("kind"), 40) or "plugins",
        "name": _text(raw.get("name"), 160) or plugin_id,
        "version": _text(raw.get("version"), 80),
        "description": _text(raw.get("description"), 2000),
        "filename": _text(raw.get("filename"), 240) or (plugin_id + ".zip"),
        "size": _as_int(raw.get("size")),
        "sha256": _text(raw.get("sha256"), 128).lower(),
        "license": _text(raw.get("license"), 80),
        "plugin_id": plugin_id,
        "approved_at": _as_float(raw.get("approved_at")),
        "download_count": _as_int(raw.get("download_count")),
        "download_url": download_url,
        "has_readme": has_readme,
        "readme_url": readme_url,
        "source": "official",
    }


def _installed_snapshot(ctx: Any) -> tuple[dict[str, str], Any | None]:
    """# 读取本机已安装插件版本与 plugin_packages 模块。Read installed versions + packages module."""
    try:
        home = _home(ctx)
        plugins_dir_getter = getattr(home, "plugins_dir", None)
        if callable(plugins_dir_getter):
            registry_dir = Path(plugins_dir_getter(ctx)).parent
        else:
            registry_dir = Path(home.h2(ctx))
        packages = ctx.module.load_module("h2agent/admin/plugin_packages")
        registry = packages.read_registry(registry_dir)
    except Exception:  # noqa: BLE001 - installed hints are best-effort
        return {}, None
    entries = registry.get("plugins") if isinstance(registry, dict) else None
    if not isinstance(entries, dict):
        return {}, packages
    out: dict[str, str] = {}
    for key, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        pid = _text(entry.get("id"), 160) or _text(key, 160)
        if pid:
            out[pid] = _text(entry.get("version"), 80)
    return out, packages


def _is_update_available(packages: Any | None, remote: str, current: str) -> bool:
    """# 比较远端与已安装版本，判断是否有可更新版本。Whether remote version is newer."""
    if not remote or packages is None:
        return False
    is_newer = getattr(packages, "is_newer", None)
    if not callable(is_newer):
        return False
    if not current:
        return True
    try:
        return bool(is_newer(remote, current))
    except Exception:  # noqa: BLE001 - version hints are best-effort
        return False


def list_plugins(ctx: Any) -> dict[str, Any]:
    """# 拉取官方插件列表，补充已安装与可更新状态。List official plugins with installed/update state."""
    base = base_url(ctx)
    data = _fetch_list(ctx, base)
    installed, packages = _installed_snapshot(ctx)
    items: list[dict[str, Any]] = []
    for raw in data.get("items") or []:
        if not isinstance(raw, dict):
            continue
        item = _normalize_item(raw)
        if item is None:
            continue
        pid = str(item["plugin_id"])
        item_id = str(item["id"])
        is_installed = pid in installed or item_id in installed
        current = installed.get(pid) or installed.get(item_id) or ""
        update_available = (
            _is_update_available(packages, str(item["version"]), current)
            if is_installed
            else False
        )
        item["installed"] = is_installed
        item["installed_version"] = current if is_installed else ""
        item["update_available"] = update_available
        items.append(item)
    update_count = len([row for row in items if row.get("update_available")])
    return {
        "items": items,
        "count": len(items),
        "update_count": update_count,
        "base_url": base,
        "source": "official",
    }


def _safe_filename(value: Any, fallback: str) -> str:
    """# 清理下载文件名（仅作注册表展示，不参与解压路径）。Sanitize display filename."""
    name = str(value or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*')[:180]
    if not name or name in {".", ".."}:
        name = (fallback or "official-plugin") + ".zip"
    return name


def install_plugin(ctx: Any, user: str, role: str, plugin_id: str) -> dict[str, Any]:
    """# system 安装官方插件：确认条目、下载校验 sha256、复用 upload_plugin。Install official."""
    if role != "system":
        raise PermissionError("仅 system 角色可安装官方插件")
    wanted = _text(plugin_id, 160)
    if not wanted:
        raise ValueError("缺少官方插件 id")
    base = base_url(ctx)
    data = _fetch_list(ctx, base)
    target: dict[str, Any] | None = None
    for raw in data.get("items") or []:
        if not isinstance(raw, dict):
            continue
        item = _normalize_item(raw)
        if item is None:
            continue
        if item["id"] == wanted or item["plugin_id"] == wanted:
            target = item
            break
    if target is None:
        raise ValueError("官方插件不存在或未通过审批: " + wanted)
    expected = str(target.get("sha256") or "").strip().lower()
    if not _SHA256_RE.match(expected):
        raise ValueError("官方插件缺少有效的 sha256，无法校验下载内容: " + str(target["id"]))
    declared = _as_int(target.get("size"))
    if declared > MAX_DOWNLOAD_BYTES:
        raise ValueError("官方插件超过下载大小上限: " + _fmt_bytes(declared))
    # 下载地址由已校验的基地址 + 条目 id 构造，不使用远端任意 URL，避免被引导到其它主机。
    # Build download URL from the validated base + item id; never follow arbitrary remote URLs.
    download_url = _api_url(
        base,
        "plugins/download?id=" + urllib.parse.quote(str(target["id"]), safe=""),
    )
    try:
        raw_data = _http_get(
            download_url,
            timeout=DOWNLOAD_TIMEOUT,
            limit=MAX_DOWNLOAD_BYTES,
            accept="application/zip, application/octet-stream, */*",
        )
    except ValueError as exc:
        raise ValueError("下载官方插件失败: " + str(exc)[:240]) from exc
    digest = hashlib.sha256(raw_data).hexdigest()
    if digest != expected:
        raise ValueError(
            "官方插件 sha256 校验失败（期望 "
            + expected[:16]
            + "…，实际 "
            + digest[:16]
            + "…）"
        )
    filename = _safe_filename(target.get("filename"), str(target["plugin_id"]))
    plugins = ctx.module.load_module("h2agent/admin/plugins")
    encoded = base64.b64encode(raw_data).decode("ascii")
    result = plugins.upload_plugin(ctx, user, role, filename, encoded)
    if isinstance(result, dict):
        result = dict(result)
        result["official"] = {
            "id": target["id"],
            "plugin_id": target["plugin_id"],
            "name": target["name"],
            "version": target["version"],
            "license": target["license"],
            "filename": filename,
            "size": len(raw_data),
            "sha256": digest,
            "source": "official",
        }
    return result if isinstance(result, dict) else {"installed": {"id": target["plugin_id"]}}


def _readme_api_url(base: str, item: dict[str, Any]) -> str:
    """# 解析 README 地址：优先同源/相对 readme_url，否则按 id 构造。Resolve README URL."""
    raw = _text(item.get("readme_url"), 500)
    base_parsed = urllib.parse.urlparse(base)
    if raw:
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme in _ALLOWED_SCHEMES and parsed.netloc:
            if parsed.scheme == base_parsed.scheme and parsed.netloc == base_parsed.netloc:
                return raw
        elif not parsed.scheme and not raw.startswith("//"):
            candidate = urllib.parse.urljoin(base.rstrip("/") + "/", raw)
            cparsed = urllib.parse.urlparse(candidate)
            if cparsed.scheme in _ALLOWED_SCHEMES and cparsed.netloc:
                return candidate
    return _api_url(
        base,
        "plugins/readme?id=" + urllib.parse.quote(str(item["id"]), safe=""),
    )


def readme(ctx: Any, plugin_id: str) -> dict[str, Any]:
    """# 代理拉取官方插件 README（仅审批通过条目；后端请求避免浏览器跨域）。Proxy-fetch README."""
    wanted = _text(plugin_id, 160)
    if not wanted:
        raise ValueError("缺少官方插件 id")
    base = base_url(ctx)
    data = _fetch_list(ctx, base)
    target: dict[str, Any] | None = None
    for raw in data.get("items") or []:
        if not isinstance(raw, dict):
            continue
        item = _normalize_item(raw)
        if item is None:
            continue
        if item["id"] == wanted or item["plugin_id"] == wanted:
            target = item
            break
    if target is None:
        raise ValueError("官方插件不存在或未通过审批: " + wanted)
    if not target.get("has_readme") and not target.get("readme_url"):
        raise ValueError("该官方插件暂无 README: " + str(target["id"]))
    readme_url = _readme_api_url(base, target)
    try:
        raw_data = _http_get(
            readme_url,
            timeout=README_TIMEOUT,
            limit=README_MAX_BYTES,
            accept="application/json",
        )
    except ValueError as exc:
        raise ValueError("拉取官方插件 README 失败: " + str(exc)[:240]) from exc
    try:
        payload = json.loads(raw_data.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise ValueError("官方插件 README 响应格式错误（不是有效 JSON）") from exc
    if not isinstance(payload, dict):
        raise ValueError("官方插件 README 响应格式错误（应为 JSON 对象）")
    if payload.get("ok") is False:
        message = str(payload.get("message") or payload.get("error") or "未知错误")
        raise ValueError("官方插件 README 接口返回失败: " + message[:200])
    markdown = payload.get("markdown")
    html = payload.get("html")
    if not isinstance(markdown, str) and not isinstance(html, str):
        raise ValueError("官方插件 README 响应格式错误（缺少 markdown/html）")
    return {
        "id": target["id"],
        "plugin_id": target["plugin_id"],
        "kind": _text(payload.get("kind"), 40) or target["kind"],
        "name": _text(payload.get("name"), 160) or target["name"],
        "version": _text(payload.get("version"), 80) or target["version"],
        "filename": _text(payload.get("filename"), 240) or target["filename"],
        "markdown": markdown if isinstance(markdown, str) else "",
        "html": html if isinstance(html, str) else "",
        "readme_url": readme_url,
        "source": "official",
    }

