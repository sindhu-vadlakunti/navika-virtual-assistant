"""
Short-term, in-process conversation memory for follow-up questions.
---------------------------------------------------------------------

NAVIKA answers every question fresh by default -- there is no session concept
in handle_question(). That is correct for the overwhelming majority of
traffic (unrelated questions from different people/screens sharing a
username), but it means a genuine follow-up in the *same* conversation --
"And where is it located?" right after "What is TCU?", or "Step 2 dobara
batao" mid-procedure -- gets answered with no idea what "it"/"step 2" refers
to.

This module is a small, bounded, TTL'd store keyed by an opaque
`conversation_id` the caller controls:
  - The web/Quest chat (rag_server.py's /ask, /ask_audio, /rag/query) mints
    one per browser tab / chat session and resends it on every request.
  - The Unity Visual Guide flow reuses `visual_guide_session_id` as the key
    directly -- that id is already minted fresh per guide walkthrough
    (visual_guide_service.start_session/start_ad_hoc_session), already sent
    on every query, and already scoped to exactly one fault procedure, so it
    is a naturally-correct conversation boundary with no extra wiring.

Memory is intentionally shallow (a handful of recent turns, tens of minutes)
and additive: it only ever adds optional context to the LLM prompt and one
extra fault-routing retry attempt. Nothing here changes behavior when no
conversation_id is supplied, so every existing caller keeps working exactly
as before until it opts in.
"""

import threading
import time

import settings_store

_lock = threading.Lock()
_store = {}  # key -> {"turns": [ {question, answer, language, fault_id} ], "updated_at": float}

# Hard ceiling independent of TTL, so a flood of one-off conversation_ids
# (or a caller that forgets to reuse its id) cannot grow this unboundedly
# between prune passes.
_MAX_KEYS = 2000


def _ttl_seconds():
    minutes = settings_store.get("conversation_memory_ttl_minutes")
    try:
        minutes = float(minutes)
    except (TypeError, ValueError):
        minutes = 20
    return max(60, minutes * 60)


def _max_turns():
    turns = settings_store.get("conversation_memory_max_turns")
    try:
        turns = int(turns)
    except (TypeError, ValueError):
        turns = 4
    return max(1, turns)


def _enabled():
    return bool(settings_store.get("feature_conversation_memory"))


def _prune_locked(now):
    ttl = _ttl_seconds()
    expired = [key for key, entry in _store.items() if now - entry["updated_at"] > ttl]
    for key in expired:
        del _store[key]

    overflow = len(_store) - _MAX_KEYS
    if overflow > 0:
        oldest = sorted(_store.items(), key=lambda item: item[1]["updated_at"])[:overflow]
        for key, _entry in oldest:
            del _store[key]


def remember(key, question, answer, language=None, fault_id=None):
    """Records one turn. No-ops silently on a missing key/text or when the
    feature is turned off, so call sites never need to guard this
    themselves."""
    if not _enabled() or not key or not question or not answer:
        return

    now = time.time()
    with _lock:
        _prune_locked(now)
        entry = _store.setdefault(key, {"turns": [], "updated_at": now})
        entry["turns"].append({
            "question": str(question).strip(),
            "answer": str(answer).strip(),
            "language": language,
            "fault_id": fault_id,
        })
        entry["turns"] = entry["turns"][-_max_turns():]
        entry["updated_at"] = now


def recent_turns(key, limit=None):
    """Most recent turns for `key`, oldest first. Empty list when there is
    no history, the key has expired, or the feature is off."""
    if not _enabled() or not key:
        return []

    now = time.time()
    with _lock:
        _prune_locked(now)
        entry = _store.get(key)
        if not entry:
            return []
        turns = list(entry["turns"])
    return turns[-limit:] if limit else turns


def last_fault_id(key):
    """The most recent fixed-fault this conversation resolved to, if any --
    used to give a bare follow-up ("Step 2 dobara batao") one more routing
    attempt against the fault the conversation was already on."""
    for turn in reversed(recent_turns(key)):
        if turn.get("fault_id"):
            return turn["fault_id"]
    return None


def context_block(key, max_turns=2):
    """Recent turns formatted for prompt injection, or "" when there is
    nothing to add -- callers can always concatenate this directly."""
    turns = recent_turns(key, limit=max_turns)
    if not turns:
        return ""
    return "\n\n".join(f"Q: {turn['question']}\nA: {turn['answer']}" for turn in turns)


def clear(key):
    """Drops one conversation's history immediately (e.g. an explicit
    'new conversation' action)."""
    if not key:
        return
    with _lock:
        _store.pop(key, None)


def restore(key, turns):
    """Replace bounded context from authorized durable history."""
    if not _enabled() or not key:
        return
    with _lock:
        _prune_locked(time.time())
        _store[key] = {"turns": list(turns[-_max_turns():]), "updated_at": time.time()}
