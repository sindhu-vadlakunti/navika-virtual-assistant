r"""Pre-generate one MP3 for every fixed-fault Visual Guide step.

The command is resumable. It writes a machine-readable manifest plus a durable
generation log, and reuses the normal TTS cache when a matching clip exists.

Examples:
    .venv\Scripts\python backend\generate_visual_guide_step_audio.py
    .venv\Scripts\python backend\generate_visual_guide_step_audio.py --language hi
    .venv\Scripts\python backend\generate_visual_guide_step_audio.py --status
    .venv\Scripts\python backend\generate_visual_guide_step_audio.py --limit 2
"""

from __future__ import annotations

import argparse
import json
import logging
import tempfile
import time
from datetime import datetime, timezone
from storage_resolver import path as storage_path
from pathlib import Path

import visual_guide_audio
import visual_guide_service
from tts_module import text_to_speech


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_FILE = storage_path('audio_manifest')
LOG_FILE = PROJECT_ROOT / "media" / "logs" / "visual_guide_step_audio_generation.log"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load_manifest():
    try:
        data = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    entries = data.get("entries") if isinstance(data, dict) else None
    return {
        "version": 2,
        "languages": data.get("languages", ["en"]) if isinstance(data, dict) else ["en"],
        "generated_utc": data.get("generated_utc") if isinstance(data, dict) else None,
        "total_entries": len(entries) if isinstance(entries, dict) else 0,
        "entries": entries if isinstance(entries, dict) else {},
    }


def _save_manifest(manifest):
    MANIFEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    manifest["generated_utc"] = _now()
    manifest["total_entries"] = len(manifest["entries"])
    manifest["languages"] = sorted({
        str(entry.get("language", ""))
        for entry in manifest["entries"].values()
        if isinstance(entry, dict) and entry.get("language")
    })
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=MANIFEST_FILE.parent,
        prefix="visual_guide_audio_",
        suffix=".tmp",
        delete=False,
    ) as temporary:
        json.dump(manifest, temporary, indent=2, ensure_ascii=False)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    temporary_path.replace(MANIFEST_FILE)


def _all_steps(language):
    result = []
    for fault in visual_guide_service._load_faults():
        fault_id = str(fault.get("fault_id", "")).strip()
        guide = visual_guide_service.get_guide(fault_id)
        if not guide:
            continue
        for step in guide["steps"]:
            instruction = (
                step.get("instruction_hi") or step["instruction"]
                if language == "hi"
                else step["instruction"]
            )
            result.append((fault_id, step["step_number"], instruction))
    return result


def _entry_is_current(entry, instruction, language="en"):
    if not isinstance(entry, dict):
        return False
    if entry.get("instruction_sha256") != visual_guide_audio.instruction_sha256(instruction):
        return False
    if entry.get("tts_voice") != visual_guide_audio.voice_fingerprint(language):
        return False
    path = visual_guide_audio._safe_audio_path(entry.get("audio_file"))
    return path is not None and path.is_file() and path.stat().st_size > 0


def _parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--language",
        choices=("en", "hi"),
        default="en",
        help="Generate English or Hindi/Hinglish procedure-step audio.",
    )
    parser.add_argument("--start", type=int, default=0, help="Zero-based fault index to start from.")
    parser.add_argument("--limit", type=int, help="Maximum number of faults to process.")
    parser.add_argument("--status", action="store_true", help="Report step-audio coverage only.")
    return parser.parse_args()


def main():
    args = _parse_args()
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
        ],
    )
    log = logging.getLogger("visual-guide-audio")
    language = args.language
    language_label = "English" if language == "en" else "Hindi"
    all_steps = _all_steps(language)
    manifest = _load_manifest()

    current = sum(
        _entry_is_current(
            manifest["entries"].get(visual_guide_audio.manifest_key(fault_id, number, language)),
            instruction,
            language,
        )
        for fault_id, number, instruction in all_steps
    )
    if args.status:
        log.info("%s Visual Guide step audio: %d/%d current", language_label, current, len(all_steps))
        log.info("Manifest: %s", MANIFEST_FILE)
        return

    faults = visual_guide_service._load_faults()[max(0, args.start) :]
    if args.limit is not None:
        faults = faults[: max(0, args.limit)]

    selected_fault_ids = {str(item.get("fault_id", "")).strip() for item in faults}
    selected = [item for item in all_steps if item[0] in selected_fault_ids]
    started = time.perf_counter()
    generated = 0
    skipped = 0
    failed = 0
    for position, (fault_id, step_number, instruction) in enumerate(selected, start=1):
        key = visual_guide_audio.manifest_key(fault_id, step_number, language)
        if _entry_is_current(manifest["entries"].get(key), instruction, language):
            skipped += 1
            continue
        step_started = time.perf_counter()
        try:
            audio_path = Path(text_to_speech(instruction, language=language)).resolve()
            import storage_resolver as storage
            relative_audio_path = 'media/tts_cache/' + audio_path.relative_to(storage.resolve('tts_cache').resolve()).as_posix()
            manifest["entries"][key] = {
                "audio_id": key,
                "fault_id": fault_id,
                "step_number": step_number,
                "language": language,
                "instruction": instruction,
                "instruction_sha256": visual_guide_audio.instruction_sha256(instruction),
                "audio_file": relative_audio_path,
                "audio_format": "mp3",
                "tts_voice": visual_guide_audio.voice_fingerprint(language),
                "audio_mime_type": "audio/mpeg",
                "bytes": audio_path.stat().st_size,
                "generated_utc": _now(),
            }
            _save_manifest(manifest)
            generated += 1
            log.info(
                "Generated language=%s %d/%d fault=%s step=%d bytes=%d in %.2fs",
                language,
                position,
                len(selected),
                fault_id,
                step_number,
                audio_path.stat().st_size,
                time.perf_counter() - step_started,
            )
        except Exception:
            failed += 1
            log.exception("Failed language=%s fault=%s step=%d", language, fault_id, step_number)

    _save_manifest(manifest)
    log.info(
        "%s step-audio generation complete: generated=%d skipped=%d failed=%d selected=%d duration=%.2f minutes",
        language_label,
        generated,
        skipped,
        failed,
        len(selected),
        (time.perf_counter() - started) / 60,
    )
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
