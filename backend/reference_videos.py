"""Shared reference videos: durable metadata/tags and indexed recommendations.

NAVIKA's current reference library has shared/public read access. All ID reads
and searches pass through accessible_ids before candidate retrieval. Mutations
reuse the API's Admin/Super Admin dependency. Operational media and uploaded
Documents are separate collections and never enter this index.

Folders ("Installation and removal", "Quest recordings") are metadata, not
directories: a video's id is a hash of its file path, and saved conversations
refer to videos by id, so moving a video between folders never moves its file.
"""
import copy
import shutil
import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import unicodedata
import uuid
from collections import defaultdict
from datetime import datetime, timezone
import storage_resolver as storage
from storage_resolver import path as storage_path
from pathlib import Path
from urllib.parse import quote

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VIDEOS_ROOT = storage_path('videos')
_VIDEO_STORAGE_PATH = VIDEOS_ROOT
METADATA_FILE = storage_path('video_index')
THUMBNAILS_ROOT = storage_path('video_thumbnails')
DEFAULT_VIDEO_ROOT = storage.persistent_root() / 'company' / 'revisions' / 'media' / 'procedure_videos'
DEFAULT_VIDEO_METADATA_FILE = storage.persistent_root() / 'company' / 'revisions' / 'data' / 'default_video_library.json'
DEFAULT_THUMBNAILS_ROOT = storage.persistent_root() / 'company' / 'revisions' / 'media' / 'video_thumbnails'
VIDEO_URL_PREFIX = "/static/procedure-videos"
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
_lock = threading.RLock()
_thumbnail_lock = threading.Lock()
_videos, _paths, _terms = {}, {}, {}
_all_ids = frozenset()
_postings, _tag_postings = defaultdict(set), defaultdict(set)
_data = None
_default_data = None
_metadata_error = None
log = logging.getLogger(__name__)
_STOP_WORDS = set("a an the and or of to for from in on at by with without is are was be been do does did how what when where why should can could would will i me my we you your it this that please show tell explain about steps need help first then video videos watch look give get has have not".split())
_GENERAL_WORDS = set("system maintenance procedure inspection check troubleshoot engine main training task work fault problem installation replacement".split())
_FORMS = {"inspect": "inspection", "inspecting": "inspection", "inspections": "inspection",
          "checking": "check", "checks": "check", "troubleshooting": "troubleshoot",
          "install": "installation", "installing": "installation", "installed": "installation",
          "replace": "replacement", "replacing": "replacement", "removal": "replacement",
          "remove": "replacement", "diagnose": "fault", "failure": "fault",
          "cool": "cooling", "leaks": "leak", "leakage": "leak"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _text(value, limit, label, required=False):
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text")
    value = " ".join(unicodedata.normalize("NFKC", value).split())
    if (required and not value) or len(value) > limit:
        raise ValueError(f"{label} must contain {'1' if required else '0'}–{limit} characters")
    return value


def validate_metadata(name, description="", tags=None):
    name = _text(name, 180, "Video name", True)
    description = _text(description, 2000, "Description")
    tags = [] if tags is None else tags
    if not isinstance(tags, list) or len(tags) > 20:
        raise ValueError("Choose at most 20 tags")
    unique = {}
    for tag in tags:
        tag = _text(tag, 60, "Tag", True)
        unique.setdefault(tag.casefold(), tag)
    return name, description, list(unique.values())


def _load():
    if METADATA_FILE.exists():
        data = json.loads(METADATA_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("videos"), dict) or not isinstance(data.get("tags"), dict):
            raise ValueError("Unsupported video metadata file; preserve it for recovery")
        if any(not isinstance(tag, dict) or not isinstance(tag.get("name"), str) or not tag["name"].strip() for tag in data["tags"].values()):
            raise ValueError("Invalid tag metadata; preserve the file for recovery")
        folders = data.setdefault("folders", {})
        if not isinstance(folders, dict) or any(not isinstance(folder, dict) or not isinstance(folder.get("name"), str)
                                                or not folder["name"].strip() for folder in folders.values()):
            raise ValueError("Invalid folder metadata; preserve the file for recovery")
        for video in data["videos"].values():
            if (not isinstance(video, dict) or not isinstance(video.get("tag_ids", []), list)
                    or any(not isinstance(key, str) for key in video.get("tag_ids", []))
                    or not isinstance(video.get("name", ""), str) or not isinstance(video.get("description", ""), str)
                    or not isinstance(video.get("folder_id", ""), str)):
                raise ValueError("Invalid video metadata; preserve the file for recovery")
        return data
    return {"schema_version": 1, "videos": {}, "tags": {}, "folders": {}}


def _load_default():
    # A replacement root is an isolated fixture; never leak live shared
    # Platform metadata into tests or other scoped video stores.
    if VIDEOS_ROOT is not _VIDEO_STORAGE_PATH:
        return {"schema_version": 1, "videos": {}, "tags": {}, "folders": {}}
    if not DEFAULT_VIDEO_METADATA_FILE.is_file():
        return {"schema_version": 1, "videos": {}, "tags": {}, "folders": {}}
    data = json.loads(DEFAULT_VIDEO_METADATA_FILE.read_text(encoding='utf-8'))
    if (not isinstance(data, dict) or data.get('schema_version') != 1
            or not isinstance(data.get('videos'), dict) or not isinstance(data.get('tags'), dict)
            or not isinstance(data.get('folders'), dict)):
        raise ValueError('Unsupported shared-default video metadata; preserve it for recovery')
    return data


def _save(data):
    METADATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    filename = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=METADATA_FILE.parent,
                                         prefix="video_library_", suffix=".tmp", delete=False) as file:
            filename = file.name
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())
        os.replace(filename, METADATA_FILE)
    finally:
        if filename and os.path.exists(filename):
            os.unlink(filename)


def _tokens(text):
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())
    return {_FORMS.get(word, word[:-1] if word.endswith("s") and len(word) > 4 and not word.endswith("ss") else word)
            for word in words if word not in _STOP_WORDS}


def id_for_path(path):
    relative = path.resolve().relative_to(VIDEOS_ROOT.resolve()).as_posix()
    return id_for_relative(relative)


def id_for_relative(relative):
    return hashlib.sha256(str(relative).replace('\\', '/').encode('utf-8')).hexdigest()[:32]


def refresh_index():
    """One folder walk at startup/upload; metadata edits rebuild only term indexes."""
    global _data, _default_data, _paths, _metadata_error
    with _lock:
        try:
            data = _load()
            _metadata_error = None
        except (ValueError, OSError) as exc:
            # Preserve files and read-only legacy playback if metadata needs repair.
            # Writes stay blocked so the original metadata is never overwritten.
            log.error("Video metadata unavailable: %s", exc)
            data = {"schema_version": 1, "videos": {}, "tags": {}, "folders": {}}
            _metadata_error = str(exc)
        try:
            default_data = _load_default()
        except (ValueError, OSError) as exc:
            log.error('Default video metadata unavailable: %s', exc)
            default_data = {"schema_version": 1, "videos": {}, "tags": {}, "folders": {}}
        paths = {}
        roots = [Path(VIDEOS_ROOT)]
        # Tests replace VIDEOS_ROOT with an isolated fixture. In the running
        # application the scoped storage object remains the original object.
        if VIDEOS_ROOT is _VIDEO_STORAGE_PATH:
            roots.append(DEFAULT_VIDEO_ROOT)
        for root in roots:
            if not root.is_dir():
                continue
            for entry in sorted(root.iterdir()):
                candidates = sorted(entry.iterdir()) if entry.is_dir() and not entry.is_symlink() else [entry]
                for path in candidates:
                    if path.is_symlink() or not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
                        continue
                    try:
                        relative = path.resolve().relative_to(root.resolve()).as_posix()
                        video_id = id_for_relative(relative)
                        paths.setdefault(video_id, path)
                    except ValueError:
                        continue
        _data, _default_data, _paths = data, default_data, paths
        _reindex()


def _reindex():
    global _videos, _terms, _postings, _tag_postings, _all_ids
    videos, terms = {}, {}
    postings, tag_postings = defaultdict(set), defaultdict(set)
    import storage_resolver as storage
    video_root = Path(VIDEOS_ROOT)
    company_root = storage.persistent_root() / 'company' / 'revisions' / 'media' / 'procedure_videos'
    managed = storage.state()['mode'] == 'managed'
    for video_id, path in _paths.items():
        is_shared_default = False
        relative = None
        root_for_path = video_root
        try:
            relative = path.relative_to(video_root).as_posix()
            is_shared_default = (company_root / relative).is_file()
        except ValueError:
            relative = path.relative_to(company_root).as_posix()
            root_for_path = company_root
            is_shared_default = True
        source_data = _default_data if is_shared_default else _data
        metadata = source_data["videos"].get(video_id, {})
        tags = [{"id": key, "name": source_data["tags"][key]["name"]}
                for key in metadata.get("tag_ids", []) if key in source_data["tags"]]
        folder_id = metadata.get("folder_id", "")
        folder_id = folder_id if folder_id in source_data.get("folders", {}) else ""
        video = {"id": video_id, "name": metadata.get("name") or " ".join(path.stem.replace("_", " ").split()),
                 "description": metadata.get("description", ""), "tags": tags,
                 "subsystem": " ".join(path.parent.name.replace("_", " ").split()) if path.parent != root_for_path else "",
                 "folder_id": folder_id, "folder": source_data["folders"][folder_id]["name"] if folder_id else "",
                 "type": path.suffix[1:].lower(), "url": f"{VIDEO_URL_PREFIX}/{quote(relative)}",
                 "thumbnailUrl": f"/reference/gallery/videos/{video_id}/thumbnail",
                 "created_at": metadata.get("created_at"), "updated_at": metadata.get("updated_at"),
                 "_provenance": {"source": 'default' if is_shared_default or not managed else 'local'}}
        videos[video_id] = video
        fields = {"title": _tokens(video["name"] + " " + video["subsystem"]),
                  "description": _tokens(video["description"]), "tags": [_tokens(tag["name"]) for tag in tags]}
        terms[video_id] = fields
        for token in fields["title"] | fields["description"] | set().union(*fields["tags"]):
            postings[token].add(video_id)
        for tag in tags:
            tag_postings[tag["id"]].add(video_id)
    _videos, _terms, _postings, _tag_postings = videos, terms, postings, tag_postings
    _all_ids = frozenset(videos)


def accessible_ids(session=None):
    """Single read-access boundary. The current reference collection is shared.

    Future collection restrictions belong here, before candidate retrieval,
    and must also replace the shared static-media route with guarded serving.
    """
    return _all_ids


def _resolve(video_id, session=None):
    if video_id not in accessible_ids(session) or not _paths[video_id].is_file():
        raise KeyError("Video not found")
    return _videos[video_id]


def _is_default_video(video_id):
    path = _paths.get(video_id)
    if path is None:
        return False
    try:
        path.relative_to(DEFAULT_VIDEO_ROOT)
        return True
    except ValueError:
        try:
            relative = path.relative_to(Path(VIDEOS_ROOT))
        except ValueError:
            return False
        return (DEFAULT_VIDEO_ROOT / relative).is_file()


def get_video(video_id, session=None):
    with _lock:
        return copy.deepcopy(_resolve(video_id, session))


def list_videos(search=None, tag_ids=None, session=None):
    with _lock:
        ids = accessible_ids(session)
        for tag_id in tag_ids or []:
            ids &= _tag_postings.get(tag_id, set())
        needle = " ".join((search or "").casefold().split())
        return [copy.deepcopy(video) for video_id, video in _videos.items()
                if video_id in ids and _paths[video_id].is_file()
                and (not needle or needle in " ".join([video["name"], video["description"], video["subsystem"],
                                                     *[t["name"] for t in video["tags"]]]).casefold())]


def recommend(query, session=None, limit=3):
    query_terms = _tokens(query)
    if not query_terms:
        return []
    with _lock:
        authorized = accessible_ids(session)  # Access BEFORE search candidate lookup.
        candidates = set().union(*(_postings.get(term, set()) & authorized for term in query_terms))
        ranked = []
        salient = query_terms - _GENERAL_WORDS
        for video_id in candidates:
            fields = _terms[video_id]
            title_hits = query_terms & fields["title"]
            description_hits = query_terms & fields["description"]
            tag_hits = [query_terms & terms for terms in fields["tags"]]
            all_hits = title_hits | description_hits | set().union(*tag_hits)
            if salient and not (salient & all_hits):
                continue  # Generic inspection alone cannot answer cooling inspection.
            strong_tags = [hits for hits, terms in zip(tag_hits, fields["tags"])
                           if hits and len(hits) / len(terms) >= .75]
            if not strong_tags and not title_hits and len(description_hits) < 2:
                continue
            if not _paths[video_id].is_file():
                continue
            score = sum(8 + 3 * len(hits) for hits in strong_tags)
            score += sum(2 * len(hits) for hits in tag_hits) + 5 * len(title_hits) + len(description_hits)
            score += 6 * len(all_hits) / len(query_terms)
            ranked.append((score, video_id))
        ranked.sort(key=lambda row: (-row[0], _videos[row[1]]["name"].casefold(), row[1]))
        return [copy.deepcopy(_videos[key]) for _, key in ranked[:max(0, min(limit, 3))]]


def _tag_ids(data, names):
    by_name = {tag["name"].casefold(): key for key, tag in data["tags"].items()}
    result = []
    for name in names:
        key = name.casefold()
        if key not in by_name:
            by_name[key] = uuid.uuid4().hex
            data["tags"][by_name[key]] = {"name": name}
        result.append(by_name[key])
    return result


def _folder_name(name):
    return _text(name, 80, "Folder name", True)


def _folder_id(data, name):
    """Existing folder with this name (any letter case), or a new one."""
    folders = data.setdefault("folders", {})
    for key, folder in folders.items():
        if folder["name"].casefold() == name.casefold():
            return key
    key = uuid.uuid4().hex
    folders[key] = {"name": name, "created_at": _now()}
    return key


def update_video(video_id, name, description, tags, session=None, folder=None):
    """folder: None keeps the video where it is, "" takes it out of its folder,
    a name puts it in that folder (created if it is new)."""
    name, description, tags = validate_metadata(name, description, tags)
    folder = None if folder is None else ("" if not str(folder).strip() else _folder_name(folder))
    with _lock:
        if _is_default_video(video_id):
            raise ValueError("Platform default videos are read-only")
        _resolve(video_id, session)
        data = copy.deepcopy(_data)
        previous = data["videos"].get(video_id, {})
        now = _now()
        folder_id = previous.get("folder_id", "") if folder is None else (_folder_id(data, folder) if folder else "")
        data["videos"][video_id] = {"name": name, "description": description, "tag_ids": _tag_ids(data, tags),
                                    "created_at": previous.get("created_at", now), "updated_at": now}
        if folder_id:
            data["videos"][video_id]["folder_id"] = folder_id
        _commit(data)
        return get_video(video_id, session)


def safe_file_stem(display_name):
    """Visible name → file name that cannot escape VIDEOS_ROOT (no path/control characters)."""
    stem = re.sub(r"[^\w ()\[\].-]", "", display_name)
    return re.sub(r"\s+", " ", stem).strip(" .")


def add_video(display_name, description, tags, suffix, write_file, session=None, folder=None):
    """Adds one video to the shared library and returns it as list_videos() would show it.

    write_file(target_path) must create the file at target_path; it is called with a path that
    does not exist yet, so concurrent additions never overwrite each other. Used by the admin
    upload and by Quest live-view recordings, so both appear under Pictures & Videos > Videos.
    folder is the name of the folder it goes in (created if new); empty means no folder.
    """
    display_name, description, tags = validate_metadata(display_name, description, tags)
    folder = _folder_name(folder) if folder and str(folder).strip() else ""
    suffix = suffix.lower()
    if suffix not in VIDEO_EXTENSIONS:
        raise ValueError("Unsupported video type")
    stem = safe_file_stem(display_name)
    if not stem:
        raise ValueError("Enter a valid video name")
    with _lock:
        VIDEOS_ROOT.mkdir(parents=True, exist_ok=True)
        target = _reserve_video_path(VIDEOS_ROOT / f"{stem}{suffix}")
        try:
            write_file(target)
            refresh_index()
            return update_video(id_for_path(target), display_name, description, tags, session, folder)
        except Exception:
            target.unlink(missing_ok=True)  # This operation exclusively reserved target.
            refresh_index()
            raise


def _reserve_video_path(candidate):
    """Called under _lock by every allocator; never clobber an existing file."""
    target, counter = candidate, 2
    while True:
        try:
            with target.open("xb"):
                return target
        except FileExistsError:
            target = candidate.with_name(f"{candidate.stem} ({counter}){candidate.suffix}")
            counter += 1


def replace_video_file(video_id, suffix, write_file, session=None):
    """Swaps a video's file and keeps its name, tags, description and folder.

    The same file type keeps the same path, so the id (and saved links) stay the
    same. A different type needs a new file name; the metadata moves to the new id.
    write_file(path) writes the new file to a temporary path first, so a failed
    upload leaves the old video untouched.
    """
    suffix = suffix.lower()
    if suffix not in VIDEO_EXTENSIONS:
        raise ValueError("Unsupported video type")
    with _lock:
        if _is_default_video(video_id):
            raise ValueError("Platform default videos are read-only")
        if _metadata_error:
            raise ValueError("Video metadata needs recovery before changes can be saved")
        _resolve(video_id, session)
        old = _paths[video_id]
        temporary = old.with_name(f".{uuid.uuid4().hex}.uploading")
        reserved_target = None
        committed = False
        try:
            write_file(temporary)
            if not temporary.is_file() or not temporary.stat().st_size:
                raise ValueError("Empty video received")
            same_type = old.suffix.lower() == suffix
            backup = old.with_name(f".{uuid.uuid4().hex}.recovery")
            if same_type:
                # Retain recoverable bytes until both file and metadata commit.
                shutil.copyfile(old, backup)
                target = old
            else:
                target = _reserve_video_path(old.with_suffix(suffix))
                reserved_target = target
            os.replace(temporary, target)
            new_id = id_for_path(target)
            data = copy.deepcopy(_data)
            if video_id in data["videos"]:
                data["videos"][new_id] = data["videos"].pop(video_id)
                data["videos"][new_id]["updated_at"] = _now()
            try:
                _save(data)
            except Exception:
                if same_type:
                    os.replace(backup, old)
                else:
                    target.unlink(missing_ok=True)
                raise
            committed = True
            # A cleanup failure must not roll back already committed metadata.
            try:
                if same_type:
                    backup.unlink(missing_ok=True)
                else:
                    old.unlink()
            except OSError:
                log.warning("Video replacement committed; recovery copy retained")
            refresh_index()
            return get_video(new_id, session)
        except PermissionError:
            raise ValueError("The video file is in use. Close it on every screen and try again.")
        finally:
            temporary.unlink(missing_ok=True)
            if reserved_target is not None and not committed:
                reserved_target.unlink(missing_ok=True)


def list_folders(session=None):
    with _lock:
        present = [video for key, video in _videos.items() if key in accessible_ids(session) and _paths[key].is_file()]
        folders = {**_default_data.get('folders', {}), **_data.get('folders', {})}
        return sorted([{"id": key, "name": folder["name"], "video_count": sum(video["folder_id"] == key for video in present)}
                       for key, folder in folders.items()], key=lambda folder: folder["name"].casefold())


def create_folder(name):
    name = _folder_name(name)
    with _lock:
        data = copy.deepcopy(_data)
        key = _folder_id(data, name)
        _commit(data)
        return {"id": key, "name": data["folders"][key]["name"]}


def _commit(data):
    global _data
    if _metadata_error:
        raise ValueError("Video metadata needs recovery before changes can be saved")
    _save(data)
    _data = data
    _reindex()


def list_tags(session=None):
    with _lock:
        present = {key for key in accessible_ids(session) if _paths[key].is_file()}
        admin = session and session.get("role") in {"admin", "ship_superadmin", "superadmin"}
        tags = {**_default_data.get('tags', {}), **_data.get('tags', {})}
        return sorted([{"id": key, "name": tag["name"], "video_count": len(_tag_postings[key] & present)}
                       for key, tag in tags.items() if admin or _tag_postings[key] & present],
                      key=lambda tag: tag["name"].casefold())


def create_tag(name):
    name = _text(name, 60, "Tag", True)
    with _lock:
        data = copy.deepcopy(_data)
        key = _tag_ids(data, [name])[0]
        _commit(data)
        return {"id": key, "name": data["tags"][key]["name"]}


def rename_tag(tag_id, name):
    name = _text(name, 60, "Tag", True)
    with _lock:
        if tag_id not in _data["tags"]:
            raise KeyError("Tag not found")
        if any(key != tag_id and tag["name"].casefold() == name.casefold() for key, tag in _data["tags"].items()):
            raise ValueError("A tag with this name already exists")
        data = copy.deepcopy(_data)
        data["tags"][tag_id]["name"] = name
        for video in data["videos"].values():
            if tag_id in video.get("tag_ids", []):
                video["updated_at"] = _now()
        _commit(data)
        return {"id": tag_id, "name": name}


def delete_tag(tag_id, force=False):
    """Deletes a tag. A tag still on videos is only deleted with force=True,
    which takes it off every one of those videos."""
    with _lock:
        if tag_id not in _data["tags"]:
            raise KeyError("Tag not found")
        if not force and any(_paths[key].is_file() for key in _tag_postings[tag_id]):
            raise ValueError("This tag is in use. Remove it from its videos first.")
        data = copy.deepcopy(_data)
        del data["tags"][tag_id]
        now = _now()
        for video in data["videos"].values():
            if tag_id in video.get("tag_ids", []):
                video["tag_ids"] = [key for key in video["tag_ids"] if key != tag_id]
                video["updated_at"] = now
        _commit(data)


def thumbnail(video_id, session=None):
    """Cache one still per file version, using NAVIKA's existing OpenCV dependency."""
    with _lock:
        _resolve(video_id, session)
        path = _paths[video_id]
        stamp = path.stat()
        is_default = _is_default_video(video_id)
        thumbnail_root = DEFAULT_THUMBNAILS_ROOT if is_default else Path(THUMBNAILS_ROOT)
        target = thumbnail_root / f"{video_id}-{stamp.st_mtime_ns}-{stamp.st_size}.jpg"
    with _thumbnail_lock:
        if not target.exists():
            import cv2
            capture = cv2.VideoCapture(str(path))
            try:
                capture.set(cv2.CAP_PROP_POS_MSEC, 500)
                success, frame = capture.read()
                if not success:
                    capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    success, frame = capture.read()
                if not success:
                    raise ValueError("Video preview unavailable")
                height, width = frame.shape[:2]
                frame = cv2.resize(frame, (480, max(1, round(height * 480 / width))))
                thumbnail_root.mkdir(parents=True, exist_ok=True)
                if not cv2.imwrite(str(target), frame):
                    raise ValueError("Video preview unavailable")
            finally:
                capture.release()
        return target


refresh_index()
