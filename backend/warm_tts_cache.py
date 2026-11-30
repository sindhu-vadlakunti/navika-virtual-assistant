r"""Pre-generate local Maya audio for deterministic faults.

English uses hf_alpha. Hindi/Hinglish uses hf_beta and the cleaned Hindi
answer text. The command is resumable because ``text_to_speech`` returns
existing cache entries instantly.

Examples:
    .venv\Scripts\python backend\warm_tts_cache.py
    .venv\Scripts\python backend\warm_tts_cache.py --limit 5
    .venv\Scripts\python backend\warm_tts_cache.py --language hi --limit 5
    .venv\Scripts\python backend\warm_tts_cache.py --language all
    .venv\Scripts\python backend\warm_tts_cache.py --status
"""

import argparse
import json
import logging
import time
from storage_resolver import path as storage_path
from pathlib import Path

from tts_module import get_cached_tts_path, text_to_speech


PROJECT_ROOT = Path(__file__).resolve().parent.parent
FAULT_DATA_PATH = storage_path('faults')


def _parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--language",
        choices=("en", "hi", "all"),
        default="en",
        help="Cache English, Hindi/Hinglish, or both Maya language routes.",
    )
    parser.add_argument("--start", type=int, default=0, help="Zero-based fault index to start from.")
    parser.add_argument("--limit", type=int, help="Maximum number of faults to process.")
    parser.add_argument(
        "--status",
        action="store_true",
        help="Report fixed-fault cache coverage without loading a TTS model.",
    )
    return parser.parse_args()


def main():
    args = _parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    faults = json.loads(FAULT_DATA_PATH.read_text(encoding="utf-8"))
    selected = faults[max(0, args.start) :]
    if args.limit is not None:
        selected = selected[: max(0, args.limit)]

    languages = ("en", "hi") if args.language == "all" else (args.language,)
    if args.status:
        for language in languages:
            answer_key = "fixed_answer" if language == "en" else "fixed_answer_hi"
            answers = [(fault.get(answer_key) or "").strip() for fault in faults]
            answers = [answer for answer in answers if answer]
            cached = sum(get_cached_tts_path(answer, language) is not None for answer in answers)
            logging.info("%s fixed-fault audio: %d/%d cached", language, cached, len(answers))
        return

    total_started_at = time.perf_counter()
    completed = 0
    for position, fault in enumerate(selected, start=max(0, args.start) + 1):
        for language in languages:
            answer_key = "fixed_answer" if language == "en" else "fixed_answer_hi"
            answer = (fault.get(answer_key) or "").strip()
            if not answer:
                continue
            started_at = time.perf_counter()
            path = text_to_speech(answer, language=language)
            completed += 1
            logging.info(
                "Cached %d/%d fault=%s language=%s in %.2fs -> %s",
                position,
                len(faults),
                fault.get("fault_id", "unknown"),
                language,
                time.perf_counter() - started_at,
                path,
            )

    logging.info(
        "Cache warming complete: %d audio entries in %.2f minutes.",
        completed,
        (time.perf_counter() - total_started_at) / 60,
    )


if __name__ == "__main__":
    main()
