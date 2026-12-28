"""
# 本地中文向量：bge-small-zh-v1.5 ONNX / Local Chinese embeddings.

模型随仓库提供；不可用（文件缺失/依赖缺失/加载失败）时自动降级为 FTS 召回，
不影响记忆读写。首次加载约 1 秒，之后进程内复用。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import hashlib
import threading
from typing import Any

from .constants import MODEL_DIM, MODEL_MAX_TOKENS, MODEL_NAME, model_dir

try:  # optional embedding dependencies (adapter exception documented in test_docs)
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    _DEP_ERROR = ""
except Exception as exc:  # noqa: BLE001 - embedding is optional; FTS fallback
    np = None  # type: ignore[assignment]
    ort = None  # type: ignore[assignment]
    Tokenizer = None  # type: ignore[assignment]
    _DEP_ERROR = type(exc).__name__ + ": " + str(exc)[:160]

_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {"key": "", "tokenizer": None, "session": None, "error": ""}


def _model_key(path) -> str:
    """# 模型指纹：manifest/模型文件大小+mtime。Model fingerprint."""
    manifest = path / "manifest.json"
    raw = ""
    if manifest.is_file():
        try:
            raw = manifest.read_text(encoding="utf-8")[:2000]
        except OSError:
            raw = ""
    onnx = path / "model.onnx"
    stamp = f"{onnx.stat().st_size}:{int(onnx.stat().st_mtime)}" if onnx.is_file() else "missing"
    return hashlib.sha256((raw + "|" + stamp).encode("utf-8")).hexdigest()[:16]


def status(ctx, home) -> dict[str, Any]:
    """# 返回本地 embedding 可用状态与模型位置。Embedding status."""
    path = model_dir(ctx, home)
    onnx = path / "model.onnx"
    tok = path / "tokenizer.json"
    ready = onnx.is_file() and tok.is_file()
    err = str(_CACHE.get("error") or _DEP_ERROR or "")
    if not ready:
        err = err or "模型文件缺失（.h2/plugins/h2agent-learning/models/" + MODEL_NAME + "）"
    return {
        "available": bool(ready and not err),
        "ready_files": ready,
        "model": MODEL_NAME,
        "dimension": MODEL_DIM,
        "path": str(path),
        "error": err,
        "loaded": _CACHE.get("session") is not None,
    }


def _load(ctx, home):
    """# 懒加载 tokenizer 与 onnxruntime 会话；失败记录错误并返回 None。Load model lazily."""
    path = model_dir(ctx, home)
    key = _model_key(path)
    with _LOCK:
        if _CACHE.get("key") == key and (_CACHE.get("session") is not None or _CACHE.get("error")):
            return _CACHE.get("session")
        _CACHE.update({"key": key, "tokenizer": None, "session": None, "error": ""})
        if _DEP_ERROR or np is None or ort is None or Tokenizer is None:
            _CACHE["error"] = _DEP_ERROR or "embedding dependencies unavailable"
            return None
        if not (path / "model.onnx").is_file() or not (path / "tokenizer.json").is_file():
            _CACHE["error"] = "模型文件缺失"
            return None
        try:
            tok = Tokenizer.from_file(str(path / "tokenizer.json"))
            pad_id = tok.token_to_id("[PAD]")
            tok.enable_padding(pad_id=0 if pad_id is None else pad_id, pad_token="[PAD]")
            tok.enable_truncation(max_length=MODEL_MAX_TOKENS)
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            opts.inter_op_num_threads = 1
            opts.log_severity_level = 3
            sess = ort.InferenceSession(
                str(path / "model.onnx"), sess_options=opts, providers=["CPUExecutionProvider"]
            )
            _CACHE.update({"tokenizer": tok, "session": sess, "error": ""})
        except Exception as exc:  # noqa: BLE001 - embedding is optional; FTS fallback
            _CACHE["error"] = type(exc).__name__ + ": " + str(exc)[:160]
            return None
        return _CACHE.get("session")


def embed_texts(ctx, home, texts: list[str]) -> list[list[float]] | None:
    """# 批量生成归一化向量；任何失败返回 None 由调用方降级。Embed normalized vectors."""
    if not texts:
        return []
    sess = _load(ctx, home)
    tok = _CACHE.get("tokenizer")
    if sess is None or tok is None or np is None:
        return None
    try:
        enc = tok.encode_batch([str(item or "")[:2000] for item in texts])
        ids = np.asarray([item.ids for item in enc], dtype=np.int64)
        mask = np.asarray([item.attention_mask for item in enc], dtype=np.int64)
        feeds = {"input_ids": ids, "attention_mask": mask}
        names = {item.name for item in sess.get_inputs()}
        if "token_type_ids" in names:
            feeds["token_type_ids"] = np.zeros_like(ids)
        out = sess.run(None, feeds)[0]
        vec = out[:, 0, :].astype(np.float32)
        norms = np.linalg.norm(vec, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        vec = vec / norms
        return [[float(x) for x in row] for row in vec]
    except Exception as exc:  # noqa: BLE001 - degrade to FTS
        with _LOCK:
            _CACHE["error"] = type(exc).__name__ + ": " + str(exc)[:160]
        return None


def embed_one(ctx, home, text: str) -> list[float] | None:
    """# 单条文本向量。Embed one text."""
    out = embed_texts(ctx, home, [text])
    return out[0] if out else None
