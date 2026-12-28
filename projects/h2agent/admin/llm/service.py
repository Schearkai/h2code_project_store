"""
# h2agent 每用户模型配置服务 / h2agent per-user model settings service

LlmService（单例）组合 DiscoveryMixin，提供 llm.json 读写（0600）、公开掩码配置、模型元数据/图片
门禁与 Bridge 运行时 provider 配置。
LlmService (singleton) composes DiscoveryMixin and provides llm.json read/write (0600), public
masked config, model metadata/image gating and runtime provider config for Bridge.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .common import _pkg
from .discovery import DiscoveryMixin


class LlmService(DiscoveryMixin):
    """# 每用户模型/密钥/发现的读写与校验服务（单例）。Per-user LLM settings service."""

    def _home(self, ctx: Any) -> Any:
        """# 取 Home 单例。Load Home singleton."""
        return ctx.module.load("h2agent/admin/home", class_name="Home", singleton=True)

    def path(self, ctx: Any, user: str) -> Path:
        """# 用户 llm.json 路径。User llm.json path."""
        return self._home(ctx).user_home(ctx, user) / "h2agent" / "llm.json"

    def load(self, ctx: Any, user: str) -> dict[str, Any]:
        """# 读取用户 LLM 配置（含默认值，不落盘；旧 models:[str] 兼容为对象目录）。Load config."""
        path = self.path(ctx, user)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except OSError, ValueError:
            raw = {}
        if not isinstance(raw, dict):
            raw = {}
        provider = str(raw.get("provider") or "deepseek").strip()
        if provider not in _pkg().PROVIDERS:
            provider = "deepseek"
        defaults: dict[str, Any] = {
            "provider": provider,
            "base_url": "",
            "api_key": "",
            "model": _pkg().DEFAULT_MODEL,
            "reasoning": "off",
            "retry_policy": "normal",
            "models": _pkg()._default_models(provider),
            "models_at": 0.0,
            "models_provider": provider,
            "updated_at": 0.0,
        }
        out = dict(defaults)
        for key in defaults:
            if key in raw and raw[key] is not None:
                out[key] = raw[key]
        if out["provider"] not in _pkg().PROVIDERS:
            out["provider"] = "deepseek"
        provider = out["provider"]
        if out["reasoning"] not in _pkg().REASONING_LEVELS:
            out["reasoning"] = "off"
        out["retry_policy"] = _pkg()._norm_retry_policy(out.get("retry_policy"))
        raw_models = raw.get("models")
        if isinstance(raw_models, list) and raw_models:
            models = _pkg()._sanitize_models(raw_models, provider, strict=False)
        else:
            models = _pkg()._default_models(provider)
        if not models:
            models = _pkg()._default_models(provider)
        model, models = _pkg()._ensure_model(models, out.get("model"), provider)
        out["models"] = models
        out["model"] = model
        return out

    def save(
        self, ctx: Any, user: str, payload: dict[str, Any], role: str = "user"
    ) -> dict[str, Any]:
        """# 保存用户 LLM 配置（key 写后不回显；支持清除/模型目录/重试策略）。Save user settings."""
        if not isinstance(payload, dict):
            raise ValueError("invalid payload")
        current = self.load(ctx, user)
        provider = str(payload.get("provider") or current["provider"]).strip()
        if provider not in _pkg().PROVIDERS:
            raise ValueError("provider 只能是 deepseek 或 openai")
        base_raw = payload.get("base_url", current["base_url"])
        base = _pkg()._clean_base(provider, base_raw)
        if provider == "openai" and not _pkg()._valid_url(base):
            raise ValueError("OpenAI 兼容服务必须填写有效的 http(s) Base URL")
        if provider == "deepseek" and base != _pkg().DEEPSEEK_BASE and not _pkg()._valid_url(base):
            raise ValueError("Base URL 必须是有效的 http(s) 地址")
        api_key = str(current.get("api_key") or "")
        draft_key = str(payload.get("api_key") or "").strip()
        if payload.get("clear_key") is True:
            api_key = ""
        elif draft_key:
            api_key = draft_key
        model = _pkg()._clean_text(
            payload.get("model") or current["model"] or _pkg().DEFAULT_MODEL, _pkg().MAX_ID_LEN
        )
        model = model or _pkg().DEFAULT_MODEL
        reasoning = str(payload.get("reasoning") or current["reasoning"]).strip()
        if reasoning not in _pkg().REASONING_LEVELS:
            raise ValueError("推理等级只能是 off/low/high/max")
        retry_policy = current["retry_policy"]
        if "retry_policy" in payload and payload.get("retry_policy") not in (None, ""):
            retry_policy = str(payload.get("retry_policy")).strip()
            if retry_policy not in _pkg().RETRY_POLICIES:
                raise ValueError("重试策略只能是 normal 或 always")
        current_base = _pkg()._clean_base(current["provider"], current["base_url"])
        scope_changed = provider != current["provider"] or base != current_base
        models_at = current["models_at"]
        models_provider = current["models_provider"]
        raw_models = payload.get("models") if "models" in payload else payload.get("model_entries")
        if payload.get("reset_models") is True:
            models = _pkg()._default_models(provider)
            if scope_changed:
                models_at = 0.0
                models_provider = provider
        elif raw_models is not None:
            if not isinstance(raw_models, list):
                raise ValueError("模型目录必须是数组")
            models = _pkg()._sanitize_models(raw_models, provider, strict=True)
            if not models and scope_changed:
                models = _pkg()._default_models(provider)
            if scope_changed:
                models_at = 0.0
                models_provider = provider
        elif scope_changed:
            models = _pkg()._default_models(provider)
            models_at = 0.0
            models_provider = provider
        else:
            models = [dict(entry) for entry in current["models"]]
        model, models = _pkg()._ensure_model(models, model, provider)
        data = {
            "provider": provider,
            "base_url": "" if base == _pkg().DEEPSEEK_BASE else base,
            "api_key": api_key,
            "model": model,
            "reasoning": reasoning,
            "retry_policy": retry_policy,
            "models": models,
            "models_at": models_at,
            "models_provider": models_provider,
            "updated_at": _pkg()._store(ctx).now(),
        }
        self._write(ctx, user, data)
        _pkg()._store(ctx).audit(
            ctx,
            user,
            role,
            "llm.save",
            provider,
            model=model,
            reasoning=reasoning,
            retry_policy=retry_policy,
            models_count=len(models),
            key_changed=bool(draft_key or payload.get("clear_key") is True),
        )
        return self.public(ctx, user)

    def _write(self, ctx: Any, user: str, data: dict[str, Any]) -> None:
        """# 写 llm.json（0600）。Write llm.json (0600)."""
        path = self.path(ctx, user)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)

    def public(self, ctx: Any, user: str) -> dict[str, Any]:
        """# 返回可给前端的配置（密钥只给掩码/是否配置；含富模型目录与 ID 兼容列表）。Public config."""
        cfg = self.load(ctx, user)
        key = str(cfg["api_key"] or "")
        hint = ("…" + key[-4:]) if len(key) >= 4 else ("已配置" if key else "")
        base = cfg["base_url"] or (_pkg().DEEPSEEK_BASE if cfg["provider"] == "deepseek" else "")
        directory = [dict(entry) for entry in cfg["models"]]
        return {
            "ok": True,
            "provider": cfg["provider"],
            "base_url": base,
            "base_url_override": bool(cfg["base_url"]),
            "has_key": bool(key),
            "key_hint": hint,
            "model": cfg["model"],
            "reasoning": cfg["reasoning"],
            "retry_policy": cfg["retry_policy"],
            "retry_policy_levels": list(_pkg().RETRY_POLICIES),
            "models": [entry["id"] for entry in directory],
            "model_directory": directory,
            "model_entries": directory,
            "provider_defaults": _pkg()._provider_defaults_map(),
            "models_at": cfg["models_at"],
            "reasoning_levels": _pkg().REASONING_LEVELS,
            "default_base": _pkg().DEEPSEEK_BASE if cfg["provider"] == "deepseek" else "",
            "input_type_options": list(_pkg().INPUT_TYPES),
        }

    def model_meta(self, ctx: Any, user: str, model_id: Any) -> dict[str, Any]:
        """# 取某模型的目录元数据（未收录时按默认值合成；用于桥接/图片门禁/上下文窗口）。Model metadata."""
        cfg = self.load(ctx, user)
        provider = cfg["provider"]
        mid = _pkg()._clean_text(model_id, _pkg().MAX_ID_LEN) or cfg["model"]
        for entry in cfg["models"]:
            if entry["id"] == mid:
                return dict(entry)
        entry = _pkg()._entry_from(mid, provider, strict=False)
        if entry is not None:
            return entry
        base = _pkg()._provider_defaults(provider)
        return {"id": mid, "name": mid, **base}

    def supports_image(self, ctx: Any, user: str, model_id: Any) -> bool:
        """# 模型目录是否声明支持图片输入。Whether the model declares image input support."""
        return "image" in self.model_meta(ctx, user, model_id)["input_types"]

    def runtime_provider(self, ctx: Any, user: str) -> dict[str, Any]:
        """# 构造给 Bridge 的运行时 provider 配置（含模型目录/摘要/重试策略）。Build runtime config."""
        cfg = self.load(ctx, user)
        provider = cfg["provider"]
        base = cfg["base_url"] or (_pkg().DEEPSEEK_BASE if provider == "deepseek" else "")
        key = str(cfg["api_key"] or "")
        fingerprint = hashlib.sha256(
            (provider + "|" + base + "|" + key).encode("utf-8")
        ).hexdigest()[:12]
        model = cfg["model"] or _pkg().DEFAULT_MODEL
        reasoning = cfg["reasoning"] if cfg["reasoning"] in _pkg().REASONING_LEVELS else "off"
        retry_policy = _pkg()._norm_retry_policy(cfg.get("retry_policy"))
        directory = [dict(entry) for entry in cfg["models"]]
        models_digest = hashlib.sha256(
            json.dumps(
                {"models": directory, "retry_policy": retry_policy},
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()[:12]
        model_ids = [entry["id"] for entry in directory]
        if provider == "deepseek":
            env = {"DEEPSEEK_API_KEY": key}
            if cfg["base_url"]:
                env["DEEPSEEK_BASE_URL"] = base
            return {
                "provider_type": "deepseek",
                "provider_id": "deepseek-official",
                "base_url": base,
                "api_key": key,
                "model": model,
                "reasoning": reasoning,
                "retry_policy": retry_policy,
                "env": env,
                "models": model_ids,
                "model_directory": directory,
                "model_entries": directory,
                "models_digest": models_digest,
                "fingerprint": fingerprint,
            }
        if model not in model_ids:
            model_ids.insert(0, model)
        efforts: dict[str, Any] = {"off": None}
        for level in ("low", "high", "max"):
            efforts[level] = level
        return {
            "provider_type": "openai",
            "provider_id": "h2agent-openai",
            "base_url": base,
            "api_key": key,
            "model": model,
            "reasoning": reasoning,
            "retry_policy": retry_policy,
            "env": {"H2AGENT_LLM_KEY": key},
            "models": model_ids[: _pkg().MAX_MODELS],
            "model_directory": directory[: _pkg().MAX_MODELS],
            "model_entries": directory[: _pkg().MAX_MODELS],
            "models_digest": models_digest,
            "efforts": efforts,
            "fingerprint": fingerprint,
        }
