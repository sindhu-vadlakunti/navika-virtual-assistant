/* Installs a large app APK (the NAVIKA Visual Guidance Unity build) on the headset with real
 * progress: `adb push` to a temp file while polling its size on the headset, a SHA-256 check
 * of the copy, then `pm install`. FastAPI decides which file and package are allowed; this
 * module only moves the bytes and reports what the headset says.
 *
 * state: idle | connecting | copying | verifying | removing | installing | done | failed
 */
import crypto from "node:crypto";
import fs from "node:fs";

const REMOTE = "/data/local/tmp/navika-app-install.apk";
const TERMINAL = new Set(["done", "failed"]);

const MESSAGES = {
  connecting: "Checking the Quest USB connection…",
  copying: "Copying the app to the headset…",
  verifying: "Checking the copy on the headset…",
  removing: "Removing the previous app from the headset…",
  installing: "Installing on the headset. This can take a minute for a large build…",
  done: "Installed.",
};

// `pm install` failure codes the operator can act on.
const PM_FAILURES = [
  [/INSTALL_FAILED_UPDATE_INCOMPATIBLE|signatures do not match/i, "signature_mismatch",
    "The headset has a copy of this app signed with a different key. Replace it to continue (the app's data on the headset is removed)."],
  [/INSTALL_FAILED_VERSION_DOWNGRADE/i, "version_downgrade",
    "The headset has a newer version than this file. Replace it to install the older version (the app's data on the headset is removed)."],
  [/INSUFFICIENT_STORAGE|No space left/i, "no_space", "The headset does not have enough free storage for this app."],
  [/INSTALL_FAILED_OLDER_SDK/i, "older_sdk", "This app needs a newer Horizon OS than the headset has. Update the headset first."],
  [/INSTALL_PARSE_FAILED|INSTALL_FAILED_INVALID_APK/i, "invalid_apk", "The headset rejected the file as an invalid app package."],
];

function fail(code, message) { return Object.assign(new Error(message), { code }); }

export class AppInstaller {
  constructor({ adb, ensureSerial, log = () => {} }) {
    this.adb = adb;
    this.ensureSerial = ensureSerial;
    this.log = log;
    this.job = null;
    this.hashes = new Map(); // `${serial}|${path}|${lastUpdateTime}` -> sha256 of the installed APK
  }

  get busy() { return Boolean(this.job && !TERMINAL.has(this.job.state)); }

  status() { return this.job ? { ...this.job } : { state: "idle" }; }

  start({ apkPath, packageName, sha256, replace = false }) {
    if (this.busy) throw fail("install_busy", "An app installation is already running.");
    if (!apkPath || !fs.existsSync(apkPath)) throw fail("apk_missing", "The app file was not found on this PC.");
    if (!/^[A-Za-z][\w.]*$/.test(packageName || "")) throw fail("invalid_package", "Invalid package name.");
    this.job = {
      id: crypto.randomUUID(), state: "connecting", message: MESSAGES.connecting, code: "",
      package: packageName, sha256: String(sha256 || "").toLowerCase(), replace: Boolean(replace),
      bytes_total: fs.statSync(apkPath).size, bytes_sent: 0, serial: "", device_name: "",
      previous: null, installed: null, started_at: new Date().toISOString(), finished_at: null,
    };
    void this.#run(this.job, apkPath);
    return this.status();
  }

  /** What the headset has installed for `packageName`, or {installed:false}. */
  async packageInfo(serial, packageName) {
    if (!/^[A-Za-z][\w.]*$/.test(packageName || "")) throw fail("invalid_package", "Invalid package name.");
    const where = await this.adb.shell(serial, `pm path ${packageName}`, 10000);
    const paths = [...where.stdout.matchAll(/package:(\S+)/g)].map((m) => m[1]);
    if (!paths.length) return { installed: false, package: packageName };
    const dump = (await this.adb.shell(serial, `dumpsys package ${packageName}`, 15000)).stdout;
    const field = (name) => dump.match(new RegExp(`\\b${name}=(\\S+)`))?.[1] || "";
    const lastUpdate = dump.match(/lastUpdateTime=([^\r\n]+)/)?.[1]?.trim() || "";
    const base = paths.find((p) => p.endsWith("/base.apk")) || paths[0];
    const key = `${serial}|${base}|${lastUpdate}`;
    if (!this.hashes.has(key)) {
      const sum = (await this.adb.shell(serial, `sha256sum ${base}`, 120000)).stdout.trim().split(/\s+/)[0] || "";
      if (/^[0-9a-f]{64}$/i.test(sum)) this.hashes.set(key, sum.toLowerCase());
    }
    return {
      installed: true, package: packageName,
      version_code: Number(field("versionCode")) || 0, version_name: field("versionName"),
      first_install: dump.match(/firstInstallTime=([^\r\n]+)/)?.[1]?.trim() || "", last_update: lastUpdate,
      sha256: this.hashes.get(key) || "", split_count: paths.length,
    };
  }

  #set(job, state, extra = {}) {
    Object.assign(job, { state, message: MESSAGES[state] || job.message, ...extra });
    this.log(`App install ${job.package}: ${state}${extra.code ? ` (${extra.code})` : ""}`);
  }

  async #run(job, apkPath) {
    let serial = "";
    try {
      const bridge = await this.ensureSerial();
      if (!bridge.serial) throw fail(bridge.code || "headset_not_connected", bridge.message || "Connect the Quest with a USB data cable.");
      serial = bridge.serial;
      Object.assign(job, { serial, device_name: bridge.name || "" });
      job.previous = await this.packageInfo(serial, job.package);
      await this.#checkSpace(serial, job.bytes_total);

      this.#set(job, "copying");
      await this.#push(job, serial, apkPath);

      this.#set(job, "verifying");
      const copied = (await this.adb.shell(serial, `sha256sum ${REMOTE}`, 180000)).stdout.trim().split(/\s+/)[0]?.toLowerCase();
      if (job.sha256 && copied !== job.sha256) throw fail("copy_corrupt", "The copy on the headset does not match the file on this PC. Check the USB cable and try again.");

      let result = await this.#pmInstall(job, serial);
      const failure = PM_FAILURES.find(([pattern]) => pattern.test(result));
      if (failure && job.replace && ["signature_mismatch", "version_downgrade"].includes(failure[1])) {
        this.#set(job, "removing");
        await this.adb.shell(serial, `pm uninstall ${job.package}`, 120000);
        result = await this.#pmInstall(job, serial);
      }
      if (!/\bSuccess\b/.test(result)) {
        const [, code, message] = PM_FAILURES.find(([pattern]) => pattern.test(result)) || [null, "install_failed", `The headset refused the installation: ${result.trim().slice(0, 300) || "no reason given"}`];
        throw fail(code, message);
      }
      job.installed = await this.packageInfo(serial, job.package);
      this.#set(job, "done", { bytes_sent: job.bytes_total, finished_at: new Date().toISOString() });
    } catch (error) {
      this.#set(job, "failed", { code: error.code || "install_failed", message: error.message || "The installation failed.", finished_at: new Date().toISOString() });
    } finally {
      if (serial) await this.adb.shell(serial, `rm -f ${REMOTE}`, 15000).catch(() => {});
    }
  }

  async #checkSpace(serial, bytes) {
    // The temp copy and the installed app exist side by side for a moment.
    const out = (await this.adb.shell(serial, "df -k /data", 10000)).stdout.trim().split(/\r?\n/).pop() || "";
    const availableKb = Number(out.split(/\s+/)[3]);
    if (Number.isFinite(availableKb) && availableKb * 1024 < bytes * 2 + 200 * 1024 * 1024) {
      throw fail("no_space", `The headset needs about ${Math.ceil((bytes * 2) / 1024 ** 3 * 10) / 10} GB free for this installation; it has ${(availableKb / 1024 ** 2).toFixed(1)} GB.`);
    }
  }

  async #push(job, serial, apkPath) {
    await this.adb.shell(serial, `rm -f ${REMOTE}`, 15000);
    let done = false;
    const poll = (async () => {
      while (!done) {
        await new Promise((resolve) => setTimeout(resolve, 500));
        if (done) break;
        const size = Number((await this.adb.shell(serial, `stat -c %s ${REMOTE}`, 5000)).stdout.trim());
        if (Number.isFinite(size) && size > job.bytes_sent) job.bytes_sent = Math.min(size, job.bytes_total);
      }
    })();
    // USB 2 cables run at ~20 MB/s, so allow one minute per 600 MB plus a margin.
    const timeout = 120000 + Math.ceil(job.bytes_total / (10 * 1024 * 1024)) * 1000;
    const result = await this.adb.run(serial, ["push", apkPath, REMOTE], timeout);
    done = true;
    await poll;
    if (result.code !== 0) {
      const text = (result.stderr || result.stdout).trim();
      if (/No space left/i.test(text)) throw fail("no_space", "The headset ran out of storage while copying the app.");
      throw fail("copy_failed", `Copying to the headset failed: ${text.slice(0, 300) || "the USB connection was interrupted"}`);
    }
    job.bytes_sent = job.bytes_total;
  }

  async #pmInstall(job, serial) {
    this.#set(job, "installing");
    const result = await this.adb.shell(serial, `pm install -r ${REMOTE}`, 600000);
    return `${result.stdout}\n${result.stderr}`;
  }
}
