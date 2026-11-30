/* PC side of NCP/1: connects to the cast app through the `adb forward` port.
 *
 * `adb forward` accepts a TCP connection even when nothing listens on the headset yet and
 * then closes it, so "closed before HELLO" means "cast app not ready" (e.g. the wearer has not
 * answered the consent prompt) and the caller simply retries.
 */
import net from "node:net";
import { EventEmitter } from "node:events";
import { NCP, NcpParser, encodeFrame, parseConfig, parseVideo } from "./ncp.mjs";

export class NcpClient extends EventEmitter {
  constructor({ host = "127.0.0.1", port, token, pingIntervalMs = 2000, deviceLostMs = 5000 }) {
    super();
    Object.assign(this, { host, port, token, pingIntervalMs, deviceLostMs });
    this.parser = new NcpParser();
    this.helloSeen = false;
    this.lastDataAt = 0;
    this.closed = false;
  }

  connect() {
    const socket = net.connect({ host: this.host, port: this.port });
    this.socket = socket;
    socket.setNoDelay(true);
    socket.on("connect", () => {
      this.lastDataAt = Date.now();
      socket.write(encodeFrame(NCP.AUTH, Buffer.from(this.token, "utf8")));
      this.pingTimer = setInterval(() => this.#tick(), this.pingIntervalMs);
    });
    socket.on("data", (chunk) => this.#receive(chunk));
    socket.on("error", (error) => { this.lastError = error.message; });
    socket.on("close", () => this.#finish());
  }

  keyframe() { this.#send(NCP.KEYFRAME_REQ); }
  stop() { this.#send(NCP.STOP); }

  destroy() {
    try { this.socket?.destroy(); } catch {}
    this.#finish();
  }

  #send(type, payload) {
    if (!this.closed && this.socket?.writable) this.socket.write(encodeFrame(type, payload));
  }

  #tick() {
    if (Date.now() - this.lastDataAt > this.deviceLostMs) {
      this.lostByTimeout = true;
      this.destroy();
      return;
    }
    const nonce = Buffer.alloc(8);
    nonce.writeBigUInt64BE(BigInt(Date.now()));
    this.#send(NCP.PING, nonce);
  }

  #receive(chunk) {
    this.lastDataAt = Date.now();
    let frames;
    try { frames = this.parser.push(chunk); } catch (error) {
      this.lastError = error.message;
      this.destroy();
      return;
    }
    for (const { type, payload } of frames) {
      switch (type) {
        case NCP.HELLO: {
          let hello = {};
          try { hello = JSON.parse(payload.toString("utf8")); } catch {}
          this.helloSeen = true;
          this.emit("hello", hello);
          break;
        }
        case NCP.CONFIG: this.emit("config", parseConfig(payload)); break;
        case NCP.KEY: this.emit("frame", { key: true, ...parseVideo(payload) }); break;
        case NCP.DELTA: this.emit("frame", { key: false, ...parseVideo(payload) }); break;
        case NCP.EVENT: {
          let event = {};
          try { event = JSON.parse(payload.toString("utf8")); } catch {}
          this.emit("event", event);
          break;
        }
        default: break; // PONG or a future message type: liveness already updated
      }
    }
  }

  #finish() {
    if (this.closed) return;
    this.closed = true;
    clearInterval(this.pingTimer);
    this.emit("close", { helloSeen: this.helloSeen, lostByTimeout: Boolean(this.lostByTimeout), error: this.lastError || "" });
  }
}
