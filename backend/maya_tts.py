"""Use the existing local Maya service without importing its Linux CUDA stack."""

import logging
import io
import os
from pathlib import Path, PureWindowsPath
import subprocess
import threading
import time
from urllib.parse import urlsplit

import av
import numpy as np
import requests

import settings_store


log = logging.getLogger("tts.maya")
ROOT = Path(__file__).resolve().parent.parent
SAMPLE_RATE = 24000
CHUNK_BYTES = SAMPLE_RATE * 2  # One second, independently playable MP3 chunks.
MAX_AUDIO_BYTES = SAMPLE_RATE * 2 * 600
_start_lock = threading.Lock()
_synthesis_lock = threading.Lock()
_status = {"provider": "maya", "ready": False, "voice": "Nivedita"}
_process = None


def configuration():
    return {
        "url": os.environ.get("NAVIKA_MAYA_URL", settings_store.get("tts_maya_url")).rstrip("/"),
        "voice": settings_store.get("tts_maya_voice"),
        "checkpoint": os.environ.get("NAVIKA_MAYA_CHECKPOINT", "maya-research/maya2-native"),
    }


def backend_id(language):
    if language not in {"en", "hi", "hinglish"}:
        raise ValueError(f"Unsupported TTS language: {language}")
    cfg = configuration()
    return f"maya:{cfg['checkpoint']}:{cfg['voice']}:{cfg['url']}:pcm-s16le-24000-v1"


def status():
    """A nonblocking snapshot for NAVIKA's launcher health endpoint."""
    return {**_status, "voice": configuration()["voice"]}


def _health(url):
    try:
        response = requests.get(url + "/health", timeout=(1, 2))
        data = response.json()
        if not isinstance(data, dict) or "ready" not in data or "server" not in data:
            raise RuntimeError(f"{url} is not a Maya TTS service")
        if data.get("failed"):
            raise RuntimeError(f"Maya model failed to load: {data['failed']}")
        return bool(response.ok and data.get("ready")), True
    except requests.ConnectionError:
        return False, False
    except requests.Timeout:
        return False, True


def _wsl_path(path):
    path = PureWindowsPath(path)
    if not path.drive or path.drive.startswith("\\"):
        raise RuntimeError("Maya startup requires a local Windows drive path")
    return "/mnt/" + path.drive[0].lower() + "/" + "/".join(path.parts[1:])


def _launch(cfg):
    global _process
    parsed = urlsplit(cfg["url"])
    if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1"} or parsed.path:
        raise RuntimeError("Start your remote Maya service, or configure a local http://127.0.0.1 URL")
    script = ROOT / "scripts" / "start_maya_tts.sh"
    log_path = ROOT / "state" / "maya_tts.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    arguments = [
        settings_store.get("tts_maya_repository"), cfg["checkpoint"],
        str(parsed.port or 80),
    ]
    kwargs = {"stdin": subprocess.DEVNULL}
    if os.name == "nt":
        command = ["wsl.exe", "--distribution", settings_store.get("tts_maya_distribution"),
                   "--exec", "bash", _wsl_path(script), *arguments, _wsl_path(log_path)]
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    else:
        command = ["bash", str(script), *arguments, str(log_path)]
    # Keep the WSL client alive with its Linux server, including on machines
    # where WSL terminates background-only sessions when the client exits.
    with log_path.open("ab") as output:
        _process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT, **kwargs)
    log.info("Maya launch requested; model log: %s", log_path)


def ensure_ready(timeout=210):
    cfg = configuration()
    with _start_lock:
        try:
            ready, reachable = _health(cfg["url"])
            if ready:
                _status.update(ready=True, error=None)
                return
            if not reachable:
                if not settings_store.get("tts_maya_autostart"):
                    raise RuntimeError(f"Maya is offline at {cfg['url']}; start the Maya service")
                _launch(cfg)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if _process is not None and _process.poll() not in (None, 0):
                    raise RuntimeError("Maya process exited; see state/maya_tts.log")
                ready, _ = _health(cfg["url"])
                if ready:
                    voices = requests.get(cfg["url"] + "/v1/voices", timeout=(2, 5))
                    voices.raise_for_status()
                    available = {item["id"].lower() for item in voices.json()["voices"]}
                    if cfg["voice"].lower() not in available:
                        raise RuntimeError(f"Maya voice {cfg['voice']!r} is not installed")
                    _status.update(ready=True, error=None)
                    return
                time.sleep(1)
            raise RuntimeError("Maya startup timed out; see state/maya_tts.log")
        except Exception as exc:
            _status.update(ready=False, error=str(exc))
            raise


def _encode(pcm):
    # A seekable MP3 container writes encoder delay/padding metadata. Without
    # it, independently played stream chunks add audible gaps every second.
    output = io.BytesIO()
    with av.open(output, mode="w", format="mp3") as container:
        stream = container.add_stream("libmp3lame", rate=SAMPLE_RATE)
        stream.bit_rate = 96000
        stream.layout = "mono"
        frame = av.AudioFrame.from_ndarray(
            np.frombuffer(pcm, dtype="<i2").reshape(1, -1), format="s16", layout="mono")
        frame.sample_rate = SAMPLE_RATE
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    return output.getvalue()


def synthesize(text, language, on_chunk=None):
    backend_id(language)  # Validate before sending a request.
    if not text.strip():
        raise ValueError("Cannot synthesize empty text")
    if len(text) > 8000:
        raise ValueError("Maya speech text exceeds 8000 characters")
    cfg = configuration()
    payload = {"model": "maya3", "input": text, "voice": cfg["voice"],
               "language": "hi" if language == "hinglish" else language,
               "response_format": "pcm", "normalize": True}
    with _synthesis_lock:
        ensure_ready()
        audio, pending, index = bytearray(), bytearray(), 0
        try:
            with requests.post(cfg["url"] + "/v1/audio/speech", json=payload,
                               stream=True, timeout=(5, 120)) as response:
                response.raise_for_status()
                if response.headers.get("Content-Type", "").split(";")[0] != "audio/pcm":
                    raise RuntimeError("Maya returned an unexpected audio format")
                for header, expected in (("X-Sample-Rate", "24000"), ("X-Channels", "1"),
                                         ("X-Encoding", "pcm_s16le")):
                    if response.headers.get(header) != expected:
                        raise RuntimeError(f"Maya returned unsupported {header}")
                for block in response.iter_content(chunk_size=8192):
                    audio.extend(block)
                    if len(audio) > MAX_AUDIO_BYTES:
                        raise RuntimeError("Maya audio exceeds the ten minute limit")
                    if on_chunk is not None:
                        pending.extend(block)
                        while len(pending) >= CHUNK_BYTES:
                            on_chunk(_encode(bytes(pending[:CHUNK_BYTES])), index)
                            del pending[:CHUNK_BYTES]
                            index += 1
                if not audio or len(audio) % 2:
                    raise RuntimeError("Maya returned empty or incomplete PCM audio")
                if on_chunk is not None and pending:
                    on_chunk(_encode(bytes(pending)), index)
            _status.update(ready=True, error=None)
            return _encode(bytes(audio))
        except Exception as exc:
            _status.update(ready=False, error=str(exc))
            raise
