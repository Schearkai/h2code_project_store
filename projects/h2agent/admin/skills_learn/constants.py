"""
# h2agent-learning 技能学习常量 / Skill learning constants.

自动 skills 存放在 .h2/users/<user>/h2agent/auto-skills/<name>/（SKILL.md + meta.json + 可选脚本文件）；
生效时同步到 .h2/users/<user>/skills/<name>/（含附带脚本）供 DSH 技能目录加载。
默认关闭；30 天未用休眠（低权重可提前 14 天），休眠 90 天移入回收站。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

ROOT_DIR = "h2agent"
AUTO_SUBDIR = "auto-skills"
ARCHIVE_SUBDIR = "auto-skills-archive"
SKILL_FILE = "SKILL.md"
META_FILE = "meta.json"
ACTIVE_INDEX = "active-index.json"
STATE_FILE = ".prune_state.json"
POLICY_FILE = "policy.json"
MAX_ACTIVE = 30
MAX_SKILLS = 80
ARCHIVE_AFTER_DAYS = 30
TRASH_AFTER_DAYS = 90
EARLY_SLEEP_DAYS = 14
LOW_WEIGHT_THRESHOLD = 0.35
PRUNE_INTERVAL_SECONDS = 6 * 3600
MIN_TOOL_CALLS = 2
MIN_TRANSCRIPT_CHARS = 120
EXTRACT_MAX_TOKENS = 4000
PROMPT_VERSION = 3
MAX_SKILL_FILES = 6
MAX_SKILL_FILE_CHARS = 16000
MAX_SKILL_FILES_TOTAL_CHARS = 32000
SKILL_FILE_PREVIEW_CHARS = 16000
SKILL_SCRIPT_LANGS = {
    ".py": "python",
    ".js": "node",
    ".mjs": "node",
    ".cjs": "node",
}
SKILL_NAME_RE = r"^[a-z][a-z0-9-]{1,40}$"
RECENT_USES_LIMIT = 60
SEMANTIC_EMBED_CHARS = 2000
SIMILARITY_THRESHOLD = 0.78
MAX_SIMILAR_SKILLS = 3
AUTO_ENABLE_MIN_SESSIONS = 2
AUTO_ENABLE_MIN_CONFIDENCE = 0.7
MAX_EVIDENCE_SESSIONS = 20
HIGH_RISK_TOOLS = frozenset(
    {
        "bash",
        "shell",
        "terminal",
        "exec",
        "execute",
        "run_command",
        "run_terminal",
        "delete",
        "delete_file",
        "remove",
        "remove_file",
        "rm",
        "rmdir",
        "system",
        "system_config",
        "configure_system",
        "launchctl",
        "systemctl",
        "crontab",
        "publish",
        "deploy",
        "release",
        "git_push",
        "secret",
        "secrets",
        "credential",
        "credentials",
        "keychain",
    }
)
RISK_LABELS = {"low": "低风险", "high": "高风险"}
STATUS_LABELS = {
    "draft": "待启用",
    "active": "已启用",
    "quarantined": "隔离中（高风险）",
    "archived": "休眠中",
    "trashed": "已移入回收站",
}
