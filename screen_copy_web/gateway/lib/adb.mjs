/* Native adb helpers. ADB is only the USB transport/control channel: capture and encoding
 * happen inside the NAVIKA Cast app on the headset. */
import { spawn } from "node:child_process";

export function run(command, args, timeout = 8000) {
  return new Promise((resolve) => {
    const child = spawn(command, args, { windowsHide: true });
    let stdout = "", stderr = "", settled = false;
    const done = (result) => { if (!settled) { settled = true; resolve(result); } };
    child.stdout.on("data", (chunk) => { stdout += chunk; });
    child.stderr.on("data", (chunk) => { stderr += chunk; });
    child.on("error", (error) => done({ code: -1, stdout, stderr: String(error) }));
    child.on("close", (code) => done({ code: code ?? -1, stdout, stderr }));
    setTimeout(() => { try { child.kill(); } catch {} done({ code: -1, stdout, stderr: "Command timed out" }); }, timeout).unref();
  });
}

// Horizon shell/library/store panels and system UI are never "the wearer's app".
const SYSTEM_PREFIXES = ["com.oculus.", "com.meta.", "com.android.", "android/", "com.navika.cast"];

export class Adb {
  constructor(exe) { this.exe = exe; }

  run(serial, args, timeout) { return run(this.exe, serial ? ["-s", serial, ...args] : args, timeout); }
  shell(serial, command, timeout) { return this.run(serial, ["shell", command], timeout); }

  async devices() {
    const result = await run(this.exe, ["devices", "-l"]);
    if (result.code !== 0) return [];
    return result.stdout.split(/\r?\n/).filter((l) => /\s(device|unauthorized|offline)(\s|$)/.test(l)).map((line) => {
      const [serial, state] = line.trim().split(/\s+/);
      return { serial, state };
    });
  }

  async isOnline(serial) {
    return (await this.devices()).some((d) => d.serial === serial && d.state === "device");
  }

  async forward(serial, localPort, devicePort) {
    const r = await this.run(serial, ["forward", `tcp:${localPort}`, `tcp:${devicePort}`]);
    if (r.code !== 0) throw Object.assign(new Error(r.stderr.trim() || "adb forward failed"), { code: "adb_forward_failed" });
  }

  async removeForward(serial, localPort) {
    await this.run(serial, ["forward", "--remove", `tcp:${localPort}`]);
  }

  async forceStop(serial, pkg) { await this.shell(serial, `am force-stop ${pkg}`); }

  /** First non-system resumed activity (e.g. the NAVIKA Unity app), or "". */
  async userAppInFront(serial) {
    const r = await this.shell(serial, "dumpsys activity activities", 10000);
    const expand = (c) => { const [pkg, cls] = c.replace(/}$/, "").split("/"); return `${pkg}/${cls.startsWith(".") ? pkg + cls : cls}`; };
    const global = r.stdout.match(/^\s*m?ResumedActivity: ActivityRecord\{\S+ u\d+ (\S+\/\S+)/m);
    const tops = [...r.stdout.matchAll(/topResumedActivity=ActivityRecord\{\S+ u\d+ (\S+\/\S+)/g)].map((m) => m[1]);
    for (const c of [global?.[1], ...tops].filter(Boolean).map(expand)) {
      if (!SYSTEM_PREFIXES.some((p) => c.startsWith(p))) return c;
    }
    return "";
  }

  /** `am start` with typed extras: {key: string|number}. */
  async startActivity(serial, component, extras) {
    const args = ["shell", "am", "start", "-n", component];
    for (const [key, value] of Object.entries(extras)) {
      if (value === "" || value === undefined || value === null) continue;
      args.push(typeof value === "number" ? "--ei" : "--es", key, String(value));
    }
    const r = await this.run(serial, args, 10000);
    if (r.code !== 0 || /Error|Exception/.test(r.stdout + r.stderr)) {
      throw Object.assign(new Error((r.stderr || r.stdout).trim() || "am start failed"), { code: "launch_failed" });
    }
  }
}
