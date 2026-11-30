"""Normalize fixed-fault remedies into clear technician-facing instructions.

The transformation is deliberately structural: it adds sequencing language and
normalizes Action/Step labels without paraphrasing technical content.  This
keeps component names, values, warnings, tools, conditions, and source order
authoritative.
"""

from __future__ import annotations

import re


_INSTRUCTION_RE = re.compile(
    r"^(?P<indent>\s*)(?:step\s*(?P<step>\d+)|action(?:\s*(?P<action>\d+))?"
    r"|k(?:a+)?m)"
    r"\s*[:.)-]\s*(?P<text>.+?)\s*$",
    re.IGNORECASE,
)

_EN_SEQUENCE_RE = re.compile(
    r"^(?:(?:first|next|then|finally|to address the fault)(?:,\s*|\s+))+",
    re.IGNORECASE,
)
_HI_SEQUENCE_RE = re.compile(
    r"^(?:(?:sabse pehle|pehle|iske baad|phir|ant mein|"
    r"fault ko address karne ke liye)(?:,\s*|\s+))+",
    re.IGNORECASE,
)


def _lower_initial_word(text: str) -> str:
    """Lowercase an ordinary leading verb while preserving acronyms."""
    match = re.match(r"([A-Za-z][A-Za-z'-]*)", text)
    if not match:
        return text
    word = match.group(1)
    if word.isupper():
        return text
    return word[:1].lower() + word[1:] + text[len(word):]


def _prefix_for(position: int, total: int, language: str) -> str:
    if language == "hi":
        if total == 1:
            return "Fault ko address karne ke liye, "
        if position == 1:
            return "Sabse pehle, "
        if position == total:
            return "Ant mein, "
        return "Iske baad, "

    if total == 1:
        return "To address the fault, "
    if position == 1:
        return "First, "
    if position == total:
        return "Finally, "
    return "Next, "


def make_instructional(answer: str, language: str = "en") -> str:
    """Return a fixed-fault answer with consistent, instructive step wording."""
    lines = (answer or "").splitlines()
    matches = [_INSTRUCTION_RE.match(line) for line in lines]
    instruction_indexes = [index for index, match in enumerate(matches) if match]
    total = len(instruction_indexes)
    if not total:
        return answer

    sequence_re = _HI_SEQUENCE_RE if language == "hi" else _EN_SEQUENCE_RE
    position_by_index = {
        line_index: position
        for position, line_index in enumerate(instruction_indexes, start=1)
    }

    result = []
    for index, line in enumerate(lines):
        match = matches[index]
        if not match:
            result.append(line)
            continue

        position = position_by_index[index]
        instruction = sequence_re.sub("", match.group("text")).strip()
        # "Begin by ..." is already explicitly instructional.  Keeping it as
        # written avoids awkward output such as "First, begin by ...".
        begins_instructionally = (
            language != "hi"
            and position == 1
            and instruction.lower().startswith("begin by ")
        )
        if begins_instructionally:
            instruction = instruction[:1].upper() + instruction[1:]
            prefix = ""
        else:
            instruction = _lower_initial_word(instruction)
            prefix = _prefix_for(position, total, language)
        result.append(
            f"{match.group('indent')}STEP {position}. {prefix}{instruction}"
        )

    return "\n".join(result)
