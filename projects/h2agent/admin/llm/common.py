"""
# h2agent 模型配置共享辅助 / h2agent model config shared helpers

共享 _pkg()/store 访问，provider 默认值、模型条目规范化、容量解析、输入类型/推理等级规范化、
模型目录清洗/补齐与重试策略规范化。
Shared _pkg()/store access, provider defaults, model entry normalization, capacity parsing,
input-type/reasoning-effort normalization, model list sanitizing/ensuring and retry policy.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import re
import sys
from typing import Any

_PACKAGE: Any = sys.modules.get(__package__) if __package__ else None


def _pkg() -> Any:
    """# 取当前 llm 包模块（共享调用与单测 monkeypatch 查找）。LLM package module."""
    if _PACKAGE is not None:
        return _PACKAGE
    return sys.modules[__package__]


def _store(ctx: Any) -> Any:
    """# 经 ctx.module 取 store 模块（热加载）。Load the store module via ctx.module."""
    return ctx.module.load_module("h2agent/admin/store")


def _clean_base(provider: str, raw: Any) -> str:
    """# 规范化 Base URL。Normalize a base URL."""
    value = str(raw or "").strip().rstrip("/")
    if provider == "deepseek":
        return value or _pkg().DEEPSEEK_BASE
    return value


def _valid_url(url: str) -> bool:
    """# 校验 http(s) URL（无凭据/查询/片段）。Validate an http(s) URL without secrets."""
    return url.startswith(("http://", "https://")) and "@" not in url.split("://", 1)[1]


def _clean_text(raw: Any, limit: int) -> str:
    """# 规范文本字段（折叠空白并截断）。Normalize a text field."""
    if not isinstance(raw, str):
        return ""
    return " ".join(raw.replace("\r", " ").replace("\n", " ").split())[:limit]


def _provider_defaults(provider: str) -> dict[str, Any]:
    """# 某 provider 的兜底元数据（未知模型/缺省字段）。Fallback metadata for a provider."""
    if provider == "deepseek":
        return {
            "context_window": _pkg().DEEPSEEK_DEFAULT_CONTEXT,
            "max_output_tokens": _pkg().DEEPSEEK_DEFAULT_MAX_OUTPUT,
            "input_types": ["text"],
        }
    return {
        "context_window": _pkg().OPENAI_DEFAULT_CONTEXT,
        "max_output_tokens": _pkg().OPENAI_DEFAULT_MAX_OUTPUT,
        "input_types": ["text"],
    }


def _known_default(provider: str, model_id: str) -> dict[str, Any] | None:
    """# 内置模型默认值（仅 DeepSeek 官方目录）。Built-in model defaults."""
    if provider != "deepseek":
        return None
    item = _pkg().DEEPSEEK_MODEL_DEFAULTS.get(model_id)
    if item is None:
        return None
    return {
        "name": item["name"],
        "context_window": int(item["context_window"]),
        "max_output_tokens": int(item["max_output_tokens"]),
        "input_types": list(item["input_types"]),
    }


def _default_models(provider: str) -> list[dict[str, Any]]:
    """# 某 provider 的默认模型目录（深拷贝）。Default model directory for a provider."""
    if provider == "deepseek":
        return [
            {
                "id": model_id,
                "name": str(item["name"]),
                "context_window": int(item["context_window"]),
                "max_output_tokens": int(item["max_output_tokens"]),
                "input_types": list(item["input_types"]),
            }
            for model_id, item in _pkg().DEEPSEEK_MODEL_DEFAULTS.items()
        ]
    return []


def parse_token_count(raw: Any) -> int | None:
    """# 解析 token 数量：支持整数、带千分位或 K/M/B 十进制单位（如 128K、1M、1.5M、1B）。
    Parse a token count from an int or a string with K/M/B decimal units; None when unreadable."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        if raw != raw or raw in {float("inf"), float("-inf")}:
            return None
        rounded = round(raw)
        return int(rounded) if abs(raw - rounded) < 1e-6 else None
    if isinstance(raw, str):
        text = raw.strip().replace(",", "").replace("_", "").replace(" ", "")
        if not text:
            return None
        match = _pkg()._CAPACITY_RE.match(text)
        if match is None:
            return None
        scale = _pkg()._CAPACITY_SCALE.get((match.group(2) or "").lower(), 1)
        scaled = float(match.group(1)) * scale
        rounded = round(scaled)
        return int(rounded) if abs(scaled - rounded) < 1e-6 else None
    return None


def _parse_capacity(raw: Any, label: str, *, strict: bool) -> int | None:
    """# 校验正 token 容量；空值返回 None（走默认），非法值 strict 时抛 ValueError。Parse capacity."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    value = _pkg().parse_token_count(raw)
    if value is None or value < 1 or value > _pkg().MAX_TOKENS_LIMIT:
        if strict:
            raise ValueError(f"{label}必须是正整数（可用 K/M/B 单位，如 1M、128K）")
        return None
    return value


def _norm_input_types(raw: Any, fallback: list[str] | None = None) -> list[str] | None:
    """# 规范化输入类型（至少包含 text，可含 image）；无法解析时用 fallback。Normalize input types."""
    tokens: list[str] = []
    if isinstance(raw, str):
        tokens = [part for part in re.split(r"[,+/|;\s]+", raw.strip().lower()) if part]
    elif isinstance(raw, (list, tuple, set)):
        tokens = [item.strip().lower() for item in raw if isinstance(item, str) and item.strip()]
    elif isinstance(raw, dict):
        for key, value in raw.items():
            if value is True:
                tokens.append(str(key).strip().lower())
    out: list[str] = []
    for token in tokens:
        if token in {"text", "文本", "txt"} and "text" not in out:
            out.append("text")
        elif (
            token in {"image", "images", "vision", "图片", "图像", "multimodal"}
            and "image" not in out
        ):
            out.append("image")
    if not out and fallback:
        out = [item for item in fallback if item in _pkg().INPUT_TYPES]
    if not out:
        return None
    if "text" not in out:
        out.insert(0, "text")
    return [item for item in _pkg().INPUT_TYPES if item in out]


def _norm_reasoning_efforts(raw: Any) -> list[str] | None:
    """# 规范化每模型推理等级（可选）。Normalize optional per-model reasoning efforts."""
    if raw is None or raw is False:
        return None
    items: list[str] = []
    if isinstance(raw, str):
        items = [item.strip() for item in re.split(r"[,/\s]+", raw.strip()) if item.strip()]
    elif isinstance(raw, (list, tuple, set)):
        items = [item.strip() for item in raw if isinstance(item, str) and item.strip()]
    elif isinstance(raw, dict):
        items = [str(key).strip() for key in raw]
    out = [level for level in _pkg().REASONING_LEVELS if level in items]
    return out or None


def _first_present(raw: dict[str, Any], keys: tuple[str, ...]) -> Any:
    """# 取第一个存在的字段（含显式空值，便于区分“未提供”与“清空”）。First present key."""
    for key in keys:
        if key in raw and raw[key] is not None:
            return raw[key]
    return None


def _entry_from(raw: Any, provider: str, *, strict: bool, index: int = 0) -> dict[str, Any] | None:
    """# 将字符串/对象规范化为模型目录项；缺省字段按内置/provider 默认补齐。Normalize one entry."""
    if isinstance(raw, str):
        mid = _pkg()._clean_text(raw, _pkg().MAX_ID_LEN)
        if not mid:
            return None
        raw = {"id": mid}
    if not isinstance(raw, dict):
        if strict:
            raise ValueError(f"模型目录第 {index + 1} 行格式无效")
        return None
    mid = _pkg()._clean_text(raw.get("id"), _pkg().MAX_ID_LEN)
    if not mid:
        return None
    known = _pkg()._known_default(provider, mid) or {}
    defaults = _pkg()._provider_defaults(provider)
    name = _pkg()._clean_text(raw.get("name"), _pkg().MAX_NAME_LEN) or str(known.get("name") or mid)
    context_raw = _pkg()._first_present(
        raw, ("context_window", "contextWindow", "context_length", "max_context_length")
    )
    context = _pkg()._parse_capacity(context_raw, f"模型 {mid} 的上下文窗口", strict=strict)
    if context is None:
        context = int(known.get("context_window", defaults["context_window"]))
    max_raw = _pkg()._first_present(
        raw,
        ("max_output_tokens", "maxTokens", "max_completion_tokens", "max_tokens"),
    )
    max_output = _pkg()._parse_capacity(max_raw, f"模型 {mid} 的最大输出 token 数", strict=strict)
    if max_output is None:
        fallback = int(known.get("max_output_tokens", defaults["max_output_tokens"]))
        max_output = min(fallback, context) if context > 0 else fallback
    fallback_inputs = list(known.get("input_types") or defaults["input_types"])
    raw_inputs = _pkg()._first_present(
        raw,
        (
            "input_types",
            "inputModalities",
            "input_modalities",
            "input",
            "modalities",
        ),
    )
    if raw_inputs is None:
        input_types = fallback_inputs
    else:
        normalized = _pkg()._norm_input_types(raw_inputs, fallback=None)
        if normalized is None:
            if strict:
                raise ValueError(f"模型 {mid} 的输入类型至少选择 文本 或 图片")
            normalized = fallback_inputs
        input_types = normalized
    entry: dict[str, Any] = {
        "id": mid,
        "name": name,
        "context_window": int(context),
        "max_output_tokens": int(max_output),
        "input_types": input_types,
    }
    efforts = _pkg()._norm_reasoning_efforts(
        _pkg()._first_present(raw, ("reasoning_efforts", "reasoningEfforts"))
    )
    if efforts:
        entry["reasoning_efforts"] = efforts
    return entry


def _sanitize_models(raw_models: Any, provider: str, *, strict: bool) -> list[dict[str, Any]]:
    """# 规范化模型目录数组（去空行/去重/限 80 项）；strict 对非法行报错。Sanitize model list."""
    if not isinstance(raw_models, list):
        if strict:
            raise ValueError("模型目录必须是数组")
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_models):
        if raw is None:
            continue
        entry = _pkg()._entry_from(raw, provider, strict=strict, index=index)
        if entry is None:
            continue
        mid = entry["id"]
        if mid in seen:
            if strict:
                raise ValueError(f"模型目录中存在重复的模型 ID：{mid}")
            continue
        seen.add(mid)
        out.append(entry)
        if len(out) >= _pkg().MAX_MODELS:
            break
    return out


def _ensure_model(
    models: list[dict[str, Any]], model_id: Any, provider: str
) -> tuple[str, list[dict[str, Any]]]:
    """# 保证所选模型存在于目录中（缺失时按默认元数据自动添加）。Ensure selected model exists."""
    mid = _pkg()._clean_text(model_id, _pkg().MAX_ID_LEN) or _pkg().DEFAULT_MODEL
    if not any(entry["id"] == mid for entry in models):
        entry = _pkg()._entry_from(mid, provider, strict=False)
        if entry is not None:
            models.append(entry)
    return mid, models


def _norm_retry_policy(raw: Any, fallback: str = "normal") -> str:
    """# 规范化重试策略（normal=仅临时错误，always=总是重试）。Normalize retry policy."""
    value = str(raw or "").strip()
    return value if value in _pkg().RETRY_POLICIES else fallback
