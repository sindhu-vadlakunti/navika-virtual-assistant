"""Repair text that was UTF-8 decoded as Windows-1252 one or more times."""

from collections.abc import Mapping


_BAD_MARKERS = ("\u00c3", "\u00c2", "\u00e2", "\ufffd")
_PUNCTUATION_TRANSLATION = str.maketrans({
    "\u201c": '"',
    "\u201d": '"',
    "\u2018": "'",
    "\u2019": "'",
    "\u00a0": " ",
})


def _badness(text):
    return sum(text.count(marker) for marker in _BAD_MARKERS)


def _hybrid_windows_bytes(text):
    """Reverse mixed CP1252/Latin-1 mojibake into its original bytes."""
    output = bytearray()
    for character in text:
        try:
            output.extend(character.encode("cp1252"))
        except UnicodeEncodeError:
            codepoint = ord(character)
            if codepoint > 255:
                raise
            output.append(codepoint)
    return bytes(output)


def repair_mojibake(text):
    """Repair only when each decoding pass measurably removes bad markers."""
    if not isinstance(text, str) or not text or _badness(text) == 0:
        return text

    repaired = text
    for _ in range(4):
        try:
            candidate = _hybrid_windows_bytes(repaired).decode("utf-8")
        except (UnicodeError, ValueError):
            break
        if _badness(candidate) >= _badness(repaired):
            break
        repaired = candidate
    return repaired


def clean_text(text):
    """Repair encoding and normalize typographic quotes for plain UI text."""
    repaired = repair_mojibake(text)
    return repaired.translate(_PUNCTUATION_TRANSLATION) if isinstance(repaired, str) else repaired


def repair_structure(value):
    """Recursively repair strings in JSON-compatible structures."""
    if isinstance(value, str):
        return clean_text(value)
    if isinstance(value, Mapping):
        return {key: repair_structure(item) for key, item in value.items()}
    if isinstance(value, list):
        return [repair_structure(item) for item in value]
    return value
