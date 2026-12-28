"""
# h2agent 插件市场（市场源 + 筛选 + 安装） / h2agent plugin market

h2agent 自带插件市场源配置（.h2/market_sources.json：默认 Awesome DSH Plugin index.json，可添加自定义
市场 URL），服务端拉取并缓存索引，按 Agent 相关分类与 engines.dsh 对 runtime 0.3.0-rc.2 的兼容性筛选；
安装走 npm spec -> dsh plugin add -> profile bundles（可迁移到 macOS/Linux/Windows）。不读取本机 ~/.dsh。
Own market sources (default Awesome DSH Plugin index; custom URLs), server-side fetch/cache, filter by
agent categories and engines.dsh runtime compatibility; installs via npm spec -> dsh plugin add, portable
across macOS/Linux/Windows. Never reads local ~/.dsh.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

RUNTIME_DSH_VERSION = "0.3.0-rc.2"
MARKET_FETCH_TIMEOUT = 240
MARKET_CACHE_TTL = 6 * 60 * 60
MARKET_INDEX_LIMIT = 8 * 1024 * 1024
DEFAULT_SOURCES: list[dict[str, Any]] = [
    {
        "id": "awesome-dsh",
        "name": "Awesome DSH Plugin（默认）",
        "url": "https://awesome-dsh-plugin.com/index.json",
        "default": True,
    }
]
CATEGORY_TITLES: dict[str, str] = {
    "agi": "AGI 架构探索", "ui": "UI 增强", "usage": "用量与计费", "theme": "主题与外观",
    "model": "模型与账号接入", "identity": "身份与通信", "session": "会话与消息", "memory": "记忆",
    "tools": "工具与能力", "wsl": "WSL 与 Windows 互操作", "browser": "浏览器与网页",
    "vision": "视觉与多模态", "voice": "语音与音频", "docs": "文档与渲染", "skill": "技能包",
    "workflow": "工作流与自动化", "git": "Git 与代码评审", "notify": "通知与集成",
    "dev": "开发与运行时", "security": "安全与权限", "remote": "远程与移动端",
    "market": "插件市场与管理", "fun": "娱乐",
}
WEB_CATEGORIES = {"ui", "theme", "usage", "identity", "fun", "market"}
AGENT_CATEGORIES = set(CATEGORY_TITLES) - WEB_CATEGORIES
_MEM_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _home(ctx: Any) -> Any:
    return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)


def _plugins_mod(ctx: Any) -> Any:
    return ctx.module.load_module("h2agent/admin/plugins")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - optional file
        return {}
    return data if isinstance(data, dict) else {}


def _audit(ctx: Any, user: str, role: str, action: str, target: str, **extra: Any) -> None:
    try:
        ctx.module.load_module("h2agent/admin/store").audit(ctx, user, role, action, target, **extra)
    except Exception:  # noqa: BLE001 - best-effort audit
        pass


def _sources_path(ctx: Any, home: Any) -> Path:
    return home.h2(ctx) / "market_sources.json"


def sources(ctx: Any, home: Any) -> list[dict[str, Any]]:
    """# 读取市场源（默认源始终存在）。Load market sources."""
    raw = _read_json(_sources_path(ctx, home)).get("sources")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("id") or "").strip()
        url = str(item.get("url") or "").strip()
        if not sid or sid in seen or not url.startswith(("http://", "https://")):
            continue
        seen.add(sid)
        out.append({"id": sid, "name": str(item.get("name") or url)[:80], "url": url[:600], "default": bool(item.get("default"))})
    if not any(item["id"] == "awesome-dsh" for item in out):
        out.insert(0, dict(DEFAULT_SOURCES[0]))
    return out


def _save_sources(ctx: Any, home: Any, items: list[dict[str, Any]]) -> None:
    path = _sources_path(ctx, home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"sources": items}, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")


def _http_get_bytes(url: str, headers: dict[str, str], timeout: int, limit: int) -> bytes:
    """# 拉取 HTTP(S)；系统代理失败时自动直连重试并支持 gzip。"""
    errors: list[str] = []
    for label, direct in (("系统代理", False), ("直连", True)):
        opener = (
            urllib.request.build_opener(urllib.request.ProxyHandler({}))
            if direct
            else urllib.request.build_opener()
        )
        # 代理异常时不要等同完整下载超时；直连使用完整预算。
        attempt_timeout = timeout if direct or timeout <= 30 else 30
        try:
            req = urllib.request.Request(url, headers=headers, method="GET")
            with opener.open(req, timeout=attempt_timeout) as resp:
                raw = resp.read(limit + 1)
                if len(raw) > limit:
                    raise ValueError("响应超过大小上限")
                encoding = str(resp.headers.get("Content-Encoding") or "").strip().lower()
            if encoding == "gzip":
                with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                    raw = stream.read(limit + 1)
                if len(raw) > limit:
                    raise ValueError("解压后超过大小上限")
            elif encoding not in ("", "identity"):
                raise ValueError("不支持的 Content-Encoding: " + encoding)
            return raw
        except Exception as exc:  # noqa: BLE001 - try the alternate path
            errors.append(label + ": " + str(exc)[:160])
    raise RuntimeError("；".join(errors))


def _fetch_index(ctx: Any, home: Any, url: str) -> dict[str, Any]:
    """# 拉取/缓存市场索引（代理失败自动直连，最长 240s，6 小时缓存）。Fetch market index."""
    now = time.time()
    hit = _MEM_CACHE.get(url)
    if hit and now - hit[0] < MARKET_CACHE_TTL:
        return hit[1]
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    cache = home.h2(ctx) / "cache" / "market" / (key + ".json")

    def _disk_cache() -> dict[str, Any] | None:
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("plugins"), list):
                return data
        except Exception:  # noqa: BLE001 - cache best-effort
            pass
        return None

    try:
        if cache.is_file() and now - cache.stat().st_mtime < MARKET_CACHE_TTL:
            data = _disk_cache()
            if data is not None:
                _MEM_CACHE[url] = (now, data)
                return data
    except Exception:  # noqa: BLE001 - cache best-effort
        pass
    headers = {
        "User-Agent": "h2agent/1.0 (market)",
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
    }
    try:
        raw = _http_get_bytes(url, headers, MARKET_FETCH_TIMEOUT, MARKET_INDEX_LIMIT)
    except Exception as exc:  # noqa: BLE001 - concise error
        data = _disk_cache()
        if data is not None:
            _MEM_CACHE[url] = (now, data)
            return data
        raise RuntimeError("拉取市场索引失败: " + str(exc)[:260]) from exc
    if len(raw) > MARKET_INDEX_LIMIT:
        raise RuntimeError("市场索引超过 8MB 上限")
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001 - bad json
        raise RuntimeError("市场索引不是合法 JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("plugins"), list):
        raise RuntimeError("市场索引格式不受支持（需要 plugins 数组）")
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001 - cache best-effort
        pass
    _MEM_CACHE[url] = (now, data)
    return data


def _text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("zh") or value.get("en") or next(iter(value.values()), ""))[:420]
    return str(value or "")[:420]


def _ver_parts(value: str) -> tuple[tuple[int, int, int], list[Any]]:
    raw = str(value or "").strip().lstrip("v").split("+", 1)[0]
    pre_text = ""
    if "-" in raw:
        raw, pre_text = raw.split("-", 1)
    nums: list[int] = []
    for part in raw.split("."):
        try:
            nums.append(int(part))
        except ValueError:
            nums.append(0)
    while len(nums) < 3:
        nums.append(0)
    pre: list[Any] = []
    for part in pre_text.split("."):
        if part:
            pre.append((0, int(part)) if part.isdigit() else (1, part))
    return (nums[0], nums[1], nums[2]), pre


def _cmp(a: str, b: str) -> int:
    ma, pa = _ver_parts(a)
    mb, pb = _ver_parts(b)
    if ma != mb:
        return -1 if ma < mb else 1
    if not pa and not pb:
        return 0
    if not pa:
        return 1
    if not pb:
        return -1
    for x, y in zip(pa, pb, strict=False):
        if x != y:
            return -1 if x < y else 1
    return -1 if len(pa) < len(pb) else (1 if len(pa) > len(pb) else 0)


def _comparators(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for token in text.replace(",", " ").split():
        op, rest = "", token
        for cand in (">=", "<=", ">", "<", "=", "^", "~"):
            if rest.startswith(cand):
                op, rest = cand, rest[len(cand):]
                break
        if op and not rest and out:
            out[-1] = (out[-1][0] + op, out[-1][1])
            continue
        out.append((op, rest))
    return out


def _satisfies(version: str, rng: str) -> bool:
    """# 简化 semver 范围匹配（engines.dsh）。Semver range check."""
    text = str(rng or "").strip()
    if not text or text in {"*", "x", "X", "latest", "any"}:
        return True
    for alt in text.split("||"):
        alt = alt.strip()
        if not alt:
            continue
        if " - " in alt:
            left, right = [item.strip() for item in alt.split(" - ", 1)]
            if _cmp(version, left) >= 0 and _cmp(version, right) <= 0:
                return True
            continue
        ok = True
        for op, val in _comparators(alt):
            val = val.split("+")[0]
            if not val or val in {"*", "x", "X"}:
                continue
            lower = _cmp(version, val)
            if op == "^":
                base, _ = _ver_parts(val)
                if base[0] > 0:
                    upper = str(base[0] + 1) + ".0.0-0"
                elif base[1] > 0:
                    upper = "0." + str(base[1] + 1) + ".0-0"
                else:
                    upper = "0.0." + str(base[2] + 1) + "-0"
                ok = ok and lower >= 0 and _cmp(version, upper) < 0
            elif op == "~":
                base, _ = _ver_parts(val)
                upper = str(base[0]) + "." + str(base[1] + 1) + ".0-0"
                ok = ok and lower >= 0 and _cmp(version, upper) < 0
            elif op == ">=":
                ok = ok and lower >= 0
            elif op == "<=":
                ok = ok and lower <= 0
            elif op == ">":
                ok = ok and lower > 0
            elif op == "<":
                ok = ok and lower < 0
            else:
                ok = ok and lower == 0
            if not ok:
                break
        if ok:
            return True
    return False


def compat(engines: dict[str, Any] | None) -> tuple[str, str]:
    eng = str((engines or {}).get("dsh") or "").strip()
    if not eng:
        return "unknown", "未声明 engines.dsh（需实测）"
    if _satisfies(RUNTIME_DSH_VERSION, eng):
        return "compatible", "兼容 " + RUNTIME_DSH_VERSION + "（engines: " + eng + "）"
    return "incompatible", "不兼容 " + RUNTIME_DSH_VERSION + "（engines: " + eng + "）"


def _latest(entry: dict[str, Any]) -> dict[str, Any]:
    best: dict[str, Any] = {}
    ts = -1
    for item in entry.get("versions") or []:
        if isinstance(item, dict) and item.get("version"):
            cur = int(item.get("publishTimestamp") or 0)
            if cur >= ts:
                ts, best = cur, item
    return best


def _normalize(data: dict[str, Any], source: dict[str, Any]) -> list[dict[str, Any]]:
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    cats = meta.get("categories") if isinstance(meta.get("categories"), dict) else {}
    out: list[dict[str, Any]] = []
    for entry in data.get("plugins") or []:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        name = str(entry["name"])
        md = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
        category = str(md.get("category") or "")
        cat_meta = cats.get(category) if isinstance(cats.get(category), dict) else {}
        cat_title = _text(cat_meta.get("title")) or CATEGORY_TITLES.get(category, category)
        latest = _latest(entry)
        engines = latest.get("engines") if isinstance(latest.get("engines"), dict) else {}
        cstate, clabel = compat(engines)
        keywords = md.get("keywords") if isinstance(md.get("keywords"), list) else []
        labels = md.get("labels") if isinstance(md.get("labels"), list) else []
        desc = _text(entry.get("description"))
        title = str(entry.get("title") or name)
        search = " ".join([name, title, desc, category, cat_title] + [str(k) for k in keywords + labels]).lower()
        repo = entry.get("repository") if isinstance(entry.get("repository"), dict) else {}
        # 不能只按 category 判 Web：索引里部分 web 分类插件实际提供工具/技能/MCP/Agent preset；
        # 描述或关键词命中 agent 能力时按可安装的 Agent 类处理，安装前仍校验 dsh.bundle/engines/peer。
        agent_hints = (
            " tool", "tools", "tool ", "mcp", "skill", "agent", "preset", "harness",
            "工具", "技能", "智能体", "预设",
        )
        agent_related = category in AGENT_CATEGORIES or any(
            hint in (" " + search) for hint in agent_hints
        )
        out.append(
            {
                "name": name, "title": title, "description": desc, "category": category,
                "category_title": cat_title, "keywords": [str(k) for k in (keywords + labels)[:8]],
                "version": str(latest.get("version") or ""), "engines_dsh": str(engines.get("dsh") or ""),
                "compat": cstate, "compat_label": clabel, "agent_related": agent_related,
                "homepage": str(entry.get("homepage") or ""), "repository": str(repo.get("url") or ""),
                "published_at": int(latest.get("publishTimestamp") or 0),
                "source_type": str((latest.get("source") or {}).get("type") or "npm") if isinstance(latest.get("source"), dict) else "npm",
                "source_id": source["id"], "source_name": source["name"], "search": search,
            }
        )
    return out


def state(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# 市场源状态（不拉取索引）。Market state."""
    home = _home(ctx)
    return {
        "sources": sources(ctx, home),
        "default_source_id": "awesome-dsh",
        "runtime_version": RUNTIME_DSH_VERSION,
        "can_manage": role == "system",
        "categories": [
            {"id": key, "title": CATEGORY_TITLES[key], "agent": key in AGENT_CATEGORIES}
            for key in CATEGORY_TITLES
        ],
        "note": "市场源由 h2agent 自己维护（.h2/market_sources.json）；不读取本机 ~/.dsh；默认 Awesome DSH Plugin；换机/跨平台使用 npm spec 安装。",
    }


def _profile_state(ctx: Any, home: Any, user: str, role: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in _plugins_mod(ctx)._profile_plugins(ctx, home, user, role):
        out[item["name"]] = {"installed": bool(item["installed"]), "enabled": bool(item["enabled"])}
    return out


def search(ctx: Any, user: str, role: str, payload: dict[str, Any]) -> dict[str, Any]:
    """# 搜索/筛选市场插件。Search market with h2agent filters."""
    home = _home(ctx)
    srcs = sources(ctx, home)
    wanted = str(payload.get("source_id") or "all")
    selected = [s for s in srcs if wanted in {"all", ""} or s["id"] == wanted]
    q = str(payload.get("q") or "").strip().lower()
    category = str(payload.get("category") or "").strip()
    show_all = bool(payload.get("show_all"))
    include_bad = bool(payload.get("include_incompatible"))
    try:
        limit = max(1, min(int(payload.get("limit") or 30), 60))
    except (TypeError, ValueError):
        limit = 30
    try:
        page = max(1, int(payload.get("page") or 1))
    except (TypeError, ValueError):
        page = 1
    items: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []
    counts = {"total": 0, "agent": 0, "compatible": 0, "maybe": 0, "incompatible": 0, "web_ui": 0}
    for src in selected:
        try:
            data = _fetch_index(ctx, home, src["url"])
            normalized = _normalize(data, src)
            statuses.append({"id": src["id"], "name": src["name"], "url": src["url"], "ok": True, "count": len(normalized)})
            for item in normalized:
                counts["total"] += 1
                counts["agent" if item["agent_related"] else "web_ui"] += 1
                key = {"compatible": "compatible", "unknown": "maybe"}.get(item["compat"], "incompatible")
                counts[key] += 1
                if not show_all and not item["agent_related"]:
                    continue
                if not include_bad and item["compat"] == "incompatible":
                    continue
                if category and item["category"] != category:
                    continue
                if q and q not in item["search"]:
                    continue
                items.append(item)
        except Exception as exc:  # noqa: BLE001 - per-source error
            statuses.append({"id": src["id"], "name": src["name"], "url": src["url"], "ok": False, "error": str(exc)[:220], "count": 0})
    installed = _profile_state(ctx, home, user, role)
    ranks = {"compatible": 0, "unknown": 1, "incompatible": 2}
    for item in items:
        st = installed.get(item["name"]) or {}
        item["installed"] = bool(st.get("installed"))
        item["enabled"] = bool(st.get("enabled"))
        item["installable"] = bool(item["agent_related"] and item["compat"] != "incompatible" and role == "system")
        item["install_spec"] = item["name"] + ("@" + item["version"] if item["version"] else "")
    items.sort(key=lambda it: (0 if it["installed"] else 1, ranks.get(it["compat"], 1), -int(it["published_at"]), it["name"]))
    total = len(items)
    pages = max(1, (total + limit - 1) // limit)
    page = min(page, pages)
    start = (page - 1) * limit
    return {"items": items[start:start + limit], "total": total, "page": page, "pages": pages, "counts": counts, "sources": statuses}


def _slug(url: str, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or url).lower()).strip("-")[:24] or "market"
    return base + "-" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:6]


def add_source(ctx: Any, user: str, role: str, payload: dict[str, Any]) -> dict[str, Any]:
    """# system 添加插件市场源。Add market source."""
    if role != "system":
        raise PermissionError("仅 system 角色可添加/删除插件市场源")
    home = _home(ctx)
    url = str(payload.get("url") or "").strip()
    if not url.startswith(("http://", "https://")) or len(url) > 600:
        raise ValueError("市场源 URL 需为 http(s) 地址")
    name = str(payload.get("name") or "").strip() or (urllib.parse.urlparse(url).hostname or url)
    srcs = sources(ctx, home)
    if any(item["url"] == url for item in srcs):
        raise ValueError("市场源已存在: " + url)
    data = _fetch_index(ctx, home, url)
    if not isinstance(data.get("plugins"), list):
        raise ValueError("市场索引缺少 plugins 数组")
    sid = _slug(url, name)
    srcs.append({"id": sid, "name": name[:80], "url": url, "default": False})
    _save_sources(ctx, home, srcs)
    _audit(ctx, user, role, "market.source.add", sid, url=url, plugins=len(data.get("plugins") or []))
    return _plugins_mod(ctx).catalog(ctx, user, role)


def remove_source(ctx: Any, user: str, role: str, source_id: str) -> dict[str, Any]:
    """# system 删除自定义市场源。Remove custom market source."""
    if role != "system":
        raise PermissionError("仅 system 角色可添加/删除插件市场源")
    home = _home(ctx)
    srcs = sources(ctx, home)
    target = next((item for item in srcs if item["id"] == source_id), None)
    if target is None:
        raise ValueError("未找到市场源: " + str(source_id))
    if target.get("default"):
        raise ValueError("默认市场源不可删除（可添加自定义源）")
    _save_sources(ctx, home, [item for item in srcs if item["id"] != source_id])
    _audit(ctx, user, role, "market.source.remove", source_id)
    return _plugins_mod(ctx).catalog(ctx, user, role)


def reset_sources(ctx: Any, user: str, role: str) -> dict[str, Any]:
    """# system 重置默认市场源。Reset market sources."""
    if role != "system":
        raise PermissionError("仅 system 角色可管理插件市场源")
    _save_sources(ctx, _home(ctx), [dict(item) for item in DEFAULT_SOURCES])
    _audit(ctx, user, role, "market.source.reset", "defaults")
    return _plugins_mod(ctx).catalog(ctx, user, role)


def _npm_manifest(name: str, version: str) -> dict[str, Any]:
    quoted = urllib.parse.quote(name, safe="")
    suffix = "/" + urllib.parse.quote(version, safe="") if version else "/latest"
    headers = {"User-Agent": "h2agent/1.0", "Accept": "application/json", "Accept-Encoding": "gzip"}
    try:
        raw = _http_get_bytes("https://registry.npmjs.org/" + quoted + suffix, headers, 20, 4 * 1024 * 1024)
    except Exception as exc:  # noqa: BLE001 - manifest lookup
        raise ValueError("无法读取 npm 元数据（" + name + "）: " + str(exc)[:160]) from exc
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001 - bad manifest
        raise ValueError("npm 元数据不是合法 JSON: " + name) from exc
    if not isinstance(data, dict):
        raise ValueError("npm 元数据格式非法: " + name)
    return data


def _peer_issues(manifest: dict[str, Any]) -> list[str]:
    """# 校验 @deepseek-ai/* peerDependencies 是否满足当前 runtime（防装上后加载失败）。Check DSH peers."""
    peers = manifest.get("peerDependencies")
    if not isinstance(peers, dict):
        return []
    issues: list[str] = []
    for dep, raw in peers.items():
        name = str(dep)
        # 只校验随 DSH runtime 发版的 @deepseek-ai/dsh 与 @deepseek-ai/dsh-* 包；
        # @deepseek-ai/cordis（4.x）、dsh-tools 等独立版本包不按 0.3.0-rc.2 误判。
        if name != "@deepseek-ai/dsh" and not name.startswith("@deepseek-ai/dsh-"):
            continue
        spec = str(raw or "").strip()
        if not spec or spec in {"*", "latest"}:
            continue
        if not _satisfies(RUNTIME_DSH_VERSION, spec):
            issues.append(name + " " + spec + "（runtime " + RUNTIME_DSH_VERSION + "）")
    return issues


def install(ctx: Any, user: str, role: str, payload: dict[str, Any]) -> dict[str, Any]:
    """# system 安装市场插件（校验 agent 类 + engines + dsh.bundle）。Install market plugin."""
    if role != "system":
        raise PermissionError("仅 system 角色可从市场安装插件")
    home = _home(ctx)
    name = str(payload.get("name") or "").strip()
    source_id = str(payload.get("source_id") or "awesome-dsh")
    src = next((item for item in sources(ctx, home) if item["id"] == source_id), None)
    if src is None:
        raise ValueError("未找到市场源: " + source_id)
    data = _fetch_index(ctx, home, src["url"])
    item = next((entry for entry in _normalize(data, src) if entry["name"] == name), None)
    if item is None:
        raise ValueError("市场源中未找到插件: " + name)
    if not item["agent_related"]:
        raise ValueError("Web UI / 非 Agent 类插件不适用于 h2agent: " + name)
    if item["compat"] == "incompatible":
        raise ValueError("插件与当前 runtime 不兼容: " + item["compat_label"])
    if item["source_type"] != "npm":
        raise ValueError("暂只支持 npm 来源插件（当前: " + item["source_type"] + "）")
    version = str(payload.get("version") or item["version"] or "").strip()
    manifest = _npm_manifest(name, version)
    dsh = manifest.get("dsh") if isinstance(manifest.get("dsh"), dict) else {}
    if not isinstance(dsh.get("bundle"), dict):
        raise ValueError("该 npm 包不是 DSH bundle 插件（缺少 dsh.bundle）: " + name)
    engines = manifest.get("engines") if isinstance(manifest.get("engines"), dict) else {}
    mstate, mlabel = compat(engines)
    if mstate == "incompatible":
        raise ValueError("npm 包声明与当前 runtime 不兼容: " + mlabel)
    peer_issues = _peer_issues(manifest)
    if peer_issues:
        raise ValueError(
            "npm 包 peerDependencies 与当前 runtime 不兼容（安装后会加载失败）: "
            + "；".join(peer_issues)
        )
    resolved = str(manifest.get("version") or version or "")
    spec = name + ("@" + resolved if resolved else "")
    mod = _plugins_mod(ctx)
    mod._run_dsh(ctx, user, role, ["add", spec], timeout=300)
    mod._ensure_bundle(home.user_home(ctx, user), name, True)
    mod._shared_plugin_add(ctx, name, spec)
    # 共享插件同步到所有用户 profile（补齐 node_modules），并关闭全部用户泳道让新配置生效。
    mod._sync_all_users(ctx, user, role)
    lanes = mod._reload_all_users(ctx, user, role)
    _audit(ctx, user, role, "market.install", name, version=resolved, source=source_id, lanes=lanes)
    result = mod.catalog(ctx, user, role)
    result["lanes_closed"] = lanes
    result["installed_market"] = {"name": name, "version": resolved, "source_id": source_id}
    return result
