# NAVIKA Cast: Quest casting over USB

NAVIKA Cast shows what the Quest wearer sees on the NAVIKA website: real-world passthrough, the NAVIKA Unity MR content, and its UI. The result is a single landscape 16:9 view, not the two-lens image the old scrcpy mirror produced. It also records MP4 files and takes screenshots on the PC.

It uses the supported Meta Horizon OS **MediaProjection** API, a USB cable, and nothing else: no Wi-Fi, internet, or cloud service.

> **Status (2026-10-07).** Implemented and verified on **Quest 3S** (G1 compatibility, see [QUEST_CASTING_AUDIT.md](QUEST_CASTING_AUDIT.md) §6), and covered by automated tests on the PC side. **Quest 3 acceptance (G2) has not been run yet.** The legacy scrcpy viewer stays installed as a rollback until that passes.

---

## 1. How it works

```
Quest (Horizon OS compositor: passthrough + NAVIKA Unity app + UI)
  └─ NAVIKA Cast app (com.navika.cast, no UI)
       MediaProjection → one VirtualDisplay (1920×1080 target) → MediaCodec H.264 (hardware)
       → NCP/1 server on the headset's 127.0.0.1:47800
           │  USB-C cable · `adb forward tcp:47810 tcp:47800` (ADB = transport/control only)
Windows PC (offline)
  node screen_copy_web/gateway/quest-gateway.mjs  (127.0.0.1:8765, started by FastAPI)
       ├─ stream hub (SPS/PPS + current GOP cache) → WebSocket /v1/navika-cast → browser WebCodecs
       ├─ recorder → fragmented MP4, no re-encode → media/recordings/quest-cast/ (temporary)
       └─ snapshot (latest GOP) → FastAPI decodes with PyAV → PNG
  python backend/rag_server.py (127.0.0.1:8030) → /quest/* API, NAVIKA website
```

- **Cropping.** The picture is the compositor's own single view. Nothing is cropped anywhere: the browser shows it contain-fit, and recordings and screenshots use the stream's real pixels.
- **Sizes.** Sizes come from the headset's real H.264 SPS, so the UI reports **actual** vs **target** resolution.
- **The Unity project is not modified.** The cast app relaunches the NAVIKA Unity activity right after consent, and capture continues in the background.
- **The existing USB bridge is unchanged.** The gateway still installs `adb reverse tcp:8030`, which the Unity app uses to reach FastAPI.

## 2. Operator use

1. Connect the Quest with a USB-C **data** cable. The headset must be awake and must have allowed USB debugging for this PC.
2. In NAVIKA, open **Screen Cast** and select **Start Cast**.
   - The first time, the gateway installs the NAVIKA Cast app on the headset automatically.
3. In the headset, allow screen sharing and choose **Entire view**. The headset returns to NAVIKA by itself. The live view appears on the website within a few seconds.
4. Use the panel controls:
   - **Screenshot** saves a PNG at the cast's real resolution.
   - **Start Recording** / **Stop Recording** records the headset's own video. On stop, a preview opens. Give it a name and tags and save it to **Pictures & Videos → Videos** (the shared reference video library), or discard it.
   - **Full Screen** shows only the cast picture (Esc or the corner button exits).
5. **Stop Cast** ends the session and closes the app on the headset.

Things to know:
- **Consent is needed every session.** This is a Meta privacy rule, and someone must wear the headset to approve it.
- **Opening the Quest system menu is fine.** But "Stop screenshare", or "Quit" on an app in the menu's dock, ends the cast. The website then says so; select Start Cast again.
- **Unplugging the cable** pauses the cast. Re-plug within about a minute and it resumes without a new consent. After that, the headset stops sharing by itself and Start Cast is needed.
- **Recording and Screenshot need a signed-in user.** Viewing does not.

## 3. View modes

| Mode | Status |
|---|---|
| **Widescreen 16:9** | The MediaProjection view, 1920×1080 target. Active |
| **Cinematic 16:9** | **Unavailable.** "Cinematic 16:9 is a Meta system casting feature and is not exposed through the supported third-party MediaProjection API." NAVIKA does not imitate it with crops or undocumented settings |

## 4. Requirements

**Quest (3 / 3S)**
- Developer Mode on.
- USB debugging allowed for this PC ("Always allow").
- Horizon OS with Android 14 (SDK 34) or newer; verified on build `UP1A.231005.007.A1`.

**Windows PC**
- The NAVIKA installation, including its Python `.venv` and Node.js. The production cast path needs **only Node built-ins**; `screen_copy_web/node_modules` is needed only for the legacy scrcpy rollback.
- `adb.exe`, found in this order: `Tools/quest-gateway/bin/adb.exe` → `NAVIKA_ADB_PATH` → Meta Quest Developer Hub → `%LOCALAPPDATA%\Android\Sdk` → Unity's Android SDK. Close other tools that drive the headset (scrcpy, SideQuest) while casting.
- PyAV (`av`, pinned in `requirements.txt`; it is also a faster-whisper dependency) for screenshots.

**Network.** None. Everything is loopback. **The browser must run on the same PC as NAVIKA**: the video socket is `ws://127.0.0.1:8765` and is not reachable from other machines.

**Headset app permissions** (each one required, nothing more):

| Permission | Why |
|---|---|
| `FOREGROUND_SERVICE` | Run the capture as a foreground service |
| `FOREGROUND_SERVICE_MEDIA_PROJECTION` | The service type MediaProjection requires (API 34) |
| `INTERNET` | Needed to open the loopback socket the PC reaches through `adb forward` |

There is no launcher icon. The app is started only by the NAVIKA gateway, and it serves video only to a client that presents the per-session token.

## 5. Build and deploy the headset app

The build runs offline with the JDK, Android SDK and Gradle bundled in Unity (6000.3.x with Android Build Support):

```powershell
# Development build (debug-signed) — what this installation currently ships:
powershell -ExecutionPolicy Bypass -File navika-cast-android\build.ps1 -Flavor cast -DevSigned

# Release build (needs the release key, see below):
powershell -ExecutionPolicy Bypass -File navika-cast-android\build.ps1 -Flavor cast [-Install]
```

The build writes `Tools/quest-cast/navika-cast.apk` and `navika-cast.json` (package, version_code, sha256, protocol, signing).

- **Deployment is automatic.** On Start Cast, the gateway compares the installed APK's SHA-256 with this file and installs or updates it over USB.
- **Signing changes are handled.** When the signing key changes (development → release), the gateway uninstalls and reinstalls once. The app keeps no data.
- **Version.** Bump `navikaCastVersionCode` in `navika-cast-android/gradle.properties` for each release.

### Release signing key (not created yet)

- Create it **once** for the product: `navika-cast-android\tools\new-signing-key.ps1`. It writes `%USERPROFILE%\.navika\signing\` and refuses to overwrite.
- The key is **never** committed (`*.jks`/`*.keystore` are gitignored).
- **Back the folder up to two offline locations.** Another build PC uses the same files via `NAVIKA_CAST_SIGNING`.
- A release build fails with a clear message if the key is missing.

### Measurement probe

`navika-cast-android\build.ps1 -Flavor probe` builds `com.navika.cast.probe`, which `scripts/quest_cast_probe.py` uses to measure a headset. Use it to accept a new headset model, such as Quest 3 (`--label quest3`), or after a Horizon OS update.

## 6. API

**FastAPI (`127.0.0.1:8030`).** Errors are returned as `{"detail": {"code", "message"}}`.

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/quest/viewer` | – | Redirects to the cast panel (`NAVIKA_CAST_PIPELINE=scrcpy` → legacy viewer) |
| GET | `/quest/status` | – | Bridge status plus `navika_cast` (state, target/actual, encoder, device, recording) |
| POST | `/quest/connect` | – | USB bridge only (Unity API path) |
| POST | `/quest/start-cast` | – | Body `{"mode": "widescreen"}`; `"cinematic"` → 422 `cinematic_unavailable` |
| POST | `/quest/stop-cast` | – | Also finalizes a running recording |
| POST | `/quest/screenshot` | session | PNG at `/static/quest-screenshots/…`; `{save_to_library, name}` optional |
| POST | `/quest/start-recording` | session | 409 `not_streaming` / `already_recording`; 507 `low_disk` (<2 GB free) |
| POST | `/quest/stop-recording` | session | Returns the recording (id, duration, size, preview url) |
| GET | `/quest/recordings` | session | Unsaved recordings (`ready` / `interrupted`) |
| GET | `/quest/recordings/{id}/file` | – | MP4 preview (Range supported; loopback-only server) |
| POST | `/quest/recordings/{id}/save` | session | `{name, tags}` → moved into Pictures & Videos (`media/procedure_videos`) |
| DELETE | `/quest/recordings/{id}` | session | Discard |

`/quest-gateway/*` and `/screen-recordings/upload` remain only for the legacy scrcpy viewer.

**cast_state values:** `stopped`, `installing`, `launching`, `awaiting_consent`, `connecting`, `streaming`, `reconnecting`, `stopping`, `error`.

## 7. Troubleshooting (diagnostic codes)

| Code | Meaning / action |
|---|---|
| `no_quest`, `rsa_approval_required`, `quest_offline` | Cable, Developer Mode, or the USB-debugging prompt in the headset |
| `adb_bundle_missing` | No adb.exe found (see §4) |
| `apk_bundle_missing` | `Tools/quest-cast/navika-cast.apk` missing: build it (§5) |
| `apk_install_failed` | adb install failed: check that the headset has space and is unlocked |
| `consent_denied` | The wearer declined sharing: select Start Cast again |
| `consent_timeout` | Nobody approved within 90 s (`NAVIKA_CAST_CONSENT_TIMEOUT_S`) |
| `projection_stopped` | Sharing was stopped from the headset (Stop screenshare / Quit in the system menu, or another app started sharing) |
| `device_lost` | No video for longer than the grace period (cable out, headset asleep) |
| `encoder_failed`, `start_failed` | The headset could not encode or capture: Start Cast again; if it repeats, reboot the headset |
| `protocol_mismatch` | Headset app and PC are from different versions: Start Cast reinstalls the bundled app |
| `gateway_unavailable` | The local gateway is not running: restart NAVIKA (logs: `media/logs/quest_gateway.log`) |
| `no_frame_yet`, `decode_failed` | Screenshot taken before a full picture arrived: try again in a second |

**Logs:**
- Gateway: `media/logs/quest_gateway.log`.
- Headset: `adb logcat -s NavikaCast NavikaCastNcp`.

## 8. Configuration (environment, all optional)

| Variable | Default | Why |
|---|---|---|
| `NAVIKA_CAST_WIDTH` / `_HEIGHT` / `_FPS` / `_BITRATE` | 1920 / 1080 / 30 / 12000000 | Target (measured clean on Quest 3S) |
| `NAVIKA_CAST_GOP_S` | 1 | Keyframe every second: fast join and recovery |
| `NAVIKA_CAST_CONSENT_TIMEOUT_S` | 90 | Time for the wearer to put the headset on and approve |
| `NAVIKA_CAST_GRACE_S` | 60 | How long the headset keeps capturing with no PC (cable re-plug) |
| `NAVIKA_CAST_DEVICE_LOST_MS` | 5000 | No bytes for this long = headset lost (PING every 2 s) |
| `NAVIKA_CAST_RETURN_TO` | auto | App to return the wearer to after consent (default: whatever app is in front) |
| `NAVIKA_CAST_PIPELINE` | `navika` | `scrcpy` = legacy viewer (rollback) |
| `NAVIKA_CAST_DEVICE_PORT` / `_LOCAL_PORT` | 47800 / 47810 | Headset and PC ends of `adb forward` |

## 9. Tests

```powershell
.venv\Scripts\python -m pytest backend\test_quest_cast_e2e.py backend\test_quest_capture.py
node --test "screen_copy_web/gateway/test/*.test.mjs"
```

**What the end-to-end test covers.** It runs the real gateway against `scripts/fake_quest_cast_device.py` (NCP/1 + real H.264) and checks:
- streaming and joining a viewer at a keyframe;
- sizes taken from the SPS;
- MP4 recording (decodable, header duration);
- screenshots, including a non-16:9 source passed through uncropped;
- consent denial, protocol mismatch, a wrong token, and device loss with a playable partial recording and reconnect.

**Limits.** These tests prove the PC side. Only a headset can prove MediaProjection, so use the probe (§5).

## 10. Known limitations

- **Quest 3 is not yet accepted.** Verified on Quest 3S only, and the Quest 3 hardware acceptance run (G2) is pending.
- **No Cinematic FOV.** This is a Meta system feature (§3).
- **Video only.** Audio (AudioPlaybackCapture) could be added in a later phase if needed.
- **Consent every session**, and the system menu's Stop screenshare / Quit end the cast (§2).
- **30 fps cadence.** At 30 fps on a 72 Hz display, frames arrive 28 / 42 ms apart; 36 fps may look smoother and will be evaluated in G2.
- **Development signing.** The bundled app is development-signed until the release key is created (§5).
- **Same PC only.** The viewer must run on the PC that runs NAVIKA (loopback only).

## 11. Rollback

1. **Runtime switch.** Set `NAVIKA_CAST_PIPELINE=scrcpy` and restart NAVIKA. The website then loads the legacy scrcpy viewer, which is still installed and unchanged.
2. **Code.** `git revert` the NAVIKA Cast commits on `feature/navika-cast`, or don't merge the branch.
3. **Headset.** `adb uninstall com.navika.cast` (and `com.navika.cast.probe`).

Saved recordings stay valid in every case, because they are ordinary library entries.
