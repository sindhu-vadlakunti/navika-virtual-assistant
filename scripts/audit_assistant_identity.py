"""Audit the visual identity Quest receives for Assistant-generated guides.

Assistant guides are LLM prose, so their 3D identity comes only from
``parts_catalog.structure_assistant_steps`` matching catalog names in each
step. This read-only tool replays that exact decision over two corpora:

* every Assistant guide recorded as sent to Quest in ``media/logs/rag_server.log``
* every numbered Assistant answer stored in the conversation records

and reports how each step would resolve today, every step that stays
text-only on Quest, and every acronym in those steps that the catalog does
not know (the usual reason a step that names a unit still resolves to none).
It writes nothing outside --out.

Usage (from the repository root):
  python scripts/audit_assistant_identity.py --out docs/audits
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import parts_catalog  # noqa: E402
import work_answer  # noqa: E402
from storage_resolver import persistent_root  # noqa: E402

LOG_FILE = ROOT / "media" / "logs" / "rag_server.log"
_SENT_RE = re.compile(r"Visual Guide step sent to Quest: .*? step_json=(\{.*\})\s*$")
_ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,6}\b")
# Upper-case words that are ordinary English or units, not equipment names.
_NOT_EQUIPMENT = {"ON", "OFF", "OK", "AC", "DC", "LED", "PPE", "NOTE", "IF", "AND", "OR", "THE", "TO", "V", "A"}


def _logged_guides():
    """Assistant guides as sent to Quest, keyed by guide_id, steps in order."""
    guides = OrderedDict()
    if not LOG_FILE.exists():
        return guides
    with LOG_FILE.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = _SENT_RE.search(line)
            if not match:
                continue
            try:
                payload = json.loads(match.group(1))
            except json.JSONDecodeError:
                continue
            guide_id = payload.get("session", {}).get("guide_id", "")
            step = payload.get("step", {})
            if not guide_id.startswith("vg_assistant_"):
                continue
            steps = guides.setdefault(guide_id, {})
            steps[int(step.get("current_step") or 0)] = {
                "instruction": str(step.get("instruction", "")),
                "sent_machine": str(step.get("machine", "")),
                "sent_part": str(step.get("part", "")),
                "total": int(step.get("total_steps") or 0),
                "at": line[:19],
            }
    return guides


def _conversation_guides():
    """Numbered Assistant answers from every conversation store."""
    guides = OrderedDict()
    for path in sorted(persistent_root().glob("**/conversations/records.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for conversation in data.get("conversations", []):
            for message in conversation.get("messages", []):
                if message.get("role") != "assistant":
                    continue
                steps = work_answer.build_work_answer({"response": message.get("content", "")})["steps"]
                if steps:
                    guides[f"conversation:{message.get('id', '')}"] = [s["instruction"] for s in steps]
    return guides


def _catalog_terms():
    terms = set()
    for machine in parts_catalog.load_catalog()["machines"]:
        terms.add(parts_catalog._normalize(machine.get("machine", "")))
        for part in machine.get("parts", []):
            for term in [part.get("part"), *(part.get("aliases") or [])]:
                if term:
                    terms.add(parts_catalog._normalize(term))
    return terms


def build_report():
    corpora = {}
    for guide_id, steps in _logged_guides().items():
        # Only complete guides: subsystem context depends on neighbouring steps.
        ordered = [steps[n] for n in sorted(steps)]
        if ordered and len(ordered) == ordered[0]["total"]:
            corpora[guide_id] = ordered
    for guide_id, instructions in _conversation_guides().items():
        corpora[guide_id] = [{"instruction": text, "sent_machine": None, "sent_part": None, "at": ""}
                             for text in instructions]

    terms = _catalog_terms()
    outcome = Counter()
    unknown = Counter()
    unknown_examples = {}
    rows = []
    seen_instructions = set()
    for guide_id, steps in corpora.items():
        resolved = parts_catalog.structure_assistant_steps([s["instruction"] for s in steps])
        for index, (step, identity) in enumerate(zip(steps, resolved), start=1):
            key = (step["instruction"], identity["machine"], identity["part"])
            if key in seen_instructions:
                continue
            seen_instructions.add(key)
            outcome[identity["catalog_match"]] += 1
            for token in set(_ACRONYM_RE.findall(step["instruction"])):
                if token in _NOT_EQUIPMENT or parts_catalog._normalize(token) in terms:
                    continue
                unknown[token] += 1
                unknown_examples.setdefault(token, step["instruction"])
            rows.append({
                "guide": guide_id,
                "step": index,
                "instruction": step["instruction"],
                "sent": None if step["sent_machine"] is None else f"{step['sent_machine']}/{step['sent_part']}",
                "machine": identity["machine"],
                "part": identity["part"],
                "component_id": identity.get("component_id", ""),
                "catalog_match": identity["catalog_match"],
                "subsystem_source": identity.get("subsystem_source", ""),
                "at": step["at"],
            })
    return {
        "catalog": parts_catalog.catalog_fingerprint(),
        "catalog_machines": sorted(m.get("machine", "") for m in parts_catalog.load_catalog()["machines"]),
        "guides": len(corpora),
        "outcome": dict(outcome),
        "unknown_acronyms": [
            {"token": token, "count": count, "example": unknown_examples[token]}
            for token, count in unknown.most_common()
        ],
        "steps": rows,
    }


def _markdown(report):
    lines = [
        "# Assistant guide identity audit",
        "",
        f"Catalog `{report['catalog']}` with machines: {', '.join(report['catalog_machines'])}.",
        f"Guides replayed: {report['guides']} (logged Quest sends + stored Assistant answers).",
        "Each distinct step is resolved with today's `structure_assistant_steps`.",
        "",
        "## Outcome per distinct step",
        "",
        "| catalog_match | Quest result | steps |",
        "|---|---|---|",
    ]
    meaning = {
        "machine_part": "subsystem loaded, part highlighted",
        "machine_only": "subsystem overview, no part",
        "none": "text only",
        "full": "highlight + animation (never for Assistant guides)",
    }
    for match in ("machine_part", "machine_only", "none", "full"):
        lines.append(f"| {match} | {meaning[match]} | {report['outcome'].get(match, 0)} |")
    lines += ["", "## Acronyms the catalog does not know", "",
              "Steps naming these resolve to nothing for that word. Add real equipment as a",
              "catalog part or alias; ignore words that are not equipment.", "",
              "| token | steps | example |", "|---|---|---|"]
    for item in report["unknown_acronyms"]:
        lines.append(f"| {item['token']} | {item['count']} | {item['example']} |")
    lines += ["", "## Steps that stay text only on Quest", "", "| guide | step | instruction |", "|---|---|---|"]
    for row in report["steps"]:
        if row["catalog_match"] == "none":
            lines.append(f"| {row['guide'][:24]} | {row['step']} | {row['instruction']} |")
    lines += ["", "## Steps sent empty but resolvable today", "",
              "Logged sends with no machine that now resolve (the disabled-identity setting).", "",
              "| sent at | instruction | now |", "|---|---|---|"]
    for row in report["steps"]:
        if row["sent"] == "/" and row["catalog_match"] != "none":
            lines.append(f"| {row['at']} | {row['instruction']} | {row['machine']} / {row['part'] or '-'} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="docs/audits", help="Directory for the report files.")
    args = parser.parse_args()
    logging.disable(logging.INFO)

    report = build_report()
    out = (ROOT / args.out) if not Path(args.out).is_absolute() else Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "assistant_identity_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "assistant_identity_report.md").write_text(_markdown(report), encoding="utf-8")
    print(f"Guides: {report['guides']}  outcome: {report['outcome']}")
    print("Unknown acronyms: " + ", ".join(f"{i['token']}({i['count']})" for i in report["unknown_acronyms"][:20]))
    print(f"Wrote {out / 'assistant_identity_report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
