"""
Browsable technical reference library for the "Technical Reference" hub
module: manual figures extracted into Processed_Dataset/ (1000+ images
across 17 source manuals), plus the safety/tools/specifications JSON
documents that came out of the same processing pass.

The image index is built once at import time (a one-off directory walk)
rather than per-request, and rebuilt when an administrator adds pictures.
"""

import json
import re
import threading
import copy
from functools import lru_cache
from storage_resolver import path as storage_path
from pathlib import Path
from urllib.parse import quote

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = storage_path('image_base')
DATASET_DIR = BASE_DIR / "Processed_Dataset"
IMAGES_ROOT = DATASET_DIR / "3d asr images" / "3d asr images" / "images"

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
MAX_PICTURES_PER_UPLOAD = 20
MAX_PICTURE_BYTES = 25 * 1024 * 1024
_upload_lock = threading.Lock()


def _clean_label(folder_name):
    label = folder_name.replace("_", " ")
    for suffix in ("images", "Images", "IMAGES"):
        if label.endswith(suffix):
            label = label[: -len(suffix)]
    return " ".join(label.split())


def _clean_image_name(filename):
    return " ".join(Path(filename).stem.replace("_", " ").split())


def _url_for(path, base=None):
    rel = path.relative_to(BASE_DIR if base is None else base).as_posix()
    return "/static/" + quote(rel)


def _build_index():
    categories = []
    images_by_category = {}
    import storage_resolver as storage
    managed = storage.state()['mode'] == 'managed'
    local_dataset = Path(DATASET_DIR)
    company_dataset = storage.persistent_root() / 'company' / 'revisions' / 'data' / 'Processed_Dataset'
    roots = [(local_dataset / '3d asr images' / '3d asr images' / 'images', local_dataset, not managed)]
    if managed:
        roots.append((company_dataset / '3d asr images' / '3d asr images' / 'images', company_dataset, True))

    # Merge ship additions with the shared Platform baseline. A shared file
    # wins a same-path collision so provenance stays Default and reset never
    # depends on a ship-owned media copy.
    merged = {}
    for image_root, dataset_root, default_root in roots:
        if not image_root.exists():
            continue
        for folder in sorted(image_root.iterdir()):
            if not folder.is_dir():
                continue
            files = sorted(f for f in folder.iterdir() if f.suffix.lower() in IMAGE_EXTENSIONS and f.is_file())
            if not files:
                continue
            entries = merged.setdefault(folder.name, {})
            for f in files:
                relative = f.relative_to(dataset_root).as_posix()
                item = {"category": folder.name, "name": _clean_image_name(f.name),
                        "url": '/static/Processed_Dataset/' + quote(relative),
                        "_provenance": {"source": 'default' if default_root else 'local'}}
                key = f.name.casefold()
                if default_root:
                    entries[key] = item
                else:
                    entries.setdefault(key, item)

    for category, indexed in sorted(merged.items()):
        entries = [indexed[key] for key in sorted(indexed)]
        images_by_category[category] = entries
        categories.append({
            "category": category,
            "label": _clean_label(category),
            "count": len(entries),
            "thumbnail": entries[0]["url"],
            "_sources": sorted({item['_provenance']['source'] for item in entries}),
        })

    return categories, images_by_category


_CATEGORIES, _IMAGES_BY_CATEGORY = _build_index()


def list_categories():
    return _CATEGORIES


def _picture_type(data):
    """File type from the file's own bytes, so a renamed file cannot pass as a picture."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _safe_stem(name):
    """Visible name -> file name that cannot leave its folder."""
    stem = re.sub(r"[^\w ()\[\].,&+-]", "", " ".join(str(name).split()))
    return re.sub(r"\s+", " ", stem).strip(" .")[:150]


def add_pictures(category, new_label, pictures):
    """Adds pictures to a manual's folder, or to a new manual/topic folder.

    category: an existing folder name (as list_categories() gives it), or ""
    when new_label names a new manual or topic. pictures: [(name, bytes)].
    Everything is checked before anything is written. Returns the folder,
    its label and the number of pictures added.
    """
    global _CATEGORIES, _IMAGES_BY_CATEGORY
    if not pictures:
        raise ValueError("Choose at least one picture")
    if len(pictures) > MAX_PICTURES_PER_UPLOAD:
        raise ValueError(f"Add up to {MAX_PICTURES_PER_UPLOAD} pictures at a time")
    checked = []
    for name, data in pictures:
        kind = _picture_type(data or b"")
        if not kind:
            raise ValueError(f"“{name or 'This file'}” is not a JPG, PNG or WebP picture")
        if len(data) > MAX_PICTURE_BYTES:
            raise ValueError(f"“{name}” is larger than 25 MB")
        stem = _safe_stem(name)
        if not stem:
            raise ValueError("Give every picture a name")
        checked.append((stem, kind, data))

    with _upload_lock:
        if category:
            if category not in _IMAGES_BY_CATEGORY:
                raise KeyError("Manual or topic not found")
            folder = IMAGES_ROOT / category
        else:
            label = " ".join(str(new_label or "").split())
            if not label or len(label) > 120:
                raise ValueError("Enter a name for the new manual or topic (up to 120 characters)")
            match = next((item for item in _CATEGORIES if item["label"].casefold() == label.casefold()), None)
            if match:
                folder = IMAGES_ROOT / match["category"]
            else:
                stem = _safe_stem(label).replace(" ", "_")
                if not stem:
                    raise ValueError("Enter a name for the new manual or topic")
                folder = IMAGES_ROOT / f"{stem}_images"
        folder.mkdir(parents=True, exist_ok=True)
        written = []
        try:
            for stem, kind, data in checked:
                target, counter = folder / f"{stem}{kind}", 2
                while True:
                    try:
                        with target.open("xb") as out:  # never overwrite another picture
                            out.write(data)
                        break
                    except FileExistsError:
                        target, counter = folder / f"{stem} ({counter}){kind}", counter + 1
                written.append(target)
        except OSError:
            for path in written:
                path.unlink(missing_ok=True)
            raise
        finally:
            _CATEGORIES, _IMAGES_BY_CATEGORY = _build_index()
    return {"category": folder.name, "label": _clean_label(folder.name), "count": len(written)}


def list_images(category=None, search=None):
    if category:
        pool = _IMAGES_BY_CATEGORY.get(category, [])
    else:
        pool = [img for imgs in _IMAGES_BY_CATEGORY.values() for img in imgs]

    if search:
        needle = search.lower()
        pool = [img for img in pool if needle in img["name"].lower()]

    return pool


def _load_json(filename):
    import storage_resolver as storage
    path = (storage.path('dataset') if storage.state()['mode'] == 'managed' else DATASET_DIR) / filename
    if not path.exists():
        return None
    path = Path(path)
    stat = path.stat()
    return copy.deepcopy(_cached_json(str(path), stat.st_mtime_ns, stat.st_size))


@lru_cache(maxsize=32)
def _cached_json(path, modified, size):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def company_document(filename):
    """The Company baseline/approved revision, without ship customization."""
    return _load_json(filename)


def get_safety_precautions():
    import ship_overrides
    return ship_overrides.effective("safety", None, _load_json("safety_precautions.json"))


def get_tools_reference():
    import ship_overrides
    data = ship_overrides.effective("tools", None, _load_json("tools_reference.json"))
    if not isinstance(data, dict):
        return data

    # The tools data and its approved reference photos were extracted from
    # separate manual tables. Match them here so the technician library can
    # show the real item, not only a text-only inventory card.
    # Tool photos are shared defaults. Since the storage split, the dataset
    # lives under the company revision root, not under this ship's image root.
    import storage_resolver as storage
    image_folder = storage.path('dataset') / "images" / "tools"
    marker = image_folder.stat().st_mtime_ns if image_folder.exists() else 0
    image_entries = _tool_images(str(image_folder), marker)

    enriched = dict(data)
    enriched["tools"] = [
        {**tool, "image_url": _tool_photo(tool.get("name", ""), image_entries)}
        for tool in data.get("tools", [])
    ]
    return enriched


@lru_cache(maxsize=16)
def _tool_images(folder, modified):
    image_folder = Path(folder)
    return tuple(
        (path, _normalise_tool_name(path.stem))
        for path in image_folder.glob("*")
        if path.suffix.lower() in IMAGE_EXTENSIONS
    ) if image_folder.exists() else ()


@lru_cache(maxsize=2048)
def _tool_photo(name, entries):
    return _find_tool_image_url(name, entries)


def _normalise_tool_name(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.lower()).split())


def _find_tool_image_url(tool_name, image_entries):
    target = _normalise_tool_name(tool_name)
    if not target:
        return None
    by_name = {candidate: path for path, candidate in image_entries}
    # Only exact names or reviewed, genuine spelling/label variants are linked.
    # Fuzzy token overlap used to map unrelated items (for example Ladder to
    # Sand Paper, and Paint to High Temp Grease).
    aliases = {
        "dry vacuum cleaner": "dry vaccum cleaner",
        "fluorescent tube": "fluoroscent tube",
        "air compressor": "compressor",
        "safety harness": "safety harness dual point",
        "22 gauge solder wire 60 40 tin lead": "22 gauge solder wire",
        "insertion extraction tool power hv co axial": "power and high voltae contacts",
    }
    candidate = aliases.get(target, target)
    best_path = by_name.get(candidate)
    if best_path is None:
        # Some multi-contact entries share a single photograph of the same
        # crimping/removal tool. These are the only intentional name-family links.
        if target.startswith("crimping and removal tool "):
            best_path = by_name.get("crimping and removal tool")
        elif target.startswith("insertion extraction tool signal contacts"):
            best_path = by_name.get("extraction tool for signal contacts")
    if best_path is None:
        return None
    return "/static/Processed_Dataset/images/tools/" + quote(best_path.name)


def get_system_specifications():
    return _load_json("system_specifications.json")
