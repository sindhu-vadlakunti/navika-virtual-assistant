"""End-to-end test of the NAVIKA Cast PC pipeline with a fake headset.

Runs the real Node gateway in its test-only fake-device mode against
scripts/fake_quest_cast_device.py (NCP/1 + real H.264). Proves the PC side: protocol, viewer
stream, recording (MP4, no re-encode), screenshots (PyAV decode), error states and reconnect.
It does NOT prove MediaProjection on a headset -- see docs/QUEST_CASTING_AUDIT.md for that.
"""

from __future__ import annotations

import json
import os
import socket
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import subprocess
import sys
import time
from pathlib import Path

import av
import pytest
import requests
from websockets.sync.client import connect as ws_connect

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import quest_capture  # noqa: E402
import quest_gateway  # noqa: E402
from fake_quest_cast_device import FakeDevice  # noqa: E402

ORIGIN = "http://127.0.0.1:8030"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Gateway:
    def __init__(self, tmp: Path):
        self.port = free_port()
        self.cast_port = free_port()
        self.recordings = tmp / "recordings"
        self.control = secrets.token_urlsafe(32)
        self.headers = {"Authorization": "Bearer " + self.control}
        class AuthHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            valid = True
            checks = []
            def do_GET(self):
                accepted = self.valid and self.path == "/security/cast-authorize" and self.headers.get("Cookie") == "navika_media_session=valid"
                self.checks.append((self.client_address, self.headers.get("Connection"), accepted))
                self.send_response(200 if accepted else 401)
                self.send_header("Content-Length", "0")
                self.end_headers()
            def log_message(self, *args):
                pass
        self.auth_handler = AuthHandler
        self.auth_server = ThreadingHTTPServer(("127.0.0.1", 0), AuthHandler)
        self.auth_thread = threading.Thread(target=self.auth_server.serve_forever, daemon=True)
        self.auth_thread.start()
        self.origin = f"http://127.0.0.1:{self.auth_server.server_port}"
        env = {
            **os.environ,
            "NAVIKA_QUEST_GATEWAY_PORT": str(self.port),
            "NAVIKA_GATEWAY_CONTROL_TOKEN": self.control,
            "NAVIKA_QUEST_API_PORT": str(self.auth_server.server_port),
            "NAVIKA_QUEST_ADB": "",
            "NAVIKA_CAST_FAKE_DEVICE": "1",
            "NAVIKA_CAST_LOCAL_PORT": str(self.cast_port),
            "NAVIKA_RECORDINGS_DIR": str(self.recordings),
            "NAVIKA_CAST_CONSENT_TIMEOUT_S": "4",
            "NAVIKA_CAST_GRACE_S": "12",
        }
        self.log = tmp / "gateway.log"
        self.proc = subprocess.Popen(
            [quest_gateway._node_executable(), str(quest_gateway.GATEWAY_SCRIPT)],
            cwd=str(quest_gateway.GATEWAY_NODE_ROOT), env=env,
            stdout=open(self.log, "w"), stderr=subprocess.STDOUT,
        )
        self.url = f"http://127.0.0.1:{self.port}"
        for _ in range(100):
            try:
                if requests.get(self.url + "/health", timeout=0.5).ok:
                    return
            except requests.RequestException:
                time.sleep(0.1)
        raise RuntimeError("gateway did not start:\n" + self.log.read_text())

    def cast(self) -> dict:
        return requests.get(self.url + "/v1/status", timeout=3, headers=self.headers).json()["navika_cast"]

    def wait(self, state: str, timeout: float = 15) -> dict:
        end = time.time() + timeout
        cast = {}
        while time.time() < end:
            cast = self.cast()
            if cast["cast_state"] == state:
                return cast
            time.sleep(0.2)
        raise AssertionError(f"expected {state}, got {cast}\n{self.log.read_text()[-2000:]}")

    def post(self, path: str) -> requests.Response:
        return requests.post(self.url + path, timeout=10, headers=self.headers)

    def close(self) -> None:
        self.auth_server.shutdown()
        self.auth_server.server_close()
        self.auth_thread.join(timeout=2)
        try:
            self.post("/v1/shutdown")
        except requests.RequestException:
            pass
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()


@pytest.fixture
def gateway(tmp_path):
    gw = Gateway(tmp_path)
    yield gw
    gw.close()


def mp4_facts(path: Path) -> dict:
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        frames = list(container.decode(stream))
        header = container.duration / 1_000_000 if container.duration else 0.0
        return {"codec": stream.codec_context.name, "width": stream.codec_context.width, "header_duration": header,
                "height": stream.codec_context.height, "frames": len(frames),
                "first_key": frames[0].key_frame if frames else False,
                "duration": float(frames[-1].time - frames[0].time) if len(frames) > 1 else 0.0}


def first_messages(gw: Gateway, timeout: float = 10) -> tuple[dict, bytes]:
    with ws_connect(f"ws://127.0.0.1:{gw.port}/v1/navika-cast", origin=gw.origin, additional_headers=gw.headers, open_timeout=5) as ws:
        config = None
        end = time.time() + timeout
        while time.time() < end:
            message = ws.recv(timeout=timeout)
            if isinstance(message, str):
                data = json.loads(message)
                if data.get("type") == "video-config":
                    config = data
            elif config:
                return config, message
        raise AssertionError("no video-config + frame from the viewer socket")


def test_stream_record_screenshot_stop(gateway):
    # CONFIG declares a wrong size on purpose: the PC must trust the real SPS instead.
    device = FakeDevice(gateway.cast_port, 1280, 720, report_size=(1, 1)).start()
    try:
        assert gateway.post("/v1/cast/start").ok
        cast = gateway.wait("streaming")
        assert cast["actual"]["width"] == 1280 and cast["actual"]["height"] == 720
        assert cast["device"]["model"] == "FakeQuest"

        config, first = first_messages(gateway)
        assert config["codec"].startswith("avc1.") and (config["width"], config["height"]) == (1280, 720)
        assert first[0] == 1, "a new viewer must start on a keyframe (cached GOP)"

        start = gateway.post("/v1/recording/start").json()
        assert start["id"].startswith("quest-cast-")
        assert gateway.post("/v1/recording/start").status_code == 409  # one at a time
        time.sleep(3.2)
        result = gateway.post("/v1/recording/stop").json()
        assert result["complete"] and result["width"] == 1280 and result["height"] == 720
        facts = mp4_facts(gateway.recordings / result["file"])
        assert facts["codec"] == "h264" and (facts["width"], facts["height"]) == (1280, 720)
        assert facts["first_key"] and facts["frames"] >= 60
        assert 2.0 <= facts["duration"] <= 4.0
        assert abs(facts["header_duration"] - result["duration_s"]) < 0.2, "duration is written into the MP4 header"
        sidecar = json.loads((gateway.recordings / f"{result['id']}.json").read_text())
        assert sidecar["state"] == "ready"

        gop = requests.get(gateway.url + "/v1/cast/snapshot", timeout=5, headers=gateway.headers).content
        image = quest_capture.decode_last_frame(gop)
        assert image.size == (1280, 720)

        assert gateway.post("/v1/cast/keyframe").ok
        stopped = gateway.post("/v1/cast/stop").json()
        assert stopped["navika_cast"]["cast_state"] == "stopped"
        time.sleep(0.3)
        assert device.stop_requests >= 1
        assert gateway.post("/v1/recording/start").status_code == 409  # not streaming
    finally:
        device.close()


def test_non_16x9_source_is_never_cropped(gateway):
    device = FakeDevice(gateway.cast_port, 640, 480).start()
    try:
        gateway.post("/v1/cast/start")
        gateway.wait("streaming")
        config, _ = first_messages(gateway)
        assert (config["width"], config["height"]) == (640, 480)
        gop = requests.get(gateway.url + "/v1/cast/snapshot", timeout=5, headers=gateway.headers).content
        assert quest_capture.decode_last_frame(gop).size == (640, 480)
    finally:
        device.close()


def test_consent_denied(gateway):
    device = FakeDevice(gateway.cast_port, deny=True).start()
    try:
        gateway.post("/v1/cast/start")
        cast = gateway.wait("error")
        assert cast["diagnostic_code"] == "consent_denied"
    finally:
        device.close()


def test_protocol_mismatch(gateway):
    device = FakeDevice(gateway.cast_port, proto=2).start()
    try:
        gateway.post("/v1/cast/start")
        assert gateway.wait("error")["diagnostic_code"] == "protocol_mismatch"
    finally:
        device.close()


def test_wrong_token_is_rejected_and_times_out(gateway):
    device = FakeDevice(gateway.cast_port, token="someone-else").start()
    try:
        gateway.post("/v1/cast/start")
        cast = gateway.wait("error", timeout=12)
        assert cast["diagnostic_code"] == "consent_timeout"
    finally:
        device.close()


def test_device_lost_keeps_recording_and_reconnects(gateway):
    device = FakeDevice(gateway.cast_port, 960, 540).start()
    try:
        gateway.post("/v1/cast/start")
        gateway.wait("streaming")
        gateway.post("/v1/recording/start")
        time.sleep(2.5)
        device.close()  # cable pulled / headset gone
        cast = gateway.wait("reconnecting", timeout=10)
        last = cast["last_recording"]
        assert last and last["end_reason"] == "device_lost" and not cast["recording"]["active"]
        facts = mp4_facts(gateway.recordings / last["file"])
        assert facts["frames"] > 20 and (facts["width"], facts["height"]) == (960, 540)

        device = FakeDevice(gateway.cast_port, 960, 540).start()  # headset back within grace
        gateway.wait("streaming", timeout=10)
    finally:
        device.close()


def test_gateway_status_reports_target_and_pipeline(gateway):
    cast = gateway.cast()
    assert cast["pipeline"] == "navika-cast"
    assert cast["target"]["width"] == 1920 and cast["target"]["height"] == 1080
    assert cast["cast_state"] == "stopped"
    assert requests.get(gateway.url + "/v1/cast/snapshot", timeout=3, headers=gateway.headers).status_code == 409


def test_gateway_rejects_anonymous_control_and_viewer(gateway):
    assert requests.post(gateway.url + "/v1/cast/start", timeout=3).status_code == 401
    assert requests.get(gateway.url + "/v1/cast/snapshot", timeout=3).status_code == 401
    with pytest.raises(Exception):
        with ws_connect(f"ws://127.0.0.1:{gateway.port}/v1/navika-cast", origin=gateway.origin, open_timeout=3):
            pytest.fail("anonymous viewer accepted")


def test_browser_viewer_cookie_is_revalidated(gateway):
    from websockets.exceptions import ConnectionClosed
    with ws_connect(f"ws://127.0.0.1:{gateway.port}/v1/navika-cast", origin=gateway.origin,
                    additional_headers={"Cookie": "navika_media_session=valid"}, open_timeout=3) as ws:
        gateway.auth_handler.valid = False
        end = time.time() + 8
        with pytest.raises(ConnectionClosed):
            while time.time() < end:
                ws.recv(timeout=8)


def test_browser_viewer_survives_rechecks_without_idle_connection_reuse(gateway):
    with ws_connect(f"ws://127.0.0.1:{gateway.port}/v1/navika-cast", origin=gateway.origin,
                    additional_headers={"Cookie": "navika_media_session=valid"}, open_timeout=3) as ws:
        assert json.loads(ws.recv(timeout=3))["type"] == "status"
        # Cross two production recheck boundaries, rather than only checking
        # initial upgrade. The HTTP/1.1 auth server permits persistent sockets.
        end = time.monotonic() + 13
        while len(gateway.auth_handler.checks) < 3 and time.monotonic() < end:
            time.sleep(.1)
        checks = list(gateway.auth_handler.checks)
        assert len(checks) >= 3
        assert all(accepted for _, _, accepted in checks)
        assert all(connection.lower() == "close" for _, connection, _ in checks)
        assert len({address for address, _, _ in checks}) == len(checks)
        assert ws.ping().wait(timeout=3)  # Same video socket is still usable.
        gateway.auth_handler.valid = False
        from websockets.exceptions import ConnectionClosed
        with pytest.raises(ConnectionClosed):
            ws.recv(timeout=8)
