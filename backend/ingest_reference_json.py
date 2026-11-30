"""
Reference JSON Ingestion (subsystem data.json / system_specifications.json)
============================================================================
The vector DB already contains chunks embedded from 10 of the 11 subsystem
data.json files (AAG, ADPG, CPR, DAVC, EC, EDR, EMCU, PAU, PCR, UPS) plus
safety_precautions.json, tools_reference.json, and spare_parts_catalog.json --
all under data/Processed_Dataset/. That earlier ingestion's own script isn't
part of this project (only its output, the vector DB, survives), so this
script reverse-engineers its chunking convention from the existing chunks
themselves and applies it to whatever source files are still missing --
confirmed by inspection to be exactly two: TCU/data.json and
system_specifications.json.

CHUNKING CONVENTION (matched from the existing 10-subsystem chunks):
  - A scalar field becomes one chunk: "key: value".
  - A list field becomes one chunk PER ITEM: "key #1:\n  ...", "key #2:\n ...".
    Dict items are YAML-ish dumped; plain items (e.g. a bare string in a
    list) are used as-is.
  - A dict field is flattened into ITS OWN children (recursively, using
    only the child's own key name, not prefixed by the parent key) if
    anything anywhere in its subtree is a list -- e.g. "maintenance_tasks"
    containing "half_yearly": [...] means "half_yearly #1:", "annual #1:"
    etc. appear as their own chunks, not nested under "maintenance_tasks:".
  - A dict field with no list anywhere beneath it (e.g. "dimensions":
    {width_mm, depth_mm, height_mm}) is dumped as ONE combined chunk:
    "key:\n  sub: value\n  ...".
This keeps chunks small and single-topic, consistent with the rest of the
knowledge base, and matches what's already there byte-for-byte in spirit
(verified against real AAG/data.json chunks pulled from the live DB).

Idempotent like ingest_excel_faults.py: skips any chunk ID that already
exists, safe to re-run.

RUN:
    python ingest_reference_json.py                 (writes to data/vector_db)
    python ingest_reference_json.py --db-path PATH   (writes elsewhere, e.g.
                                                       a copy, for testing)

AFTER RUNNING:
    - Restart rag_server.py to load the new chunks (it loads the full
      embedding set into memory once at startup; new chunks written to disk
      after that point aren't visible until the next restart).
"""

import argparse
import json
import logging
import os
from storage_resolver import path as storage_path
from pathlib import Path

from runtime_config import EMBEDDING_MODEL

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("ingest_reference_json")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = storage_path('dataset')
COLLECTION_NAME = "radar_kb"

SUBSYSTEM_CODES = ["AAG", "ADPG", "CPR", "DAVC", "EC", "EDR", "EMCU", "PAU", "PCR", "TCU", "UPS"]


def _dump_dict(d, indent=1):
    lines = []
    pad = "  " * indent
    for k, v in d.items():
        if isinstance(v, dict):
            lines.append(f"{pad}{k}:")
            lines.append(_dump_dict(v, indent + 1))
        else:
            lines.append(f"{pad}{k}: {v}")
    return "\n".join(lines)


def _has_list_descendant(value):
    if isinstance(value, list):
        return True
    if isinstance(value, dict):
        return any(_has_list_descendant(v) for v in value.values())
    return False


def _flatten_chunks(data):
    """Returns a list of chunk text strings from a dict, per the convention
    documented above."""
    chunks = []
    for key, value in data.items():
        if isinstance(value, list):
            for i, item in enumerate(value, 1):
                if isinstance(item, dict):
                    chunks.append(f"{key} #{i}:\n" + _dump_dict(item))
                else:
                    chunks.append(f"{key} #{i}: {item}")
        elif isinstance(value, dict):
            if _has_list_descendant(value):
                chunks.extend(_flatten_chunks(value))
            else:
                chunks.append(f"{key}:\n" + _dump_dict(value))
        else:
            chunks.append(f"{key}: {value}")
    return chunks


def _ingest_file(collection, model, json_path, id_prefix, metadata_base):
    if not json_path.exists():
        log.warning(f"  SKIP (not found): {json_path}")
        return 0, 0

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    chunks = _flatten_chunks(data)
    added = 0
    for i, chunk_text in enumerate(chunks):
        chunk_id = f"{id_prefix}_{i}"
        existing = collection.get(ids=[chunk_id])
        if existing["ids"]:
            continue

        embedding = model.encode(
            f"passage: {chunk_text}", normalize_embeddings=True, show_progress_bar=False
        ).tolist()
        collection.add(
            ids=[chunk_id],
            embeddings=[embedding],
            documents=[chunk_text],
            metadatas=[metadata_base],
        )
        added += 1

    return added, len(chunks)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--db-path",
        default=os.environ.get("RADAR_VECTOR_DB_PATH", str(storage_path("vector_db"))),
        help="ChromaDB path to write into (defaults to the project's live vector DB).",
    )
    args = parser.parse_args()

    log.info(f"Loading embedding model '{EMBEDDING_MODEL}'...")
    from sentence_transformers import SentenceTransformer
    import chromadb

    model = SentenceTransformer(EMBEDDING_MODEL)
    client = chromadb.PersistentClient(path=args.db_path)
    collection = client.get_or_create_collection(name=COLLECTION_NAME, metadata={"hnsw:space": "cosine"})
    log.info(f"ChromaDB at {args.db_path} has {collection.count()} chunks before ingestion.")

    total_added = 0

    # Only ingest a subsystem's data.json if it has ZERO existing coverage --
    # checked by content (subsystem + doc_type), not by this script's own
    # chunk IDs. This matters because this script's chunking order doesn't
    # exactly reproduce the undocumented original ingestion's order for the
    # 9 subsystems already covered (confirmed by a test run: relying on
    # index-based ID collision let partial, likely-duplicate chunks slip in
    # for subsystems that didn't need touching at all). Skipping wholesale
    # on any existing coverage keeps this script strictly additive for
    # genuinely missing files, never a second, differently-shaped copy of
    # something already there.
    for code in SUBSYSTEM_CODES:
        existing = collection.get(
            where={"$and": [{"subsystem": {"$eq": code}}, {"doc_type": {"$eq": "subsystem_data"}}]},
            limit=1,
        )
        if existing["ids"]:
            log.info(f"  {code}/data.json: already covered ({code} has existing subsystem_data chunks) -- skipping.")
            continue

        json_path = DATASET_DIR / code / "data.json"
        added, total = _ingest_file(
            collection, model, json_path,
            id_prefix=f"json_subsystem_{code}",
            metadata_base={
                "source_file": f"{code}/data.json",
                "subsystem": code,
                "unit_type": "specification",
                "unit_number": code,
                "doc_type": "subsystem_data",
                "folder": "subsystems",
            },
        )
        log.info(f"  {code}/data.json: added {added} of {total} chunks (previously uncovered).")
        total_added += added

    # system_specifications.json -- same existing-coverage check.
    existing = collection.get(where={"doc_type": {"$eq": "system_specifications"}}, limit=1)
    if existing["ids"]:
        log.info("  system_specifications.json: already covered -- skipping.")
    else:
        added, total = _ingest_file(
            collection, model, DATASET_DIR / "system_specifications.json",
            id_prefix="json_sysspec",
            metadata_base={
                "source_file": "system_specifications.json",
                "subsystem": "",
                "unit_type": "specification",
                "unit_number": "SYSTEM",
                "doc_type": "system_specifications",
                "folder": "reference",
            },
        )
        log.info(f"  system_specifications.json: added {added} of {total} chunks.")
        total_added += added

    log.info("")
    log.info(f"Done. {total_added} new chunks added. ChromaDB total now: {collection.count()}.")
    if total_added:
        log.info("NEXT STEP: restart rag_server.py to load the new chunks.")


if __name__ == "__main__":
    main()
