"""Put the reference videos that are not in a folder yet into test folders.

For testing Pictures & videos > Videos before deployment; administrators
choose the real folders from each video's Edit window. Only videos with no
folder are changed, so running it again is safe. Stop NAVIKA first: the
running server keeps the library in memory and would write over the change.

    .venv/Scripts/python.exe scripts/seed_video_folders.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
import reference_videos  # noqa: E402

RULES = [  # first match wins
    (("quest cast", "quest recording", "live cast"), "Quest recordings"),
    (("switching", "start-up", "startup"), "Operation and switching"),
    (("installation", "removal", "replacement of"), "Installation and removal"),
]


def folder_for(video):
    text = f"{video['name']} {video['description']}".lower()
    return next((folder for words, folder in RULES if any(word in text for word in words)), "General procedures")


def main():
    moved = 0
    for video in reference_videos.list_videos():
        if video["folder_id"]:
            continue
        folder = folder_for(video)
        reference_videos.update_video(video["id"], video["name"], video["description"],
                                      [tag["name"] for tag in video["tags"]], folder=folder)
        print(f"{video['name']}  ->  {folder}")
        moved += 1
    print(f"{moved} video(s) put in folders.")


if __name__ == "__main__":
    main()
