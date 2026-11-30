/* NCP/1 (NAVIKA Cast Protocol) framing — must match navika-cast-android transport/Ncp.java.
 *
 *   frame = u8 type | u32 length (big-endian) | payload[length]   (length ≤ 16 MiB)
 */

export const NCP = Object.freeze({
  PROTOCOL: 1,
  HELLO: 0x01, CONFIG: 0x02, KEY: 0x03, DELTA: 0x04, EVENT: 0x05, PONG: 0x06,
  AUTH: 0x81, KEYFRAME_REQ: 0x82, STOP: 0x83, PING: 0x84,
  MAX_PAYLOAD: 16 * 1024 * 1024,
});

export function encodeFrame(type, payload = Buffer.alloc(0)) {
  const body = Buffer.isBuffer(payload) ? payload : Buffer.from(payload);
  const head = Buffer.alloc(5);
  head[0] = type;
  head.writeUInt32BE(body.length, 1);
  return Buffer.concat([head, body]);
}

/** Incremental parser: feed TCP chunks of any size, get whole frames back. */
export class NcpParser {
  constructor() { this.chunks = []; this.length = 0; }

  /** @returns {{type: number, payload: Buffer}[]} */
  push(chunk) {
    this.chunks.push(chunk);
    this.length += chunk.length;
    const frames = [];
    while (this.length >= 5) {
      const head = this.#peek(5);
      const size = head.readUInt32BE(1);
      if (size > NCP.MAX_PAYLOAD) throw new Error(`NCP payload too large (${size} bytes)`);
      if (this.length < 5 + size) break;
      const frame = this.#take(5 + size);
      frames.push({ type: frame[0], payload: frame.subarray(5) });
    }
    return frames;
  }

  #peek(n) {
    if (this.chunks[0].length >= n) return this.chunks[0].subarray(0, n);
    return Buffer.concat(this.chunks).subarray(0, n);
  }

  #take(n) {
    const all = this.chunks.length === 1 ? this.chunks[0] : Buffer.concat(this.chunks);
    const frame = all.subarray(0, n);
    const rest = all.subarray(n);
    this.chunks = rest.length ? [rest] : [];
    this.length = rest.length;
    return frame;
  }
}

export function parseConfig(payload) {
  return {
    width: payload.readUInt16BE(0),
    height: payload.readUInt16BE(2),
    fps: payload.readUInt16BE(4),
    parameterSets: payload.subarray(6),
  };
}

export function parseVideo(payload) {
  return { ptsUs: Number(payload.readBigUInt64BE(0)), data: payload.subarray(8) };
}
