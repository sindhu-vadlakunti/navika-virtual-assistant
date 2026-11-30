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
log = logging.getLogger("ingest_rag_chunks")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
COLLECTION_NAME = "radar_kb"

def ingest_chunks(collection, model, json_path):
    if not json_path.exists():
        log.warning(f"SKIP (not found): {json_path}")
        return 0, 0

    with open(json_path, "r", encoding="utf-8") as f:
        chunks = json.load(f)

    added = 0
    total = len(chunks)
    
    for i, chunk in enumerate(chunks):
        chunk_id = chunk.get("chunk_id", f"rag_chunk_{i}")
        existing = collection.get(ids=[chunk_id])
        if existing["ids"]:
            continue

        chunk_text = chunk.get("retrieval_text", chunk.get("text", ""))
        
        # Build metadata (only scalar values)
        metadata = {}
        for key in ["document_id", "source_file", "page", "section", "chunk_type", "grounding_status"]:
            if key in chunk and chunk[key] is not None:
                if isinstance(chunk[key], (str, int, float, bool)):
                    metadata[key] = chunk[key]
        
        metadata["folder"] = "rag_chunks"
        
        embedding = model.encode(
            f"passage: {chunk_text}", normalize_embeddings=True, show_progress_bar=False
        ).tolist()
        
        collection.add(
            ids=[chunk_id],
            embeddings=[embedding],
            documents=[chunk_text],
            metadatas=[metadata],
        )
        added += 1

    return added, total

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--db-path",
        default=os.environ.get("RADAR_VECTOR_DB_PATH", str(storage_path("vector_db"))),
        help="ChromaDB path to write into.",
    )
    parser.add_argument(
        "--input-file",
        required=True,
        help="Path to the JSON file containing the rag chunks.",
    )
    args = parser.parse_args()

    log.info(f"Loading embedding model '{EMBEDDING_MODEL}'...")
    from sentence_transformers import SentenceTransformer
    import chromadb

    model = SentenceTransformer(EMBEDDING_MODEL)
    client = chromadb.PersistentClient(path=args.db_path)
    collection = client.get_or_create_collection(name=COLLECTION_NAME, metadata={"hnsw:space": "cosine"})
    log.info(f"ChromaDB at {args.db_path} has {collection.count()} chunks before ingestion.")

    input_path = Path(args.input_file)
    added, total = ingest_chunks(collection, model, input_path)
    
    log.info(f"Done. {added} of {total} new chunks added. ChromaDB total now: {collection.count()}.")
    if added:
        log.info("NEXT STEP: restart rag_server.py to load the new chunks.")

if __name__ == "__main__":
    main()
