/* Fans the Quest's H.264 stream out to local viewers.
 *
 * - Caches SPS/PPS and the current GOP, so a viewer that joins (or a page refresh) gets a
 *   decodable picture immediately instead of waiting for the next keyframe.
 * - Every keyframe sent to a viewer carries SPS/PPS, so a viewer can always restart there.
 * - A slow viewer never receives a delta after a dropped frame (that was the legacy
 *   gateway's corruption bug): it skips to the next keyframe and one is requested upstream.
 *
 * Viewer wire format: text JSON {type:"video-config",...}/{type:"status",...};
 * binary [u8 1=key|0=delta][u64 ptsUs][Annex-B access unit].
 */
import { containsNal, NAL, parameterSets, parseSps, codecString } from "./h264.mjs";

export class StreamHub {
  constructor({ maxGopFrames = 90, maxGopBytes = 8 * 1024 * 1024, backpressureBytes = 2 * 1024 * 1024,
    requestKeyframe = () => {}, keyframeIntervalMs = 1000 } = {}) {
    this.maxGopFrames = maxGopFrames;
    this.maxGopBytes = maxGopBytes;
    this.backpressureBytes = backpressureBytes;
    this.requestKeyframe = requestKeyframe;
    this.keyframeIntervalMs = keyframeIntervalMs;
    this.clients = new Map(); // WsConnection -> {needKey}
    this.config = null;       // {codec, width, height, fps, parameterSets}
    this.gop = [];
    this.gopBytes = 0;
    this.gopValid = false;
    this.lastKeyRequestAt = 0;
    this.listeners = new Set();
    this.stats = { frames: 0, keyFrames: 0, dropped: 0, fps: 0, windowAt: Date.now(), windowFrames: 0, lastFrameAt: 0 };
  }

  /** Subscribe to every frame (used by the recorder). Returns an unsubscribe function. */
  subscribe(fn) { this.listeners.add(fn); return () => this.listeners.delete(fn); }

  setConfig({ width, height, fps, parameterSets: sets }) {
    const { sps } = parameterSets(sets);
    let codec = "avc1.640028", actual = { width, height };
    if (sps.length) {
      try {
        const info = parseSps(sps[0]);
        codec = codecString(info);
        actual = { width: info.width, height: info.height };
      } catch {}
    }
    this.config = { codec, width: actual.width, height: actual.height, fps, parameterSets: Buffer.from(sets) };
    this.gop = []; this.gopBytes = 0; this.gopValid = false;
    for (const [ws, client] of this.clients) { client.needKey = true; this.#sendConfig(ws); }
  }

  push({ key, ptsUs, data }) {
    if (!this.config) return;
    let payload = data;
    if (key && !containsNal(data, NAL.SPS)) payload = Buffer.concat([this.config.parameterSets, data]);
    const message = Buffer.alloc(9 + payload.length);
    message[0] = key ? 1 : 0;
    message.writeBigUInt64BE(BigInt(Math.max(0, Math.round(ptsUs))), 1);
    payload.copy(message, 9);

    if (key) { this.gop = [message]; this.gopBytes = message.length; this.gopValid = true; }
    else if (this.gopValid) {
      this.gop.push(message); this.gopBytes += message.length;
      if (this.gop.length > this.maxGopFrames || this.gopBytes > this.maxGopBytes) { this.gop = []; this.gopValid = false; }
    }

    for (const [ws, client] of this.clients) {
      if (client.needKey && !key) continue;
      if (ws.backlog > this.backpressureBytes) {
        client.needKey = true;
        this.stats.dropped++;
        this.#askForKeyframe();
        continue;
      }
      client.needKey = false;
      ws.sendBinary(message);
    }

    const frame = { key, ptsUs, data: payload, parameterSets: this.config.parameterSets };
    for (const fn of this.listeners) { try { fn(frame); } catch {} }
    this.#count(key);
  }

  addClient(ws) {
    const client = { needKey: true };
    this.clients.set(ws, client);
    if (!this.config) return;
    this.#sendConfig(ws);
    if (this.gopValid && this.gop.length) {
      for (const message of this.gop) ws.sendBinary(message);
      client.needKey = false;
    } else this.#askForKeyframe();
  }

  removeClient(ws) { this.clients.delete(ws); }

  /** Latest GOP for screenshots: repeated [u8 key][u64 ptsUs][u32 len][Annex-B]. */
  snapshot() {
    if (!this.gopValid || !this.gop.length) return null;
    return Buffer.concat(this.gop.map((m) => {
      const head = Buffer.alloc(13);
      head[0] = m[0];
      m.copy(head, 1, 1, 9);
      head.writeUInt32BE(m.length - 9, 9);
      return Buffer.concat([head, m.subarray(9)]);
    }));
  }

  broadcastText(value) { for (const ws of this.clients.keys()) ws.sendText(value); }

  reset() {
    this.config = null; this.gop = []; this.gopBytes = 0; this.gopValid = false;
    this.stats.fps = 0; this.stats.windowFrames = 0;
  }

  get viewerCount() { return this.clients.size; }

  #sendConfig(ws) {
    const { codec, width, height, fps } = this.config;
    ws.sendText({ type: "video-config", codec, width, height, fps });
  }

  #askForKeyframe() {
    const now = Date.now();
    if (now - this.lastKeyRequestAt < this.keyframeIntervalMs) return;
    this.lastKeyRequestAt = now;
    this.requestKeyframe();
  }

  #count(key) {
    const s = this.stats, now = Date.now();
    s.frames++; if (key) s.keyFrames++; s.windowFrames++; s.lastFrameAt = now;
    if (now - s.windowAt >= 1000) {
      s.fps = Math.round(s.windowFrames * 10000 / (now - s.windowAt)) / 10;
      s.windowFrames = 0; s.windowAt = now;
    }
  }
}
