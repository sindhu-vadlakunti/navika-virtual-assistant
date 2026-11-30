"""Safe, presentation-ready answer plans for NAVIKA Assistant responses.

The LLM continues to produce grounded text.  This module deliberately turns
that text into a stable UI contract on the server, rather than letting every
browser or Unity client guess whether prose is a procedure.  It never creates
machine animation targets from generated text. An approved fixed-fault route
may include mapped 3D actions; other structured answers can still be sent to
Quest as text-and-audio guidance with no generated animation targets.
"""

import re
from pathlib import Path

from generation import _has_script_corruption


_STEP_RE = re.compile(r"^(?:step\s*)?(\d+)\s*[.:)\-]\s*(.+)$", re.IGNORECASE)
_SAFETY_RE = re.compile(r"\b(?:safety|warning|caution|ppe|isolate|interlock|hazard)\b", re.IGNORECASE)
# A line that is itself a precaution ("Warning: ...", "Safety checks: ..."), as
# opposed to a description that only mentions safety ("Key safety feature ...").
_SAFETY_LEAD_RE = re.compile(
    r"^(?:safety(?:\s+(?:checks?|notices?|warnings?|precautions?))?|warning|caution|danger|ppe)\b", re.IGNORECASE)
_TOOL_RE = re.compile(r"^tools?\s+(?:required|needed)\s*:\s*(.+)$", re.IGNORECASE)
_VERIFY_RE = re.compile(r"\b(?:verify|verification|confirm|test|check whether|ensure)\b", re.IGNORECASE)
_ESCALATE_RE = re.compile(r"\b(?:contact|approach|escalat|oem|supervisor|support)\b", re.IGNORECASE)
_PROCEDURE_RE = re.compile(
    r"\b(?:how\s+(?:to|do)|procedure|steps?|repair|replace|clean|inspect|troubleshoot|fix)\b",
    re.IGNORECASE,
)
# A question that reports something wrong is defect work; anything else a
# technician records from a procedure (cleaning, inspection, replacement,
# switching on/off) is maintenance.
_FAULT_RE = re.compile(
    r"\b(?:faults?|failures?|failed|fails|failing|alarms?|errors?|not\s+working|does\s*n[o']?t\s+work|"
    r"is\s*n[o']?t\s+working|defects?|defective|broken|malfunction\w*|troubleshoot\w*|tripp(?:ed|ing)|"
    r"no\s+output|kharab|band\s+ho\s+gaya|kaam\s+nahi)\b",
    re.IGNORECASE,
)
_INSUFFICIENT_RE = re.compile(
    r"\b(?:could(?:n't| not) find|no relevant information|not available in the knowledge base|"
    r"not enough information|please try again)\b",
    re.IGNORECASE,
)


def _plain_ui_text(value):
    """Remove Markdown tokens before text is placed in technician-facing UI."""
    text = str(value or "")
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*>\s?", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*+|__|~~|`+", "", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def _clean_lines(text):
    lines = []
    for raw_line in str(text or "").splitlines():
        line = _plain_ui_text(raw_line).strip(" \t-*â€¢")
        if line:
            lines.append(line)
    return lines


def evidence_sources(chunks, limit=3):
    """Return concise, user-safe source labels without exposing retrieval data."""
    sources = []
    seen = set()
    for chunk in chunks or []:
        source_file = str(chunk.get("source_file") or "").strip()
        subsystem = str(chunk.get("subsystem") or "").strip()
        section = str(chunk.get("section") or chunk.get("chunk_type") or "").strip()
        key = (source_file, subsystem, section)
        if not source_file or key in seen:
            continue
        seen.add(key)
        sources.append({
            "name": Path(source_file).stem.replace("_", " ")[:100],
            "subsystem": subsystem,
            "section": section,
        })
        if len(sources) >= limit:
            break
    return sources


def _normalized(text):
    return " ".join(re.sub(r"[^\w\s]", " ", str(text or "").casefold()).split())


def _distinct(items, exclude):
    """Items in order, without repeats or any text already shown as a step."""
    seen = set(exclude)
    kept = []
    for item in items:
        key = _normalized(item)
        if key and key not in seen:
            seen.add(key)
            kept.append(item)
    return kept


def _lines(text):
    return [line.strip(" \t-•") for line in str(text or "").splitlines() if line.strip()]


def _plain_summary(lines, steps, safety_notices=()):
    step_text = {item["instruction"] for item in steps}
    summary_lines = [
        line for line in lines
        if line not in step_text and not _STEP_RE.match(line) and
        line not in safety_notices and not _TOOL_RE.match(line) and
        not _ESCALATE_RE.search(line)
    ]
    return " ".join(summary_lines[:2]).strip()


# The UI this feeds (browser + Unity) cannot render non-Latin scripts at
# all (see generation.py's language instructions) -- but a title built from
# the raw question text (below) will contain literal Devanagari whenever
# the operator typed or spoke in Hindi script, since STT transcribes actual
# Hindi speech into Devanagari and typed Hindi input is Devanagari too. Any
# UI-facing text this module picks must be screened for that before use;
# reuses generation.py's own script check rather than a second, looser
# ASCII-only filter, which would also reject ordinary Latin punctuation
# (en dashes, °, accented names) that has nothing to do with this problem.
def _latin_only(text):
    return text if text and not _has_script_corruption(text) else None


def _topic_title(question_text):
    """A short, specific card title built from what was actually asked.

    Every card already carries its category as a separate label above the
    title ("Recommended corrective procedure", "Technical reference", ...).
    Falling back to that same label text for the title too -- which is what
    every non-fixed-fault answer used to do -- left two identical lines on
    the card and no way to tell one "Technical reference" card from the
    next in a scrolling session. The actual question is guaranteed specific
    and is exactly what a technician re-reading the session wants to see --
    except when it was asked in Devanagari, which the UI can't display at
    all; that's screened out here and the caller falls back to the answer's
    own first line instead (generation is Hinglish/Latin-only by policy, so
    that line is safe to show even when the question wasn't).
    """
    question = _latin_only(_plain_ui_text(question_text))
    if not question:
        return None
    if len(question) > 90:
        question = question[:89].rstrip() + "…"
    return question


def _first_line_title(lines):
    if lines and len(lines[0]) <= 100 and not _STEP_RE.match(lines[0]):
        return _latin_only(lines[0].rstrip(":"))
    return None


def _title(result, answer_type, lines):
    if answer_type == "troubleshooting":
        value = _plain_ui_text(result.get("fault_name"))
        if value:
            return value
        return _first_line_title(lines) or "Recommended corrective procedure"
    if answer_type == "procedure":
        return _topic_title(result.get("question_text")) or _first_line_title(lines) or "Guided technical procedure"
    if answer_type == "clarification":
        question = _topic_title(result.get("clarification_question") or result.get("question_text"))
        return question or _first_line_title(lines) or "A quick clarification is needed"
    if answer_type == "insufficient_info":
        return _topic_title(result.get("question_text")) or _first_line_title(lines) or "More technical information is needed"
    return _topic_title(result.get("question_text")) or _first_line_title(lines) or "Technical reference"


def _answer_type(result, lines, steps):
    if result.get("clarification_required"):
        return "clarification"
    if result.get("is_fixed_fault"):
        return "troubleshooting"
    response = str(result.get("response") or "")
    if _INSUFFICIENT_RE.search(response):
        return "insufficient_info"
    if steps:
        return "procedure"
    return "reference"


def reports_problem(text):
    """True when the text describes something wrong (failure, alarm, not working)."""
    return bool(_FAULT_RE.search(str(text or "")))


def record_type(result, answer_type):
    """The Logbook record type a technician's "Record work" starts from."""
    if result.get("is_fixed_fault") or answer_type == "troubleshooting":
        return "defect"
    question = " ".join(str(result.get(key) or "") for key in ("question_text", "fault_name"))
    return "defect" if _FAULT_RE.search(question) else "maintenance"


def build_work_answer(result):
    """Build a complete, UI-stable answer plan from a grounded server result."""
    lines = _clean_lines(result.get("response"))
    steps = []
    safety_notices = []
    tools = []
    verification_checks = []
    escalation_rule = ""

    for line in lines:
        step_match = _STEP_RE.match(line)
        if step_match:
            instruction = step_match.group(2).strip()
            # Only a verification step gets a note; a generic "complete this
            # step" under every row added nothing. Step text is never copied
            # into the checks or escalation blocks, which repeated it verbatim.
            steps.append({
                "number": len(steps) + 1,
                "instruction": instruction,
                "expected_result": (
                    "Record the observed result before continuing."
                    if _VERIFY_RE.search(instruction) else ""
                ),
            })
            continue

        tool_match = _TOOL_RE.match(line)
        if tool_match:
            # Fault data (see fault_data.json) separates multiple tools with
            # "|" (e.g. "Ladder | Standard Tool Set (FACOM CM.EL33)"), while
            # free-form LLM text tends to use ",". Split on either so every
            # tool becomes its own chip instead of one merged string.
            tools.extend([item.strip() for item in re.split(r"[|,]", tool_match.group(1)) if item.strip()])
            continue
        if _SAFETY_RE.search(line):
            safety_notices.append(line)
        if _VERIFY_RE.search(line):
            verification_checks.append(line)
        if _ESCALATE_RE.search(line):
            escalation_rule = line

    # Steps keep the order they were written in and are numbered 1..n. Source
    # text often holds several sub-lists that each restart at 1; sorting by
    # those numbers interleaved them (1,1,1,2,2,3). If the model omitted
    # numbers, it stays a reference answer instead of inventing a sequence.
    step_text = {_normalized(item["instruction"]) for item in steps}
    # Without steps there is no work to guard: only a line written as a
    # precaution is a safety check; a description that mentions safety stays
    # in the summary instead of becoming its own "Safety checks" box.
    if not steps and not result.get("is_fixed_fault"):
        safety_notices = [line for line in safety_notices if _SAFETY_LEAD_RE.match(line)]
    verification_checks = _distinct(verification_checks, step_text)
    if _normalized(escalation_rule) in step_text:
        escalation_rule = ""
    answer_type = _answer_type(result, lines, steps)
    fixed_fault = bool(result.get("is_fixed_fault"))
    logbook_ser = str(result.get("logbook_ser") or "").strip()
    can_create_work_record = answer_type in {"troubleshooting", "procedure"}
    approved_visual_available = bool(
        fixed_fault and result.get("fault_id") and result.get("visual_guide_available")
    )
    # A technician can deliberately send any grounded, ordered answer to the
    # connected headset. It is instruction-only unless an approved fault maps
    # it to known digital-twin actions.
    visual_available = bool(approved_visual_available or (can_create_work_record and steps))

    return {
        "version": 1,
        "answer_type": answer_type,
        "title": _title(result, answer_type, lines),
        "summary": _plain_summary(lines, steps, safety_notices),
        "steps": steps,
        "safety_notices": safety_notices[:3],
        "tools": tools[:8],
        "verification_checks": verification_checks[:4],
        "escalation_rule": escalation_rule,
        "sources": list(result.get("evidence_sources") or [])[:3],
        "work_record": {
            "eligible": can_create_work_record,
            "auto_created": bool(logbook_ser),
            "logbook_ser": logbook_ser or None,
            "record_type": record_type(result, answer_type),
            "requires_technician_confirmation": can_create_work_record,
        },
        "visual_guide": {
            "eligible": visual_available,
            "mode": (
                "approved_fixed_fault" if approved_visual_available else
                "assistant_instruction" if visual_available else "not_mapped"
            ),
            "reason": (
                "An approved machine, part, and action sequence is available."
                if approved_visual_available else
                "The ordered Assistant instructions can be sent to Quest. 3D actions are available only for approved mapped procedures."
                if visual_available else
                "An ordered procedure is needed before it can be sent to Quest."
            ),
        },
    }
