"""
Query Spell-Correction Module
------------------------------
Fixes obvious typos in user questions before RAG retrieval. Retrieval is
pure embedding-similarity search with no inherent typo tolerance (unlike
fault_router.py's fuzzy keyword matching) -- a single dropped/swapped
letter (e.g. "rada" for "radar") can shift the embedding enough to pull
back different, wrong chunks.

Acronyms are given as an explicit reference list (from fault_data.json)
rather than just told "preserve acronyms" -- an earlier version did that
and it backfired: "tspx" (a typo of "TXPS") looked enough like a real
acronym that the model preserved it as-is instead of fixing it, since it
had no way to tell a legitimate-but-unfamiliar acronym from a garbled one.
With the reference list, it can fuzzy-match "tspx" to "TXPS" and correct
it, while leaving acronyms it can't find a close match for untouched.
"""

import json
import re
import logging
import requests
from storage_resolver import path as storage_path
from pathlib import Path

from runtime_config import OLLAMA_GENERATE_URL, OLLAMA_MODEL
from evidence_scope import ALIASES, explicit_entities

log = logging.getLogger("query_correction")

OLLAMA_URL = OLLAMA_GENERATE_URL
MODEL_NAME = OLLAMA_MODEL
FAULT_DATA_FILE = storage_path('faults')


def _build_acronym_list():
    """Same extraction logic as stt_module.py's domain prompt -- pulls every
    2-6 letter acronym from fault_data.json so this stays current as faults
    are added, instead of a hardcoded list going stale."""
    try:
        with open(FAULT_DATA_FILE, "r", encoding="utf-8-sig") as f:
            faults = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        log.warning(f"Could not load {FAULT_DATA_FILE.name} for acronym reference list: {e}")
        return []

    acronyms = set()
    for fault in faults:
        for field in ("fault_name", "subsystem", "subsystem_full", "related_alarm"):
            value = fault.get(field)
            if value:
                acronyms.update(re.findall(r"\b[A-Z]{2,6}\b", value))
    return sorted(acronyms)


_ACRONYM_LIST = _build_acronym_list()
_ACRONYM_LIST_STR = ", ".join(_ACRONYM_LIST)

# Operators sometimes type an entire question with Caps Lock enabled.  These
# ordinary question words are not component names and must not be subjected to
# the technical-term grounding check.
_NON_TECHNICAL_UPPERCASE_WORDS = {
    "A", "AN", "AND", "ARE", "AS", "AT", "ABOUT", "BE", "CAN", "DO",
    "DOES", "EXPLAIN", "FOR", "FROM", "HOW", "I", "IN", "IS", "IT",
    "ME", "OF", "ON", "OR", "PLEASE", "TELL", "THE", "THEIR", "THEM",
    "THERE", "THESE", "THIS", "TO", "USE", "USES", "WHAT", "WHEN",
    "WHERE", "WHICH", "WHO", "WHY", "WITH",
}


def _edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(
                current[-1] + 1,
                previous[j] + 1,
                previous[j - 1] + (char_a != char_b),
            ))
        previous = current
    return previous[-1]


def _unsafe_acronym_change(original, corrected):
    """Reject semantic acronym substitutions such as GPS -> RPG."""
    original_tokens = re.findall(r"\b[A-Za-z0-9]{2,8}\b", original)
    protected=explicit_entities(original,_ACRONYM_LIST) & (set(ALIASES) | set(_ACRONYM_LIST))
    corrected_entities=explicit_entities(corrected,_ACRONYM_LIST)
    if not protected.issubset(corrected_entities):
        log.warning('Rejected correction that removes an existing technical identity')
        return True
    for introduced_entity in corrected_entities-protected:
        allowed=1 if len(introduced_entity)<=3 else 2
        if any(_edit_distance(entity,introduced_entity)<=allowed for entity in protected):
            # A valid code is not a spelling mistake merely because another
            # valid code is one letter away (DRC/DRCU, RCU/DRCU, PAU-I/II).
            log.warning('Rejected correction that substitutes a similar valid technical identity')
            return True
    corrected_acronyms = {
        token.upper() for token in re.findall(r"\b[A-Za-z]{2,6}\b", corrected)
        if token.upper() in _ACRONYM_LIST
    }
    original_upper = {token.upper() for token in original_tokens}
    introduced = corrected_acronyms - original_upper
    for acronym in introduced:
        closest = min(
            (_edit_distance(token.upper(), acronym) for token in original_tokens),
            default=999,
        )
        allowed = 1 if len(acronym) <= 3 else 2
        if closest > allowed:
            log.warning("Rejected unsafe acronym correction: %r -> %r", original, corrected)
            return True
    return False


def unsupported_explicit_terms(question, chunks):
    """Return named technical terms that are absent from retrieved evidence.

    This is deliberately conservative: it only protects uppercase acronyms
    and short names immediately followed by module/unit/card/assembly.
    """
    explicit_terms = {
        token.upper()
        for token in re.findall(r"\b[A-Z][A-Z0-9-]{1,7}\b", question)
        if token.upper() not in _NON_TECHNICAL_UPPERCASE_WORDS
    }
    explicit_terms.update(
        match.upper()
        for match in re.findall(
            r"\b([A-Za-z][A-Za-z0-9-]{1,7})\s+(?:module|unit|card|assembly)\b",
            question,
            flags=re.IGNORECASE,
        )
    )
    context_text = "\n".join(chunk.get("text", "") for chunk in chunks).upper()
    return sorted(term for term in explicit_terms if not re.search(
        r'(?<![A-Z0-9_-])'+re.escape(term)+r'(?![A-Z0-9_-])',context_text
    ))


def correct_typos(text):
    """Returns a typo-corrected version of text, or the original text if
    correction fails."""
    prompt = f"""Fix obvious spelling typos in the following question. Only fix clear typos (e.g. missing/extra/swapped letters) -- do not rephrase or otherwise change the wording or meaning.

Valid technical acronyms in this domain: {_ACRONYM_LIST_STR}
If a word in the question looks like a misspelled or garbled version of one of these acronyms (e.g. "tspx" instead of "TXPS"), correct it to the exact acronym from this list. If a word doesn't closely resemble anything in this list, leave it as-is -- do not invent or guess acronyms.

Reply with ONLY the corrected question, no explanation, no quotes.

QUESTION: {text}

CORRECTED:"""

    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.0, "num_predict": 100},
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=10)
        resp.raise_for_status()
        corrected = resp.json().get("response", "").strip().strip('"')
        if corrected and _unsafe_acronym_change(text, corrected):
            return text
        return corrected or text
    except Exception as e:
        log.warning(f"Typo correction failed ({e}) - using original text.")
        return text
