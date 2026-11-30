/* NAVIKA Cast settings. Each value can be overridden with the environment variable shown;
 * the comment says why the default is what it is. */
import path from "node:path";
import { fileURLToPath } from "node:url";

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
const num = (name, fallback) => {
  const value = Number(process.env[name]);
  return Number.isFinite(value) && value > 0 ? value : fallback;
};

export const CAST = Object.freeze({
  packageName: "com.navika.cast",
  consentActivity: "com.navika.cast/.ConsentActivity",
  // NCP/1 server on the headset's loopback, and the PC end of `adb forward` (USB only).
  devicePort: num("NAVIKA_CAST_DEVICE_PORT", 47800),
  localPort: num("NAVIKA_CAST_LOCAL_PORT", 47810),
  // Targets, not guarantees: the headset reports what it really encodes (HELLO + SPS).
  // 1920x1080@30 and 12 Mbps were measured clean on Quest 3S (docs/QUEST_CASTING_AUDIT.md §6).
  target: Object.freeze({
    width: num("NAVIKA_CAST_WIDTH", 1920),
    height: num("NAVIKA_CAST_HEIGHT", 1080),
    fps: num("NAVIKA_CAST_FPS", 30),
    bitrate: num("NAVIKA_CAST_BITRATE", 12_000_000),
    gopSeconds: num("NAVIKA_CAST_GOP_S", 1),
  }),
  // The wearer may first have to put the headset on to answer the screen-sharing prompt;
  // an unanswered prompt waits forever on the headset (seen in G1 session B).
  consentTimeoutMs: num("NAVIKA_CAST_CONSENT_TIMEOUT_S", 90) * 1000,
  // How long the headset keeps capturing with no PC attached (cable re-plug, gateway restart)
  // before it stops itself. The gateway keeps trying to reattach for slightly less.
  graceSeconds: num("NAVIKA_CAST_GRACE_S", 60),
  // Ping every 2 s; no bytes for 5 s (two missed pings plus jitter) = headset lost.
  pingIntervalMs: num("NAVIKA_CAST_PING_MS", 2000),
  deviceLostMs: num("NAVIKA_CAST_DEVICE_LOST_MS", 5000),
  // The headset drops a silent PC connection after this long (passed to the app).
  clientDeadSeconds: num("NAVIKA_CAST_CLIENT_DEAD_S", 10),
  connectRetryMs: num("NAVIKA_CAST_CONNECT_RETRY_MS", 1000),
  // 90 frames = 3 s at 30 fps: more than a 1 s GOP, so late viewers always get a full GOP.
  gopCacheFrames: num("NAVIKA_CAST_GOP_FRAMES", 90),
  gopCacheBytes: num("NAVIKA_CAST_GOP_BYTES", 8 * 1024 * 1024),
  // ~1.3 s of 12 Mbps video queued to one browser = it is not keeping up; skip to a keyframe.
  viewerBackpressureBytes: num("NAVIKA_CAST_VIEWER_BACKLOG_BYTES", 2 * 1024 * 1024),
  stopWaitMs: num("NAVIKA_CAST_STOP_WAIT_MS", 2000),
  apkPath: process.env.NAVIKA_CAST_APK || path.join(REPO_ROOT, "Tools", "quest-cast", "navika-cast.apk"),
  apkManifest: process.env.NAVIKA_CAST_MANIFEST || path.join(REPO_ROOT, "Tools", "quest-cast", "navika-cast.json"),
  recordingsDir: process.env.NAVIKA_RECORDINGS_DIR || path.join(REPO_ROOT, "media", "recordings", "quest-cast"),
  // Optional fixed app to return the wearer to after consent; default = whatever app is in front.
  returnTo: process.env.NAVIKA_CAST_RETURN_TO || "",
  // Tests only: skip adb/install/launch and connect straight to an NCP/1 server on localPort
  // (scripts/fake_quest_cast_device.py). Never set in production.
  fakeDevice: process.env.NAVIKA_CAST_FAKE_DEVICE === "1",
});
