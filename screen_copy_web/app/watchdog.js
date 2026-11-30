/** A health watchdog; it observes packet/frame progress and never samples GPU pixels. */
export class StreamWatchdog {
  /** @param {{onStall: () => void, onStatus: (text: string) => void, thresholdMs: number}} options */
  constructor({ onStall, onStatus, thresholdMs }) { this.onStall = onStall; this.onStatus = onStatus; this.thresholdMs = thresholdMs; this.lastPacketAt = 0; this.lastFrameAt = 0; this.timer = 0; this.cooldownUntil = 0; }
  packetReceived() { this.lastPacketAt = performance.now(); }
  frameRendered() { this.lastFrameAt = performance.now(); }
  start() { this.stop(); this.lastPacketAt = performance.now(); this.lastFrameAt = performance.now(); this.onStatus("Auto-recovery: monitoring stream health"); this.timer = setInterval(() => this.#check(), 1_000); }
  stop() { if (this.timer) clearInterval(this.timer); this.timer = 0; this.onStatus("Auto-recovery: idle"); }
  #check() {
    const now = performance.now();
    if (this.lastPacketAt > this.lastFrameAt && now - this.lastFrameAt > this.thresholdMs && now >= this.cooldownUntil) {
      this.cooldownUntil = now + this.thresholdMs;
      this.onStatus("Auto-recovery: requesting keyframe…");
      this.onStall();
      setTimeout(() => this.onStatus("Auto-recovery: monitoring stream health"), 0);
    }
  }
}
