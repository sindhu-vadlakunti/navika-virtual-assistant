"""Portable runtime configuration shared by NAVIKA backend modules."""

from __future__ import annotations

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MEDIA_DIR = PROJECT_ROOT / "media"
HUGGINGFACE_MODELS_DIR = MEDIA_DIR / "huggingface"

EMBEDDING_MODEL = os.getenv(
    "NAVIKA_EMBEDDING_MODEL",
    str(HUGGINGFACE_MODELS_DIR / "bge-base-en-v1.5"),
)
INDIC_PARLER_MODEL = os.getenv(
    "NAVIKA_INDIC_PARLER_MODEL",
    str(HUGGINGFACE_MODELS_DIR / "indic-parler-tts"),
)
DESCRIPTION_TOKENIZER_MODEL = os.getenv(
    "NAVIKA_DESCRIPTION_TOKENIZER_MODEL",
    str(HUGGINGFACE_MODELS_DIR / "flan-t5-large-tokenizer"),
)

OLLAMA_BASE_URL = os.getenv("NAVIKA_OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_GENERATE_URL = f"{OLLAMA_BASE_URL}/api/generate"
OLLAMA_MODEL = os.getenv("NAVIKA_LLM_MODEL", "qwen2.5-14b-radar")
OLLAMA_MODELS_DIR = MEDIA_DIR / "ollama_models"
