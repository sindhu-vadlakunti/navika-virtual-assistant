/* Minimal RFC 6455 server side for the local viewer (no dependency).
 *
 * Unlike the legacy gateway's send-only helper, this parses client frames, so the viewer can
 * ask for a keyframe and report decode stats, and close/ping are answered properly.
 */
import crypto from "node:crypto";

const GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";

export function frame(opcode, payload) {
  const body = Buffer.isBuffer(payload) ? payload : Buffer.from(payload);
  let head;
  if (body.length < 126) head = Buffer.from([0x80 | opcode, body.length]);
  else if (body.length <= 0xffff) head = Buffer.from([0x80 | opcode, 126, body.length >> 8, body.length & 0xff]);
  else { head = Buffer.alloc(10); head[0] = 0x80 | opcode; head[1] = 127; head.writeBigUInt64BE(BigInt(body.length), 2); }
  return Buffer.concat([head, body]);
}

export class WsConnection {
  /** @param {import("node:net").Socket} socket */
  constructor(socket, { onText = () => {}, onClose = () => {} } = {}) {
    this.socket = socket;
    this.onText = onText;
    this.onClose = onClose;
    this.buffer = Buffer.alloc(0);
    this.closed = false;
    socket.on("data", (chunk) => this.#receive(chunk));
    socket.on("close", () => this.#closed());
    socket.on("error", () => this.#closed());
  }

  get backlog() { return this.socket.writableLength; }

  sendText(value) { this.#write(frame(0x1, typeof value === "string" ? value : JSON.stringify(value))); }
  sendBinary(buf) { this.#write(frame(0x2, buf)); }

  close() {
    if (this.closed) return;
    try { this.socket.end(frame(0x8, Buffer.alloc(0))); } catch {}
    this.#closed();
  }

  #write(buf) {
    if (!this.closed && !this.socket.destroyed && this.socket.writable) this.socket.write(buf);
  }

  #closed() {
    if (this.closed) return;
    this.closed = true;
    try { this.socket.destroy(); } catch {}
    this.onClose(this);
  }

  #receive(chunk) {
    this.buffer = Buffer.concat([this.buffer, chunk]);
    while (this.buffer.length >= 2) {
      const b0 = this.buffer[0], b1 = this.buffer[1];
      let len = b1 & 0x7f, at = 2;
      if (len === 126) { if (this.buffer.length < 4) return; len = this.buffer.readUInt16BE(2); at = 4; }
      else if (len === 127) { if (this.buffer.length < 10) return; len = Number(this.buffer.readBigUInt64BE(2)); at = 10; }
      if (len > 1024 * 1024) { this.close(); return; } // viewers only send small control messages
      const masked = Boolean(b1 & 0x80);
      const total = at + (masked ? 4 : 0) + len;
      if (this.buffer.length < total) return;
      const payload = Buffer.from(this.buffer.subarray(at + (masked ? 4 : 0), total));
      if (masked) {
        const mask = this.buffer.subarray(at, at + 4);
        for (let i = 0; i < payload.length; i++) payload[i] ^= mask[i & 3];
      }
      this.buffer = this.buffer.subarray(total);
      const opcode = b0 & 0x0f;
      if (opcode === 0x1) this.onText(payload.toString("utf8"));
      else if (opcode === 0x8) { this.close(); return; }
      else if (opcode === 0x9) this.#write(frame(0xa, payload));
    }
  }
}

/** Completes the HTTP upgrade; returns a WsConnection or null when the request is not acceptable. */
export function acceptUpgrade(request, socket, allowedOrigins, handlers) {
  const key = request.headers["sec-websocket-key"];
  if (!key || !allowedOrigins.has(request.headers.origin || "")) { socket.destroy(); return null; }
  const accept = crypto.createHash("sha1").update(key + GUID).digest("base64");
  socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`);
  socket.setNoDelay(true);
  return new WsConnection(socket, handlers);
}
