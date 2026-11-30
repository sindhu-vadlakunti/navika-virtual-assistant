"""
Language Detection Module
--------------------------
Detects whether a question is in English, Hindi (Devanagari), or Hinglish
(Hindi written in Roman script / mixed Hindi-English), so the rest of the
pipeline can reply in the same language (generated text + TTS voice).

Fast, local checks -- no LLM call, so this adds no latency to any request:
  1. Devanagari + Latin both present -- mixed-script code-switching, e.g.
     "FSU मॉड्यूल काम नहीं कर रहा" -> hinglish.
  2. Devanagari only -- unambiguously Hindi -- unless it's not actually
     present alongside the word "hindi" (see #4 below).
  3. Hinglish marker words -- Hindi written in Roman script is very common
     in India and has no script signal, so we check for common Hindi
     function words/verbs that essentially never appear in real English
     sentences (e.g. "hai", "kharab", "kaise"). e.g. "FSU kharab ho gaya
     hai" -> hinglish.
  4. An explicit, English-phrased request for Hindi -- e.g. "explain it in
     hindi", "answer in hindi" -- forces "hi" even with no Devanagari/
     Hinglish markers. Without this, a question like that was detected as
     English, which meant HINDI_INSTRUCTION in generation.py never got
     added to the prompt -- nothing then stopped the model from answering
     in actual Devanagari script, which Unity's UI cannot render at all.
     The word "hindi" is effectively unambiguous in this domain: no
     legitimate radar-maintenance question uses it for anything other than
     requesting a Hindi answer.
"""

import json
import re
import logging
import requests
import unicodedata
from storage_resolver import path as storage_path
from pathlib import Path

from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate

from runtime_config import OLLAMA_GENERATE_URL, OLLAMA_MODEL
from generation import _has_script_corruption

log = logging.getLogger("language_detect")

OLLAMA_URL = OLLAMA_GENERATE_URL
MODEL_NAME = OLLAMA_MODEL
FAULT_DATA_FILE = storage_path('faults')

DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
DEVANAGARI_RUN_RE = re.compile(r"[ऀ-ॿ]+")
EXPLICIT_HINDI_REQUEST_RE = re.compile(r"\bhindi\b", re.IGNORECASE)

HINGLISH_MARKERS = {
    "hai", "hain", "nahi", "nahin", "kya", "kyu", "kyun", "kaise", "kaisi",
    "kaisa", "kharab", "theek", "thik", "sahi", "galat", "kripya", "kaam",
    "karo", "kijiye", "kijiyega", "chalu", "abhi", "turant",
    "matlab", "batao", "bataiye", "dikkat", "samasya", "hoga", "hogi",
    "hoti", "raha", "rahi", "rha", "rhi", "mera", "meri", "mujhe", "aap",
    "aapka", "aapko", "karna", "karein", "hua", "hui", "gaya", "gayi",
    "wala", "wali", "bilkul", "bhi", "koi", "kuch",
}
# NOTE: "band" was deliberately removed from this set (2026-07-16) -- it
# means "closed/off" in Hindi, but is also an ordinary English word, and
# this is a *radar* system where "frequency band" is core domain vocabulary
# ("L band", "S band", ...). It was causing plain English questions like
# "In which frequency band does the 3D ASR operate?" to be misdetected as
# Hinglish -- other markers ("karo", "kijiye", "chalu", etc.) still catch
# real Hindi "on/off" phrasing in the same sentence, so this loses little.

# This exact wording is a common Roman-Hindi slip in operator questions:
# "karan" means cause, while the intended system-overview question is about
# "karya" (function). Keep this correction deliberately narrow so genuine
# questions about the cause of a named fault are never rewritten.
_ASR_PRIMARY_FUNCTION_RE = re.compile(
    r"^\s*3d[\s-]*asr\s+(?:ka|kaa)\s+mukhy(?:a)?\s+"
    r"(?:karan|karya|kaam)\s+kya\s+hai\s*[?.!]*\s*$",
    re.IGNORECASE,
)


def _build_protected_terms():
    """Load domain acronyms that translation must preserve verbatim."""
    terms = {"3D ASR", "ASR"}
    try:
        with open(FAULT_DATA_FILE, "r", encoding="utf-8-sig") as f:
            faults = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        log.warning(f"Could not load technical terms from {FAULT_DATA_FILE.name}: {e}")
        return tuple(sorted(terms, key=len, reverse=True))

    for fault in faults:
        for field in ("fault_name", "subsystem", "subsystem_full", "related_alarm"):
            value = fault.get(field)
            if value:
                terms.update(re.findall(r"\b[A-Z][A-Z0-9/-]{1,9}\b", value))
    return tuple(sorted(terms, key=len, reverse=True))


_PROTECTED_TECHNICAL_TERMS = _build_protected_terms()


def _protect_technical_terms(text):
    """Replace known terms with neutral tokens before LLM translation.

    The local model previously expanded ``3d asr`` into ``3rd stage surge``.
    Placeholders prevent that semantic rewrite, including when the operator
    types an acronym in lowercase.
    """
    protected = text
    replacements = {}
    for term in _PROTECTED_TECHNICAL_TERMS:
        term_pattern = re.escape(term).replace(r"\ ", r"\s+")
        pattern = re.compile(
            rf"(?<![A-Za-z0-9]){term_pattern}(?![A-Za-z0-9])",
            re.IGNORECASE,
        )
        if not pattern.search(protected):
            continue
        token = f"TECHTERM{len(replacements)}"
        protected = pattern.sub(token, protected)
        replacements[token] = term
    return protected, replacements


def _restore_technical_terms(text, replacements):
    restored = text
    missing = []
    for token, term in replacements.items():
        pattern = re.compile(rf"\b{re.escape(token)}\b", re.IGNORECASE)
        if not pattern.search(restored):
            missing.append(term)
            continue
        restored = pattern.sub(term, restored)
    return restored, missing


def detect_language(text):
    """Returns 'hi' for Devanagari Hindi, 'hinglish' for Roman-script or
    mixed-script Hindi, 'en' for everything else (default)."""
    if not text or not text.strip():
        return "en"

    has_devanagari = bool(DEVANAGARI_RE.search(text))
    has_latin = bool(re.search(r"[A-Za-z]", text))

    if has_devanagari and has_latin:
        return "hinglish"

    if has_devanagari:
        return "hi"

    if EXPLICIT_HINDI_REQUEST_RE.search(text):
        return "hi"

    words = re.findall(r"[a-zA-Z]+", text.lower())
    if any(w in HINGLISH_MARKERS for w in words):
        return "hinglish"

    return "en"


def translate_to_english(text):
    """Translates a Hindi/Hinglish question to English, for fault routing
    only -- the keyword and semantic-embedding matching in fault_router.py
    is English-only (bge-base-en-v1.5 isn't properly multilingual), so a
    Hinglish question like "FSU kharab ho gaya hai" won't match "FSU Global
    Failure" without this bridge. Falls back to the original text on any
    failure -- routing simply won't find a fixed-fault match in that case,
    same as before this function existed."""
    if _ASR_PRIMARY_FUNCTION_RE.fullmatch(text):
        return "What is the primary function of 3D ASR?"

    protected_text, replacements = _protect_technical_terms(text)
    protected_tokens = ", ".join(replacements) or "(none)"
    prompt = f"""Translate the following maintenance question into English. It may be in Hindi, Hinglish (Hindi written in Roman letters), or already in English.
Keep technical unit names, acronyms, and fault/component codes exactly as written.
The tokens {protected_tokens} are protected technical terms. Copy every protected token exactly into the translation; never expand, translate, rename, or omit one.
Reply with ONLY the English translation, no explanation, no quotes.

TEXT: {protected_text}

ENGLISH TRANSLATION:"""

    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.0, "num_predict": 200},
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=15)
        resp.raise_for_status()
        translated = resp.json().get("response", "").strip().strip('"')
        if not translated:
            return text
        if _has_script_corruption(translated):
            # This local model occasionally "translates" into a third
            # language entirely instead of English -- observed live, e.g.
            # "टीसीयू क्या होता है?" ("What is TCU?") came back as
            # "TCU是什么？" (Chinese). Routing and retrieval are English-
            # only, so garbled non-Latin output here is worse than no
            # translation: it silently degrades fault-routing precision and
            # retrieval quality on whatever the fallback path does next.
            # Falling back to the original text isn't a full fix, but it's
            # strictly better than feeding Chinese into an English-only
            # embedding index.
            log.warning(
                "Translation produced non-English/non-Latin script (%r); using original text for routing.",
                translated[:80],
            )
            return text
        translated, missing_terms = _restore_technical_terms(translated, replacements)
        if missing_terms:
            log.warning(
                "Translation dropped protected technical term(s) %s; using original text for routing.",
                ", ".join(missing_terms),
            )
            return text
        return translated
    except Exception as e:
        log.warning(f"Translation to English failed ({e}) - using original text for routing.")
        return text


def _romanize_devanagari_fallback(text):
    """Deterministically remove Devanagari when the natural LLM rewrite fails.

    IAST is used as an intermediate because it preserves Hindi sounds.  The
    result is then converted to plain ASCII spellings suitable for the chat
    UI. Existing Latin text (especially radar acronyms) is never touched.
    """
    replacements = {
        "ā": "aa", "ī": "ee", "ū": "oo", "ṛ": "ri", "ṝ": "ri",
        "ḷ": "l", "ḹ": "l", "ṅ": "n", "ñ": "n", "ṇ": "n",
        "ṃ": "n", "ṁ": "n", "ḥ": "h", "ś": "sh", "ṣ": "sh",
        "ṭ": "t", "ḍ": "d", "~": "n",
    }

    def romanize_run(match):
        iast = transliterate(match.group(0), sanscript.DEVANAGARI, sanscript.IAST)
        roman = "".join(replacements.get(char, char) for char in iast)
        roman = "".join(
            char for char in unicodedata.normalize("NFKD", roman)
            if not unicodedata.combining(char)
        )
        # IAST writes the implicit final schwa as plain "a". Dropping only
        # that short final vowel produces familiar Hinglish forms such as
        # "din", "aaj" and "radar", while retaining explicit long "aa".
        if iast.endswith("a") and roman.endswith("a") and len(roman) > 1:
            roman = roman[:-1]
        return roman

    return DEVANAGARI_RUN_RE.sub(romanize_run, text)


def transliterate_to_hinglish(text):
    """Renders a Devanagari-script Hindi question in Romanized Hinglish.

    This is used for both generation and the displayed STT transcript. It is
    kept separate from translate_to_english() above,
    which changes the *meaning* representation to English for routing.

    Root cause this exists to fix: generate_answer() shows the model the
    original question text verbatim (so the visible question's language
    reinforces the "answer in this language" instruction) and asks for a
    Hinglish, Latin-only reply. That reliably worked for typed/spoken
    Hinglish input, which is already mostly Latin script -- but a question
    that's *entirely* Devanagari (typed in Hindi, or transcribed from
    Hindi speech) gave the model no Latin anchor at all in the visible
    conversation, and the instruction to answer in Latin script lost to
    that pure-script bias almost every time: confirmed live, every
    all-Devanagari question in a real session exhausted all 3 script-
    corruption retries and fell back to the generic apology, while a
    mixed-script Hinglish question in the same session generated cleanly
    on the first attempt. Showing the model a Hinglish rendering of the
    same question instead of the raw Devanagari removes that bias without
    changing what's being asked -- unlike translate_to_english(), this
    keeps Hindi words and grammar, it only changes the script.

    A deterministic transliterator is the final fallback, so this public
    function never returns Devanagari even if Ollama is unavailable or ignores
    the instruction."""
    if not DEVANAGARI_RE.search(text):
        return text

    safe_fallback = _romanize_devanagari_fallback(text)
    protected_text, replacements = _protect_technical_terms(text)
    protected_tokens = ", ".join(replacements) or "(none)"
    prompt = f"""Rewrite the following Hindi question in Hinglish -- that is, the exact same Hindi words and grammar, just spelled out using the Roman/English alphabet (Latin letters) instead of Devanagari script. Do NOT translate it into English; keep every Hindi word as a Hindi word, only romanized. This is the common "Hinglish typing" style, e.g. "यह काम नहीं कर रहा है" becomes "yeh kaam nahi kar raha hai".
Keep technical unit names, acronyms, and fault/component codes exactly as written.
The tokens {protected_tokens} are protected technical terms. Copy every protected token exactly into the output; never expand, translate, rename, or omit one.
Reply with ONLY the Hinglish rewrite, no explanation, no quotes, no Devanagari characters at all.

TEXT: {protected_text}

HINGLISH REWRITE:"""

    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.0, "num_predict": 200},
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=15)
        resp.raise_for_status()
        rewritten = resp.json().get("response", "").strip().strip('"')
        if not rewritten or _has_script_corruption(rewritten):
            # Empty, or the model ignored the "no Devanagari" instruction
            # (or drifted into some other non-Latin script entirely, the
            # same failure mode translate_to_english() above has to guard
            # against) -- showing that output as the "question" would
            # reproduce exactly the bias this function exists to remove.
            return safe_fallback
        rewritten, missing_terms = _restore_technical_terms(rewritten, replacements)
        if missing_terms:
            log.warning(
                "Hinglish rewrite dropped protected technical term(s) %s; using deterministic fallback.",
                ", ".join(missing_terms),
            )
            return safe_fallback
        return rewritten
    except Exception as e:
        log.warning(f"Hinglish transliteration failed ({e}) - using deterministic fallback.")
        return safe_fallback


def _interactive_test():
    while True:
        text = input("Text (or 'quit'): ").strip()
        if text.lower() in ("quit", "exit"):
            break
        print("  ->", detect_language(text))


if __name__ == "__main__":
    _interactive_test()
