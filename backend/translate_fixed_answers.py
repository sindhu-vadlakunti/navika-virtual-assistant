"""
One-time batch translation of fixed_answer -> fixed_answer_hi for every
fault in fault_data.json, using the local Ollama model.

Output is Romanized Hindi (Hindi language written in Latin/Roman letters,
i.e. "Hinglish typing" style), not Devanagari script.

Validates every translation for script corruption (this local model
occasionally injects stray Devanagari/Korean/Chinese/Cyrillic characters)
and completeness (num_predict scaled to source length; short/truncated
output is retried), retrying with higher temperature up to MAX_ATTEMPTS
before giving up on a fault.

Run once (or re-run with --force to retranslate everything). Safe to
interrupt and resume: writes fault_data.json after every fault, and skips
faults that already have fixed_answer_hi unless --force is passed.

Usage:
    python translate_fixed_answers.py
    python translate_fixed_answers.py --force
"""

import sys
import re
import json
import logging
import requests
from storage_resolver import path as storage_path
from pathlib import Path

from runtime_config import OLLAMA_GENERATE_URL, OLLAMA_MODEL

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("translate")

FAULT_DATA_FILE = storage_path('faults')
OLLAMA_URL = OLLAMA_GENERATE_URL
MODEL_NAME = OLLAMA_MODEL
MAX_ATTEMPTS = 5

TRANSLATE_PROMPT_TEMPLATE = """Translate the following radar maintenance procedure into Romanized Hindi -- that is, Hindi language and grammar, written using the Roman/English alphabet (Latin letters), NOT Devanagari script. This is the common "Hinglish typing" style, e.g. "aapka FSU kharab ho gaya hai" instead of the Devanagari equivalent.

Rules:
- Use ONLY Latin letters for the Hindi words. Do NOT use Devanagari script, or any other script (no Telugu, Chinese, Japanese, Korean, Arabic, Cyrillic, or any other writing system) anywhere in the output.
- Keep technical unit names, acronyms, and fault/component codes exactly as written (e.g. FSU, RFOU, BITE, PCR, GPB, SCG, ECBU, LOSU, MCCB, DRCU, TCU, CPR, EDR, UPS, PAU, AAG, ADPG, DAVC, EMCU) -- do not translate them.
- Keep "STEP 1", "STEP 2", "Action 1", numbered lists, and similar structural labels in the same format, just translate the text after them.
- Keep tool/product brand names exactly as written (e.g. FACOM, FLUKE, KIMBERLY CLARK).
- "clean" / "cleaning" translates to "saaf karna" (verb) or "safai" (noun).
- "failure" translates to "vifalta" or "kharabi" -- never invent unrelated words.
- "replace" translates to "badlein" / "badal dein" -- never "rakhein" (keep).
- "leakage" translates to "leakage" or "risaav" -- never "prakriti" (nature).
- Translate the ENTIRE text -- do not stop partway through a multi-step procedure.
- Output ONLY the final translation, in a single pass. Do not show your reasoning, do not write a draft and then correct it, do not add notes about technical limitations or mix-ups, and do not repeat the translation more than once.

TEXT TO TRANSLATE:
{text}

ROMANIZED HINDI TRANSLATION:"""

_DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
_HANGUL_RE = re.compile(r"[가-힣ᄀ-ᇿ㄰-㆏]")
_CJK_RE = re.compile(r"[一-鿿぀-ヿ]")
_TELUGU_RE = re.compile(r"[ఀ-౿]")
_ARABIC_RE = re.compile(r"[؀-ۿ]")
_CYRILLIC_RE = re.compile(r"[а-яА-ЯёЁ]")


def _is_valid(hindi_text, english_text):
    if (_DEVANAGARI_RE.search(hindi_text) or _HANGUL_RE.search(hindi_text)
            or _CJK_RE.search(hindi_text) or _TELUGU_RE.search(hindi_text)
            or _ARABIC_RE.search(hindi_text) or _CYRILLIC_RE.search(hindi_text)):
        return False
    if "ROMANIZED HINDI TRANSLATION" in hindi_text.upper():
        return False
    if not english_text:
        return True
    ratio = len(hindi_text) / len(english_text)
    if ratio < 0.7 or ratio > 2.2:
        return False
    return True


def translate_text(text, temperature, num_predict):
    prompt = TRANSLATE_PROMPT_TEMPLATE.format(text=text)
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": temperature, "num_predict": num_predict},
    }
    response = requests.post(OLLAMA_URL, json=payload, timeout=240)
    response.raise_for_status()
    return response.json().get("response", "").strip()


def translate_with_retry(english_text):
    num_predict = max(1500, len(english_text) * 4)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        temperature = 0.0 if attempt == 1 else min(0.2 * attempt, 0.6)
        hindi_text = translate_text(english_text, temperature, num_predict)
        if _is_valid(hindi_text, english_text):
            return hindi_text, attempt
        log.warning(f"  attempt {attempt} invalid (ratio={len(hindi_text)/max(1,len(english_text)):.2f}), retrying...")
    return None, MAX_ATTEMPTS


def main():
    force = "--force" in sys.argv

    with open(FAULT_DATA_FILE, "r", encoding="utf-8-sig") as f:
        faults = json.load(f)

    total = len(faults)
    translated_count = 0
    skipped_count = 0
    failed = []

    for i, fault in enumerate(faults, 1):
        if fault.get("fixed_answer_hi") and not force:
            skipped_count += 1
            continue

        fault_name = fault["fault_name"]
        log.info(f"[{i}/{total}] Translating: {fault_name}")

        try:
            hindi_text, attempts_used = translate_with_retry(fault["fixed_answer"])
            if hindi_text is None:
                raise ValueError(f"no valid translation after {attempts_used} attempts")
            fault["fixed_answer_hi"] = hindi_text
            translated_count += 1
            if attempts_used > 1:
                log.info(f"  OK after {attempts_used} attempts")
        except Exception as e:
            log.error(f"  FAILED: {fault_name}: {e}")
            failed.append((fault["fault_id"], fault_name))
            continue

        # save progress after every fault so an interruption doesn't lose work
        with open(FAULT_DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(faults, f, indent=4, ensure_ascii=False)

    log.info(f"Done. Translated: {translated_count}, Skipped (already done): {skipped_count}, Failed: {len(failed)}")
    if failed:
        log.warning("Failed faults (re-run script to retry these):")
        for fid, name in failed:
            log.warning(f"  {fid} | {name}")


if __name__ == "__main__":
    main()
