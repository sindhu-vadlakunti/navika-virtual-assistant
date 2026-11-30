"""Map fixed-fault instructions to Unity's approved machine/part/action catalog.

Two catalog formats are accepted:

* legacy ``parts.json`` (``{"machines": [{"machine", "parts": [...]}]}``),
  hand-maintained today;
* the Unity-generated component catalog (``schema_version`` 2,
  ``data/navika_component_catalog.json``) exported by
  ``Navika/Visual Guidance/Export Server Component Catalog``. It is used only
  when that file exists, so adding it is an explicit, reviewable activation.

Component IDs follow the shared rule ``<SUBSYSTEM>.<LOCAL>`` (uppercase
``[A-Z0-9_]``). A part without an explicit ID gets a legacy-derived ID from
its subsystem and canonical name; Unity derives the same value.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata
from functools import lru_cache
from storage_resolver import path as storage_path
from pathlib import Path


log = logging.getLogger("parts_catalog")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
LEGACY_CATALOG_FILE = storage_path('parts')
GENERATED_CATALOG_FILE = storage_path('component_catalog')
# Chosen once at import: the generated catalog activates only when present.
CATALOG_FILE = GENERATED_CATALOG_FILE if GENERATED_CATALOG_FILE.exists() else LEGACY_CATALOG_FILE

# component_source values (identity provenance). Only catalog_exact and
# catalog_alias are eligible for an exact visual target that may animate.
SOURCE_CATALOG_EXACT = "catalog_exact"
SOURCE_CATALOG_ALIAS = "catalog_alias"
SOURCE_APPROVED_LOGICAL = "approved_logical"
SOURCE_FAULT_CONTEXT = "fault_context"
SOURCE_NONE = "none"


def id_segment(value):
    """Shared ID segment rule: uppercase ASCII letters/digits, '_' separators."""
    return "_".join(re.findall(r"[A-Z0-9]+", unicodedata.normalize("NFKD", str(value or "")).upper()))


def derive_component_id(subsystem, part_name):
    """Legacy-derived component ID, identical to Unity's ComponentIds.LegacyDerive."""
    subsystem_segment = id_segment(subsystem)
    part_segment = id_segment(part_name)
    return f"{subsystem_segment}.{part_segment}" if subsystem_segment and part_segment else ""


def _normalize(value):
    text = unicodedata.normalize("NFKD", str(value or "")).casefold()
    text = text.replace("-", " ")
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _contains(text, term):
    normalized_text = _normalize(text)
    normalized_term = _normalize(term)
    if not normalized_term:
        return False
    if re.search(rf"(?:^|\s){re.escape(normalized_term)}(?:$|\s)", normalized_text):
        return True
    # Treat re-insert/reinsert and similar punctuation-only variations as equal,
    # but never compact-match short values such as ON, I, or O.
    return len(normalized_term.replace(" ", "")) >= 4 and (
        normalized_term.replace(" ", "") in normalized_text.replace(" ", "")
    )


def _term_specificity(term):
    raw = str(term or "").strip()
    normalized = _normalize(raw)
    alphanumeric = re.sub(r"[^A-Za-z0-9]", "", raw)
    acronym_bonus = 1_000 if len(alphanumeric) >= 2 and alphanumeric.isupper() else 0
    return acronym_bonus + len(normalized.split()) * 100


@lru_cache(maxsize=4)
def _read_catalog(path, modified_ns, size):
    del modified_ns, size
    try:
        raw = Path(path).read_bytes()
        data = json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        log.exception("Parts catalog could not be loaded: file=%s", path)
        return {"machines": [], "fingerprint": "unreadable"}
    if isinstance(data, dict) and int(data.get("schema_version") or 0) >= 2:
        machines = _machines_from_component_catalog(data)
        fingerprint = str(data.get("catalog_version") or "")[:12] or hashlib.sha256(raw).hexdigest()[:12]
    else:
        machines = data.get("machines") if isinstance(data, dict) else None
        machines = machines if isinstance(machines, list) else []
        fingerprint = hashlib.sha256(raw).hexdigest()[:12]
    # Logged once per catalog file version (this function is cached on the
    # file's mtime/size), so every guide can be traced to the vocabulary used.
    log.info(
        "Parts catalog loaded: file=%s sha256=%s machines=%d parts=%d",
        path,
        fingerprint,
        len(machines),
        sum(len(machine.get("parts", [])) for machine in machines if isinstance(machine, dict)),
    )
    return {"machines": machines, "fingerprint": fingerprint}


def _machines_from_component_catalog(data):
    """Convert a schema-2 Unity component catalog into the matcher's shape.

    Exact components become ``parts`` (keeping their stable ``id``); only
    approved logical components become ``logical``. Inferred or candidate
    relationships are never present in an exported catalog.
    """
    machines = []
    for subsystem in data.get("subsystems") or []:
        if not isinstance(subsystem, dict):
            continue
        machine_name = str(subsystem.get("legacy_name") or subsystem.get("id") or "").strip()
        if not machine_name:
            continue
        parts, logical = [], []
        for component in subsystem.get("components") or []:
            if not isinstance(component, dict):
                continue
            visual = str(component.get("visual") or "")
            if visual == "exact":
                if component.get("id_status") == "collision":
                    continue
                parts.append({
                    "part": str(component.get("legacy_name") or component.get("display_name") or ""),
                    "id": str(component.get("id") or ""),
                    "aliases": list(component.get("aliases") or []),
                    "steps": list(component.get("steps") or []),
                })
            elif visual in {"logical_only", "proxy"}:
                logical.append({
                    "id": str(component.get("id") or ""),
                    "display_name": str(component.get("display_name") or ""),
                    "aliases": list(component.get("aliases") or []),
                })
        machines.append({
            "machine": machine_name,
            "id": str(subsystem.get("id") or ""),
            "parts": parts,
            "logical": logical,
        })
    return machines


def catalog_fingerprint():
    """Short SHA-256 of the catalog file currently used for identity mapping."""
    try:
        CATALOG_FILE.stat()
    except OSError:
        return "missing"
    return load_catalog().get("fingerprint", "unknown")


def load_catalog():
    try:
        stat = CATALOG_FILE.stat()
    except OSError:
        return {"machines": [], "fingerprint": "missing"}
    return _read_catalog(str(CATALOG_FILE.resolve()), stat.st_mtime_ns, stat.st_size)


def _machine_map():
    return {
        _normalize(machine.get("machine")): machine
        for machine in load_catalog()["machines"]
        if isinstance(machine, dict) and machine.get("machine")
    }


def _matching_part_details(machine, instruction):
    matches = []
    for index, part in enumerate(machine.get("parts", [])):
        if not isinstance(part, dict) or not part.get("part"):
            continue
        terms = [part["part"], *(part.get("aliases") or [])]
        matched_terms = [term for term in terms if _contains(instruction, term)]
        if matched_terms:
            best_term = max(matched_terms, key=_term_specificity)
            normalized_instruction = _normalize(instruction)
            position = normalized_instruction.find(_normalize(best_term))
            matches.append((
                -_term_specificity(best_term),
                position if position >= 0 else 10_000,
                -len(_normalize(best_term)),
                index,
                part,
            ))
    return min(matches) if matches else None


def _matching_part(machine, instruction):
    details = _matching_part_details(machine, instruction)
    return details[-1] if details else None


def _matching_parts(machine, instruction):
    """Returns every distinct catalog part named anywhere in instruction.

    Unlike _matching_part_details (which ranks by specificity to pick the
    single most authoritative part for the legacy `part` field),
    this returns one entry per part definition that has any matching term,
    ordered by where its best term first appears in the text. This is what
    lets a step such as "remove the ECBU, LOSU, and Frequency Synthesizer
    Unit" resolve all three named parts instead of only the strongest one.
    """
    matches = []
    for index, part in enumerate(machine.get("parts", [])):
        if not isinstance(part, dict) or not part.get("part"):
            continue
        terms = [part["part"], *(part.get("aliases") or [])]
        matched_terms = [term for term in terms if _contains(instruction, term)]
        if not matched_terms:
            continue
        best_term = max(matched_terms, key=_term_specificity)
        normalized_instruction = _normalize(instruction)
        position = normalized_instruction.find(_normalize(best_term))
        matches.append((position if position >= 0 else 10_000, index, part))
    matches.sort(key=lambda item: (item[0], item[1]))
    return [item[-1] for item in matches]


def _matching_action(part, instruction):
    matches = []
    for index, action in enumerate(part.get("steps", [])):
        if not isinstance(action, dict) or not action.get("name"):
            continue
        terms = [action["name"], *(action.get("aliases") or [])]
        matched_terms = [term for term in terms if _contains(instruction, term)]
        if matched_terms:
            best_term = max(matched_terms, key=lambda item: len(_normalize(item)))
            normalized_instruction = _normalize(instruction)
            position = normalized_instruction.find(_normalize(best_term))
            matches.append((position if position >= 0 else 10_000, -len(_normalize(best_term)), index, action))
    if not matches:
        return ""
    return str(min(matches)[-1]["name"])


def _select_default_machine(fault, guide_instructions):
    machines = _machine_map()
    candidates = [
        fault.get("subsystem"),
        str(fault.get("fault_id", "")).split("_", 1)[0],
    ]
    for candidate in candidates:
        selected = machines.get(_normalize(candidate))
        if selected:
            return selected

    # Legacy fault IDs such as fault_001 do not identify their subsystem.
    # Choose the machine with the largest number of explicit catalog-part
    # mentions across the fault title and complete guide.
    context = " ".join([
        str(fault.get("fault_name", "")),
        *[str(item or "") for item in guide_instructions],
    ])
    ranked = []
    for index, machine in enumerate(machines.values()):
        score = int(_contains(context, machine.get("machine", ""))) * 2
        score += sum(
            1
            for part in machine.get("parts", [])
            if any(_contains(context, term) for term in [part.get("part"), *(part.get("aliases") or [])])
        )
        if score:
            ranked.append((-score, index, machine))
    return min(ranked)[-1] if ranked else None


def _select_step_machine(default_machine, instruction):
    machines = list(_machine_map().values())
    explicit = [
        machine for machine in machines
        if _contains(instruction, machine.get("machine", ""))
    ]
    if explicit:
        # Prefer the longest explicit machine code, then its catalog order.
        return max(explicit, key=lambda item: len(_normalize(item.get("machine", ""))))

    part_matches = []
    for catalog_index, machine in enumerate(machines):
        details = _matching_part_details(machine, instruction)
        if details:
            negative_specificity, position, negative_length, part_index, part = details
            default_priority = 0 if machine is default_machine else 1
            part_matches.append(
                (
                    negative_specificity,
                    position,
                    negative_length,
                    default_priority,
                    catalog_index,
                    part_index,
                    machine,
                    part,
                )
            )
    if not part_matches:
        return default_machine
    best = min(part_matches)
    selected_machine = best[-2]
    specificity = -best[0]
    # Do not jump to another machine merely because of a generic word such as
    # switch, fan, cover, or circuit breaker. Cross-machine inference without
    # an explicit machine code requires a catalog acronym such as GCBU/ECBU.
    if selected_machine is not default_machine and specificity < 1_000:
        return default_machine
    return selected_machine


def _subsystem_id(machine):
    return str(machine.get("id") or "") or id_segment(machine.get("machine", ""))


def _component_id(machine, part):
    return str(part.get("id") or "") or derive_component_id(_subsystem_id(machine), part.get("part", ""))


def _match_source(part, instruction):
    """catalog_exact when the canonical name itself is in the text, else alias."""
    return SOURCE_CATALOG_EXACT if _contains(instruction, part.get("part", "")) else SOURCE_CATALOG_ALIAS


def _matching_logical(machine, instruction):
    """Approved logical component (no exact model) explicitly named in text."""
    matches = []
    for index, component in enumerate(machine.get("logical") or []):
        terms = [component.get("display_name"), *(component.get("aliases") or [])]
        matched = [term for term in terms if term and _contains(instruction, term)]
        if matched and component.get("id"):
            matches.append((-max(_term_specificity(term) for term in matched), index, component))
    return min(matches)[-1] if matches else None


def _identity_fields(subsystem_id, component_id, source):
    return {"subsystem_id": subsystem_id, "component_id": component_id, "component_source": source}


def structure_guide_steps(fault, steps, include_identity=False):
    """Return one catalog-safe structure for each ordered English step.

    With ``include_identity`` each step (and each ``parts`` entry) also carries
    ``subsystem_id``, ``component_id`` and ``component_source``. The legacy
    fields are identical either way.
    """
    instructions = [step.get("instruction", "") for step in steps]
    default_machine = _select_default_machine(fault, instructions)
    if not default_machine:
        empty = {"machine": "", "part": "", "action": "", "catalog_match": "none", "parts": []}
        if include_identity:
            empty.update(_identity_fields("", "", SOURCE_NONE))
        return [dict(empty) for _ in steps]

    fault_context = " ".join([
        str(fault.get("fault_name", "")),
        str(fault.get("related_alarm", "")),
    ])
    fallback_part = _matching_part(default_machine, fault_context)
    result = []
    for step in steps:
        instruction = step.get("instruction", "")
        machine = _select_step_machine(default_machine, instruction)
        part = _matching_part(machine, instruction)
        # An approved logical component named in the step is the step's real
        # target, so the fault-title fallback must not replace it.
        logical = None if part else _matching_logical(machine, instruction)
        part_from_fault_context = False
        if not part and not logical and machine is default_machine:
            part = fallback_part
            part_from_fault_context = part is not None
        # A part inherited from the fault title was not named by this step, so
        # a verb in the step ("Remove Key", "remove upper cap") must never
        # authorize animating it. Its highlight is kept for now (decision D4).
        action = _matching_action(part, instruction) if part and not part_from_fault_context else ""
        match = "full" if part and action else "machine_part" if part else "machine_only"

        # `part`/`action`/`catalog_match` above stay single-valued for older
        # clients. `parts` additionally carries every part this step actually
        # named, each with its own resolved action, so a step naming several
        # parts (e.g. "remove the ECBU, LOSU, and Frequency Synthesizer
        # Unit") can highlight and animate all of them instead of only the
        # single most specific one.
        matched_parts = _matching_parts(machine, instruction)
        if not matched_parts and part:
            matched_parts = [part]
        parts_payload = []
        seen_part_names = set()
        for matched in matched_parts:
            name = str(matched.get("part", ""))
            key = name.strip().casefold()
            if not name or key in seen_part_names:
                continue
            seen_part_names.add(key)
            matched_action = "" if part_from_fault_context else _matching_action(matched, instruction)
            entry = {
                "part": name,
                "action": matched_action,
                "catalog_match": "full" if matched_action else "machine_part",
            }
            if include_identity:
                entry.update(_identity_fields(
                    _subsystem_id(machine),
                    _component_id(machine, matched),
                    SOURCE_FAULT_CONTEXT if part_from_fault_context else _match_source(matched, instruction),
                ))
            parts_payload.append(entry)

        structured = {
            "machine": str(machine.get("machine", "")),
            "part": str(part.get("part", "")) if part else "",
            "action": action,
            "catalog_match": match,
            "parts": parts_payload,
        }
        if include_identity:
            if part:
                identity = _identity_fields(
                    _subsystem_id(machine),
                    _component_id(machine, part),
                    SOURCE_FAULT_CONTEXT if part_from_fault_context else _match_source(part, instruction),
                )
            else:
                identity = _identity_fields(
                    _subsystem_id(machine),
                    str(logical.get("id")) if logical else "",
                    SOURCE_APPROVED_LOGICAL if logical else SOURCE_NONE,
                )
            structured.update(identity)
        result.append(structured)
    return result


# A single generic word (fan, switch, cover, key, door...) is never specific
# enough to identify a component from generated prose; an acronym (ECBU, RPG)
# or a multi-word catalog name is.
_ASSISTANT_MIN_SPECIFICITY = 200


def _specific_named_parts(machine, instruction):
    """Catalog parts named in text by a sufficiently specific term, in text order."""
    named = []
    for part in _matching_parts(machine, instruction):
        terms = [part.get("part"), *(part.get("aliases") or [])]
        matched = [term for term in terms if term and _contains(instruction, term)]
        if matched and max(_term_specificity(term) for term in matched) >= _ASSISTANT_MIN_SPECIFICITY:
            named.append(part)
    return named


def structure_assistant_steps(instructions):
    """Deterministic identity for Assistant-generated (LLM) guide steps.

    Stricter than structure_guide_steps: only components explicitly named by a
    specific catalog term count, a subsystem is used only when it is named or
    uniquely owns the named component, there is no fault-context fallback, and
    ``action`` is always empty -- Assistant prose never authorizes animation.
    """
    machines = list(_machine_map().values())
    result = []
    for instruction in instructions:
        instruction = str(instruction or "")
        explicit = [m for m in machines if _contains(instruction, m.get("machine", ""))]
        machine = max(explicit, key=lambda item: len(_normalize(item.get("machine", "")))) if explicit else None
        if machine is not None:
            named = _specific_named_parts(machine, instruction)
        else:
            owners = [(m, _specific_named_parts(m, instruction)) for m in machines]
            owners = [(m, parts) for m, parts in owners if parts]
            machine, named = owners[0] if len(owners) == 1 else (None, [])

        logical = None
        if machine is not None and not named:
            logical = _matching_logical(machine, instruction)

        if machine is None:
            structured = {"machine": "", "part": "", "action": "", "catalog_match": "none", "parts": []}
            structured.update(_identity_fields("", "", SOURCE_NONE))
            structured["subsystem_source"] = ""
            result.append(structured)
            continue

        subsystem_id = _subsystem_id(machine)
        parts_payload = [
            {
                "part": str(part.get("part", "")),
                "action": "",
                "catalog_match": "machine_part",
                **_identity_fields(subsystem_id, _component_id(machine, part), _match_source(part, instruction)),
            }
            for part in named
        ]
        primary = named[0] if named else None
        structured = {
            "machine": str(machine.get("machine", "")),
            "part": str(primary.get("part", "")) if primary else "",
            "action": "",
            "catalog_match": "machine_part" if primary else "machine_only",
            "parts": parts_payload,
        }
        if primary:
            structured.update(_identity_fields(
                subsystem_id, _component_id(machine, primary), _match_source(primary, instruction)))
        else:
            structured.update(_identity_fields(
                subsystem_id,
                str(logical.get("id")) if logical else "",
                SOURCE_APPROVED_LOGICAL if logical else SOURCE_NONE,
            ))
        structured["subsystem_source"] = SUBSYSTEM_SOURCE_STEP_TEXT
        result.append(structured)
    _apply_guide_subsystem_context(result)
    return result


# subsystem_source values for Assistant guides: the step named the subsystem
# (or a component only it owns), or the subsystem was inherited from the
# guide's other steps so the operator keeps a subsystem overview.
SUBSYSTEM_SOURCE_STEP_TEXT = "step_text"
SUBSYSTEM_SOURCE_GUIDE_CONTEXT = "guide_context"


def _apply_guide_subsystem_context(steps):
    """Give steps that name no subsystem the subsystem of the guide around them.

    A step such as "Remove and re-insert the DRC" names no catalog subsystem,
    but the guide it belongs to may ("Check the RPG / PCR cabinet"). Showing
    that subsystem's overview is better than an empty scene. Only a subsystem
    is inherited -- never a component, highlight or action:

    * the guide identifies exactly one subsystem -> every unidentified step
      uses it;
    * it identifies several -> the most recent earlier one, else the next one;
    * it identifies none -> steps stay text-only.
    """
    identified = [index for index, step in enumerate(steps) if step.get("machine")]
    if not identified:
        return

    for index, step in enumerate(steps):
        if step.get("machine"):
            continue
        earlier = [i for i in identified if i < index]
        source_index = earlier[-1] if earlier else next(i for i in identified if i > index)
        source = steps[source_index]
        step.update({
            "machine": source["machine"],
            "part": "",
            "action": "",
            "catalog_match": "machine_only",
            "parts": [],
            "subsystem_id": source.get("subsystem_id", ""),
            "component_id": "",
            "component_source": SOURCE_NONE,
            "subsystem_source": SUBSYSTEM_SOURCE_GUIDE_CONTEXT,
        })


def catalog_summary():
    machines = load_catalog()["machines"]
    return {
        "machines": len(machines),
        "parts": sum(len(machine.get("parts", [])) for machine in machines),
        "actions": sum(
            len(part.get("steps", []))
            for machine in machines
            for part in machine.get("parts", [])
        ),
    }
