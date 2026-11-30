"""
Hindi Transliteration for TTS
-------------------------------
This app's Hindi answers are Romanized (Latin-script) Hinglish, heavily
code-mixed with English equipment/technical terms (FSU, SCG, PCR, BITE,
"process", "signal", "responsible", ...). Feeding that raw Latin text to
the TTS engine makes it read everything -- Hindi words included -- with
English phonemization, since there's no script signal to trigger Hindi
pronunciation rules.

transliterate_for_speech() is the primary entry point: it asks the local
LLM (the same Ollama model already used for translation/generation) to
convert all Romanized Hindi in the answer to Devanagari while preserving
English and technical terms. Hindi voices pronounce this substantially
more reliably than a partial, fixed word-list conversion.

transliterate_known_words() is the fallback, used only if that LLM call
fails (e.g. Ollama unreachable): it transliterates a curated list of
common Hindi grammar/connector words and verb forms to Devanagari, word by
word, leaving anything not in the list (technical terms, names, typos,
rare words) untouched in Latin script -- an earlier dependency-light,
fully-offline transliteration model (ai4bharat/IndicXlit, via fairseq)
failed to build on this platform, which is why this curated list exists
as a safety net rather than the primary mechanism.
"""

import logging
import re

import requests

from runtime_config import OLLAMA_GENERATE_URL, OLLAMA_MODEL

try:
    from spellchecker import SpellChecker
except ImportError:  # Optional quality helper; TTS must still work offline without it.
    SpellChecker = None

log = logging.getLogger("hindi_transliteration")

# Used only to tell "a real English word the LLM shouldn't have transliterated"
# (e.g. "reliability", "adverse") apart from "a genuine Hindi/Romanized word
# our small curated dictionary doesn't cover" (e.g. "lekar", "isse") -- both
# look identical (Latin in the source, Devanagari in the LLM's output, not in
# either curated word list), but need opposite handling. See
# _patch_bad_transliteration. Loaded once at import time (loading its word
# frequency dictionary has a small one-time cost).
_ENGLISH_SPELLCHECKER = SpellChecker() if SpellChecker is not None else None

OLLAMA_URL = OLLAMA_GENERATE_URL
MODEL_NAME = OLLAMA_MODEL

# Lowercase Romanized word -> Devanagari. Deliberately does not attempt
# full grammatical coverage (verb tense/number/gender explosion is huge);
# covers the highest-frequency forms actually likely to appear in short,
# procedural maintenance-assistant answers. Extend as gaps are found.
HINDI_WORD_MAP = {
    # Pronouns / question words
    # NOTE: "main" (Hindi "I") is deliberately NOT mapped -- "main" is an
    # extremely common ENGLISH word in this domain ("main power", "main
    # cabinet", "main unit"), far more likely here than first-person Hindi
    # "main". Mapping it would corrupt ordinary English technical phrases.
    "hum": "हम", "tum": "तुम", "aap": "आप",
    "yeh": "यह", "ye": "ये", "woh": "वह", "wo": "वो", "yah": "यह", "vah": "वह",
    "iska": "इसका", "iski": "इसकी", "iske": "इसके",
    "uska": "उसका", "uski": "उसकी", "uske": "उसके",
    "inka": "इनका", "unka": "उनका",
    "ismein": "इसमें", "usmein": "उसमें",
    "yahan": "यहाँ", "wahan": "वहाँ",
    "kaun": "कौन", "kya": "क्या", "kaise": "कैसे", "kab": "कब",
    "kahan": "कहाँ", "kyun": "क्यों", "kyon": "क्यों",
    "kitna": "कितना", "kitne": "कितने", "kitni": "कितनी",
    "jo": "जो", "koi": "कोई", "kuch": "कुछ", "sab": "सब", "sabhi": "सभी", "har": "हर",

    # Postpositions
    "ka": "का", "ki": "की", "ke": "के", "ko": "को", "se": "से",
    "mein": "में", "par": "पर", "tak": "तक", "liye": "लिए",
    "wala": "वाला", "wali": "वाली", "wale": "वाले",
    "bina": "बिना", "dwara": "द्वारा", "taraf": "तरफ़",
    "upar": "ऊपर", "neeche": "नीचे", "andar": "अंदर", "bahar": "बाहर",
    "pehle": "पहले", "baad": "बाद", "samay": "समय", "waqt": "वक़्त",

    # Conjunctions / adverbs
    # NOTE: "to" (Hindi "then/so") is deliberately NOT mapped -- "to" is an
    # extremely common ENGLISH preposition in instructional text ("go to
    # the panel", "refer to the manual"), far more likely here than the
    # Hindi conjunction. Same reasoning as "main" above.
    "aur": "और", "ya": "या", "lekin": "लेकिन", "kyunki": "क्योंकि",
    "isliye": "इसलिए", "agar": "अगर", "phir": "फिर", "fir": "फिर",
    "taki": "ताकि", "jabki": "जबकि", "warna": "वरना",
    "bhi": "भी", "hi": "ही", "abhi": "अभी", "turant": "तुरंत", "dobara": "दोबारा",
    "nahi": "नहीं", "nahin": "नहीं", "haan": "हाँ", "na": "ना",
    "toh": "तो", "tab": "तब", "ab": "अब",

    # "hona" (to be)
    # NOTE: "the" (Hindi plural-past "were") is deliberately NOT mapped --
    # "the" is the single most common word in English and appears
    # constantly in code-mixed technical phrases ("the SCG cabinet").
    "hai": "है", "hain": "हैं", "tha": "था", "thi": "थी",
    "ho": "हो", "hoga": "होगा", "hogi": "होगी", "honge": "होंगे",
    "hona": "होना", "hota": "होता", "hoti": "होती", "hote": "होते", "hone": "होने",
    "hua": "हुआ", "hui": "हुई", "hue": "हुए",
    "hojata": "हो जाता", "hojati": "हो जाती", "hojate": "हो जाते",
    "raha": "रहा", "rahi": "रही", "rahe": "रहे", "rha": "रहा", "rhi": "रही",

    # "karna" (to do)
    "karna": "करना", "karta": "करता", "karti": "करती", "karte": "करते", "karne": "करने",
    "kiya": "किया", "karo": "करो", "karein": "करें", "karen": "करें", "kare": "करे",
    "kijiye": "कीजिए", "karke": "करके", "kar": "कर",
    "dekhen": "देखें", "dekhein": "देखें", "dekho": "देखो",

    # "jana" (to go)
    "jana": "जाना", "jata": "जाता", "jati": "जाती", "jate": "जाते", "jane": "जाने",
    "gaya": "गया", "gayi": "गई", "gaye": "गए", "diye": "दिए", "jakar": "जाकर",

    # "dena" (to give)
    "dena": "देना", "deta": "देता", "deti": "देती", "dete": "देते", "dene": "देने",
    "diya": "दिया", "di": "दी", "de": "दे",
    "dein": "दें", "dijiye": "दीजिए", "batao": "बताओ", "bataiye": "बताइए",

    # "lena" (to take)
    "lena": "लेना", "leta": "लेता", "leti": "लेती", "lete": "लेते", "lene": "लेने",
    "liya": "लिया",
    "nikal": "निकाल", "nikalein": "निकालें", "nikalte": "निकलते",
    "daal": "डाल", "dalein": "डालें",

    # "aana" (to come)
    "aana": "आना", "aata": "आता", "aati": "आती", "aate": "आते", "aane": "आने",
    "aaya": "आया", "aayi": "आई",

    # "milna" (to get/be found)
    "milna": "मिलना", "milta": "मिलता", "milti": "मिलती", "milte": "मिलते",
    "milne": "मिलने", "mila": "मिला",

    # "sakna" (can/be able)
    "sakta": "सकता", "sakti": "सकती", "sakte": "सकते",

    "chahiye": "चाहिए", "zaroorat": "ज़रूरत", "zaroori": "ज़रूरी",

    # Common adjectives
    "acha": "अच्छा", "accha": "अच्छा", "bura": "बुरा", "bada": "बड़ा", "badi": "बड़ी",
    "chota": "छोटा", "choti": "छोटी", "naya": "नया", "nayi": "नई",
    "purana": "पुराना", "purani": "पुरानी", "saaf": "साफ़", "ganda": "गंदा",
    "sahi": "सही", "galat": "ग़लत", "theek": "ठीक", "thik": "ठीक", "kharab": "ख़राब",
    "kharabi": "ख़राबी", "vifalta": "विफलता", "dhyan": "ध्यान", "tabdil": "तब्दील",

    # Common nouns (domain-adjacent, non-technical)
    "maqsad": "मक़सद", "istemal": "इस्तेमाल", "upyog": "उपयोग", "madad": "मदद",
    "samasya": "समस्या", "dikkat": "दिक्कत", "jaankari": "जानकारी", "jankari": "जानकारी",
    "sambandhit": "संबंधित", "upalabdh": "उपलब्ध", "gyaan": "ज्ञान", "aadhar": "आधार",
    "kaam": "काम", "jagah": "जगह", "baar": "बार", "cheez": "चीज़",

    # Fallback-message vocabulary (see generation.py FALLBACK_MESSAGES["hi"])
    "maaf": "माफ़", "jawaab": "जवाब", "tarike": "तरीके", "tarika": "तरीका",
    "taiyar": "तैयार", "takniki": "तकनीकी", "kripya": "कृपया",
    "prashn": "प्रश्न", "poochein": "पूछें", "prayaas": "प्रयास",
}

_WORD_RE = re.compile(r"[A-Za-z']+|[^A-Za-z']+")
_ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9/-]{1,}\b")

# Devanagari codepoint directly touching a Latin letter, no space between --
# e.g. "सपPLY" (a mangled "supply") -- means the LLM merged an
# English word into its Hindi transliteration instead of leaving it alone.
# Speaking a token like that produces an unpronounceable, glitchy-sounding
# half-transliterated word, so any such output is treated as corrupted and
# discarded in favor of the safe dictionary-only fallback.
_GLUED_SCRIPT_MIX_RE = re.compile(r"[ऀ-ॿ][A-Za-z]|[A-Za-z][ऀ-ॿ]")
_DEVANAGARI_CHAR_RE = re.compile(r"[ऀ-ॿ]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_PUNCT_STRIP_RE = re.compile(r"^\W+|\W+$")

# Common English-origin words actually said in Devanagari as part of everyday
# spoken Hinglish -- verified as correct, natural-sounding conversions in
# testing (e.g. "supply" -> "सप्लाई", "antenna" -> "एन्टीना"). Anything the
# LLM transliterates that ISN'T on this list gets reverted back to Latin
# script (see _patch_bad_transliteration) -- testing found the LLM cannot be
# trusted to reliably distinguish these from formal/technical vocabulary
# (e.g. "reliability", "atmospheric", "conditions") that a real Hindi speaker
# would just say in English, even when the prompt explicitly lists those
# exact words as examples not to touch. Extend this list as more good,
# natural conversions are confirmed by listening.
KNOWN_ENGLISH_LOANWORDS = {
    "system", "supply", "antenna", "cabinet", "connect", "restart",
    "check", "signal", "process", "control", "unit", "module", "panel",
    "cable", "power", "switch", "monitor", "display", "function",
    "operation", "responsible",
}


def _has_glued_script_mix(text):
    return bool(_GLUED_SCRIPT_MIX_RE.search(text))


def _protect_acronyms(text):
    """Replace uppercase codes with protected markers before transliteration."""
    protected = {}

    def replace(match):
        sentinel = f"XQZKEEP{len(protected)}XQZ"
        protected[sentinel] = match.group(0)
        return sentinel

    return _ACRONYM_RE.sub(replace, text), protected


def _patch_bad_transliteration(converted, partially_converted):
    """Repairs a bad LLM transliteration by replacing only the specific
    word(s) that went wrong with the corresponding word from the safe
    dictionary-only fallback, instead of discarding the entire LLM result.
    Catches two distinct failure modes seen in testing:

    1. Glued script mix -- the LLM merges Devanagari onto part of an English
       word instead of leaving it alone (e.g. "supply" -> "सपPLY"). Speaking
       that produces an unpronounceable, glitchy-sounding half-word.
    2. Over-transliteration -- the LLM converts a word the dictionary pass
       didn't recognize (so it's presumably not genuinely-spoken Hindi) into
       Devanagari anyway, and that word isn't on the KNOWN_ENGLISH_LOANWORDS
       allow-list (e.g. "reliability" -> "रिलिबलिटी", "adverse" -> "एडवर्स").
       A real Hindi speaker would just say these in English; testing found
       the LLM invents plausible-looking but wrong Devanagari for them even
       when the prompt explicitly names those exact words as exceptions.

    The full-discard approach used previously (for failure mode 1) fixed the
    corruption but introduced a worse regression: the dictionary-only
    fallback leaves many more English words scattered in Latin script
    (anything outside its curated list), each becoming a separate SAPI
    <lang> switch -- testing found this produced a word-by-word "reading"
    cadence with an audible gap at every switch, rather than natural flowing
    speech. Patching just the bad word(s) preserves the LLM's fuller,
    smoother conversion everywhere else.

    Falls back to discarding the whole LLM result (returns None) only if the
    two texts don't have the same word count to align against -- e.g. if the
    LLM also dropped/added a word, position-based patching isn't safe."""
    converted_words = converted.split()
    fallback_words = partially_converted.split()
    if len(converted_words) != len(fallback_words):
        return None

    patched_count = 0
    for i, word in enumerate(converted_words):
        original = fallback_words[i]
        if _has_glued_script_mix(word):
            converted_words[i] = original
            patched_count += 1
            continue

        is_fully_devanagari = _DEVANAGARI_CHAR_RE.search(word) and not _LATIN_CHAR_RE.search(word)
        original_was_latin = bool(original) and not _DEVANAGARI_CHAR_RE.search(original)
        if is_fully_devanagari and original_was_latin:
            stripped = _PUNCT_STRIP_RE.sub("", original).lower()
            # Only revert if it's a real English word (e.g. "reliability",
            # "adverse") the LLM shouldn't have touched -- NOT if it's simply
            # absent from KNOWN_ENGLISH_LOANWORDS, since that would also
            # catch genuine Hindi/Romanized words our small curated
            # dictionary doesn't cover (e.g. "lekar", "isse") and wrongly
            # revert those back to Latin, undoing a correct conversion.
            if (
                stripped
                and stripped not in KNOWN_ENGLISH_LOANWORDS
                and _ENGLISH_SPELLCHECKER is not None
                and stripped in _ENGLISH_SPELLCHECKER
            ):
                converted_words[i] = original
                patched_count += 1

    if patched_count:
        log.warning(
            "LLM transliteration needed correction in %d place(s) (glued "
            "script mix or an unlisted word transliterated that should "
            "have stayed English); patched with the dictionary fallback "
            "for just those words instead of discarding the whole "
            "conversion.",
            patched_count,
        )
    return " ".join(converted_words)


def transliterate_known_words(text):
    """Replaces recognized Hindi words with Devanagari, word by word.
    Unrecognized words (technical terms, acronyms, names, typos) are left
    untouched in Latin script -- purely additive, never a regression.

    Used only as the fallback for transliterate_for_speech() below, when
    the LLM-based full transliteration is unavailable -- any Hindi
    vocabulary outside this curated list stays in Latin script and gets
    read with English phonemization, which is noticeably less clear."""
    pieces = _WORD_RE.findall(text)
    out = []
    for piece in pieces:
        if piece.isalpha() and piece.isascii():
            devanagari = HINDI_WORD_MAP.get(piece.lower())
            out.append(devanagari if devanagari else piece)
        else:
            out.append(piece)
    return "".join(out)


def transliterate_for_speech_fast(text):
    """Deterministic transliteration for latency-sensitive offline TTS.

    This path never calls Ollama. It converts the curated Hindi/Hinglish
    vocabulary and leaves acronyms plus technical English untouched.
    """
    return transliterate_known_words(text)


def transliterate_for_speech(text):
    """Converts Romanized Hindi/Hinglish text to full Devanagari script for
    TTS. The curated dictionary (transliterate_known_words) runs first, so
    its vetted, guaranteed-correct conversions win for common words; the
    local LLM is then asked to convert only whatever Latin-script Hindi
    remains, leaving the already-Devanagari words and English technical
    terms/acronyms untouched. Left to convert everything itself, the LLM
    occasionally mistransliterates a word it would otherwise get right via
    the dictionary (e.g. "kharab" -> "कहरबा" instead of "ख़राब") -- doing
    the dictionary pass first avoids that for the words it covers.

    Falls back to the dictionary-only result on any LLM failure, so TTS
    never breaks outright -- it just reverts to the older, less complete
    conversion for that one request."""
    protected_text, protected_acronyms = _protect_acronyms(text)
    partially_converted = transliterate_known_words(protected_text)

    prompt = f"""Convert the following text to Devanagari script, for text-to-speech.

Rules:
- Tokens shaped like XQZKEEP0XQZ are protected placeholders. Copy every such token EXACTLY; never alter it.
- Some Hindi words are already in Devanagari script -- leave those exactly as they are.
- Convert every remaining Hindi word written in Roman/Latin letters into Devanagari script.
- Only convert a word if it is genuinely Hindi. Common everyday loanwords that Indian Hindi speakers
  actually say out loud in casual speech (e.g. "system" -> "सिस्टम", "supply" -> "सप्लाई",
  "antenna" -> "एन्टीना", "cabinet", "check", "connect", "restart", "signal") may be converted to their
  natural Devanagari spelling, since that is how they are genuinely pronounced.
- Formal, technical, or literary English vocabulary that a maintenance document would write but a
  spoken Hindi sentence would NOT phoneticize -- e.g. "adverse", "atmospheric", "reliability",
  "robustness", "superior", "sufficient", "primarily", "subsequently", "conditions", "detection" --
  must be left EXACTLY as written in Latin letters. If you are not confident a word is genuinely
  spoken as Hindi, leave it in Latin -- do not guess or invent a Devanagari spelling for it.
- Keep technical terms, equipment names, acronyms, and fault/component codes EXACTLY as written in Latin letters (e.g. Knowledge base, specific steps, general health, contact, debugging, troubleshooting, FSU, RFOU, BITE, PCR, GPB, MCCB).
- This is script conversion only, NOT translation. Never replace an English word with a Hindi equivalent; for example, keep "Knowledge base" and do not write "Gyaan base" or its Devanagari equivalent.
- Do not change the meaning, or add or remove any words.
- Reply with ONLY the converted text -- no explanation, no quotes.

TEXT: {partially_converted}

CONVERTED:"""

    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.0, "num_predict": 400},
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=20)
        resp.raise_for_status()
        converted = resp.json().get("response", "").strip().strip('"_*')
        if converted:
            patched = _patch_bad_transliteration(converted, partially_converted)
            if patched is None:
                log.warning(
                    "LLM transliteration word count didn't match the source "
                    "text -- discarding it and using the curated word-list "
                    "fallback instead."
                )
                converted = ""
            else:
                converted = patched
        result = converted or partially_converted
    except Exception as e:
        log.warning(f"LLM transliteration to Devanagari failed ({e}) -- using curated word-list fallback.")
        result = partially_converted

    for sentinel, acronym in protected_acronyms.items():
        result = result.replace(sentinel, acronym)
    return result
