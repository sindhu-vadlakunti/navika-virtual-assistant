"""
Low-Value Chunk Cleanup (PPTX slide-title fragments)
=======================================================
Some PPTX-sourced chunks in the vector DB captured only a slide's title,
classification marking, and slide number -- e.g. "UNCLASSIFIED\\n16" (15
characters) or "RF PATH AND CONTROL PATH OF 3D ASR | UNCLASSIFIED | 4"
(49 characters) -- with none of the slide's actual body content. These
chunks carry essentially zero information, yet because they're short and
repeat common domain words ("3D ASR", subsystem names), cosine similarity
scores them deceptively high for many general questions, crowding out
chunks that actually contain the answer.

Confirmed concretely: asking "what is the frequency band of the 3D ASR"
returned "the context doesn't contain that" even though the answer is in
the knowledge base -- the real chunk ranked #66 by similarity, buried
behind ~20 of these title-only fragments that outscored it despite having
no relevant content at all.

CRITERION (deliberately conservative): remove a chunk only if it BOTH
contains the "UNCLASSIFIED" classification marker AND is under 100
characters. Chunks in the 100-150 character range were inspected by hand
and left alone -- some carry partial, real information (e.g. incomplete
list-intro sentences); only the ones with no ambiguity at all are removed.
Chunks with real content (procedures, specifications) are 300+ characters
and are never touched by this threshold.

RUN:
    python cleanup_low_value_chunks.py                 (writes to data/vector_db)
    python cleanup_low_value_chunks.py --db-path PATH   (writes elsewhere, e.g. a copy)
    python cleanup_low_value_chunks.py --dry-run        (report only, no deletion)

AFTER RUNNING:
    - Restart rag_server.py to load the cleaned-up chunk set.
"""

import argparse
import logging
import os
import re
from storage_resolver import path as storage_path
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("cleanup_low_value_chunks")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
COLLECTION_NAME = "radar_kb"

MARKER_RE = re.compile(r"\bUNCLASSIFIED\b", re.IGNORECASE)
LENGTH_THRESHOLD = 100


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--db-path",
        default=os.environ.get("RADAR_VECTOR_DB_PATH", str(storage_path("vector_db"))),
    )
    parser.add_argument("--dry-run", action="store_true", help="Report what would be removed, without deleting.")
    args = parser.parse_args()

    import chromadb
    client = chromadb.PersistentClient(path=args.db_path)
    collection = client.get_or_create_collection(name=COLLECTION_NAME, metadata={"hnsw:space": "cosine"})

    log.info(f"ChromaDB at {args.db_path} has {collection.count()} chunks.")

    all_data = collection.get(include=["documents"])
    ids = all_data["ids"]
    documents = all_data["documents"]

    to_remove = [
        cid for cid, doc in zip(ids, documents)
        if MARKER_RE.search(doc) and len(doc) < LENGTH_THRESHOLD
    ]

    log.info(f"Identified {len(to_remove)} low-value chunks (contains 'UNCLASSIFIED', under {LENGTH_THRESHOLD} chars).")

    if args.dry_run:
        log.info("Dry run -- nothing deleted.")
        for cid, doc in zip(ids, documents):
            if cid in to_remove[:10]:
                log.info(f"  would remove: {doc!r}")
        return

    if to_remove:
        # chromadb delete has a practical batch size limit in some versions -- chunk it.
        BATCH = 500
        for i in range(0, len(to_remove), BATCH):
            collection.delete(ids=to_remove[i:i + BATCH])
        log.info(f"Removed {len(to_remove)} chunks.")

    log.info(f"ChromaDB total now: {collection.count()} chunks.")
    if to_remove:
        log.info("NEXT STEP: restart rag_server.py to load the cleaned-up chunk set.")


if __name__ == "__main__":
    main()
