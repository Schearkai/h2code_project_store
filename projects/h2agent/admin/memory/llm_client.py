"""
# 用户模型 JSON 客户端 / User LLM JSON client.

不引入额外依赖，直接复用 LlmService.runtime_provider 的 provider/base/key/model；
用户未配置 Key 或请求失败时抛出可读异常，由后台任务记录 last_error。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Any

DEFAULT_BASE = "https://api.deepseek.com"
TIMEOUT_SECONDS = 120
RETRY_ATTEMPTS = 3
RETRY_DELAYS = (0.6, 1.4)
TRANSIENT_HTTP = (408, 409, 425, 429, 500, 502, 503, 504)
FENCE = chr(96) * 3


def _extract_json(text: str) -> Any:
    """# 从模型输出提取 JSON（容忍代码围栏与前后说明）。Extract JSON object."""
    raw = str(text or "").strip()
    match = re.search(FENCE + r"(?:json)?\s*(.*?)" + FENCE, raw, re.S)
    if match:
        raw = match.group(1).strip()
    try:
        return json.loads(raw)
    except ValueError:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        return json.loads(raw[start : end + 1])
    raise ValueError("模型未返回有效 JSON")


def chat_json(
    ctx: Any,
    user: str,
    *,
    system: str,
    prompt: str,
    max_tokens: int = 1400,
    temperature: float = 0.2,
    timeout_seconds: float = TIMEOUT_SECONDS,
    retry_attempts: int = RETRY_ATTEMPTS,
) -> tuple[Any, str]:
    """# 调用用户模型并解析 JSON，返回 (对象, 模型名)。Call user model and parse JSON."""
    llm = ctx.module.load("h2agent/admin/llm", class_name="LlmService", singleton=True)
    cfg = llm.runtime_provider(ctx, user)
    key = str(cfg.get("api_key") or "").strip()
    if not key:
        raise RuntimeError("用户未配置模型 API Key")
    base = str(cfg.get("base_url") or DEFAULT_BASE).rstrip("/") or DEFAULT_BASE
    url = base + "/chat/completions"
    model = str(cfg.get("model") or "").strip()
    provider_type = str(cfg.get("provider_type") or "")
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if provider_type == "deepseek":
        payload["response_format"] = {"type": "json_object"}
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "h2agent-memory/1.0",
        "Authorization": "Bearer " + key,
    }
    if provider_type == "deepseek":
        headers["x-api-key"] = key
    attempts = max(1, int(retry_attempts))
    timeout = max(1.0, float(timeout_seconds))
    raw = ""
    last_error = ""
    for attempt in range(attempts):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
                data = json.loads(resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace"))
            choices = data.get("choices") or []
            message = choices[0].get("message") if choices else {}
            raw = str((message or {}).get("content") or "")
            break
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read(2048).decode("utf-8", errors="replace")[:200]
            except Exception:  # noqa: BLE001 - best-effort error detail
                detail = ""
            last_error = f"模型请求失败（HTTP {exc.code}）{detail}"
            if attempt == 0 and "response_format" in payload and exc.code in (400, 422):
                payload.pop("response_format", None)
                continue
            if exc.code in TRANSIENT_HTTP and attempt < attempts - 1:
                time.sleep(RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)])
                continue
            raise RuntimeError(last_error) from exc
        except Exception as exc:  # noqa: BLE001 - network diagnostic boundary
            last_error = f"模型请求异常：{type(exc).__name__}：{str(exc)[:180]}"
            if attempt < attempts - 1:
                time.sleep(RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)])
                continue
            raise RuntimeError(last_error) from exc
    if not raw.strip():
        raise RuntimeError("模型返回空内容")
    try:
        return _extract_json(raw), model
    except Exception as exc:
        raise RuntimeError("记忆/技能 JSON 解析失败：" + str(exc)[:120]) from exc
