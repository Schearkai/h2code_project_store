"""
# h2agent-learning 技能学习：自动技能提炼与激活 / Skill learning backend.

模块引用：h2agent/admin/skills_learn。默认关闭；开启后统一学习页显示技能面板；
生效技能由 h2agent 同步到用户 skills 目录，DSH 运行时提示由 .h2/plugins/h2agent-learning 注入。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from . import constants, extract, service
from .service import (
    activate,
    archive,
    auto_high_risk_enabled,
    archive_root,
    auto_root,
    delete_skill,
    extract_session,
    feature_enabled,
    list_skills,
    on_session_end,
    prune,
    prune_due,
    recent_sessions,
    restore,
    set_auto_high_risk,
    shutdown,
    skills_dir,
    status,
    sync_user_skills,
    write_active_index,
)

__all__ = [
    "activate",
    "archive",
    "auto_high_risk_enabled",
    "archive_root",
    "auto_root",
    "constants",
    "delete_skill",
    "extract",
    "extract_session",
    "feature_enabled",
    "list_skills",
    "on_session_end",
    "prune",
    "prune_due",
    "recent_sessions",
    "restore",
    "service",
    "set_auto_high_risk",
    "shutdown",
    "skills_dir",
    "status",
    "sync_user_skills",
    "write_active_index",
]
