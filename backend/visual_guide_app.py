"""NAVIKA Visual Guidance headset app: install and upgrade from this PC (Platform Admin).

The Unity build is dropped into ``visual_guide_apk/``. Its identity (package,
versionCode, versionName) is read from the APK's own binary manifest, so no
Android build tools are needed on the product PC. The Quest Gateway does the
copy and ``pm install``; this module decides what may be installed, compares
versions with the headset and records every attempt in the audit log.

A build is tracked by versionCode *and* SHA-256: Unity keeps the same
versionCode across rebuilds unless "Bundle Version Code" is raised, and such a
rebuild must not look "up to date".
"""

from __future__ import annotations

import hashlib
import os
import struct
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import audit_log
import quest_gateway

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APK_DIR = Path(os.environ.get("NAVIKA_VISUAL_GUIDE_APK_DIR") or PROJECT_ROOT / "visual_guide_apk")
# Only this package may be installed from the folder; anything else dropped there is refused.
PACKAGE = os.environ.get("NAVIKA_VISUAL_GUIDE_PACKAGE", "com.EdgeforceSolutionPvtLtd.Navika")
AUDIT_ACTION = "visual_guide_app.install"

_lock = threading.Lock()
_hash_cache: dict[tuple[str, int, int], str] = {}
_watching: set[str] = set()


class AppInstallError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


# ---------------------------------------------------------------- APK manifest (binary XML)

_ATTR_VERSION_CODE = 0x0101021B
_ATTR_VERSION_NAME = 0x0101021C
_ATTR_MIN_SDK = 0x0101020C


def _string_pool(data: bytes, offset: int) -> list[str]:
    _, header_size, _, count, _, flags, strings_start, _ = struct.unpack_from("<HHIIIIII", data, offset)
    utf8 = bool(flags & 0x100)
    offsets = struct.unpack_from(f"<{count}I", data, offset + header_size)
    base = offset + strings_start
    strings = []
    for item in offsets:
        at = base + item
        if utf8:
            at += 2 if data[at] & 0x80 else 1  # UTF-16 length, unused
            length = data[at]
            if length & 0x80:
                length = ((length & 0x7F) << 8) | data[at + 1]
                at += 1
            strings.append(data[at + 1:at + 1 + length].decode("utf-8", "replace"))
        else:
            length = struct.unpack_from("<H", data, at)[0]
            if length & 0x8000:
                length = ((length & 0x7FFF) << 16) | struct.unpack_from("<H", data, at + 2)[0]
                at += 2
            strings.append(data[at + 2:at + 2 + length * 2].decode("utf-16-le", "replace"))
    return strings


def read_manifest(apk: Path) -> dict[str, Any]:
    """package, version_code, version_name and min_sdk from AndroidManifest.xml."""
    with zipfile.ZipFile(apk) as archive:
        data = archive.read("AndroidManifest.xml")
    strings: list[str] = []
    resource_ids: tuple[int, ...] = ()
    result: dict[str, Any] = {}
    offset = struct.unpack_from("<H", data, 2)[0]
    while offset + 8 <= len(data):
        chunk_type, header_size, size = struct.unpack_from("<HHI", data, offset)
        if size < 8:
            break
        if chunk_type == 0x0001:
            strings = _string_pool(data, offset)
        elif chunk_type == 0x0180:
            resource_ids = struct.unpack_from(f"<{(size - header_size) // 4}I", data, offset + header_size)
        elif chunk_type == 0x0102:
            name_index, attr_start, attr_size, attr_count = struct.unpack_from("<4xIHHH", data, offset + header_size)
            element = strings[name_index]
            if element in ("manifest", "uses-sdk"):
                at = offset + header_size + attr_start
                for _ in range(attr_count):
                    _, attr_name, raw, _, data_type, value = struct.unpack_from("<IIIHxBI", data, at)
                    at += attr_size
                    res_id = resource_ids[attr_name] if attr_name < len(resource_ids) else 0
                    text = strings[raw] if raw != 0xFFFFFFFF else (strings[value] if data_type == 0x03 else None)
                    if element == "manifest" and strings[attr_name] == "package":
                        result["package"] = text
                    elif res_id == _ATTR_VERSION_CODE:
                        result["version_code"] = int(text) if text else value
                    elif res_id == _ATTR_VERSION_NAME:
                        result["version_name"] = text if text is not None else str(value)
                    elif res_id == _ATTR_MIN_SDK:
                        result["min_sdk"] = int(text) if text and text.isdigit() else value
            if element == "application":
                break
        offset += size
    if not result.get("package"):
        raise ValueError("AndroidManifest.xml has no package name")
    return result


def _sha256(path: Path) -> str:
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    with _lock:
        if key in _hash_cache:
            return _hash_cache[key]
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(block)
    with _lock:
        _hash_cache[key] = digest.hexdigest()
    return _hash_cache[key]


# ---------------------------------------------------------------- state

def bundle() -> dict[str, Any]:
    """The APK in visual_guide_apk/ (the highest versionCode, then the newest file, if several)."""
    files = sorted(APK_DIR.glob("*.apk")) if APK_DIR.is_dir() else []
    if not files:
        return {"available": False, "code": "apk_missing", "folder": str(APK_DIR),
                "message": f"No app file found. Put the Visual Guidance .apk in {APK_DIR}."}
    candidates, unreadable = [], []
    for file in files:
        try:
            candidates.append((file, read_manifest(file)))
        except (OSError, KeyError, ValueError, struct.error, zipfile.BadZipFile):
            unreadable.append(file.name)
    if not candidates:
        return {"available": False, "code": "apk_invalid", "folder": str(APK_DIR),
                "message": "The file in the app folder is not a readable Android app: " + ", ".join(unreadable)}
    file, manifest = max(candidates, key=lambda item: (item[1].get("version_code", 0), item[0].stat().st_mtime_ns))
    stat = file.stat()
    result = {
        "available": True, "folder": str(APK_DIR), "file_name": file.name, "path": str(file),
        "size": stat.st_size, "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(timespec="seconds"),
        "package": manifest["package"], "version_code": manifest.get("version_code", 0),
        "version_name": manifest.get("version_name", ""), "min_sdk": manifest.get("min_sdk"),
        "sha256": _sha256(file), "other_files": [item.name for item in files if item != file],
    }
    if manifest["package"] != PACKAGE:
        result.update(available=False, code="wrong_package",
                      message=f"{file.name} is {manifest['package']}, not the NAVIKA Visual Guidance app ({PACKAGE}).")
    return result


def _compare(app: dict[str, Any], installed: dict[str, Any] | None) -> dict[str, str]:
    """The single next action, worded for the operator."""
    if not app.get("available"):
        return {"action": "none", "label": "", "summary": app.get("message", "")}
    name = app["version_name"] or str(app["version_code"])
    if installed is None:
        return {"action": "connect", "label": "", "summary": "Connect the Quest with a USB data cable, then select Check headset."}
    if not installed.get("installed"):
        return {"action": "install", "label": f"Install Visual Guidance {name}", "summary": "Not installed on the headset."}
    if installed["version_code"] < app["version_code"]:
        return {"action": "upgrade", "label": f"Upgrade to {name}",
                "summary": f"Upgrade available: headset has {installed['version_name'] or installed['version_code']}."}
    if installed["version_code"] > app["version_code"]:
        return {"action": "downgrade", "label": f"Replace with older {name}",
                "summary": "The headset has a newer version than the file on this PC. Replacing it removes the app's data on the headset."}
    if installed.get("sha256") and installed["sha256"] == app["sha256"]:
        return {"action": "up_to_date", "label": "Up to date", "summary": "The headset has exactly this build."}
    if not installed.get("sha256"):
        return {"action": "reinstall", "label": f"Reinstall {name}", "summary": "Same version number; the installed build could not be compared."}
    return {"action": "reinstall", "label": f"Install this build of {name}",
            "summary": "Same version number but a different build. Raise the Bundle Version Code in Unity for every release so versions stay traceable."}


def history(limit: int = 8) -> list[dict[str, Any]]:
    try:
        entries = [entry for entry in audit_log.read(limit=2000) if entry.get("action") == AUDIT_ACTION]
    except (OSError, ValueError):
        return []
    return [{"ts": entry.get("ts"), "actor": entry.get("actor"), **(entry.get("details") or {})} for entry in entries[:limit]]


def status(check_headset: bool = False) -> dict[str, Any]:
    app = bundle()
    job = job_status()
    headset: dict[str, Any] = {"connected": False, "message": "Quest Gateway is not running."}
    installed = None
    try:
        gateway = quest_gateway.connect() if check_headset else quest_gateway.get_status()
        headset = {"connected": bool(gateway.get("connected")), "device_name": gateway.get("device_name", ""),
                   "serial": gateway.get("device_id", ""), "message": gateway.get("diagnostic_message", "")}
        if headset["connected"] and job.get("state") in (None, "idle", "done", "failed"):
            info = quest_gateway.installed_app(PACKAGE)
            installed = info if info.get("installed") is not None else None
    except quest_gateway.GatewayError as error:
        headset["message"] = error.message
    except Exception as error:  # storage maintenance, gateway start failure
        headset["message"] = str(error) or "Quest Gateway is unavailable."
    return {"package": PACKAGE, "bundle": app, "headset": headset, "installed": installed,
            "next": _compare(app, installed), "job": job, "history": history()}


def job_status() -> dict[str, Any]:
    try:
        return quest_gateway.app_install_status()
    except quest_gateway.GatewayError:
        return {"state": "idle"}


# ---------------------------------------------------------------- install

def start(actor: str, expected_sha256: str, replace: bool = False) -> dict[str, Any]:
    app = bundle()
    if not app.get("available"):
        raise AppInstallError(409, app.get("code", "apk_missing"), app.get("message", "No app file is available."))
    if expected_sha256 and expected_sha256.lower() != app["sha256"]:
        raise AppInstallError(409, "apk_changed", "The app file changed since this page loaded. Select Check headset and try again.")
    try:
        job = quest_gateway.start_app_install(app["path"], PACKAGE, app["sha256"], replace)
    except quest_gateway.GatewayError as error:
        raise AppInstallError(error.status if error.status < 500 else 503, error.code, error.message) from None
    target = {"version_name": app["version_name"], "version_code": app["version_code"],
              "sha256": app["sha256"], "file_name": app["file_name"], "size": app["size"]}
    threading.Thread(target=_record_when_finished, args=(actor, job["id"], target, replace),
                     name="visual-guide-install-audit", daemon=True).start()
    return job


def _record_when_finished(actor: str, job_id: str, target: dict[str, Any], replace: bool) -> None:
    """One audit entry per attempt, written when the gateway reports the outcome."""
    with _lock:
        if job_id in _watching:
            return
        _watching.add(job_id)
    deadline = time.monotonic() + 45 * 60
    job: dict[str, Any] = {}
    try:
        while time.monotonic() < deadline:
            try:
                job = quest_gateway.app_install_status()
            except quest_gateway.GatewayError:
                job = {"id": job_id, "state": "failed", "code": "gateway_unavailable", "message": "The Quest Gateway stopped during installation."}
            if job.get("id") != job_id or job.get("state") in ("done", "failed"):
                break
            time.sleep(1)
        previous, installed = job.get("previous") or {}, job.get("installed") or {}
        audit_log.append(actor, AUDIT_ACTION, PACKAGE, {
            "result": "installed" if job.get("state") == "done" else "failed",
            "code": job.get("code", "") if job.get("state") != "done" else "",
            "message": job.get("message", "") if job.get("state") != "done" else "",
            "device_name": job.get("device_name", ""), "serial": job.get("serial", ""),
            "from_version": (previous.get("version_name") or str(previous.get("version_code"))) if previous.get("installed") else None,
            "from_version_code": previous.get("version_code") if previous.get("installed") else None,
            "to_version": target["version_name"], "to_version_code": target["version_code"],
            "installed_version_code": installed.get("version_code"),
            "sha256": target["sha256"], "file_name": target["file_name"], "replace": replace,
        })
    finally:
        with _lock:
            _watching.discard(job_id)
