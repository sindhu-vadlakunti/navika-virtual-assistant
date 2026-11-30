"""NAVIKA's isolated Maya 3 TTS provider."""

from .service import (
    backend_id,
    configuration,
    ensure_ready,
    status,
    synthesize,
)

__all__ = [
    "backend_id",
    "configuration",
    "ensure_ready",
    "status",
    "synthesize",
]
