"""Move Quest recordings that were filed under Documents into Pictures & Videos.

Before the fix, "Save to reference videos" stored Quest live-view recordings as Documents
(data/documents.json, media/uploaded_documents/), so they never appeared under
Pictures & Videos > Videos. This moves each such recording (source "Quest live screen
recording" or "Quest live cast recording") into the shared video library with its name and
tags, then removes the Documents entry. Both metadata files are backed up to data/.backups first.

    .venv\\Scripts\\python scripts\\move_quest_recordings_to_video_library.py          # dry run
    .venv\\Scripts\\python scripts\\move_quest_recordings_to_video_library.py --apply

Restart NAVIKA afterwards so the running server re-indexes the video library.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import documents  # noqa: E402
import reference_videos  # noqa: E402

QUEST_SOURCES = {"quest live screen recording", "quest live cast recording"}


def quest_recordings():
    for entry in documents.list_documents():
        if str(entry.get("source", "")).strip().casefold() in QUEST_SOURCES and \
                f".{entry.get('type', '')}".lower() in reference_videos.VIDEO_EXTENSIONS:
            yield entry, documents.UPLOAD_DIR / Path(entry["url"]).name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="move the recordings (default: dry run)")
    args = parser.parse_args()

    found = list(quest_recordings())
    if not found:
        print("No Quest recordings filed under Documents.")
        return 0
    for entry, path in found:
        print(f"#{entry['id']} {entry['name']!r} ({path.name}, {'present' if path.is_file() else 'FILE MISSING'})")
    if not args.apply:
        print("Dry run. Re-run with --apply to move them into Pictures & Videos.")
        return 0

    stamp = time.strftime("%Y%m%d-%H%M%S")
    for meta in (documents.DOCUMENTS_FILE, reference_videos.METADATA_FILE):
        if meta.is_file():
            backup_dir = meta.parent / ".backups"  # gitignored, like other NAVIKA data backups
            backup_dir.mkdir(exist_ok=True)
            backup = backup_dir / f"{meta.stem}.before-quest-move-{stamp}{meta.suffix}"
            shutil.copy2(meta, backup)
            print(f"Backed up {meta.name} -> {backup.name}")

    moved = 0
    for entry, path in found:
        if not path.is_file():
            print(f"Skipped #{entry['id']}: file missing")
            continue

        def move(target, source=path):
            os.replace(source, target)

        description = (f"{entry.get('source') or 'Quest recording'}, saved by {entry.get('uploaded_by') or 'unknown'} "
                       f"on {entry.get('uploaded_at') or 'unknown date'}.")
        video = reference_videos.add_video(entry["name"], description, entry.get("tags") or [], path.suffix, move)
        documents.delete_document("quest-recording-move", entry["id"])  # file already moved; removes the entry
        print(f"Moved #{entry['id']} -> Pictures & Videos: {video['name']} ({video['url']})")
        moved += 1
    print(f"Done: {moved} recording(s) moved. Restart NAVIKA so the running server shows them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
