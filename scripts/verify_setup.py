"""Verify NAVIKA's portable dependencies without loading the large AI models."""

from __future__ import annotations

import importlib
import json
import shutil
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from packaging.requirements import Requirement


ROOT = Path(__file__).resolve().parent.parent
OLLAMA_MANIFEST = (
    "media/ollama_models/manifests/registry.ollama.ai/"
    "library/qwen2.5-14b-radar/latest"
)

REQUIRED_PATHS = (
    "backend/rag_server.py",
    "web/index.html",
    "data/fault_data.json",
    "data/vector_db/chroma.sqlite3",
    "media/stt_models/whisper-hinglish-preview-ct2/model.bin",
    "media/kokoro_model/kokoro-v1.0.onnx",
    "media/kokoro_model/voices-v1.0.bin",
    "media/cv_models/navika-yoloworld-poc-v2.pt",
    "media/huggingface/bge-base-en-v1.5/config.json",
    "media/huggingface/indic-parler-tts/config.json",
    "media/huggingface/flan-t5-large-tokenizer/tokenizer_config.json",
    OLLAMA_MANIFEST,
    # NAVIKA Cast (Quest MediaProjection casting); see docs/QUEST_CAST.md.
    "screen_copy_web/gateway/quest-gateway.mjs",
    "screen_copy_web/gateway/lib/navika-cast.mjs",
    "screen_copy_web/cast/index.html",
    "Tools/quest-cast/navika-cast.apk",
    "Tools/quest-cast/navika-cast.json",
)

IMPORTS = (
    "av",
    "bcrypt",
    "chromadb",
    "fastapi",
    "faster_whisper",
    "ftfy",
    "indic_transliteration",
    "kokoro_onnx",
    "lameenc",
    "numpy",
    "openpyxl",
    "pandas",
    "PIL",
    "requests",
    "sentence_transformers",
    "spellchecker",
    "torch",
    "transformers",
    "ultralytics",
    "uvicorn",
)


def main() -> int:
    failures: list[str] = []

    print(f"Project root: {ROOT}")
    print(f"Python: {sys.version.split()[0]}")

    for relative in REQUIRED_PATHS:
        if not (ROOT / relative).exists():
            failures.append(f"missing asset: {relative}")

    manifest_path = ROOT / OLLAMA_MANIFEST
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        digests = [manifest["config"]["digest"]]
        digests.extend(layer["digest"] for layer in manifest["layers"])
        for digest in digests:
            blob = ROOT / "media" / "ollama_models" / "blobs" / digest.replace(":", "-")
            if not blob.exists():
                failures.append(f"missing Ollama blob: {blob.name}")

    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "--")):
            continue
        requirement = Requirement(line)
        try:
            installed = version(requirement.name)
        except PackageNotFoundError:
            failures.append(f"missing Python package: {requirement.name}")
            continue
        if requirement.specifier and installed not in requirement.specifier:
            failures.append(
                f"wrong {requirement.name} version: {installed} "
                f"(required {requirement.specifier})"
            )

    for module in IMPORTS:
        try:
            importlib.import_module(module)
        except Exception as exc:
            failures.append(f"cannot import {module}: {exc}")

    for executable in ("node", "npm", "ollama"):
        if shutil.which(executable) is None:
            failures.append(f"missing executable on PATH: {executable}")

    if failures:
        print("\nSetup verification FAILED:")
        for failure in failures:
            print(f"  - {failure}")
        return 1

    print("\nSetup verification passed.")
    print("Project assets, Python imports, Node.js, npm, and Ollama are available.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
