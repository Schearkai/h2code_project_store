"""
# h2agent 模型配置常量 / h2agent model config constants

provider 默认 Base URL、模型/推理/重试策略枚举、发现超时/重试/可信阈值、容量与长度上限、内置
DeepSeek 模型默认目录与 token 容量解析正则。
Provider base URLs, model/reasoning/retry enums, discovery timeout/retry/plausibility limits,
capacity/length caps, built-in DeepSeek defaults and token-capacity parsing regex.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import re
from typing import Any

DEEPSEEK_BASE = "https://api.deepseek.com"
PROVIDERS = {"deepseek", "openai"}
INPUT_TYPES = ("text", "image")
REASONING_LEVELS = ["off", "low", "high", "max"]
RETRY_POLICIES = ("normal", "always")
DEFAULT_MODEL = "deepseek-flash"
MODELS_TTL = 600.0
DISCOVER_TIMEOUT = 8.0
DISCOVER_ATTEMPTS = 3
DISCOVER_RETRY_DELAY = 0.5
DISCOVER_PLAUSIBLE_CONTEXT = 32_768
DISCOVER_PLAUSIBLE_MAX_OUTPUT = 1_024
MAX_MODELS = 80
MAX_ID_LEN = 120
MAX_NAME_LEN = 120
MAX_TOKENS_LIMIT = 100_000_000_000
DEEPSEEK_DEFAULT_CONTEXT = 1_048_576
DEEPSEEK_DEFAULT_MAX_OUTPUT = 256_000
OPENAI_DEFAULT_CONTEXT = 1_000_000
OPENAI_DEFAULT_MAX_OUTPUT = 128_000

# 内置模型默认元数据；DeepSeek 官方目录之外的模型按 provider 默认值补齐。
DEEPSEEK_MODEL_DEFAULTS: dict[str, dict[str, Any]] = {
    "deepseek-flash": {
        "name": "DeepSeek Flash",
        "context_window": DEEPSEEK_DEFAULT_CONTEXT,
        "max_output_tokens": DEEPSEEK_DEFAULT_MAX_OUTPUT,
        "input_types": ["text", "image"],
    },
    "deepseek-v4-pro": {
        "name": "DeepSeek V4 Pro",
        "context_window": DEEPSEEK_DEFAULT_CONTEXT,
        "max_output_tokens": DEEPSEEK_DEFAULT_MAX_OUTPUT,
        "input_types": ["text"],
    },
}
DEEPSEEK_MODELS = list(DEEPSEEK_MODEL_DEFAULTS)

_CAPACITY_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*([kmb])?$", re.IGNORECASE)
_CAPACITY_SCALE = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}
