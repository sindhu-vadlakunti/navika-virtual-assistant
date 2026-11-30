/**
 * WebCodecs H.264 decoder for the NAVIKA Cast stream.
 *
 * The gateway sends the codec string (from the headset's real SPS) and Annex-B access units
 * whose keyframes always carry SPS/PPS, so no description/avcC is needed. On overload or a
 * decoder error it drops to the next keyframe and asks for one; it never decodes a delta whose
 * reference was dropped, so the picture never smears.
 */
export class H264Decoder {
  /** @param {{renderer: import("./video-renderer.js").VideoRenderer, requestKeyframe: () => void, onError?: (e: unknown) => void, maxQueue?: number}} options */
  constructor({ renderer, requestKeyframe, onError = () => {}, maxQueue = 6 }) {
    this.renderer = renderer;
    this.requestKeyframe = requestKeyframe;
    this.onError = onError;
    this.maxQueue = maxQueue;
    this.config = null;
    this.needKey = true;
    this.closed = false;
    this.stats = { decoded: 0, dropped: 0, errors: 0 };
    this.#create();
  }

  async configure({ codec, width, height }) {
    this.config = { codec, codedWidth: width, codedHeight: height, optimizeForLatency: true, hardwareAcceleration: "prefer-hardware" };
    try {
      const support = await VideoDecoder.isConfigSupported(this.config);
      if (!support.supported) this.config.hardwareAcceleration = "no-preference";
    } catch { this.config.hardwareAcceleration = "no-preference"; }
    this.#reset();
  }

  /** @param {{key: boolean, pts: number, data: Uint8Array}} unit */
  decode(unit) {
    if (this.closed || !this.config) return;
    if (this.needKey) {
      if (!unit.key) { this.stats.dropped++; return; }
      if (this.decoder.state !== "configured") this.#reset();
      this.needKey = false;
      this.renderer.resume();
    } else if (this.decoder.decodeQueueSize >= this.maxQueue) {
      // This browser is behind: skip to the next keyframe instead of building latency.
      this.stats.dropped++;
      this.needKey = true;
      this.requestKeyframe();
      return;
    }
    try {
      this.decoder.decode(new EncodedVideoChunk({ type: unit.key ? "key" : "delta", timestamp: unit.pts, data: unit.data }));
      this.stats.decoded++;
    } catch (error) { this.#fail(error); }
  }

  dispose() {
    this.closed = true;
    this.renderer.suspend();
    try { if (this.decoder.state !== "closed") this.decoder.close(); } catch {}
  }

  #create() {
    this.decoder = new VideoDecoder({
      output: (frame) => { if (this.closed) frame.close(); else this.renderer.offer(frame); },
      error: (error) => this.#fail(error),
    });
  }

  #reset() {
    if (this.decoder.state === "closed") this.#create();
    else if (this.decoder.state === "configured") this.decoder.reset();
    this.decoder.configure(this.config);
    this.needKey = true;
  }

  #fail(error) {
    if (this.closed) return;
    this.stats.errors++;
    this.onError(error);
    this.renderer.suspend();
    try { if (this.decoder.state !== "closed") this.decoder.close(); } catch {}
    this.#create(); // a VideoDecoder error is terminal: build a new one and restart at a keyframe
    if (this.config) this.decoder.configure(this.config);
    this.needKey = true;
    this.requestKeyframe();
  }
}
