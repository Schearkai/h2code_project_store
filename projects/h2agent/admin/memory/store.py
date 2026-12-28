"""
# h2agent-learning 记忆存储 / Memory store.

每用户独立数据库 .h2/users/<user>/h2agent/memory/memory.sqlite3；不跨用户读写。
向量以 float32 BLOB 存储，使用 numpy 计算余弦相似度；模型缺失时自动只用 FTS/关键词。

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from array import array
from pathlib import Path
from typing import Any

from .constants import (
    DEFAULT_TOP_K,
    EMBED_SIM_MERGE,
    FACT_KINDS,
    KIND_LABELS,
    KIND_WEIGHT,
    MAX_FACT_CHARS,
    MAX_FACTS,
    MAX_SUMMARIES,
    MAX_SUMMARY_CHARS,
    MAX_TOP_K,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  text TEXT NOT NULL,
  norm TEXT NOT NULL,
  source_session TEXT,
  source_type TEXT DEFAULT 'session',
  importance REAL DEFAULT 0.5,
  confidence REAL DEFAULT 0.7,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL,
  last_seen_at REAL NOT NULL,
  use_count INTEGER DEFAULT 0,
  archived INTEGER DEFAULT 0,
  embedding BLOB,
  meta TEXT
);
CREATE INDEX IF NOT EXISTS idx_memories_kind ON memories(kind, archived);
CREATE INDEX IF NOT EXISTS idx_memories_session ON memories(source_session);
CREATE TABLE IF NOT EXISTS sessions (
  session_id TEXT PRIMARY KEY,
  summary TEXT NOT NULL,
  model TEXT,
  message_count INTEGER DEFAULT 0,
  tool_count INTEGER DEFAULT 0,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS recalls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at REAL NOT NULL,
  session_id TEXT,
  query TEXT,
  item_ids TEXT,
  injected_chars INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
  text, content='memories', content_rowid='id', tokenize='trigram'
);
CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
  INSERT INTO memories_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
  INSERT INTO memories_fts(memories_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE OF text ON memories BEGIN
  INSERT INTO memories_fts(memories_fts, rowid, text) VALUES ('delete', old.id, old.text);
  INSERT INTO memories_fts(rowid, text) VALUES (new.id, new.text);
END;
"""

_PUNCT = re.compile(r"[\s\u3000,.;:!?，。；：！？、（）()[\][\]{}<>《》\-—_/\\|]+")
_CJK = re.compile(r"[\u4e00-\u9fff]")

_SUBJECT_PREFIXES = ("该用户", "用户", "本人", "我")
_LINK_PREFIXES = (
    "的名字叫",
    "名字叫",
    "名叫",
    "昵称为",
    "昵称是",
    "称为",
    "自称",
    "叫做",
    "名为",
    "叫",
)
_PREDICATES = (
    "喜欢",
    "偏好",
    "习惯",
    "是",
    "做",
    "从事",
    "希望",
    "要求",
    "使用",
    "在",
    "来自",
    "有",
    "负责",
    "擅长",
    "经常",
    "平时",
)
_CJK_NAME = re.compile(r"^[\u4e00-\u9fff]{2,4}$")


def now() -> float:
    """# 当前时间戳。Current epoch seconds."""
    return time.time()


def norm_text(text: str) -> str:
    """# 规范化文本用于去重：去标点/主语/称呼前缀，便于别名同义去重。Normalize for dedupe."""
    base = _PUNCT.sub("", str(text or "").strip().lower())[:400]
    changed = True
    while changed and base:
        changed = False
        for prefix in _SUBJECT_PREFIXES + ("的",):
            if prefix and base.startswith(prefix):
                base = base[len(prefix) :]
                changed = True
        for link in _LINK_PREFIXES:
            if base.startswith(link) and len(base) > len(link):
                base = base[len(link) :]
                changed = True
    # 常见同义表达归一（仅用于去重比较）：只使用/只接受→只用；使用/采用→用；形式/方式/工具为泛化后缀。
    base = base.replace("只使用", "只用").replace("只采用", "只用").replace("只接受", "只用")
    base = base.replace("使用", "用").replace("采用", "用")
    for generic in ("形式", "方式", "工具"):
        base = base.replace(generic, "")
    # 去掉主语后若以 2-4 字人名/项目名开头再接谓语，也剥掉（如「小可喜欢…」「阿管做…」）。
    if base and not any(base.startswith(item) for item in _PREDICATES):
        for index in range(2, min(5, len(base))):
            prefix = base[:index]
            if not _CJK_NAME.match(prefix):
                continue
            rest = base[index:]
            if rest and any(rest.startswith(item) for item in _PREDICATES):
                base = rest
                break
    return base[:400]


def connect(path: Path) -> sqlite3.Connection:
    """# 打开每用户记忆库（WAL + busy_timeout）。Open per-user DB."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    return conn


def _pack(vec: list[float] | None) -> bytes | None:
    """# 打包向量 BLOB（float32 小端，纯标准库）。Pack embedding."""
    if not vec:
        return None
    try:
        return array("f", vec).tobytes()
    except Exception:  # noqa: BLE001 - optional vector
        return None


def _unpack(blob: bytes | None) -> Any:
    """# 解包向量（float32）；失败返回 None。Unpack embedding."""
    if not blob:
        return None
    try:
        out = array("f")
        out.frombytes(blob)
        return out
    except Exception:  # noqa: BLE001 - optional vector
        return None


def _cosine(a: Any, b: Any) -> float:
    """# 向量余弦相似度（标准库实现，避免额外依赖）。Cosine similarity."""
    if a is None or b is None:
        return 0.0
    try:
        if len(a) != len(b):
            return 0.0
        dot = math.fsum(float(x) * float(y) for x, y in zip(a, b, strict=False))
        na = math.sqrt(math.fsum(float(x) * float(x) for x in a))
        nb = math.sqrt(math.fsum(float(y) * float(y) for y in b))
        denom = na * nb
        if denom <= 1e-9:
            return 0.0
        return dot / denom
    except Exception:  # noqa: BLE001 - degrade to lexical
        return 0.0


def _clip(value: Any, default: float, low: float, high: float) -> float:
    """# 数值裁剪。Clamp float."""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, num))


def _clean_text(value: Any, limit: int) -> str:
    """# 清理文本空格与长度。Clean text."""
    text = " ".join(str(value or "").replace(chr(10), " ").split())
    return text[:limit].strip()


def meta_get(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    """# 读取 meta。Read meta value."""
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value"])
    except (TypeError, ValueError):
        return row["value"]


def meta_set(conn: sqlite3.Connection, key: str, value: Any) -> None:
    """# 写入 meta。Write meta value."""
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value, ensure_ascii=False)),
    )
    conn.commit()


def rows_to_public(row: sqlite3.Row, score: float = 0.0) -> dict[str, Any]:
    """# 行转公开结构（不暴露向量）。Row to public dict."""
    kind = str(row["kind"] or "fact")
    source_type = str(row["source_type"] or "session")
    return {
        "id": int(row["id"]),
        "kind": kind,
        "kind_label": "文档要点" if source_type == "document" else KIND_LABELS.get(kind, kind),
        "text": str(row["text"] or ""),
        "source": source_type,
        "source_session": str(row["source_session"] or ""),
        "importance": round(float(row["importance"] or 0.0), 3),
        "confidence": round(float(row["confidence"] or 0.0), 3),
        "use_count": int(row["use_count"] or 0),
        "created_at": float(row["created_at"] or 0.0),
        "updated_at": float(row["updated_at"] or 0.0),
        "score": round(float(score), 4),
    }


def insert_fact(
    conn: sqlite3.Connection,
    *,
    kind: str,
    text: str,
    source_session: str,
    source_type: str,
    importance: float,
    confidence: float,
    embedding: list[float] | None,
) -> int:
    """# 插入一条记忆。Insert one memory row."""
    stamp = now()
    cur = conn.execute(
        "INSERT INTO memories(kind, text, norm, source_session, source_type, importance, "
        "confidence, "
        "created_at, updated_at, last_seen_at, embedding) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            kind,
            text,
            norm_text(text),
            source_session,
            source_type,
            importance,
            confidence,
            stamp,
            stamp,
            stamp,
            _pack(embedding),
        ),
    )
    conn.commit()
    return int(cur.lastrowid or 0)


def find_duplicate(
    conn: sqlite3.Connection,
    *,
    kind: str,
    text: str,
    embedding: list[float] | None,
) -> sqlite3.Row | None:
    """# 查找同 kind 的重复事实（规范化相等或向量高相似）。Find duplicate fact."""
    norm = norm_text(text)
    rows = conn.execute(
        "SELECT * FROM memories WHERE kind = ? AND kind != 'session' AND archived = 0 "
        "ORDER BY updated_at DESC LIMIT 300",
        (kind,),
    ).fetchall()
    query_vec = embedding if embedding else None
    for row in rows:
        if norm and str(row["norm"] or "") == norm:
            return row
        if query_vec is not None and row["embedding"]:
            sim = _cosine(query_vec, _unpack(row["embedding"]))
            if sim >= EMBED_SIM_MERGE:
                return row
    return None


def merge_fact(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    *,
    text: str,
    source_session: str,
    importance: float,
    confidence: float,
    embedding: list[float] | None,
) -> None:
    """# 合并重复事实：更新文本/时间/权重，保留来源会话列表。Merge duplicate fact."""
    stamp = now()
    old_text = str(row["text"] or "")
    meta = {}
    try:
        meta = json.loads(str(row["meta"] or "{}"))
    except ValueError:
        meta = {}
    sources = list(meta.get("sources") or [])
    if source_session and source_session not in sources:
        sources.append(source_session)
    meta["sources"] = sources[-8:]
    new_text = text or old_text
    chosen = old_text
    old_norm = norm_text(old_text)
    new_norm = norm_text(new_text)
    if new_norm and new_norm == old_norm:
        chosen = new_text if len(new_text) < len(old_text) else old_text
    elif (
        importance >= float(row["importance"] or 0)
        and confidence >= float(row["confidence"] or 0)
    ):
        chosen = new_text
    conn.execute(
        "UPDATE memories SET text = ?, norm = ?, importance = MAX(importance, ?), "
        "confidence = MAX(confidence, ?), updated_at = ?, last_seen_at = ?, "
        "embedding = COALESCE(?, embedding), meta = ? WHERE id = ?",
        (
            chosen,
            norm_text(chosen),
            importance,
            confidence,
            stamp,
            stamp,
            _pack(embedding),
            json.dumps(meta, ensure_ascii=False),
            int(row["id"]),
        ),
    )
    conn.commit()


def _merge_rows(conn: sqlite3.Connection, keep: sqlite3.Row, drop: sqlite3.Row) -> None:
    """# 合并两条同 kind 相似事实：保留权重更高/更简洁者，合并来源并删除另一条。Merge rows."""
    stamp = now()
    keep_text = str(keep["text"] or "")
    drop_text = str(drop["text"] or "")
    keep_meta = {}
    drop_meta = {}
    try:
        keep_meta = json.loads(str(keep["meta"] or "{}"))
    except ValueError:
        keep_meta = {}
    try:
        drop_meta = json.loads(str(drop["meta"] or "{}"))
    except ValueError:
        drop_meta = {}
    sources = list(keep_meta.get("sources") or [])
    for item in list(drop_meta.get("sources") or []) + [str(drop["source_session"] or "")]:
        if item and item not in sources:
            sources.append(item)
    keep_meta["sources"] = sources[-8:]
    keep_norm = norm_text(keep_text)
    drop_norm = norm_text(drop_text)
    chosen = keep_text
    if keep_norm and keep_norm == drop_norm and len(drop_text) < len(keep_text):
        chosen = drop_text
    conn.execute(
        "UPDATE memories SET text = ?, norm = ?, importance = MAX(importance, ?), "
        "confidence = MAX(confidence, ?), updated_at = MAX(updated_at, ?), "
        "last_seen_at = MAX(last_seen_at, ?), meta = ?, source_session = CASE "
        "WHEN source_session IS NULL OR source_session = '' THEN ? ELSE source_session END "
        "WHERE id = ?",
        (
            chosen,
            norm_text(chosen),
            float(drop["importance"] or 0),
            float(drop["confidence"] or 0),
            float(drop["updated_at"] or stamp),
            float(drop["last_seen_at"] or stamp),
            json.dumps(keep_meta, ensure_ascii=False),
            str(drop["source_session"] or ""),
            int(keep["id"]),
        ),
    )
    conn.execute("DELETE FROM memories WHERE id = ?", (int(drop["id"]),))
    conn.commit()


def consolidate_facts(conn: sqlite3.Connection) -> int:
    """# 同 kind 语义去重：规范化相等或向量相似达到阈值则合并（消除同义/别名重复）。Consolidate."""
    rows = conn.execute(
        "SELECT * FROM memories WHERE archived = 0 AND kind != 'session' "
        "ORDER BY importance DESC, confidence DESC, updated_at DESC LIMIT 500"
    ).fetchall()
    groups: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        groups.setdefault(str(row["kind"] or "fact"), []).append(row)
    merged = 0
    for kind_rows in groups.values():
        kept: list[sqlite3.Row] = []
        for row in kind_rows:
            norm = norm_text(str(row["text"] or ""))
            vec = _unpack(row["embedding"])
            match: sqlite3.Row | None = None
            for candidate in kept:
                if norm and norm == norm_text(str(candidate["text"] or "")):
                    match = candidate
                    break
                if vec is not None and candidate["embedding"] is not None:
                    if _cosine(vec, _unpack(candidate["embedding"])) >= EMBED_SIM_MERGE:
                        match = candidate
                        break
            if match is not None:
                _merge_rows(conn, match, row)
                merged += 1
            else:
                kept.append(row)
    return merged


def store_extraction(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    payload: dict[str, Any],
    summary_vec: list[float] | None,
    fact_vecs: list[list[float] | None],
    model: str,
    message_count: int,
    tool_count: int,
    store_summary: bool = True,
) -> dict[str, Any]:
    """# 保存一次抽取：替换会话摘要、合并事实、限制总量。Store extraction result.

    store_summary=False 只写事实（自动化避坑经验），不写会话摘要/会话行，也不覆盖已有摘要。
    """
    stamp = now()
    summary = _clean_text(payload.get("summary"), MAX_SUMMARY_CHARS) if store_summary else ""
    facts_raw = payload.get("facts") if isinstance(payload.get("facts"), list) else []
    facts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in facts_raw[:10]:
        if not isinstance(item, dict):
            continue
        text = _clean_text(item.get("text"), MAX_FACT_CHARS)
        if len(text) < 4:
            continue
        kind = str(item.get("kind") or "fact").strip().lower()
        if kind not in FACT_KINDS:
            kind = "fact"
        key = kind + ":" + norm_text(text)
        if key in seen:
            continue
        seen.add(key)
        facts.append(
            {
                "kind": kind,
                "text": text,
                "importance": _clip(item.get("importance"), 0.5, 0.0, 1.0),
                "confidence": _clip(item.get("confidence"), 0.7, 0.0, 1.0),
            }
        )
    # 旧摘要行由本次抽取替换；事实做去重合并。自动化经验提取不触碰会话摘要。
    if store_summary:
        conn.execute(
            "DELETE FROM memories WHERE kind = 'session' AND source_session = ?", (session_id,)
        )
    inserted = 0
    merged = 0
    if summary:
        insert_fact(
            conn,
            kind="session",
            text=summary,
            source_session=session_id,
            source_type="session",
            importance=0.55,
            confidence=0.7,
            embedding=summary_vec,
        )
        inserted += 1
    for index, item in enumerate(facts):
        vec = fact_vecs[index] if index < len(fact_vecs) else None
        dup = find_duplicate(conn, kind=item["kind"], text=item["text"], embedding=vec)
        if dup is not None:
            merge_fact(
                conn,
                dup,
                text=item["text"],
                source_session=session_id,
                importance=item["importance"],
                confidence=item["confidence"],
                embedding=vec,
            )
            merged += 1
        else:
            insert_fact(
                conn,
                kind=item["kind"],
                text=item["text"],
                source_session=session_id,
                source_type="session",
                importance=item["importance"],
                confidence=item["confidence"],
                embedding=vec,
            )
            inserted += 1
    if store_summary:
        conn.execute(
            "INSERT INTO sessions(session_id, summary, model, message_count, tool_count, "
            "created_at, updated_at) "
            "VALUES(?,?,?,?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET "
            "summary = excluded.summary, model = excluded.model, "
            "message_count = excluded.message_count, "
            "tool_count = excluded.tool_count, "
            "updated_at = excluded.updated_at",
            (session_id, summary, model, message_count, tool_count, stamp, stamp),
        )
    conn.commit()
    consolidated = consolidate_facts(conn)
    _enforce_limits(conn)
    return {
        "summary_saved": bool(summary),
        "facts_inserted": inserted,
        "facts_merged": merged,
        "facts_consolidated": consolidated,
    }


def purge_session(conn: sqlite3.Connection, session_id: str) -> dict[str, int]:
    """# 删除会话及其派生记忆；保留手写或其他来源的记忆。Delete session-derived data."""

    target = str(session_id or "")
    out = {
        "session_memories": 0,
        "facts_removed": 0,
        "facts_updated": 0,
        "sessions": 0,
        "recalls": 0,
    }
    if not target:
        return out
    out["session_memories"] = int(
        conn.execute(
            "DELETE FROM memories WHERE kind = 'session' AND source_session = ?",
            (target,),
        ).rowcount
        or 0
    )
    out["sessions"] = int(
        conn.execute("DELETE FROM sessions WHERE session_id = ?", (target,)).rowcount or 0
    )
    out["recalls"] = int(
        conn.execute("DELETE FROM recalls WHERE session_id = ?", (target,)).rowcount or 0
    )
    rows = conn.execute("SELECT * FROM memories WHERE kind != 'session'").fetchall()
    for row in rows:
        # 文档要点属于文档快照，独立于会话；删除会话不得清理或改写。
        # 固定来源为 doc:<id>。
        source_session = str(row["source_session"] or "")
        if str(row["source_type"] or "") == "document" or source_session.startswith("doc:"):
            continue
        try:
            meta = json.loads(str(row["meta"] or "{}"))
        except (TypeError, ValueError):
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
        primary = str(row["source_session"] or "")
        raw_sources = meta.get("sources") if isinstance(meta.get("sources"), list) else []
        sources: list[str] = []
        for item in [*raw_sources, primary]:
            text = str(item or "")
            if text and text not in sources:
                sources.append(text)
        if target not in sources:
            continue
        remaining = [item for item in sources if item != target and item != "manual"]
        manual = str(row["source_type"] or "session") == "manual" or primary == "manual"
        if manual:
            next_meta = dict(meta)
            next_meta["sources"] = remaining[-8:]
            conn.execute(
                "UPDATE memories SET meta = ? WHERE id = ?",
                (json.dumps(next_meta, ensure_ascii=False), int(row["id"])),
            )
            out["facts_updated"] += 1
            continue
        if not remaining:
            conn.execute("DELETE FROM memories WHERE id = ?", (int(row["id"]),))
            out["facts_removed"] += 1
            continue
        next_meta = dict(meta)
        next_meta["sources"] = remaining[-8:]
        next_primary = primary if primary and primary != target else remaining[-1]
        conn.execute(
            "UPDATE memories SET source_session = ?, meta = ? WHERE id = ?",
            (
                next_primary,
                json.dumps(next_meta, ensure_ascii=False),
                int(row["id"]),
            ),
        )
        out["facts_updated"] += 1
    conn.execute("DELETE FROM meta WHERE key = ?", ("session_hash:" + target,))
    last = meta_get(conn, "last_extract", None)
    if isinstance(last, dict) and str(last.get("session_id") or "") == target:
        conn.execute("DELETE FROM meta WHERE key = ?", ("last_extract",))
    conn.commit()
    return out


def _enforce_limits(conn: sqlite3.Connection) -> None:
    """# 超出上限时归档最旧/最低价值记忆与摘要。Enforce memory caps."""
    facts = conn.execute(
        "SELECT id FROM memories WHERE kind != 'session' AND archived = 0 "
        "ORDER BY (importance * 0.5 + confidence * 0.3) ASC, last_seen_at ASC LIMIT -1 OFFSET ?",
        (MAX_FACTS,),
    ).fetchall()
    if facts:
        ids = [int(row["id"]) for row in facts]
        marks = ",".join("?" for _ in ids)
        conn.execute(f"UPDATE memories SET archived = 1 WHERE id IN ({marks})", ids)
    summaries = conn.execute(
        "SELECT id FROM memories WHERE kind = 'session' AND archived = 0 "
        "ORDER BY created_at ASC LIMIT -1 OFFSET ?",
        (MAX_SUMMARIES,),
    ).fetchall()
    if summaries:
        ids = [int(row["id"]) for row in summaries]
        marks = ",".join("?" for _ in ids)
        conn.execute(f"UPDATE memories SET archived = 1 WHERE id IN ({marks})", ids)
    conn.commit()


def _tokens(query: str) -> list[str]:
    """# 查询关键词（CJK 二元组 + 英文词，纯标准库）。Extract query tokens."""
    text = str(query or "").strip()[:300]
    if not text:
        return []
    words: list[str] = []
    cjk = "".join(_CJK.findall(text))
    for index in range(0, max(0, len(cjk) - 1)):
        pair = cjk[index : index + 2]
        if pair not in words:
            words.append(pair)
    if len(cjk) == 1 and cjk not in words:
        words.append(cjk)
    for word in re.findall(r"[A-Za-z0-9_.#/+\-]{2,}", text.lower()):
        if word not in words:
            words.append(word)
    return words[:24]


def _lexical(text: str, tokens: list[str]) -> float:
    """# 关键词覆盖率。Lexical token coverage."""
    if not tokens:
        return 0.0
    lowered = str(text or "").lower()
    hit = sum(1 for token in tokens if token and token in lowered)
    return hit / float(len(tokens))


def _fts_hits(conn: sqlite3.Connection, query: str) -> dict[int, float]:
    """# FTS5 trigram 命中与 bm25 分数（归一化）。FTS hits with normalized bm25."""
    raw = str(query or "").strip()[:120]
    if len(raw) < 2:
        return {}
    quoted = '"' + raw.replace('"', '""') + '"'
    try:
        rows = conn.execute(
            "SELECT rowid, bm25(memories_fts) AS rank FROM memories_fts "
            "WHERE memories_fts MATCH ? ORDER BY rank LIMIT 60",
            (quoted,),
        ).fetchall()
    except sqlite3.Error:
        return {}
    if not rows:
        return {}
    ranks = [float(row["rank"]) for row in rows]
    low = min(ranks)
    high = max(ranks)
    span = (high - low) or 1.0
    return {int(row["rowid"]): 1.0 - (float(row["rank"]) - low) / span for row in rows}


def search(
    conn: sqlite3.Connection,
    query: str,
    qvec: list[float] | None,
    *,
    top_k: int = DEFAULT_TOP_K,
) -> list[dict[str, Any]]:
    """# 混合召回：FTS + 向量 + 关键词 + 时间/重要度。Hybrid memory recall."""
    limit = max(1, min(MAX_TOP_K, int(top_k or DEFAULT_TOP_K)))
    tokens = _tokens(query)
    fts = _fts_hits(conn, query)
    rows = conn.execute(
        "SELECT * FROM memories WHERE archived = 0 ORDER BY updated_at DESC LIMIT 800"
    ).fetchall()
    if not rows:
        return []
    stamp = now()
    qnp = qvec if qvec else None
    scored: list[tuple[float, dict[str, Any], bool]] = []
    for row in rows:
        text = str(row["text"] or "")
        lex = _lexical(text, tokens)
        vec_sim = max(0.0, _cosine(qnp, _unpack(row["embedding"]))) if qnp is not None else 0.0
        fts_score = fts.get(int(row["id"]), 0.0)
        lexical = max(lex, fts_score)
        if qnp is not None and vec_sim > 0.35:
            relevant = True
        else:
            relevant = lexical > 0.0
        if not relevant:
            continue
        age_days = max(0.0, (stamp - float(row["updated_at"] or stamp)) / 86400.0)
        recency = 1.0 / (1.0 + age_days / 30.0)
        importance = float(row["importance"] or 0.5)
        kind = str(row["kind"] or "fact")
        if qnp is not None:
            score = 0.48 * vec_sim + 0.32 * lexical + 0.12 * recency + 0.08 * importance
        else:
            score = 0.68 * lexical + 0.20 * recency + 0.12 * importance
        score *= KIND_WEIGHT.get(kind, 1.0)
        used_vec = qnp is not None and vec_sim > 0.35
        scored.append((score, rows_to_public(row, score), used_vec))
    scored.sort(key=lambda item: item[0], reverse=True)
    out: list[dict[str, Any]] = []
    for _, item, used_vec in scored[:limit]:
        item["match"] = "hybrid" if used_vec else "keyword"
        out.append(item)
    return out


def record_recall(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    query: str,
    items: list[dict[str, Any]],
    injected_chars: int,
) -> None:
    """# 记录一次召回（审计/调试）。Record recall event."""
    conn.execute(
        "INSERT INTO recalls(at, session_id, query, item_ids, injected_chars) VALUES(?,?,?,?,?)",
        (
            now(),
            session_id,
            str(query or "")[:300],
            json.dumps([item.get("id") for item in items]),
            int(injected_chars),
        ),
    )
    for item in items:
        try:
            conn.execute(
                "UPDATE memories SET use_count = use_count + 1, last_seen_at = ? WHERE id = ?",
                (now(), int(item.get("id") or 0)),
            )
        except sqlite3.Error:
            continue
    conn.commit()


def list_memories(
    conn: sqlite3.Connection,
    *,
    kind: str = "",
    include_archived: bool = False,
    limit: int = 300,
) -> list[dict[str, Any]]:
    """# 列出记忆（按更新时间倒序）。List memory rows."""
    sql = "SELECT * FROM memories WHERE 1 = 1"
    params: list[Any] = []
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    if not include_archived:
        sql += " AND archived = 0"
    sql += " ORDER BY (kind = 'session') ASC, updated_at DESC LIMIT ?"
    params.append(max(1, min(1000, int(limit))))
    return [rows_to_public(row) for row in conn.execute(sql, params).fetchall()]


def counts(conn: sqlite3.Connection) -> dict[str, Any]:
    """# 记忆计数。Memory counts."""
    out: dict[str, int] = {}
    for row in conn.execute(
        "SELECT kind, COUNT(*) AS n FROM memories WHERE archived = 0 GROUP BY kind"
    ).fetchall():
        out[str(row["kind"])] = int(row["n"])
    out["total"] = sum(out.values())
    row = conn.execute("SELECT COUNT(*) AS n FROM sessions").fetchone()
    out["sessions"] = int(row["n"]) if row else 0
    row = conn.execute("SELECT COUNT(*) AS n FROM recalls").fetchone()
    out["recalls"] = int(row["n"]) if row else 0
    return out


def latest_summary(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """# 最近一次会话摘要。Latest session summary."""
    row = conn.execute(
        "SELECT * FROM sessions ORDER BY updated_at DESC LIMIT 1"
    ).fetchone()
    if not row:
        return None
    return {
        "session_id": row["session_id"],
        "summary": row["summary"],
        "model": row["model"],
        "message_count": int(row["message_count"] or 0),
        "tool_count": int(row["tool_count"] or 0),
        "updated_at": float(row["updated_at"] or 0.0),
    }


def index_payload(conn: sqlite3.Connection, limit: int = 200) -> list[dict[str, Any]]:
    """# 给 DSH 插件 memory_search 工具的轻量索引。Compact index for plugin tool."""
    rows = conn.execute(
        "SELECT id, kind, text, importance, updated_at FROM memories "
        "WHERE archived = 0 AND kind != 'session' "
        "ORDER BY importance DESC, updated_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [
        {
            "id": int(row["id"]),
            "kind": str(row["kind"]),
            "text": str(row["text"]),
            "importance": float(row["importance"] or 0.0),
            "updated_at": float(row["updated_at"] or 0.0),
        }
        for row in rows
    ]
