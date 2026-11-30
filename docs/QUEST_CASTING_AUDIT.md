# Quest Casting Audit: scrcpy → NAVIKA Cast (MediaProjection)

**Status (2026-10-07):** Gate G1 is **not yet met**.
- **Quest 3S compatibility: PASS** for capturing NAVIKA + passthrough + UI. This includes a clean, uninterrupted full-length run, a measured return to NAVIKA, and consent shown every session (§6). The radar/highlight check was deferred.
- **Quest 3**, the primary acceptance device: **NOT RUN — physical Quest 3 required.**
- **Implementation (2026-10-07):** the production cast app, gateway, `/quest/*` API and website panel are built and pass the automated PC-side tests. This was done at the user's request ahead of the Quest 3 run. See [QUEST_CAST.md](QUEST_CAST.md).
- **Quest 3 hardware acceptance (G2) is still required** before the scrcpy fallback is removed. The scrcpy viewer remains as the rollback (`NAVIKA_CAST_PIPELINE=scrcpy`).

**Scope:** The Quest → PC → website casting path. The Unity MR app, AI chat, FastAPI and the other website features are out of scope and unchanged.

This supersedes [QUEST_CASTING_ARCHITECTURE_AUDIT.md](../QUEST_CASTING_ARCHITECTURE_AUDIT.md) on one point: that document's §11 assumed a MediaProjection app would only see the same two-eye display 0 as scrcpy. Evidence below shows otherwise. That evidence must still be confirmed on Quest 3.

---

## 1. Current architecture (scrcpy)

```
Quest display 0 (two eyes side by side, lens-shaped, black margins)
  → scrcpy-server 3.3.3 (app_process, shell uid) → MediaCodec H.264, max 1280 px, 30 fps, 6 Mbps, ~10 s GOP
  → ADB forward over USB
  → Node "Quest Gateway" 127.0.0.1:8765 (screen_copy_web/gateway/quest-gateway.mjs, @yume-chan libs)
  → hand-rolled WebSocket /v1/cast: [u8 type][u64 pts][Annex-B]
  → browser WebCodecs → WebGL canvas
  → CropManager: pick left/right half, centred 0.8×0.8 trim, CSS oversize + overflow:hidden
```

| Area | Files | Behaviour |
|---|---|---|
| Quest detection / ADB | `quest-gateway.mjs:83-114, 295-311`; `backend/quest_gateway.py` `_adb_executable()` | `adb devices -l` on every status poll; exactly one device required. adb search order: bundled `Tools/quest-gateway/bin/adb.exe` (**missing**), `NAVIKA_ADB_PATH`, MQDH, `%LOCALAPPDATA%` SDK, and now Unity's SDK |
| **Non-cast ADB (kept)** | `quest-gateway.mjs:321` | `adb reverse tcp:8030 tcp:8030`. The Unity app reaches FastAPI through this tunnel (`ServerCommunicator.cs`, `http://127.0.0.1:8030`) |
| scrcpy launch | `quest-gateway.mjs:350-356` | `max_size=1280 max_fps=30 video_bit_rate=6000000 tunnel_forward=true control=false audio=false`. Everything else uses library defaults (display 0, H.264, no crop) |
| Cropping | `screen_copy_web/app/crop-manager.js:117-178`, `main.js:24` | Eye = half the frame, centred trim, CSS crop, blurred backdrop |
| Recording | `web/script.js:3538-3697` → `POST /screen-recordings/upload` (`rag_server.py:2716`) → `documents.add_quest_recording` (`.webm` only) | Draws the **full two-eye canvas** into a 1280×720 MediaRecorder WebM |
| Screenshot | – | None existed |
| FastAPI | `rag_server.py:2463-2506` | `/quest-gateway/{status,connect,disconnect,stream/start,stream/stop}` proxy to Node. `/screen-cast` static mount |
| Website | `web/index.html:2387-2396` iframe → `screen_copy_web/index.html` + `app/*.js` | postMessage contracts; `window.QuestScreenCast` used by Visual Guide |
| Dead code | `scrcpy-4-1-options.js`, `watchdog.js`, `scrcpy-server.jar` (4.1), `usb_bridge.py` | Not imported, or legacy |
| Unity app | `Unity Projects/navika_visual_guidence` (6000.3.14f1, Meta XR SDK 205, OpenXR 1.17.1, IL2CPP/ARM64, Vulkan) | No casting code, no Android plugins. Package `com.EdgeforceSolutionPvtLtd.Navika`, activity `com.unity3d.player.UnityPlayerGameActivity` (singleTask) |

**Who owns the stream today:** Quest → scrcpy → ADB → Node gateway → WebSocket → browser. FastAPI only supervises and proxies.

## 2. Root cause of the unacceptable picture

1. On Quest, **display 0 is the post-compositor panel image**: both eyes side by side (3664×1920 on the Quest 3S), pre-distorted for the lenses, with black margins. No single-eye or undistorted display exists for a mirroring tool to pick (`cmd display get-displays`).
2. scrcpy, `screencap` and every other display mirror can only copy that image.
3. We then downscale it to about 1280×672 and CSS-crop one eye, which leaves about 512×537 real pixels, upscaled to fill the page.
4. Recording ignores even that crop.

Configuration can't fix this. Better cropping still yields a lens-shaped single eye, never a proper single-view widescreen picture. **The capture source has to change.**

## 3. Replacement: MediaProjection

Meta documents the Android **MediaProjection API on Meta Quest** for casting, live streaming and screen sharing. The app supplies a Surface and **Horizon OS's compositor fills it**. Rules and limits from that documentation:
- The user must consent to every capture.
- Only one MediaProjection can run at a time. A new one ends the old.
- The app must register a callback and clean up when the session ends.
- `VirtualDisplay` behaves differently from stock Android: it does not populate the Surface itself, so resize and scaling behaviour must be measured.
- Audio goes through `AudioPlaybackCapture` with the same token. This is out of scope for Phase 1.

This is **not** the Passthrough Camera API, which gives raw camera images for computer-vision work. MediaProjection returns the composited view: passthrough + Unity MR content + UI.

Target architecture: NAVIKA Cast APK (`com.navika.cast`, headless) → MediaProjection → one VirtualDisplay → MediaCodec H.264 (hardware) → NCP/1 on 127.0.0.1:47800 → `adb forward` over USB-C → the existing Node gateway (stream hub, recorder) → WebSocket → WebCodecs on the same PC. The full plan, protocol and API are in `docs/QUEST_CAST.md`, which is added with the production commits.

### What is reused, replaced and removed

| | Items |
|---|---|
| Reused | Node gateway process and its FastAPI supervisor; the 8765 port and WebSocket endpoint; the `adb reverse 8030` rule; WebCodecs and the WebGL renderer; the recording name/tags dialog; saved recordings go to the shared Pictures & Videos library |
| Replaced | Capture source (scrcpy → MediaProjection APK); browser crop (removed, because the source is single-view); recording (browser canvas WebM → MP4 muxed on the PC from the source H.264, no re-encode); delta-drop logic (→ drop-until-keyframe) |
| Removed after Quest 3 acceptance only | scrcpy jars, `@yume-chan/*`, crop manager, old decoder and recording path, `/quest-gateway/*`, `/screen-recordings/upload` |

## 4. Hardware assumptions

| Status | Facts |
|---|---|
| **Verified** | Display 0 is a two-eye side-by-side panel (Quest 3S, `cmd display`). MediaProjection is Meta's documented casting API: its compositor fills the Surface, consent is required and only one projection can run. Quest 3S has hardware `c2.qti.avc.encoder` and `c2.qti.hevc.encoder`. Unity talks to FastAPI over `adb reverse :8030`. The probe APK builds offline from Unity's toolchain |
| **Measured on Quest 3S (2026-10-07, §6)** | MediaProjection gives a single-view, undistorted picture at the requested surface size: 1920×1080 decoded at 30.0 fps, no bars, with passthrough and the NAVIKA UI. The compositor fits the view to the surface's aspect. `c2.qti.avc.encoder` hardware, High profile, ~12 Mbps; keyframe on request in 41–52 ms. `resize` works. A full 30 s capture ran without interruption. Consent (Meta's `MediaProjectionPermissionActivity`) is shown every session. Relaunching the singleTask Unity activity returns the wearer to NAVIKA, and capture continues in the background. Using "Stop screenshare" or "Quit" in the system menu ends the projection through `onStop`. The platform's captured-content size reads 3664×1920 (the panel), not the cast picture |
| **Reported, not production proof** | An earlier, uncommitted Quest 3S probe (2026-10-01, source lost) reported a single-view 1920×1080, 30 fps, undistorted picture that kept capturing while the app was in the background, with consent needed every session |
| **Target** | 1920×1080 @ 30 fps, H.264 hardware encode, about 12 Mbps, 1 s GOP, latency under 300 ms |
| **Unknown until measured (G1/G2)** | **Everything on Quest 3**; radar/highlight visibility in the cast; behaviour when the headset is taken off and when USB is unplugged; whether a running projection survives a USB reconnect; latency; cost to the Unity frame rate; whether 36 fps gives smoother cadence than 30 |

## 5. Meta limitations

- **Cinematic 16:9 is not available.** MQDH's Cinematic mode widens the *rendered* field of view through Meta's privileged on-headset casting service. MediaProjection has no FOV or aspect controls. NAVIKA will **not** use debug properties, internal FOV settings, MQDH internals, or a crop to imitate it. The UI shows "Cinematic 16:9 (unavailable)".
- **Widescreen 16:9** is what MediaProjection actually outputs. Its real size and aspect are measured, not assumed.
- **Consent:** the wearer approves screen sharing ("Entire view") for each session. A cast cannot start unless someone is wearing the headset.
- **One projection at a time:** if another app starts projecting, ours ends, and the UI reports it.
- **Horizon OS updates may change any of this.** Re-run the probe after updates.

**Scope and parity:** NAVIKA Cast aims for the same client-facing result as MQDH Cast 2.0: a single view, widescreen, passthrough and MR content, desktop viewing, recording and screenshots. It does not embed, copy or reverse-engineer MQDH, and Meta's Cinematic FOV is not offered.

## 6. Gate G1: MediaProjection proof

**Tool:** `com.navika.cast.probe` (Gradle flavor `probe`). It reuses the production `ProjectionSession` and `H264Encoder` classes, and is driven by `scripts/quest_cast_probe.py`.

**Procedure** (Quest 3 first, then Quest 3S):
1. Build the probe:
   `powershell -ExecutionPolicy Bypass -File navika-cast-android\build.ps1 -Flavor probe`
2. Connect the Quest by USB-C (awake, USB debugging allowed) and open NAVIKA with passthrough on. For Quest 3, also put the 3D radar with a highlighted part (e.g. ECBU) and its UI in view.
3. **Full-length run:** `.venv\Scripts\python scripts\quest_cast_probe.py --label quest3 --duration 30`. The script checks the headset model and waits for NAVIKA to be in front. Approve **Entire view**, stay on the scene and move your head slowly. **Do not open the system menu, and never use "Stop screenshare" or the dock's "Quit"**: both end the cast (§6, sessions A and C).
4. Answer the operator questions (or use `--no-prompt` and review `navika-cast-android/probe-results/<run>/` afterwards).
5. Optional **system-UI check:** a second run where the menu is opened and closed with the Meta button only. This run also re-confirms that consent is asked every session.

**What is measured:**
- **Device:** model, Android version and Horizon build. Default-display size is kept as context only.
- **Stage A:** for 1920×1080, 1280×720, 2560×1440 and a 1440×1440 square surface, the probe records delivered fps, the content box, letterboxing or pillarboxing, the native aspect (from the square surface) and whether resize works. The platform-reported captured content size is recorded too.
- **Stage B:** 20 s of H.264 at the target size. It records the encoder name, hardware or software, profile and level, any size adjustment, achieved fps and bitrate, gaps, and whether a keyframe request was honoured.
- **PC side:** PyAV decodes the capture to give the actual width and height and to count decode errors. A person confirms single view, passthrough, Unity content, radar, highlight, UI, system UI, return to Unity, and that the consent prompt appeared.

**G1 passes on Quest 3 when** the capture is a single view, landscape, about 16:9, and fills the target surface (no letterbox or pillarbox); passthrough, Unity MR content and the UI are confirmed by a person; Unity returns to the foreground; and a stable 20 s capture (no decode errors, no gaps of 1 s or more) runs on a hardware encoder.

### Results

Every session ran on the **same Quest 3S**: `model "Quest 3S"`, `product "panther"`, serial `340YC10GB30FS0`, Android 14 (SDK 34), Horizon build `UP1A.231005.007.A1`. **No Quest 3 has been measured.**

Evidence for each session is stored locally (gitignored) under `navika-cast-android/probe-results/`: `result.json`, `probe-summary.json`, `stageA_*.png`, `frame_*.png` and `capture.h264`. Each capture was also decoded and sampled on the PC every 1.5–2 s, so the visual claims below are checked against the frames.

| # | Session (local time) | Folder | What happened |
|---|---|---|---|
| A | 15:52 | `quest3-20261007-155240-quest3` | Labelled "quest3", but the device reports Quest 3S. Core capture is good. The capture ended 1.2 s early: the last frame shows the controller ray on **"Stop screenshare"** |
| B | 16:20 | none | Meta's consent dialog appeared (logcat: `com.meta.systemui/.media.MediaProjectionPermissionActivity`) but was not answered, so the probe timed out. NAVIKA was not in front; the Library panel was |
| C | 16:27 | `quest3s-quest3s-20261007-162705-quest3s` | Consent was answered and the return to NAVIKA was measured. During stage B the wearer used the system menu: a "Quit" pop-up was open, the projection stopped at 16:27:43.35 (`Virtual display device released because media projection stopped`), and **NAVIKA itself was quit** at 16:27:50.9 |
| **D** | 16:33 | `quest3s-quest3s-20261007-163259-quest3s` | **Clean, uninterrupted full-length run** (30 s encode stage). Details below |

**Session D, the reference result:**

| Field | Quest 3 (primary) | Quest 3S, session D (measured) |
|---|---|---|
| Run | **NOT RUN — physical Quest 3 required** | 2026-10-07 16:32:59, `--label quest3s --duration 30` |
| Target | 1920×1080 @ 30 | 1920×1080 @ 30, 12 Mbps, 1 s GOP |
| Actual (decoded on the PC) | – | **1920×1080 @ 30.0 fps**, aspect 1.7778, landscape. 885 frames in 29.47 s; **885 decoded, 0 decode errors**; 30 keyframes |
| Frame interval | – | p50 27.8 ms, p95 41.7 ms, max 41.7 ms. No gap longer than one compositor beat |
| Full duration | – | **Yes.** Stage B ran the full 30 s (`stage_b_started` 18.16 s → `stage_b_stopped` 48.22 s). The projection was released by the probe (`projection_released` 48.26 s), with no system stop (`projectionStoppedEarly: false`, `completed: true`, `errors: []`) |
| Encoder | – | `c2.qti.avc.encoder`, **hardware**, High profile, VBR. Size not adjusted. Achieved 12.23 Mbps. Keyframe request honoured in 41 ms |
| Stage A surfaces | – | 1920×1080, 1280×720, 2560×1440 and 1440×1440: each delivered at the requested size at 29.8–29.9 fps, with the content box filling the frame (no letterbox or pillarbox), ≥99.96 % non-black |
| Return to NAVIKA | – | **Measured.** The NAVIKA activity (`com.EdgeforceSolutionPvtLtd.Navika/com.unity3d.player.UnityPlayerGameActivity`) was in front in **all 23 samples** from 4.4 s to 50.2 s after consent |
| Consent | – | Meta's consent dialog was in front while pending (measured), answered after about 3 s, `default_display` variant |
| Visual review (all frames sampled) | – | One undistorted view throughout, following head movement and roll. Passthrough (office, people, desk, monitors) is visible throughout. The **NAVIKA UI** (the "Navika 3D ASR Radar Virtual Assistant" home panel, Subsystem Explorer and AI Assistant cards, and the Server/Passthrough/Tracking status bar) is clearly visible for most of the run. Hand-tracking and controller overlays are captured. From about 20 s the headset faced the desk, and frames show the controller and desk with part of the NAVIKA panel. No system menu and no interruption appear in any frame |

**Quest 3S result per G1 criterion (all sessions):**

| G1 criterion | Quest 3 | Quest 3S | Evidence |
|---|---|---|---|
| Consent granted | NOT RUN — physical Quest 3 required | **PASS** | Sessions A, C and D |
| Hardware encoder | NOT RUN | **PASS** | `c2.qti.avc.encoder`, hw=true (A, C, D) |
| Landscape | NOT RUN | **PASS** | 1920×1080 decoded (A, C, D) |
| 16:9 | NOT RUN | **PASS** | aspect 1.7778 |
| Fills target surface (no bars) | NOT RUN | **PASS** | content box = full frame at every requested size (A, C, D) |
| Single view (no two-eye or lens image) | NOT RUN | **PASS** | All saved images and sampled frames (A, C, D) |
| Passthrough visible | NOT RUN | **PASS** | All sessions' frames |
| NAVIKA (Unity) UI visible | NOT RUN | **PASS** | The subsystem panel (A) and home panel with status bar (C, D) are captured |
| Stream integrity | NOT RUN | **PASS** | 0 decode errors and largest gap ≤ 41.7 ms in A, C and D |
| Projection held for the full run | NOT RUN | **PASS** (D) | D completed its full 30 s. A and C were ended by system-menu interaction, not by a capture fault (see below) |
| Returned to NAVIKA after consent | NOT RUN | **PASS (measured)** | dumpsys samples in C and D. In C, logcat shows the probe starting `UnityPlayerGameActivity` at 16:27:20.855, right after consent |
| Consent asked every session | NOT RUN | **PASS (measured)** | Meta's consent dialog was launched in A, B, C and D. Consent is not remembered between sessions |
| System UI appears in the capture | NOT RUN | **PASS** | A and C frames show the Horizon menu and dock |
| 3D radar model / highlighted part | NOT RUN | **NOT TESTED (deferred)** | By decision on 2026-10-07 this check was skipped for the 3S. No session had the radar scene in view. It remains a required item for Quest 3 and for hardware acceptance (G2) |
| **Verdict** | **NOT RUN — physical Quest 3 required. G1 not met** | **Compatibility PASS** for MediaProjection capture of NAVIKA + passthrough + UI. Radar/highlight not tested | |

**Findings that affect production (none of them is a capture defect):**
1. **System-menu actions end the cast.**
   - **"Stop screenshare"** in the Horizon menu stops the projection (session A).
   - Opening the menu's running-apps dock and using **"Quit"** also did (session C). The probe app is listed there as "NAVIKA Cast Probe", and an "App name unavailable — Quit" pop-up was open when the projection stopped. In the same session NAVIKA itself was quit from the dock and killed (`destroyTimeout`).

   The production app must treat `onStop` as a normal "stopped from the headset" state and report it clearly. Operator guidance: do not use the dock while casting.
2. **Consent is needed every session.** Meta's dialog is `com.meta.systemui/.media.MediaProjectionPermissionActivity`. It was answered in about 3–14 s when the wearer was ready. Unanswered (session B), it waits indefinitely, so production needs a consent timeout.
3. **The return to NAVIKA works** by relaunching the singleTask Unity activity from the consent activity. NAVIKA stays in front while the capture keeps running in the background.
4. **The compositor fits the view to the surface aspect.** 16:9 is chosen at the source, with no cropping.
5. **The platform's captured-content size is not the cast picture.** It always reads 3664×1920, the panel size, and should not be used for sizing.
6. **Frame cadence.** At 30 fps the frames alternate 27.8/41.7 ms because the display runs at 72 Hz, which can show as slight judder. 36 fps (72/2) would space frames evenly. To be evaluated in G2; the target stays 30 fps until then.

**Decision:** G1 is **not met**, because the primary device (Quest 3) has not been measured. Quest 3S compatibility is documented and PASS for the capture pipeline. Production work (Commit 2) has **not** started, and no release signing key has been created. Next step: run the same procedure on a physical Quest 3 (`--label quest3`; the script checks the model).

**Probe changes made during the 3S sessions (only the measurement tool changed):**
- `--label quest3` / `quest3s` must match `ro.product.model`, and run folders start with the real model.
- **Return to NAVIKA** is measured from `dumpsys` foreground samples after consent. It is judged on the first ~6 s, because the operator may open the menu later.
- **Consent phase** is measured: the foreground is sampled every second while consent is pending, and Meta's consent activity is recognised by name.
- `--wait-foreground` (default 180 s) launches only once NAVIKA is in front. The return target skips Horizon, Meta and Android system packages.
- `stableCapture` is split into `streamIntegrity` and `projectionHeldFullRun`.
- `squareSurfaceContentAspect` replaces the misleading "native aspect" field.

If later results differ from the target (another aspect, letterboxing, or Unity not returning), the production encoder follows the **measured** source aspect, with no cropping. Any design change is agreed before production work begins.

## 7. Build and deployment implications

- **APK build:** the APK builds offline with Unity's bundled JDK 17, SDK (android-34, build-tools 36.0.0) and Gradle 8.13, using AGP 8.10.0 from the local Gradle cache. It uses plain Java with framework APIs only (no AndroidX, no Kotlin).
- **Signing:** the production APK (`com.navika.cast`) needs a release key kept **outside git** (`~/.navika/signing/`). The build fails without it. The probe is debug-signed and is never deployed.
- **Permissions:** `FOREGROUND_SERVICE` and `FOREGROUND_SERVICE_MEDIA_PROJECTION` are required. `INTERNET` is added in production for the loopback socket. `POST_NOTIFICATIONS` is omitted unless G1 shows it is needed.
- **Quest setup:** Developer Mode on, USB debugging authorised for the PC, and a USB-C data cable. No Wi-Fi or internet is used.
- **Localhost only:** the browser must run on the same Windows PC as the gateway (`ws://127.0.0.1:8765`).

## 8. Rollback

The scrcpy path stays fully intact until the Quest 3 acceptance gate (G2) passes. Before that, a runtime switch (`NAVIKA_CAST_PIPELINE=scrcpy`) or `git revert` restores it. After scrcpy is removed, reverting the removal commit brings it back. To remove the APKs: `adb uninstall com.navika.cast` and `adb uninstall com.navika.cast.probe`.
