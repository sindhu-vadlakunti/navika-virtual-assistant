import { ScrcpyVideoCodecId, WritableStream, h264ParseConfiguration } from "../cast-dependencies.js";

/**
 * H.264 WebCodecs adapter for ScrcpyMediaStreamPacket. Packet intake is
 * deliberately bounded: after overload only the next keyframe is accepted.
 */
export class ScrcpyVideoDecoder {
  /** @param {{codec: number, renderer: import('./video-renderer.js').VideoRenderer, maxQueue?: number, onSizeChanged?: (width: number, height: number) => void, onPacketReceived?: () => void, onBackpressure?: () => void, onRecoveryNeeded?: (reason: string) => void, onError?: (error: unknown) => void}} options */
  constructor({ codec, renderer, maxQueue = 2, onSizeChanged = () => {}, onPacketReceived = () => {}, onBackpressure = () => {}, onRecoveryNeeded = () => {}, onError = () => {} }) {
    if (codec !== ScrcpyVideoCodecId.H264) throw new Error("This production path currently supports the Quest H.264 stream only.");
    this.renderer = renderer;
    this.maxQueue = maxQueue;
    this.onSizeChanged = onSizeChanged;
    this.onPacketReceived = onPacketReceived;
    this.onBackpressure = onBackpressure;
    this.onRecoveryNeeded = onRecoveryNeeded;
    this.onError = onError;
    this.config = null;
    this.awaitKeyframe = true;
    this.closed = false;
    this.recovering = false;
    this.timestamp = 0;
    this.stats = { packets: 0, decoded: 0, droppedPackets: 0, resets: 0, errors: 0 };
    this.#createDecoder();
    this.writable = new WritableStream({ write: (packet) => this.write(packet) });
  }

  /** @param {{type: "configuration" | string, data: Uint8Array, keyframe?: boolean}} packet */
  write(packet) {
    if (this.closed) return;
    this.stats.packets++;
    this.onPacketReceived();
    try {
      if (packet.type === "configuration") return this.#setConfiguration(packet.data);
      if (!this.config) return this.#dropPacket("frame before SPS/PPS");
      const isKeyframe = packet.keyframe !== false;
      if (this.awaitKeyframe) {
        // Older Scrcpy metadata did not label frames. The first frame after
        // configuration is defined to be a keyframe in that protocol variant.
        if (!isKeyframe) return this.#dropPacket("waiting for keyframe");
        this.#startAtKeyframe(packet);
        return;
      }
      if (this.decoder.decodeQueueSize >= this.maxQueue) {
        this.awaitKeyframe = true;
        this.#dropPacket("decoder backpressure");
        // This is normal overload handling, not a server failure. Requesting
        // resetVideo() here creates a new Quest capture session and is known
        // to aggravate Horizon UI display changes. Resume at the next natural
        // keyframe instead.
        this.onBackpressure();
        return;
      }
      if (isKeyframe && this.decoder.decodeQueueSize) {
        this.#startAtKeyframe(packet);
        return;
      }
      this.#decode(packet, isKeyframe ? "key" : "delta", packet.data);
    } catch (error) { this.#fatal(error); }
  }

  dispose() {
    this.closed = true;
    this.renderer.suspend();
    if (this.decoder?.state !== "closed") this.decoder.close();
  }

  #setConfiguration(data) {
    const parsed = h264ParseConfiguration(data);
    const codec = `avc1.${hex(parsed.profileIndex)}${hex(parsed.constraintSet)}${hex(parsed.levelIndex)}`;
    this.config = { raw: data.slice(), codec, width: parsed.croppedWidth, height: parsed.croppedHeight };
    // An SPS/PPS change invalidates reference frames. Do not display output
    // until a keyframe decoded against this exact configuration arrives.
    this.awaitKeyframe = true;
    this.renderer.suspend();
  }

  #startAtKeyframe(packet) {
    this.recovering = true;
    this.renderer.suspend();
    const needsReset = this.decoder.state === "configured";
    if (needsReset) this.decoder.reset();
    this.decoder.configure({ codec: this.config.codec, optimizeForLatency: true, hardwareAcceleration: "prefer-hardware" });
    this.timestamp = 0;
    const combined = new Uint8Array(this.config.raw.length + packet.data.length);
    combined.set(this.config.raw); combined.set(packet.data, this.config.raw.length);
    this.awaitKeyframe = false;
    if (needsReset) this.stats.resets++;
    this.onSizeChanged(this.config.width, this.config.height);
    this.#decode(packet, "key", combined);
    this.renderer.resume();
    this.recovering = false;
  }

  #decode(packet, type, data) {
    const timestamp = Number.isFinite(packet.pts)
      ? packet.pts
      : (typeof packet.pts === "bigint" ? Number(packet.pts) : this.timestamp++);
    this.decoder.decode(new EncodedVideoChunk({ type, timestamp, data }));
    this.stats.decoded++;
  }
  #dropPacket(_reason) { this.stats.droppedPackets++; }
  #createDecoder() {
    this.decoder = new VideoDecoder({
      output: (frame) => { if (this.closed) frame.close(); else this.renderer.offer(frame); },
      error: (error) => this.#fatal(error),
    });
  }
  #fatal(error) {
    if (this.closed) return;
    this.stats.errors++;
    this.awaitKeyframe = true;
    this.recovering = true;
    this.renderer.suspend();
    try { if (this.decoder.state !== "closed") this.decoder.close(); } catch {}
    this.#createDecoder(); // A VideoDecoder error is terminal; this is the only recreation path.
    this.recovering = false;
    this.onError(error);
    this.onRecoveryNeeded("WebCodecs decoder error; requesting a keyframe");
  }
}

function hex(value) { return Number(value).toString(16).padStart(2, "0"); }
