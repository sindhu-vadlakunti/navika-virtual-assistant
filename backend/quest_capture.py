"""NAVIKA Cast screenshots and recordings (PC side).

Both come from the headset's own H.264 cast stream -- never from the browser window, the
desktop or scrcpy:

* Screenshot: the gateway hands over the latest GOP; PyAV decodes it here and the last frame
  is saved as a PNG at the stream's real resolution (no crop, no resize).
* Recording: the gateway muxes the received H.264 into a fragmented MP4 (no re-encode) in
  media/recordings/quest-cast/. A recording stays there until the user saves it to the shared
  reference video library, Pictures & Videos > Videos (moved), or discards it.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
from datetime import datetime
from storage_resolver import path as storage_path
from pathlib import Path
from typing import Any

import documents
import quest_gateway
import reference_videos

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCREENSHOT_DIR = storage_path('screenshots')
RECORDINGS_DIR = quest_gateway.RECORDINGS_DIR
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class CaptureError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------- screenshots


def parse_gop(blob: bytes) -> list[tuple[bool, int, bytes]]:
    """Gateway snapshot format: repeated [u8 key][u64 ptsUs][u32 len][Annex-B access unit]."""
    units, at = [], 0
    while at + 13 <= len(blob):
        key, pts, length = struct.unpack_from(">BQI", blob, at)
        at += 13
        if at + length > len(blob):
            break
        units.append((bool(key), pts, blob[at:at + length]))
        at += length
    return units


def decode_last_frame(gop: bytes):
    """Decodes a GOP (keyframe first) and returns the newest picture as a PIL image."""
    import av  # PyAV (bundled FFmpeg decoders); installed with faster-whisper, pinned in requirements

    units = parse_gop(gop)
    if not units or not units[0][0]:
        raise CaptureError(500, "decode_failed", "The cast snapshot did not start with a keyframe.")
    codec = av.CodecContext.create("h264", "r")
    last = None
    try:
        for _key, _pts, data in units:
            for frame in codec.decode(av.Packet(data)):
                last = frame
        for frame in codec.decode(None):  # flush delayed frames
            last = frame
    except av.error.FFmpegError as error:
        if last is None:
            raise CaptureError(500, "decode_failed", f"The cast picture could not be decoded: {error}") from error
    if last is None:
        raise CaptureError(500, "decode_failed", "The cast picture could not be decoded.")
    return last.to_image()


def take_screenshot(username: str = "", save_to_library: bool = False, name: str = "") -> dict[str, Any]:
    try:
        gop = quest_gateway.get_snapshot()
    except quest_gateway.GatewayError as error:
        raise CaptureError(error.status, error.code, error.message) from error
    image = decode_last_frame(gop)
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    captured = datetime.now()
    filename = f"quest-cast-{captured.strftime('%Y%m%d-%H%M%S-%f')[:-3]}.png"
    path = SCREENSHOT_DIR / filename
    image.save(path, format="PNG")
    result: dict[str, Any] = {
        "file": filename,
        "url": f"/static/quest-screenshots/{filename}",
        "width": image.width,
        "height": image.height,
        "captured_at": captured.isoformat(timespec="seconds"),
    }
    if save_to_library:
        ok, message, entry = documents.add_quest_screenshot_file(
            username, name or f"Quest screenshot {captured.strftime('%Y-%m-%d %H:%M:%S')}", path,
            tags="Quest, screenshot",
        )
        result["library"] = {"success": ok, "message": message, "document": entry}
    return result


# ---------------------------------------------------------------------------- recordings


def _sidecar(recording_id: str) -> Path:
    if not _ID.match(recording_id or ""):
        raise CaptureError(400, "invalid_recording_id", "Invalid recording id.")
    return RECORDINGS_DIR / f"{recording_id}.json"


def _load(recording_id: str) -> dict[str, Any]:
    sidecar = _sidecar(recording_id)
    if not sidecar.is_file():
        raise CaptureError(404, "recording_not_found", "Recording not found.")
    try:
        return json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CaptureError(500, "recording_unreadable", "Recording details could not be read.") from error


def _active_recording_id() -> str | None:
    recording = (quest_gateway.get_status().get("navika_cast") or {}).get("recording") or {}
    return recording.get("id") if recording.get("active") else None


def _public(info: dict[str, Any], active_id: str | None) -> dict[str, Any]:
    recording_id = info.get("id", "")
    video = RECORDINGS_DIR / f"{recording_id}.mp4"
    state = info.get("state", "ready")
    if state == "recording" and recording_id != active_id:
        state = "interrupted"  # gateway stopped mid-recording; the MP4 is still playable
    return {
        "id": recording_id,
        "state": state,
        "started_at": info.get("started_at"),
        "ended_at": info.get("ended_at"),
        "duration_s": info.get("duration_s"),
        "width": info.get("width"),
        "height": info.get("height"),
        "bytes": video.stat().st_size if video.is_file() else 0,
        "complete": bool(info.get("complete")),
        "end_reason": info.get("end_reason"),
        "url": f"/quest/recordings/{recording_id}/file" if video.is_file() else None,
    }


def list_recordings() -> list[dict[str, Any]]:
    if not RECORDINGS_DIR.is_dir():
        return []
    active_id = _active_recording_id()
    items = []
    for sidecar in RECORDINGS_DIR.glob("*.json"):
        try:
            info = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if info.get("state") == "empty":
            continue
        items.append(_public(info, active_id))
    return sorted(items, key=lambda item: item.get("started_at") or "", reverse=True)


def recording_file(recording_id: str) -> Path:
    _load(recording_id)
    video = RECORDINGS_DIR / f"{recording_id}.mp4"
    if not video.is_file():
        raise CaptureError(404, "recording_not_found", "Recording file not found.")
    return video


def save_recording(recording_id: str, username: str, name: str, tags: str = "") -> dict[str, Any]:
    info = _load(recording_id)
    if recording_id == _active_recording_id():
        raise CaptureError(409, "still_recording", "Stop the recording before saving it.")
    name = (name or "").strip()
    if not name:
        raise CaptureError(400, "invalid_name", "Give the recording a name.")
    video = recording_file(recording_id)

    def move_into_library(target: Path) -> None:
        # Copy first: add_video may remove its target if metadata cannot commit.
        # The source and sidecar remain retryable until registration succeeds.
        shutil.copyfile(video, target)

    size = f"{info['width']}×{info['height']}, " if info.get("width") else ""
    description = (f"Quest live cast recording ({size}{round(info.get('duration_s') or 0)} s), "
                   f"saved by {username} on {datetime.now().strftime('%Y-%m-%d %H:%M')}.")
    tag_names = [tag.strip() for tag in (tags or "").split(",") if tag.strip()][:20]
    try:
        # Same shared library as the admin upload: Pictures & Videos > Videos.
        entry = reference_videos.add_video(name, description, tag_names, ".mp4", move_into_library,
                                           folder="Quest recordings")
    except ValueError as error:
        raise CaptureError(400, "invalid_recording_details", str(error)) from error
    except OSError as error:
        raise CaptureError(500, "recording_save_failed", f"The recording could not be saved: {error}") from error
    try:
        video.unlink(missing_ok=True)
        _sidecar(recording_id).unlink(missing_ok=True)
    except OSError:
        import audit_log
        audit_log.append(username, "quest.recording_cleanup_pending", recording_id)
    return {"message": "Recording saved to Pictures & Videos.", "video": entry,
            "duration_s": info.get("duration_s")}


def discard_recording(recording_id: str) -> None:
    _load(recording_id)
    if recording_id == _active_recording_id():
        raise CaptureError(409, "still_recording", "Stop the recording before discarding it.")
    (RECORDINGS_DIR / f"{recording_id}.mp4").unlink(missing_ok=True)
    _sidecar(recording_id).unlink(missing_ok=True)
