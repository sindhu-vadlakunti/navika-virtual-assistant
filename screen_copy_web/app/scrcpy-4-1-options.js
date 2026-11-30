import {
  AdbScrcpyOptions3_3_3,
  BufferedReadableStream,
  TransformStream,
} from "../cast-dependencies.js";

const SESSION_FLAG = 0x8000_0000;
const CONFIG_FLAG = 1n << 62n;
const KEYFRAME_FLAG = 1n << 61n;
const PTS_MASK = (1n << 61n) - 1n;

/**
 * Minimal Scrcpy 4.1 protocol adapter for the mirror-only browser client.
 *
 * Tango ADB 2.3.2 stops at Scrcpy 3.3.3. Scrcpy 4.1 changes the video stream
 * header and adds session packets, but retains the ADB socket topology and the
 * H.264 elementary stream. This adapter deliberately inherits the proven ADB
 * connection/control implementation and replaces only that changed wire layer.
 */
export class AdbScrcpyOptions4_1 extends AdbScrcpyOptions3_3_3 {
  constructor(init) {
    super(init, { version: "4.1" });
    this.sessionSize = undefined;
  }

  async parseVideoStreamMetadata(stream) {
    const buffered = new BufferedReadableStream(stream);
    let deviceName;
    if (this.value.sendDeviceMeta) {
      const bytes = await buffered.readExactly(64);
      deviceName = new TextDecoder().decode(bytes).replace(/\0+$/, "");
    }
    // 4.1 sends only the codec id here. Width and height are delivered in a
    // following session packet so a capture reset can change them safely.
    const codecBytes = await buffered.readExactly(4);
    const codec = new DataView(codecBytes.buffer, codecBytes.byteOffset, 4).getUint32(0);
    return { metadata: { deviceName, codec }, stream: buffered.release() };
  }

  createMediaStreamTransformer() {
    let pending = new Uint8Array(0);
    return new TransformStream({
      transform: (chunk, controller) => {
        if (pending.byteLength) {
          const merged = new Uint8Array(pending.byteLength + chunk.byteLength);
          merged.set(pending);
          merged.set(chunk, pending.byteLength);
          pending = merged;
        } else {
          pending = chunk;
        }

        while (pending.byteLength >= 12) {
          const view = new DataView(pending.buffer, pending.byteOffset, pending.byteLength);
          const firstWord = view.getUint32(0);
          if ((firstWord & SESSION_FLAG) !== 0) {
            this.sessionSize = { width: view.getUint32(4), height: view.getUint32(8), clientResize: (firstWord & 1) !== 0 };
            pending = pending.slice(12);
            continue;
          }

          const ptsAndFlags = view.getBigUint64(0);
          const byteLength = view.getUint32(8);
          const packetLength = 12 + byteLength;
          if (pending.byteLength < packetLength) break;
          const data = pending.slice(12, packetLength);
          pending = pending.slice(packetLength);
          if ((ptsAndFlags & CONFIG_FLAG) !== 0n) {
            controller.enqueue({ type: "configuration", data });
          } else {
            controller.enqueue({
              type: "data",
              keyframe: (ptsAndFlags & KEYFRAME_FLAG) !== 0n,
              pts: ptsAndFlags & PTS_MASK,
              data,
            });
          }
        }
      },
      flush: () => {
        if (pending.byteLength) throw new Error("Scrcpy 4.1 stream ended with a truncated packet");
      },
    });
  }
}
