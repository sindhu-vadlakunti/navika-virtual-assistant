"""Searchable index over the Pictures library, for Assistant answers.

The Assistant used to search only the text knowledge base, so a diagram
request could never find a picture. Pictures carry no caption of their own:
each is a file name inside a manual's folder. This index makes them
searchable from what does exist:

* the file name, split into words ("Functional_Block_Diagram_of_PAU-I"),
* the manual (folder) name,
* for number-only file names ("10-1.jpg"), the text of that page of the
  same manual, taken from the knowledge-base chunks -- but only for a
  manual whose chunks clearly line up with its picture numbers. A manual
  that does not line up is skipped and reported, never guessed.

Abbreviations found in picture names ("Frequency Synthesizer Unit FSU")
and the subsystem list let "FSU" find "Frequency Synthesizer Unit".
"""

import hashlib
import logging
import re
import threading
from urllib.parse import quote

import assistant_intents

log = logging.getLogger(__name__)

# Words that mark a picture as a diagram of some kind.
DIAGRAM_WORDS = {
    "diagram", "diagrams", "schematic", "schematics", "block", "circuit", "circuits", "wiring",
    "layout", "layouts", "drawing", "drawings", "interconnection", "connection", "connections",
    "flow", "exploded", "routing", "configuration", "distribution",
}
_NUMERIC_NAME = re.compile(r"^(\d+)(?:[-.](\d+))?(?:\s*\(\d+\))?$")
_ALIGNMENT_MIN = 0.6  # share of a manual's numbered pictures whose page exists in its chunks

_lock = threading.Lock()
_index = {"key": None, "docs": [], "aliases": {}}
_pages = {"source": None, "by_manual": {}, "coverage": {}}


def _manual_key(text):
    text = re.sub(r"(?:[_ ]images?)$", "", str(text or ""), flags=re.I)
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def _words(text):
    """Words of a picture or manual name, splitting camelCase as well."""
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text or ""))
    return assistant_intents.tokens(spaced.replace("_", " "))


def _find_aliases(names):
    """Abbreviation -> its spelled-out words, read from names such as
    "Frequency_Synthesizer_Unit_FSU_Replacement" or "Digital Receiver Card (DRC)"."""
    aliases = {}
    for name in names:
        parts = re.findall(r"[A-Za-z][A-Za-z0-9]*", str(name or "").replace("_", " "))
        for index, part in enumerate(parts):
            if not (2 <= len(part) <= 6 and part.isupper()):
                continue
            words = parts[max(0, index - len(part)):index]
            if len(words) == len(part) and "".join(word[0] for word in words).upper() == part:
                aliases.setdefault(part.casefold(), tuple(word.casefold() for word in words))
    return aliases


def _page_texts(chunk_source):
    """(manual key, page) -> joined chunk text; built once per chunk set."""
    if chunk_source is None:
        return {}
    documents, metadatas = chunk_source()
    marker = (id(documents), len(documents))
    if _pages["source"] == marker:
        return _pages["by_manual"]
    by_manual = {}
    for text, meta in zip(documents, metadatas):
        meta = meta or {}
        source = meta.get("_raw_source_file") or meta.get("source_file") or ""
        stem = re.sub(r"\.[a-z0-9]{2,5}$", "", str(source).replace("\\", "/").rsplit("/", 1)[-1], flags=re.I)
        try:
            page = int(meta.get("page"))
        except (TypeError, ValueError):
            continue
        by_manual.setdefault(_manual_key(stem), {}).setdefault(page, []).append(str(text or ""))
    _pages.update(source=marker, by_manual={key: {page: " ".join(texts) for page, texts in pages.items()}
                                            for key, pages in by_manual.items()})
    return _pages["by_manual"]


def _thumbnail(item):
    url = item.get("url") or ""
    if url.startswith("/imports/"):
        return url + "/thumbnail"
    return "/library/images/thumbnail?url=" + quote(url, safe="")


def _build(items, chunk_source, subsystems):
    import reference_gallery
    pages = _page_texts(chunk_source)
    numbered = {}
    for item in items:
        match = _NUMERIC_NAME.match(str(item.get("name") or "").strip())
        if match and item.get("category"):
            numbered.setdefault(item["category"], []).append(int(match.group(1)))
    coverage = {}
    aligned = {}
    for category, numbers in numbered.items():
        manual_pages = pages.get(_manual_key(category), {})
        found = sum(1 for number in numbers if number in manual_pages)
        ratio = found / len(numbers) if numbers else 0
        coverage[category] = {"numbered": len(numbers), "with_page_text": found if ratio >= _ALIGNMENT_MIN else 0,
                              "aligned": ratio >= _ALIGNMENT_MIN, "chunk_pages": len(manual_pages)}
        if ratio >= _ALIGNMENT_MIN:
            aligned[category] = manual_pages
    _pages["coverage"] = coverage
    docs = []
    for item in items:
        name = str(item.get("name") or "")
        category = str(item.get("category") or "")
        provenance = item.get("_provenance") or item.get("provenance") or {}
        manual = reference_gallery._clean_label(category).replace("_", " ") if category else str(provenance.get("ship_name") or provenance.get("source_name") or "Imported")
        page = None
        page_words = set()
        match = _NUMERIC_NAME.match(name.strip())
        if match and category in aligned:
            page = int(match.group(1))
            page_words = set(assistant_intents.tokens(aligned[category].get(page, "")))
        docs.append({
            "name_words": set(_words(name)), "manual_words": set(_words(manual)), "page_words": page_words,
            "item": {"name": name, "manual": manual, "category": category, "page": page,
                     "url": item.get("url"), "thumbnail_url": _thumbnail(item),
                     "provenance": {"source": provenance.get("source") or "default",
                                    **({"ship_name": provenance.get("ship_name") or provenance.get("source_name")}
                                       if provenance.get("source") == "imported" else {})}},
        })
    names = [item.get("name") for item in items] + [f"{row.get('full_name', '')} {row.get('code', '')}" for row in subsystems]
    aliases = _find_aliases(names)
    for row in subsystems:
        code = str(row.get("code") or "").casefold()
        full = tuple(word for word in _words(re.sub(r"\(.*?\)", "", row.get("full_name") or "")) if word not in {"and", "of", "the"})
        if code and full:
            aliases.setdefault(code, full)
    log.info("Picture index: knowledge-base sources with page numbers: %s",
             {key: len(value) for key, value in sorted(pages.items())})
    logged = {key: value for key, value in coverage.items() if value["numbered"]}
    log.info("Picture index: %d pictures, %d abbreviations; page text for number-named pictures: %s",
             len(docs), len(aliases), {key: f"{v['with_page_text']}/{v['numbered']}" for key, v in logged.items()})
    return docs, aliases


def _ensure(items, chunk_source, subsystems):
    key = hashlib.sha256("\n".join(f"{item.get('url')}|{item.get('name')}" for item in items).encode()).hexdigest()
    with _lock:
        if _index["key"] != key or (chunk_source is not None and _pages["source"] is None):
            docs, aliases = _build(items, chunk_source, subsystems)
            _index.update(key=key, docs=docs, aliases=aliases)
        return _index["docs"], _index["aliases"]


def coverage():
    """Per manual: how many number-named pictures got page text, for reporting."""
    return dict(_pages["coverage"])


def _concepts(terms, aliases):
    """Each subject term with its alternative spellings (FSU / frequency synthesizer unit)."""
    concepts = []
    for term in terms:
        alternatives = [(term,)]
        if term in aliases:
            alternatives.append(aliases[term])
        concepts.append((term, alternatives))
    return concepts


def _hit(alternatives, words):
    return any(all(part in words for part in alternative) for alternative in alternatives)


def search(subjects, context_subjects, types, items, chunk_source=None, subsystems=(), limit=4, asked_for_diagram=True):
    """Pictures for a request.

    Returns {"items", "total", "kind", "subjects"} where kind is:
      "exact"        -- pictures of the subject that are the kind asked for,
      "subject_only" -- pictures of the subject, but not that kind (nearest),
      "type_only"    -- no subject at all: diagrams of the asked kind,
      "none"         -- a subject was named but no picture of it exists.
    """
    docs, aliases = _ensure(list(items), chunk_source, list(subsystems))
    own = _concepts(subjects, aliases)
    context = _concepts([term for term in context_subjects if term not in subjects], aliases)
    concepts = [(name, alts, 1.0) for name, alts in own] + [(name, alts, 0.8) for name, alts in context]
    wanted_types = set(types)
    scored = []
    for doc in docs:
        subject_score, matched = 0.0, []
        for name, alternatives, weight in concepts:
            if _hit(alternatives, doc["name_words"]):
                subject_score += 10 * weight
            elif _hit(alternatives, doc["page_words"]):
                subject_score += 4 * weight
            elif _hit(alternatives, doc["manual_words"]):
                subject_score += 3 * weight
            else:
                continue
            matched.append(name)
        if wanted_types:
            type_hit = bool(wanted_types & doc["name_words"]) or bool(wanted_types & doc["page_words"])
            type_score = 6 if wanted_types & doc["name_words"] else 2 if type_hit else 0
        else:
            type_hit = bool(DIAGRAM_WORDS & doc["name_words"]) if asked_for_diagram else True
            type_score = 3 if DIAGRAM_WORDS & doc["name_words"] else 0
        scored.append((subject_score, type_hit, type_score, matched, doc["item"]))

    def ranked(rows):
        return [row[4] for row in sorted(rows, key=lambda row: (-(row[0] + row[2]), row[4]["manual"].casefold(), row[4]["name"].casefold()))]

    if concepts:
        with_subject = [row for row in scored if row[0] > 0]
        exact = [row for row in with_subject if row[1]]
        if exact:
            found, kind = ranked(exact), "exact"
        elif with_subject:
            found, kind = ranked(with_subject), "subject_only"
        else:
            found, kind = [], "none"
        names = list(dict.fromkeys(name for row in (exact or with_subject) for name in row[3]))
    else:
        typed = [row for row in scored if row[2] > 0 and (row[1] or not wanted_types)]
        found, kind, names = ranked(typed), ("type_only" if typed else "none"), []
    return {"items": found[:limit], "total": len(found), "kind": kind, "subjects": names}
