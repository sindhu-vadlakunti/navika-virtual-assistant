import { CAST_CONFIG } from "./config.js";
import { VideoRenderer } from "./video-renderer.js?v=quest-live-view7";
import { ScrcpyVideoDecoder } from "./video-decoder.js";

/** Browser-side view of the local Quest Gateway. It deliberately has no USB,
 * ADB, Scrcpy-control or reverse-tunnel code. */
export class ConnectionManager {
  constructor({ ui, cropManager, log }) {
    this.ui = ui; this.cropManager = cropManager; this.log = log;
    this.websocket = null; this.decoder = null; this.renderer = null;
    this.intentionalClose = false; this.statusTimer = null;
    // A gateway stream and this browser's viewer are different states. The
    // page is live only after its WebSocket has actually opened.
    this.streaming = false; this.gatewayStreaming = false; this.frameRendered = false;
  }

  get isStreaming() { return this.streaming; }

  async connect() {
    this.#setStreamButton({ busy: true });
    this.#status("Connecting NAVIKA Quest Gateway…", "connecting");
    try {
      const response = await fetch("/quest-gateway/connect", { method: "POST" });
      const status = await response.json();
      this.#applyStatus(status);
      this.#pollStatus();
      return Boolean(status.connected);
    } catch (error) {
      this.#status(`Gateway unavailable: ${error?.message ?? error}`, "error");
      return false;
    } finally { this.#setStreamButton(); }
  }

  async stopStreaming() {
    this.intentionalClose = true;
    this.#setStreamButton({ busy: true });
    try {
      const response = await fetch("/quest-gateway/stream/stop", { method: "POST" });
      const status = await response.json();
      await this.#closeViewer();
      this.#applyStatus(status);
      return true;
    } catch (error) {
      this.#status(`Could not stop streaming: ${error?.message ?? error}`, "error");
      return false;
    } finally { this.#setStreamButton(); }
  }

  async startStreaming() {
    if (this.streaming) return true;
    // Recover gracefully if the page was refreshed while an intentional cast
    // was still running: attach this screen instead of starting a second cast.
    if (this.gatewayStreaming) {
      this.#openCastSocket();
      return false;
    }
    this.#setStreamButton({ busy: true });
    this.#status("Starting Quest live stream…", "connecting");
    try {
      const response = await fetch("/quest-gateway/stream/start", { method: "POST" });
      const status = await response.json();
      this.gatewayStreaming = status.cast_state === "streaming";
      this.streaming = false;
      this.#applyStatus(status);
      if (this.gatewayStreaming) this.#openCastSocket();
      return this.streaming;
    } catch (error) {
      this.#status(`Could not start streaming: ${error?.message ?? error}`, "error");
      return false;
    } finally { this.#setStreamButton(); }
  }

  async connectAuthorized() {
    // Unlike WebUSB this needs no browser permission and is safe to retry.
    return this.connect();
  }

  async teardown({ disconnect = true } = {}) {
    this.intentionalClose = true;
    if (this.statusTimer) clearInterval(this.statusTimer);
    this.statusTimer = null;
    await this.#closeViewer();
    this.#showPreviewNote("Connect the Quest USB cable once. NAVIKA detects the headset automatically; select Start Streaming only when you want to share the live view.");
    this.#setStreamButton();
    if (disconnect) {
      try { await fetch("/quest-gateway/disconnect", { method: "POST" }); } catch {}
      this.#status("Disconnected", "");
    }
  }

  #openCastSocket() {
    if (this.websocket && (this.websocket.readyState === WebSocket.OPEN || this.websocket.readyState === WebSocket.CONNECTING)) return;
    this.intentionalClose = false;
    this.#createDecoder();
    const host = window.location.hostname || "127.0.0.1";
    const socket = new WebSocket(`ws://${host}:8765/v1/cast`);
    // Store the CONNECTING socket immediately so repeated clicks cannot open
    // competing viewers before the WebSocket handshake finishes.
    this.websocket = socket;
    socket.binaryType = "arraybuffer";
    socket.onopen = () => {
      this.websocket = socket;
      this.streaming = true; this.frameRendered = false;
      // Do not remove the helper until a decoded image is actually painted.
      // A connected socket alone is not proof that the operator can see Quest.
      this.#showPreviewNote("Quest is connected. Waiting for the first headset image…");
      this.#setStreamButton();
      this.#status("Cast + API connected", "connected");
      this.#pollStatus();
    };
    socket.onmessage = (event) => {
      if (typeof event.data === "string") {
        try { this.#applyStatus(JSON.parse(event.data)); } catch {}
        return;
      }
      const packet = this.#parsePacket(event.data);
      if (packet) this.decoder?.write(packet);
    };
    socket.onerror = () => this.#status("Quest video connection failed", "error");
    socket.onclose = () => {
      if (this.websocket === socket) this.websocket = null;
      this.streaming = false; this.#setStreamButton();
      if (!this.intentionalClose) this.#status("Reconnecting to Quest Gateway…", "connecting");
    };
  }

  #createDecoder() {
    if (this.decoder) return;
    this.renderer = new VideoRenderer({
      mode: CAST_CONFIG.renderer, minimumDimension: CAST_CONFIG.minimumFrameDimension,
      onCanvasChanged: (canvas) => this.cropManager.attach(canvas),
      onSizeChanged: (width, height) => this.cropManager.setFrameSize(width, height),
      onFrameRendered: () => {
        this.cropManager.drawBackdrop();
        if (!this.frameRendered) {
          this.frameRendered = true;
          this.ui.placeholder.style.display = "none";
        }
      },
      onFailure: (error) => {
        this.log(`Renderer failed: ${error?.message ?? error}`, "err");
        this.#showPreviewNote("The Quest stream is connected but the first image could not be drawn. Reconnect the Quest view to request a fresh frame.");
      },
    });
    this.decoder = new ScrcpyVideoDecoder({
      // Gateway is intentionally H.264-only for reliable low-latency WebCodecs.
      codec: 1748121140, renderer: this.renderer, maxQueue: 6,
      onSizeChanged: (width, height) => this.cropManager.setFrameSize(width, height),
      onBackpressure: () => this.log("Browser is behind; stale video frames are being dropped."),
      onError: (error) => this.log(`WebCodecs recovered: ${error?.message ?? error}`, "err"),
      onRecoveryNeeded: () => {},
    });
  }

  async #closeViewer() {
    try { this.websocket?.close(); } catch {}
    this.websocket = null;
    this.streaming = false;
    try { this.decoder?.dispose(); } catch {}
    try { this.renderer?.dispose(); } catch {}
    this.decoder = this.renderer = null;
    this.cropManager.detach(); this.ui.videoContainer.replaceChildren();
    this.frameRendered = false;
  }

  #parsePacket(buffer) {
    if (!(buffer instanceof ArrayBuffer) || buffer.byteLength < 10) return null;
    const bytes = new Uint8Array(buffer);
    const type = bytes[0];
    if (type > 2) return null;
    const view = new DataView(buffer);
    const pts = Number(view.getBigUint64(1));
    return {
      type: type === 2 ? "configuration" : "data",
      keyframe: type === 1,
      pts,
      data: bytes.slice(9),
    };
  }

  #pollStatus() {
    if (this.statusTimer) clearInterval(this.statusTimer);
    const poll = async () => {
      try {
        const response = await fetch("/quest-gateway/status", { cache: "no-store" });
        if (response.ok) this.#applyStatus(await response.json());
      } catch {}
    };
    void poll(); this.statusTimer = setInterval(poll, 2000);
  }

  #applyStatus(status) {
    const message = status.diagnostic_message || status.state || "Disconnected";
    const map = {
      connected: ["Cast + API connected", "connected"],
      usb_detected: ["USB detected", "connecting"],
      approve_rsa: ["Approve RSA in Quest", "connecting"],
      connecting: ["Connecting", "connecting"],
      reconnecting: ["Reconnecting", "connecting"],
      api_connected_cast_error: [message, "error"],
      error: [message, "error"],
      stream_stopped: ["Quest ready — stream stopped", ""],
      ready: ["Quest ready — streaming is optional", ""],
      disconnected: [status.diagnostic_code === "disconnected" ? "Disconnected" : message, status.diagnostic_code === "disconnected" ? "" : "error"],
    };
    const [text, visualState] = map[status.state] || [message, ""];
    const connected = Boolean(status.connected);
    const streamActive = status.cast_state === "streaming" || status.state === "connected";
    this.gatewayStreaming = streamActive;
    const bridgeActive = Boolean(status.reverseConfigured) || Number(status.active_reverse_connections || 0) > 0 || status.state === "connected";
    this.#indicator(this.ui.usbState, connected ? (status.device_name || "CONNECTED") : (status.state === "approve_rsa" ? "APPROVE IN QUEST" : "NOT CONNECTED"), connected ? "good" : (visualState === "error" ? "error" : visualState === "connecting" ? "warn" : ""));
    this.#indicator(this.ui.videoState, streamActive ? "STREAMING" : (visualState === "connecting" ? "PREPARING" : "WAITING"), streamActive ? "good" : (visualState === "error" ? "error" : visualState === "connecting" ? "warn" : ""));
    this.#indicator(this.ui.bridgeState, bridgeActive ? "ACTIVE" : (visualState === "connecting" ? "CHECKING" : "WAITING"), bridgeActive ? "good" : (visualState === "error" ? "error" : visualState === "connecting" ? "warn" : ""));
    if (this.ui.fpsValue) this.ui.fpsValue.textContent = Number(status.fps || 0) > 0 ? String(Math.round(status.fps)) : "--";
    if (this.ui.droppedValue) this.ui.droppedValue.textContent = Number.isFinite(Number(status.dropped_frames)) ? String(status.dropped_frames) : "--";
    this.#status(text, visualState);
    this.#setStreamButton();
    if (!streamActive && status.state === "ready" && !this.frameRendered) {
      this.#showPreviewNote("Quest is connected for Visual Guide. Select Start Streaming whenever you want to share or record the headset view.");
    }
    if (status.diagnostic_code === "external_tool_conflict") this.log(message, "err");
  }

  #status(text, state) {
    // The embedded NAVIKA layout keeps its status inside the connection card.
    // These legacy top-bar elements are intentionally optional.
    if (this.ui.statusText) this.ui.statusText.textContent = text;
    if (this.ui.statusDot) this.ui.statusDot.className = `dot${state ? ` ${state}` : ""}`;
    if (this.ui.stageState) {
      this.ui.stageState.textContent = state === "connected" ? "LIVE" : state === "connecting" ? "CONNECTING" : state === "error" ? "ATTENTION" : "WAITING FOR QUEST";
    }
    document.dispatchEvent(new CustomEvent("quest-screen-cast:status", { detail: { text, state } }));
    if (window.parent !== window) window.parent.postMessage(
      { type: "navika-quest-screen-cast-status", text, state }, window.location.origin,
    );
  }

  #indicator(element, text, state = "") {
    if (!element) return;
    element.textContent = text;
    element.className = state;
  }

  #showPreviewNote(message) {
    this.ui.placeholder.textContent = message;
    this.ui.placeholder.style.display = "block";
  }

  #setStreamButton({ busy = false } = {}) {
    const button = this.ui.connectBtn;
    if (!button) return;
    button.disabled = busy;
    const localLive = this.streaming;
    button.textContent = localLive ? "STOP STREAMING" : (this.gatewayStreaming ? "CONNECT LIVE VIEW" : "START STREAMING");
    button.classList.toggle("streaming", localLive);
    button.setAttribute("aria-label", localLive ? "Stop Quest live streaming" : (this.gatewayStreaming ? "Connect this page to the Quest live stream" : "Start Quest live streaming"));
  }
}
