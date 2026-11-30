"""What a technician's question asks for, so an answer carries only the
related resources that were asked for (pictures, videos, tools, spares,
safety checks) and nothing else.

Rule-based and offline on purpose: it runs on every question, must be fast
and predictable, and its rules are plain enough to unit-test as a table.
It never routes faults -- fault_router does that -- and the conversation
context it reads is only used to scope a resource search, never glued into
the question text (see the removed routing bridge in rag_server.py).
"""

import re

# Intents that name a resource the user explicitly asked for. When any of
# these is present the answer shows those sections only.
RESOURCE_INTENTS = ("diagram", "video", "tool", "spare", "safety")
INTENTS = RESOURCE_INTENTS + ("procedure", "fault", "reference")

_PATTERNS = {
    "diagram": re.compile(
        r"\b(?:diagrams?|schematics?|circuits?|wiring|layouts?|drawings?|pictures?|images?|photos?|"
        r"figures?|illustrations?|exploded\s+views?|chitra|tasveer|naksha)\b", re.I),
    "video": re.compile(r"\b(?:videos?|clips?|demos?|demonstration|recording|watch)\b", re.I),
    "tool": re.compile(
        r"\b(?:tools?|toolkit|tool\s+set|equipment\s+(?:needed|required)|instruments?\s+(?:needed|required)|"
        r"what\s+(?:do|will|would)\s+(?:i|we)\s+need)\b", re.I),
    "spare": re.compile(
        r"\b(?:spares?|spare\s+parts?|in\s+stock|stock|do\s+we\s+have|part\s+numbers?|"
        r"replacement\s+(?:part|unit|card)s?)\b", re.I),
    "safety": re.compile(
        r"\b(?:safe|safely|safety|precautions?|hazards?|hazardous|ppe|dangers?|dangerous|risks?|"
        r"electric\s+shock|suraksha|savdhani)\b", re.I),
    "procedure": re.compile(
        r"\b(?:how\s+(?:do|can|should|to)|procedure|steps?|replace|replacing|replacement|remove|removing|"
        r"install|installing|switch(?:ing)?\s+(?:on|off)|turn(?:ing)?\s+(?:on|off)|power(?:ing)?\s+(?:on|off|down|up)|"
        r"shut\s*down|start\s*up|clean|cleaning|inspect|inspection|calibrat\w*|align\w*|kaise|kare)\b", re.I),
}

# "Show me the X" asks for a picture even without the word "diagram".
_SHOW_ME = re.compile(r"\b(?:show\s+me|dikhao|dikha\s+do)\b", re.I)

# Words that describe the request, not its subject.
_DIAGRAM_TYPE_WORDS = {
    "diagram", "diagrams", "schematic", "schematics", "block", "circuit", "circuits", "wiring",
    "layout", "layouts", "drawing", "drawings", "interconnection", "connection", "connections",
    "flow", "picture", "pictures", "image", "images", "photo", "photos", "figure", "figures",
    "illustration", "exploded", "view", "views",
}
_STOP_WORDS = {
    "a", "an", "the", "of", "for", "to", "in", "on", "at", "by", "with", "and", "or", "is", "are",
    "was", "be", "it", "its", "this", "that", "these", "those", "me", "my", "i", "we", "you", "our",
    "do", "does", "did", "can", "could", "should", "would", "will", "what", "which", "where", "when",
    "how", "why", "who", "please", "show", "tell", "give", "need", "needed", "required", "have",
    "has", "there", "any", "some", "about", "before", "after", "during", "from", "into", "up",
    "down", "off", "out", "all", "get", "use", "used", "using", "want", "see", "find", "look",
    "spare", "spares", "part", "parts", "stock", "tool", "tools", "equipment", "video", "videos",
    "watch", "safety", "safe", "precaution", "precautions", "hazard", "hazards", "procedure",
    "steps", "step", "way", "kya", "hai", "ka", "ki", "ke", "ko", "mujhe", "batao", "dikhao",
    "system", "unit", "radar", "3d", "asr",
}
# Words that describe an action rather than equipment; kept for procedure
# lookups but never treated as the subject of a resource search alone.
_ACTION_WORDS = {
    "replace", "replacing", "replacement", "remove", "removing", "install", "installing", "switch",
    "switching", "turn", "turning", "shut", "shutdown", "start", "startup", "clean",
    "cleaning", "inspect", "inspection", "check", "fix", "repair", "do", "doing", "work",
}
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-/][a-z0-9]+)*", re.I)


def tokens(text):
    return [token.casefold() for token in _TOKEN_RE.findall(str(text or ""))]


def classify(question):
    """Return (intents, primary) for one question.

    ``primary`` is the asked-for resource that appears first in the
    question; it decides which section is shown first. A question that names
    no resource and no procedure is a general ``reference`` question.
    """
    text = str(question or "")
    positions = {}
    for intent, pattern in _PATTERNS.items():
        match = pattern.search(text)
        if match:
            positions[intent] = match.start()
    show_me = _SHOW_ME.search(text)
    if show_me and "diagram" not in positions and "video" not in positions:
        positions["diagram"] = show_me.start()
    # "spare" inside "spare part" is the request; a lone "replacement" is a procedure word.
    if "spare" in positions and "procedure" in positions and not re.search(r"\bspares?\b|\bstock\b|do\s+we\s+have", text, re.I):
        positions.pop("spare")
    intents = set(positions) or {"reference"}
    asked = sorted((pos, intent) for intent, pos in positions.items() if intent in RESOURCE_INTENTS)
    primary = asked[0][1] if asked else ("procedure" if "procedure" in intents else "reference")
    return intents, primary


def subject_terms(question):
    """Salient words naming the equipment the question is about."""
    seen = []
    for token in tokens(question):
        if token in _STOP_WORDS or token in _DIAGRAM_TYPE_WORDS or token in _ACTION_WORDS:
            continue
        if len(token) < 2 or token.isdigit():
            continue
        if token not in seen:
            seen.append(token)
    return seen


def diagram_types(question):
    """The specific kind of picture asked for ("circuit", "block", ...), if any."""
    specific = {"schematic", "schematics", "block", "circuit", "circuits", "wiring", "layout",
                "layouts", "interconnection", "connection", "connections", "exploded", "flow"}
    return [token for token in tokens(question) if token in specific]


def context_subjects(previous_turns, fault=None):
    """Subject words from the previous turn, for a follow-up with no subject.

    ``fault`` is the fault record the conversation last matched (if any):
    its code/name and subsystem scope the follow-up. Otherwise the previous
    question's own subject words are used.
    """
    terms = []
    if fault:
        for value in (fault.get("fault_name"), fault.get("subsystem")):
            terms.extend(term for term in subject_terms(value) if term not in {"global", "failure", "fault", "alarm", "error"})
    for turn in reversed(previous_turns or []):
        if terms:
            break
        terms.extend(subject_terms(turn.get("question")))
    return list(dict.fromkeys(terms))
