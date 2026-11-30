"""
Fault Router for Radar Maintenance Assistant
------------------------------------------------
Handles the small set of fixed faults that trigger Unity animations.
For these faults, the answer text must be IDENTICAL every time regardless
of how the question is phrased -- so this never calls an LLM to generate
the answer.

MATCHING STRATEGY: keyword matching first, semantic fallback second.
------------------------------------------------------------------------------
Pass 1 -- deterministic keyword matching (unchanged from the original
design): each fault has a list of "trigger_keywords". Each entry is either:
  - a single phrase (matches if that exact phrase appears as a substring
    of the normalized question), or
  - a "+"-joined set of terms, e.g. "fsu+failure" -- ALL parts must appear
    somewhere in the question (in any order) for that entry to match.
A fault matches if ANY of its trigger_keywords entries is satisfied. This
pass is fast, free, and 100% predictable, but with ~100 faults it's not
realistic to hand-write every phrasing a technician might use.

Pass 2 -- semantic fallback (only runs if NO keyword rule fired for ANY
fault). Embeds the user's question with the same embedding model already
loaded for RAG, and compares it against embeddings of each fault's
"fault_name" and "example_phrasings" (already written for every fault).
This used to be the ONLY matching strategy and was removed because it
produced false positives on unrelated questions (e.g. "RF Variac
abbreviation" matched "FSU Global Failure" at 75%+ confidence, just
because both texts share radar jargon). To reuse it safely as a fallback:
  - it only runs when keyword matching found nothing (keyword matches
    still take priority and are unaffected by this change),
  - it requires a high cosine-similarity score (SEMANTIC_SIMILARITY_THRESHOLD),
  - AND it requires the LLM intent check to explicitly confirm the
    question is about that specific fault, using the full LLM prompt
    (not the cheap keyword-based fast path, which isn't fault-specific
    enough to be a safe gate for a similarity-only candidate).
If neither pass matches, it falls through to general RAG -- that's still
the safer failure mode for a fixed procedure tied to an animation.

USAGE (as a module):
    from fault_router import FaultRouter
    router = FaultRouter(embedding_model=retriever.model)  # reuse RAG's model
    result = router.match("why is FSU failing")
    if result:
        print(result["fixed_answer"], result["animation_trigger"])
    else:
        # fall through to general RAG
        ...

USAGE (standalone test):
    python fault_router.py
    Then type test questions interactively.
"""

import json
import re
import requests
import logging
from storage_resolver import path as storage_path
from pathlib import Path

import settings_store
from text_cleanup import repair_structure

# ==================== CONFIG ====================
FAULT_DATA_FILE = storage_path('faults')
# Ollama model/URL are superadmin-tunable (settings_store) -- read live in
# _llm_verify_intent/_llm_select_fault below rather than frozen here, same
# as generation.py's _call_ollama.
SEMANTIC_SIMILARITY_THRESHOLD = 0.72
SEMANTIC_CANDIDATE_LIMIT = 5
SEMANTIC_AUTO_ACCEPT_THRESHOLD = 0.76
SEMANTIC_AUTO_ACCEPT_MARGIN = 0.06
# ==================================================

log = logging.getLogger("fault_router")

MAINTENANCE_INTENT_WORDS = {
    "fix", "repair", "replace", "clean", "inspect", "check", "procedure",
    "step", "steps", "failing", "failed", "failure", "fault", "not working",
    "alarm", "error", "issue", "problem", "resolve", "troubleshoot", "maintenance",
    "rectify", "remedy", "solution", "solve", "diagnose", "restore", "reset",
    "dead", "down", "stuck", "intermittent", "unstable", "leaking", "overheating",
    "noise", "noisy", "displayed", "showing", "appearing", "guide", "help",
    "replacement", "inspection", "cleaning", "installation", "testing",
    "calibration", "diagnostic", "servicing", "service",
}

INFO_ONLY_PREFIXES = (
    "what is", "what are", "what's", "wha is", "where is", "where are",
    "meaning of", "define", "explain", "describe", "tell me about",
    "give me an overview", "overview of", "abbreviation", "full form",
)

CORRECTIVE_PHRASES = (
    "how to", "how do i", "how can i", "what should i do", "what do i do",
    "steps to", "procedure for", "help me fix", "help me repair",
)

# Generic process nouns that appear in MAINTENANCE_INTENT_WORDS (and
# "procedure for" in CORRECTIVE_PHRASES) are too weak to serve alone as the
# signal that a "What is ...?"-opened question is secretly a fault report --
# "What is the startup procedure for the 3D ASR?" is asking about a general
# concept, not reporting a fault, but contains both "procedure" and
# "procedure for" verbatim. Reserved for the compound-question check in
# _query_mode below; every other MAINTENANCE_INTENT_WORDS/CORRECTIVE_PHRASES
# use (a question NOT opened by an informational prefix) is unaffected.
_GENERIC_PROCESS_SIGNAL_WORDS = {"procedure", "step", "steps", "guide", "help"}
_COMPOUND_CORRECTIVE_PHRASES = tuple(
    phrase for phrase in CORRECTIVE_PHRASES if phrase != "procedure for"
)
_COMPOUND_MAINTENANCE_WORDS = MAINTENANCE_INTENT_WORDS - _GENERIC_PROCESS_SIGNAL_WORDS


def _query_mode(question):
    """Classify only the routing mode, independently of the fault identity."""
    normalized = _normalize(question)
    if normalized.startswith(INFO_ONLY_PREFIXES):
        # "Explain how to repair X" is corrective, but a procedure whose
        # official title contains "Procedure for" remains informational in
        # "What is <title>?". Leading user intent takes precedence over words
        # embedded inside the catalogue title.
        if re.match(
            r"^(?:explain|describe|tell me)\s+how\s+(?:to|do|can)", normalized
        ):
            return "corrective"
        # A leading informational prefix doesn't rule out corrective intent
        # in a compound question -- Hinglish-to-English translation routinely
        # produces "What is the RFOU alarm and how do I fix it?" for a plain
        # fault report ("RFOU alarm kya hai aur kaise fix karein"), and that
        # was being misclassified as pure informational on the "What is"
        # opener alone, bypassing fixed-fault routing entirely before the
        # rest of the sentence -- "how do I fix it" -- was ever looked at.
        # Only treat the whole question as pure informational when nothing
        # later in it signals corrective/maintenance intent either.
        if re.search(r'\bhow\s+(?:to|do|can|should)\b',normalized) or re.search(
            r'\b(?:and|also|then)\s+(?:please\s+)?(?:help\s+me\s+)?(?:fix|repair|replace|remove|install|clean|troubleshoot)\b',normalized
        ):
            return "corrective"
        return "informational"
    if any(phrase in normalized for phrase in CORRECTIVE_PHRASES):
        return "corrective"
    if any(_keyword_present(normalized, word) for word in MAINTENANCE_INTENT_WORDS):
        return "corrective"
    return "neutral"

def _has_fast_procedure_intent(question):
    mode = _query_mode(question)
    if mode == "informational":
        return False
    if mode == "corrective":
        return True
    return None

def _llm_verify_intent(question, fault_name, allow_fast_path=True):
    """Uses fast deterministic checks before falling back to the local LLM.

    allow_fast_path=False forces the real LLM call, skipping the keyword-based
    shortcut. Used for semantic-fallback candidates, where the fast path
    (which only checks for generic maintenance words) isn't specific enough
    to confirm the question is about THIS particular fault.
    """
    if allow_fast_path:
        fast_intent = _has_fast_procedure_intent(question)
        if fast_intent is not None:
            return fast_intent

    prompt = f"""You are an intent classifier for a maintenance assistant.
The user asked: "{question}"

Does the user want the step-by-step procedure for the fault/maintenance task "{fault_name}"?
If they are asking how to fix it, repair it, clean it, replace it, or reporting it as broken/failed, the answer is YES.
If they are asking WHY it failed, broke, or stopped working, that is ALSO YES -- a technician asking
"why did X fail" wants help resolving it, the same as reporting it broken; treat it the same as YES.
If they are just asking what it is, where it is, or what it means (with no mention of it failing,
breaking, or not working), the answer is NO.

Reply with ONLY the word YES or NO."""

    payload = {
        "model": settings_store.get("ollama_model"),
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.0,
            "num_predict": 5,
        },
    }

    try:
        # 5s was too tight -- this call hits the same 14B model as
        # generation.py/query_correction.py, which their own timeouts
        # (120s/10s) already acknowledge can take several seconds just to
        # warm up after being idle. A 5s timeout was firing on cold starts
        # even though num_predict=5 keeps the actual generation itself
        # short, losing legitimate fault matches to a false "NO" default.
        ollama_url = settings_store.get("ollama_base_url").rstrip("/") + "/api/generate"
        resp = requests.post(ollama_url, json=payload, timeout=20)
        resp.raise_for_status()
        text = resp.json().get("response", "").strip().upper()
        return "YES" in text
    except Exception as e:
        log.warning(f"LLM intent verification failed ({e}) - defaulting to NO (falls through to RAG).")
        return False


def _llm_select_fault(question, candidates):
    """Select one fault from a semantic shortlist in a single LLM call."""
    options = []
    for fault, score in candidates:
        options.append(
            f"- {fault['fault_id']}: {fault['fault_name']} | "
            f"subsystem={_fault_subsystem(fault)} | "
            f"related alarm={fault.get('related_alarm', '')} | similarity={score:.3f}"
        )
    prompt = f"""You route questions for a radar maintenance assistant.
The user asked: "{question}"

Choose the ONE candidate that describes the same specific fault, alarm, symptom, or maintenance task.
Return NONE when the question is informational, refers to a different task, is too vague, or the candidates are ambiguous.
Do not choose merely because generic words such as failure, power, check, or maintenance overlap.

Candidates:
{chr(10).join(options)}

Reply with ONLY one fault_id from the list or NONE."""
    payload = {
        "model": settings_store.get("ollama_model"),
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.0, "num_predict": 20},
    }
    try:
        ollama_url = settings_store.get("ollama_base_url").rstrip("/") + "/api/generate"
        resp = requests.post(ollama_url, json=payload, timeout=30)
        resp.raise_for_status()
        response = resp.json().get("response", "").strip()
        if re.search(r"\bNONE\b", response, re.IGNORECASE):
            return None
        for fault, _ in candidates:
            if re.search(rf"(?<![A-Za-z0-9_]){re.escape(fault['fault_id'])}(?![A-Za-z0-9_])", response):
                return fault
    except Exception as exc:
        log.warning("LLM semantic fault selection failed (%s); falling through to RAG.", exc)
    return None


def _normalize(text):
    """Lowercase, strip punctuation down to word characters and spaces,
    collapse whitespace. Used for both stored keywords and user questions
    so matching is consistent."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _generated_name_aliases(fault):
    """Create safe abbreviated task aliases from names containing acronyms.

    Example: ``Tx Power Supply (TXPS) Replacement`` produces
    ``TXPS Replacement``.  A bare acronym is never generated because it may
    refer to a component in an informational question rather than select a
    specific maintenance task.
    """
    name = fault.get("fault_name", "")
    aliases = []
    for match in re.finditer(r"\(([A-Z][A-Z0-9/-]{1,11})\)\s+(.+)$", name):
        acronym, task = match.groups()
        if task.strip():
            aliases.append(f"{acronym} {task.strip()}")
    return aliases


def _fault_reference_texts(fault):
    return (
        [fault["fault_name"]]
        + fault.get("example_phrasings", [])
        + _generated_name_aliases(fault)
    )


def _fault_identifier_texts(fault):
    """The fault's own catalogue id (e.g. "aag_001"), for exact/substring
    matching only -- deliberately kept out of _fault_reference_texts so it
    never enters the semantic embedding index. Short "prefix_NNN"-shaped
    tokens like these are near-identical to each other in embedding space
    purely by surface pattern (shared subwords), which made "fault_999" --
    not a real fault -- semantically match "fault_001" once tried as an
    embedded reference phrase; exact/substring string matching has no such
    false-neighbor risk."""
    return [fault["fault_id"]]


def _edit_distance_leq(a, b, max_dist):
    """True if a and b are within max_dist edits (insert/delete/substitute,
    plus adjacent-letter transposition counted as a single edit -- covers
    the most common real typo pattern, e.g. 'fialing' for 'failing')."""
    if abs(len(a) - len(b)) > max_dist:
        return False
    la, lb = len(a), len(b)
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(
                d[i - 1][j] + 1,        # deletion
                d[i][j - 1] + 1,        # insertion
                d[i - 1][j - 1] + cost,  # substitution
            )
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)  # transposition
    return d[la][lb] <= max_dist


def _fuzzy_word_match(word_a, word_b, max_dist=1):
    """Exact match, or a single-character-edit typo match for longer words.
    Short words (<5 letters) require an exact match -- fuzzy tolerance on
    short tokens risks false positives (e.g. 'fsu' vs 'psu')."""
    if word_a == word_b:
        return True
    if len(word_a) < 5 or len(word_b) < 5:
        return False
    return _edit_distance_leq(word_a, word_b, max_dist)


def _keyword_present(normalized_question, keyword):
    """Checks whether `keyword` (one or more words) appears in the question
    as a contiguous, in-order run, tolerating a single-character typo per
    word (see _fuzzy_word_match)."""
    keyword_words = keyword.split()
    question_words = normalized_question.split()
    n = len(keyword_words)
    if n == 0:
        return False
    for start in range(len(question_words) - n + 1):
        window = question_words[start:start + n]
        if all(_fuzzy_word_match(kw, qw) for kw, qw in zip(keyword_words, window)):
            return True
    return False


def _entry_matches(normalized_question, entry):
    """An entry is either a single phrase, or several terms joined with '+'
    meaning ALL must be present (in any order)."""
    parts = [_normalize(p.strip()) for p in entry.split("+")]
    # Generated rules such as ``edr+edr`` do not contain two independent
    # signals.  Treating them as a valid two-term rule made the bare acronym
    # EDR match many unrelated EDR maintenance procedures at once.
    if len(parts) > 1 and len(set(parts)) != len(parts):
        return False
    return all(_keyword_present(normalized_question, p) for p in parts)


def _fault_subsystem(fault):
    explicit = (fault.get("subsystem") or "").strip()
    if explicit:
        return explicit.upper()
    inferred = fault["fault_id"].split("_")[0].upper()
    # ``fault_001`` is a legacy manual ID, not a subsystem named FAULT.
    return "" if inferred == "FAULT" else inferred


def _mentioned_subsystems(normalized_question, faults):
    codes = {
        _fault_subsystem(fault).lower()
        for fault in faults
        if _fault_subsystem(fault)
    }
    return {code.upper() for code in codes if _keyword_present(normalized_question, code)}


def _clarification_result(faults):
    options = sorted({
        _fault_subsystem(fault) for fault in faults if _fault_subsystem(fault)
    })
    names = sorted({fault["fault_name"] for fault in faults})
    fault_name = names[0] if len(names) == 1 else None
    return {
        "clarification_required": True,
        "clarification_options": options,
        "clarification_fault_name": fault_name,
        "response": (
            f"Which subsystem is this for: {' or '.join(options)}?"
        ),
    }


def _semantic_clarification(candidate, normalized_question, faults):
    """Return clarification when a semantic name belongs to several procedures."""
    logical_name = _normalize(candidate["fault_name"])
    siblings = [
        fault for fault in faults
        if _normalize(fault["fault_name"]) == logical_name
    ]
    mentioned = _mentioned_subsystems(normalized_question, faults)
    if mentioned:
        siblings = [
            fault for fault in siblings if _fault_subsystem(fault) in mentioned
        ]
    distinct_answers = {
        fault.get("fixed_answer", "").strip() for fault in siblings
    }
    if len(distinct_answers) > 1:
        return _clarification_result(siblings)
    return None


class FaultRouter:
    def __init__(self, fault_data_path=FAULT_DATA_FILE, embedding_model=None):
        self._fault_data_path = fault_data_path
        self.embedding_model = embedding_model
        self.reload()

    def reload(self):
        """Re-reads fault_data.json from disk and rebuilds the semantic
        index from scratch. Called at __init__ and again by the superadmin
        fault-catalog CRUD endpoints after a save, so an edit is queryable
        in the same running process -- no restart needed (contrast with
        the RAG vector DB, which does need one; see docs/ARCHITECTURE.md)."""
        with open(self._fault_data_path, "r", encoding="utf-8-sig") as f:
            self.faults = repair_structure(json.load(f))

        if not self.faults:
            print("WARNING: fault_data.json is empty -- fault router will never match.")

        for index, fault in enumerate(self.faults, start=1):
            fault["animation_trigger"] = f"fault_{index}"

        self._canonical_fault_by_answer = {}
        for fault in self.faults:
            self._canonical_fault_by_answer.setdefault(
                fault.get("fixed_answer", "").strip(), fault
            )

        missing_keywords = [f["fault_id"] for f in self.faults if not f.get("trigger_keywords")]
        if missing_keywords:
            print(f"WARNING: these faults have no trigger_keywords and will never match: {missing_keywords}")

        self._semantic_vectors = None
        self._semantic_owners = None
        if self.embedding_model is not None:
            self._build_semantic_index()
        else:
            log.info("No embedding model provided -- semantic fallback pass disabled.")

    def _build_semantic_index(self):
        """Embeds each fault's name + example_phrasings as reference sentences
        for the semantic fallback pass (see module docstring)."""
        texts = []
        owners = []
        for index, fault in enumerate(self.faults):
            references = _fault_reference_texts(fault)
            if fault.get("related_alarm"):
                references.append(fault["related_alarm"])
            subsystem = _fault_subsystem(fault)
            references.append(f"{subsystem} {fault['fault_name']}")
            for reference in references:
                texts.append(f"query: {reference}")
                owners.append(index)

        if not texts:
            return

        self._semantic_vectors = self.embedding_model.encode(
            texts, normalize_embeddings=True, show_progress_bar=False
        )
        self._semantic_owners = owners
        log.info(
            f"Built semantic fallback index: {len(texts)} reference phrasings "
            f"across {len(self.faults)} faults."
        )

    def _semantic_candidates(self, user_question):
        """Return the strongest distinct fault candidates above the floor."""
        if self._semantic_vectors is None:
            return []

        query_vector = self.embedding_model.encode(
            f"query: {user_question}", normalize_embeddings=True, show_progress_bar=False
        )
        similarities = self._semantic_vectors @ query_vector
        ranked_indexes = similarities.argsort()[::-1]
        candidates = []
        seen_owners = set()
        seen_answers = set()
        for vector_index in ranked_indexes:
            score = float(similarities[int(vector_index)])
            if score < SEMANTIC_SIMILARITY_THRESHOLD:
                break
            owner = self._semantic_owners[int(vector_index)]
            if owner in seen_owners:
                continue
            seen_owners.add(owner)
            fault = self.faults[owner]
            answer_key = fault.get("fixed_answer", "").strip()
            # The source catalogue contains a few duplicate rows with
            # different IDs but identical procedures. Presenting both to the
            # selector creates artificial ambiguity without changing output.
            if answer_key in seen_answers:
                continue
            seen_answers.add(answer_key)
            fault = self._canonical_fault_by_answer.get(answer_key, fault)
            candidates.append((fault, score))
            if len(candidates) >= SEMANTIC_CANDIDATE_LIMIT:
                break
        if candidates:
            log.info(
                "Semantic fault shortlist: %s",
                ", ".join(
                    f"{fault['fault_id']}={score:.3f}" for fault, score in candidates
                ),
            )
        return candidates

    def _semantic_match(self, user_question):
        """Compatibility helper returning only the top semantic candidate."""
        candidates = self._semantic_candidates(user_question)
        return candidates[0][0] if candidates else None

    def match(self, user_question):
        """Returns the matched fault dict if a keyword rule (or, failing that,
        the semantic fallback) fires AND intent matches, else None."""
        normalized = _normalize(user_question)
        query_mode = _query_mode(user_question)

        # Information requests must never activate a fixed procedure or its
        # animation merely because they contain an exact fault name.
        if query_mode == "informational":
            log.info("Informational query bypassed fixed-fault routing: %s", user_question)
            return None

        # An EXACT match to a fault's own name or one of its listed example
        # phrasings is the strongest possible signal -- there's no ambiguity
        # left for an LLM to resolve, so skip intent verification entirely.
        # Without this, a bare "Spine Locking System Mechanism Inspection"
        # query (literally the fault's name, verbatim) was being rejected by
        # the intent classifier as "not clearly a repair request" and
        # falling through to RAG -- even though both the keyword pass and
        # the semantic fallback independently found it at a perfect 1.0
        # similarity score. Typing/saying the exact name of a fault is
        # exactly the case this whole system exists to handle.
        exact_faults = []
        for fault in self.faults:
            reference_texts = _fault_reference_texts(fault) + _fault_identifier_texts(fault)
            if any(normalized == _normalize(ref) for ref in reference_texts):
                exact_faults.append(fault)
        if exact_faults:
            distinct_answers = {fault["fixed_answer"].strip() for fault in exact_faults}
            mentioned = _mentioned_subsystems(normalized, exact_faults)
            if mentioned:
                exact_faults = [
                    fault for fault in exact_faults if _fault_subsystem(fault) in mentioned
                ]
                distinct_answers = {fault["fixed_answer"].strip() for fault in exact_faults}
            if len(distinct_answers) > 1:
                return _clarification_result(exact_faults)
            fault = exact_faults[0]
            return {
                "matched": True,
                "fault_id": fault["fault_id"],
                "fault_name": fault["fault_name"],
                "fixed_answer": fault["fixed_answer"],
                "fixed_answer_hi": fault.get("fixed_answer_hi"),
                "animation_trigger": fault["animation_trigger"],
                "related_alarm": fault.get("related_alarm", ""),
                "matched_keyword": "<exact name match>",
            }

        # Treat a full fault name or automatically generated acronym/task
        # alias inside a natural sentence as a direct selection. For example,
        # both "Cleaning of Air Filters for EC" and "please perform TXPS
        # replacement" are resolved without maintaining hand-written query
        # templates for every fault.
        padded_question = f" {normalized} "
        named_matches = []
        for fault in self.faults:
            matching_references = [
                _normalize(reference)
                for reference in _fault_reference_texts(fault) + _fault_identifier_texts(fault)
                if f" {_normalize(reference)} " in padded_question
            ]
            if matching_references:
                named_matches.append((fault, max(map(len, matching_references))))
        if named_matches:
            longest_name = max(length for _, length in named_matches)
            named_faults = [
                fault for fault, length in named_matches if length == longest_name
            ]
            mentioned = _mentioned_subsystems(normalized, self.faults)
            if mentioned:
                named_faults = [
                    fault for fault in named_faults if _fault_subsystem(fault) in mentioned
                ]
            distinct_answers = {fault["fixed_answer"].strip() for fault in named_faults}
            if len(distinct_answers) > 1:
                return _clarification_result(named_faults)
            if named_faults:
                fault = named_faults[0]
                return {
                    "matched": True,
                    "fault_id": fault["fault_id"],
                    "fault_name": fault["fault_name"],
                    "fixed_answer": fault["fixed_answer"],
                    "fixed_answer_hi": fault.get("fixed_answer_hi"),
                    "animation_trigger": fault["animation_trigger"],
                    "related_alarm": fault.get("related_alarm", ""),
                    "matched_keyword": "<qualified exact name match>",
                }

        # Collect every fault with at least one matching keyword entry,
        # instead of returning on the first hit -- a generic keyword (e.g.
        # "air+filters") can match many faults, and file order alone
        # shouldn't decide the winner over a fault whose subsystem is
        # explicitly named in the question (e.g. "TCU rack air filters").
        candidates = []
        for fault in self.faults:
            for entry in fault.get("trigger_keywords", []):
                if _entry_matches(normalized, entry):
                    candidates.append((fault, entry))
                    break  # one matching entry is enough to shortlist this fault

        if candidates:
            # An exact full-phrase match (no "+") is a far stronger signal
            # than a generic "+"-joined word combo -- e.g. a question that
            # verbatim matches one fault's full name shouldn't lose to a
            # different fault matched only because it shares two common
            # words like "power"+"supply". Prefer exact matches when any
            # exist, before falling back to file order.
            exact_matches = [(fault, entry) for fault, entry in candidates if "+" not in entry]
            if exact_matches:
                candidates = exact_matches

            subsystem_matches = [
                (fault, entry) for fault, entry in candidates
                if _fault_subsystem(fault) and _keyword_present(
                    normalized, _fault_subsystem(fault).lower()
                )
            ]
            if subsystem_matches:
                # At least one candidate's own subsystem was explicitly named
                # in the question -- that's a much stronger signal than an
                # unlabeled generic keyword match, so narrow to it rather than
                # relying on file order. (Was "== 1" -- but a fault can have
                # more than one matching candidate for its own subsystem, e.g.
                # duplicate fault_data.json rows with the same name under
                # different IDs; requiring exactly one meant that case fell
                # through to file order across ALL candidates, including
                # unrelated subsystems, instead of narrowing at all -- which
                # is exactly how "how to fix TCU air filters" ended up
                # matching EC's generic "air+filters" keyword instead of
                # TCU's own entry.)
                candidates = subsystem_matches
            elif not subsystem_matches:
                # None of the current candidates belong to a subsystem named
                # in the question -- check whether a DIFFERENT subsystem was
                # named instead. This catches a real, confirmed bug: a short
                # fault name like EC's "Cleaning of Air Filters" generates a
                # bare "air+filters" keyword with no subsystem tag (its own
                # name has no other distinctive words left after stripping
                # stop words), while a longer name like TCU's "Cleaning /
                # Checking of TCU Rack, Blowers and Air Filters" never
                # generates that same bare keyword. Result: "how to fix TCU
                # air filters" matched EC's keyword, TCU's own entry was
                # never even a candidate, and the explicit "TCU" in the
                # question was silently ignored. Better to fall through to
                # semantic fallback / general RAG -- which can still find
                # TCU's real content -- than to confidently return a
                # different subsystem's fixed procedure.
                candidate_subsystems = {
                    _fault_subsystem(fault).lower()
                    for fault, _entry in candidates
                    if _fault_subsystem(fault)
                }
                mentioned_subsystems = {
                    sub for sub in {
                        _fault_subsystem(fault).lower()
                        for fault in self.faults
                        if _fault_subsystem(fault)
                    }
                    if _keyword_present(normalized, sub)
                }
                if mentioned_subsystems and not (candidate_subsystems & mentioned_subsystems):
                    log.info(
                        f"Question names subsystem(s) {mentioned_subsystems} but all keyword "
                        f"candidates are {candidate_subsystems} -- discarding to avoid a wrong-"
                        f"subsystem match."
                    )
                    candidates = []

            if candidates:
                # Prefer the most descriptive matched rule. This prevents
                # malformed/generic entries such as "ups+ups" from competing
                # with the relevant "air+filters" rule merely because UPS was
                # named in the question.
                def rule_specificity(item):
                    return len({
                        _normalize(part.strip())
                        for part in item[1].split("+")
                        if _normalize(part.strip())
                    })

                best_specificity = max(rule_specificity(item) for item in candidates)
                candidates = [
                    item for item in candidates
                    if rule_specificity(item) == best_specificity
                ]

            distinct_candidate_answers = {
                fault["fixed_answer"].strip() for fault, _ in candidates
            }
            if len(distinct_candidate_answers) > 1:
                ambiguous_faults = [fault for fault, _ in candidates]
                ambiguous_subsystems = {
                    _fault_subsystem(fault) for fault in ambiguous_faults
                }
                if len(ambiguous_subsystems) > 1:
                    return _clarification_result(ambiguous_faults)
                # A subsystem choice cannot resolve multiple procedures that
                # all belong to the same subsystem.  This is normally a broad
                # informational query, so let general RAG answer it instead of
                # returning a one-button clarification loop.
                log.info(
                    "Multiple fault procedures matched within subsystem %s; "
                    "falling through to general RAG.",
                    next(iter(ambiguous_subsystems)),
                )
                return None

            # A broad generated rule such as ``dry+air`` can be the only
            # lexical hit while still naming the wrong fault. If semantic
            # evidence strongly and unambiguously favors a different
            # procedure, let it override only these "+" combination rules.
            # Literal phrase and exact-name matches have already been handled
            # above and are never overridden here.
            if (
                candidates
                and query_mode == "corrective"
                and all("+" in entry for _, entry in candidates)
                and self._semantic_vectors is not None
            ):
                semantic_options = self._semantic_candidates(user_question)
                mentioned = _mentioned_subsystems(normalized, self.faults)
                if mentioned:
                    semantic_options = [
                        (fault, score) for fault, score in semantic_options
                        if _fault_subsystem(fault) in mentioned
                    ]
                if semantic_options:
                    semantic_fault, semantic_score = semantic_options[0]
                    runner_up = (
                        semantic_options[1][1] if len(semantic_options) > 1 else None
                    )
                    decisive = (
                        semantic_score >= SEMANTIC_AUTO_ACCEPT_THRESHOLD
                        and (
                            runner_up is None
                            or semantic_score - runner_up >= SEMANTIC_AUTO_ACCEPT_MARGIN
                        )
                    )
                    keyword_answers = {
                        fault["fixed_answer"].strip() for fault, _ in candidates
                    }
                    if decisive and semantic_fault["fixed_answer"].strip() not in keyword_answers:
                        log.info(
                            "Decisive semantic match %s overrode broad keyword rule(s) %s.",
                            semantic_fault["fault_id"],
                            [entry for _, entry in candidates],
                        )
                        clarification = _semantic_clarification(
                            semantic_fault, normalized, self.faults
                        )
                        if clarification:
                            return clarification
                        return {
                            "matched": True,
                            "fault_id": semantic_fault["fault_id"],
                            "fault_name": semantic_fault["fault_name"],
                            "fixed_answer": semantic_fault["fixed_answer"],
                            "fixed_answer_hi": semantic_fault.get("fixed_answer_hi"),
                            "animation_trigger": semantic_fault["animation_trigger"],
                            "related_alarm": semantic_fault.get("related_alarm", ""),
                            "matched_keyword": "<semantic override of broad keyword>",
                        }

            for fault, entry in candidates:
                if _llm_verify_intent(user_question, fault["fault_name"]):
                    return {
                        "matched": True,
                        "fault_id": fault["fault_id"],
                        "fault_name": fault["fault_name"],
                        "fixed_answer": fault["fixed_answer"],
                        "fixed_answer_hi": fault.get("fixed_answer_hi"),
                        "animation_trigger": fault["animation_trigger"],
                        "related_alarm": fault.get("related_alarm", ""),
                        "matched_keyword": entry,
                    }
                else:
                    log.info(f"LLM rejected intent for '{fault['fault_name']}' on query '{user_question}'")
                    # If LLM rejects, we continue checking other candidates or eventually return None (RAG)

        # No keyword rule fired. Natural symptom/corrective questions use a
        # semantic shortlist and one constrained LLM selection instead of a
        # brittle predefined-phrase requirement.
        semantic_candidates = self._semantic_candidates(user_question)
        mentioned = _mentioned_subsystems(normalized, self.faults)
        if mentioned:
            semantic_candidates = [
                (fault, score) for fault, score in semantic_candidates
                if _fault_subsystem(fault) in mentioned
            ]
        candidate = None
        if semantic_candidates and query_mode == "corrective":
            top_fault, top_score = semantic_candidates[0]
            runner_up_score = (
                semantic_candidates[1][1] if len(semantic_candidates) > 1 else None
            )
            decisive_margin = (
                runner_up_score is None
                or top_score - runner_up_score >= SEMANTIC_AUTO_ACCEPT_MARGIN
            )
            if top_score >= SEMANTIC_AUTO_ACCEPT_THRESHOLD and decisive_margin:
                candidate = top_fault
                log.info(
                    "Accepted decisive semantic fault match %s (score=%.3f, runner_up=%s).",
                    top_fault["fault_id"],
                    top_score,
                    f"{runner_up_score:.3f}" if runner_up_score is not None else "none",
                )
            else:
                candidate = _llm_select_fault(user_question, semantic_candidates)
        if candidate:
            clarification = _semantic_clarification(
                candidate, normalized, self.faults
            )
            if clarification:
                return clarification
            return {
                "matched": True,
                "fault_id": candidate["fault_id"],
                "fault_name": candidate["fault_name"],
                "fixed_answer": candidate["fixed_answer"],
                "fixed_answer_hi": candidate.get("fixed_answer_hi"),
                "animation_trigger": candidate["animation_trigger"],
                "related_alarm": candidate.get("related_alarm", ""),
                "matched_keyword": "<semantic fallback>",
            }
        return None


def _interactive_test():
    print("Loading embedding model for semantic fallback (BAAI/bge-base-en-v1.5)...")
    from sentence_transformers import SentenceTransformer
    embedding_model = SentenceTransformer("BAAI/bge-base-en-v1.5")

    print("Loading fault router (keyword matching + semantic fallback)...")
    router = FaultRouter(embedding_model=embedding_model)
    print(f"Loaded {len(router.faults)} fault(s). Type a question to test (or 'quit').\n")

    while True:
        q = input("Question: ").strip()
        if q.lower() in ("quit", "exit"):
            break
        if not q:
            continue

        result = router.match(q)
        if result:
            print(f"\n  MATCHED -> {result['fault_name']}")
            print(f"  Matched keyword rule: \"{result['matched_keyword']}\"")
            print(f"  Animation trigger: {result['animation_trigger']}")
            print(f"  Fixed answer:\n{result['fixed_answer']}\n")
        else:
            print("\n  NO MATCH -> would fall through to general RAG\n")


if __name__ == "__main__":
    _interactive_test()
