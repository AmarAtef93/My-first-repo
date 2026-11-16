"""Embedded AI and Vector RAG Engine for Alexandria Home Care.

Uses Google Gemini Embeddings (gemini-embedding-001) with 768 dimensions:
- Embeds clinical policies & flowchart steps
- Fast in-memory cosine vector ranking with SQLite persistent cache
- Offline fallback to SQLite FTS5 full-text keyword search
- Near-duplicate step detection for Lean ECRS 'Combine' optimization
- Policy retrieval-augmented generation (RAG) for the clinical AI assistant
"""

import asyncio
import math
import os
import re
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types as genai_types

import db

load_dotenv(override=True)

EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 768


def get_genai_client() -> genai.Client | None:
    """Returns an authenticated Gemini client for embeddings."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or api_key.startswith("AQ.") or "your_" in api_key.lower():
        # Fallback or check if valid key is set
        pass
    if not api_key:
        return None
    try:
        return genai.Client(api_key=api_key, vertexai=False)
    except Exception:
        return None


def cosine_similarity(v1: list[float], v2: list[float]) -> float:
    """Computes cosine similarity between two numeric vectors."""
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(v1, v2):
        dot += a * b
        norm_a += a * a
        norm_b += b * b
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def embed_text_sync(
    text: str,
    task_type: str = "RETRIEVAL_DOCUMENT",
    title: str | None = None,
) -> list[float] | None:
    """Embeds a single string using gemini-embedding-001 with SQLite caching."""
    clean = text.strip()
    if not clean:
        return None

    # Check database cache first
    t_hash = db.hash_text(clean)
    cached = db.get_cached_embedding(t_hash)
    if cached is not None and len(cached) == EMBEDDING_DIM:
        return cached

    client = get_genai_client()
    if not client:
        return None

    try:
        cfg = genai_types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=EMBEDDING_DIM,
            title=title if (task_type == "RETRIEVAL_DOCUMENT" and title) else None,
        )
        resp = client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=clean,
            config=cfg,
        )
        if hasattr(resp, "embeddings") and resp.embeddings:
            vec = resp.embeddings[0].values
            if vec and len(vec) == EMBEDDING_DIM:
                db.cache_embedding(
                    text_hash=t_hash,
                    vector=vec,
                    item_type="document" if task_type == "RETRIEVAL_DOCUMENT" else "query",
                    model=EMBEDDING_MODEL,
                )
                return vec
    except Exception as exc:
        print(f"[Embeddings] Notice: could not embed text via cloud ({exc})")
        return None
    return None


async def embed_text(
    text: str,
    task_type: str = "RETRIEVAL_DOCUMENT",
    title: str | None = None,
) -> list[float] | None:
    """Async wrapper around embed_text_sync."""
    return await asyncio.to_thread(embed_text_sync, text, task_type, title)


# ---------------- POLICY RAG RETRIEVAL ----------------

def search_policies(query: str, top_k: int = 4) -> list[dict[str, Any]]:
    """Retrieves the top-k most relevant clinical policies using semantic vector search or FTS5."""
    clean_q = query.strip()
    if not clean_q:
        return []

    # 1. Try semantic vector search
    q_vec = embed_text_sync(clean_q, task_type="RETRIEVAL_QUERY")
    all_policies = db.get_all_policies()

    if q_vec and all_policies:
        scored = []
        for pol in all_policies:
            pol_text = f"{pol.get('title', '')} {pol.get('section', '')}: {pol.get('content_text', '')}"
            p_vec = embed_text_sync(pol_text, task_type="RETRIEVAL_DOCUMENT", title=pol.get("title"))
            if p_vec:
                sim = cosine_similarity(q_vec, p_vec)
                scored.append({**pol, "similarity_score": round(sim, 4), "match_method": "semantic_vector"})
        if scored:
            scored.sort(key=lambda x: x["similarity_score"], reverse=True)
            return scored[:top_k]

    # 2. Fallback to SQLite FTS5 Full-Text Keyword Search
    fts_results = db.search_policies_fts(clean_q, limit=top_k)
    for r in fts_results:
        r["similarity_score"] = 1.0
        r["match_method"] = "keyword_fts5"
    return fts_results


# ---------------- SEMANTIC STEP SEARCH & DUPLICATE DETECTION ----------------

def search_steps(query: str, steps: list[dict[str, Any]], top_k: int = 5) -> list[dict[str, Any]]:
    """Finds steps semantically related to a search query (e.g., 'blood draw' matches 'venipuncture')."""
    if not query or not steps:
        return []

    q_vec = embed_text_sync(query.strip(), task_type="RETRIEVAL_QUERY")
    if not q_vec:
        # Keyword fallback
        q_low = query.lower()
        matched = [s for s in steps if q_low in (s.get("name") or "").lower() or q_low in (s.get("role") or "").lower()]
        return matched[:top_k]

    scored = []
    for s in steps:
        step_text = f"{s.get('name', '')} ({s.get('setting')}, {s.get('category')}, Role: {s.get('role', 'Nurse')})"
        s_vec = embed_text_sync(step_text, task_type="RETRIEVAL_DOCUMENT")
        if s_vec:
            sim = cosine_similarity(q_vec, s_vec)
            scored.append({**s, "semantic_similarity": round(sim, 4)})

    scored.sort(key=lambda x: x.get("semantic_similarity", 0.0), reverse=True)
    return scored[:top_k]


def find_near_duplicate_steps(steps: list[dict[str, Any]], threshold: float = 0.85) -> list[dict[str, Any]]:
    """Identifies highly similar or redundant steps across the chart for Lean ECRS 'Combine' proposals."""
    if len(steps) < 2:
        return []

    vectors = []
    for s in steps:
        txt = f"{s.get('name', '')} [{s.get('category')}]"
        vec = embed_text_sync(txt, task_type="RETRIEVAL_DOCUMENT")
        vectors.append(vec)

    duplicates = []
    for i in range(len(steps)):
        for j in range(i + 1, len(steps)):
            v1 = vectors[i]
            v2 = vectors[j]
            if v1 and v2:
                sim = cosine_similarity(v1, v2)
                if sim >= threshold:
                    duplicates.append({
                        "step_a": steps[i],
                        "step_b": steps[j],
                        "similarity": round(sim, 3),
                        "recommendation": "ECRS COMBINE: Consider merging these steps to eliminate redundant handoffs."
                    })
    return duplicates


# ---------------- POLICY INGESTION (SGH + JCI STANDARDS) ----------------

def ensure_clinical_policies_ingested() -> int:
    """Ingests SGH Emergency Equipment and JCI Home Care Guidelines into the database if not present."""
    existing = db.get_all_policies()
    if len(existing) >= 6:
        return len(existing)

    policies_to_add = [
        # SGH Crash Cart & Medication Emergency Kit Policy
        {
            "source_doc": "SGH - Cairo _ Polices list.pdf",
            "title": "Emergency Crash Cart & Resuscitation Medications Checklist",
            "section": "Emergency Resuscitation - Page 2",
            "page_number": 2,
            "category": "Medication Safety & Emergency",
            "content_text": (
                "Saudi German Hospital Emergency Kit Requirements: All home care field vehicles and resuscitation "
                "kits must stock verified quantities of emergency ampoules: Atropine Sulphate (1mg/1ml, qty 5), "
                "Amiodarone (Cardio Mep 150mg/3ml, qty 3), Calcium Gluconate (Calcionate 0.5g/10ml, qty 6), "
                "Lidocaine 2% Vial (20ml, qty 2), and Verapamil Isoptin ampoules. Daily verification of expiry dates "
                "and tamper-evident seals is mandatory before departure."
            ),
        },
        {
            "source_doc": "SGH - Cairo _ Polices list.pdf",
            "title": "Airway Management & Endotracheal Intubation Supplies",
            "section": "Airway Support - Page 3",
            "page_number": 3,
            "category": "Emergency Airway",
            "content_text": (
                "SGH Airway Support Equipment: Endotracheal tubes (ETT) sizes 3.0 to 8.5 (2 units each), stylets, "
                "bag-valve-mask (Ambu bag) with reservoir, and manual suction apparatus. Must be immediately available "
                "in ambulance and home emergency transfer kits for severe patient desaturation or respiratory arrest."
            ),
        },
        {
            "source_doc": "SGH - Cairo _ Polices list.pdf",
            "title": "Vascular Access & Infusion Consumables Specification",
            "section": "Vascular Access - Page 4",
            "page_number": 4,
            "category": "Invasive Nursing Procedures",
            "content_text": (
                "SGH Peripheral Vascular Access Protocol: Peripheral IV Cannulas stocked in sizes 16G, 18G, 20G, 22G, "
                "24G, 26G (minimum 3 units per gauge), sterile IV infusion sets, extension tubing, and syringes "
                "(3ml, 5ml, 10ml). Sterile technique, skin antisepsis with chlorhexidine/alcohol, and immediate sharps "
                "disposal into puncture-resistant safety boxes are required for every bedside insertion."
            ),
        },
        {
            "source_doc": "SGH - Cairo _ Polices list.pdf",
            "title": "Infection Control & Bedside Suction Equipment",
            "section": "Infection Prevention - Page 5",
            "page_number": 5,
            "category": "Infection Prevention",
            "content_text": (
                "SGH Infection Control: Sterile latex gloves box, suction catheters sizes 8 to 16 (2 units each), "
                "Soluset pediatric burette, defibrillator recording paper, and alcohol hand rub dispensers. Hand "
                "hygiene must be performed according to WHO 5 Moments before touching patient or clean supplies."
            ),
        },
        # JCI International Patient Safety Goals (IPSG) for Home Care
        {
            "source_doc": "JCI Home Care Standards (7th Ed.)",
            "title": "IPSG.1: Identify Patients Correctly",
            "section": "Patient Identification",
            "page_number": 1,
            "category": "Patient Safety",
            "content_text": (
                "JCI IPSG.1: Use at least two patient identifiers (Full Legal Name and Date of Birth / Medical Record "
                "Number) prior to administering medications, drawing blood specimens, initiating IV infusions, or "
                "performing any clinical procedure in the home. Never use the patient's room or bed number as an identifier."
            ),
        },
        {
            "source_doc": "JCI Home Care Standards (7th Ed.)",
            "title": "IPSG.2: Improve Effective Communication & SBAR Handoffs",
            "section": "Clinical Communication",
            "page_number": 2,
            "category": "Clinical Governance",
            "content_text": (
                "JCI IPSG.2: Verbal and telephone orders or critical laboratory test results must be written down and "
                "read back by the receiver. Clinical handoffs between field nurses, attending physicians, and hospital "
                "emergency departments must utilize the structured SBAR protocol (Situation, Background, Assessment, Recommendation)."
            ),
        },
        {
            "source_doc": "JCI Home Care Standards (7th Ed.)",
            "title": "IPSG.3: Improve the Safety of High-Alert Medications",
            "section": "Medication Management",
            "page_number": 3,
            "category": "Medication Safety",
            "content_text": (
                "JCI IPSG.3: High-alert medications (e.g. concentrated electrolytes, insulin, opioids, heparin) transported "
                "to patient residences require dual-nurse independent verification of prescription, dilution, and dosage. "
                "Maintain continuous cold-chain temperature monitoring (2°C-8°C) with documented departure and arrival logs."
            ),
        },
        {
            "source_doc": "JCI Home Care Standards (7th Ed.)",
            "title": "IPSG.5: Reduce the Risk of Health Care-Associated Infections",
            "section": "Infection Control",
            "page_number": 5,
            "category": "Infection Prevention",
            "content_text": (
                "JCI IPSG.5: Field staff must comply with evidence-based hand hygiene guidelines. Aseptic non-touch technique "
                "(ANTT) is mandatory for wound dressing changes, urinary catheterization, and central/peripheral line care. "
                "Contaminated sharps must never be recapped and must be discarded directly at the bedside."
            ),
        },
    ]

    count = 0
    for p in policies_to_add:
        pol_id = db.insert_policy_passage(
            source_doc=p["source_doc"],
            title=p["title"],
            section=p["section"],
            page_number=p.get("page_number"),
            content_text=p["content_text"],
            category=p.get("category", "Clinical"),
        )
        count += 1
        # Pre-embed into cache in background
        full_p_text = f"{p['title']} {p['section']}: {p['content_text']}"
        embed_text_sync(full_p_text, task_type="RETRIEVAL_DOCUMENT", title=p["title"])

    return count


# Auto-ingest clinical policies on module import
ensure_clinical_policies_ingested()
