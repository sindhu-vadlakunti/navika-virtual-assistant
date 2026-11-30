"""
One-off migration: pull images (and the 3 procedure videos) out of the IETM
project's static assets and drop them into Navika's existing, already-wired
folders (see backend/subsystem_walkthrough.py and backend/reference_gallery.py
for how each destination is consumed).

Nothing in the *destination* is ever deleted -- this only copies. Re-running
it is safe: files are skipped if a same-content file already exists at the
destination (content-hash compare), so re-uploaded IETM duplicates (there are
several -- e.g. "AAG Specification" saved 3x under different timestamps)
don't pile up.

Usage:
    python scripts/import_ietm_media.py --dry-run     # see what would happen
    python scripts/import_ietm_media.py --apply        # actually copy

The IETM export is a *separate* application's folder, so its location can't
be derived from this project root like every destination below. Point at it
with --ietm-root, or set NAVIKA_IETM_ROOT; with neither, IETM is assumed to
sit next to this project folder.

Do NOT delete anything in your project until you've run --apply and spot
checked the results (see the printed "needs manual review" list at the end).
"""

import argparse
import hashlib
import os
import re
import shutil
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_IETM_ROOT = (
    PROJECT_ROOT.parent / "IETM" / "3DASR-IETM" / "server" / "common" / "staticassets"
)
IETM_ROOT = DEFAULT_IETM_ROOT  # replaced in main() once the arguments are parsed

SUBSYSTEM_MEDIA_DIR = PROJECT_ROOT / "media" / "SUBSYSTEMS"
GALLERY_IMAGES_ROOT = PROJECT_ROOT / "data" / "Processed_Dataset" / "3d asr images" / "3d asr images" / "images"
VIDEOS_DEST = PROJECT_ROOT / "web" / "assets" / "procedure-videos"

SUBSYSTEM_CODES = ("AAG", "ADPG", "CPR", "DAVC", "EC", "EDR", "EMCU", "PAU", "PCR", "TCU", "UPS")
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}

# IETM contentdata/images/<folder> -> existing Navika gallery category folder.
# None means "no existing match, create a new category with this name".
CONTENTDATA_FOLDER_MAP = {
    "uhb": "3D-ASR_UHB_images",
    "ds": "Design_Specification_3D_ASR_images",
    "cbd": "CBD_images",
    "ispl": "ISPL_3D_ASR_images",
    "mrls": "3D_MRLS_images",
    "smtste": "3D-ASR_Technical_Manual_on_SMT_STEs_images",
    "SSB": "3D_ASR_SSB_images",
    "tmp1v1": "3D_ASR_TM_PI_V1_images",
    "tmp1v2": "3DASR_TM_PI_V2_images",
    "tmp2": "3D_ASR_TM_PII_images",
    "tmp4v1": "3D_ASR_TM_PIV_Vol_1_images",
    "tmp4v2": "3D_ASR_TM_Part_IV_Vol_2_images",
    "tmp3": "3D_ASR_TM_PIII_images",           # gap: Navika has no TM Part III category yet
    "Training": "Training_images",
    "Charts": "Charts_images",
    "EXd": "Exploded_Views_images",
    "BindingData": "Binding_Data_Document_images",
    # Ambiguous abbreviations -- reviewed manually rather than guessed:
    "im": "_REVIEW_im_images",
    "com-main": "_REVIEW_com-main_images",
}

REVIEW_NOTES = []


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def existing_hashes(folder):
    if not folder.is_dir():
        return {}
    return {file_hash(f): f for f in folder.iterdir() if f.is_file()}


def copy_if_new(src, dest_folder, dry_run, seen_hashes):
    if not dry_run:
        dest_folder.mkdir(parents=True, exist_ok=True)
    if seen_hashes.get(dest_folder) is None:
        seen_hashes[dest_folder] = existing_hashes(dest_folder)
    hashes = seen_hashes[dest_folder]

    src_hash = file_hash(src)
    if src_hash in hashes:
        return "skip-duplicate"

    dest = dest_folder / src.name
    n = 1
    while dest.exists():
        dest = dest_folder / f"{src.stem}_{n}{src.suffix}"
        n += 1

    if not dry_run:
        shutil.copy2(src, dest)
        hashes[src_hash] = dest
    return "copied"


def migrate_drawings(dry_run, seen_hashes):
    print("\n== Drawings ==")
    src_dir = IETM_ROOT / "drawings"
    counts = {"copied": 0, "skip-duplicate": 0}
    for f in sorted(src_dir.iterdir()):
        if not f.is_file() or f.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        match = re.search(r"\(([A-Z]{2,5})\)", f.name)
        code = match.group(1) if match and match.group(1) in SUBSYSTEM_CODES else None
        if code:
            dest_folder = SUBSYSTEM_MEDIA_DIR / f"{code} IMAGES"
        else:
            dest_folder = GALLERY_IMAGES_ROOT / "IETM_General_Drawings_images"
            REVIEW_NOTES.append(f"Drawing with no recognizable subsystem code -> filed under "
                                 f"'IETM_General_Drawings_images', please re-file by hand: {f.name}")
        result = copy_if_new(f, dest_folder, dry_run, seen_hashes)
        counts[result] = counts.get(result, 0) + 1
        print(f"  [{result}] {f.name} -> {dest_folder.relative_to(PROJECT_ROOT)}")
    print(f"  Total: {counts}")


def migrate_contentdata_images(dry_run, seen_hashes):
    print("\n== contentdata/images ==")
    src_root = IETM_ROOT / "contentdata" / "images"
    counts = {"copied": 0, "skip-duplicate": 0}

    for folder in sorted(src_root.iterdir()):
        if not folder.is_dir():
            continue

        # Most category folders are flat, but a few (e.g. "Training") hold
        # their images several levels deep under day/session subfolders with
        # no files at all directly inside the top folder. Flattening all of
        # those into one category would lose that day/session grouping, so
        # when a folder's *direct* children are themselves folders (not
        # images), split it into one category per immediate subfolder
        # instead of one for the whole thing.
        direct_files = [f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS]
        direct_subdirs = [f for f in folder.iterdir() if f.is_dir()]

        if not direct_files and direct_subdirs:
            for sub in sorted(direct_subdirs):
                dest_name = f"{folder.name}_{sub.name}_images".replace(" ", "_")
                dest_folder = GALLERY_IMAGES_ROOT / dest_name
                for f in sorted(sub.rglob("*")):
                    if not f.is_file() or f.suffix.lower() not in IMAGE_EXTENSIONS:
                        continue
                    result = copy_if_new(f, dest_folder, dry_run, seen_hashes)
                    counts[result] = counts.get(result, 0) + 1
                print(f"  {folder.name}/{sub.name} -> {dest_folder.relative_to(PROJECT_ROOT)}  ({counts})")
            continue

        dest_name = CONTENTDATA_FOLDER_MAP.get(folder.name)
        if dest_name is None:
            dest_name = f"{folder.name.replace(' ', '_')}_images"
            REVIEW_NOTES.append(f"contentdata/images/{folder.name} had no known mapping -> "
                                 f"created new category '{dest_name}', please confirm the label is sensible")
        dest_folder = GALLERY_IMAGES_ROOT / dest_name
        # rglob (not iterdir) so a folder with a stray nested subfolder --
        # e.g. BindingData/A_4 -- doesn't silently lose those files too.
        for f in sorted(folder.rglob("*")):
            if not f.is_file() or f.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            result = copy_if_new(f, dest_folder, dry_run, seen_hashes)
            counts[result] = counts.get(result, 0) + 1
        print(f"  {folder.name} -> {dest_folder.relative_to(PROJECT_ROOT)}  ({counts})")

    # Loose images sitting directly in contentdata/images/ (icons, frontispiece, etc.)
    loose = [f for f in src_root.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS]
    if loose:
        dest_folder = GALLERY_IMAGES_ROOT / "IETM_Misc_Icons_images"
        for f in loose:
            result = copy_if_new(f, dest_folder, dry_run, seen_hashes)
            counts[result] = counts.get(result, 0) + 1
        print(f"  (loose root images) -> {dest_folder.relative_to(PROJECT_ROOT)}  ({len(loose)} files)")

    print(f"  Total: {counts}")


def migrate_explainer(dry_run, seen_hashes):
    print("\n== explainer/images ==")
    src_dir = IETM_ROOT / "explainer" / "images"
    if not src_dir.is_dir():
        return
    dest_folder = GALLERY_IMAGES_ROOT / "Explainer_images"
    for f in sorted(src_dir.iterdir()):
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS:
            result = copy_if_new(f, dest_folder, dry_run, seen_hashes)
            print(f"  [{result}] {f.name}")


def migrate_videos(dry_run, seen_hashes):
    print("\n== videos ==")
    src_dir = IETM_ROOT / "videos"
    for f in sorted(src_dir.iterdir()):
        if f.is_file() and f.suffix.lower() == ".mp4":
            result = copy_if_new(f, VIDEOS_DEST, dry_run, seen_hashes)
            print(f"  [{result}] {f.name} -> {VIDEOS_DEST.relative_to(PROJECT_ROOT)}")


def resolve_ietm_root(cli_value):
    """--ietm-root, else NAVIKA_IETM_ROOT, else IETM sitting next to this project."""
    chosen = cli_value or os.getenv("NAVIKA_IETM_ROOT")
    return Path(chosen).expanduser().resolve() if chosen else DEFAULT_IETM_ROOT


def main():
    global IETM_ROOT

    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true", help="Print what would happen, copy nothing")
    group.add_argument("--apply", action="store_true", help="Actually copy the files")
    parser.add_argument(
        "--ietm-root",
        help="IETM staticassets folder (default: NAVIKA_IETM_ROOT, else "
             f"{DEFAULT_IETM_ROOT})",
    )
    args = parser.parse_args()
    dry_run = args.dry_run
    if not dry_run:
        import sys
        sys.path.insert(0, str(PROJECT_ROOT / 'backend'))
        import storage_resolver
        if storage_resolver.state()['mode'] != 'legacy':
            parser.error('Apply operations are disabled in managed mode; legacy migration originals must remain unchanged')

    IETM_ROOT = resolve_ietm_root(args.ietm_root)

    if not IETM_ROOT.is_dir():
        raise SystemExit(
            f"IETM source not found at {IETM_ROOT}\n"
            "Pass --ietm-root <path to ...\\server\\common\\staticassets>, or set "
            "NAVIKA_IETM_ROOT."
        )

    seen_hashes = {}
    migrate_drawings(dry_run, seen_hashes)
    migrate_contentdata_images(dry_run, seen_hashes)
    migrate_explainer(dry_run, seen_hashes)
    migrate_videos(dry_run, seen_hashes)

    if REVIEW_NOTES:
        print("\n== NEEDS MANUAL REVIEW ==")
        for note in REVIEW_NOTES:
            print(f"  - {note}")

    if dry_run:
        print("\nDry run only -- nothing was copied. Re-run with --apply to actually copy.")


if __name__ == "__main__":
    main()
