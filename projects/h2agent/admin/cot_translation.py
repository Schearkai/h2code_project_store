"""
# 思考过程翻译服务 / thinking translation service

为 h2agent “思考过程机器翻译”原生插件提供免密钥 Bing/Google 翻译。默认 Bing，目标语言 auto
解析为当前界面语言中文；超过单次上限的文本按空白分段翻译后按原分隔符拼接。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

PLUGIN_ID = "h2agent-cot-translation"
DEFAULT_PROVIDER = "bing"
DEFAULT_TARGET = "auto"
PROVIDERS = ("bing", "google")
BING_ENDPOINT = "https://edge.microsoft.com/translate/translatetext"
GOOGLE_ENDPOINT = "https://translate.googleapis.com/translate_a/single"
CHUNK_CHARS = 4000
MAX_TEXT_CHARS = 12000
TIMEOUT_SECONDS = 15
MAX_RESPONSE_BYTES = 1000000
_LANG_RE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$")

__all__ = [
    "PLUGIN_ID",
    "TranslationError",
    "normalize_target_language",
    "resolve_settings",
    "split_text",
    "translate_text",
]


class TranslationError(RuntimeError):
    """# 上游翻译失败（无需向用户暴露文本内容）。Upstream translation failure."""


def _normalize_provider(value: Any) -> str:
    """# 校验并规范化翻译服务名称。Validate translation provider name."""
    provider = str(value or DEFAULT_PROVIDER).strip().lower()
    if provider not in PROVIDERS:
        raise ValueError("不支持的翻译服务: " + provider[:40])
    return provider


def normalize_target_language(value: Any) -> str:
    """# 规范化目标语言代码；auto 解析为当前中文界面。Normalize target language."""
    raw = str(value or DEFAULT_TARGET).strip().lower()
    if not raw or raw == "auto":
        return "zh"
    if not _LANG_RE.match(raw):
        raise ValueError("目标语言代码无效: " + raw[:40])
    return raw


def resolve_settings(values: dict[str, Any] | None) -> tuple[str, str]:
    """# 解析插件配置中的翻译服务与目标语言。Resolve plugin translation settings."""
    data = values if isinstance(values, dict) else {}
    provider = _normalize_provider(data.get("provider"))
    target = normalize_target_language(data.get("target_language"))
    return provider, target


def _provider_language(target: str, provider: str) -> str:
    """# 将目标语言代码映射为服务商语言代码。Map target language for provider."""
    tag = str(target or "").strip().lower()
    if provider == "bing":
        if tag in {"zh", "zh-cn", "zh-sg", "zh-hans"}:
            return "zh-Hans"
        if tag in {"zh-tw", "zh-hk", "zh-mo", "zh-hant"}:
            return "zh-Hant"
        return tag
    if tag in {"zh", "zh-cn", "zh-sg", "zh-hans"}:
        return "zh-CN"
    if tag in {"zh-tw", "zh-hk", "zh-mo", "zh-hant"}:
        return "zh-TW"
    return tag


def split_text(text: str, limit: int = CHUNK_CHARS) -> list[tuple[str, str]]:
    """# 按空白分段返回 (待翻译片段, 片段后的原始分隔符)。Split text preserving separators."""
    source = str(text or "")
    if limit < 1:
        raise ValueError("分段上限必须大于 0")
    if len(source) <= limit:
        return [(source, "")]
    out: list[tuple[str, str]] = []
    rest = source
    while len(rest) > limit:
        window = rest[:limit]
        cut = 0
        for match in reversed(list(re.finditer(r"\s+", window))):
            if match.start() > 0:
                cut = match.start()
                break
        if cut <= 0:
            punct = max(
                window.rfind("."),
                window.rfind("!"),
                window.rfind("?"),
                window.rfind("。"),
                window.rfind("！"),
                window.rfind("？"),
            )
            if punct >= limit // 2:
                cut = punct + 1
        if cut <= 0:
            cut = limit
        chunk = rest[:cut]
        tail = rest[cut:]
        separator = ""
        gap = re.match(r"\s+", tail)
        if gap:
            separator = gap.group(0)
            tail = tail[gap.end():]
        out.append((chunk, separator))
        rest = tail
    if rest:
        out.append((rest, ""))
    return out


def _request_json(req: urllib.request.Request, label: str) -> Any:
    """# 发送上游请求并解析 JSON；错误信息不包含原文本。Post and parse JSON."""
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise TranslationError(label + " 服务返回 HTTP " + str(exc.code)) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TranslationError(label + " 翻译服务暂时无法连接") from exc
    if len(raw) > MAX_RESPONSE_BYTES:
        raise TranslationError(label + " 返回内容过大")
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise TranslationError(label + " 返回了无法解析的结果") from exc


def _bing_translate(text: str, target: str) -> str:
    """# 调用 Bing Edge 免密钥翻译端点。Call Bing anonymous translation endpoint."""
    query = urllib.parse.urlencode(
        {"to": _provider_language(target, "bing"), "isEnterpriseClient": "false"}
    )
    req = urllib.request.Request(
        BING_ENDPOINT + "?" + query,
        data=json.dumps([text], ensure_ascii=False).encode("utf-8"),
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        method="POST",
    )
    data = _request_json(req, "Bing")
    if not isinstance(data, list) or not data:
        raise TranslationError("Bing 返回结构异常")
    first = data[0]
    translations = first.get("translations") if isinstance(first, dict) else None
    if not isinstance(translations, list) or not translations:
        raise TranslationError("Bing 未返回译文")
    item = translations[0]
    result = item.get("text") if isinstance(item, dict) else None
    if not isinstance(result, str):
        raise TranslationError("Bing 未返回译文")
    return result


def _google_translate(text: str, target: str) -> str:
    """# 调用 Google 免密钥翻译端点。Call Google anonymous translation endpoint."""
    form = urllib.parse.urlencode(
        {
            "client": "gtx",
            "sl": "auto",
            "tl": _provider_language(target, "google"),
            "dt": "t",
            "q": text,
        }
    )
    req = urllib.request.Request(
        GOOGLE_ENDPOINT,
        data=form.encode("utf-8"),
        headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    data = _request_json(req, "Google")
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        raise TranslationError("Google 返回结构异常")
    parts: list[str] = []
    for segment in data[0]:
        if isinstance(segment, list) and segment and isinstance(segment[0], str):
            parts.append(segment[0])
    if not parts:
        raise TranslationError("Google 未返回译文")
    return "".join(parts)


def translate_text(
    text: str, provider: str = DEFAULT_PROVIDER, target: str = DEFAULT_TARGET
) -> dict[str, Any]:
    """# 翻译思考文本并返回译文与服务信息。Translate text and return metadata."""
    provider_name = _normalize_provider(provider)
    target_name = normalize_target_language(target)
    source = str(text or "")
    if not source.strip():
        raise ValueError("缺少需要翻译的思考内容")
    if len(source) > MAX_TEXT_CHARS:
        raise ValueError("思考内容过长（最多 " + str(MAX_TEXT_CHARS) + " 字符）")
    chunks = split_text(source)
    translator = _bing_translate if provider_name == "bing" else _google_translate
    pieces: list[str] = []
    for chunk, separator in chunks:
        if chunk.strip():
            pieces.append(translator(chunk, target_name))
        else:
            pieces.append(chunk)
        pieces.append(separator)
    return {
        "translation": "".join(pieces),
        "provider": provider_name,
        "target_language": target_name,
    }
