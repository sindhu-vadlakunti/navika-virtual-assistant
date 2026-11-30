"""Snapshot the structured Visual Guide identity of every approved fault.

Read-only baseline tool for the visual-guidance resolution work. It builds
each approved guide through the same code path the live server uses
(``visual_guide_service.get_guide``) and records only the structured visual
fields Unity consumes. Nothing in ``data/`` or the session state is written.

Usage (from the repository root):
  python scripts/snapshot_visual_identity.py --write docs/audits/visual_identity_baseline.json
  python scripts/snapshot_visual_identity.py --compare docs/audits/visual_identity_baseline.json

``--compare`` exits with status 1 when any protected fault (fault_001 by
default) differs from the baseline, so it can gate every implementation phase.
Differences in other faults are reported for review but do not fail the run
unless ``--strict`` is passed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import parts_catalog  # noqa: E402
import visual_guide_service  # noqa: E402


SCHEMA_VERSION = 1
LEGACY_FIELDS = ("machine", "part", "action", "catalog_match", "parts")
LEGACY_PART_FIELDS = ("part", "action", "catalog_match")
DEFAULT_PROTECTED = ("fault_001",)


def _sha256(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def build_snapshot():
    faults = visual_guide_service._load_faults()
    entries = []
    total_steps = 0
    for fault in faults:
        fault_id = str(fault.get("fault_id", "")).strip()
        if not fault_id:
            continue
        guide = visual_guide_service.get_guide(fault_id)
        if not guide:
            continue
        steps = []
        for step in guide["steps"]:
            legacy = {field: step.get(field) for field in LEGACY_FIELDS}
            # Later phases add identity keys inside each parts entry; the
            # legacy gate compares only the fields older clients consume.
            legacy["parts"] = [
                {key: item.get(key) for key in LEGACY_PART_FIELDS}
                for item in (step.get("parts") or [])
            ]
            steps.append({
                "step_number": step["step_number"],
                "instruction": step["instruction"],
                **legacy,
            })
        total_steps += len(steps)
        entries.append({
            "fault_id": fault_id,
            "subsystem": str(fault.get("subsystem", "")),
            "fault_name": str(fault.get("fault_name", "")),
            "steps": steps,
        })
    entries.sort(key=lambda item: item["fault_id"])
    return {
        "schema_version": SCHEMA_VERSION,
        "sources": {
            "catalog_file": str(parts_catalog.CATALOG_FILE.relative_to(ROOT)),
            "catalog_sha256": _sha256(parts_catalog.CATALOG_FILE),
            "fault_data_sha256": _sha256(visual_guide_service.FAULT_DATA_FILE),
        },
        "totals": {"faults": len(entries), "steps": total_steps},
        "faults": entries,
    }


def _dump(snapshot):
    return json.dumps(snapshot, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def compare(baseline, current, protected, strict):
    base_faults = {item["fault_id"]: item for item in baseline.get("faults", [])}
    current_faults = {item["fault_id"]: item for item in current.get("faults", [])}
    differences = []
    for fault_id in sorted(set(base_faults) | set(current_faults)):
        old = base_faults.get(fault_id)
        new = current_faults.get(fault_id)
        if old is None or new is None:
            differences.append((fault_id, None, "fault added" if old is None else "fault removed"))
            continue
        old_steps = {step["step_number"]: step for step in old["steps"]}
        new_steps = {step["step_number"]: step for step in new["steps"]}
        for number in sorted(set(old_steps) | set(new_steps)):
            before = old_steps.get(number)
            after = new_steps.get(number)
            if before is None or after is None:
                differences.append((fault_id, number, "step added" if before is None else "step removed"))
                continue
            for field in ("instruction", *LEGACY_FIELDS):
                if before.get(field) != after.get(field):
                    differences.append((
                        fault_id,
                        number,
                        f"{field}: {json.dumps(before.get(field), ensure_ascii=False)}"
                        f" -> {json.dumps(after.get(field), ensure_ascii=False)}",
                    ))

    protected_failures = [item for item in differences if item[0] in protected]
    for fault_id, number, detail in differences:
        marker = "PROTECTED " if fault_id in protected else ""
        step = f" step {number}" if number is not None else ""
        print(f"{marker}DIFF {fault_id}{step}: {detail}")
    print(
        f"Compared {len(current_faults)} faults: {len(differences)} difference(s), "
        f"{len(protected_failures)} in protected faults {sorted(protected)}."
    )
    if protected_failures:
        print("RESULT: FAIL (protected fault changed)")
        return 1
    if strict and differences:
        print("RESULT: FAIL (--strict and differences found)")
        return 1
    print("RESULT: PASS")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", metavar="PATH", help="write a new snapshot to PATH")
    group.add_argument("--compare", metavar="PATH", help="compare the current output with PATH")
    parser.add_argument(
        "--protect",
        action="append",
        default=None,
        help="fault_id that must stay identical (repeatable; default fault_001)",
    )
    parser.add_argument("--strict", action="store_true", help="fail on any difference")
    parser.add_argument(
        "--catalog",
        metavar="PATH",
        help="build the snapshot from this catalog file (legacy parts.json or a schema-2 "
             "Unity component catalog) instead of the active one, without activating it",
    )
    args = parser.parse_args(argv)

    # get_guide logs at DEBUG/INFO; keep the report output readable.
    logging.disable(logging.INFO)
    if args.catalog:
        catalog_path = Path(args.catalog)
        parts_catalog.CATALOG_FILE = catalog_path if catalog_path.is_absolute() else ROOT / catalog_path
        parts_catalog._read_catalog.cache_clear()
    snapshot = build_snapshot()

    if args.write:
        target = Path(args.write)
        if not target.is_absolute():
            target = ROOT / target
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_dump(snapshot), encoding="utf-8")
        totals = snapshot["totals"]
        print(f"Wrote {target}: {totals['faults']} faults, {totals['steps']} steps.")
        return 0

    baseline_path = Path(args.compare)
    if not baseline_path.is_absolute():
        baseline_path = ROOT / baseline_path
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    protected = set(args.protect or DEFAULT_PROTECTED)
    return compare(baseline, snapshot, protected, args.strict)


if __name__ == "__main__":
    sys.exit(main())
