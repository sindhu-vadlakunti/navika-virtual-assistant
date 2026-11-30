"""Audit every approved Visual Guide step whose part comes from fault context.

``parts_catalog.structure_guide_steps`` assigns ``fallback_part`` (the catalog
part named in the fault title / related alarm) to any step that stays on the
fault's default machine but names no catalog part itself. Those steps are
emitted with the same ``catalog_match`` values as a part the step really
names, so Unity cannot tell them apart.

This read-only tool reproduces that exact decision and reports every affected
step before any behaviour is changed. It writes nothing outside --out.

Usage (from the repository root):
  python scripts/audit_fallback_part.py --out docs/audits
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import parts_catalog  # noqa: E402
import visual_guide_service  # noqa: E402


def _fault_context(fault):
    return " ".join([
        str(fault.get("fault_name", "")),
        str(fault.get("related_alarm", "")),
    ])


def _matched_context_term(part, context):
    terms = [part.get("part"), *(part.get("aliases") or [])]
    matched = [term for term in terms if term and parts_catalog._contains(context, term)]
    return max(matched, key=parts_catalog._term_specificity) if matched else ""


def _expected_unity_result(machine, part, action, catalog_match):
    # Mirrors AssistantServerGuideController.OnVisualGuideEvent (highlight for
    # full/machine_part, animate only for full with part+action) and the
    # exact-name GameManager server-guide path.
    if catalog_match == "full" and part and action:
        return f"{machine} loaded; {part} outlined as the step target and '{action}' animation plays"
    if catalog_match in {"full", "machine_part"} and part:
        return f"{machine} loaded; {part} outlined as the step target (no animation)"
    return f"{machine} loaded; no part highlight"


def build_report():
    faults = visual_guide_service._load_faults()
    rows = []
    totals = {"faults_with_guides": 0, "steps": 0}
    for fault in faults:
        fault_id = str(fault.get("fault_id", "")).strip()
        steps = visual_guide_service._extract_steps(fault.get("fixed_answer", ""))
        if not fault_id or not steps:
            continue
        totals["faults_with_guides"] += 1
        totals["steps"] += len(steps)

        instructions = [step.get("instruction", "") for step in steps]
        default_machine = parts_catalog._select_default_machine(fault, instructions)
        if not default_machine:
            continue
        context = _fault_context(fault)
        fallback_part = parts_catalog._matching_part(default_machine, context)
        if not fallback_part:
            continue

        emitted = parts_catalog.structure_guide_steps(fault, steps)
        for step, structured in zip(steps, emitted):
            instruction = step.get("instruction", "")
            machine = parts_catalog._select_step_machine(default_machine, instruction)
            named_part = parts_catalog._matching_part(machine, instruction)
            if named_part or machine is not default_machine:
                continue
            action = structured.get("action", "")
            catalog_match = structured.get("catalog_match", "")
            rows.append({
                "fault_id": fault_id,
                "fault_name": str(fault.get("fault_name", "")),
                "related_alarm": str(fault.get("related_alarm", "")),
                "step_number": step["step_number"],
                "instruction": instruction,
                "default_machine": str(default_machine.get("machine", "")),
                "fallback_part": str(fallback_part.get("part", "")),
                "fallback_source_term": _matched_context_term(fallback_part, context),
                "emitted": {
                    "machine": structured.get("machine", ""),
                    "part": structured.get("part", ""),
                    "action": action,
                    "catalog_match": catalog_match,
                    "parts": structured.get("parts", []),
                },
                "animation_possible": bool(catalog_match == "full" and action),
                "action_source": (
                    "verb in step text matched an authored step of the fallback part"
                    if action else ""
                ),
                "current_unity_result": _expected_unity_result(
                    structured.get("machine", ""),
                    structured.get("part", ""),
                    action,
                    catalog_match,
                ),
                "proposed_provenance": "fault_context",
                "proposed_result": "SubsystemOnly, no highlight claim, no animation (pending decision D4)",
            })

    affected_faults = sorted({row["fault_id"] for row in rows})
    summary = {
        **totals,
        "fallback_steps": len(rows),
        "fallback_faults": len(affected_faults),
        "catalog_match": dict(sorted(Counter(row["emitted"]["catalog_match"] for row in rows).items())),
        "animation_possible_steps": sum(1 for row in rows if row["animation_possible"]),
        "fallback_targets": [
            {"machine": machine, "part": part, "steps": count}
            for (machine, part), count in Counter(
                (row["default_machine"], row["fallback_part"]) for row in rows
            ).most_common()
        ],
        "fault_001_fallback_steps": sum(1 for row in rows if row["fault_id"] == "fault_001"),
    }
    per_fault = [
        {
            "fault_id": fault_id,
            "steps": [row["step_number"] for row in rows if row["fault_id"] == fault_id],
            "fallback_part": next(row["fallback_part"] for row in rows if row["fault_id"] == fault_id),
        }
        for fault_id in affected_faults
    ]
    return {"summary": summary, "per_fault": per_fault, "steps": rows}


def _markdown(report):
    summary = report["summary"]
    lines = [
        "# `fallback_part` audit (read-only baseline)",
        "",
        "Generated by `scripts/audit_fallback_part.py` from `data/fault_data.json` and the",
        "current server catalog. No behaviour has been changed.",
        "",
        "## Summary",
        "",
        f"- Approved faults with a Visual Guide: **{summary['faults_with_guides']}**",
        f"- Total steps: **{summary['steps']}**",
        f"- Steps whose part comes from `fallback_part`: **{summary['fallback_steps']}**"
        f" across **{summary['fallback_faults']}** faults",
        f"- `catalog_match` produced: {summary['catalog_match']}",
        f"- Steps where an animation becomes possible: **{summary['animation_possible_steps']}**",
        f"- fault_001 (FSU Global Failure) fallback steps: **{summary['fault_001_fallback_steps']}**",
        "",
        "### Fallback targets",
        "",
        "| Machine | Fallback part | Steps |",
        "|---|---|---|",
    ]
    lines += [
        f"| {item['machine']} | {item['part']} | {item['steps']} |"
        for item in summary["fallback_targets"]
    ]

    animated = [row for row in report["steps"] if row["animation_possible"]]
    lines += ["", "## Steps where fault context makes an animation possible", ""]
    if animated:
        lines += ["| Fault | Step | Instruction | Emitted | Current Unity result |", "|---|---|---|---|---|"]
        for row in animated:
            emitted = row["emitted"]
            lines.append(
                f"| {row['fault_id']} | {row['step_number']} | {row['instruction']} | "
                f"{emitted['machine']} / {emitted['part']} / {emitted['action']} / "
                f"{emitted['catalog_match']} | {row['current_unity_result']} |"
            )
    else:
        lines.append("None.")

    lines += [
        "",
        "## All affected steps",
        "",
        "| Fault | Fault name | Step | Instruction | Fallback (from term) | catalog_match | Action | Animation possible |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in report["steps"]:
        emitted = row["emitted"]
        lines.append(
            f"| {row['fault_id']} | {row['fault_name']} | {row['step_number']} | "
            f"{row['instruction'].replace('|', '/')} | {row['fallback_part']} "
            f"(\"{row['fallback_source_term']}\") | {emitted['catalog_match']} | "
            f"{emitted['action'] or '-'} | {'YES' if row['animation_possible'] else 'no'} |"
        )
    lines += [
        "",
        "## Proposed policy (not applied; decision D4)",
        "",
        "Provenance `fault_context` → SubsystemOnly by default, no automatic animation.",
        "Exact steps (part named in the step text) are unaffected.",
        "",
    ]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="docs/audits", help="output directory")
    args = parser.parse_args(argv)

    logging.disable(logging.INFO)
    report = build_report()
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "fallback_part_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "fallback_part_report.md").write_text(_markdown(report), encoding="utf-8")
    summary = report["summary"]
    print(
        f"fallback_part: {summary['fallback_steps']} steps in {summary['fallback_faults']} faults "
        f"(of {summary['steps']} steps / {summary['faults_with_guides']} faults); "
        f"animation possible on {summary['animation_possible_steps']}; "
        f"fault_001 affected steps: {summary['fault_001_fallback_steps']}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
