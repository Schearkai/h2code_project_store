"""
# h2agent Bridge 模型与运行时配置 / h2agent Bridge model and runtime config

把 LlmService.runtime_provider 提供的模型目录规范化为 DSH provider patch 条目（OpenAI 兼容与
DeepSeek 官方），处理 reasoningEfforts/retryPolicy 以及运行时配置 patch（agent-loop/subagent/
bash/pwsh/模型选择）；供 patches 子模块生成泳道 patch JSON 使用。
Normalizes the model catalog from LlmService.runtime_provider into DSH provider patch entries
(OpenAI-compatible and DeepSeek official), including reasoningEfforts/retryPolicy and runtime-config
patches (agent-loop/subagent/bash/pwsh/model selection) consumed by the patches submodule.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from typing import Any

from .helpers import _positive_int

# 模型目录兜底（旧 cfg/单测仅含 IDs 时使用；正常由 LlmService.runtime_provider 提供完整目录与摘要）。
_DEEPSEEK_MODEL_FALLBACKS: dict[str, dict[str, Any]] = {
    "deepseek-flash": {
        "name": "DeepSeek Flash",
        "context_window": 1_048_576,
        "max_output_tokens": 256_000,
        "input_types": ["text", "image"],
    },
    "deepseek-v4-pro": {
        "name": "DeepSeek V4 Pro",
        "context_window": 1_048_576,
        "max_output_tokens": 256_000,
        "input_types": ["text"],
    },
}
_DEEPSEEK_FLASH_CAPABILITIES = {"systemPromptUpdate": "in-history", "toolUpdate": "addition-only"}
_OPENAI_FALLBACK_META: dict[str, Any] = {
    "context_window": 1_000_000,
    "max_output_tokens": 128_000,
    "input_types": ["text"],
}
_RETRY_POLICY_MODES = {"normal", "always"}
_OPENAI_REASONING_LEVELS = ("off", "low", "high", "max")


def _fallback_meta(provider_type: str, model_id: str) -> dict[str, Any]:
    """# 某 provider/模型缺省元数据（DeepSeek 内置目录/通用兜底）。Fallback metadata for a runtime model."""
    if provider_type == "deepseek":
        item = _DEEPSEEK_MODEL_FALLBACKS.get(model_id)
        if item is not None:
            return item
        return {
            "name": model_id or "deepseek-flash",
            "context_window": 1_048_576,
            "max_output_tokens": 256_000,
            "input_types": ["text"],
        }
    return {
        "name": model_id or "model",
        "context_window": _OPENAI_FALLBACK_META["context_window"],
        "max_output_tokens": _OPENAI_FALLBACK_META["max_output_tokens"],
        "input_types": list(_OPENAI_FALLBACK_META["input_types"]),
    }


def _entry_from_runtime(raw: Any, provider_type: str) -> dict[str, Any] | None:
    """# 规范化运行时模型条目（字符串/对象；缺省字段按兜底补齐）。Normalize one runtime model entry."""
    if isinstance(raw, str):
        raw = {"id": raw}
    if not isinstance(raw, dict):
        return None
    mid = str(raw.get("id") or "").strip()[:120]
    if not mid:
        return None
    fb = _fallback_meta(provider_type, mid)
    context = raw.get("context_window", raw.get("contextWindow"))
    max_out = raw.get("max_output_tokens", raw.get("maxTokens"))
    inputs = raw.get("input_types", raw.get("input", raw.get("inputModalities")))
    input_list: list[str] = []
    if isinstance(inputs, (list, tuple)):
        input_list = [
            str(item).strip() for item in inputs if str(item).strip() in {"text", "image"}
        ]
    if not input_list:
        input_list = list(fb["input_types"])
    if "text" not in input_list:
        input_list.insert(0, "text")
    name = str(raw.get("name") or "").strip()[:120] or str(fb["name"] or mid)
    efforts = raw.get("reasoning_efforts", raw.get("reasoningEfforts"))
    entry: dict[str, Any] = {
        "id": mid,
        "name": name,
        "context_window": _positive_int(context, int(fb["context_window"])),
        "max_output_tokens": _positive_int(max_out, int(fb["max_output_tokens"])),
        "input_types": [item for item in ("text", "image") if item in input_list],
    }
    if isinstance(efforts, (list, tuple)) and efforts:
        valid = [str(item) for item in efforts if str(item) in _OPENAI_REASONING_LEVELS]
        if valid:
            entry["reasoning_efforts"] = valid
    return entry


def _model_entries(cfg: dict[str, Any], provider_type: str) -> list[dict[str, Any]]:
    """# 解析运行时模型目录并保证所选模型存在。Resolve runtime entries, ensuring the selected model."""
    entries: list[dict[str, Any]] = []
    raw_dir = cfg.get("model_directory") or cfg.get("model_entries")
    source = raw_dir if isinstance(raw_dir, list) and raw_dir else cfg.get("models")
    if isinstance(source, list):
        for item in source:
            entry = _entry_from_runtime(item, provider_type)
            if entry is not None and all(existing["id"] != entry["id"] for existing in entries):
                entries.append(entry)
            if len(entries) >= 80:
                break
    selected = str(cfg.get("model") or "").strip()[:120]
    if selected and all(entry["id"] != selected for entry in entries):
        entry = _entry_from_runtime({"id": selected}, provider_type)
        if entry is not None:
            entries.append(entry)
    if not entries:
        entry = _entry_from_runtime({"id": selected or "deepseek-flash"}, provider_type)
        if entry is not None:
            entries.append(entry)
    return entries


def _reasoning_efforts_for(entry: dict[str, Any]) -> dict[str, Any]:
    """# 构造 pi-ai 每模型 reasoningEfforts 映射（默认 off/low/high/max）。Build reasoningEfforts map."""
    levels = entry.get("reasoning_efforts") or list(_OPENAI_REASONING_LEVELS)
    out: dict[str, Any] = {}
    for level in levels:
        if level == "off":
            out["off"] = None
        elif level in {"low", "high", "max"}:
            out[level] = level
    if "off" not in out:
        out = {"off": None, **out}
    return out


def _openai_model_patches(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """# OpenAI 兼容 provider 的 DSH 模型条目。DSH models for the OpenAI-compatible provider."""
    return [
        {
            "id": entry["id"],
            "name": entry["name"],
            "contextWindow": entry["context_window"],
            "maxTokens": entry["max_output_tokens"],
            "input": list(entry["input_types"]),
            "reasoningEfforts": _reasoning_efforts_for(entry),
        }
        for entry in entries
    ]


def _deepseek_model_patches(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """# DeepSeek 官方 provider 的 DSH 模型条目（保留 flash 增量提示词/工具能力）。DSH deepseek models."""
    models: list[dict[str, Any]] = []
    for entry in entries:
        item = {
            "id": entry["id"],
            "name": entry["name"],
            "contextWindow": entry["context_window"],
            "maxTokens": entry["max_output_tokens"],
            "inputModalities": list(entry["input_types"]),
        }
        if entry["id"] == "deepseek-flash":
            item.update(_DEEPSEEK_FLASH_CAPABILITIES)
        models.append(item)
    return models


def _retry_policy_patch(cfg: dict[str, Any]) -> dict[str, Any] | None:
    """# 重试策略补丁（normal=仅临时错误，always=总是重试）；未配置/非法返回 None。Retry policy patch."""
    mode = str(cfg.get("retry_policy") or "").strip()
    if mode not in _RETRY_POLICY_MODES:
        return None
    return {"mode": mode}


def _runtime_int(runtime: dict[str, Any], key: str, default: int) -> int:
    """# 读取已校验的运行时配置整数（异常回退默认）。Read a validated runtime int."""
    value = runtime.get(key) if isinstance(runtime, dict) else None
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return value


def _runtime_config_patches(runtime: dict[str, Any]) -> list[dict[str, Any]]:
    """# 构造运行时配置 patch（agent-loop/subagent/bash/pwsh/模型选择）。Build runtime patches."""
    max_parallel = _runtime_int(runtime, "max_parallel_tool_calls", 10)
    max_depth = _runtime_int(runtime, "subagent_max_depth", 1)
    max_active = _runtime_int(runtime, "subagent_max_active_subagents", 8)
    timeout_ms = _runtime_int(runtime, "bash_timeout_ms", 60000)
    max_output = _runtime_int(runtime, "bash_max_output_bytes", 64000)
    shell_cfg: dict[str, int] = {"timeoutMs": timeout_ms, "maxOutputBytes": max_output}
    if timeout_ms > 600_000:
        # bash-local/pwsh-local 默认 maxTimeoutMs=600000；超长超时需同步抬高上限才生效。
        shell_cfg["maxTimeoutMs"] = timeout_ms
    return [
        {"id": "agent-loop", "config": {"maxParallelToolCalls": max_parallel}},
        {"id": "subagent", "config": {"maxDepth": max_depth, "maxActiveSubagents": max_active}},
        {"id": "bash-sandbox", "config": dict(shell_cfg)},
        {"id": "pwsh-sandbox", "config": dict(shell_cfg)},
        # 模型选择默认关闭：启用需 allowedModels/defaultModel 路由策略，暂不开放 UI 配置。
        {
            "id": "subagent-model-selection-settings",
            "config": {"enabled": False, "allowedModels": []},
        },
    ]
