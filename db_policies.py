"""Policy FTS5 search, process version checkpoints, embeddings cache, and SOP approvals."""

import json
import sqlite3
import time
from typing import Any

from db_core import get_connection, hash_text

def save_version_checkpoint(
    procedure_name: str,
    state_dict: dict[str, Any],
    label: str = "Saved Checkpoint",
    pathway: str = "routine_visit",
    version_id: str | None = None,
) -> str:
    """Saves a process version checkpoint to SQLite."""
    conn = get_connection()
    v_id = version_id or f"v-{int(time.time() * 1000)}"
    now = time.time()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    steps_count = len(state_dict.get("steps", []))

    with conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO process_versions 
            (id, procedure_name, label, steps_count, pathway, state_json, created_at, created_str)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                v_id,
                procedure_name,
                label,
                steps_count,
                pathway,
                json.dumps(state_dict),
                now,
                now_str,
            ),
        )
    conn.close()
    return v_id


def list_version_checkpoints(limit: int = 30) -> list[dict[str, Any]]:
    """Returns stored version checkpoints in reverse chronological order."""
    conn = get_connection()
    cursor = conn.execute(
        """
        SELECT id, procedure_name, label, steps_count, pathway, state_json, created_at, created_str
        FROM process_versions
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (limit,),
    )
    rows = cursor.fetchall()
    conn.close()

    result = []
    for r in rows:
        try:
            st = json.loads(r["state_json"])
        except Exception:
            st = {}
        result.append(
            {
                "id": r["id"],
                "procedure_name": r["procedure_name"],
                "label": r["label"],
                "steps_count": r["steps_count"],
                "pathway": r["pathway"],
                "timestamp": r["created_str"],
                "created_at": r["created_at"],
                "state": st,
            }
        )
    return result


def delete_all_versions() -> int:
    """Clears all stored version checkpoints."""
    conn = get_connection()
    with conn:
        cur = conn.execute("DELETE FROM process_versions;")
        count = cur.rowcount
    conn.close()
    return count


# ---------------- POLICY STORAGE ----------------

def insert_policy_passage(
    source_doc: str,
    title: str,
    section: str,
    page_number: int | None,
    content_text: str,
    category: str = "Clinical Guidelines",
) -> int:
    """Inserts a clinical policy passage into SQLite and FTS."""
    conn = get_connection()
    with conn:
        cur = conn.execute(
            """
            INSERT INTO policies (source_doc, title, section, page_number, content_text, category, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (source_doc, title, section, page_number, content_text, category, time.time()),
        )
        policy_id = cur.lastrowid
    conn.close()
    return policy_id


def get_all_policies() -> list[dict[str, Any]]:
    """Fetches all stored clinical policies."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, source_doc, title, section, page_number, content_text, category FROM policies ORDER BY id ASC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def search_policies_fts(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Performs SQLite FTS5 full-text keyword search across policies."""
    conn = get_connection()
    # Sanitize query for FTS5 (remove special punctuation that breaks syntax)
    clean_q = " ".join([w for w in query.replace('"', " ").replace("'", " ").split() if len(w) > 1])
    if not clean_q:
        conn.close()
        return []

    try:
        rows = conn.execute(
            """
            SELECT p.id, p.source_doc, p.title, p.section, p.page_number, p.content_text, p.category,
                   bm25(fts_policies) as rank
            FROM fts_policies f
            JOIN policies p ON f.rowid = p.id
            WHERE fts_policies MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (clean_q, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        # Fallback to LIKE if FTS expression is tricky
        rows = conn.execute(
            """
            SELECT id, source_doc, title, section, page_number, content_text, category, 0 as rank
            FROM policies
            WHERE content_text LIKE ? OR title LIKE ?
            LIMIT ?
            """,
            (f"%{clean_q}%", f"%{clean_q}%", limit),
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ---------------- EMBEDDING CACHING ----------------

def get_cached_embedding(text_hash: str) -> list[float] | None:
    """Retrieves a cached embedding vector from SQLite by SHA-256 hash."""
    conn = get_connection()
    row = conn.execute(
        "SELECT vector_json FROM embeddings WHERE hash = ?",
        (text_hash,),
    ).fetchone()
    conn.close()
    if row and row["vector_json"]:
        try:
            return json.loads(row["vector_json"])
        except Exception:
            return None
    return None


def cache_embedding(
    text_hash: str,
    vector: list[float],
    item_type: str = "text",
    item_id: str | None = None,
    model: str = "gemini-embedding-001",
) -> None:
    """Stores an embedding vector in the SQLite database cache."""
    conn = get_connection()
    with conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO embeddings (hash, item_type, item_id, model, dim, vector_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                text_hash,
                item_type,
                item_id,
                model,
                len(vector),
                json.dumps(vector),
                time.time(),
            ),
        )
    conn.close()


def get_sop_approval(pathway_id: str = "routine_visit") -> dict[str, Any]:
    """Retrieves the governance approval status for a pathway SOP."""
    conn = get_connection()
    row = conn.execute(
        "SELECT pathway_id, procedure_name, status, reviewer_name, reviewer_role, notes, updated_at, updated_str FROM sop_approvals WHERE pathway_id = ?",
        (pathway_id,),
    ).fetchone()
    all_rows = conn.execute(
        "SELECT pathway_id, procedure_name, status, reviewer_name, reviewer_role, notes, updated_str FROM sop_approvals"
    ).fetchall()
    conn.close()
    current = (
        dict(row)
        if row
        else {
            "pathway_id": pathway_id,
            "procedure_name": pathway_id,
            "status": "draft",
            "reviewer_name": "Pending Review",
            "reviewer_role": "HC Nursing Supervisor / Quality Director",
            "notes": "",
            "updated_str": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
    )
    return {
        "current": current,
        "all_approvals": {r["pathway_id"]: dict(r) for r in all_rows},
    }


def set_sop_approval(
    pathway_id: str,
    procedure_name: str,
    status: str,
    reviewer_name: str = "",
    reviewer_role: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Updates the governance approval state (draft -> under_review -> approved) for a pathway SOP."""
    valid_status = status if status in ("draft", "under_review", "approved") else "draft"
    now = time.time()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    with conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO sop_approvals
            (pathway_id, procedure_name, status, reviewer_name, reviewer_role, notes, updated_at, updated_str)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (pathway_id, procedure_name, valid_status, reviewer_name, reviewer_role, notes, now, now_str),
        )
    conn.close()
    return get_sop_approval(pathway_id)

