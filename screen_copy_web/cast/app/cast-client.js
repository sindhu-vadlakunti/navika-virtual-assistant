import { VideoRenderer } from "./video-renderer.js?v=navika-cast-1";
import { H264Decoder } from "./h264-decoder.js?v=navika-cast-1";

// Match the page hostname so the HttpOnly session cookie reaches the gateway.
const gatewaySocketUrl = (status) => `ws://${window.location.hostname}:${Number(status?.gateway_port) || 8765}/v1/navika-cast`;
const LIVE_STATES = new Set(["connecting", "streaming", "reconnecting"]);

/**
 * Browser side of NAVIKA Cast: control via FastAPI (/quest/*), video via the local gateway's
 * WebSocket. The browser never touches USB/ADB and never crops the picture.
 */
export class CastClient extends EventTarget {
  constructor({ stage }) {
    super();
    this.stage = stage;
    this.status = null;
    this.ws = null;
    this.decoder = null;
    this.renderer = null;
    this.frameShown = false;
    this.pollTimer = null;
  }

  get cast() { return this.status?.navika_cast || {}; }
  get castState() { return this.cast.cast_state || "stopped"; }
  get live() { return this.frameShown && this.ws?.readyState === WebSocket.OPEN; }

  startPolling() {
    const poll = async () => {
      await this.refresh();
      const busy = this.castState !== "stopped" && this.castState !== "error" && this.castState !== "streaming";
      this.pollTimer = setTimeout(poll, busy ? 1000 : 2000);
    };
    void poll();
  }

  async refresh() {
    try {
      const response = await fetch("/quest/status", { cache: "no-store" });
      if (response.ok) this.#apply(await response.json());
    } catch {
      this.#apply({ gateway_running: false, diagnostic_code: "gateway_unavailable", diagnostic_message: "The NAVIKA Quest Gateway is not responding." });
    }
  }

  async connect() { return this.#post("/quest/connect").then((s) => Boolean(s?.connected)); }

  async startCast() {
    const status = await this.#post("/quest/start-cast", { mode: "widescreen" });
    this.#ensureSocket();
    return status;
  }

  async stopCast() {
    const status = await this.#post("/quest/stop-cast");
    this.#closeViewer();
    return status;
  }

  async #post(url, body) {
    const response = await fetch(url, {
      method: "POST",
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = data.detail || {};
      throw Object.assign(new Error(detail.message || "Request failed"), { code: detail.code || "request_failed" });
    }
    this.#apply(data);
    return data;
  }

  #apply(status) {
    this.status = status;
    if (LIVE_STATES.has(this.castState)) this.#ensureSocket();
    else if (this.ws && this.castState !== "stopping") this.#closeViewer();
    this.dispatchEvent(new CustomEvent("status", { detail: status }));
  }

  // ---------------------------------------------------------------- video

  #ensureSocket() {
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) return;
    const ws = new WebSocket(gatewaySocketUrl(this.status));
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onmessage = (event) => {
      if (typeof event.data === "string") return this.#onText(JSON.parse(event.data));
      const bytes = new Uint8Array(event.data);
      if (bytes.length < 10 || !this.decoder) return;
      const pts = Number(new DataView(event.data).getBigUint64(1));
      this.decoder.decode({ key: bytes[0] === 1, pts, data: bytes.subarray(9) });
    };
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.ws = null;
      this.#setShown(false);
      // Reattach while the cast is still meant to be live (e.g. gateway restart).
      if (LIVE_STATES.has(this.castState)) setTimeout(() => this.#ensureSocket(), 1000);
    };
  }

  #onText(message) {
    if (message.type === "video-config") {
      this.#ensureDecoder();
      void this.decoder.configure(message);
      this.dispatchEvent(new CustomEvent("video-config", { detail: message }));
    } else if (message.type === "status" || message.type === "ended") {
      void this.refresh();
    }
  }

  #ensureDecoder() {
    if (this.decoder) return;
    this.renderer = new VideoRenderer({
      mode: "auto",
      minimumDimension: 64,
      onCanvasChanged: (canvas) => { this.stage.querySelector("canvas")?.remove(); this.stage.prepend(canvas); },
      onFrameRendered: () => this.#setShown(true),
      onFailure: () => this.#setShown(false),
    });
    this.decoder = new H264Decoder({
      renderer: this.renderer,
      requestKeyframe: () => { if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "keyframe" })); },
    });
  }

  #setShown(shown) {
    if (this.frameShown === shown) return;
    this.frameShown = shown;
    this.dispatchEvent(new CustomEvent("live", { detail: shown }));
  }

  #closeViewer() {
    const ws = this.ws;
    this.ws = null;
    try { ws?.close(); } catch {}
    try { this.decoder?.dispose(); } catch {}
    try { this.renderer?.dispose(); } catch {}
    this.decoder = this.renderer = null;
    this.stage.querySelector("canvas")?.remove();
    this.#setShown(false);
  }

  get decodeStats() { return this.decoder?.stats || null; }
}
