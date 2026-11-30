"""Hybrid retrieval over the local 3D ASR knowledge base.

Chroma remains the persistent embedding store, but its raw rows are not sent
directly to generation. Startup builds a non-destructive cleaned in-memory
view that removes extraction debris and duplicate text, normalizes stale
source paths, and creates a BM25-style lexical index.

Each query fuses exact cosine similarity with lexical ranking over a wide
candidate pool. Ranking then applies explicit-subsystem consistency,
query-intent and source-authority boosts, near-duplicate removal, source
diversity, safety-evidence reservation, and an out-of-domain relevance
threshold. Earlier manual pages are fetched only for genuine procedure
questions, never for definitions or purpose questions.

The embedding model must match ingestion; vectors produced by different
models are not comparable.
"""

import logging
import json
import math
import os
import re
from collections import Counter, defaultdict
from storage_resolver import path as storage_path
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer
import chromadb

from runtime_config import EMBEDDING_MODEL
import settings_store
from evidence_scope import (
    ALIASES, NON_ENTITIES, SUBSYSTEMS, component_entities, contains_term,
    definition_support, explicit_entities, is_definition, scope_evidence,
)

log = logging.getLogger("retrieval")

# ==================== CONFIG ====================
# Defaults to data/vector_db inside this project folder, so a straight
# folder copy to a new machine still works regardless of where it's placed
# -- override with RADAR_VECTOR_DB_PATH if the vector DB lives elsewhere.
CHROMA_DB_PATH = os.environ.get(
    "RADAR_VECTOR_DB_PATH",
    str(storage_path("vector_db")),
)
COLLECTION_NAME = "radar_kb"
# top_k/lexical_top_k (candidate pool sizes before hybrid reranking) are
# superadmin-tunable -- see settings_store.py ("rag_top_k"/"rag_lexical_top_k")
# for their defaults and Retriever.retrieve() below for where they're read.
MAX_PER_SOURCE = 2  # max chunks kept per source document after filtering
MAX_FINAL = 8       # final cap on chunks sent to the LLM
MAX_PRECEDING_PAGES = 3
MAX_VECTOR_DISTANCE = 0.40  # refuse clearly out-of-domain semantic matches
# ==================================================

STEP_RE = re.compile(r'(?:Step|STEP)\s+(\d+)', re.IGNORECASE)
TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)?", re.IGNORECASE)
PROCEDURE_RE = re.compile(
    r"\b(?:how\s+to|procedure|steps?|clean(?:ing)?|replace(?:ment)?|repair|"
    r"remove|install|inspect|maintain|maintenance|test|troubleshoot|fix)\b",
    re.IGNORECASE,
)
SAFETY_RE = re.compile(
    r"\b(?:safety|safe|precaution|warning|hazard|ppe|protective)\b",
    re.IGNORECASE,
)
POWER_FLOW_RE = re.compile(
    r"\b(?:power flow|power supply|ship(?:'s)? supply|ship power|"
    r"power distribution|distribute power|power path)\b",
    re.IGNORECASE,
)
FACTUAL_RE = re.compile(
    r"\b(?:what|which|how many|specification|capacity|voltage|frequency|"
    r"duration|dimension|weight|function|purpose|located|location)\b",
    re.IGNORECASE,
)
SUBSYSTEM_INVENTORY_RE = re.compile(
    r"\b(?:how\s+many|number|count|list|name|which)\b.*\bsubsystems?\b|"
    r"\bsubsystems?\b.*\b(?:list|name|count|number)\b",
    re.IGNORECASE,
)

SUBSYSTEM_NAMES = {
    "AAG": ("aag", "antenna array group", "active antenna group"),
    "ADPG": ("adpg", "adpu", "auxiliary drying", "air drying", "drying and pressurization"),
    "CPR": ("cpr", "central processing rack", "central processor rack"),
    "DAVC": ("davc", "digital to analog video converter"),
    "EC": ("ec", "engineering console"),
    "EDR": ("edr", "energy distribution rack"),
    "EMCU": ("emcu", "environment monitoring and control unit"),
    "PAU": ("pau", "pau-i", "pau-ii", "power adaptation unit"),
    "PCR": ("pcr", "process and control rack", "processing and control rack"),
    "TCU": (
        "tcu",
        "turning control unit",
        "turning interlock",
        "turning inhibit",
        "interlock key",
    ),
    "UPS": ("ups", "uninterruptible power supply", "uninterrupted power supply"),
}

STRUCTURED_DOC_TYPES = {
    "subsystem_data",
    "system_specifications",
    "safety",
    "tools",
    "spare_parts",
    "fault_sheet",
}

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "before", "by", "do",
    "does", "for", "from", "how", "i", "in", "is", "it", "main", "of",
    "on", "or", "please", "radar", "should", "the", "there", "to", "what",
    "when", "where", "which", "with",
}


def _extract_steps(text):
    """Return sorted list of integer step numbers found in a chunk's text."""
    return sorted(int(s) for s in STEP_RE.findall(text))


def _content_key(text):
    return re.sub(r"\s+", " ", (text or "")).strip().casefold()


def _tokenize(text):
    tokens = []
    for token in TOKEN_RE.findall((text or "").lower()):
        if token not in STOP_WORDS:
            tokens.append(token)
        if "-" in token:
            tokens.extend(part for part in token.split("-") if part not in STOP_WORDS)
    return tokens


def _is_low_value_chunk(text, metadata):
    """Reject extraction debris while preserving short structured facts."""
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean:
        return True

    doc_type = (metadata or {}).get("doc_type", "")
    if doc_type in STRUCTURED_DOC_TYPES:
        lowered = clean.casefold()
        if lowered in {"none", "null", "n/a"}:
            return True
        if re.match(r"^(?:document_title|document_number|source):", lowered):
            return True
        if re.fullmatch(r"subsystem:\s*[a-z0-9-]+", lowered):
            return True
        return False
    if (
        doc_type == "pptx"
        and len(clean) < 140
        and re.search(r"\b(?:restricted|unclassified)\b", clean, re.IGNORECASE)
    ):
        return True

    alpha_tokens = re.findall(r"[A-Za-z]{2,}", clean)
    if len(clean) < 40 or len(alpha_tokens) < 4:
        return True

    # Common OCR/PDF table and classification fragments that have no
    # answer-bearing body, despite sometimes exceeding the old 100-char rule.
    stripped = re.sub(
        r"\b(?:restricted|unclassified|figure|fig|page|slide|no)\b|[\d\W_]+",
        " ",
        clean,
        flags=re.IGNORECASE,
    )
    return len(re.findall(r"[A-Za-z]{3,}", stripped)) < 4


def _canonical_source_file(source_file, metadata=None):
    """Normalize stale machine-specific paths to portable KB source names."""
    source = str(source_file or "")
    if not source:
        return ""

    normalized = source.replace("\\", "/")
    marker = "/Processed_Dataset/"
    if marker.casefold() in normalized.casefold():
        index = normalized.casefold().index(marker.casefold()) + len(marker)
        return normalized[index:]

    # Structured rows already carry subsystem metadata; prefer the portable
    # convention even if an old absolute path used a different workstation.
    subsystem = (metadata or {}).get("subsystem", "")
    if os.path.isabs(source) and subsystem:
        return f"{subsystem}/data.json"
    return Path(source).name if os.path.isabs(source) else normalized


def _query_subsystems(question):
    normalized = re.sub(r"[^a-z0-9-]+", " ", (question or "").lower())
    padded = f" {normalized} "
    found = set()
    for code, aliases in SUBSYSTEM_NAMES.items():
        for alias in aliases:
            if f" {alias} " in padded:
                found.add(code)
                break
    found.update(explicit_entities(question) & SUBSYSTEMS)
    return found


def _chunk_mentions_subsystem(text, metadata, subsystem):
    meta_subsystem = str((metadata or {}).get("subsystem", "")).upper()
    if meta_subsystem == 'ADPU':
        meta_subsystem = 'ADPG'
    if meta_subsystem:
        return meta_subsystem == subsystem or (
            subsystem == "PAU" and meta_subsystem in {"PAU-I", "PAU-II"}
        )

    normalized = re.sub(r"[^a-z0-9-]+", " ", (text or "").lower())
    padded = f" {normalized} "
    return any(f" {alias} " in padded for alias in SUBSYSTEM_NAMES[subsystem])


def _is_procedure_query(question):
    return bool(PROCEDURE_RE.search(question or "")) and not is_definition(question)


def _requested_field(question):
    """Identify narrow reference-field requests without confusing them with procedures."""
    if _is_procedure_query(question):
        return None
    for pattern, field in (
        (r'\b(?:weight|weigh)\b', 'weight'),
        (r'\b(?:backup|back up)\b.*\b(?:time|duration|long|minutes?)\b', 'backup'),
        (r'\b(?:sensors?|sensor count)\b', 'sensors'),
        (r'\b(?:width|depth|height|dimensions?)\b', 'dimensions'),
        (r'\boutput\b', 'output'), (r'\binput\b', 'input'),
        (r'\bmaximum pressure\b', 'max_pressure'),
        (r'\bmaximum humidity\b', 'max_humidity'),
    ):
        if re.search(pattern, question or '', re.I):
            return field
    return None


def _field_in_record(text, field):
    patterns = {
        'weight': r'\bweight(?:_kg)?\s*:',
        'backup': r'\bbackup(?:_time)?(?:_minutes)?\s*:',
        'sensors': r'\bsensors\s*:',
        'dimensions': r'\b(?:dimensions\w*|width_mm|height_mm|depth_mm)\s*:',
        'output': r'\boutput\s*:', 'input': r'\binput\s*:',
        'max_pressure': r'\bmax_pressure_mbar\s*:',
        'max_humidity': r'\bmax_humidity_percent\s*:',
    }
    return bool(field and re.search(patterns[field], text or '', re.I))


def _reference_descriptions():
    """Read only explicit descriptions from the active reference baseline."""
    result=[]
    root=storage_path('dataset')
    for code in SUBSYSTEM_NAMES:
        path=root / code / 'data.json'
        if not path.is_file():
            continue
        try:
            data=json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError):
            log.warning('Could not load reference description for %s',code)
            continue
        description=str(data.get('description') or '').strip()
        if description:
            result.append((f'description: {description}\nSubsystem: {code}',{
                'source_file':f'{code}/data.json','subsystem':code,'doc_type':'subsystem_data',
                'folder':code,'unit_type':'section','unit_number':'description',
            }))
    return result


def scope_retrieved_chunks(question,chunks):
    # Page expansion must not reintroduce a wrong component/subsystem after
    # ranking has already filtered it out.
    return scope_evidence(question,chunks)


def _is_subsystem_inventory_query(question):
    """True only for requests for the complete system subsystem inventory."""
    return bool(SUBSYSTEM_INVENTORY_RE.search(question or ""))


def _build_subsystem_inventory_chunk(documents, metadatas):
    """Build one source-backed inventory from the structured specification rows.

    The source stores PAU-I and PAU-II as separate equipment variants.  For a
    subsystem count they represent the one PAU subsystem, resulting in eleven
    logical subsystems while preserving both variant names in the evidence.
    """
    rows = []
    pattern = re.compile(
        r"^subsystems\s+#(\d+):\s*\n\s*subsystem:\s*([^\n]+)\s*\n\s*full_name:\s*([^\n]+)",
        re.IGNORECASE,
    )
    for text, metadata in zip(documents, metadatas):
        metadata = metadata or {}
        if metadata.get("source_file") != "system_specifications.json":
            continue
        match = pattern.match((text or "").strip())
        if match:
            rows.append((int(match.group(1)), match.group(2).strip(), match.group(3).strip()))
    rows.sort()
    if not rows:
        return None

    grouped, pau_variants = [], []
    for _, code, name in rows:
        if code.upper().startswith("PAU-"):
            pau_variants.append(f"{code} ({name})")
        else:
            grouped.append(f"{code} ({name})")
    if pau_variants:
        insert_at = next((i for i, value in enumerate(grouped) if value.startswith("UPS ")), len(grouped))
        grouped.insert(insert_at, "PAU (Power Adaptation Unit: " + "; ".join(pau_variants) + ")")
    return {
        "text": (
            f"3D-ASR subsystem inventory: {len(grouped)} logical subsystems. "
            + "\n".join(f"{index}. {value}" for index, value in enumerate(grouped, 1))
            + "\nSource note: PAU-I and PAU-II are recorded as two PAU equipment variants and counted as one PAU subsystem."
        ),
        "source_file": "system_specifications.json",
        "_raw_source_file": "system_specifications.json",
        "folder": "reference",
        "doc_type": "system_specifications",
        "subsystem": "SYSTEM",
        "unit_type": "specification",
        "unit_number": "SYSTEM",
        "distance": 0.0,
        "hybrid_score": 1.0,
        "retrieval_reason": "subsystem_inventory_aggregate",
    }


def _deduplicate_and_diversify(chunks, max_per_source=MAX_PER_SOURCE):
    """
    Remove duplicate text across all documents, then cap each source.
    Chunks are already ordered by hybrid score, so the best copy wins.
    """
    seen = defaultdict(int)
    seen_content = set()
    accepted_token_sets = []
    result = []
    for chunk in chunks:
        key = _content_key(chunk["text"])
        if key in seen_content:
            continue
        token_set = set(_tokenize(chunk["text"]))
        is_near_duplicate = False
        if len(token_set) >= 12:
            for accepted in accepted_token_sets:
                if not accepted:
                    continue
                overlap = len(token_set & accepted) / len(token_set | accepted)
                if overlap >= 0.88:
                    is_near_duplicate = True
                    break
        if is_near_duplicate:
            continue
        src = chunk["source_file"]
        if seen[src] < max_per_source:
            result.append(chunk)
            seen[src] += 1
            seen_content.add(key)
            accepted_token_sets.append(token_set)
    return result


def _ensure_doc_type(chunks, selected, doc_type, minimum=1):
    """Replace tail results so critical evidence types are represented."""
    present = sum(chunk.get("doc_type") == doc_type for chunk in selected)
    if present >= minimum:
        return selected

    selected_keys = {_content_key(chunk["text"]) for chunk in selected}
    required = [
        chunk for chunk in chunks
        if chunk.get("doc_type") == doc_type
        and _content_key(chunk["text"]) not in selected_keys
    ][:minimum - present]
    if not required:
        return selected

    keep_count = max(0, MAX_FINAL - len(required))
    combined = selected[:keep_count] + required
    return sorted(
        combined,
        key=lambda chunk: (-chunk.get("hybrid_score", 0.0), chunk["distance"]),
    )


def _ensure_subsystem_descriptions(chunks, selected, subsystems):
    """Reserve authoritative structured records for multi-hop subsystem flows."""
    selected_keys = {_content_key(chunk["text"]) for chunk in selected}
    required = []
    for subsystem in subsystems:
        matches = [
            chunk for chunk in chunks
            if str(chunk.get("subsystem", "")).upper() == subsystem
            and chunk.get("doc_type") == "subsystem_data"
            and _content_key(chunk["text"]) not in selected_keys
        ]
        matches.sort(
            key=lambda chunk: (
                not chunk["text"].lstrip().lower().startswith("description:"),
                -chunk.get("hybrid_score", 0.0),
            )
        )
        if matches:
            required.append(matches[0])
            selected_keys.add(_content_key(matches[0]["text"]))

    if not required:
        return selected
    keep_count = max(0, MAX_FINAL - len(required))
    combined = selected[:keep_count] + required
    return sorted(
        combined,
        key=lambda chunk: (-chunk.get("hybrid_score", 0.0), chunk["distance"]),
    )


# Backward-compatible name used by earlier diagnostics.
_deduplicate_by_source = _deduplicate_and_diversify


class RAGRetriever:
    def __init__(self, db_path=CHROMA_DB_PATH, collection_name=COLLECTION_NAME):
        log.info(f"Loading embedding model '{EMBEDDING_MODEL}'...")
        self.model = SentenceTransformer(EMBEDDING_MODEL)

        log.info(f"Connecting to vector DB at {db_path}...")
        client = chromadb.PersistentClient(path=db_path)
        self.collection = client.get_or_create_collection(
            name=collection_name, metadata={"hnsw:space": "cosine"}
        )
        log.info(f"Connected. Collection has {self.collection.count()} chunks.")

        # ChromaDB's default query() uses an approximate (HNSW) nearest-
        # neighbor search, which can silently miss the true best-matching
        # chunk -- confirmed in practice: a chunk with cosine distance 0.28
        # to a real query never appeared in query()'s results, which were
        # all >=0.34. At this corpus size (~12k chunks x 768 dims, ~38MB),
        # loading everything into memory and doing exact brute-force cosine
        # search is just as fast and guarantees correct nearest neighbors.
        log.info("Loading all chunk embeddings for exact search...")
        all_data = self.collection.get(include=["embeddings", "documents", "metadatas"])
        raw_embeddings = np.array(all_data["embeddings"], dtype=np.float32)
        raw_documents = all_data["documents"]
        raw_metadatas = all_data["metadatas"]

        # Structured descriptions are used by the portal but some older
        # ingestions omitted them. Index these existing reference facts in
        # memory too; never invent descriptions or mutate the persisted DB.
        if Path(db_path).resolve() == Path(CHROMA_DB_PATH).resolve():
            references = _reference_descriptions()
            existing = {_content_key(text) for text in raw_documents}
            references = [(text,meta) for text,meta in references if _content_key(text) not in existing]
            if references:
                vectors = np.asarray(self.model.encode(
                    ['passage: '+text for text,_ in references], normalize_embeddings=True,
                    show_progress_bar=False,
                ),dtype=np.float32)
                raw_embeddings = np.concatenate([raw_embeddings,vectors]) if raw_embeddings.size else vectors
                raw_documents = [*raw_documents,*(text for text,_ in references)]
                raw_metadatas = [*raw_metadatas,*(meta for _,meta in references)]

        # Build a clean, portable in-memory view. The persisted DB is left
        # untouched so this upgrade is immediately reversible.
        keep_indices = []
        seen_content = set()
        low_value_count = 0
        duplicate_count = 0
        cleaned_metadatas = []
        for index, (document, metadata) in enumerate(zip(raw_documents, raw_metadatas)):
            metadata = dict(metadata or {})
            # Supplemental chart/curated chunks use page/section fields,
            # whereas legacy ingestion uses unit_type/unit_number.
            if not metadata.get('unit_number') and metadata.get('page') is not None:
                metadata['unit_number']=metadata['page']
                metadata['unit_type']='page'
            if _is_low_value_chunk(document, metadata):
                low_value_count += 1
                continue
            key = _content_key(document)
            if key in seen_content:
                duplicate_count += 1
                continue
            seen_content.add(key)
            metadata["_raw_source_file"] = metadata.get("source_file", "")
            metadata["source_file"] = _canonical_source_file(
                metadata.get("source_file", ""), metadata
            )
            keep_indices.append(index)
            cleaned_metadatas.append(metadata)

        self._all_embeddings = raw_embeddings[keep_indices]
        if not self._all_embeddings.size:
            self._all_embeddings = np.empty((0, 0), dtype=np.float32)
        norms = np.linalg.norm(self._all_embeddings, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        self._all_embeddings = self._all_embeddings / norms  # ensure unit-normalized for cosine-via-dot
        self._all_documents = [raw_documents[index] for index in keep_indices]
        self._all_metadatas = cleaned_metadatas
        self._technical_vocabulary = set(ALIASES)
        # Exact identifiers include lowercase operator input. Do not learn
        # ordinary all-caps headings as component identities.
        for document in self._all_documents:
            for match in re.finditer(r'\b([A-Z][A-Z0-9]{1,7})\s*\(([^)\n]{3,100})\)', document):
                words=re.findall(r'[A-Za-z]+',match[2])
                initials=''.join(word[0].upper() for word in words if word.lower() not in {'and','of','the','for'})
                if match[1] not in NON_ENTITIES and initials==match[1]:
                    self._technical_vocabulary.add(match[1])
        log.info(
            "Loaded %d clean unique chunks for retrieval "
            "(ignored %d duplicates and %d low-value chunks).",
            len(self._all_documents),
            duplicate_count,
            low_value_count,
        )
        self._build_lexical_index()

    def _build_lexical_index(self):
        """Build a compact BM25-style inverted index over cleaned chunks."""
        self._doc_lengths = np.zeros(len(self._all_documents), dtype=np.float32)
        postings = defaultdict(list)
        document_frequency = Counter()

        for index, document in enumerate(self._all_documents):
            counts = Counter(_tokenize(document))
            self._doc_lengths[index] = sum(counts.values())
            for token, frequency in counts.items():
                postings[token].append((index, frequency))
                document_frequency[token] += 1

        self._avg_doc_length = (float(np.mean(self._doc_lengths)) or 1.0) if len(self._doc_lengths) else 1.0
        total = max(1, len(self._all_documents))
        self._term_idf = {
            token: math.log(1.0 + (total - frequency + 0.5) / (frequency + 0.5))
            for token, frequency in document_frequency.items()
        }
        self._postings = postings

    def _lexical_scores(self, question):
        """Return BM25-style scores for documents sharing query terms."""
        scores = defaultdict(float)
        lexical_query = question or ""
        if SAFETY_RE.search(lexical_query):
            lexical_query += (
                " electrical power servicing equipment switch off "
                "zero voltage hazard protection"
            )
        query_counts = Counter(_tokenize(lexical_query))
        if not query_counts:
            return scores

        k1 = 1.5
        b = 0.75
        for token, query_frequency in query_counts.items():
            idf = self._term_idf.get(token)
            if idf is None:
                continue
            query_weight = 1.0 + math.log(query_frequency)
            if token.upper() in SUBSYSTEM_NAMES:
                query_weight *= 1.5
            for index, term_frequency in self._postings[token]:
                length_norm = 1.0 - b + b * (
                    self._doc_lengths[index] / self._avg_doc_length
                )
                scores[index] += query_weight * idf * (
                    term_frequency * (k1 + 1.0)
                    / (term_frequency + k1 * length_norm)
                )
        return scores

    def _ranking_boost(self, question, index, query_subsystems):
        metadata = self._all_metadatas[index]
        document = self._all_documents[index]
        doc_type = metadata.get("doc_type", "")
        boost = 0.0

        if query_subsystems:
            matched = any(
                _chunk_mentions_subsystem(document, metadata, subsystem)
                for subsystem in query_subsystems
            )
            boost += 0.08 if matched else -0.04

        if SAFETY_RE.search(question or ""):
            if doc_type == "safety":
                boost += 0.10
            if re.search(
                r"\b(?:safety|warning|hazard|precaution)\b",
                document,
                re.IGNORECASE,
            ):
                boost += 0.03
            if re.search(
                r"\b(?:switch(?:ed)? off|disconnect(?:ed)?|zero voltage)\b",
                document,
                re.IGNORECASE,
            ):
                boost += 0.05
            if "startup_procedure" in document:
                boost -= 0.12

        if _is_procedure_query(question):
            if _extract_steps(document) or re.search(
                r"\b(?:procedure|action|remedy)\b", document, re.IGNORECASE
            ):
                boost += 0.04
            if doc_type == "fault_sheet":
                boost += 0.02
            elif doc_type == "subsystem_data":
                boost += 0.12
        elif FACTUAL_RE.search(question or ""):
            if doc_type == "system_specifications":
                boost += 0.06
            elif doc_type == "subsystem_data":
                boost += 0.04
            if _extract_steps(document):
                boost -= 0.03

        if is_definition(question):
            targets = component_entities(question, self._technical_vocabulary) or query_subsystems
            if definition_support(document, targets):
                boost += 0.22
            if doc_type in {'spare_parts', 'fault_sheet'} or re.search(r'Potential Reason|Problem Indication', document, re.I):
                boost -= 0.12
        field = _requested_field(question)
        if field and doc_type in {'subsystem_data','system_specifications'} and _field_in_record(document,field):
            boost += 0.20

        source = metadata.get("source_file", "").lower()
        if source.endswith(".pptx"):
            boost -= 0.02
        elif any(
            label in source
            for label in (
                "technical manual",
                "user handbook",
                "design specification",
                "system structure breakdown",
            )
        ):
            boost += 0.015

        return boost

    def retrieve(self, question, top_k=None, final_limit=MAX_FINAL):
        """
        Returns a list of dicts: {text, source_file, folder, unit_type,
        unit_number, distance} — deduplicated, source-diverse, and
        preceding-page-augmented for better procedure completeness.
        """
        # top_k/lexical_top_k are superadmin-tunable (settings_store); read
        # live so a change applies to the next query, not just after a
        # restart. An explicit top_k argument (if a caller ever passes one)
        # still wins over the configured default.
        if not isinstance(question, str) or not question.strip() or not self._all_documents:
            return []
        question = question.strip()
        if top_k is None:
            top_k = settings_store.get("rag_top_k")
        lexical_top_k = settings_store.get("rag_lexical_top_k")

        # A list/count request needs all authoritative inventory rows, not a
        # semantic sample of individual subsystem chunks.
        if _is_subsystem_inventory_query(question):
            inventory = _build_subsystem_inventory_chunk(
                self._all_documents, self._all_metadatas
            )
            if inventory:
                log.info("Returning authoritative aggregated subsystem inventory.")
                return [inventory]

        # bge models use a "query: " prefix for queries (vs "passage: " for stored docs)
        query_embedding = self.model.encode(
            f"query: {question}", normalize_embeddings=True, show_progress_bar=False
        ).astype(np.float32)

        similarities = self._all_embeddings @ query_embedding
        if not len(similarities):
            return []

        vector_k = min(max(1, top_k), len(similarities))
        vector_indices = np.argpartition(-similarities, vector_k - 1)[:vector_k]
        vector_indices = vector_indices[np.argsort(-similarities[vector_indices])]

        lexical_scores = self._lexical_scores(question)
        lexical_indices = sorted(
            lexical_scores,
            key=lexical_scores.get,
            reverse=True,
        )[:lexical_top_k]
        candidate_indices = set(int(index) for index in vector_indices)
        candidate_indices.update(lexical_indices)
        entities = explicit_entities(question, self._technical_vocabulary)
        components = entities - SUBSYSTEMS
        query_subsystems = _query_subsystems(question)
        field = _requested_field(question)
        # Exact technical evidence must be considered even if the semantic
        # pool is dominated by repetitive fault tables.
        for entity in entities:
            for token in _tokenize(entity):
                candidate_indices.update(i for i, _ in self._postings.get(token, ()))
        if field and len(query_subsystems)==1:
            for i,meta in enumerate(self._all_metadatas):
                if meta.get('doc_type') in {'subsystem_data','system_specifications'} and _field_in_record(self._all_documents[i],field) and any(
                    _chunk_mentions_subsystem(self._all_documents[i],meta,code) for code in query_subsystems
                ):
                    candidate_indices.add(i)
        if POWER_FLOW_RE.search(question or ""):
            # Multi-hop power questions need the authoritative PAU, UPS and
            # EDR descriptions even when one of those small structured chunks
            # ranks below the generic manual/frontispiece candidates.
            for index, metadata in enumerate(self._all_metadatas):
                if (
                    metadata.get("doc_type") == "subsystem_data"
                    and str(metadata.get("subsystem", "")).upper()
                    in {"PAU", "UPS", "EDR"}
                    and self._all_documents[index].lstrip().lower().startswith("description:")
                ):
                    candidate_indices.add(index)
        max_lexical = max(
            (lexical_scores[index] for index in candidate_indices),
            default=0.0,
        )

        chunks = []
        for i in candidate_indices:
            meta = self._all_metadatas[i]
            text = self._all_documents[i]
            if components and not any(
                contains_term(text, entity) or any(contains_term(text, a) for a in ALIASES.get(entity, ()))
                for entity in components
            ):
                continue
            if query_subsystems:
                tagged = str(meta.get('subsystem','')).upper()
                tagged = 'ADPG' if tagged == 'ADPU' else tagged
                generic_safety = meta.get('doc_type') == 'safety' and SAFETY_RE.search(question)
                if tagged in SUBSYSTEM_NAMES and tagged not in query_subsystems and not generic_safety:
                    continue
                if not tagged and not components and not generic_safety and not any(
                    _chunk_mentions_subsystem(text, meta, code) for code in query_subsystems
                ):
                    continue
            lexical_normalized = (
                lexical_scores.get(i, 0.0) / max_lexical if max_lexical else 0.0
            )
            hybrid_score = (
                0.72 * float(similarities[i])
                + 0.28 * lexical_normalized
                + self._ranking_boost(question, i, query_subsystems)
            )
            chunks.append({
                "text": self._all_documents[i],
                "source_file": meta.get("source_file", ""),
                "_raw_source_file": meta.get("_raw_source_file", meta.get("source_file", "")),
                "folder": meta.get("folder", ""),
                "doc_type": meta.get("doc_type", ""),
                "subsystem": meta.get("subsystem", ""),
                "unit_type": meta.get("unit_type", ""),
                "unit_number": meta.get("unit_number", ""),
                "section": meta.get('section',''),
                "distance": float(1 - similarities[i]),
                "hybrid_score": hybrid_score,
                "retrieval_reason": "hybrid",
            })

        chunks.sort(key=lambda chunk: (-chunk["hybrid_score"], chunk["distance"]))
        log.info(
            "Ranked %d hybrid candidates (%d vector, %d lexical).",
            len(chunks),
            len(vector_indices),
            len(lexical_indices),
        )

        best_vector_distance = float(1 - np.max(similarities[vector_indices]))
        if best_vector_distance > MAX_VECTOR_DISTANCE:
            log.info(
                "No sufficiently relevant evidence (best vector distance %.3f > %.3f).",
                best_vector_distance,
                MAX_VECTOR_DISTANCE,
            )
            return []

        if components and any(not any(
            contains_term(c['text'], entity) or any(contains_term(c['text'], a) for a in ALIASES.get(entity, ()))
            for c in chunks
        ) for entity in components):
            return []
        # A global best-vector score must not license unrelated tail chunks.
        # Exact named evidence can remain useful despite lower cosine similarity.
        chunks = [c for c in chunks if c['distance'] <= MAX_VECTOR_DISTANCE or (
            entities and (any(contains_term(c['text'], entity) for entity in entities) or (
                field and c.get('subsystem') in query_subsystems and _field_in_record(c['text'],field)
            ))
        ) or c.get('doc_type') == 'safety' and SAFETY_RE.search(question)]
        if re.search(r"\b(?:today|current|latest|live|right now|yesterday)\b.*\b(?:weather|price|score|match)\b|\b(?:personal|my|operator(?:'s)?)\b.*\b(?:password|telephone|phone|account)\b",question,re.I):
            # A static radar reference corpus cannot establish live events or
            # private account data even if a manual contains the same words.
            return []
        if not entities:
            query_tokens = set(_tokenize(question)) - {'tell','explain','function','purpose','role','today','yesterday','current','number','site','personal'}
            meaningful = {t for t in query_tokens if t in self._term_idf}
            if query_tokens and len(meaningful) / len(query_tokens) < 0.5:
                return []
            if query_tokens and chunks:
                # A word existing somewhere in the entire corpus is not
                # evidence for the requested relation. Check the actual pool.
                coverage=max((len(query_tokens & set(_tokenize(c['text']))) / len(query_tokens) for c in chunks),default=0.0)
                if coverage < 0.5:
                    return []

        if components and not field and is_definition(question):
            supported=[c for c in chunks if definition_support(c['text'],components)]
            if not supported:
                return []
            chunks=supported

        field = _requested_field(question)
        if field and len(query_subsystems) == 1 and not (components - {'PAU-I','PAU-II','ADPU'}):
            records = [c for c in chunks if c['doc_type'] in {'subsystem_data','system_specifications'} and _field_in_record(c['text'],field)]
            if records:
                # The source's exact field record is preferable to unrelated
                # cable weights, test voltages, or other racks' specifications.
                chunks = records

        if not components and len(query_subsystems)==1 and not field and is_definition(question):
            descriptions = [c for c in chunks if c['doc_type']=='subsystem_data' and c['text'].lower().startswith('description:')]
            if descriptions:
                chunks = descriptions

        chunks = _deduplicate_and_diversify(chunks)
        log.info(
            "After content deduplication/source diversity: %d chunks.",
            len(chunks),
        )
        # ``final_limit`` is intentionally optional: production callers keep
        # the established eight-context cap, while offline diagnostics can
        # inspect up to ten post-rerank results without changing ranking.
        final_limit = max(1, int(final_limit))
        selected = chunks[:final_limit]
        if SAFETY_RE.search(question or ""):
            selected = _ensure_doc_type(chunks, selected, "safety", minimum=2)
        if POWER_FLOW_RE.search(question or ""):
            selected = _ensure_subsystem_descriptions(
                chunks,
                selected,
                ("PAU", "UPS", "EDR"),
            )
        chunks = selected
        if _is_procedure_query(question):
            chunks = self._fetch_procedure_context(chunks)

        chunks = scope_retrieved_chunks(question,chunks)[:final_limit]
        log.info("Final chunk count sent to LLM: %d.", len(chunks))
        return chunks

    def _fetch_procedure_context(self, chunks):
        """Recover earlier pages only for the best incomplete procedure."""
        for position, chunk in enumerate(chunks):
            steps = _extract_steps(chunk["text"])
            if not steps or steps[0] <= 1:
                continue

            source_file = chunk.get("_raw_source_file") or chunk["source_file"]
            try:
                current_page = int(chunk["unit_number"])
            except (ValueError, TypeError):
                continue

            log.info(
                "Procedural chunk from %r starts at Step %d (page %d); "
                "checking preceding pages.",
                chunk["source_file"],
                steps[0],
                current_page,
            )

            preceding_pages = []
            for offset in range(1, MAX_PRECEDING_PAGES + 1):
                page_number = current_page - offset
                if page_number < 1:
                    break
                preceding = self._get_page(source_file, page_number)
                if not preceding:
                    break
                preceding["distance"] = chunk["distance"] + (0.001 * offset)
                preceding["hybrid_score"] = chunk["hybrid_score"] - (0.001 * offset)
                preceding["retrieval_reason"] = "preceding_procedure_page"
                preceding_pages.append(preceding)
                if 1 in _extract_steps(preceding["text"]):
                    break

            if not preceding_pages:
                return chunks

            preceding_pages.reverse()
            existing_keys = {_content_key(item["text"]) for item in chunks}
            preceding_pages = [
                item for item in preceding_pages
                if _content_key(item["text"]) not in existing_keys
            ]
            if not preceding_pages:
                return chunks
            return chunks[:position] + preceding_pages + chunks[position:]

        return chunks

    # Compatibility for diagnostics using the previous private name.
    def _fetch_preceding_pages(self, chunks):
        return self._fetch_procedure_context(chunks)

    def _get_page(self, source_file, page_number):
        """
        Directly fetch a page by source_file + unit_number metadata.
        Tries both int and string representations of page_number because
        ChromaDB stores metadata types exactly as ingested and the type
        may vary across ingestion runs.
        Returns a chunk dict or None if not found.
        """
        for val in [page_number, str(page_number)]:
            try:
                result = self.collection.get(
                    where={
                        "$and": [
                            {"source_file": {"$eq": source_file}},
                            {"unit_number": {"$eq": val}},
                        ]
                    },
                    include=["documents", "metadatas"],
                )
                if result["ids"]:
                    meta = result["metadatas"][0]
                    raw_source = meta.get("source_file", "")
                    return {
                        "text": result["documents"][0],
                        "source_file": _canonical_source_file(raw_source, meta),
                        "_raw_source_file": raw_source,
                        "folder": meta.get("folder", ""),
                        "doc_type": meta.get("doc_type", ""),
                        "subsystem": meta.get("subsystem", ""),
                        "unit_type": meta.get("unit_type", ""),
                        "unit_number": meta.get("unit_number", ""),
                        "distance": 1.0,
                        "hybrid_score": 0.0,
                        "retrieval_reason": "metadata_page_fetch",
                    }
            except Exception as e:
                log.debug(f"_get_page({source_file!r}, {val!r}) error: {e}")

        return None


def _interactive_test():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    retriever = RAGRetriever()
    print(f"\nReady. Collection has {retriever.collection.count()} chunks so far "
          f"(may still be growing if ingest_excel_faults.py is still running).\n")

    while True:
        q = input("Question (or 'quit'): ").strip()
        if q.lower() in ("quit", "exit"):
            break
        if not q:
            continue

        results = retriever.retrieve(q)
        if not results:
            print("  No results found.\n")
            continue

        print(f"\n  Top {len(results)} chunks:")
        for i, r in enumerate(results, 1):
            steps = _extract_steps(r["text"])
            step_info = f" steps={steps[:3]}{'...' if len(steps) > 3 else ''}" if steps else ""
            fetched = " [preceding-page fetch]" if r["distance"] == 0.0 else f" dist={r['distance']:.3f}"
            print(f"  [{i}] {r['source_file']} ({r['unit_type']} {r['unit_number']})"
                  f"{fetched}{step_info}")
            preview = r["text"][:150].replace("\n", " ")
            print(f"      \"{preview}...\"")
        print()


if __name__ == "__main__":
    _interactive_test()
