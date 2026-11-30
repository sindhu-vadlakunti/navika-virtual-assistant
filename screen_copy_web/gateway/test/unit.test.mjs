// Run: node --test "screen_copy_web/gateway/test/*.test.mjs"
import test from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { NCP, NcpParser, encodeFrame, parseVideo } from "../lib/ncp.mjs";
import { WsConnection, frame } from "../lib/ws.mjs";
import { StreamHub } from "../lib/stream-hub.mjs";
import { splitNals, annexBToAvcc } from "../lib/h264.mjs";

test("NCP parser reassembles frames split across arbitrary TCP chunks", () => {
  const video = Buffer.concat([Buffer.alloc(8), Buffer.from([0, 0, 0, 1, 0x65, 1, 2, 3])]);
  video.writeBigUInt64BE(123456n, 0);
  const wire = Buffer.concat([encodeFrame(NCP.HELLO, Buffer.from("{}")), encodeFrame(NCP.KEY, video), encodeFrame(NCP.PONG, Buffer.alloc(8))]);
  const parser = new NcpParser();
  const frames = [];
  for (let i = 0; i < wire.length; i += 3) frames.push(...parser.push(wire.subarray(i, i + 3)));
  assert.deepEqual(frames.map((f) => f.type), [NCP.HELLO, NCP.KEY, NCP.PONG]);
  assert.equal(parseVideo(frames[1].payload).ptsUs, 123456);
});

test("NCP parser rejects oversized payloads instead of buffering them", () => {
  const head = Buffer.alloc(5);
  head[0] = NCP.KEY;
  head.writeUInt32BE(NCP.MAX_PAYLOAD + 1, 1);
  assert.throws(() => new NcpParser().push(head), /too large/);
});

class FakeSocket extends EventEmitter {
  constructor() { super(); this.writes = []; this.writable = true; this.destroyed = false; this.writableLength = 0; }
  write(b) { this.writes.push(b); return true; }
  end(b) { if (b) this.writes.push(b); }
  destroy() { this.destroyed = true; }
}

test("WebSocket connection decodes masked client text and answers ping", () => {
  const socket = new FakeSocket();
  const texts = [];
  new WsConnection(socket, { onText: (t) => texts.push(t) });
  const payload = Buffer.from('{"type":"keyframe"}');
  const mask = Buffer.from([1, 2, 3, 4]);
  const masked = Buffer.from(payload.map((b, i) => b ^ mask[i & 3]));
  socket.emit("data", Buffer.concat([Buffer.from([0x81, 0x80 | payload.length]), mask, masked.subarray(0, 5)]));
  socket.emit("data", masked.subarray(5)); // split frame
  assert.deepEqual(texts, ['{"type":"keyframe"}']);
  socket.emit("data", Buffer.from([0x89, 0x80, 0, 0, 0, 0])); // ping
  assert.equal(socket.writes.at(-1)[0], 0x8a); // pong
  assert.deepEqual(frame(0x2, Buffer.alloc(200)).subarray(0, 4), Buffer.from([0x82, 126, 0, 200]));
});

function fakeViewer() {
  return { sent: [], texts: [], backlog: 0, sendBinary(b) { this.sent.push(b); }, sendText(t) { this.texts.push(t); } };
}

const SPS_PPS = Buffer.from([0, 0, 0, 1, 0x67, 0x42, 0, 0x1f, 0xe9, 0, 0, 0, 1, 0x68, 0xce, 0x3c, 0x80]);
const unit = (type) => Buffer.from([0, 0, 0, 1, type, 0xaa, 0xbb]);

test("stream hub: late viewer gets the cached GOP starting at a keyframe with SPS/PPS", () => {
  const hub = new StreamHub();
  hub.setConfig({ width: 1920, height: 1080, fps: 30, parameterSets: SPS_PPS });
  hub.push({ key: false, ptsUs: 0, data: unit(0x41) }); // before any key: not cached
  hub.push({ key: true, ptsUs: 1, data: unit(0x65) });
  hub.push({ key: false, ptsUs: 2, data: unit(0x41) });
  const viewer = fakeViewer();
  hub.addClient(viewer);
  assert.equal(viewer.sent.length, 2);
  assert.equal(viewer.sent[0][0], 1, "first message is a keyframe");
  assert.ok(splitNals(viewer.sent[0].subarray(9)).some((n) => n.type === 7), "keyframe carries SPS");
  assert.equal(JSON.parse(JSON.stringify(viewer.texts[0])).type, "video-config");
});

test("stream hub: a slow viewer skips to the next keyframe and never gets an orphan delta", () => {
  let requests = 0;
  const hub = new StreamHub({ backpressureBytes: 100, requestKeyframe: () => requests++ });
  hub.setConfig({ width: 1920, height: 1080, fps: 30, parameterSets: SPS_PPS });
  const fast = fakeViewer(), slow = fakeViewer();
  hub.addClient(fast); hub.addClient(slow);
  hub.push({ key: true, ptsUs: 0, data: unit(0x65) });
  slow.backlog = 1000; // browser stops reading
  hub.push({ key: false, ptsUs: 1, data: unit(0x41) });
  slow.backlog = 0;    // recovers
  hub.push({ key: false, ptsUs: 2, data: unit(0x41) });
  hub.push({ key: true, ptsUs: 3, data: unit(0x65) });
  assert.deepEqual(fast.sent.map((m) => m[0]), [1, 0, 0, 1]);
  assert.deepEqual(slow.sent.map((m) => m[0]), [1, 1], "slow viewer resumes only at the keyframe");
  assert.equal(requests, 1);
  assert.equal(hub.stats.dropped, 1);
});

test("Annex-B to MP4 sample drops parameter sets and length-prefixes NAL units", () => {
  const avcc = annexBToAvcc(Buffer.concat([SPS_PPS, unit(0x65)]));
  assert.deepEqual(avcc, Buffer.from([0, 0, 0, 3, 0x65, 0xaa, 0xbb]));
});

// ---- App installation (lib/app-install.mjs) against a scripted fake adb.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { AppInstaller } from "../lib/app-install.mjs";

function fakeAdb(installReplies, { installed = null } = {}) {
  const calls = [];
  let app = installed;
  const reply = (stdout = "", code = 0) => Promise.resolve({ code, stdout, stderr: "" });
  return {
    calls,
    run(serial, args) { calls.push(args.join(" ")); return reply(); },
    shell(serial, command) {
      calls.push(command);
      if (command.startsWith("pm path")) return reply(app ? "package:/data/app/x/base.apk\n" : "");
      if (command.startsWith("dumpsys package")) return reply(app ? `versionCode=${app.code} minSdk=32\n versionName=${app.name}\n lastUpdateTime=2026-11-03 10:00:00\n` : "");
      if (command.startsWith("sha256sum /data/local/tmp")) return reply("ab".repeat(32) + "  /data/local/tmp/navika-app-install.apk\n");
      if (command.startsWith("sha256sum")) return reply("cd".repeat(32) + "  base.apk\n");
      if (command.startsWith("df")) return reply("Filesystem 1K-blocks Used Available Use% Mounted\n/dev/x 100 1 104857600 1% /data\n");
      if (command.startsWith("pm install")) { const next = installReplies.shift(); if (/Success/.test(next)) app = { code: 3, name: "0.3" }; return reply(next); }
      if (command.startsWith("pm uninstall")) { app = null; return reply("Success"); }
      return reply();
    },
  };
}

async function runInstall(adb, options = {}) {
  const apk = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "navika-app-")), "app.apk");
  fs.writeFileSync(apk, Buffer.alloc(1024));
  const installer = new AppInstaller({ adb, ensureSerial: async () => ({ serial: "Q1", name: "Quest 3S" }) });
  installer.start({ apkPath: apk, packageName: "com.example.app", sha256: "ab".repeat(32), ...options });
  while (installer.busy) await new Promise((resolve) => setTimeout(resolve, 20));
  return installer.status();
}

test("app install: upgrades, reports the new version and removes the temp copy", async () => {
  const adb = fakeAdb(["Success"], { installed: { code: 2, name: "0.2" } });
  const job = await runInstall(adb);
  assert.equal(job.state, "done");
  assert.equal(job.previous.version_code, 2);
  assert.equal(job.installed.version_name, "0.3");
  assert.equal(job.bytes_sent, job.bytes_total);
  assert.ok(adb.calls.at(-1).startsWith("rm -f /data/local/tmp/"));
});

test("app install: a signature mismatch fails unless replace was confirmed", async () => {
  const refused = await runInstall(fakeAdb(["Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match]"], { installed: { code: 2, name: "0.2" } }));
  assert.equal(refused.state, "failed");
  assert.equal(refused.code, "signature_mismatch");
  const adb = fakeAdb(["Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]", "Success"], { installed: { code: 2, name: "0.2" } });
  const replaced = await runInstall(adb, { replace: true });
  assert.equal(replaced.state, "done");
  assert.ok(adb.calls.includes("pm uninstall com.example.app"));
});

test("app install: a corrupted copy is never installed", async () => {
  const adb = fakeAdb(["Success"]);
  const job = await runInstall(adb, { sha256: "ef".repeat(32) });
  assert.equal(job.code, "copy_corrupt");
  assert.ok(!adb.calls.some((call) => call.startsWith("pm install")));
});
