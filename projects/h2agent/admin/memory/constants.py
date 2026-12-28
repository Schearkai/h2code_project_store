"""
# h2agent-learning 记忆常量 / Memory constants.

记忆按用户存放在 .h2/users/<user>/h2agent/memory/；向量模型随仓库发布在统一
学习插件 h2agent-learning 的 zip（models/bge-small-zh-v1.5），初始化解压到
.h2/plugins/h2agent-learning/models/ 后使用；旧插件路径仅作迁移兜底，不依赖外网下载。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = "h2agent"
MEMORY_SUBDIR = "memory"
RECALL_SUBDIR = "recall"
DB_NAME = "memory.sqlite3"
INDEX_NAME = "index.json"
LATEST_RECALL = "latest.json"
MODEL_NAME = "bge-small-zh-v1.5"
MODEL_DIM = 512
MODEL_MAX_TOKENS = 512
MODEL_ENV = "H2AGENT_EMBED_MODEL_DIR"

KINDS = ("preference", "profile", "project", "fact", "session")
FACT_KINDS = ("preference", "profile", "project", "fact")
KIND_LABELS = {
    "preference": "偏好",
    "profile": "用户画像",
    "project": "项目",
    "fact": "事实",
    "session": "会话摘要",
}
KIND_WEIGHT = {"preference": 1.15, "profile": 1.1, "project": 1.05, "fact": 1.0, "session": 0.95}

MAX_FACTS = 400
MAX_SUMMARIES = 200
DEFAULT_TOP_K = 10
MAX_TOP_K = 16
MAX_INJECT_CHARS = 3200
DOC_TOP_K = 8
DOC_INJECT_CHARS = 5200
TRANSCRIPT_MAX_CHARS = 12000
MAX_FACT_CHARS = 240
MAX_SUMMARY_CHARS = 600
RRF_K = 60
EMBED_SIM_MERGE = 0.90
RECALL_TTL_SECONDS = 1800
EXTRACT_MAX_TOKENS = 1400
RERANK_MAX_TOKENS = 160
RERANK_TIMEOUT_SECONDS = 5.0

# 记忆抽取提示词版本；升级时旧摘要不自动重写，仅影响新会话。
PROMPT_VERSION = 1


def model_dir(ctx, home) -> Path:
    """# 本地 BGE ONNX 模型目录（随 h2agent-learning 插件 zip 发布，可用环境变量覆盖）。Model dir."""
    override = os.environ.get(MODEL_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    candidates = []
    try:
        candidates.append(Path(home.plugins_dir(ctx)) / "h2agent-learning" / "models" / MODEL_NAME)
    except Exception:  # noqa: BLE001 - test/stand-in home
        pass
    try:
        candidates.append(Path(home.plugins_dir(ctx)) / "h2agent-memory" / "models" / MODEL_NAME)
    except Exception:  # noqa: BLE001 - test/stand-in home
        pass
    try:
        candidates.append(
            Path(home.h2(ctx)) / "plugins" / "h2agent-learning" / "models" / MODEL_NAME
        )
        candidates.append(Path(home.h2(ctx)) / "plugins" / "h2agent-memory" / "models" / MODEL_NAME)
    except Exception:  # noqa: BLE001 - test/stand-in home
        pass
    candidates.append(Path(home.project_dir(ctx)) / "models" / MODEL_NAME)  # 旧布局兼容
    for path in candidates:
        if (path / "model.onnx").is_file():
            return path
    return candidates[0]
