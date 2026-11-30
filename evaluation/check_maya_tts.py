"""Exercise the running NAVIKA speech routes and save playable sample MP3s."""
import base64
import io
import json
import os
from pathlib import Path
import time

import av
import numpy as np
import requests


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evaluation/results/maya-tts-2026-11-18"
BASE = "http://127.0.0.1:8030"
CASES = [
    ("english", "en", "Hello. I am Navika, your radar assistant. How can I help you today?"),
    ("hindi", "hi", "नमस्ते। मैं नविका हूँ। रडार के बारे में आपका प्रश्न क्या है?"),
    ("hinglish", "hinglish", "Sir, receiver card digital signal processing ke liye use hota hai."),
    ("acronyms", "en", "The DRC is the Digital Receiver Card. FSU and PCR are separate radar units."),
    ("numbers", "en", "The manual lists 440 volts, 50 hertz, and a three phase supply."),
    ("formatting", "en", "**Receiver overview**\n- Digital signal processing.\n- Signal routing."),
    ("mixed", "hi", "PCR में Digital Receiver Card signal ko digital format mein convert karta hai."),
    ("long", "en", "The antenna receives the reflected radar signals. The receiver processes these signals and passes the information to the processing system. The display presents the available information to the operator. Navika answers questions using the reference documents. If those documents do not provide the answer, Navika should say that the information is unavailable. Always refer to the approved manual for the complete procedure."),
]


def inspect_audio(encoded, filename):
    data = base64.b64decode(encoded, validate=True)
    (OUT / filename).write_bytes(data)
    with av.open(io.BytesIO(data)) as audio:
        frames = list(audio.decode(audio=0))
    assert frames and all(f.sample_rate == 24000 and len(f.layout.channels) == 1 for f in frames)
    waveform = np.concatenate([f.to_ndarray().reshape(-1) for f in frames])
    rms = float(np.sqrt(np.mean(waveform.astype(np.float64) ** 2)))
    assert rms > 0.001, "Silent audio"
    return {"bytes": len(data), "seconds_audio": round(len(waveform) / 24000, 3), "rms": round(rms, 5)}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers["Origin"] = BASE
    report = {"health_before": session.get(BASE + "/health", timeout=5).json(), "runtime": [], "deferred": []}
    assert report["health_before"]["tts"]["provider"] == "maya"

    def save():
        (OUT / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    for name, language, text in CASES:
        started = time.monotonic()
        response = session.post(BASE + "/tts/synthesize", json={"text": text, "language": language}, timeout=180)
        response.raise_for_status()
        body = response.json()
        assert body["success"] and body["audio_available"], body
        assert body["audio_format"] == "mp3" and body["audio_mime_type"] == "audio/mpeg"
        metrics = inspect_audio(body["audio_base64"], name + ".mp3")
        row = {"case": name, "language": language, "text": text, "seconds_request": round(time.monotonic() - started, 3), **metrics}
        report["runtime"].append(row)
        save()
        print(json.dumps(row, ensure_ascii=True), flush=True)

    first = CASES[0]
    started = time.monotonic()
    cached = session.post(BASE + "/tts/synthesize", json={"text": first[2], "language": first[1]}, timeout=15).json()
    report["cache_replay_seconds"] = round(time.monotonic() - started, 3)
    assert cached["success"]
    assert base64.b64decode(cached["audio_base64"]) == (OUT / "english.mp3").read_bytes()
    for payload in ({"text": "Test", "language": "fr"}, {"text": "", "language": "en"}):
        assert session.post(BASE + "/tts/synthesize", json=payload, timeout=10).status_code == 422

    login = session.post(BASE + "/login", json={"username": "admin", "password": os.environ["NAVIKA_AUDIT_PASSWORD"],
                         "expected_role": "admin"}, timeout=15).json()
    assert login.get("success"), login.get("message")
    session.headers["Authorization"] = "Bearer " + login["token"]
    created = session.post(BASE + "/assistant/conversations", json={}, timeout=15)
    created.raise_for_status()
    cid = created.json()["id"]
    try:
        for index, question in enumerate(("What is the function of the Digital Receiver Card in PCR?",
                                          "PCR mein Digital Receiver Card ka function kya hai?")):
            started = time.monotonic()
            response = session.post(BASE + "/ask", json={"question": question, "conversation_id": cid, "defer_audio": True}, timeout=180)
            response.raise_for_status()
            body = response.json()
            assert body["response"] and body["audio_job_id"], body
            row = {"question": question, "answer": body["response"], "language": body["language"], "chunks": 0}
            chunks, after = [], 0
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                job_response = session.get(BASE + "/tts/jobs/" + body["audio_job_id"], params={"after": after}, timeout=10)
                job_response.raise_for_status()
                job = job_response.json()
                if job["audio_chunks"] and not chunks:
                    row["seconds_first_audio"] = round(time.monotonic() - started, 3)
                chunks.extend(job["audio_chunks"])
                after = job["next_chunk_index"]
                assert job["status"] != "failed", job.get("error")
                if job["status"] == "complete":
                    row.update(inspect_audio(job["audio_base64"], f"answer-{index + 1}.mp3"))
                    row["chunks"] = len(chunks)
                    assert chunks
                    row["first_chunk"] = inspect_audio(chunks[0], f"answer-{index + 1}-first-chunk.mp3")
                    break
                time.sleep(0.25)
            else:
                raise AssertionError("Deferred speech timed out")
            row["seconds_total"] = round(time.monotonic() - started, 3)
            report["deferred"].append(row)
            save()
            print(json.dumps(row, ensure_ascii=True), flush=True)
    finally:
        report["test_conversation_removed"] = session.delete(BASE + "/assistant/conversations/" + cid, timeout=15).ok
        report["test_session_logged_out"] = session.post(BASE + "/logout", json={}, timeout=15).ok
        save()
    report["health_after"] = session.get(BASE + "/health", timeout=5).json()
    report["passed"] = True
    save()
    print("Maya live application checks passed.", flush=True)


if __name__ == "__main__":
    main()
