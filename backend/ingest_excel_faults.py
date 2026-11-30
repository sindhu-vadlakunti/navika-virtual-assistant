"""
Excel Fault Ingestion Pipeline
===============================
Reads Consolidated_Faults.xlsx and does TWO things:

  1. FIXED FAULTS → fault_data.json
     Every row with a Remedy becomes a fixed fault entry.
     The fault router will match these with keyword rules and
     return the exact remedy steps + animation trigger instantly.

  2. GENERAL KNOWLEDGE → ChromaDB vector DB
     Every row's Subsystem description, safety warnings, and
     tools required get embedded and stored as searchable chunks.
     This feeds the RAG pipeline for general Q&A.

RUN:
    python ingest_excel_faults.py

AFTER RUNNING:
    - Restart rag_server.py to reload fault_data.json
"""

import json
import re
import os
import logging
from storage_resolver import path as storage_path
from pathlib import Path

import pandas as pd

from text_cleanup import clean_text, repair_structure
from runtime_config import EMBEDDING_MODEL

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
log = logging.getLogger("ingest_excel")

# ==================== CONFIG ====================
_PROJECT_ROOT   = Path(__file__).resolve().parent.parent
EXCEL_PATH = storage_path('fault_excel')
FAULT_DATA_PATH = storage_path('faults')
# Same default/override convention as retrieval.py -- must stay in sync,
# since this script builds the DB that retrieval.py reads.
CHROMA_DB_PATH  = os.environ.get(
    "RADAR_VECTOR_DB_PATH",
    str(storage_path("vector_db")),
)
COLLECTION_NAME = "radar_kb"
# ==================================================


# ─────────────────────────────────────────────────
# PART 1 — Generate trigger keywords from fault name
# ─────────────────────────────────────────────────

_STOP_WORDS = {
    "the", "and", "or", "of", "in", "a", "an", "to", "for",
    "is", "are", "was", "not", "no", "on", "at", "by", "with",
    "from", "its", "it", "this", "that", "be", "as", "do",
    "check", "inspection", "procedure", "replacement", "cleaning",
    "failure", "fault",
}

def _slugify(text):
    """Convert fault name to a safe fault_id string."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = text.strip("_")
    return text[:60]


def _make_trigger_keywords(subsystem, fault_name, criticality):
    """
    Generate deterministic keyword rules for a fault.

    SAFETY RULE: Every keyword entry must contain at least 2 distinct terms
    (joined with '+'), except for the full fault name phrase. This prevents
    single-word subsystem abbreviations like 'scg' or 'ups' from matching
    unrelated general queries like 'what is SCG' or 'where is the UPS'.

    Rules:
      1. Full fault name (normalised) as a single phrase → catches exact phrasings
      2. Subsystem + FIRST meaningful tech word from fault name (2-term rule)
      3. FIRST + SECOND meaningful words combined (2-term rule)
      4. If BITE critical: subsystem + 'bite' + first tech term (3-term rule)
      5. Subsystem + action verb if present (replace/inspect/clean etc.)
      6. Subsystem + extracted acronyms (ECMR, NFS, LOSU, etc.)
    """
    norm_name = fault_name.lower()
    norm_name = re.sub(r"[^a-z0-9\s/]", " ", norm_name)
    norm_name = re.sub(r"\s+", " ", norm_name).strip()

    sub_lower = subsystem.lower()
    keywords = set()

    # Rule 1: full fault name as exact phrase (safe — very specific)
    keywords.add(norm_name)

    # Key content words: skip stop words, keep technical terms (len > 2)
    words = [w for w in norm_name.split() if w not in _STOP_WORDS and len(w) > 2]

    # Rule 2: subsystem + FIRST tech word (2-term rule — requires both present)
    if words:
        keywords.add(f"{sub_lower}+{words[0]}")

    # Rule 3: first TWO tech words joined (2-term rule — no subsystem needed,
    # but both words must appear — very specific to this fault)
    if len(words) >= 2:
        keywords.add(f"{words[0]}+{words[1]}")

    # Rule 4: BITE critical — subsystem + "bite" (2-term, specific enough)
    if criticality and "critical" in str(criticality).lower():
        keywords.add(f"{sub_lower}+bite")
        # Also: subsystem + first tech word + bite (3-term, safest)
        if words:
            keywords.add(f"{sub_lower}+{words[0]}+bite")

    # Rule 5: subsystem + action verb (2-term rule)
    for prefix in ["replace", "inspect", "clean", "check", "repair"]:
        if prefix in norm_name:
            keywords.add(f"{sub_lower}+{prefix}")

    # Rule 6: subsystem + acronyms extracted from the original fault name
    # e.g. "GCBU Data Line Transceiver Failure" → "GCBU", "BITE"
    # Require subsystem + acronym (2-term rule)
    acronyms = re.findall(r'\b([A-Z][A-Z0-9_]{2,})\b', fault_name)
    for acr in acronyms:
        a = acr.lower().replace("_", " ")
        # Only add subsystem+acronym (2-term), NOT bare acronym alone
        # (bare single-word acronym would match any mention of that acronym)
        keywords.add(f"{sub_lower}+{a}")
        # For very specific acronyms (len >= 4), also allow bare match
        if len(acr) >= 5:
            keywords.add(a)

    return sorted(keywords)


def _make_fixed_answer(row):
    """Build the fixed answer text from Remedy + Safety Warnings + Tools."""
    parts = []

    fault_name = str(row.get("Fault Name", "")).strip()
    subsystem_full = str(row.get("Subsystem Full Name", "")).strip()
    remedy = str(row.get("Remedy", "")).strip()
    warnings = str(row.get("Safety Warnings", "")).strip()
    tools = str(row.get("Tools Required", "")).strip()

    parts.append(f"{fault_name} [{subsystem_full}]:")

    if remedy and remedy.lower() not in ("nan", ""):
        parts.append(remedy)

    if warnings and warnings.lower() not in ("nan", ""):
        parts.append(f"SAFETY WARNINGS: {warnings}")

    if tools and tools.lower() not in ("nan", ""):
        parts.append(f"TOOLS REQUIRED: {tools}")

    # Imported remedies should use the same technician-facing instructional
    # style as the fixed-fault catalogue.
    from instructional_wording import make_instructional

    return make_instructional("\n".join(parts), "en")


# ─────────────────────────────────────────────────
# PART 2 — Build RAG chunk text for non-procedure info
# ─────────────────────────────────────────────────

def _make_rag_chunk(row):
    """
    Build a rich text chunk for ChromaDB from a row's context fields.
    This captures subsystem description, fault context, safety warnings,
    and tools — so the RAG can answer 'what is X' / 'where is X' questions.
    """
    parts = []
    subsystem    = str(row.get("Subsystem", "")).strip()
    sub_full     = str(row.get("Subsystem Full Name", "")).strip()
    description  = str(row.get("Description", "")).strip()
    fault_name   = str(row.get("Fault Name", "")).strip()
    criticality  = str(row.get("Criticality", "")).strip()
    warnings     = str(row.get("Safety Warnings", "")).strip()
    tools        = str(row.get("Tools Required", "")).strip()

    if sub_full and sub_full.lower() != "nan":
        parts.append(f"Subsystem: {subsystem} — {sub_full}")
    if description and description.lower() != "nan":
        parts.append(f"Description: {description}")
    if fault_name:
        parts.append(f"Fault/Procedure: {fault_name}")
    if criticality and criticality.lower() not in ("nan", ""):
        parts.append(f"Criticality: {criticality}")
    if warnings and warnings.lower() not in ("nan", ""):
        parts.append(f"Safety Warnings: {warnings}")
    if tools and tools.lower() not in ("nan", ""):
        parts.append(f"Tools Required: {tools}")

    return "\n".join(parts)


# ─────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────

def main():
    log.info(f"Reading Excel: {EXCEL_PATH}")
    df = pd.read_excel(EXCEL_PATH, sheet_name="FAULTS")
    log.info(f"Loaded {len(df)} rows.")

    # ── PART 1: Build fault_data.json ──────────────────────────────────

    # Load existing faults (keep manually-added ones)
    existing_faults = []
    if FAULT_DATA_PATH.exists():
        with open(FAULT_DATA_PATH, "r", encoding="utf-8") as f:
            existing_faults = json.load(f)
        log.info(f"Loaded {len(existing_faults)} existing faults from fault_data.json.")

    # Index existing by fault_id to avoid duplicates
    existing_ids = {f["fault_id"] for f in existing_faults}

    new_fault_entries = []
    skipped_no_remedy = []

    subsystem_counters = {}  # sub → count for generating unique IDs

    for _, row in df.iterrows():
        subsystem   = str(row.get("Subsystem", "UNK")).strip()
        fault_name  = str(row.get("Fault Name", "")).strip()
        remedy      = str(row.get("Remedy", "")).strip()
        criticality = str(row.get("Criticality", "")).strip()

        has_remedy = remedy and remedy.lower() not in ("nan", "")

        if not has_remedy:
            skipped_no_remedy.append(fault_name)
            log.warning(f"  SKIP (no remedy): {fault_name}")
            continue

        # Generate a unique fault_id: sub_001, sub_002, ...
        sub_lower = subsystem.lower()
        subsystem_counters[sub_lower] = subsystem_counters.get(sub_lower, 0) + 1
        fault_id = f"{sub_lower}_{subsystem_counters[sub_lower]:03d}"

        # Avoid collisions with existing manual faults
        while fault_id in existing_ids:
            subsystem_counters[sub_lower] += 1
            fault_id = f"{sub_lower}_{subsystem_counters[sub_lower]:03d}"

        trigger_keywords = _make_trigger_keywords(subsystem, fault_name, criticality)
        fixed_answer     = clean_text(_make_fixed_answer(row))

        entry = {
            "fault_id":         fault_id,
            "fault_name":       fault_name,
            "subsystem":        subsystem,
            "subsystem_full":   str(row.get("Subsystem Full Name", "")).strip(),
            "criticality":      criticality if criticality.lower() != "nan" else "",
            "related_alarm":    fault_name,
            "trigger_keywords": trigger_keywords,
            "example_phrasings": [
                fault_name,
                f"how to fix {fault_name}",
                f"procedure for {fault_name}",
                f"steps for {fault_name}",
            ],
            "fixed_answer":       fixed_answer,
            "animation_trigger":  "",   # assigned below as fault_1, fault_2, ...
        }

        new_fault_entries.append(entry)
        existing_ids.add(fault_id)

    # Merge: keep existing faults first, then add new ones
    all_faults = repair_structure(existing_faults + new_fault_entries)
    for index, fault in enumerate(all_faults, start=1):
        fault["animation_trigger"] = f"fault_{index}"

    with open(FAULT_DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(all_faults, f, indent=2, ensure_ascii=False)

    log.info(f"")
    log.info(f"━━━ FAULT_DATA.JSON ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    log.info(f"  Previous faults (kept):  {len(existing_faults)}")
    log.info(f"  New faults added:        {len(new_fault_entries)}")
    log.info(f"  Skipped (no remedy):     {len(skipped_no_remedy)}")
    log.info(f"  TOTAL in fault_data.json:{len(all_faults)}")
    log.info(f"  Saved to: {FAULT_DATA_PATH}")

    # ── PART 2: Embed ALL rows into ChromaDB (context/description chunks) ──

    log.info(f"")
    log.info(f"━━━ CHROMADB INGESTION ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    log.info(f"Loading embedding model '{EMBEDDING_MODEL}'...")

    from sentence_transformers import SentenceTransformer
    import chromadb

    model = SentenceTransformer(EMBEDDING_MODEL)
    client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"}
    )

    log.info(f"ChromaDB collection has {collection.count()} chunks before ingestion.")

    added = 0
    skipped_dup = 0

    for _, row in df.iterrows():
        subsystem  = str(row.get("Subsystem", "UNK")).strip()
        fault_name = str(row.get("Fault Name", "")).strip()

        chunk_text = _make_rag_chunk(row)
        if not chunk_text.strip():
            continue

        # Unique ID for this chunk — based on subsystem + fault name
        chunk_id = f"excel_{_slugify(subsystem)}_{_slugify(fault_name)}"

        # Skip if already in DB
        existing = collection.get(ids=[chunk_id])
        if existing["ids"]:
            skipped_dup += 1
            continue

        embedding = model.encode(
            f"passage: {chunk_text}",
            normalize_embeddings=True,
            show_progress_bar=False
        ).tolist()

        collection.add(
            ids=[chunk_id],
            embeddings=[embedding],
            documents=[chunk_text],
            metadatas=[{
                "source_file":  "Consolidated_Faults.xlsx",
                "folder":       "excel_faults",
                "doc_type":     "fault_sheet",
                "unit_type":    "fault",
                "unit_number":  fault_name,
                "subsystem":    subsystem,
            }]
        )
        added += 1

        if added % 20 == 0:
            log.info(f"  Embedded {added} chunks so far...")

    log.info(f"  Chunks added to ChromaDB: {added}")
    log.info(f"  Chunks skipped (already existed): {skipped_dup}")
    log.info(f"  ChromaDB total now: {collection.count()} chunks.")

    # ── SUMMARY ─────────────────────────────────────────────────────────
    log.info(f"")
    log.info(f"━━━ DONE ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    log.info(f"  {len(new_fault_entries)} faults added to fault_data.json (fixed answers)")
    log.info(f"  {added} chunks embedded into ChromaDB (general knowledge)")
    log.info(f"")
    log.info(f"NEXT STEP:")
    log.info(f"  python rag_server.py              (restart server to load new faults)")

    if skipped_no_remedy:
        log.info(f"")
        log.info(f"  Rows with no remedy (sent to RAG only, not fixed faults):")
        for name in skipped_no_remedy:
            log.info(f"    - {name}")


if __name__ == "__main__":
    main()
