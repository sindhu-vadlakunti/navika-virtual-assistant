/* Keeps the headset's NAVIKA Cast app identical to the bundled Tools/quest-cast/navika-cast.apk.
 * Compares the installed APK's SHA-256 (not just the version), so a rebuilt APK is never
 * silently skipped. */
import fs from "node:fs";

export async function ensureCastApp(adb, serial, { apkPath, manifestPath, packageName }) {
  if (!fs.existsSync(apkPath) || !fs.existsSync(manifestPath)) {
    throw Object.assign(new Error("NAVIKA Cast app is not bundled. Build it with navika-cast-android\\build.ps1 -Flavor cast."), { code: "apk_bundle_missing" });
  }
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8").replace(/^﻿/, ""));
  const installedPath = (await adb.shell(serial, `pm path ${packageName}`)).stdout.match(/package:(\S+)/)?.[1];
  if (installedPath) {
    const sum = (await adb.shell(serial, `sha256sum ${installedPath}`)).stdout.trim().split(/\s+/)[0];
    if (sum && sum.toLowerCase() === String(manifest.sha256).toLowerCase()) {
      return { action: "up_to_date", version_code: manifest.version_code, signing: manifest.signing || "release" };
    }
  }
  let result = await adb.run(serial, ["install", "-r", apkPath], 120000);
  if (/INSTALL_FAILED_UPDATE_INCOMPATIBLE|signatures do not match/i.test(result.stdout + result.stderr)) {
    // Signing key changed (e.g. development build → release build). The app keeps no user
    // data, so a clean reinstall is safe.
    await adb.run(serial, ["uninstall", packageName], 60000);
    result = await adb.run(serial, ["install", apkPath], 120000);
  }
  if (result.code !== 0 || !/Success/.test(result.stdout)) {
    throw Object.assign(new Error(`Could not install NAVIKA Cast: ${(result.stderr || result.stdout).trim()}`), { code: "apk_install_failed" });
  }
  return { action: installedPath ? "updated" : "installed", version_code: manifest.version_code, signing: manifest.signing || "release" };
}
