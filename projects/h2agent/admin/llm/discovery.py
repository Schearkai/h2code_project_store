"""
# h2agent 模型自动发现解析与服务方法 / h2agent model discovery parsing and service method

解析 /models 条目（显示名/上下文/最大输出/输入模态）、合并用户编辑与内置默认、暴露 provider 默认值，
并以 DiscoveryMixin 提供 LlmService.discover（请求、重试、回退缓存、持久化）。
Parses /models items (display name/context/max output/input modalities), merges user edits with
built-in defaults, exposes provider defaults, and provides LlmService.discover via DiscoveryMixin
(request, retry, cache fallback, persistence).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from .common import _pkg


def _modalities_from(raw: Any) -> list[str] | None:
    """# 从 modalities 字段（列表/字符串/对象）解析输入类型。Parse modalities into input types."""
    if isinstance(raw, dict):
        nested = _pkg()._first_present(
            raw, ("input_modalities", "modalities", "input", "types", "supported")
        )
        if nested is not None:
            return _pkg()._modalities_from(nested)
        flags: list[str] = []
        for key, value in raw.items():
            if value is True:
                flags.append(str(key))
        return _pkg()._norm_input_types(flags, fallback=None)
    return _pkg()._norm_input_types(raw, fallback=None)


def _discover_pick(sources: tuple[dict[str, Any], ...], keys: tuple[str, ...]) -> Any:
    """# 依次从多个来源对象取第一个非空字段。Pick the first non-empty value across sources."""
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in keys:
            value = source.get(key)
            if value is not None and value != "" and value != []:
                return value
    return None


def _parse_discovered_item(item: Any, provider: str) -> dict[str, Any] | None:
    """# 解析 /models 单个条目：id、显示名、上下文、最大输出、输入模态；缺失字段走默认。
    Parse one /models item (id, display name, context window, max output, input modalities)."""
    if isinstance(item, str):
        mid = _pkg()._clean_text(item, _pkg().MAX_ID_LEN)
        if not mid:
            return None
        return _pkg()._entry_from({"id": mid}, provider, strict=False)
    if not isinstance(item, dict):
        return None
    mid = _pkg()._clean_text(
        _pkg()._discover_pick((item,), ("id", "model", "model_id", "modelId")), _pkg().MAX_ID_LEN
    )
    if not mid:
        return None
    top_provider = item.get("top_provider") if isinstance(item.get("top_provider"), dict) else {}
    architecture = item.get("architecture") if isinstance(item.get("architecture"), dict) else {}
    meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
    limits = item.get("limits") if isinstance(item.get("limits"), dict) else {}
    sources = (item, top_provider, meta, limits, architecture)
    name = _pkg()._clean_text(
        _pkg()._discover_pick(sources, ("name", "display_name", "displayName", "title", "label")),
        _pkg().MAX_NAME_LEN,
    )
    raw_context = _pkg()._discover_pick(
        sources,
        (
            "context_length",
            "context_window",
            "contextWindow",
            "max_context_length",
            "max_context_window",
            "max_model_len",
            "max_input_tokens",
            "context_size",
            "context",
        ),
    )
    raw_max = _pkg()._discover_pick(
        sources,
        (
            "max_output_tokens",
            "max_completion_tokens",
            "max_output",
            "max_new_tokens",
            "output_token_limit",
            "maxOutputTokens",
            "maxTokens",
            "max_tokens",
        ),
    )
    raw_inputs: Any = None
    for source, keys in (
        (architecture, ("input_modalities", "modalities", "inputModalities")),
        (
            item,
            (
                "input_modalities",
                "inputModalities",
                "modalities",
                "supported_input_modalities",
                "input_types",
                "input",
            ),
        ),
    ):
        raw_inputs = _pkg()._discover_pick((source,), keys)
        if raw_inputs is not None:
            break
    input_types = _pkg()._modalities_from(raw_inputs) if raw_inputs is not None else None
    if input_types is None:
        modality_text = _pkg()._discover_pick(sources, ("modality", "modalities_text"))
        if isinstance(modality_text, str) and modality_text.strip():
            left = modality_text.split("->", 1)[0]
            input_types = _pkg()._norm_input_types(left, fallback=None)
    vision = False
    capabilities = item.get("capabilities")
    if isinstance(capabilities, dict):
        for flag in ("vision", "image", "image_input", "supports_vision", "supports_image"):
            if capabilities.get(flag) is True:
                vision = True
        caps_inputs = _pkg()._discover_pick(
            (capabilities,), ("input_modalities", "modalities", "input", "input_types", "types")
        )
        if input_types is None and caps_inputs is not None:
            input_types = _pkg()._modalities_from(caps_inputs)
    elif isinstance(capabilities, (list, tuple, str)) and input_types is None:
        input_types = _pkg()._modalities_from(capabilities)
    for flag in ("supports_vision", "vision", "supports_image", "image_input", "multimodal"):
        if item.get(flag) is True:
            vision = True
    if vision:
        base_inputs = list(input_types or ["text"])
        if "image" not in base_inputs:
            base_inputs.append("image")
        input_types = _pkg()._norm_input_types(base_inputs, fallback=["text", "image"])
    raw: dict[str, Any] = {"id": mid}
    if name:
        raw["name"] = name
    if raw_context is not None:
        raw["context_window"] = raw_context
    if raw_max is not None:
        raw["max_output_tokens"] = raw_max
    if input_types is not None:
        raw["input_types"] = input_types
    return _pkg()._entry_from(raw, provider, strict=False)


def _plausible_discovered(entry: dict[str, Any]) -> bool:
    """# 服务端元数据是否足够可信（避免用残缺字段覆盖内置能力）。Whether server metadata is plausible."""
    context = entry.get("context_window")
    max_out = entry.get("max_output_tokens")
    name = str(entry.get("name") or "").strip()
    if not name or name == entry.get("id"):
        return False
    return (
        isinstance(context, int)
        and context >= _pkg().DISCOVER_PLAUSIBLE_CONTEXT
        and isinstance(max_out, int)
        and max_out >= _pkg().DISCOVER_PLAUSIBLE_MAX_OUTPUT
    )


def _merge_discovered(
    existing: list[dict[str, Any]],
    discovered: list[dict[str, Any]],
    provider: str = "",
) -> list[dict[str, Any]]:
    """# 合并目录：保留用户编辑；内置默认条目在服务端元数据可信时刷新官方名称/能力；追加新模型。
    Merge: keep user edits, refresh untouched built-in entries from plausible server
    metadata, append new models."""
    out = [dict(entry) for entry in existing]
    index = {entry["id"]: pos for pos, entry in enumerate(out)}
    builtin = {entry["id"]: entry for entry in _pkg()._default_models(provider)}
    for entry in discovered:
        eid = entry["id"]
        if eid in index:
            pos = index[eid]
            cur = out[pos]
            base = builtin.get(eid)
            if base is not None and cur == base and _pkg()._plausible_discovered(entry):
                merged = dict(cur)
                if entry.get("name"):
                    merged["name"] = entry["name"]
                for key in ("context_window", "max_output_tokens"):
                    value = entry.get(key)
                    if isinstance(value, int) and value > 0:
                        merged[key] = value
                inputs = entry.get("input_types")
                if isinstance(inputs, list) and inputs:
                    merged["input_types"] = list(inputs)
                out[pos] = merged
            continue
        if len(out) >= _pkg().MAX_MODELS:
            break
        index[eid] = len(out)
        out.append(dict(entry))
    return out


def _provider_defaults_map() -> dict[str, dict[str, Any]]:
    """# 前端可用的两 provider 默认值（新增行/恢复默认模型/切换服务）。Defaults exposed to UI."""
    out: dict[str, dict[str, Any]] = {}
    for provider in ("deepseek", "openai"):
        base = _pkg()._provider_defaults(provider)
        out[provider] = {
            "context_window": int(base["context_window"]),
            "max_output_tokens": int(base["max_output_tokens"]),
            "input_types": list(base["input_types"]),
            "models": _pkg()._default_models(provider),
        }
    return out


class DiscoveryMixin:
    """# 模型自动发现服务方法。Model discovery service methods."""

    def discover(
        self,
        ctx: Any,
        user: str,
        *,
        refresh: bool = False,
        draft: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """# 自动发现模型目录（/models；解析元数据并与既有编辑合并；失败回退缓存/内置）。Discover."""
        cfg = self.load(ctx, user)
        draft = draft if isinstance(draft, dict) else {}
        provider = str(draft.get("provider") or cfg["provider"]).strip()
        if provider not in _pkg().PROVIDERS:
            provider = "deepseek"
        base = _pkg()._clean_base(provider, draft.get("base_url", cfg["base_url"]))
        api_key = str(draft.get("api_key") or "").strip() or str(cfg["api_key"] or "")
        draft_model = _pkg()._clean_text(draft.get("model"), _pkg().MAX_ID_LEN)
        cached_ok = (
            cfg["models_provider"] == provider
            and cfg["models_at"]
            and not refresh
            and not draft
            and _pkg()._store(ctx).now() - float(cfg["models_at"]) < _pkg().MODELS_TTL
        )
        if cached_ok:
            directory = [dict(entry) for entry in cfg["models"]]
            return {
                "ok": True,
                "provider": provider,
                "models": [entry["id"] for entry in directory],
                "model_directory": directory,
                "model_entries": directory,
                "source": "cache",
                "error": "",
                "reasoning_levels": _pkg().REASONING_LEVELS,
            }
        existing = (
            [dict(entry) for entry in cfg["models"]]
            if provider == cfg["provider"]
            else _pkg()._default_models(provider)
        )
        fallback = list(existing)
        if not fallback:
            fallback = _pkg()._default_models(provider)
        fallback_model = draft_model or (cfg["model"] if provider == cfg["provider"] else "")
        if fallback_model:
            _, fallback = _pkg()._ensure_model(fallback, fallback_model, provider)
        if not api_key:
            return {
                "ok": bool(fallback),
                "provider": provider,
                "models": [entry["id"] for entry in fallback],
                "model_directory": fallback,
                "model_entries": fallback,
                "source": "fallback",
                "error": "未配置 API Key，无法自动发现模型；可手动输入模型名",
                "reasoning_levels": _pkg().REASONING_LEVELS,
            }
        url = base.rstrip("/") + "/models"
        headers = {"Accept": "application/json", "User-Agent": "h2agent/0.1"}
        headers["Authorization"] = "Bearer " + api_key
        if provider == "deepseek":
            headers["x-api-key"] = api_key
        discovered: list[dict[str, Any]] = []
        error = ""
        for attempt in range(_pkg().DISCOVER_ATTEMPTS):
            retry = False
            try:
                req = urllib.request.Request(url, headers=headers, method="GET")
                with urllib.request.urlopen(  # noqa: S310
                    req, timeout=_pkg().DISCOVER_TIMEOUT
                ) as resp:
                    raw = resp.read(512 * 1024)
                data = json.loads(raw.decode("utf-8", errors="replace"))
                if isinstance(data, list):
                    items = data
                elif isinstance(data, dict):
                    items = data.get("data")
                    if not isinstance(items, list):
                        items = data.get("models")
                else:
                    items = None
                if isinstance(items, list):
                    seen: set[str] = set()
                    for item in items:
                        entry = _pkg()._parse_discovered_item(item, provider)
                        if entry is None or entry["id"] in seen:
                            continue
                        seen.add(entry["id"])
                        discovered.append(entry)
                        if len(discovered) >= _pkg().MAX_MODELS:
                            break
                if not discovered:
                    error = "服务端返回空模型列表；可手动输入模型名"
                break
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    body = exc.read(4096).decode("utf-8", errors="replace")
                    parsed = json.loads(body)
                    if isinstance(parsed, dict):
                        err_obj = (
                            parsed.get("error") if isinstance(parsed.get("error"), dict) else {}
                        )
                        detail = str(err_obj.get("message") or parsed.get("message") or "")[:160]
                except Exception:  # noqa: BLE001 - best-effort body
                    detail = ""
                error = f"模型列表请求失败（HTTP {exc.code}）" + ("：" + detail if detail else "")
                retry = exc.code in {429, 500, 502, 503, 504}
            except Exception as exc:  # noqa: BLE001 - network/diagnostic boundary
                reason = str(exc)[:160]
                kind = "网络/TLS 临时异常"
                if isinstance(exc, urllib.error.URLError) and "timed out" in reason.lower():
                    kind = "请求超时"
                error = (
                    f"模型列表请求失败（{kind}，已自动重试 {_pkg().DISCOVER_ATTEMPTS} 次；"
                    f"可稍后重试或保留现有模型）：{type(exc).__name__}"
                    + ("：" + reason if reason else "")
                )
                retry = True
            if retry and attempt + 1 < _pkg().DISCOVER_ATTEMPTS:
                time.sleep(_pkg().DISCOVER_RETRY_DELAY * (attempt + 1))
                continue
            break
        if discovered:
            merged = _pkg()._merge_discovered(existing, discovered, provider)
            selected = draft_model or (cfg["model"] if provider == cfg["provider"] else "")
            if selected:
                selected, merged = _pkg()._ensure_model(merged, selected, provider)
            models_at = _pkg()._store(ctx).now()
            saved_base = _pkg()._clean_base(cfg["provider"], cfg["base_url"])
            if provider == cfg["provider"] and base == saved_base:
                saved = self.load(ctx, user)
                saved["models"] = merged
                saved["model"] = selected
                saved["models_at"] = models_at
                saved["models_provider"] = provider
                self._write(ctx, user, saved)
            return {
                "ok": True,
                "provider": provider,
                "models": [entry["id"] for entry in merged],
                "model_directory": merged,
                "model_entries": merged,
                "source": "api",
                "error": "",
                "reasoning_levels": _pkg().REASONING_LEVELS,
            }
        return {
            "ok": bool(fallback),
            "provider": provider,
            "models": [entry["id"] for entry in fallback],
            "model_directory": fallback,
            "model_entries": fallback,
            "source": "fallback",
            "error": error,
            "reasoning_levels": _pkg().REASONING_LEVELS,
        }
