/* NAVIKA Quest Gateway: the only process that owns ADB on the PC.
 *
 * It intentionally listens on 127.0.0.1 only, so the viewer must run on this PC.
 * - NAVIKA Cast (production): the headset's own MediaProjection app streams H.264 over
 *   `adb forward` (NCP/1); see lib/navika-cast.mjs. Viewer WebSocket: /v1/navika-cast.
 * - Legacy scrcpy mirror (rollback only, NAVIKA_CAST_PIPELINE=scrcpy): /v1/stream/*, /v1/cast.
 * - App installation (Platform Admin's Visual Guidance install/upgrade): /v1/apps/*; see
 *   lib/app-install.mjs.
 *   Its libraries load only when it is used.
 * Unity reaches FastAPI by the native `adb reverse tcp:8030` rule, never through the browser.
 */
import http from "node:http";
import net from "node:net";
import crypto from "node:crypto";
import fs from "node:fs";
import { Readable } from "node:stream";
import { run, Adb } from "./lib/adb.mjs";
import { NavikaCast } from "./lib/navika-cast.mjs";
import { AppInstaller } from "./lib/app-install.mjs";
import { acceptUpgrade } from "./lib/ws.mjs";
const DEFAULT_SERVER_PATH = "/data/local/tmp/scrcpy-server.jar";
// FastAPI uses this identifier to reject an orphaned gateway after an update.
// Otherwise an old Node process can keep streaming without any browser viewer.
const GATEWAY_BUILD_ID = "2026-11-03-app-install";

async function loadScrcpy() {
  const [{ AdbServerClient }, { AdbScrcpyClient, AdbScrcpyOptions3_3_3 }] = await Promise.all([
    import("../node_modules/@yume-chan/adb/esm/server/index.js"),
    import("../node_modules/@yume-chan/adb-scrcpy/esm/index.js"),
  ]);
  return { AdbServerClient, AdbScrcpyClient, AdbScrcpyOptions3_3_3 };
}

const PORT = Number(process.env.NAVIKA_QUEST_GATEWAY_PORT || 8765);
const API_PORT = Number(process.env.NAVIKA_QUEST_API_PORT || 8030);
const CONTROL_TOKEN = process.env.NAVIKA_GATEWAY_CONTROL_TOKEN || crypto.randomBytes(32).toString("hex");
function controlAuthorized(request) {
  const supplied = Buffer.from(request.headers.authorization || "");
  const expected = Buffer.from(`Bearer ${CONTROL_TOKEN}`);
  return supplied.length === expected.length && crypto.timingSafeEqual(supplied, expected);
}
function viewerAuthorized(request) {
  if (controlAuthorized(request)) return Promise.resolve(true);
  if (!ALLOWED_ORIGINS.has(request.headers.origin || "") || !request.headers.cookie) return Promise.resolve(false);
  return new Promise(resolve => {
    // Rechecks run at FastAPI's default 5 s keep-alive boundary. Never reuse
    // an idle socket here: a peer-close race would look like revoked access.
    const check = http.get({ hostname: "127.0.0.1", port: API_PORT, path: "/security/cast-authorize", agent: false,
      headers: { Cookie: request.headers.cookie }, timeout: 2000 }, response => {
      response.resume(); resolve(response.statusCode === 200);
    });
    check.on("error", () => resolve(false));
    check.on("timeout", () => { check.destroy(); resolve(false); });
  });
}
const ADB = process.env.NAVIKA_QUEST_ADB || "";
const ADB_SOURCE = process.env.NAVIKA_QUEST_ADB_SOURCE || "missing";
const ROOT = new URL("..", import.meta.url);
const SERVER_JAR = new URL("../scrcpy-server-v3.3.3.jar", import.meta.url);
// Only the NAVIKA page served by FastAPI on this PC may open the video sockets.
const ALLOWED_ORIGINS = new Set([
  `http://127.0.0.1:${API_PORT}`, `http://localhost:${API_PORT}`,
]);

const state = {
  state: "disconnected", cast_state: "stopped", connected: false,
  device_id: "", device_name: "", active_reverse_connections: 0,
  fps: 0, dropped_frames: 0, diagnostic_code: "disconnected",
  diagnostic_message: "Connect one Quest USB data cable.", adb_source: ADB_SOURCE,
  external_tools: [], last_error: "", clients: new Set(), client: null,
  adb: null, connectPromise: null, streamPromise: null, reconnectTimer: null, lastFrameAt: 0,
  framesThisSecond: 0, fpsWindowAt: Date.now(), reverseConfigured: false,
  adb_server_owned: false, desired_connection: false, desired_stream: false,
  adb_daemon_detected: false,
  video_configuration: null,
};

function publicStatus() {
  return {
    ...state, build_id: GATEWAY_BUILD_ID,
    clients: undefined, client: undefined, adb: undefined, connectPromise: undefined, streamPromise: undefined,
    reconnectTimer: undefined, video_configuration: undefined,
    cast_clients: state.clients.size, gateway_running: true, gateway_port: PORT,
    navika_cast: navikaCast.status(),
  };
}

function setState(next, code, message) {
  Object.assign(state, next);
  state.diagnostic_code = code;
  state.diagnostic_message = message;
}

async function externalTools() {
  if (process.platform !== "win32") return [];
  const script = "Get-CimInstance Win32_Process | Where-Object {$_.Name -match '^(scrcpy|SideQuest|OculusDebugTool|adb|MQDH|MetaQuestDeveloperHub|OculusClient)\\.exe$'} | Select-Object -ExpandProperty Name";
  const result = await run("powershell.exe", ["-NoProfile", "-Command", script], 3000);
  return [...new Set(result.stdout.split(/\r?\n/).map((item) => item.trim()).filter(Boolean))];
}

function adbMissing() {
  return !ADB || !fs.existsSync(ADB);
}

async function adbDevices() {
  const result = await run(ADB, ["devices", "-l"]);
  if (result.code !== 0) throw new Error(result.stderr || "ADB device discovery failed");
  return result.stdout.split(/\r?\n/).map((line) => line.trim()).filter((line) => /\s(device|unauthorized|offline)(\s|$)/.test(line)).map((line) => {
    const [serial, deviceState, ...details] = line.split(/\s+/);
    const values = Object.fromEntries(details.map((item) => item.split(":", 2)).filter((item) => item.length === 2));
    return { serial, deviceState, name: (values.model || values.device || "Quest").replaceAll("_", " ") };
  });
}

async function refreshWiredStatus() {
  // The bridge can remain ready while streaming is intentionally off. Polling
  // ADB from the local gateway lets the UI still notice a cable unplug.
  if (!state.device_id || adbMissing()) return;
  try {
    const devices = await adbDevices();
    const current = devices.find((device) => device.serial === state.device_id && device.deviceState === "device");
    if (current) {
      state.device_name = current.name || state.device_name;
      return;
    }
    const hadStream = Boolean(state.client);
    state.reverseConfigured = false;
    state.connected = false;
    state.device_id = "";
    if (hadStream) await stopCast();
    setState({ state: "disconnected", cast_state: "stopped" }, "quest_disconnected", "Quest USB cable disconnected. Waiting for it to reconnect.");
    scheduleReconnect();
  } catch {
    // ADB may be restarting during a normal cable transition; the next poll
    // will reconcile the state without interrupting a healthy stream.
  }
}

function nodeAdbConnector() {
  return {
    async connect() {
      const socket = new net.Socket();
      await new Promise((resolve, reject) => {
        socket.once("error", reject);
        socket.connect(5037, "127.0.0.1", () => { socket.off("error", reject); resolve(); });
      });
      const closed = new Promise((resolve) => socket.once("close", resolve));
      return {
        readable: Readable.toWeb(socket),
        // Tango ADB writes MaybeConsumable<Uint8Array>. Node's built-in
        // Writable.toWeb adapter forwards that wrapper to net.Socket and
        // throws the exact "chunk ... Consumable" error seen during Scrcpy
        // server upload. Unwrap it before every native TCP write.
        writable: new WritableStream({
          async write(chunk) {
            const bytes = chunk?.tryConsume
              ? await chunk.tryConsume((value) => value)
              : chunk;
            await new Promise((resolve, reject) => {
              socket.write(Buffer.from(bytes), (error) => error ? reject(error) : resolve());
            });
          },
          close() { socket.end(); },
          abort() { socket.destroy(); },
        }),
        closed,
        async close() { socket.destroy(); await closed; },
      };
    },
    // Reverse is installed by the native adb executable so it maps directly
    // to FastAPI and does not create a JavaScript proxy path.
    async addReverseTunnel() { throw new Error("Gateway installs reverse with native adb."); },
    async removeReverseTunnel() {}, async clearReverseTunnels() {},
  };
}

function webSocketFrame(payload) {
  const body = Buffer.isBuffer(payload) ? payload : Buffer.from(payload);
  const head = body.length < 126 ? Buffer.from([0x82, body.length])
    : body.length <= 0xffff ? Buffer.from([0x82, 126, body.length >> 8, body.length & 0xff])
      : (() => { const h = Buffer.alloc(10); h[0] = 0x82; h[1] = 127; h.writeBigUInt64BE(BigInt(body.length), 2); return h; })();
  return Buffer.concat([head, body]);
}

function sendWs(socket, payload) {
  if (!socket.destroyed && socket.writable) socket.write(webSocketFrame(payload));
}

function broadcastPacket(packet) {
  // One byte type: 2 = SPS/PPS configuration; 1 = key; 0 = delta.
  const kind = packet.type === "configuration" ? 2 : (packet.keyframe ? 1 : 0);
  let message = null;
  const buildMessage = (bytes) => {
    const header = Buffer.alloc(9);
    header[0] = kind;
    header.writeBigUInt64BE(BigInt(packet.pts || 0), 1);
    return Buffer.concat([header, Buffer.from(bytes)]);
  };

  // Every Consumable must be acknowledged even if nobody is currently viewing
  // the cast. Otherwise Scrcpy's stream blocks before the page has opened its
  // WebSocket. Keep the latest SPS/PPS so a late-opening page can decode the
  // next natural keyframe.
  if (kind === 2 || state.clients.size) {
    message = packet.data?.tryConsume
      ? packet.data.tryConsume((bytes) => buildMessage(bytes))
      : buildMessage(packet.data);
  } else if (packet.data?.tryConsume) {
    packet.data.tryConsume(() => undefined);
    return;
  } else {
    return;
  }
  if (kind === 2) state.video_configuration = message;
  if (!state.clients.size) return;
  for (const socket of state.clients) {
    // A slow browser must not increase Unity/API latency.  Let key frames
    // recover the display and drop stale deltas while its TCP queue is full.
    if (socket.writableLength > 1_500_000 && kind === 0) { state.dropped_frames++; continue; }
    sendWs(socket, message);
  }
  state.lastFrameAt = Date.now();
  state.framesThisSecond++;
  const now = Date.now();
  if (now - state.fpsWindowAt >= 1000) {
    state.fps = Math.round(state.framesThisSecond * 1000 / (now - state.fpsWindowAt));
    state.framesThisSecond = 0; state.fpsWindowAt = now;
  }
}

async function stopCast() {
  try { await state.client?.close(); } catch {}
  state.client = null;
  // Closing the local Tango ADB transport releases Scrcpy sockets only. The
  // native adb reverse rule is owned by the ADB daemon and deliberately stays
  // in place so Unity API traffic survives a cast restart/failure.
  try { await state.adb?.close(); } catch {}
  state.adb = null;
}

async function stopSession({ keepStatus = false } = {}) {
  if (state.reconnectTimer) { clearTimeout(state.reconnectTimer); state.reconnectTimer = null; }
  const serial = state.device_id;
  await stopCast();
  // Remove the reverse tunnel for the port the APK actually calls on the Quest.
  if (serial && !adbMissing()) await run(ADB, ["-s", serial, "reverse", "--remove", `tcp:${API_PORT}`]);
  state.reverseConfigured = false;
  state.active_reverse_connections = 0;
  if (!keepStatus) setState({ connected: false, state: "disconnected", cast_state: "stopped" }, "disconnected", "Quest session disconnected.");
}

async function stopStreaming() {
  // Stop only the view. The physical USB cable and native ADB reverse rule
  // remain available for NAVIKA's Unity/API work, so a technician can start
  // the live display again without reconnecting the headset.
  state.desired_stream = false;
  if (state.reconnectTimer) { clearTimeout(state.reconnectTimer); state.reconnectTimer = null; }
  await stopCast();
  setState(
    { state: "stream_stopped", connected: Boolean(state.device_id && state.reverseConfigured), cast_state: "stopped" },
    "stream_stopped",
    "Quest is ready. Live streaming is stopped.",
  );
  return publicStatus();
}

async function handleCastFailure(error) {
  state.last_error = String(error?.message || error || "Screen Cast stopped unexpectedly");
  const apiStillReady = state.reverseConfigured && Boolean(state.device_id);
  await stopCast();
  if (apiStillReady) {
    setState(
      { state: "api_connected_cast_error", connected: true, cast_state: "error" },
      "cast_error_api_ready",
      `Quest API remains connected. Screen Cast will retry: ${state.last_error}`,
    );
  } else {
    setState({ state: "error", connected: false, cast_state: "stopped" }, "gateway_error", state.last_error);
  }
  scheduleReconnect();
}

function scheduleReconnect() {
  if (state.reconnectTimer || (!state.desired_connection && !state.desired_stream)) return;
  setState({ connected: false, state: "reconnecting", cast_state: "stopped" }, "reconnecting", "Cable/session lost. Waiting for Quest reconnect.");
  state.reconnectTimer = setTimeout(() => {
    state.reconnectTimer = null;
    void (state.desired_stream ? startStreaming() : connect());
  }, 2000);
}

async function connect() {
  // This is the automatic wired bridge. It never starts the share screen;
  // Visual Guide can use the Quest/API path without exposing a live camera.
  if (state.connected && state.reverseConfigured) {
    return publicStatus();
  }
  if (state.connectPromise) return state.connectPromise;
  state.desired_connection = true;
  state.connectPromise = (async () => {
    if (adbMissing()) {
      setState({ state: "error", connected: false, cast_state: "stopped" }, "adb_bundle_missing", "Offline Android Platform Tools are missing. Add Tools/quest-gateway/bin/adb.exe.");
      return publicStatus();
    }
    const tools = await externalTools();
    // `adb.exe` is a background daemon, not necessarily a competing Quest
    // application. An earlier NAVIKA diagnostic or the first `adb devices`
    // call starts it and leaves it alive on 5037. The gateway can safely adopt
    // that daemon; blocking it made every first connection fail before device
    // discovery. Scrcpy/SideQuest/MQDH remain real competing USB owners.
    state.adb_daemon_detected = tools.some((item) => item.toLowerCase() === "adb.exe");
    state.external_tools = tools.filter((item) => item.toLowerCase() !== "adb.exe");
    if (state.external_tools.length) {
      setState({ state: "error", connected: false }, "external_tool_conflict", `Close external Quest tools first: ${state.external_tools.join(", ")}.`);
      return publicStatus();
    }
    setState({ state: "usb_detected", cast_state: "starting", connected: false }, "usb_detected", "Checking the USB data cable and Quest authorization.");
    const started = await run(ADB, ["start-server"]);
    if (started.code !== 0) throw new Error(started.stderr || "Could not start NAVIKA ADB service");
    state.adb_server_owned = true;
    const devices = await adbDevices();
    if (devices.length !== 1) {
      const unauthorized = devices.find((device) => device.deviceState === "unauthorized");
      const offline = devices.find((device) => device.deviceState === "offline");
      if (unauthorized) setState({ state: "approve_rsa", connected: false, cast_state: "stopped" }, "rsa_approval_required", "Put on Quest and approve the USB debugging / RSA prompt.");
      else if (offline) setState({ state: "reconnecting", connected: false, cast_state: "stopped" }, "quest_offline", "Quest is offline. Unlock it and reconnect the USB data cable.");
      else setState(
        { state: "disconnected", connected: false, cast_state: "stopped" },
        "no_quest",
        "Quest is not visible to ADB. Check the USB data cable, Developer Mode and RSA approval. If an old Screen Cast/WebUSB tab was open, close it and reconnect the cable.",
      );
      scheduleReconnect();
      return publicStatus();
    }
    const device = devices[0];
    if (device.deviceState !== "device") {
      setState({ state: "approve_rsa", connected: false, cast_state: "stopped" }, "rsa_approval_required", "Put on Quest and approve the USB debugging / RSA prompt.");
      return publicStatus();
    }
    setState({ state: "connecting", cast_state: "stopped", device_id: device.serial, device_name: device.name }, "connecting", "Creating the protected Quest guidance channel.");
    // The Unity APK calls http://127.0.0.1:API_PORT on the Quest (rebuilt to match
    // the server port). Set up a symmetric reverse tunnel so Quest:API_PORT traffic
    // flows over USB to PC:API_PORT where FastAPI is listening.
    const reverse = await run(ADB, ["-s", device.serial, "reverse", `tcp:${API_PORT}`, `tcp:${API_PORT}`]);
    if (reverse.code !== 0) throw new Error(reverse.stderr || `Could not create ADB reverse tcp:${API_PORT}`);
    state.reverseConfigured = true;
    setState({ state: "ready", connected: true, cast_state: "stopped" }, "quest_ready", "Quest connected. Guidance is ready; live streaming is optional.");
    return publicStatus();
  })().catch(async (error) => {
    state.last_error = String(error?.message || error || "Quest connection failed");
    setState({ state: "error", connected: false, cast_state: "stopped" }, "gateway_error", state.last_error);
    scheduleReconnect();
    return publicStatus();
  }).finally(() => { state.connectPromise = null; });
  return state.connectPromise;
}

async function startStreaming() {
  // Start is intentional: it is only called by the visible Start Streaming
  // control. The automatic wired bridge above never reaches this function.
  if (state.connected && state.cast_state === "streaming" && state.client) return publicStatus();
  if (state.streamPromise) return state.streamPromise;
  state.desired_connection = true;
  state.desired_stream = true;
  state.streamPromise = (async () => {
    // Only one capture owns the headset at a time.
    if (navikaCast.active) await navikaCast.stop({ reason: "legacy_mirror_started" });
    const bridge = await connect();
    if (!bridge.connected || !state.reverseConfigured) return publicStatus();
    const { AdbServerClient, AdbScrcpyClient, AdbScrcpyOptions3_3_3 } = await loadScrcpy();
    const client = new AdbServerClient(nodeAdbConnector());
    const adb = await client.createAdb({ serial: state.device_id });
    // A one-shot Web ReadableStream avoids Node's fs->Web adapter continuing
    // to enqueue after the receiver has closed, which previously generated
    // noisy "Controller is already closed" errors during a failed start.
    const jarBytes = fs.readFileSync(SERVER_JAR);
    const jar = new ReadableStream({ start(controller) { controller.enqueue(jarBytes); controller.close(); } });
    await AdbScrcpyClient.pushServer(adb, jar);
    // Forward-mode connects to Scrcpy's device-local socket through the same
    // ADB transport. No extra reverse listener is created for casting.
    const options = new AdbScrcpyOptions3_3_3({ control: false, audio: false, maxSize: 1280, maxFps: 30, videoBitRate: 6_000_000, tunnelForward: true });
    const scrcpy = await AdbScrcpyClient.start(adb, DEFAULT_SERVER_PATH, options);
    state.client = scrcpy; state.adb = adb;
    const video = await scrcpy.videoStream;
    if (!video) throw new Error("Scrcpy did not open an H.264 video stream.");
    state.last_error = "";
    setState({ state: "connected", connected: true, cast_state: "streaming" }, "connected", "Cast + API connected (view only, 720p/30 target).");
    void scrcpy.exited.then(() => { if (state.client === scrcpy) void handleCastFailure("Scrcpy session ended"); });
    const reader = video.stream.getReader();
    void (async () => {
      try { while (true) { const { value, done } = await reader.read(); if (done) break; broadcastPacket(value); } }
      catch (error) { state.last_error = String(error?.message || error); }
      finally {
        try { reader.releaseLock(); } catch {}
        if (state.client === scrcpy) await handleCastFailure(state.last_error || "Scrcpy video stream ended");
      }
    })();
    return publicStatus();
  })().catch(async (error) => {
    await handleCastFailure(error);
    return publicStatus();
  }).finally(() => { state.streamPromise = null; });
  return state.streamPromise;
}

function json(response, payload, status = 200) {
  response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "no-store", "Access-Control-Allow-Origin": "http://127.0.0.1:8030" });
  response.end(JSON.stringify(payload));
}

// ---------------------------------------------------------------- NAVIKA Cast (production)

const navikaCast = new NavikaCast({
  adb: new Adb(ADB),
  async ensureBridge() {
    // Reuses the wired bridge (device discovery + Unity's adb reverse) unchanged.
    if (adbMissing()) return { serial: "", code: "adb_bundle_missing", message: "Offline Android Platform Tools are missing." };
    if (state.client) await stopStreaming(); // legacy mirror off: one capture at a time
    const status = await connect();
    return status.connected && state.device_id
      ? { serial: state.device_id }
      : { serial: "", code: status.diagnostic_code || "bridge_unavailable", message: status.diagnostic_message };
  },
  log: (message) => console.log(message),
});

// ---------------------------------------------------------------- App installation

const appInstaller = new AppInstaller({
  adb: new Adb(ADB),
  async ensureSerial() {
    // Installing does not touch the cast: it only needs the wired bridge.
    if (adbMissing()) return { serial: "", code: "adb_bundle_missing", message: "Offline Android Platform Tools are missing." };
    const status = await connect();
    return status.connected && state.device_id
      ? { serial: state.device_id, name: state.device_name }
      : { serial: "", code: status.diagnostic_code || "headset_not_connected", message: status.diagnostic_message };
  },
  log: (message) => console.log(message),
});

function readJson(request, limit = 64 * 1024) {
  return new Promise((resolve, reject) => {
    let body = "";
    request.on("data", (chunk) => { body += chunk; if (body.length > limit) request.destroy(); });
    request.on("end", () => { try { resolve(body ? JSON.parse(body) : {}); } catch (error) { reject(error); } });
    request.on("error", reject);
  });
}

async function appsRoute(request, response) {
  const url = new URL(request.url, "http://127.0.0.1");
  try {
    if (request.method === "POST" && url.pathname === "/v1/apps/install") {
      const body = await readJson(request);
      return json(response, appInstaller.start({ apkPath: body.apk_path, packageName: body.package, sha256: body.sha256, replace: body.replace }));
    }
    if (request.method === "GET" && url.pathname === "/v1/apps/install") return json(response, appInstaller.status());
    if (request.method === "GET" && url.pathname === "/v1/apps/package") {
      // Read-only: report what is installed only when the bridge already has the headset.
      if (!state.connected || !state.device_id) return json(response, { installed: null, code: "headset_not_connected" });
      return json(response, { ...await appInstaller.packageInfo(state.device_id, url.searchParams.get("name") || ""), serial: state.device_id, device_name: state.device_name });
    }
    return false;
  } catch (error) {
    const code = error.code || "app_install_error";
    return json(response, { code, message: error.message }, code === "install_busy" ? 409 : code === "apk_missing" || code === "invalid_package" ? 422 : 500);
  }
}

const CAST_CONFLICT = new Set(["not_streaming", "already_recording", "not_recording"]);

async function castRoute(request, response) {
  try {
    switch (`${request.method} ${request.url}`) {
      case "POST /v1/cast/start":
        void navikaCast.start();
        await new Promise((resolve) => setTimeout(resolve, 50));
        return json(response, publicStatus());
      case "POST /v1/cast/stop": {
        const { recording } = await navikaCast.stop();
        return json(response, { ...publicStatus(), stopped_recording: recording });
      }
      case "POST /v1/cast/keyframe":
        if (navikaCast.castState !== "streaming") return json(response, { code: "not_streaming", message: "The cast is not streaming." }, 409);
        navikaCast.keyframe();
        return json(response, { ok: true });
      case "GET /v1/cast/snapshot": {
        if (navikaCast.castState !== "streaming") return json(response, { code: "not_streaming", message: "The cast is not streaming." }, 409);
        const gop = navikaCast.snapshot();
        if (!gop) return json(response, { code: "no_frame_yet", message: "No complete picture has arrived yet." }, 503);
        response.writeHead(200, { "Content-Type": "application/x-navika-gop", "Cache-Control": "no-store" });
        return response.end(gop);
      }
      case "POST /v1/recording/start":
        return json(response, navikaCast.startRecording());
      case "POST /v1/recording/stop": {
        const result = navikaCast.stopRecording();
        if (!result) return json(response, { code: "not_recording", message: "No recording is running." }, 409);
        return json(response, result);
      }
      default:
        return false;
    }
  } catch (error) {
    const code = error.code || "cast_error";
    return json(response, { code, message: error.message }, CAST_CONFLICT.has(code) ? 409 : 500);
  }
}

const server = http.createServer(async (request, response) => {
  if (request.method === "OPTIONS") { response.writeHead(204, { "Access-Control-Allow-Origin": "http://127.0.0.1:8030", "Access-Control-Allow-Methods": "GET,POST,OPTIONS" }); return response.end(); }
  if (request.url === "/health") return json(response, { ok: true, build_id: GATEWAY_BUILD_ID });
  if (!controlAuthorized(request)) return json(response, { detail: "Gateway credential required" }, 401);
  if (request.url === "/v1/status" && request.method === "GET") { await refreshWiredStatus(); return json(response, publicStatus()); }
  if (request.url === "/v1/connect" && request.method === "POST") return json(response, await connect());
  if (request.url === "/v1/stream/start" && request.method === "POST") return json(response, await startStreaming());
  if (request.url === "/v1/stream/stop" && request.method === "POST") return json(response, await stopStreaming());
  if (request.url === "/v1/disconnect" && request.method === "POST") { state.desired_connection = false; state.desired_stream = false; await navikaCast.stop({ reason: "disconnect" }); await stopSession(); return json(response, publicStatus()); }
  if (request.url === "/v1/shutdown" && request.method === "POST") { await navikaCast.stop({ reason: "shutdown" }); await stopSession(); json(response, { ok: true }); setTimeout(() => server.close(), 10).unref(); return; }
  if (request.url.startsWith("/v1/cast/") || request.url.startsWith("/v1/recording/")) {
    if (await castRoute(request, response) !== false) return;
  }
  if (request.url.startsWith("/v1/apps/")) {
    if (await appsRoute(request, response) !== false) return;
  }
  return json(response, { detail: "Not found" }, 404);
});

server.on("upgrade", async (request, socket) => {
  if (!await viewerAuthorized(request)) { socket.destroy(); return; }
  // Revalidate active browser viewers so logout/revocation terminates the stream.
  if (!controlAuthorized(request)) {
    const check = setInterval(async () => { if (!await viewerAuthorized(request)) socket.destroy(); }, 5000);
    check.unref(); socket.on("close", () => clearInterval(check));
  }
  if (request.url === "/v1/navika-cast") {
    const ws = acceptUpgrade(request, socket, ALLOWED_ORIGINS, {
      onText(text) {
        let message = {};
        try { message = JSON.parse(text); } catch { return; }
        if (message.type === "keyframe") navikaCast.keyframe();
      },
      onClose: (conn) => navikaCast.hub.removeClient(conn),
    });
    if (!ws) return;
    const status = navikaCast.status();
    ws.sendText({ type: "status", cast_state: status.cast_state, diagnostic_code: status.diagnostic_code, diagnostic_message: status.diagnostic_message });
    navikaCast.hub.addClient(ws);
    return;
  }
  if (request.url !== "/v1/cast" || !ALLOWED_ORIGINS.has(request.headers.origin || "")) { socket.destroy(); return; }
  const key = request.headers["sec-websocket-key"];
  if (!key) { socket.destroy(); return; }
  const accept = crypto.createHash("sha1").update(`${key}258EAFA5-E914-47DA-95CA-C5AB0DC85B11`).digest("base64");
  socket.write("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept + "\r\n\r\n");
  state.clients.add(socket);
  sendWs(socket, Buffer.from(JSON.stringify({ type: "status", ...publicStatus() })));
  if (state.video_configuration) sendWs(socket, state.video_configuration);
  socket.on("close", () => state.clients.delete(socket));
  socket.on("error", () => state.clients.delete(socket));
});

server.listen(PORT, "127.0.0.1", () => console.log(`NAVIKA Quest Gateway listening on 127.0.0.1:${PORT}`));
process.on("SIGTERM", async () => { await navikaCast.stop({ reason: "shutdown" }); await stopSession(); server.close(() => process.exit(0)); });
process.on("SIGINT", async () => { await navikaCast.stop({ reason: "shutdown" }); await stopSession(); server.close(() => process.exit(0)); });
process.on("uncaughtException", (error) => console.error("Quest Gateway uncaught error:", error));
process.on("unhandledRejection", (error) => console.error("Quest Gateway unhandled rejection:", error));
