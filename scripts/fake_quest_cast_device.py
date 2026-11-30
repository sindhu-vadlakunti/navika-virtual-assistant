"""Fake NAVIKA Cast headset for automated tests (no Quest needed).

Speaks the device side of NCP/1 (same framing as navika-cast-android transport/Ncp.java) and
streams real H.264 made with PyAV/libx264: a moving bar plus a frame counter, at any size, so
tests can check the PC pipeline end to end (gateway, viewer protocol, recording, screenshot).
It proves the PC side only -- not MediaProjection, which only a real headset can prove.

    python scripts/fake_quest_cast_device.py --port 47810 [--width 1280 --height 720]
        [--deny] [--proto 2] [--token SECRET]
"""

from __future__ import annotations

import argparse
import json
import socket
import struct
import threading
import time
from fractions import Fraction

import av
import numpy as np

HELLO, CONFIG, KEY, DELTA, EVENT, PONG = 0x01, 0x02, 0x03, 0x04, 0x05, 0x06
AUTH, KEYFRAME_REQ, STOP, PING = 0x81, 0x82, 0x83, 0x84


def frame_bytes(kind: int, payload: bytes) -> bytes:
    return struct.pack(">BI", kind, len(payload)) + payload


def read_frame(sock: socket.socket) -> tuple[int, bytes]:
    head = _read_exact(sock, 5)
    kind, length = struct.unpack(">BI", head)
    return kind, _read_exact(sock, length)


def _read_exact(sock: socket.socket, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("closed")
        data += chunk
    return data


def split_nals(buf: bytes) -> list[bytes]:
    out, i, starts = [], 0, []
    while True:
        j = buf.find(b"\x00\x00\x01", i)
        if j < 0:
            break
        starts.append(j + 3)
        i = j + 3
    for n, s in enumerate(starts):
        end = starts[n + 1] - 3 if n + 1 < len(starts) else len(buf)
        if end > s and buf[end - 1] == 0:
            end -= 1
        out.append(buf[s:end])
    return out


class FakeDevice:
    def __init__(self, port: int, width: int = 1280, height: int = 720, fps: int = 30,
                 deny: bool = False, proto: int = 1, token: str | None = None,
                 report_size: tuple[int, int] | None = None):
        self.port, self.width, self.height, self.fps = port, width, height, fps
        # CONFIG's declared size; tests set a wrong one to prove the PC trusts the real SPS.
        self.report_size = report_size or (width, height)
        self.deny, self.proto, self.token = deny, proto, token
        self.stop_event = threading.Event()
        self.force_key = threading.Event()
        self.server = socket.create_server(("127.0.0.1", port), reuse_port=False)
        self.server.settimeout(0.5)
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.stop_requests = 0
        self.connections = 0

    def start(self) -> "FakeDevice":
        self.thread.start()
        return self

    def close(self) -> None:
        self.stop_event.set()
        try:
            self.server.close()
        except OSError:
            pass
        self.thread.join(timeout=5)

    def _serve(self) -> None:
        while not self.stop_event.is_set():
            try:
                conn, _ = self.server.accept()
            except (socket.timeout, OSError):
                continue
            self.connections += 1
            threading.Thread(target=self._client, args=(conn,), daemon=True).start()

    def _encoder(self):
        codec = av.CodecContext.create("libx264", "w")
        codec.width, codec.height, codec.pix_fmt = self.width, self.height, "yuv420p"
        codec.time_base = Fraction(1, self.fps)
        codec.framerate = Fraction(self.fps, 1)
        codec.options = {"preset": "ultrafast", "tune": "zerolatency",
                         "x264-params": f"keyint={self.fps}:min-keyint={self.fps}:scenecut=0:annexb=1:repeat-headers=1:bframes=0"}
        codec.open()
        return codec

    def _client(self, conn: socket.socket) -> None:
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        lock = threading.Lock()

        def send(kind: int, payload: bytes) -> None:
            with lock:
                conn.sendall(frame_bytes(kind, payload))

        try:
            conn.settimeout(3)
            kind, payload = read_frame(conn)
            if kind != AUTH or (self.token is not None and payload.decode() != self.token):
                conn.close()
                return
            conn.settimeout(None)
            hello = {"proto": self.proto, "state": "denied" if self.deny else "streaming", "session_id": "fake",
                     "device": {"model": "FakeQuest", "sdk": 34}, "encoder": {"name": "libx264", "hardware": False},
                     "target": {"width": self.width, "height": self.height, "fps": self.fps},
                     "actual": {"width": self.width, "height": self.height, "fps": self.fps}}
            send(HELLO, json.dumps(hello).encode())
            if self.deny:
                send(EVENT, json.dumps({"event": "consent_denied"}).encode())
                time.sleep(0.2)
                conn.close()
                return
            closed = threading.Event()
            threading.Thread(target=self._reader, args=(conn, send, closed), daemon=True).start()
            self._stream(send, closed)
        except (OSError, ConnectionError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _reader(self, conn, send, closed) -> None:
        try:
            while True:
                kind, payload = read_frame(conn)
                if kind == PING:
                    send(PONG, payload)
                elif kind == KEYFRAME_REQ:
                    self.force_key.set()
                elif kind == STOP:
                    self.stop_requests += 1
                    send(EVENT, json.dumps({"event": "stopping", "detail": "stop_requested"}).encode())
                    break
        except (OSError, ConnectionError):
            pass
        closed.set()

    def _stream(self, send, closed) -> None:
        codec = self._encoder()
        config_sent = False
        index = 0
        start = time.monotonic()
        while not closed.is_set() and not self.stop_event.is_set():
            img = np.full((self.height, self.width, 3), 30, np.uint8)
            x = (index * 8) % self.width
            img[:, x:x + 40] = (0, 200, 90)
            img[: self.height // 10, : (index % 100) * self.width // 100] = (240, 240, 240)
            frame = av.VideoFrame.from_ndarray(img, format="rgb24").reformat(format="yuv420p")
            frame.pts = index
            if self.force_key.is_set():
                self.force_key.clear()
                frame.pict_type = av.video.frame.PictureType.I
            for packet in codec.encode(frame):
                data = bytes(packet)
                pts_us = int(packet.pts * 1_000_000 / self.fps) if packet.pts is not None else index * 33_333
                if packet.is_keyframe and not config_sent:
                    params = [n for n in split_nals(data) if n and (n[0] & 0x1F) in (7, 8)]
                    sps_pps = b"".join(b"\x00\x00\x00\x01" + n for n in params)
                    send(CONFIG, struct.pack(">HHH", *self.report_size, self.fps) + sps_pps)
                    config_sent = True
                if not config_sent:
                    continue
                send(KEY if packet.is_keyframe else DELTA, struct.pack(">Q", pts_us) + data)
            index += 1
            delay = start + index / self.fps - time.monotonic()
            if delay > 0:
                time.sleep(delay)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=47810)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--deny", action="store_true")
    p.add_argument("--proto", type=int, default=1)
    p.add_argument("--token")
    a = p.parse_args()
    device = FakeDevice(a.port, a.width, a.height, a.fps, a.deny, a.proto, a.token).start()
    print(f"fake NAVIKA Cast device on 127.0.0.1:{a.port} ({a.width}x{a.height}@{a.fps})")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        device.close()


if __name__ == "__main__":
    main()
