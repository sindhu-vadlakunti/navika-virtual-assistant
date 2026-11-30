"""Supervision client for NAVIKA's local Quest USB Gateway.

The gateway is deliberately a separate loopback-only Node process.  It is the
sole owner of native ADB and the ADB reverse rule, and it runs NAVIKA Cast: the
headset's own MediaProjection app streaming H.264 over ``adb forward``.  (The
legacy scrcpy mirror is kept only as a rollback path.)  FastAPI never touches
the headset USB device directly; it only starts, stops and queries the gateway
over its private localhost control API.
"""

from __future__ import annotations

import atexit
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from storage_resolver import path as storage_path
from pathlib import Path
from typing import Any

import requests


PROJECT_ROOT = Path(__file__).resolve().parent.parent
GATEWAY_PORT = int(os.environ.get("NAVIKA_QUEST_GATEWAY_PORT", "8765"))
GATEWAY_URL = f"http://127.0.0.1:{GATEWAY_PORT}"
GATEWAY_SCRIPT = (
    PROJECT_ROOT
    / "screen_copy_web"
    / "gateway"
    / "quest-gateway.mjs"
)
GATEWAY_NODE_ROOT = GATEWAY_SCRIPT.parent.parent
GATEWAY_BUILD_ID = "2026-11-03-app-install"
_CONTROL_TOKEN = secrets.token_urlsafe(32)
CAST_DIR = PROJECT_ROOT / "Tools" / "quest-cast"
RECORDINGS_DIR = storage_path('recordings')
_lock = threading.RLock()
_process: subprocess.Popen | None = None
_log_handle = None


def _kill_stale_gateways() -> None:
    """Kill any orphaned Node quest-gateway.mjs processes from a previous run.

    When the FastAPI server is restarted (e.g. port change) its atexit handler
    may not have had time to shut the Node child down cleanly.  A stale gateway
    holds the ADB server and the USB reverse tunnel, so a fresh start cannot
    claim the device and adb devices returns nothing.  We scan for any node.exe
    whose command line contains 'quest-gateway' and terminate it before we
    launch our own.
    """
    try:
        import psutil  # optional; skip silently if not installed
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                name = (proc.info["name"] or "").lower()
                cmdline = " ".join(proc.info["cmdline"] or [])
                if "node" in name and "quest-gateway" in cmdline:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except psutil.TimeoutExpired:
                        proc.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except ImportError:
        pass  # psutil not installed — skip silently


def _node_executable() -> str:
    configured = os.environ.get("NAVIKA_NODE_PATH", "").strip()
    if configured and Path(configured).is_file():
        return configured
    for candidate in (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "node.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "nodejs" / "node.exe",
    ):
        if candidate.is_file():
            return str(candidate)
    return "node"


def _adb_executable() -> tuple[str | None, str]:
    """Prefer the deployable private Platform Tools bundle.

    The two fallback forms exist solely so current development laptops can be
    migrated without changing their environment.  Production status makes the
    fallback explicit; deployment must install the bundled path.
    """
    bundled = PROJECT_ROOT / "Tools" / "quest-gateway" / "bin" / "adb.exe"
    if bundled.is_file():
        return str(bundled), "bundled"
    configured = os.environ.get("NAVIKA_ADB_PATH", "").strip()
    if configured and Path(configured).is_file():
        return configured, "environment-override"
    developer_hub = Path(r"C:\Program Files\Meta Quest Developer Hub\resources\bin\adb.exe")
    if developer_hub.is_file():
        return str(developer_hub), "development-fallback"
    sdk = Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk" / "platform-tools" / "adb.exe"
    if sdk.is_file():
        return str(sdk), "development-fallback"
    unity = _unity_sdk_adb()
    if unity:
        return unity, "unity-android-sdk"
    return None, "missing"


def _unity_sdk_adb() -> str | None:
    """adb from the newest Unity Hub editor with Android Build Support (no version hardcoded)."""
    hub = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Unity" / "Hub" / "Editor"
    try:
        editors = sorted(
            (p for p in hub.iterdir() if p.is_dir()),
            key=lambda p: [int(n) for n in re.findall(r"\d+", p.name)],
            reverse=True,
        )
    except OSError:
        return None
    for editor in editors:
        adb = editor / "Editor" / "Data" / "PlaybackEngines" / "AndroidPlayer" / "SDK" / "platform-tools" / "adb.exe"
        if adb.is_file():
            return str(adb)
    return None


def _request(method: str, path: str, timeout: float = 1.5) -> dict[str, Any] | None:
    try:
        response = requests.request(method, f"{GATEWAY_URL}{path}", timeout=timeout, headers={"Authorization": "Bearer " + _CONTROL_TOKEN})
        if response.ok:
            return response.json()
    except requests.RequestException:
        pass
    return None


def _base_status() -> dict[str, Any]:
    adb_path, adb_source = _adb_executable()
    return {
        "connected": False,
        "state": "disconnected",
        "cast_state": "stopped",
        "transport": "native-adb-reverse",
        "device_id": "",
        "device_name": "",
        "active_reverse_connections": 0,
        "fps": 0,
        "dropped_frames": 0,
        "diagnostic_code": "gateway_starting" if adb_path else "adb_bundle_missing",
        "diagnostic_message": (
            "Quest Gateway is starting."
            if adb_path
            else "Offline Android Platform Tools are missing. Place adb.exe in Tools/quest-gateway/bin."
        ),
        "adb_source": adb_source,
        "gateway_running": False,
    }


def ensure_started() -> dict[str, Any]:
    global _process, _log_handle
    import storage_resolver as storage
    storage.assert_epoch()
    if storage.state()['maintenance'] or not storage.operational():
        raise storage.StorageError('Quest Gateway is unavailable while local storage is offline')
    with _lock:
        ready = _request("GET", "/health")
        if ready and ready.get("build_id") == GATEWAY_BUILD_ID:
            # Health is public: a matching orphan may still use the previous
            # backend's private credential. Reuse only authenticated status;
            # get_status() would recursively restart through this same branch.
            status = _request("GET", "/v1/status")
            if status:
                status.setdefault("gateway_running", True)
                return status
        if _process is not None and _process.poll() is None:
            return _base_status()
        if not GATEWAY_SCRIPT.is_file():
            status = _base_status()
            status.update({
                "state": "error",
                "diagnostic_code": "gateway_assets_missing",
                "diagnostic_message": "NAVIKA Quest Gateway files are missing.",
            })
            return status

        _kill_stale_gateways()

        adb_path, adb_source = _adb_executable()
        env = os.environ.copy()
        env.update({
            "NAVIKA_QUEST_GATEWAY_PORT": str(GATEWAY_PORT),
            "NAVIKA_GATEWAY_CONTROL_TOKEN": _CONTROL_TOKEN,
            "NAVIKA_QUEST_API_PORT": "8030",
            "NAVIKA_QUEST_ADB": adb_path or "",
            "NAVIKA_QUEST_ADB_SOURCE": adb_source,
            "NAVIKA_CAST_APK": str(CAST_DIR / "navika-cast.apk"),
            "NAVIKA_CAST_MANIFEST": str(CAST_DIR / "navika-cast.json"),
            "NAVIKA_RECORDINGS_DIR": str(RECORDINGS_DIR),
        })
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        log_dir = PROJECT_ROOT / "media" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        _log_handle = open(log_dir / "quest_gateway.log", "a", encoding="utf-8")
        _process = subprocess.Popen(
            [_node_executable(), str(GATEWAY_SCRIPT)],
            cwd=str(GATEWAY_NODE_ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=_log_handle,
            stderr=_log_handle,
            creationflags=creationflags,
        )
    # Do not hold the lock while the child starts.
    for _ in range(15):
        time.sleep(0.1)
        if _request("GET", "/health"):
            break
    with _lock:
        if _process is not None and _process.poll() is not None:
            status = _base_status()
            status.update({
                "state": "error",
                "diagnostic_code": "gateway_process_failed",
                "diagnostic_message": "NAVIKA Quest Gateway did not start. Check the bundled Node runtime and gateway assets.",
            })
            return status
    return get_status()


def get_status() -> dict[str, Any]:
    status = _request("GET", "/v1/status")
    if status:
        status.setdefault("gateway_running", True)
        return status
    # The status endpoint doubles as a lightweight supervisor heartbeat. A
    # crashed child is restarted on the next normal UI/status poll; it never
    # needs a browser refresh or a manual ADB command.
    with _lock:
        should_restart = _process is None or _process.poll() is not None
    if should_restart:
        return ensure_started()
    return _base_status()


def connect() -> dict[str, Any]:
    ensure_started()
    status = _request("POST", "/v1/connect", timeout=8)
    return status or get_status()


def disconnect() -> dict[str, Any]:
    status = _request("POST", "/v1/disconnect", timeout=5)
    return status or get_status()


def stop_streaming() -> dict[str, Any]:
    """Stops Screen Cast only; preserves the Quest USB/API bridge."""
    status = _request("POST", "/v1/stream/stop", timeout=5)
    return status or get_status()


def start_streaming() -> dict[str, Any]:
    """Starts the optional Screen Cast after the wired bridge is ready."""
    ensure_started()
    status = _request("POST", "/v1/stream/start", timeout=8)
    return status or get_status()


class GatewayError(Exception):
    """A gateway call that failed with a stable code the UI can explain."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _call(method: str, path: str, timeout: float, body: dict[str, Any] | None = None) -> requests.Response:
    try:
        return requests.request(method, f"{GATEWAY_URL}{path}", timeout=timeout, json=body, headers={"Authorization": "Bearer " + _CONTROL_TOKEN})
    except requests.RequestException as error:
        raise GatewayError(503, "gateway_unavailable", "The NAVIKA Quest Gateway is not responding.") from error


def _json_or_error(response: requests.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        body = {}
    if not response.ok:
        raise GatewayError(response.status_code, body.get("code", "gateway_error"), body.get("message", "Quest Gateway request failed."))
    return body


def start_cast() -> dict[str, Any]:
    """Starts NAVIKA Cast; returns immediately while the headset asks for consent."""
    ensure_started()
    return _json_or_error(_call("POST", "/v1/cast/start", timeout=10))


def stop_cast() -> dict[str, Any]:
    return _json_or_error(_call("POST", "/v1/cast/stop", timeout=10))


def request_keyframe() -> dict[str, Any]:
    return _json_or_error(_call("POST", "/v1/cast/keyframe", timeout=3))


def get_snapshot() -> bytes:
    """Latest GOP of the cast stream, for a server-side screenshot decode."""
    response = _call("GET", "/v1/cast/snapshot", timeout=5)
    if not response.ok:
        _json_or_error(response)
    return response.content


def start_recording() -> dict[str, Any]:
    return _json_or_error(_call("POST", "/v1/recording/start", timeout=5))


def stop_recording() -> dict[str, Any]:
    return _json_or_error(_call("POST", "/v1/recording/stop", timeout=10))


def start_app_install(apk_path: str, package: str, sha256: str, replace: bool) -> dict[str, Any]:
    """Starts copying and installing an app APK on the headset; poll app_install_status()."""
    ensure_started()
    return _json_or_error(_call("POST", "/v1/apps/install", timeout=10,
                                body={"apk_path": apk_path, "package": package, "sha256": sha256, "replace": replace}))


def app_install_status() -> dict[str, Any]:
    return _json_or_error(_call("GET", "/v1/apps/install", timeout=3))


def installed_app(package: str) -> dict[str, Any]:
    """What the connected headset has installed for ``package`` (hashing a new build can take a while)."""
    return _json_or_error(_call("GET", f"/v1/apps/package?name={package}", timeout=130))


def stop() -> None:
    global _process, _log_handle
    with _lock:
        _request("POST", "/v1/shutdown", timeout=1)
        if _process is not None and _process.poll() is None:
            _process.terminate()
            try:
                _process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                _process.kill()
        _process = None
        if _log_handle is not None:
            _log_handle.close()
            _log_handle = None


atexit.register(stop)
