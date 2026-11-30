"""Runtime status for the browser-owned Quest USB/ADB bridge.

The embedded screen-cast page owns the Quest USB interface through WebUSB.
It sends a short heartbeat here while its ADB reverse listener is available.
This module deliberately stores only transient connection state; a stale
heartbeat must never make the UI claim that a disconnected headset is online.
"""

import threading
from datetime import datetime, timezone


HEARTBEAT_TTL_SECONDS = 30
_lock = threading.RLock()
_state = {
    "state": "disconnected",
    "device_id": "",
    "device_name": "",
    "transport": "webusb-reverse",
    "last_heartbeat_utc": None,
    "active_tunnels": 0,
}


def _now():
    return datetime.now(timezone.utc)


def _iso(value):
    return value.isoformat(timespec="seconds") if value else None


def report(state, device_id="", device_name=""):
    normalized = (state or "").strip().lower()
    if normalized not in {"connected", "heartbeat", "disconnected", "error"}:
        raise ValueError("Unsupported USB bridge state")
    with _lock:
        if normalized in {"connected", "heartbeat"}:
            _state["state"] = "connected"
            _state["last_heartbeat_utc"] = _now()
            if device_id:
                _state["device_id"] = str(device_id).strip()
            if device_name:
                _state["device_name"] = str(device_name).strip()
        else:
            _state["state"] = normalized
            _state["last_heartbeat_utc"] = None
            _state["active_tunnels"] = 0
    return get_status()


def tunnel_opened():
    with _lock:
        _state["active_tunnels"] += 1
        _state["last_heartbeat_utc"] = _now()


def tunnel_closed():
    with _lock:
        _state["active_tunnels"] = max(0, _state["active_tunnels"] - 1)


def get_status():
    with _lock:
        heartbeat = _state["last_heartbeat_utc"]
        age_seconds = (
            max(0.0, (_now() - heartbeat).total_seconds())
            if heartbeat
            else None
        )
        connected = (
            _state["state"] == "connected"
            and age_seconds is not None
            and age_seconds <= HEARTBEAT_TTL_SECONDS
        )
        state = _state["state"] if connected else "disconnected"
        return {
            "connected": connected,
            "state": state,
            "device_id": _state["device_id"],
            "device_name": _state["device_name"],
            "transport": _state["transport"],
            "last_heartbeat_utc": _iso(heartbeat),
            "heartbeat_age_seconds": age_seconds,
            "active_tunnels": _state["active_tunnels"] if connected else 0,
        }


def reset_for_tests():
    with _lock:
        _state.update({
            "state": "disconnected",
            "device_id": "",
            "device_name": "",
            "transport": "webusb-reverse",
            "last_heartbeat_utc": None,
            "active_tunnels": 0,
        })
