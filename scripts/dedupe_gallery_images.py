"""
Find and remove byte-identical duplicate images sitting under different
filenames within the same library folder -- the "same image, different
name" case (e.g. an IETM drawing re-uploaded three times as
"...-1728641000220.png", "...-1728641072666.png", "...-1728641120356.png").

Scope is deliberately per-folder, not whole-library:
  - data/Processed_Dataset/3d asr images/3d asr images/images/<category>/
    (the Technical Reference gallery -- each folder is one browsable
    category; see backend/reference_gallery.py)
  - media/SUBSYSTEMS/<CODE> IMAGES/
    (the subsystem "Visual Reference" filmstrip; see
    backend/subsystem_walkthrough.py)

Two files with identical content in the SAME folder are pure clutter -- the
folder is a flat list, so a viewer just sees the same picture twice. Two
files with identical content in DIFFERENT folders (e.g. a shared warning
icon reused across several manual chapters) are reported separately and
never touched automatically, since removing one could remove that image
from a category it's meant to appear in.

Nothing is permanently deleted: for each duplicate group, the oldest file
is kept and every other copy is MOVED to
data/_gallery_duplicates_removed/<same relative path>, so anything can be
recovered by moving it back if a keep/remove choice turns out wrong.

Usage:
    python scripts/dedupe_gallery_images.py --dry-run
    python scripts/dedupe_gallery_images.py --apply
"""

import argparse
import hashlib
import re
from collections import defaultdict
from pathlib import Path

# An auto-extracted page-figure name ("Page12_Img3", "5-1", "1.10") carries no
# meaning of its own -- safe to discard in favor of a hand-written name for
# the same picture. Two hand-written names sharing one picture (e.g.
# "Test_Setup_for_ACH_Testing_of_PAU-I" and "...-PAU-II", or
# "Hoist_Attachment_to_Upper_Eye-bolt" vs "...to_Lower_Eye-bolt") are NOT
# clutter -- the same photo is captioned for two different things -- so
# those are left alone rather than guessed at.
_GENERIC_NAME_RE = re.compile(r"^(page\d+_img\d+|\d+[\d._-]*)$", re.IGNORECASE)


def _is_generic_name(path):
    return bool(_GENERIC_NAME_RE.match(path.stem))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GALLERY_IMAGES_ROOT = PROJECT_ROOT / "data" / "Processed_Dataset" / "3d asr images" / "3d asr images" / "images"
SUBSYSTEM_MEDIA_DIR = PROJECT_ROOT / "media" / "SUBSYSTEMS"
QUARANTINE_ROOT = PROJECT_ROOT / "data" / "_gallery_duplicates_removed"

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _scan_folder(folder):
    """hash -> list of files, for the images directly inside one folder."""
    by_hash = defaultdict(list)
    for f in folder.iterdir():
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS:
            by_hash[file_hash(f)].append(f)
    return by_hash


def dedupe_within_folders(folders, dry_run):
    removed_total = 0
    kept_total = 0
    review_notes = []
    for folder in folders:
        if not folder.is_dir():
            continue
        by_hash = _scan_folder(folder)
        dupes = {h: files for h, files in by_hash.items() if len(files) > 1}
        if not dupes:
            continue

        folder_lines = []
        for files in dupes.values():
            generic = sorted((f for f in files if _is_generic_name(f)), key=lambda f: f.name.lower())
            descriptive = sorted((f for f in files if not _is_generic_name(f)), key=lambda f: f.name.lower())

            if len(descriptive) >= 2:
                # Two or more hand-written names for the same picture --
                # not clutter, a human call. Keep every descriptive name;
                # only the throwaway generic siblings (if any) are removed.
                review_notes.append(
                    "  " + "  ==  ".join(f.name for f in descriptive)
                    + f"   ({folder.relative_to(PROJECT_ROOT)})"
                )
                keep_set, extras = set(descriptive), generic
            else:
                keeper = descriptive[0] if descriptive else generic[0]
                keep_set, extras = {keeper}, [f for f in files if f != keeper]

            for keeper in keep_set:
                folder_lines.append(f"  KEEP   {keeper.name}")
                kept_total += 1
            for extra in extras:
                dest = QUARANTINE_ROOT / extra.relative_to(PROJECT_ROOT)
                keeper_names = ", ".join(f.name for f in keep_set)
                folder_lines.append(f"  REMOVE {extra.name}  (identical to {keeper_names})")
                removed_total += 1
                if not dry_run:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    extra.replace(dest)

        if folder_lines:
            print(f"\n{folder.relative_to(PROJECT_ROOT)}")
            print("\n".join(folder_lines))

    if review_notes:
        print("\n== Same picture, two different hand-written names in the same folder -- left alone, your call ==")
        for note in review_notes:
            print(note)

    return kept_total, removed_total


def report_cross_folder_duplicates(folders):
    """Informational only -- these are never moved automatically."""
    by_hash = defaultdict(list)
    for folder in folders:
        if not folder.is_dir():
            continue
        for f in folder.iterdir():
            if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS:
                by_hash[file_hash(f)].append(f)

    cross = {
        h: files for h, files in by_hash.items()
        if len({f.parent for f in files}) > 1
    }
    if not cross:
        return
    print("\n== Same image also appears in more than one folder (left alone -- review by hand) ==")
    for files in cross.values():
        print("  " + "  ==  ".join(str(f.relative_to(PROJECT_ROOT)) for f in files))


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    dry_run = args.dry_run
    if not dry_run:
        import sys
        sys.path.insert(0, str(PROJECT_ROOT / 'backend'))
        import storage_resolver
        if storage_resolver.state()['mode'] != 'legacy':
            parser.error('Apply operations are disabled in managed mode; legacy migration originals must remain unchanged')


    gallery_folders = [f for f in GALLERY_IMAGES_ROOT.iterdir() if f.is_dir()] if GALLERY_IMAGES_ROOT.is_dir() else []
    subsystem_folders = [f for f in SUBSYSTEM_MEDIA_DIR.iterdir() if f.is_dir()] if SUBSYSTEM_MEDIA_DIR.is_dir() else []
    all_folders = gallery_folders + subsystem_folders

    print("== Duplicates within the same folder (safe to remove -- flat lists, pure clutter) ==")
    kept, removed = dedupe_within_folders(all_folders, dry_run)
    print(f"\nTotal: kept {kept} originals, {'would remove' if dry_run else 'moved to quarantine'} {removed} duplicate file(s).")
    if not dry_run and removed:
        print(f"Removed files were moved (not deleted) to: {QUARANTINE_ROOT.relative_to(PROJECT_ROOT)}")

    report_cross_folder_duplicates(gallery_folders)  # subsystem folders intentionally excluded: cross-folder there would just be the same drawing correctly filed under one code, nothing to flag

    if dry_run:
        print("\nDry run only -- nothing was moved. Re-run with --apply to actually clean up.")


if __name__ == "__main__":
    main()
