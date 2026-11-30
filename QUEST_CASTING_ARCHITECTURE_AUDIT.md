# Quest Screen Casting — Architecture Audit

> **Superseded in part (2026-10-07):** see [docs/QUEST_CASTING_AUDIT.md](docs/QUEST_CASTING_AUDIT.md). The §11 conclusion that a MediaProjection APK would hit "the same display-0 limitation" is contradicted by probe evidence: MediaProjection on Quest returns the compositor's single-view cast picture, not the two-eye panel. NAVIKA is replacing scrcpy with a MediaProjection app, pending Quest 3 verification (Gate G1). The scrcpy facts below remain accurate for the current pipeline.

**Scope:** read-only audit of NAVIKA's Quest → PC browser casting path, as of 2026-10-01 (branch `main`, commit `d94b46c` + working tree).
**No source code, configuration or dependencies were changed.**

Evidence labels used throughout:

| Label | Meaning |
|---|---|
| **CONFIRMED** | Verified in this repository's code, in the bundled binaries, or by a read-only query against the attached headset |
| **OBSERVED** | Seen on this machine but not proven causal (e.g. strings inside MQDH's installed files, runtime state) |
| **COMPUTED** | Derived arithmetically from confirmed inputs using scrcpy's documented sizing rules; must be verified with a live stream |
| **HYPOTHESIS** | Plausible explanation that still needs an experiment |
| **UNKNOWN** | Cannot be determined from our repo — requires MQDH investigation/reverse engineering or device testing |

Device used for live read-only checks: **Meta Quest 3S** (`model:Quest_3S`, `product:panther`, Android 14 / SDK 34, build `UP1A.231005.007.A1`). **No Quest 3 was attached**, so every Quest 3 number in this report is a projection.

---

## 1. Executive Summary

**What we actually run** (CONFIRMED):

```
Quest display 0 (3664×1920 side-by-side, 90 Hz)
  → scrcpy-server 3.3.3 (app_process, shell uid) → MediaCodec H.264
  → ADB over USB (forward tunnel via adb server :5037)
  → Node "Quest Gateway" (127.0.0.1:8765, Tango ADB libs)
  → hand-rolled WebSocket, 9-byte header + raw Annex-B H.264
  → browser WebCodecs VideoDecoder (hardware preferred)
  → WebGL canvas at the decoded size
  → CSS-oversized canvas inside an overflow:hidden div = the "crop"
```

**The main reason our image is worse than MQDH is resolution, not codec or transport.**

1. The gateway tells scrcpy `max_size=1280`. The Quest 3S display is 3664×1920 with both eyes side by side, so scrcpy encodes about **1280×672** (COMPUTED). One eye is about **640×672**. The default 80 %×80 % trim then leaves about **512×537 source pixels**. That is **≈7.8 % of the eye's native 1832×1920 pixels**, which is then upscaled by CSS to fill the page or a TV.
2. **All cropping happens in the browser, after encoding.** We pay to encode and transmit both eyes and the black lens margins, then throw most of it away. scrcpy can crop *on the headset, before scaling* (`crop=W:H:X:Y`), and the library we use supports it. We don't use it.
3. **What MQDH's Cinematic mode actually is.** Strings in MQDH's casting app show it is not a post-crop. MQDH uses a separate on-headset system service (`com.oculus.magicislandcastingservice`, a `/system_ext/priv-app`). Its Cinematic mode changes the headset's **rendered eye FOV** via `debug.oculus.eyeFov{Up,Down,Inward,Outward}` properties ("…will close all VR apps when activated"). A crop on display 0 can approximate Cropped mode but **cannot reproduce Cinematic exactly**.
4. Smaller defects make it worse:
   * a 10 s keyframe interval (scrcpy default; we don't override it), so recovery and late-joining viewers can stall for seconds;
   * server-side dropping of H.264 *delta* frames, which corrupts the picture until the next keyframe;
   * fullscreen that keeps the header and footer bars;
   * recordings that ignore the selected eye/crop;
   * documentation that says scrcpy 4.1 is used when 3.3.3 is.

**Are we fundamentally limited by scrcpy?** Mostly **no**. Resolution, crop, FPS, codec, bitrate and keyframe interval are all **configuration** we have not set. The real ceiling is the **capture source**: on Quest, display 0 is the post-compositor panel image (both eyes, lens-related black margins), and *any* display-mirroring tool sees the same thing. Matching MQDH's Cinematic/undistorted view needs either Meta's casting service or control of the eye-FOV properties. scrcpy cannot provide that, but neither can a custom MediaProjection APK.

**Recommendation:**
* Keep the local-server + WebCodecs architecture.
* Fix the configuration first: capture-side per-eye crop, native resolution, short GOP, higher bitrate, optional 60 fps and HEVC.
* Move crop/reframe into a WebGL view-mode manager with per-device calibration profiles.
* Run a separate, time-boxed investigation of MQDH's casting service and the eye-FOV properties before committing to a "true Cinematic" mode.

---

## 2. Current Architecture

### 2.1 Components (CONFIRMED)

| Layer | Component | File / binary |
|---|---|---|
| Headset | `scrcpy-server` **3.3.3** (Java dex run via `app_process`, shell uid). Pushed to `/data/local/tmp/scrcpy-server.jar` on every stream start | [screen_copy_web/scrcpy-server-v3.3.3.jar](screen_copy_web/scrcpy-server-v3.3.3.jar) (git rev `10a0974f`) |
| Headset | Hardware encoder `c2.qti.avc.encoder` (H.264). Also present: `c2.qti.hevc.encoder`, `c2.qti.mvhevc.encoder` | Read from `/vendor/etc/media_codecs*.xml` on the 3S |
| Link | ADB over USB, adb server on `127.0.0.1:5037`; scrcpy video over an **ADB forward** tunnel (`tunnel_forward=true`) | [quest-gateway.mjs:355](screen_copy_web/gateway/quest-gateway.mjs#L355) |
| Link (non-cast) | `adb reverse tcp:8030 tcp:8030` so the Unity APK can reach FastAPI | [quest-gateway.mjs:321](screen_copy_web/gateway/quest-gateway.mjs#L321) |
| PC | **NAVIKA Quest Gateway**: Node.js (v22.23.1 on this PC), single file, `127.0.0.1:8765` | [screen_copy_web/gateway/quest-gateway.mjs](screen_copy_web/gateway/quest-gateway.mjs) |
| PC | Tango ADB / scrcpy JS libs: `@yume-chan/adb 2.6.0`, `adb-scrcpy 2.3.2`, `scrcpy 2.3.0` | [screen_copy_web/package.json](screen_copy_web/package.json) |
| PC | `adb.exe`: bundled path `Tools/quest-gateway/bin/adb.exe` is **empty** (README only). **This PC falls back to MQDH's adb** (`Android Debug Bridge 1.0.41`) | [backend/quest_gateway.py:80-99](backend/quest_gateway.py#L80-L99) |
| PC | FastAPI supervisor: spawns/monitors the Node gateway, proxies `/quest-gateway/*`, serves `/screen-cast` statically | [backend/quest_gateway.py](backend/quest_gateway.py), [backend/rag_server.py:318](backend/rag_server.py#L318), [rag_server.py:2394-2416](backend/rag_server.py#L2394-L2416) |
| Browser | NAVIKA page embeds `<iframe src="/screen-cast/">` (`allow="usb; fullscreen"`) | [web/index.html:2388-2396](web/index.html#L2388-L2396) |
| Browser | Cast page: `ConnectionManager` → `ScrcpyVideoDecoder` (WebCodecs) → `VideoRenderer` (WebGL / bitmaprenderer) → `CropManager` (CSS crop) | [screen_copy_web/app/](screen_copy_web/app/) |
| Browser | Recording: parent page reads the iframe canvas → 1280×720 2D canvas → `captureStream(24)` → `MediaRecorder` VP8/VP9 WebM 4 Mbps → upload | [web/script.js:3285-3350](web/script.js#L3285-L3350) |

### 2.2 Dead / misleading code (CONFIRMED)

| Item | Status |
|---|---|
| `screen_copy_web/scrcpy-server.jar` | **scrcpy 4.1** (git rev `fa57d7c6`, Kotlin build). **Not used by the gateway.** Only `scripts/verify_setup.py` checks it exists |
| [app/scrcpy-4-1-options.js](screen_copy_web/app/scrcpy-4-1-options.js) | 4.1 protocol adapter. **Imported nowhere** |
| [app/watchdog.js](screen_copy_web/app/watchdog.js) | `StreamWatchdog`. **Imported nowhere** |
| [screen_copy_web/README.md](screen_copy_web/README.md) | Says "pushes the included Scrcpy 4.1 `scrcpy-server.jar`" and that 3.3.3 "is not selected". **The opposite is true** ([quest-gateway.mjs:25](screen_copy_web/gateway/quest-gateway.mjs#L25)). Its `QuestScreenCast.selectView()` API also doesn't exist |
| `cast-dependencies.js` exports `AdbDaemonWebUsbDeviceManager`, `AdbWebCredentialStore` | Legacy WebUSB path; the browser no longer touches USB ([connection-manager.js:5-6](screen_copy_web/app/connection-manager.js#L5-L6)) |
| [backend/usb_bridge.py](backend/usb_bridge.py), `/usb-bridge/*` endpoints | Legacy WebUSB heartbeat; responses tagged `legacy_ignored` |
| `CAST_CONFIG.maxDecodeQueue = 2` | Unused; `ConnectionManager` hard-codes `maxQueue: 6` |
| `CropManager` `fill` fit mode | Unreachable; `main.js` forces `fit` |
| iframe `allow="usb"` | Leftover from WebUSB |

---

## 3. Detailed Data Flow

### 3.1 Sequence (CONFIRMED from code)

```
Operator        NAVIKA page /      FastAPI :8030          Node Gateway :8765        adb server :5037       Quest 3/3S
(browser)       iframe /screen-cast  (rag_server.py)       (quest-gateway.mjs)       (adb.exe)              (Horizon OS)
   |                 |                    |                        |                        |                     |
   |  page load      |-- POST /quest-gateway/connect ------------->|                        |                     |
   |                 |                    |-- POST /v1/connect --->|                        |                     |
   |                 |                    |                        |-- spawn: adb start-server, adb devices -l -->|
   |                 |                    |                        |-- spawn: adb -s S reverse tcp:8030 tcp:8030 ->|  (Unity API path)
   |                 |<-------- JSON status (state=ready) ---------|                        |                     |
   |                 |-- GET /quest-gateway/status every 2 s ----->|  (+ adb devices -l per poll)                 |
   |                 |                    |                        |                        |                     |
   | START STREAMING |-- POST /quest-gateway/stream/start -------->|                        |                     |
   |                 |                    |-- POST /v1/stream/start (8 s timeout) ------->  |                     |
   |                 |                    |                        |== Tango ADB over TCP 5037 ==================>|
   |                 |                    |                        |   sync push scrcpy-server-v3.3.3.jar -> /data/local/tmp/scrcpy-server.jar
   |                 |                    |                        |   shell: CLASSPATH=... app_process / com.genymobile.scrcpy.Server 3.3.3
   |                 |                    |                        |          scid=… max_size=1280 max_fps=30 tunnel_forward=true
   |                 |                    |                        |          control=false video_bit_rate=6000000 audio=false
   |                 |                    |                        |   connect localabstract:scrcpy_<scid> (forward tunnel)
   |                 |                    |                        |<== device meta (64 B name) + codec + size, then
   |                 |                    |                        |    12-byte frame headers + Annex-B H.264 ==========|
   |                 |<-------- JSON status (cast_state=streaming) |                        |                     |
   |                 |== WebSocket ws://<host>:8765/v1/cast (direct, bypasses FastAPI; Origin must be 127.0.0.1:8030/localhost:8030)
   |                 |<== binary: cached SPS/PPS packet (type 2) ==|                        |                     |
   |                 |<== binary: [type:u8][pts:u64 BE][H.264 access unit] per packet (type 1 key / 0 delta)
   |                 |  WebCodecs VideoDecoder.decode()            |                        |                     |
   |                 |  → VideoFrame → rAF → WebGL texImage2D → canvas (CSS-cropped)       |                     |
   |   sees video    |                    |                        |                        |                     |
```

### 3.2 Stage-by-stage implementation

| Stage | Actual implementation | Evidence |
|---|---|---|
| Quest capture | scrcpy-server 3.3.3 `videoSource=display`, `displayId=0` (library defaults). scrcpy mirrors the display into a `Surface` feeding `MediaCodec`. **No crop, no angle, no capture orientation, no encoder override, no codec options** | Effective args printed from the library: `max_size=1280 max_fps=30 tunnel_forward=true control=false video_bit_rate=6000000 audio=false` |
| Quest encode | H.264 (`videoCodec: "h264"` default), 6 Mbps, ≤30 fps; encoder chosen by scrcpy (expected `c2.qti.avc.encoder`) | Defaults dump; codec XML |
| Transport 1 | ADB USB → adb server TCP 5037 → Tango ADB `AdbServerClient` in Node | [quest-gateway.mjs:116-152, 345-356](screen_copy_web/gateway/quest-gateway.mjs#L116-L152) |
| Server processing | **None.** Packets are re-framed (9-byte header) and fanned out. No decode, transcode, scaling or crop. Latest SPS/PPS cached; **no keyframe cache** | `broadcastPacket()` [L166-206](screen_copy_web/gateway/quest-gateway.mjs#L166-L206) |
| Transport 2 | Hand-rolled RFC 6455 server (no library). Server→client binary frames only; **client→server frames never parsed** (no ping/pong/close handling) | [L154-164, L397-408](screen_copy_web/gateway/quest-gateway.mjs#L397-L408) |
| Browser decode | `VideoDecoder`, codec string `avc1.PPCCLL` from SPS, `optimizeForLatency: true`, `hardwareAcceleration: "prefer-hardware"`, SPS/PPS prepended to every keyframe after (re)configure | [video-decoder.js:68-99](screen_copy_web/app/video-decoder.js#L68-L99) |
| Frame conversion | `VideoFrame` (typically NV12 from the HW decoder) → `gl.texImage2D(RGBA)` per frame (GPU upload/convert) or `createImageBitmap` fallback | [video-renderer.js:152-158, 176-181](screen_copy_web/app/video-renderer.js#L152-L158) |
| Presentation | One pending frame, newest wins, drawn on `requestAnimationFrame` | [video-renderer.js:29-81](screen_copy_web/app/video-renderer.js#L29-L81) |
| Crop/scale | Canvas backing store = decoded size. CSS sets the canvas to `frameW×scale` and offsets it negatively inside an `overflow:hidden` div sized `cropW×scale` | [crop-manager.js:166-178](screen_copy_web/app/crop-manager.js#L166-L178) |
| Backdrop | Second 2D canvas: same crop drawn with `blur(28px) saturate brightness` at ≤10 Hz to fill pillar/letterbox areas | [crop-manager.js:117-146](screen_copy_web/app/crop-manager.js#L117-L146) |

### 3.3 Ports and processes

| Port / socket | Owner | Bind | Purpose |
|---|---|---|---|
| TCP 8030 | uvicorn / FastAPI (`rag_server.py`) | `127.0.0.1` | NAVIKA UI, `/screen-cast` static, `/quest-gateway/*` proxy |
| TCP 8765 | Node gateway | `127.0.0.1` | `/health`, `/v1/status`, `/v1/connect`, `/v1/stream/start`, `/v1/stream/stop`, `/v1/disconnect`, `/v1/shutdown`, WS `/v1/cast` |
| TCP 5037 | `adb.exe` server (shared with MQDH on this PC) | loopback | ADB host protocol |
| Quest `localabstract:scrcpy_<scid>` | scrcpy-server | device | Video socket (forward tunnel) |
| Quest TCP 8030 → PC 8030 | `adb reverse` | device loopback | Unity APK → FastAPI (not casting) |

Processes: `python rag_server.py` → `node quest-gateway.mjs` (child, `CREATE_NO_WINDOW`, log `media/logs/quest_gateway.log`) → transient `adb.exe` / `powershell.exe` (process scan) children. On the headset: `app_process` running `com.genymobile.scrcpy.Server` as shell uid.

### 3.4 Media parameters

| Parameter | Value | Label |
|---|---|---|
| Source display | display 0 "Built-in Screen", **3664×1920**, modes 72/80/90/96/120 Hz, active 90 Hz, `FLAG_SECURE`, `installOrientation ROTATION_270`, rotation 0 | CONFIRMED (3S, `cmd display get-displays`) |
| Per-eye panel | 1832×1920 (half of display 0) | COMPUTED |
| Encoded resolution | **1280×672** (`max_size` 1280; minor side 1920·1280/3664 = 670 → rounded to a multiple of 8) | COMPUTED. Verify by logging SPS `croppedWidth/Height` |
| Quest 3 projection | Public panel spec 2064×2208/eye → display ≈ 4128×2208 → encoded ≈ 1280×688 | HYPOTHESIS (no Quest 3 tested) |
| FPS | `max_fps=30` (panel 90 Hz). scrcpy is variable frame rate (only sends changed frames) | CONFIRMED (config) |
| Bitrate | 6 Mbps CBR-ish target | CONFIRMED |
| Codec | H.264 only; the browser decoder **throws for any other codec** ([video-decoder.js:10](screen_copy_web/app/video-decoder.js#L10)) | CONFIRMED |
| Profile/level | From SPS at runtime (encoder default) | UNKNOWN until logged |
| GOP / IDR interval | Not set → scrcpy server default `i-frame-interval` (10 s upstream default) | CONFIRMED not set; 10 s is the upstream scrcpy default, not vendored here |
| Pixel format | Encoder input from Surface; decoder output usually NV12; uploaded as RGBA texture | HYPOTHESIS for NV12 (browser-dependent) |
| Audio | **Disabled** (`audio=false`). scrcpy 3.3.3 supports `audio_source=output`, Opus 128 kbps | CONFIRMED |
| Control | **Disabled** (`control=false`), so no `RESET_VIDEO` keyframe request is possible | CONFIRMED |
| Gateway "FPS" metric | Packets/s (including config packets), counted only while ≥1 viewer; not reset to 0 when idle | CONFIRMED |

---

## 4. Quest Capture Layer

**Mechanism (CONFIRMED):** scrcpy. No NAVIKA APK, service or native library is involved in capture. The Unity APK is unrelated; it only uses the `adb reverse :8030` API path.

* **Invocation:** `AdbScrcpyClient.pushServer()` then `AdbScrcpyClient.start(adb, "/data/local/tmp/scrcpy-server.jar", new AdbScrcpyOptions3_3_3({...}))` ([quest-gateway.mjs:350-356](screen_copy_web/gateway/quest-gateway.mjs#L350-L356)). The library spawns `CLASSPATH=<path> app_process / com.genymobile.scrcpy.Server 3.3.3 <args>` via ADB shell (`adb-scrcpy/esm/client.js:67-82`).
* **scrcpy server version:** 3.3.3 (jar). The client options class is also 3.3.3, so versions match.
* **Arguments (complete, as serialized):** `max_size=1280 max_fps=30 tunnel_forward=true control=false video_bit_rate=6000000 audio=false`. The rest are library defaults: `display_id=0`, `video_source=display`, `video_codec=h264`, `angle=0`, no `crop`, no `capture_orientation`, no `video_codec_options`, no `video_encoder`, `downsize_on_error=true`, `send_frame_meta=true`, `power_on=true`, `cleanup=true`.
* **Transport mode:** forward tunnel (`localabstract`) over the existing USB ADB transport.
* **Output into our system:** `scrcpy.videoStream` → `ReadableStream<ScrcpyMediaStreamPacket>` → `broadcastPacket()` (async loop, [L363-371](screen_copy_web/gateway/quest-gateway.mjs#L363-L371)).

**What display 0 is on Quest (CONFIRMED + OBSERVED):**
* It is the only real display (`type INTERNAL`). The other displays are tiny `VIRTUAL` "MirrorRoot" / panel-layer displays owned by `android`/`vrshell` (2×2, 1020×125, 460×185, …), all `mDisplayIdToMirror=0`. **No single-eye or undistorted display exists** for scrcpy to select.
* The team's on-device note in [crop-manager.js:26-35](screen_copy_web/app/crop-manager.js#L26-L35) says each eye is a "lens-warped per-eye render" with wide black side margins. That is consistent with display 0 being the **post-compositor panel image** (lens pre-distortion and black corners included). HYPOTHESIS until a raw `screencap` is analysed (see §18).
* `FLAG_SECURE`: scrcpy runs as shell and can mirror it, but **protected/secure layers may render black**. HYPOTHESIS, untested.

**Alternatives present on the headset (OBSERVED):**
* `com.oculus.magicislandcastingservice` (v2.0.0.0.7440, `/system_ext/priv-app/MagicIslandCastingService`). Its `CastingService` is **running** right now (pid 10321).
* Also present: `com.oculus.xrstreamingclient`, `com.oculus.metacam`, `com.meta.HyperscapeHmdCapture`.

---

## 5. Local Server Layer

| Aspect | Finding (CONFIRMED unless stated) |
|---|---|
| Language/framework | Node.js ESM, `node:http` only; no Express and no `ws` library |
| Startup | FastAPI `@app.on_event("startup")` → `quest_gateway.ensure_started()`: kill stale `node … quest-gateway` processes (needs `psutil`), spawn `node quest-gateway.mjs` with env `NAVIKA_QUEST_ADB`, `NAVIKA_QUEST_API_PORT=8030`, poll `/health` for 1.5 s. Build-id handshake (`2026-08-25-manual-stream-viewer-v1`) rejects orphaned old gateways |
| Supervision | `get_status()` restarts a dead child on the next status poll |
| HTTP endpoints | See §3.3. FastAPI proxies with **8 s** (`connect`, `stream/start`) / 5 s / 1.5 s timeouts. If jar push + scrcpy start takes over 8 s, FastAPI returns a fallback status and the UI relies on polling |
| WebSocket | `/v1/cast`, Origin allow-list `http://127.0.0.1:8030`, `http://localhost:8030`. The browser connects **directly to :8765**, bypassing FastAPI |
| WebRTC / UDP | None |
| Subprocesses / binaries | `adb.exe` (start-server, devices -l, reverse), `powershell.exe` (`Get-CimInstance Win32_Process` conflict scan). `node.exe` from `NAVIKA_NODE_PATH`, Program Files or PATH |
| Decoding/transcoding | None |
| Buffering | Per-client: Node socket write buffer. If `writableLength > 1.5 MB`, **delta frames are skipped; keyframes are always sent** |
| Frame queues | None server-side; one async read loop |
| Latency handling | Drop-deltas-on-backlog only. No pacing, no timestamps to the client beyond PTS |
| Reconnection | Gateway: `scheduleReconnect()` every 2 s while `desired_connection`/`desired_stream`; cable unplug detected by `adb devices` during status polls. Browser: on WS close it only shows "Reconnecting…". **It does not reopen the WebSocket itself**; it re-attaches only when a status poll triggers `startStreaming()` via the button |
| Multiple clients | Yes, broadcast to a `Set` of sockets. Late joiners get cached SPS/PPS and must **wait for the next natural IDR (up to ~10 s)** |
| Auth | None on the gateway or on FastAPI `/quest-gateway/*` and `/screen-cast` (no middleware). Protection is loopback binding plus the WS Origin check |
| Device policy | Exactly **one** ADB device required, otherwise error/retry ([L299-311](screen_copy_web/gateway/quest-gateway.mjs#L299-L311)) |
| Conflict detection | Regex `^(scrcpy|SideQuest|OculusDebugTool|adb|MQDH|MetaQuestDeveloperHub|OculusClient)\.exe$`. **Does not match the real MQDH process name `Meta Quest Developer Hub.exe`** (observed running now), so MQDH is never flagged |

---

## 6. Browser Layer

| Aspect | Finding (CONFIRMED) |
|---|---|
| Mechanism | **WebSocket + WebCodecs + WebGL canvas.** No `<video>`, MSE, WebRTC, HLS, image frames or WebGPU |
| Packet parse | `[u8 type][u64 BE pts][payload]`. Text frames are expected for status, but the server sends its initial status JSON as a **binary** frame (opcode `0x82`), which the parser silently discards (`'{'` = 123 > 2). Harmless but dead |
| Decoder | Configure-on-keyframe; on `decodeQueueSize >= 6`, drop until the next keyframe; on decoder error, recreate and wait for a keyframe |
| Renderer | WebGL2 → WebGL1 → `bitmaprenderer` fallback; `failIfMajorPerformanceCaveat: true` (software GL refused); LINEAR filtering; canvas `width/height` = decoded frame size; **no devicePixelRatio handling** (the backing store is never larger than the video, which is fine, but all display scaling is CSS bilinear) |
| Frame sync | rAF, newest-frame-wins; no PTS-based pacing or jitter buffer |
| Crop | `CropManager`: eye = left/right half of the frame (`both` = whole frame). Trim = **centered** `zoomX × zoomY` (0.35–1.0, default 0.8 × 0.8) per eye, persisted in `localStorage`. "Both eyes" ignores the trim |
| Fit | `fit` (contain) forced; the blurred backdrop fills the pillars/letterbox |
| Canvas CSS sizing | `canvas.style.width = frameW × scale`, offset `-crop.x × scale`. In fullscreen on a 1920-wide display, a 512-px-wide crop is shown roughly 1.8–3.7× upscaled |
| Page sizing | `.stage-card { aspect-ratio: 16/9 }` **includes** its header and footer bars, so the actual video stage is *not* 16:9. A 16:9 crop never fills it exactly |
| Fullscreen | `stageCard.requestFullscreen()` (pseudo-fullscreen fallback). **Header ("QUEST DISPLAY", state, button) and footer (FPS/DROPPED) stay visible in fullscreen**; no CSS hides them |
| Resize | `ResizeObserver` on container and parent → `#fit()`; `fullscreenchange` → `apply()` |
| Rotation | None anywhere in the pipeline |
| Metrics | FPS/DROPPED shown are **gateway** numbers. Browser-side drops (`decoder.stats`, `renderer.stats`) are never surfaced |
| Recording | Parent page draws `#video-container .crop-frame canvas` (the **full decoded frame**, both eyes in SBS) into 1280×720 contain-fit, at 24 fps, 4 Mbps WebM. `CropManager.getRecordingSource()` exists but is **never called**, so **recordings ignore the eye/crop selection** |

### Things in the browser that cause the reported symptoms

| Symptom | Cause in our code | Label |
|---|---|---|
| Blurry / low resolution | 640-px-wide eye (512 px after trim) CSS-upscaled ([crop-manager.js:170-176](screen_copy_web/app/crop-manager.js#L170-L176)) after server downscale | CONFIRMED mechanism; magnitude COMPUTED |
| Black borders | Lens margins are inside the encoded image; trimming is manual and symmetric. `fit` mode letterboxes; the stage isn't 16:9 | CONFIRMED |
| Quest UI cut off | Centered symmetric trim. Quest eye FOV is asymmetric (MQDH exposes separate `eyeFovInward`/`eyeFovOutward`), so a centered crop cuts more of one side | HYPOTHESIS |
| Image "locked to one area" | Fixed per-eye half and fixed centered trim; no pan offset control; persisted per browser | CONFIRMED |
| Wrong aspect ratio | "Both eyes" shows the 1.905:1 SBS frame; single eye with 0.8 × 0.8 trim is ~0.95:1 (portrait-ish) in a 16:9 stage | COMPUTED |
| Freezes of several seconds | Decoder backpressure or a server drop forces waiting for the next IDR (~10 s GOP) | CONFIRMED mechanism; GOP from upstream default |
| Smearing / corruption | Server skips *delta* frames under backlog and keeps sending later deltas that reference them ([L196](screen_copy_web/gateway/quest-gateway.mjs#L196)) | CONFIRMED mechanism |
| Extra GPU/CPU load | Full-stage canvas blur filter at 10 Hz plus a per-frame RGBA texture upload | CONFIRMED; impact HYPOTHESIS |

---

## 7. Cropping Analysis

Answer to "where does cropping happen": **D — at multiple levels, but only C does intentional crop.**

| Level | What happens | Evidence |
|---|---|---|
| **A. Quest capture** | **No crop.** The full 3664×1920 display 0 is captured. **Downscale only** (`max_size=1280`). Intentional cropping here would be possible (`crop=` option is supported by the 3.3.3 options class: `scrcpy/esm/1_15/impl/init.d.ts: crop?: Crop`) but is not used | CONFIRMED |
| *Implicit A* | Lens black margins and stereo SBS layout are baked into display 0 by the Horizon compositor before capture. This is "cropping" we can't undo, and FOV MQDH can change (eyeFov) | OBSERVED / HYPOTHESIS |
| **B. Server** | **None.** Bytes are passed through | CONFIRMED |
| **C. Browser** | `#eyeCrop()` picks half the frame; `#crop()` applies a centered `zoomX × zoomY` trim; `#fit()` realises it by oversizing the canvas inside an `overflow:hidden` frame | [crop-manager.js:148-178](screen_copy_web/app/crop-manager.js#L148-L178) |
| **C'. Browser recording** | Records the **uncropped** canvas letterboxed into 1280×720 | [web/script.js:3285-3326](web/script.js#L3285-L3326) |

All crop/viewport/resolution-related settings:

| Setting | Where | Value |
|---|---|---|
| `maxSize` | gateway L355 | 1280 |
| `maxFps` | gateway L355 | 30 |
| `videoBitRate` | gateway L355 | 6 000 000 |
| `displayId`, `videoSource`, `angle`, `crop`, `captureOrientation`, `videoCodecOptions`, `videoEncoder` | library defaults | 0, display, 0, none, none, none, auto |
| `ZOOM_X_DEFAULT`, `ZOOM_Y_DEFAULT` | crop-manager.js L19 | 0.8, 0.8 |
| `ZOOM_MIN`, `ZOOM_MAX` | crop-manager.js L13 | 0.35, 1 |
| view (`left`/`right`/`both`) | crop-manager.js, localStorage `navika-quest-operator-view-v4` | default `right` |
| zoom storage keys | `navika-quest-zoom-x-v1`, `navika-quest-zoom-y-v2` | per browser |
| fit mode | `navika-quest-fit-mode-v2` | forced `fit` |
| `minimumFrameDimension` | config.js | 240 |
| `.stage-card aspect-ratio` | index.html L12 | 16/9 (including header/footer) |
| Recording canvas | web/script.js | 1280×720, 24 fps, 4 Mbps |

**Pixel budget, Quest 3S, current defaults (COMPUTED):**

| Step | Size | % of native eye (1832×1920 = 3.52 MP) |
|---|---|---|
| Native eye on panel | 1832×1920 | 100 % |
| After `max_size=1280` (encoded eye) | 640×672 | 12.2 % |
| After 0.8 × 0.8 browser trim | 512×537 | **7.8 %** |
| Same trimmed region if cropped **on the headset** at native scale | 1465×1536 | 64 % (×8.2 more pixels than today) |

---

## 8. Resolution / FPS / Codec Analysis

* **Resolution** is the dominant quality limiter (see §7). The gateway's own status string even says "720p/30 target" ([L361](screen_copy_web/gateway/quest-gateway.mjs#L361)), but the real per-eye output is well below 720p.
* **FPS:** capped at 30 against a 90 Hz panel. scrcpy also only emits frames when content changes. A 60 fps cap is a config change; whether the Qualcomm encoder sustains 60 fps at near-native crop sizes is UNKNOWN (thermal too).
* **Codec:** H.264 only. The headset has `c2.qti.hevc.encoder` (CONFIRMED). Chrome/Edge on Windows decode HEVC via WebCodecs only with hardware support (HYPOTHESIS per PC). H.264 encoder width limits on Qualcomm are often 4096. A full Quest 3 SBS frame (~4128 wide) at native size **may exceed it**; `downsize_on_error=true` would silently retry smaller (HYPOTHESIS). Cropping one eye avoids this entirely.
* **Bitrate:** 6 Mbps is adequate for 1280×672@30 (~0.23 bits/pixel/frame) but would be **too low** for a ~1.5–2.2 MP eye crop at 30–60 fps. Expect 12–25 Mbps over USB (HYPOTHESIS, needs tuning). USB ADB throughput comfortably exceeds this (HYPOTHESIS; measure).
* **GOP:** the upstream 10 s default drives recovery stalls. scrcpy accepts `video_codec_options=i-frame-interval:int=1` (or a short float) without code changes to the server.

---

## 9. Current Problems

Format: **Problem / Location / Evidence / Root cause / Impact / Potential solution**. No fixes were applied.

### Critical: prevents MQDH-like casting

**C1. Encoded resolution is ~1/8 of the eye actually shown**
- Location: [quest-gateway.mjs:355](screen_copy_web/gateway/quest-gateway.mjs#L355)
- Evidence: `maxSize: 1280` and no `crop`. Display 0 is 3664×1920 SBS, giving a ~512×537 visible eye region (§7).
- Root cause: crop is done after encode, in the browser; downscale is applied to the whole SBS frame.
- Impact: blur on any screen larger than a thumbnail; unreadable Quest UI text.
- Potential solution: capture-side `crop=W:H:X:Y` of one eye (pre-scaling), `max_size=0` or ≥1920, bitrate scaled to pixels.

**C2. Capture source is the post-compositor panel image, not a cast-ready view**
- Location: scrcpy `display_id=0` (only real display)
- Evidence: `cmd display get-displays` (only INTERNAL 3664×1920 plus tiny VIRTUAL mirrors); team note on lens-warped eyes.
- Root cause: Horizon OS exposes no undistorted/single-eye display to shell-uid tools. MQDH uses a privileged system service instead.
- Impact: black lens margins, possible distortion, stereo SBS, fixed FOV. A true "Cinematic" can't be done by cropping.
- Potential solution: (a) accept display 0 with calibrated crop, plus an optional WebGL undistort shader if lens parameters can be derived; (b) investigate driving `magicislandcastingservice` / `debug.oculus.eyeFov*` (see §13 for the risks).

**C3. No view-mode model**
- Location: [crop-manager.js](screen_copy_web/app/crop-manager.js), [index.html:28-45](screen_copy_web/index.html#L28-L45)
- Evidence: only eye selection plus two centered trim sliders; `fit` forced; no aspect-ratio presets, no pan.
- Root cause: the design treats crop as a manual per-browser calibration.
- Impact: no Original/Cropped/Cinematic/Full Screen equivalents; results vary per operator/browser.
- Potential solution: a view-mode manager with per-device calibration profiles (§14).

### High: image quality, cropping, latency, compatibility

**H1. Delta-frame dropping corrupts the stream**
- Location: [quest-gateway.mjs:196](screen_copy_web/gateway/quest-gateway.mjs#L196)
- Evidence: under a 1.5 MB backlog it skips `kind === 0`, then resumes sending later deltas.
- Root cause: H.264 inter-frame dependencies are ignored.
- Impact: macroblock smearing until the next IDR (up to ~10 s).
- Potential solution: per-client "drop until next keyframe" state, plus a short GOP or keyframe request.

**H2. 10 s keyframe interval and no keyframe request path**
- Location: gateway options (no `videoCodecOptions`, `control:false`)
- Evidence: defaults dump; the decoder comment explains why `resetVideo()` is avoided.
- Root cause: scrcpy default GOP; no control channel.
- Impact: late-join, backpressure and error recovery stall for seconds.
- Potential solution: `i-frame-interval` 1–2 s; server-side cache of the last IDR (plus subsequent deltas, or force a fresh IDR).

**H3. Server sizing is hard-coded and device-agnostic**
- Location: [quest-gateway.mjs:355](screen_copy_web/gateway/quest-gateway.mjs#L355)
- Evidence: a single option literal; tested device is a 3S, the target is Quest 3.
- Root cause: no device profile.
- Impact: Quest 3 geometry (projected 4128×2208) and lens differ, so 3S-calibrated trims (0.8/0.8) won't transfer.
- Potential solution: device profiles keyed by `ro.product.model` (`Quest_3`, `Quest_3S`, …).

**H4. Fullscreen isn't full-screen video**
- Location: [index.html:17, 23](screen_copy_web/index.html#L17), [main.js:94-99](screen_copy_web/app/main.js#L94-L99)
- Evidence: `.stage-card:fullscreen` keeps the grid rows for header and footer.
- Root cause: fullscreen targets the card, not the video surface.
- Impact: bars on a TV; the effective aspect isn't the display's.
- Potential solution: fullscreen a dedicated video element/canvas container; hide chrome in fullscreen.

**H5. H.264 only, hard-failed**
- Location: [video-decoder.js:10](screen_copy_web/app/video-decoder.js#L10), [connection-manager.js:147](screen_copy_web/app/connection-manager.js#L147)
- Evidence: throws for other codecs.
- Root cause: deliberate simplification.
- Impact: can't use HEVC (better quality per bit) where supported.
- Potential solution: codec negotiation (`VideoDecoder.isConfigSupported`), with H.264 fallback.

**H6. Display stage aspect mismatch**
- Location: [index.html:12](screen_copy_web/index.html#L12)
- Evidence: `aspect-ratio:16/9` on the card including the header and footer.
- Root cause: layout.
- Impact: 16:9 content always letterboxes slightly.
- Potential solution: size the video stage itself to the target aspect.

**H7. Browser cannot be used from another PC or TV on the LAN**
- Location: gateway binds `127.0.0.1`; WS Origin allow-list; FastAPI `host="127.0.0.1"` ([rag_server.py:2866](backend/rag_server.py#L2866))
- Evidence: code.
- Root cause: deliberate loopback design.
- Impact: casting only works on the PC wired to the Quest.
- Potential solution: optional LAN mode with HTTPS (WebCodecs needs a secure context off-localhost), auth, and a configurable bind address.

### Medium: usability / robustness

**M1. Recording ignores eye/crop**
- Location: [web/script.js:3245-3249, 3285](web/script.js#L3245-L3249)
- Evidence: selects the raw canvas; `getRecordingSource()` is unused.
- Root cause: integration gap.
- Impact: saved videos show both eyes / margins.
- Potential solution: record via the view-mode output (the same crop rect).

**M2. Docs/code drift on the scrcpy version**
- Location: [screen_copy_web/README.md](screen_copy_web/README.md), [quest-gateway.mjs:25](screen_copy_web/gateway/quest-gateway.mjs#L25)
- Evidence: §2.2.
- Root cause: rollback without updating the docs.
- Impact: wrong troubleshooting assumptions.
- Potential solution: update the README; decide 3.3.3 vs 4.1 explicitly.

**M3. Dead code** (4.1 adapter, watchdog, WebUSB exports, `usb_bridge.py`)
- Location: §2.2
- Evidence: grep (no imports).
- Root cause: migrations.
- Impact: confusion, bundle size.
- Potential solution: remove or wire up deliberately.

**M4. MQDH conflict detection is ineffective**
- Location: [quest-gateway.mjs:73](screen_copy_web/gateway/quest-gateway.mjs#L73)
- Evidence: regex vs observed process `Meta Quest Developer Hub.exe`.
- Root cause: name mismatch.
- Impact: MQDH and NAVIKA share adb silently. Usually fine, but adb **version mismatches restart the adb server**, dropping both sessions (HYPOTHESIS).
- Potential solution: fix the detection and pin one adb (ship the bundle).

**M5. adb bundle missing in repo**
- Location: [Tools/quest-gateway/bin/](Tools/quest-gateway/bin/)
- Evidence: only `README.md`.
- Root cause: not shipped.
- Impact: production depends on MQDH/SDK adb ("development-fallback").
- Potential solution: ship pinned platform-tools.

**M6. Browser WS doesn't auto-reconnect**
- Location: [connection-manager.js:120-124](screen_copy_web/app/connection-manager.js#L120-L124)
- Evidence: `onclose` only sets status.
- Root cause: design.
- Impact: the operator must click again after a gateway restart.
- Potential solution: backoff reconnect while the gateway reports `streaming`.

**M7. Hand-rolled WebSocket ignores client frames**
- Location: [quest-gateway.mjs:397-408](screen_copy_web/gateway/quest-gateway.mjs#L397-L408)
- Evidence: no data handler.
- Root cause: minimal implementation.
- Impact: no ping/pong liveness and no clean close handshake; half-open sockets linger until TCP error.
- Potential solution: use `ws` (already a common dependency) or implement control frames.

**M8. FastAPI 8 s start timeout**
- Location: [backend/quest_gateway.py:224-228](backend/quest_gateway.py#L224-L228)
- Evidence: code.
- Root cause: synchronous proxy.
- Impact: the first start on a slow device may report a stale state.
- Potential solution: async start plus status events.

**M9. Metrics are misleading**
- Location: gateway `fps`/`dropped_frames`; browser stats unused
- Evidence: §3.4, §6.
- Root cause: partial instrumentation.
- Impact: can't diagnose quality issues from the UI.
- Potential solution: report encoded size, codec, bitrate, decode fps, drops and latency per client.

### Low

**L1.** Initial status JSON is sent as a binary frame and discarded by the browser (gateway L404 vs connection-manager L112).
**L2.** `CAST_CONFIG.maxDecodeQueue` and the `fill` mode are unused.
**L3.** Backdrop blur runs at 10 Hz on a full-stage canvas: cost with no information.
**L4.** iframe still has `allow="usb"`.
**L5.** Gateway `fps` isn't reset when the stream idles or no viewer is attached.

---

## 10. Root Causes (condensed)

1. **Crop-after-encode design:** pixels are spent on content that is later discarded (C1, H3).
2. **Display 0 is the only source available to shell-uid tools** on Horizon OS (C2). This is a platform limit, not a scrcpy limit.
3. **scrcpy run with near-default options** (GOP, codec, no crop, no control) (H1, H2, H5).
4. **Presentation logic is CSS-based and per-browser**, with no device model or view-mode model (C3, H4, H6, M1).
5. **Loopback-only, single-PC design** (H7). Intentional for security, but limits deployment.

---

## 11. scrcpy Dependency Analysis

Our architecture is indeed `Quest → scrcpy-server → (ADB) → Node gateway → WebSocket → browser`. scrcpy's role is limited to capture, encode and transport over ADB. All crop, scale and presentation is ours.

| Concern | Limited by scrcpy? | Solvable by configuration? | Notes |
|---|---|---|---|
| Display selection | No | n/a | `display_id` works, but Quest offers no better display. **Platform limit** |
| Cropping | No | **Yes**: `crop=W:H:X:Y` (applied before scaling) | A crop change requires restarting the scrcpy session (~1–2 s, HYPOTHESIS) |
| Resolution | No | **Yes**: `max_size=0`/higher, bitrate | Encoder limits apply (H.264 ~4096 wide, HYPOTHESIS) |
| FPS | No | **Yes**: `max_fps=60` | Encoder/thermal capacity UNKNOWN |
| Codec | No | **Yes**: `video_codec=h265`, `video_encoder=c2.qti.hevc.encoder` | Browser HEVC support varies |
| GOP / recovery | No | **Yes**: `video_codec_options=i-frame-interval…`; `control=true` enables `RESET_VIDEO` | The team observed reset side effects on Horizon UI (decoder comment) |
| Orientation / rotation | No | **Yes**: `angle`, `capture_orientation` | Not currently needed (rotation 0 observed) |
| Stereo → single eye | No | **Yes** via crop | Eye boundary = width/2 (verify on Quest 3) |
| Lens margins / distortion | **Yes** (any mirror tool) | **No** | Needs an undistort shader (lens params UNKNOWN) or Meta's service |
| Cinematic FOV (MQDH-style) | **Yes** (out of scope for scrcpy) | **No** | MQDH appears to change `debug.oculus.eyeFov*`; undocumented |
| UI capture (system panels) | Partially | n/a | Display 0 includes composited system UI; secure layers may be black (HYPOTHESIS) |
| Frame timing | Minor | Partially | VFR with repeat-frame behaviour; fine for casting |
| Audio | No | **Yes**: `audio=true`, `audio_source=output` | Android 11+ supported; Quest behaviour UNKNOWN |
| Wi-Fi | No | **Yes**: ADB over TCP/wireless debugging, same protocol | Gateway assumes one device; untested |

**Conclusion:** replacing scrcpy is **not** required for resolution, crop, FPS, codec, GOP, audio or Wi-Fi. A custom APK using `MediaProjection`/`VirtualDisplay` would hit the **same display-0 limitation**, plus it would need user consent and an install. Only a path through **Meta's privileged casting service** (or the eye-FOV properties) can go beyond display 0. That is a research question, not a reason to drop scrcpy.

Version note: scrcpy 4.1 is already vendored (unused). Moving to it would need the 4.1 adapter (exists, untested) because Tango ADB 2.3.2 stops at 3.3.3. There is **no evidence 4.1 is needed** for any capability listed above.

---

## 12. MQDH Comparison

MQDH facts below come from **read-only inspection of the installed MQDH on this PC** and the attached headset. Strings were extracted from `resources/bin/Casting/index.bundle`; they are minified and concatenated, so names are approximate.

| Area | Our System | MQDH | Likely Impact |
|---|---|---|---|
| Capture source | scrcpy-server 3.3.3, shell uid, display mirror (CONFIRMED) | On-headset system priv-app `com.oculus.magicislandcastingservice` (`CastingService` running). MQDH also ships `com.oculus.magicislandcastingservice.{release,debug}.apk` (OBSERVED). Capture API: **UNKNOWN — requires MQDH investigation/reverse engineering** | Privileged compositor access likely lets MQDH capture a clean per-eye/cast layer (HYPOTHESIS) |
| Quest display ID | 0 (INTERNAL, 3664×1920 SBS) | **UNKNOWN — requires MQDH investigation**. Strings: `ENABLE_PANEL_STREAMING_EYE`, `streaming_eye` | MQDH appears to select a single eye at the source |
| Capture resolution | ~1280×672 encoded SBS → ~640×672 per eye (COMPUTED) | Configurable: `debug.oculus.magic.maxWidth/maxHeight`, "Maximum resolution" presets (OBSERVED). Values UNKNOWN | Main visible quality gap |
| FPS | ≤30 | `debug.oculus.magic.captureFps/minFps/maxFps`, frame-rate presets (OBSERVED). Values UNKNOWN | Smoothness |
| Codec | H.264 | **UNKNOWN — requires MQDH investigation** (no codec strings in the JS bundle; native side not inspected) | — |
| Bitrate | 6 Mbps | `debug.oculus.magic.bitrate/captureBitrate`, bitrate presets ("may increase stream latency") (OBSERVED) | Quality at a higher resolution |
| Cropping | Browser CSS, centered manual trim per eye | "Cropped (16:9)" preset (OBSERVED). Mechanism UNKNOWN | — |
| Aspect ratio | Whatever the trim produces (~0.95:1 default); SBS 1.9:1 | Named 16:9 presets; `EyeFovForAspectRatio` (OBSERVED) | Presentation |
| Cinematic | Not available | "Cinematic (16:9)", `CINEMATIC_EYE_FOV`, `DEFAULT_DEVICE_EYE_FOV`, `debug.oculus.eyeFov{Up,Down,Inward,Outward}`, "Reset FOV … when using cinematic screen resolution. This setting will close all VR apps when activated" (OBSERVED) | **Render-side FOV change**, not a crop. Strongest single difference |
| Scaling | CSS bilinear upscale of a small source | Native app; D3D shaders `NV12PixelShader.cso`, `PixelShader.cso`, `VertexShader.cso` (OBSERVED) | GPU YUV→RGB at native size (HYPOTHESIS) |
| Stereo handling | Half-frame split in the browser | Single-eye streaming option at the source (OBSERVED string) | Pixels not wasted on the second eye |
| Decoder | WebCodecs (browser HW) | Native `Casting.exe` (React Native Windows + XAML); `ffmpeg.dll` present at the MQDH root (ownership UNKNOWN) | Comparable if we fix the input |
| Transport | ADB USB forward → Node → WS (loopback) | `debug.oculus.magic.port`; "Casting Wireless" string; an `adb forward tcp:58665 → tcp:42651` is active on the 3S (owner **UNKNOWN**) | Wi-Fi supported in MQDH |
| Browser rendering | WebGL canvas + CSS crop | N/A (native window); "ESC to exit fullscreen" | — |
| Fullscreen | Card fullscreen with header/footer | Fullscreen window (OBSERVED string) | Presentation |
| Latency | Not measured. Structural adds: WS hop, rAF, decoder queue ≤6 | **UNKNOWN** | Measure both |
| Audio | None | Mic-mute toggle strings (OBSERVED); playback audio **UNKNOWN** | — |

---

## 13. Unknowns / Things Requiring MQDH Investigation

All of these are **UNKNOWN — requires MQDH investigation/reverse engineering**:

1. What `CastingService` captures: compositor layer, per-eye buffer, an undistorted reprojection, or display 0.
2. Codec, profile, GOP, resolution and FPS actually used in each MQDH mode.
3. The transport and protocol between `CastingService` and `Casting.exe` (port from `debug.oculus.magic.port`? the observed `adb forward 58665→42651`?), and the wireless path.
4. Exactly which properties/intents MQDH sets when switching Original / Cropped / Cinematic, and whether the `debug.oculus.eyeFov*` changes **also change what the wearer sees**.
5. Whether `com.oculus.magicislandcastingservice` accepts connections from a non-MQDH client, its authentication, and whether using it is permitted by Meta's terms.
6. How MQDH handles secure/protected content.
7. MQDH glass-to-glass latency.
8. Quest 3 (not 3S) display 0 geometry, lens margins and eye split.

Facts already known: the `debug.oculus.magic.*` properties exist on the 3S, currently `enabled=0` with `serialNumber` populated. `debug.oculus.eyeFov*` were not set at inspection time.

---

## 14. Recommended Target Architecture

```
┌──────────────────────────── Meta Quest 3 / 3S ────────────────────────────┐
│ Capture Source (pluggable)                                                │
│   A. scrcpy-server (default): display 0, per-eye capture-side crop,       │
│      max_size 0/1920, H.264|HEVC, short GOP, 30/60 fps, optional audio    │
│   B. [research] Meta casting service / eye-FOV control (Cinematic)        │
│ Hardware encoder: c2.qti.avc.encoder / c2.qti.hevc.encoder                │
└───────────────┬───────────────────────────────────────────────────────────┘
                │ ADB (USB, or Wi-Fi ADB) – forward tunnel, encoded elementary stream
┌───────────────▼──────────────── Local Server (Node gateway) ──────────────┐
│ Device Manager: discovery, model → DeviceProfile (geometry, eye split,    │
│                 clean-region rects per eye, encoder caps)                 │
│ Session Manager: start/stop/restart capture with a CaptureSpec            │
│                  {eye, cropRect, maxSize, fps, codec, bitrate, gop}       │
│ Stream Hub: SPS/PPS + last-IDR cache, per-client "skip-to-keyframe"       │
│             backpressure, keyframe request (short GOP or RESET_VIDEO)     │
│ Egress: WebSocket (`ws` lib) now; optional WebRTC later for LAN/audio     │
│ Metrics: encoded WxH, codec, kbps, fps, drops, latency probes             │
└───────────────┬───────────────────────────────────────────────────────────┘
                │ WS binary (or WebRTC)
┌───────────────▼─────────────────────── Browser ───────────────────────────┐
│ Decoder: WebCodecs (codec negotiation H.264/HEVC)                         │
│ Renderer: WebGL2 – crop/pan/scale via UV rect, DPR-aware backing store,   │
│           optional undistort shader, letterbox/cover                      │
│ View Mode Manager: ORIGINAL | CROPPED 16:9 | CINEMATIC 16:9 | FILL         │
│   (capture-side rect = coarse eye/clean region; browser rect = fine trim) │
│ Fullscreen: video surface only, no chrome; recording taps the same output │
└───────────────────────────────────────────────────────────────────────────┘
```

### Equivalent view modes (what our system would need)

| Mode | User-visible goal | Our pipeline transform | Capture-side | Browser-side |
|---|---|---|---|---|
| **ORIGINAL** | What the headset shows, nothing removed | One eye (or SBS), full eye rect, contain-fit | `crop` = eye half (or none for SBS), native size | Contain; no trim |
| **CROPPED (16:9)** | Remove lens margins, keep the main content, 16:9 | Largest 16:9 rect inside the eye's clean (margin-free) region, centred on the **calibrated optical centre** (asymmetric) | `crop` = that rect (or the clean region) at native size | Exact 16:9 rect; contain |
| **CINEMATIC (16:9)** | Wider, film-like 16:9 view without obvious distortion | Approximation: a wider 16:9 rect (accept some margin), optional undistort shader. **True equivalence needs FOV control (research)** | Larger rect | Optional distortion correction; cover-fit |
| **FULL SCREEN** | Fill the PC/TV | Presentation mode applied to any of the above: fullscreen the video surface; `cover` (crop to display aspect) or `contain` | — | Fullscreen API on the video element; DPR-aware canvas; hide chrome |

Calibration data needed per device profile (Quest 3, 3S, later Pro/2): eye split x, clean-region rect per eye, optical centre per eye, 16:9 crop rects. These must be measured from raw frames (§18).

---

## 15. Technology Options (browser streaming)

Current: **WebSocket + WebCodecs + WebGL canvas.**

| Option | Latency | Image quality | CPU | GPU | Compatibility | Complexity | Local LAN | Quest source fit | Fullscreen | 60 fps | Future audio |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **WebSocket + WebCodecs** (current) | Lowest (no jitter buffer) | Bit-exact; HW decode | Low | Low/med | Chrome/Edge ✔, Firefox ✔ (130+), Safari partial | Low (exists) | Needs HTTPS off-localhost | Excellent: raw Annex-B passthrough | Via canvas | Yes | Manual: `AudioDecoder` + AudioWorklet + A/V sync |
| **WebRTC** | Low (~100–200 ms jitter buffer) | Good, but congestion control may lower quality unless passthrough | Low (passthrough) / high (transcode) | Low | Universal | High (SFU/peer, ICE, SDP; H.264 RTP packetisation) | Excellent; multi-viewer | Good if H.264 passthrough | `<video>` native | Yes | **Built-in, synced** |
| **MSE (fMP4 over WS)** | Higher (0.5–2 s typical buffering) | Good | Low | Low | Universal (Safari iOS limited) | Medium (fMP4 muxing) | Good | Needs remux | `<video>` native | Yes | Built-in, synced |
| **`<video>` element** | Depends on MSE/WebRTC | — | — | — | — | — | — | — | Best native | — | — |
| **Canvas 2D** | Low | OK | Higher | Med | Universal | Low | — | — | Fine | Risky at high res | — |
| **WebGL (renderer)** | Low | Best control (UV crop, shaders) | Low | Low | Universal | Low/med | — | Ideal for crop/undistort | Fine | Yes | — |
| **WebGPU** | Low | Same as WebGL + `importExternalTexture` zero-copy | Lowest | Lowest | Chrome/Edge ✔, others partial | Medium | — | Good | Fine | Yes | — |
| **HLS/DASH** | Seconds | Good | Low | Low | Universal | Medium | Poor | Poor | Fine | Yes | Yes |

**Recommendation:** keep **WebSocket + WebCodecs** for the primary local view. Replace CSS cropping with a **WebGL2 crop/reframe renderer**, with WebGPU optional later. Add **WebRTC (H.264 passthrough)** only when LAN multi-viewer or synced audio becomes a requirement. Use MSE only for playback of recordings.

---

## 16. Migration Strategy

1. **Phase 0: instrument (no behaviour change).** Log SPS dims/profile/level, decode fps, browser drops, encoded kbps, and glass-to-glass latency. Correct the README and remove ambiguity about 3.3.3 vs 4.1. Capture raw display-0 frames from the 3S **and a Quest 3**.
2. **Phase 1: capture configuration.** Per-eye capture-side `crop`, `max_size` 0/1920, bitrate scaled to pixels, `i-frame-interval` ~1 s, `max_fps` 30/60 option, HEVC optional. Server keyframe cache and correct per-client backpressure. Device profiles.
3. **Phase 2: renderer and view modes.** WebGL crop/pan/scale, Original / Cropped / Cinematic-approx / Fill, video-only fullscreen, recording from the rendered output, settings stored per device profile rather than only in `localStorage`.
4. **Phase 3: deployment reach.** Wi-Fi ADB support and multi-device selection. Optional LAN viewer mode (HTTPS, auth, bind address). Ship the pinned adb bundle and fix MQDH conflict detection. Proper WebSocket library.
5. **Phase 4: research track (parallel, time-boxed).** MQDH casting service, eye-FOV properties, lens undistortion parameters, audio capture on Quest.

Each phase is independently shippable. Phase 1 alone should remove most of the visible quality gap (HYPOTHESIS based on the ~8× pixel increase).

---

## 17. Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| Undocumented `debug.oculus.*` / casting-service behaviour changes with Horizon OS updates | High | Keep it optional; feature-flag; version-gate |
| Reverse engineering MQDH may conflict with Meta's terms | Medium | Legal review before Phase 4 goes beyond passive observation |
| Changing eye FOV may alter the wearer's view or close apps (MQDH warns it closes VR apps) | High (if used) | Never automatic; operator-confirmed |
| Encoder limits (H.264 width, 60 fps at high resolution, thermals) on the Quest SoC | Medium | Per-device profiles; `downsize_on_error`; measure |
| Capture-side crop changes need a scrcpy restart (brief blackout on mode switch) | High | Coarse capture rect plus fine browser trim; switch capture only between "eye" and "SBS" |
| adb version conflicts with MQDH/SideQuest restart the adb server | Medium | Ship one pinned adb; detect MQDH correctly |
| Secure/protected content shows black | Medium | Document; test |
| Quest 3 vs 3S geometry differences break calibrations | High | Profiles keyed on `ro.product.model`; calibrate on real Quest 3 |
| WebCodecs requires a secure context for LAN viewers | Certain (for LAN) | HTTPS with a local certificate in LAN mode |
| scrcpy on Quest isn't officially supported by Meta or Genymobile | Low/Med | Pin versions; regression test after OS updates |

---

## 18. Recommended Next Investigation Steps

All steps are read-only or experiment-only and require no code changes.

1. **Verify the actual stream size.** Log `h264ParseConfiguration` `croppedWidth/croppedHeight` in DevTools during a stream (expect 1280×672 on the 3S).
2. **Raw frame geometry.** `adb exec-out screencap -p > q3s.png` (and on a Quest 3) while a known 2D panel and a VR app are visible. Measure the eye split, black-margin extents, optical centre, distortion and asymmetry. Derive clean-region rects.
3. **scrcpy capability matrix on Quest 3 and 3S** (desktop scrcpy 3.3.3 CLI is enough):
   * `--list-encoders`, `--list-displays`
   * `--crop=<eyeW>:<H>:<x>:0 --max-size=0`
   * `--video-codec=h265`, `--max-fps=60`
   * `--video-codec-options=i-frame-interval:int=1`
   * `--video-bit-rate=16M`

   Record fps, thermals and stability.
4. **Latency baseline.** Film the headset lens and the PC screen together running a millisecond clock. Compare our cast vs MQDH in each mode.
5. **Observe MQDH passively while casting**, switching Original → Cropped → Cinematic:
   * `adb shell getprop | grep -E "oculus.magic|eyeFov"`
   * `adb forward --list` / `adb reverse --list`
   * `adb shell cmd display get-displays` (new virtual displays?)
   * `adb shell dumpsys media.codec` / `dumpsys media.metrics` (encoder, size, bitrate)
   * on the PC, `Get-NetTCPConnection -OwningProcess (Get-Process Casting).Id`
   * whether the wearer's FOV changes in Cinematic.
6. **Wi-Fi ADB.** Pair via wireless debugging and check that the gateway's single-device logic and throughput hold at 16–25 Mbps.
7. **Audio.** Test scrcpy `--audio-source=output` on Quest 3 for capture permission and quality.
8. **Secure content.** Open a DRM/protected app and confirm whether display-0 capture blacks out.
9. **Decide** after steps 1–5 whether "true Cinematic" (FOV control) is in scope, or whether calibrated Cropped/Cinematic-approx modes meet the requirement.
