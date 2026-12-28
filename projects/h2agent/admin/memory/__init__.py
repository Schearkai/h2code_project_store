"""
# h2agent-learning 记忆后端：每用户私有长期记忆 / Per-user memory backend.

模块引用：h2agent/admin/memory。默认关闭；由用户工作区 .h2agent/features.json 的 memory 开关控制。
数据落在 .h2/users/<user>/h2agent/memory/；DSH 运行时注入由 .h2/plugins/h2agent-learning 完成。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from . import constants, documents, embedding, llm_client, longctx, service, store, transcript
from .service import (
    add_memory,
    cleanup_session,
    clear_all,
    clear_recalls,
    delete_document,
    delete_memory,
    export_bundle,
    extract_automation_lesson,
    extract_session,
    feature_enabled,
    forget_session,
    format_recall,
    get_document_detail,
    ingest_documents,
    list_documents,
    list_memories,
    on_session_end,
    prepare_recall,
    recall,
    recent_sessions,
    restore_bundle,
    root,
    session_summary,
    shutdown,
    status,
)

__all__ = [
    "add_memory",
    "clear_all",
    "clear_recalls",
    "cleanup_session",
    "constants",
    "delete_document",
    "delete_memory",
    "documents",
    "embedding",
    "export_bundle",
    "extract_automation_lesson",
    "extract_session",
    "feature_enabled",
    "forget_session",
    "format_recall",
    "get_document_detail",
    "ingest_documents",
    "list_documents",
    "list_memories",
    "llm_client",
    "longctx",
    "on_session_end",
    "prepare_recall",
    "recall",
    "recent_sessions",
    "restore_bundle",
    "root",
    "service",
    "session_summary",
    "shutdown",
    "status",
    "store",
    "transcript",
]
