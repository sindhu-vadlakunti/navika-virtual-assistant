/* Records the Quest's own H.264 stream to MP4 on the PC — the exact pixels the headset
 * encoded, no browser capture and no re-encode. Starts at the next keyframe.
 *
 * Files land in the temporary recordings folder; the backend moves a saved one into the
 * NAVIKA document/video library. A JSON sidecar describes each file.
 */
import fs from "node:fs";
import path from "node:path";
import { Fmp4Writer } from "./fmp4.mjs";
import { annexBToAvcc, parameterSets, parseSps, containsNal, NAL } from "./h264.mjs";

function stamp(date) {
  const p = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}${p(date.getMonth() + 1)}${p(date.getDate())}-${p(date.getHours())}${p(date.getMinutes())}${p(date.getSeconds())}`;
}

export class Recorder {
  /** @param {{dir: string, fps: number, meta?: object}} opts */
  constructor({ dir, fps, meta = {} }) {
    fs.mkdirSync(dir, { recursive: true });
    const startedAt = new Date();
    this.id = `quest-cast-${stamp(startedAt)}`;
    this.dir = dir;
    this.file = path.join(dir, `${this.id}.mp4`);
    this.sidecar = path.join(dir, `${this.id}.json`);
    this.fps = fps;
    this.meta = meta;
    this.startedAt = startedAt;
    this.writer = null;
    this.size = null;
    this.frames = 0;
    this.error = "";
    this.writeSidecar({ state: "recording" });
  }

  get active() { return !this.closed; }

  /** @param {{key: boolean, ptsUs: number, data: Buffer, parameterSets: Buffer}} frame Annex-B */
  push(frame) {
    if (this.closed) return;
    try {
      if (!this.writer) {
        if (!frame.key) return; // wait for a keyframe so the file starts decodable
        const sets = parameterSets(containsNal(frame.data, NAL.SPS) ? frame.data : frame.parameterSets);
        if (!sets.sps.length || !sets.pps.length) return;
        const info = parseSps(sets.sps[0]);
        this.size = { width: info.width, height: info.height };
        this.codecInfo = info;
        this.writer = new Fmp4Writer({ path: this.file, width: info.width, height: info.height, sps: sets.sps, pps: sets.pps, info, fps: this.fps });
      } else if (frame.key && containsNal(frame.data, NAL.SPS)) {
        const info = parseSps(parameterSets(frame.data).sps[0]);
        if (info.width !== this.size.width || info.height !== this.size.height) {
          // The headset changed its encoded size: close this file cleanly rather than mix formats.
          this.stop("format_changed");
          return;
        }
      }
      const sample = annexBToAvcc(frame.data);
      if (!sample.length) return;
      this.writer.add({ data: sample, key: frame.key, ptsUs: frame.ptsUs });
      this.frames++;
    } catch (error) {
      this.error = String(error?.message || error);
      this.stop("recording_failed");
    }
  }

  get bytes() { return this.writer?.bytes || 0; }

  /** @returns {object} recording description (also written to the sidecar) */
  stop(reason = "stopped") {
    if (this.closed) return this.result;
    this.closed = true;
    let duration = 0;
    try { if (this.writer) duration = this.writer.close(); } catch (error) { this.error ||= String(error?.message || error); }
    if (!this.writer) { try { fs.rmSync(this.file, { force: true }); } catch {} }
    this.result = {
      id: this.id,
      file: this.writer ? path.basename(this.file) : null,
      started_at: this.startedAt.toISOString(),
      ended_at: new Date().toISOString(),
      duration_s: Math.round(duration * 100) / 100,
      frames: this.frames,
      bytes: this.bytes,
      width: this.size?.width ?? null,
      height: this.size?.height ?? null,
      end_reason: reason,
      complete: reason === "stopped" && !this.error,
      error: this.error || null,
      ...this.meta,
    };
    this.writeSidecar({ state: this.writer ? "ready" : "empty", ...this.result });
    return this.result;
  }

  writeSidecar(extra) {
    try {
      fs.writeFileSync(this.sidecar, JSON.stringify({ id: this.id, started_at: this.startedAt.toISOString(), ...this.meta, ...extra }, null, 2));
    } catch {}
  }
}
