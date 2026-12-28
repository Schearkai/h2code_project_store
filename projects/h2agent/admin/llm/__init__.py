"""
# h2agent 每用户模型配置包入口 / h2agent per-user model settings package entry

原 admin/llm.py 按职责拆分为本包：constants（默认值/阈值/上限/内置目录）、common（provider 默认/条目
规范化/容量解析/目录清洗）、discovery（/models 解析/合并/默认值映射 + DiscoveryMixin.discover）、
service（LlmService 组合与读写/公开/runtime_provider）。本入口只做 re-export，保持全部公开/私有名称、
签名、行为与 ModuleLoader ref h2agent/admin/llm；子模块经 _pkg() 读取包级名称，保留包属性 monkeypatch
语义（如 DISCOVER_RETRY_DELAY）。
Former admin/llm.py split into constants, common, discovery and service; this entry only
re-exports every original public/private module-level name so callers, tests and the
h2agent/admin/llm ModuleLoader ref keep working. Submodules resolve package attributes via
_pkg() to preserve package-level monkeypatch semantics (e.g. DISCOVER_RETRY_DELAY).

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .common import (
    _clean_base,
    _clean_text,
    _default_models,
    _ensure_model,
    _entry_from,
    _first_present,
    _known_default,
    _norm_input_types,
    _norm_reasoning_efforts,
    _norm_retry_policy,
    _parse_capacity,
    _provider_defaults,
    _sanitize_models,
    _store,
    _valid_url,
    parse_token_count,
)
from .constants import (
    _CAPACITY_RE,
    _CAPACITY_SCALE,
    DEEPSEEK_BASE,
    DEEPSEEK_DEFAULT_CONTEXT,
    DEEPSEEK_DEFAULT_MAX_OUTPUT,
    DEEPSEEK_MODEL_DEFAULTS,
    DEEPSEEK_MODELS,
    DEFAULT_MODEL,
    DISCOVER_ATTEMPTS,
    DISCOVER_PLAUSIBLE_CONTEXT,
    DISCOVER_PLAUSIBLE_MAX_OUTPUT,
    DISCOVER_RETRY_DELAY,
    DISCOVER_TIMEOUT,
    INPUT_TYPES,
    MAX_ID_LEN,
    MAX_MODELS,
    MAX_NAME_LEN,
    MAX_TOKENS_LIMIT,
    MODELS_TTL,
    OPENAI_DEFAULT_CONTEXT,
    OPENAI_DEFAULT_MAX_OUTPUT,
    PROVIDERS,
    REASONING_LEVELS,
    RETRY_POLICIES,
)
from .discovery import (
    _discover_pick,
    _merge_discovered,
    _modalities_from,
    _parse_discovered_item,
    _plausible_discovered,
    _provider_defaults_map,
)
from .service import LlmService

__all__ = [
    "Any",
    "DEEPSEEK_BASE",
    "DEEPSEEK_DEFAULT_CONTEXT",
    "DEEPSEEK_DEFAULT_MAX_OUTPUT",
    "DEEPSEEK_MODELS",
    "DEEPSEEK_MODEL_DEFAULTS",
    "DEFAULT_MODEL",
    "DISCOVER_ATTEMPTS",
    "DISCOVER_PLAUSIBLE_CONTEXT",
    "DISCOVER_PLAUSIBLE_MAX_OUTPUT",
    "DISCOVER_RETRY_DELAY",
    "DISCOVER_TIMEOUT",
    "INPUT_TYPES",
    "LlmService",
    "MAX_ID_LEN",
    "MAX_MODELS",
    "MAX_NAME_LEN",
    "MAX_TOKENS_LIMIT",
    "MODELS_TTL",
    "OPENAI_DEFAULT_CONTEXT",
    "OPENAI_DEFAULT_MAX_OUTPUT",
    "PROVIDERS",
    "Path",
    "REASONING_LEVELS",
    "RETRY_POLICIES",
    "_CAPACITY_RE",
    "_CAPACITY_SCALE",
    "_clean_base",
    "_clean_text",
    "_default_models",
    "_discover_pick",
    "_ensure_model",
    "_entry_from",
    "_first_present",
    "_known_default",
    "_merge_discovered",
    "_modalities_from",
    "_norm_input_types",
    "_norm_reasoning_efforts",
    "_norm_retry_policy",
    "_parse_capacity",
    "_parse_discovered_item",
    "_plausible_discovered",
    "_provider_defaults",
    "_provider_defaults_map",
    "_sanitize_models",
    "_store",
    "_valid_url",
    "hashlib",
    "json",
    "os",
    "parse_token_count",
    "re",
    "time",
    "urllib",
]
