"""Related resources for one Assistant answer: only what the question asked for.

``related_resources`` decides which sections an answer may show (one rule
table, ``section_plan``), looks only those up -- in parallel, each with a
time budget so a slow library never holds the answer back -- and keeps a
section only when its lookup found real items. Everything shown comes from
the ship's own libraries, scoped to the session (Default, Local and
Imported); nothing is generated.

``direct_answer`` answers the two requests that are fully answered by a
library lookup -- "show me a picture/diagram" and "do we have a spare" --
without the language model, so the text can never contradict the results.
"""

import contextvars
import logging
import re
from concurrent.futures import ThreadPoolExecutor, wait

import assistant_intents

log = logging.getLogger(__name__)

CAPS = {"pictures": 4, "videos": 3, "tools": 5, "spares": 3, "safety": 3}
_BUDGET_SECONDS = {"pictures": 6.0}
_DEFAULT_BUDGET = 1.5
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="assistant-resources")

# Set by rag_server: () -> (documents, metadatas) of the knowledge-base chunks,
# and fault_id -> the loaded fault record (the router instance lives there).
chunk_source = None
fault_lookup = None

_INTENT_SECTION = {"diagram": "pictures", "video": "videos", "tool": "tools", "spare": "spares", "safety": "safety"}

# Hazard topics -> the safety-precaution categories that address them.
_HAZARDS = {
    "electrical": (re.compile(r"\b(?:power|switch\w*|electric\w*|voltage|supply|cabinet|rack|card|door|open\w*|servic\w*|"
                              r"replace\w*|remov\w*|install\w*|connect\w*|disconnect\w*|mccb|breaker|cb\d*|ups|battery)\b", re.I),
                   {"Electrical Hazard", "Equipment Access", "Grounding"}),
    "cleaning": (re.compile(r"\b(?:clean\w*|wip\w*|detergent|cloth|dust\w*|wash\w*)\b", re.I),
                 {"Cleaning", "Chemical Hazard", "Equipment Damage"}),
    "radiation": (re.compile(r"\b(?:radiat\w*|transmit\w*|rf|antenna|tx)\b", re.I), {"RF Radiation"}),
    "height": (re.compile(r"\b(?:spine|platform|pedestal|mast|ladder|height|climb\w*|above\s+deck|rotat\w*|external|outdoor)\b", re.I),
               {"Mechanical Hazard", "Weather Hazard"}),
    "lifting": (re.compile(r"\b(?:lift\w*|sling|hoist|crane|suspended)\b", re.I), {"Mechanical Hazard"}),
}
_SEVERITY = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def hazards(text):
    return {name for name, (pattern, _) in _HAZARDS.items() if pattern.search(str(text or ""))}


def section_plan(intents, primary, *, hazard=False, names_part=False):
    """The one rule table: which sections an answer may show, in order.

    * A question that asks for a resource (picture, video, tool, spare,
      safety) shows those sections only, the first-asked first; a tool
      question about a job also offers that job's video.
    * A procedure shows safety checks (when the work carries a hazard),
      then videos, then spares only if the steps name a catalogue part.
    * A fault answer is the same, with videos matched to the fault.
    * Anything else (general reference) shows no extra sections.
    The card's own "Tools needed" list covers tools for procedures/faults.
    """
    asked = [intent for intent in assistant_intents.RESOURCE_INTENTS if intent in intents]
    if asked:
        ordered = ([primary] if primary in asked else []) + [intent for intent in asked if intent != primary]
        plan = [_INTENT_SECTION[intent] for intent in ordered]
        if "tool" in asked and "procedure" in intents and "videos" not in plan:
            plan.append("videos")
        return plan
    if "procedure" in intents or "fault" in intents:
        plan = ["safety"] if hazard else []
        plan.append("videos")
        if names_part:
            plan.append("spares")
        return plan
    return []


def _subject_label(terms, question=""):
    """Subject words as the user wrote them; short codes from context in capitals."""
    def label(term):
        written = re.search(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", question, re.I)
        if written and not written.group(0).islower():
            return written.group(0)
        return term.upper() if len(term.replace("-", "")) <= 6 else term.title()
    return " / ".join(label(term) for term in terms[:2])


def _kind_label(types, plural=True):
    if "circuit" in types or "circuits" in types:
        noun = "circuit diagram"
    elif "block" in types:
        noun = "block diagram"
    elif "wiring" in types:
        noun = "wiring diagram"
    elif "schematic" in types or "schematics" in types:
        noun = "schematic"
    elif "layout" in types or "layouts" in types:
        noun = "layout"
    else:
        noun = "diagram"
    return noun + ("s" if plural else "")


# ---------- lookups ----------

def _pictures(question, subjects, context, session, asked_for_diagram=True):
    import combined_library
    import picture_index
    import subsystem_walkthrough
    items = combined_library.listing("images", session, limit=100000)["items"]
    return picture_index.search(subjects, context, assistant_intents.diagram_types(question), items,
                                chunk_source=chunk_source, subsystems=subsystem_walkthrough.list_subsystems(),
                                limit=CAPS["pictures"], asked_for_diagram=asked_for_diagram)


def _videos(query, session):
    import reference_videos
    return reference_videos.recommend(query, session, limit=CAPS["videos"])


def _catalogue(category, session):
    import library_index
    return library_index.listing(category, session, limit=1000)["items"]


def _name_has_all(name, terms):
    words = set(assistant_intents.tokens(name))
    return bool(terms) and all(term in words or any(word.startswith(term) for word in words) for term in terms)


def _stock(items):
    import spares_stock
    stock = (spares_stock._load() or {}).get("stock", {})
    rows = []
    for item in items:
        try:
            required = float(item.get("quantity"))
        except (TypeError, ValueError):
            required = None
        on_hand = float(stock.get(str(item.get("id")), 0) or 0)
        status = "out" if on_hand <= 0 else "low" if required is not None and on_hand < required else "in"
        rows.append({"id": str(item.get("id") or ""), "name": item.get("name"), "subsystem": item.get("subsystem"),
                     "location": item.get("location"), "criticality": item.get("criticality"),
                     "required": item.get("quantity"), "on_hand": int(on_hand) if on_hand.is_integer() else on_hand,
                     "status": status, "provenance": item.get("_provenance") or item.get("provenance") or {"source": "default"}})
    return rows


def _spares_for_subject(subjects, session):
    """Catalogue parts whose name contains every subject word ("24v", "power", "supply")."""
    if not subjects:
        return []
    matches = [item for item in _catalogue("spares", session) if _name_has_all(item.get("name"), subjects)]
    if not matches and len(subjects) > 1:
        # Fall back to the most specific words only (drop one at a time from the end).
        for size in range(len(subjects) - 1, 0, -1):
            matches = [item for item in _catalogue("spares", session) if _name_has_all(item.get("name"), subjects[:size])]
            if matches:
                break
    return _stock(matches)


def _spares_named_in(text, session):
    import spare_parts
    named = {row["name"].casefold() for row in spare_parts.find_matching_part_records(text)}
    return _stock([item for item in _catalogue("spares", session) if str(item.get("name") or "").casefold() in named])


def _tools(answer_text, plan_tools, session):
    """Catalogue tools named by the answer, plus any it named that the catalogue lacks."""
    text = " ".join([str(answer_text or "")] + list(plan_tools or [])).casefold()
    found, seen = [], set()
    for item in _catalogue("tools", session):
        name = str(item.get("name") or "").strip()
        if name and name.casefold() in text and name.casefold() not in seen:
            seen.add(name.casefold())
            found.append({"name": name, "category": item.get("category"), "specification": item.get("specification"),
                          "quantity": item.get("quantity"), "in_catalogue": True,
                          "provenance": item.get("_provenance") or {"source": "default"}})
    extra = [{"name": name, "in_catalogue": False} for name in plan_tools or []
             if not any(name.casefold() in row["name"].casefold() or row["name"].casefold() in name.casefold() for row in found)]
    return found + extra


_SAFETY_STOP = {"the", "a", "an", "of", "to", "and", "or", "is", "are", "be", "in", "on", "for", "with", "before",
                "after", "what", "how", "do", "i", "it", "this", "that", "when", "unit", "system", "equipment"}


def _safety(text, asked, question=""):
    """Precautions for the hazards in this work, closest to the question first.

    Words of the question count twice as much as words of the answer, so
    "before cleaning" ranks the cleaning precautions above general electrical
    ones; severity only breaks ties.
    """
    import reference_gallery
    data = reference_gallery.get_safety_precautions() or {}
    topics = hazards(text)
    categories = set().union(*(_HAZARDS[topic][1] for topic in topics)) if topics else set()
    warnings = [row for row in data.get("critical_warnings", []) if row.get("category") in categories]
    if not warnings and asked:
        warnings = [row for row in data.get("critical_warnings", []) if row.get("severity") == "CRITICAL"]

    def stems(value):
        return {word[:5] for word in assistant_intents.tokens(value) if word not in _SAFETY_STOP and len(word) > 2}
    asked_words, work_words = stems(question), stems(text)

    def relevance(row):
        words = stems(f"{row.get('category')} {row.get('warning')} {row.get('requirement')} {row.get('additional_precaution', '')}")
        return 2 * len(words & asked_words) + len(words & work_words)
    warnings.sort(key=lambda row: (-relevance(row), _SEVERITY.get(str(row.get("severity")).upper(), 9)))
    return [{"id": row.get("warning_id"), "category": row.get("category"), "severity": row.get("severity"),
             "requirement": row.get("requirement"), "warning": row.get("warning")} for row in warnings]


# ---------- context ----------

def _context(memory_key):
    """Subject words from the conversation's previous turn, for a follow-up."""
    if not memory_key:
        return []
    import conversation_memory
    fault = None
    fault_id = conversation_memory.last_fault_id(memory_key)
    if fault_id and fault_lookup:
        fault = fault_lookup(fault_id)
    return assistant_intents.context_subjects(conversation_memory.recent_turns(memory_key, limit=1), fault)


def _section(name, items, view_all):
    items = list(items or [])
    if not items:
        return None
    return {"items": items[:CAPS[name]], "total": len(items), "view_all": view_all}


def _run(jobs):
    """Run lookups in parallel inside the caller's context (ship, lease)."""
    futures = {name: _pool.submit(contextvars.copy_context().run, job) for name, job in jobs.items()}
    results = {}
    for name, future in futures.items():
        done, _ = wait([future], timeout=_BUDGET_SECONDS.get(name, _DEFAULT_BUDGET))
        if not done:
            log.warning("Related %s lookup exceeded its time budget; answering without it.", name)
            continue
        try:
            results[name] = future.result()
        except Exception:
            log.warning("Related %s lookup failed; answering without it.", name, exc_info=True)
    return results


def related_resources(question, intents, primary, memory_key, session, result, context=None):
    """Sections for one answer: {"order": [...], "sections": {name: {...}}}.

    ``result`` is the answer already produced (its text names the parts and
    tools a procedure needs). A clarification asks a question back, so it
    gets no resources.
    """
    if result.get("clarification_required"):
        return {"order": [], "sections": {}, "intents": sorted(intents), "primary": primary}
    if result.get("is_fixed_fault"):
        intents = set(intents) | {"fault"}
    answer = str(result.get("response") or "")
    plan_tools = (result.get("work_answer") or {}).get("tools") or []
    work_text = f"{question}\n{answer}"
    subjects = assistant_intents.subject_terms(question)
    context = list(context if context is not None else _context(memory_key))
    names_part = False
    if ("procedure" in intents or "fault" in intents) and not set(assistant_intents.RESOURCE_INTENTS) & set(intents):
        try:
            import spare_parts
            names_part = bool(spare_parts.find_matching_part_records(answer))
        except Exception:
            log.warning("Spares catalogue unavailable for this answer.", exc_info=True)
    plan = section_plan(intents, primary, hazard=bool(hazards(work_text)), names_part=names_part)
    if not plan:
        return {"order": [], "sections": {}, "intents": sorted(intents), "primary": primary}
    scope = subjects or context
    video_query = " ".join([question] + ([] if subjects else context) + ([result["fault_name"]] if result.get("fault_name") else []))
    jobs = {}
    if "pictures" in plan:
        jobs["pictures"] = lambda: (result.get("_pictures") or _pictures(question, subjects, context, session,
                                                                       asked_for_diagram=bool(assistant_intents.diagram_types(question)) or "diagram" in question.casefold()))
    if "videos" in plan:
        jobs["videos"] = lambda: _videos(video_query, session)
    if "tools" in plan:
        jobs["tools"] = lambda: _tools(answer, plan_tools, session)
    if "spares" in plan:
        jobs["spares"] = lambda: (result.get("_spares") if result.get("_spares") is not None else
                                  _spares_for_subject(subjects or context, session) if "spare" in intents else _spares_named_in(answer, session))
    if "safety" in plan:
        jobs["safety"] = lambda: _safety(work_text, asked="safety" in intents, question=question)
    found = _run(jobs)
    phrase = " ".join(scope)
    sections = {}
    pictures = found.get("pictures")
    if pictures:
        categories = {item.get("category") for item in pictures["items"]}
        sections["pictures"] = _section("pictures", pictures["items"], {
            "screen": "visual-library", "query": phrase,
            **({"category": next(iter(categories))} if len(categories) == 1 else {})})
        if sections["pictures"]:
            sections["pictures"].update(total=pictures["total"], kind=pictures["kind"])
    for name, view_all in (("videos", {"screen": "visual-library", "media": "videos", "query": phrase}),
                           ("tools", {"screen": "tools-library", "query": phrase}),
                           ("spares", {"screen": "spares", "query": phrase}),
                           ("safety", {"screen": "safety-library"})):
        section = _section(name, found.get(name), view_all)
        if section:
            sections[name] = section
    order = [name for name in plan if name in sections]
    return {"order": order, "sections": sections, "intents": sorted(intents), "primary": primary}


def direct_answer(question, intents, primary, memory_key, session):
    """A complete answer from a library lookup alone, or None.

    Used only when the question asks for pictures or for a spare and nothing
    else (no procedure, no other resource). Returns a result dict for
    rag_server, carrying the lookup so related_resources reuses it.
    """
    asked = set(intents) & set(assistant_intents.RESOURCE_INTENTS)
    if "procedure" in intents or len(asked) != 1:
        return None
    subjects = assistant_intents.subject_terms(question)
    context = _context(memory_key)
    if asked == {"diagram"}:
        types = assistant_intents.diagram_types(question)
        found = _pictures(question, subjects, context, session,
                          asked_for_diagram=bool(types) or "diagram" in question.casefold())
        label = _subject_label(found["subjects"] or subjects or context, question)
        kind = _kind_label(types)
        shown = len(found["items"])
        more = f" Showing the closest {shown} of {found['total']}." if found["total"] > shown else ""
        if found["kind"] == "exact":
            noun = kind if "diagram" in question.casefold() or types else "pictures"
            text = f"{found['total']} {noun if found['total'] != 1 else noun.rstrip('s')} found for the {label} in the picture library.{more}"
        elif found["kind"] == "subject_only":
            text = (f"No {kind.rstrip('s')} of the {label} was found in the picture library. "
                    f"These are the nearest pictures of the {label}.{more}")
        elif found["kind"] == "type_only":
            text = (f"Which unit do you need the {kind.rstrip('s')} for? "
                    f"These {kind} are in the picture library.{more}")
        else:
            target = f"the {label}" if label else "this request"
            text = (f"No picture of {target} was found in the picture library. "
                    "Try another name for the unit, or browse Technical Library > Pictures & videos.")
        return {"response": text, "_pictures": found, "question_text": question}
    if asked == {"spare"}:
        scope = subjects or context
        rows = _spares_for_subject(scope, session)
        label = " ".join(scope) or "that part"
        if not rows:
            text = f"No spare matching “{label}” is in the spares catalogue."
        else:
            first = rows[0]
            stock = (f"{first['on_hand']} in stock" + (f", {first['required']} required" if first.get("required") not in (None, "") else ""))
            others = f" {len(rows) - 1} more catalogue part{'s' if len(rows) > 2 else ''} also match." if len(rows) > 1 else ""
            text = (f"{'Yes' if first['status'] != 'out' else 'The catalogue lists it, but none are in stock'} — "
                    f"{first['name']}{' (' + first['id'] + ')' if first['id'] else ''}: {stock}.{others}")
        return {"response": text, "_spares": rows, "question_text": question}
    return None


def warm():
    """Build the picture index ahead of the first diagram question (server startup)."""
    try:
        _pictures("diagram", [], [], None)
    except Exception:
        log.warning("Picture index warm-up failed; it will be built on first use.", exc_info=True)
