"""
Rebuilds tokenizer.json for the offline STT model directory.
--------------------------------------------------------------

Root cause of the "Could not load cached offline Whisper model" / STT
failure (see docs/ARCHITECTURE.md Section 10): the `ct2-transformers-converter`
command used to build media/stt_models/whisper-hinglish-preview-ct2/ copies
the legacy slow-tokenizer files (vocab.json, merges.txt, tokenizer_config.json,
special_tokens_map.json, added_tokens.json) but never generates the single
fast-tokenizer file, tokenizer.json. faster-whisper's WhisperModel needs
that exact file: if it's missing, it silently falls back to
`tokenizers.Tokenizer.from_pretrained("openai/whisper-tiny")`, which reaches
out to the Hugging Face Hub -- and is refused outright once the app's
mandatory offline flags (HF_HUB_OFFLINE=1 / TRANSFORMERS_OFFLINE=1) are set,
which is what actually happened here. Whisper's BPE vocabulary is identical
across every checkpoint size and every fine-tune of it (fine-tuning doesn't
touch the tokenizer), so it is safe -- and requires no network access -- to
rebuild tokenizer.json locally from the vocab.json/merges.txt/added tokens
already sitting next to it.

Run this once after any `ct2-transformers-converter` rebuild of the model
directory (or any time tokenizer.json is missing/lost):

    .venv\\Scripts\\python.exe scripts\\build_stt_tokenizer.py

Safe to re-run: it only ever (re)writes tokenizer.json inside the target
model directory and touches nothing else. No internet connection is used or
required -- HF_HUB_OFFLINE/TRANSFORMERS_OFFLINE are set before any import,
so a network call anywhere in this path would fail loudly instead of
silently reaching out.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_DIR = PROJECT_ROOT / "media" / "stt_models" / "whisper-hinglish-preview-ct2"
REQUIRED_SOURCE_FILES = (
    "vocab.json",
    "merges.txt",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "added_tokens.json",
)


def build(model_dir: Path) -> Path:
    missing = [name for name in REQUIRED_SOURCE_FILES if not (model_dir / name).is_file()]
    if missing:
        raise SystemExit(
            f"{model_dir} is missing required tokenizer source file(s): {', '.join(missing)}. "
            "Re-run ct2-transformers-converter with --copy_files including these before retrying."
        )

    # Imported after the offline env vars are set, and after the presence
    # check above, so a genuinely broken/incomplete model directory fails
    # with a clear message instead of a confusing stack trace.
    from transformers import WhisperTokenizerFast

    print(f"Loading slow tokenizer files from {model_dir} (offline, no network)...")
    tokenizer = WhisperTokenizerFast.from_pretrained(str(model_dir), local_files_only=True)
    print(f"Loaded. Base vocab size: {tokenizer.vocab_size}, total incl. added tokens: {len(tokenizer)}")

    out_file = model_dir / "tokenizer.json"
    tokenizer.backend_tokenizer.save(str(out_file))
    print(f"Wrote {out_file} ({out_file.stat().st_size:,} bytes)")

    # Reload exactly the way faster-whisper/ctranslate2 will, as a sanity check.
    import tokenizers

    reloaded = tokenizers.Tokenizer.from_file(str(out_file))
    sample = reloaded.encode("What is TCU?").ids
    print(f"Sanity check OK -- sample encode: {sample[:8]}...")
    return out_file


def main() -> None:
    model_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_MODEL_DIR
    if not model_dir.is_dir():
        raise SystemExit(f"Model directory not found: {model_dir}")
    build(model_dir)
    print("\nDone. Restart the NAVIKA backend so it picks up the new tokenizer.json.")


if __name__ == "__main__":
    main()
