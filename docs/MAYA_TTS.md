# Maya speech in NAVIKA

NAVIKA uses Maya 3 Native for English, Hindi and Hinglish. The engine repository
is named `maya2-native`, and the package/HTTP model is named `maya3`. The assistant
generates answers through NAVIKA's retrieval and generation pipeline; Maya 3 reads
that answer.

The existing legacy Maya/Kokoro/Rani modules remain in `backend/` and are not
deleted or overwritten. NAVIKA's production route is now isolated in
`backend/maya3_tts/`. The old `backend/maya_tts.py` remains available for
maintenance and rollback.

The actual installed engine is in Ubuntu at
`~/tts-tests/maya3-tts-test-SERVER`. The `maya-voice-chat` and
`maya-voice-chat-starter` folders are demo frontends/proxies, not additional
speech models. NAVIKA connects directly to the engine; port 3000 is unnecessary.

## Start

Open `Start_NAVIKA.exe` as usual. The backend checks `http://127.0.0.1:8080/health`
and reuses an existing Maya server. Otherwise it starts the installed engine in
Ubuntu using its own `.venv` and cached `maya-research/maya2-native` checkpoint.
No packages or model files are downloaded. A cold model start can take about a
minute on this machine. The existing Windows speech environment is separate
from Maya's Linux PyTorch/Transformers environment.

`http://127.0.0.1:8030/health` includes `tts.provider`, `tts.voice`, `tts.ready`
and the last error. Startup output is in `state/maya_tts.log`.

## Configuration

Superadmin > AI > TTS contains the service URL, voice, automatic startup,
Ubuntu distribution and Linux repository path. Default voice: `Nivedita`.
Available voices are listed at `http://127.0.0.1:8080/v1/voices`.

`NAVIKA_MAYA_URL` overrides the service URL. `NAVIKA_MAYA_CHECKPOINT` overrides
the checkpoint. To use a separately managed server, disable automatic startup
and configure its URL. Automatic startup supports local HTTP loopback URLs.

Moving NAVIKA's Windows folder alone does **not** copy the Ubuntu installation
or its cached model. On another machine, install/cache Maya separately and
configure the appropriate Linux repository or an existing Maya service URL.

## Audio behavior

The Maya API streams 24 kHz mono signed 16-bit PCM. NAVIKA encodes MP3 with
encoder delay/padding metadata, preserving the existing web and Unity contract.
Deferred answers publish independently playable chunks as speech arrives, plus
a complete MP3 for replay. Hindi/Hinglish use the native `hi` route, including
Roman Hinglish; the displayed answer is unchanged.

The managed Maya 3 service starts with one concurrent GPU seat, up to four
waiting requests, and a 10-second first-audio queue deadline. NAVIKA retries a
Maya HTTP 503 response up to twice, respecting the bounded `Retry-After` delay.
If Maya was started manually, restart it with matching `--max-pending 4
--queue-deadline-ms 10000` arguments for these queue settings to take effect.

Cache keys include Maya, checkpoint, URL, voice, language and normalization
version. Existing Kokoro/Rani clips are not reused. Visual Guide manifests must
also match the current voice; a missing clip can use the existing runtime TTS
endpoint. `backend/generate_visual_guide_step_audio.py` and
`backend/warm_tts_cache.py` now generate Maya clips when run.

If Maya is unavailable, an answer's text remains available and the speech job
reports failure. The backend does not silently switch to another voice.

## Validation

Run the focused tests with the project Python:

```powershell
.venv\Scripts\python -m unittest discover -s backend -p test_maya_tts.py -v
.venv\Scripts\python -m unittest discover -s backend -p test_tts_module.py -v
.venv\Scripts\python -m unittest discover -s backend -p test_visual_guide_audio.py -v
```

`evaluation/check_maya_tts.py` tests the running app, saves English, Hindi,
Hinglish, technical, numeric and long-answer MP3 samples, and exercises deferred
retrieval answers. It requires `NAVIKA_AUDIT_PASSWORD` for a temporary admin test
session. Its report and playable samples are under
`evaluation/results/maya-tts-2026-11-18/`. Automated checks verify audio delivery
and decoding; pronunciation and voice preference still require listening.
