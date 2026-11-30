"""
One-off migration: register the IETM manuals/help documents in Navika's
existing Documents hub (backend/documents.py -> data/documents.json +
media/uploaded_documents/), the same store the admin "Upload document"
button writes to. This calls that module's own add_document() function
directly, so the result is indistinguishable from an admin having uploaded
each file by hand -- same manifest, same on-disk convention, same URL shape.

Display names below are taken straight from IETM's own `page_modules` table
(server/common/staticassets... -> db/3dasr-ietm.sql), not guessed. Two source
files carry no identifying code at all; those are imported with an
"(unidentified -- please rename)" placeholder name rather than skipped, so
nothing goes missing -- open them and rename via the Documents screen once
you know what they are.

Usage:
    python scripts/import_ietm_manuals.py --dry-run
    python scripts/import_ietm_manuals.py --apply

The IETM export is a *separate* application's folder, so its location can't
be derived from this project root like everything else here. Point at it with
--ietm-root, or set NAVIKA_IETM_ROOT; with neither, IETM is assumed to sit
next to this project folder.

Safe to re-run: an entry is skipped if a document with the same display name
already exists in data/documents.json.
"""

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

DEFAULT_IETM_ROOT = (
    PROJECT_ROOT.parent / "IETM" / "3DASR-IETM" / "server" / "common" / "staticassets"
)
IETM_ROOT = DEFAULT_IETM_ROOT  # replaced in main() once the arguments are parsed

# filename stem (without the trailing "-<timestamp>") -> display name, taken
# verbatim from IETM's page_modules table.
MANUAL_NAME_MAP = {
    "0": "Manual 0 (unidentified -- please rename)",
    "102600000541_SSB": "System Structure Breakdown (SSB)",
    "102600000542": "Manual 102600000542 (unidentified -- please rename)",
    "102600000543_UHB": "User Handbook",
    "102600000544_Design Specification": "Design Specification",
    "102600000545_TM Part1 Vol1": "Technical Manual Part - I, Volume 1 of 2 - Technical Description",
    "102600000546_TM Part1 Vol2": "Technical Manual Part - I, Volume 2 of 2 - Drawings",
    "102600000547_TM Part2": "Technical Manual Part - II, Maintenance",
    "102600000548_TM Part3": "Technical Manual Part - III, Overhaul and Reconditioning Instructions",
    "102600000549_TM Part4 Vol1": "Technical Manual Part - IV, Volume 1 of 2 - Part List",
    "102600000550_TM Part4 Vol2": "Technical Manual Part - IV, Volume 2 of 2 - Illustration",
    "102600000551_Installation Manual": "Installation Manual",
    "102600000633_MRLS": "Manufacturer Recommended List of Spares",
    "102600000634_ISPL": "Illustrated Spare Parts List",
    "102600000635 TECHNICAL MANUAL ON SMT  STE": "Technical Manual of SMT / STE",
    "102600000680 COMPREHENSIVE MAINTENANCE SCHEDULE": "Comprehensive Maintenance Schedule",
}

HELP_NAME_MAP = {
    "user-guide-1": "IETM User Guide 1",
    "user-guide-2": "IETM User Guide 2",
}

REVIEW_NOTES = []


def _strip_timestamp(stem):
    """'102600000541_SSB-1729154718048' -> '102600000541_SSB'.

    Only strips a trailing run of 8+ digits (a real millisecond timestamp) --
    not any trailing number, so 'user-guide-1' is left alone rather than
    mangled into 'user-guide'.
    """
    if "-" in stem:
        head, _, tail = stem.rpartition("-")
        if tail.isdigit() and len(tail) >= 8:
            return head
    return stem


def _import_folder(documents, folder, name_map, existing_names, dry_run):
    counts = {"added": 0, "skip-existing": 0, "skip-unmapped": 0}
    for f in sorted(folder.iterdir()):
        if not f.is_file() or f.suffix.lower() != ".pdf":
            continue
        key = _strip_timestamp(f.stem)
        display_name = name_map.get(key)
        if display_name is None:
            display_name = f"{f.stem} (unmapped -- please rename)"
            REVIEW_NOTES.append(f"{f.name} had no name mapping -> imported as '{display_name}'")

        if display_name in existing_names:
            print(f"  [skip-existing] {display_name}")
            counts["skip-existing"] += 1
            continue

        print(f"  [{'would-add' if dry_run else 'added'}] {display_name}  <- {f.name}")
        counts["added"] += 1
        if not dry_run:
            file_bytes = f.read_bytes()
            success, message, entry = documents.add_document(
                admin_username="admin",
                display_name=display_name,
                filename=f.name,
                file_bytes=file_bytes,
                tags="IETM",
                subsystem="",
                source="IETM 3DASR-IETM export",
            )
            if not success:
                print(f"    ERROR: {message}")
                counts["added"] -= 1
            else:
                existing_names.add(display_name)
    return counts


def resolve_ietm_root(cli_value):
    """--ietm-root, else NAVIKA_IETM_ROOT, else IETM sitting next to this project."""
    chosen = cli_value or os.getenv("NAVIKA_IETM_ROOT")
    return Path(chosen).expanduser().resolve() if chosen else DEFAULT_IETM_ROOT


def main():
    global IETM_ROOT

    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--ietm-root",
        help="IETM staticassets folder (default: NAVIKA_IETM_ROOT, else "
             f"{DEFAULT_IETM_ROOT})",
    )
    args = parser.parse_args()
    dry_run = args.dry_run
    IETM_ROOT = resolve_ietm_root(args.ietm_root)

    if not IETM_ROOT.is_dir():
        raise SystemExit(
            f"IETM source not found at {IETM_ROOT}\n"
            "Pass --ietm-root <path to ...\\server\\common\\staticassets>, or set "
            "NAVIKA_IETM_ROOT."
        )

    import documents  # backend/documents.py

    existing_names = {d["name"] for d in documents.list_documents()}

    print("== manuals/ ==")
    manual_counts = _import_folder(documents, IETM_ROOT / "manuals", MANUAL_NAME_MAP, existing_names, dry_run)
    print(f"  Total: {manual_counts}")

    print("\n== helpdocuments/ ==")
    help_counts = _import_folder(documents, IETM_ROOT / "helpdocuments", HELP_NAME_MAP, existing_names, dry_run)
    print(f"  Total: {help_counts}")

    if REVIEW_NOTES:
        print("\n== NEEDS MANUAL REVIEW ==")
        for note in REVIEW_NOTES:
            print(f"  - {note}")

    if dry_run:
        print("\nDry run only -- nothing was written. Re-run with --apply to actually import.")


if __name__ == "__main__":
    main()
