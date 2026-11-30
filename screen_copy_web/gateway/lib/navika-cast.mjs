/* NAVIKA Cast session manager (the production cast path; scrcpy is not involved).
 *
 *   Start Cast → ensure USB bridge → install/verify app → adb forward → launch consent on
 *   the headset (returns the wearer to NAVIKA) → wait for consent → NCP/1 stream → viewers,
 *   recorder, screenshots.
 *
 * cast_state: stopped | installing | launching | awaiting_consent | connecting | streaming |
 *             reconnecting | stopping | error
 */
import crypto from "node:crypto";
import { CAST } from "./config.mjs";
import { NcpClient } from "./ncp-client.mjs";
import { StreamHub } from "./stream-hub.mjs";
import { Recorder } from "./recorder.mjs";
import { ensureCastApp } from "./apk.mjs";

const ACTIVE = new Set(["installing", "launching", "awaiting_consent", "connecting", "streaming", "reconnecting"]);

const MESSAGES = {
  stopped: "Cast is stopped.",
  installing: "Preparing the NAVIKA Cast app on the headset…",
  launching: "Opening screen sharing on the headset…",
  awaiting_consent: "Put on the headset and allow screen sharing (choose “Entire view”).",
  connecting: "Screen sharing allowed. Starting the video…",
  streaming: "Casting the headset view.",
  reconnecting: "Lost the headset video. Reconnecting…",
  stopping: "Stopping the cast…",
};

const ERRORS = {
  consent_denied: "Screen sharing was declined on the headset. Select Start Cast to ask again.",
  consent_timeout: "Nobody allowed screen sharing on the headset in time. Select Start Cast and approve it in the headset.",
  projection_stopped: "Screen sharing was stopped from the headset. Select Start Cast to share again.",
  encoder_failed: "The headset's video encoder stopped. Select Start Cast to restart.",
  device_lost: "The headset video was lost (USB unplugged or headset asleep). Reconnect and select Start Cast.",
  protocol_mismatch: "The headset app version does not match this NAVIKA installation. Select Start Cast to reinstall it.",
  apk_bundle_missing: "The NAVIKA Cast app is missing from this installation (Tools/quest-cast).",
  apk_install_failed: "The NAVIKA Cast app could not be installed on the headset.",
  launch_failed: "Screen sharing could not be opened on the headset.",
  adb_forward_failed: "The USB video channel could not be opened.",
  start_failed: "The headset could not start capturing.",
  bridge_unavailable: "The Quest is not connected over USB.",
};

export class NavikaCast {
  /** @param {{adb: import("./adb.mjs").Adb, ensureBridge: () => Promise<{serial: string, code: string, message: string}>, log?: Function}} deps */
  constructor({ adb, ensureBridge, log = console.log }) {
    this.adb = adb;
    this.ensureBridge = ensureBridge;
    this.log = log;
    this.hub = new StreamHub({
      maxGopFrames: CAST.gopCacheFrames, maxGopBytes: CAST.gopCacheBytes,
      backpressureBytes: CAST.viewerBackpressureBytes, requestKeyframe: () => this.client?.keyframe(),
    });
    this.generation = 0;
    this.#set("stopped", "", "");
    this.hello = null;
    this.serial = "";
    this.recorder = null;
    this.lastRecording = null;
  }

  get active() { return ACTIVE.has(this.castState); }

  status() {
    const cfg = this.hub.config;
    return {
      cast_state: this.castState,
      diagnostic_code: this.code,
      diagnostic_message: this.message,
      pipeline: "navika-cast",
      target: { ...CAST.target },
      actual: cfg ? { width: cfg.width, height: cfg.height, codec: cfg.codec, fps: this.hub.stats.fps } : null,
      encoder: this.hello?.encoder || null,
      device: this.hello?.device || null,
      app: this.app || null,
      session_id: this.hello?.session_id || null,
      started_at: this.startedAt || null,
      viewers: this.hub.viewerCount,
      frames: this.hub.stats.frames,
      dropped_frames: this.hub.stats.dropped,
      recording: this.recorder ? { active: true, id: this.recorder.id, started_at: this.recorder.startedAt.toISOString(), bytes: this.recorder.bytes, frames: this.recorder.frames } : { active: false },
      last_recording: this.lastRecording,
    };
  }

  // ------------------------------------------------------------------ start / stop

  async start() {
    if (this.active) await this.stop({ reason: "restart" });
    const gen = ++this.generation;
    this.startedAt = new Date().toISOString();
    this.hello = null;
    this.hub.reset();
    try {
      if (CAST.fakeDevice) {
        this.serial = "";
        this.token = "fake-device-token";
        this.#set("awaiting_consent");
        this.deadline = Date.now() + CAST.consentTimeoutMs;
        return this.#attach(gen);
      }
      this.#set("installing");
      const bridge = await this.ensureBridge();
      if (!bridge.serial) return this.#fail(bridge.code || "bridge_unavailable", bridge.message);
      this.serial = bridge.serial;
      this.app = await ensureCastApp(this.adb, this.serial, { apkPath: CAST.apkPath, manifestPath: CAST.apkManifest, packageName: CAST.packageName });
      if (gen !== this.generation) return;

      this.#set("launching");
      this.token = crypto.randomBytes(24).toString("hex");
      await this.adb.forceStop(this.serial, CAST.packageName); // never two sessions
      await this.adb.forward(this.serial, CAST.localPort, CAST.devicePort);
      const returnTo = CAST.returnTo || await this.adb.userAppInFront(this.serial);
      await this.adb.startActivity(this.serial, CAST.consentActivity, {
        token: this.token, port: CAST.devicePort,
        width: CAST.target.width, height: CAST.target.height, fps: CAST.target.fps,
        bitrate: CAST.target.bitrate, i_frame_interval: CAST.target.gopSeconds,
        grace_s: CAST.graceSeconds, client_dead_s: CAST.clientDeadSeconds, return_to: returnTo,
      });
      if (gen !== this.generation) return;
      this.#set("awaiting_consent");
      this.deadline = Date.now() + CAST.consentTimeoutMs;
      this.#attach(gen);
    } catch (error) {
      if (gen === this.generation) this.#fail(error.code || "start_failed", error.message);
    }
  }

  async stop({ reason = "stopped" } = {}) {
    const gen = ++this.generation;
    const wasActive = this.active || this.castState === "error";
    this.#set("stopping");
    const recording = this.stopRecording();
    const client = this.client;
    if (client && !client.closed) {
      client.stop();
      await new Promise((resolve) => {
        const timer = setTimeout(resolve, CAST.stopWaitMs);
        client.once("close", () => { clearTimeout(timer); resolve(); });
      });
    }
    client?.destroy();
    this.client = null;
    if (this.serial && wasActive) {
      // The app also stops itself when its PC goes away; force-stop makes it immediate.
      await this.adb.forceStop(this.serial, CAST.packageName);
      await this.adb.removeForward(this.serial, CAST.localPort);
    }
    if (gen === this.generation) {
      this.hub.reset();
      this.hub.broadcastText({ type: "ended", reason });
      this.#set("stopped");
    }
    return { recording };
  }

  keyframe() { this.client?.keyframe(); }
  snapshot() { return this.hub.snapshot(); }

  // ------------------------------------------------------------------ recording

  startRecording() {
    if (this.castState !== "streaming") throw Object.assign(new Error("The cast is not streaming."), { code: "not_streaming" });
    if (this.recorder) throw Object.assign(new Error("A recording is already running."), { code: "already_recording" });
    const recorder = new Recorder({
      dir: CAST.recordingsDir, fps: this.hub.config?.fps || CAST.target.fps,
      meta: { source: "NAVIKA Cast (MediaProjection H.264, no re-encode)", device: this.hello?.device?.model || null },
    });
    recorder.unsubscribe = this.hub.subscribe((frame) => {
      recorder.push(frame);
      if (recorder.closed && this.recorder === recorder) this.#recordingEnded(recorder.result);
    });
    this.recorder = recorder;
    this.keyframe(); // start the file without waiting up to a full GOP
    return { id: recorder.id, started_at: recorder.startedAt.toISOString() };
  }

  stopRecording(reason = "stopped") {
    const recorder = this.recorder;
    if (!recorder) return null;
    return this.#recordingEnded(recorder.stop(reason));
  }

  #recordingEnded(result) {
    const recorder = this.recorder;
    if (!recorder) return result;
    recorder.unsubscribe?.();
    this.recorder = null;
    this.lastRecording = result;
    this.log(`[cast] recording ${result.id}: ${result.duration_s}s, ${result.frames} frames, ${result.end_reason}`);
    return result;
  }

  // ------------------------------------------------------------------ NCP connection

  #attach(gen) {
    if (gen !== this.generation) return;
    const client = new NcpClient({ port: CAST.localPort, token: this.token, pingIntervalMs: CAST.pingIntervalMs, deviceLostMs: CAST.deviceLostMs });
    this.client = client;
    client.on("hello", (hello) => {
      if (gen !== this.generation) return;
      if (hello.proto !== 1) return this.#fail("protocol_mismatch", `Headset app speaks NCP/${hello.proto}`);
      if (hello.state === "denied") return this.#fail("consent_denied");
      this.hello = hello;
      if (this.castState !== "streaming") this.#set("connecting");
      this.log(`[cast] headset ${hello.device?.model} encoder ${hello.encoder?.name} hw=${hello.encoder?.hardware} target ${hello.target?.width}x${hello.target?.height} actual ${hello.actual?.width}x${hello.actual?.height}@${hello.actual?.fps}`);
    });
    client.on("config", (config) => { if (gen === this.generation) this.hub.setConfig(config); });
    client.on("frame", (frame) => {
      if (gen !== this.generation) return;
      this.hub.push(frame);
      if (frame.key && this.castState !== "streaming") this.#set("streaming");
    });
    client.on("event", (event) => {
      if (gen !== this.generation) return;
      this.log(`[cast] headset event ${event.event}${event.detail ? `: ${event.detail}` : ""}`);
      this.endReason = event.event === "stopping" ? event.detail : event.event;
    });
    client.on("close", (info) => {
      if (gen !== this.generation) return;
      this.client = null;
      this.#onClose(gen, info);
    });
    client.connect();
  }

  #onClose(gen, info) {
    const reason = this.endReason;
    this.endReason = null;
    if (reason === "consent_denied") return this.#fail("consent_denied");
    if (reason === "projection_stopped") return this.#ended("projection_stopped");
    if (reason === "encoder_error") return this.#ended("encoder_failed");
    if (reason === "start_failed") return this.#ended("start_failed");
    if (reason === "no_client" || reason === "stop_requested") return this.#ended("device_lost");

    if (this.castState === "awaiting_consent" || this.castState === "connecting") {
      // Nothing listening yet (consent not answered) or a dropped first attempt: retry.
      if (Date.now() > this.deadline) return this.#fail("consent_timeout");
      return void setTimeout(() => this.#attach(gen), CAST.connectRetryMs);
    }
    if (this.castState === "streaming" || this.castState === "reconnecting") {
      if (this.castState === "streaming") {
        this.#set("reconnecting");
        this.deadline = Date.now() + (CAST.graceSeconds - 5) * 1000;
        this.stopRecording("device_lost");
      }
      if (Date.now() > this.deadline) return this.#ended("device_lost");
      return void setTimeout(() => this.#reattach(gen), CAST.connectRetryMs);
    }
  }

  async #reattach(gen) {
    if (gen !== this.generation) return;
    // After a cable re-plug the adb forward rule is gone; restore it before reconnecting.
    if (this.serial && await this.adb.isOnline(this.serial)) {
      try { await this.adb.forward(this.serial, CAST.localPort, CAST.devicePort); } catch {}
    }
    if (gen === this.generation) this.#attach(gen);
  }

  /** The session ended on the headset side; clean up the PC side and report why. */
  #ended(code) {
    this.stopRecording(code);
    this.hub.reset();
    this.hub.broadcastText({ type: "ended", reason: code });
    if (this.serial) void this.adb.removeForward(this.serial, CAST.localPort);
    this.#set("error", code);
  }

  #fail(code, detail = "") {
    this.stopRecording("recording_failed");
    this.client?.destroy();
    this.client = null;
    if (this.serial && code !== "bridge_unavailable") {
      void this.adb.forceStop(this.serial, CAST.packageName).then(() => this.adb.removeForward(this.serial, CAST.localPort));
    }
    this.#set("error", code, detail);
  }

  #set(castState, code = castState, detail = "") {
    this.castState = castState;
    this.code = code;
    this.message = ERRORS[code] || MESSAGES[castState] || detail || code;
    if (detail) this.log(`[cast] ${castState}/${code}: ${detail}`);
    this.hub?.broadcastText({ type: "status", cast_state: castState, diagnostic_code: code, diagnostic_message: this.message });
  }
}
