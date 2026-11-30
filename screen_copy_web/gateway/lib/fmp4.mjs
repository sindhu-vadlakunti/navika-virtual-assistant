/* Fragmented MP4 (ISO-BMFF) writer for one H.264 video track — no re-encode, no dependency.
 *
 * Layout: ftyp + moov (empty sample tables + mvex) once, then one moof+mdat per fragment.
 * Every fragment is self-contained, so a recording cut short by a crash, power loss or an
 * unplugged cable is still playable up to the last complete fragment.
 */
import fs from "node:fs";

const TIMESCALE = 90_000;

function u8(v) { return Buffer.from([v & 0xff]); }
function u16(v) { const b = Buffer.alloc(2); b.writeUInt16BE(v & 0xffff); return b; }
function u32(v) { const b = Buffer.alloc(4); b.writeUInt32BE(v >>> 0); return b; }
function u64(v) { const b = Buffer.alloc(8); b.writeBigUInt64BE(BigInt(Math.max(0, Math.round(v)))); return b; }
function str(s) { return Buffer.from(s, "ascii"); }

function box(type, ...parts) {
  const body = Buffer.concat(parts.flat());
  return Buffer.concat([u32(8 + body.length), str(type), body]);
}
function fullBox(type, version, flags, ...parts) {
  return box(type, u8(version), Buffer.from([(flags >> 16) & 0xff, (flags >> 8) & 0xff, flags & 0xff]), ...parts);
}

const MATRIX = [0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000].map(u32);

function avcC(sps, pps, info) {
  const parts = [
    u8(1), u8(sps[0][1]), u8(sps[0][2]), u8(sps[0][3]), u8(0xff), // 4-byte NAL lengths
    u8(0xe0 | sps.length), ...sps.flatMap((s) => [u16(s.length), Buffer.from(s)]),
    u8(pps.length), ...pps.flatMap((p) => [u16(p.length), Buffer.from(p)]),
  ];
  if ([100, 110, 122, 144].includes(info.profileIdc)) {
    parts.push(u8(0xfc | info.chromaFormatIdc), u8(0xf8 | (info.bitDepthLuma - 8)), u8(0xf8 | (info.bitDepthChroma - 8)), u8(0));
  }
  return box("avcC", ...parts);
}

function initSegment({ width, height, sps, pps, info }) {
  const ftyp = box("ftyp", str("isom"), u32(0x200), str("isom"), str("iso6"), str("iso5"), str("avc1"), str("mp41"));
  const mvhd = fullBox("mvhd", 0, 0, u32(0), u32(0), u32(1000), u32(0), u32(0x00010000), u16(0x0100), u16(0),
    u32(0), u32(0), ...MATRIX, ...Array(6).fill(u32(0)), u32(2));
  const tkhd = fullBox("tkhd", 0, 3, u32(0), u32(0), u32(1), u32(0), u32(0), u32(0), u32(0), u16(0), u16(0),
    u16(0), u16(0), ...MATRIX, u32(width << 16), u32(height << 16));
  const mdhd = fullBox("mdhd", 0, 0, u32(0), u32(0), u32(TIMESCALE), u32(0), u16(0x55c4), u16(0));
  const hdlr = fullBox("hdlr", 0, 0, u32(0), str("vide"), u32(0), u32(0), u32(0), str("NAVIKA Cast\0"));
  const avc1 = box("avc1", Buffer.alloc(6), u16(1), Buffer.alloc(16), u16(width), u16(height),
    u32(0x00480000), u32(0x00480000), u32(0), u16(1), Buffer.alloc(32), u16(0x18), u16(0xffff), avcC(sps, pps, info));
  const stbl = box("stbl", fullBox("stsd", 0, 0, u32(1), avc1), fullBox("stts", 0, 0, u32(0)),
    fullBox("stsc", 0, 0, u32(0)), fullBox("stsz", 0, 0, u32(0), u32(0)), fullBox("stco", 0, 0, u32(0)));
  const minf = box("minf", fullBox("vmhd", 0, 1, u16(0), u16(0), u16(0), u16(0)),
    box("dinf", fullBox("dref", 0, 0, u32(1), fullBox("url ", 0, 1))), stbl);
  const trak = box("trak", tkhd, box("mdia", mdhd, hdlr, minf));
  // mehd (fragment duration) is written as 0 and patched on close, like the other durations.
  const mvex = box("mvex", fullBox("mehd", 0, 0, u32(0)), fullBox("trex", 0, 0, u32(1), u32(1), u32(0), u32(0), u32(0)));
  return Buffer.concat([ftyp, box("moov", mvhd, trak, mvex)]);
}

function fragment(sequence, baseTime, samples) {
  // tfhd: default-base-is-moof; trun: data-offset + per-sample duration/size/flags.
  const trunFlags = 0x000001 | 0x000100 | 0x000200 | 0x000400;
  const entries = samples.flatMap((s) => [u32(s.duration), u32(s.data.length), u32(s.key ? 0x02000000 : 0x01010000)]);
  const build = (dataOffset) => box("moof",
    fullBox("mfhd", 0, 0, u32(sequence)),
    box("traf",
      fullBox("tfhd", 0, 0x020000, u32(1)),
      fullBox("tfdt", 1, 0, u64(baseTime)),
      fullBox("trun", 0, trunFlags, u32(samples.length), u32(dataOffset), ...entries)));
  const moofSize = build(0).length;
  const moof = build(moofSize + 8);
  const mdat = box("mdat", ...samples.map((s) => s.data));
  return Buffer.concat([moof, mdat]);
}

export class Fmp4Writer {
  /** @param {{path: string, width: number, height: number, sps: Buffer[], pps: Buffer[], info: object, fps: number}} opts */
  constructor(opts) {
    this.path = opts.path;
    this.fd = fs.openSync(opts.path, "w");
    this.defaultDuration = Math.round(TIMESCALE / Math.max(1, opts.fps || 30));
    this.sequence = 0;
    this.decodeTime = 0;
    this.pending = [];   // complete samples of the current fragment
    this.held = null;    // newest sample; its duration is known when the next one arrives
    this.bytes = 0;
    this.samples = 0;
    const init = initSegment(opts);
    // File offsets of the duration fields, patched in place by close() so players show the
    // length immediately. Offsets are relative to each box start (version-0 layouts).
    const at = (type) => init.indexOf(Buffer.from(type, "ascii")) - 4;
    this.durationFields = [
      { offset: at("mvhd") + 24, ms: true },
      { offset: at("tkhd") + 28, ms: true },
      { offset: at("mdhd") + 24, ms: false },
      { offset: at("mehd") + 12, ms: false },
    ];
    this.fragments = []; // {time, offset} of each fragment (always starts with a keyframe)
    this.write(init);
  }

  write(buf) {
    fs.writeSync(this.fd, buf);
    this.bytes += buf.length;
  }

  /** @param {{data: Buffer, key: boolean, ptsUs: number}} sample AVCC (length-prefixed) access unit */
  add(sample) {
    if (this.held) {
      const deltaUs = sample.ptsUs - this.held.ptsUs;
      this.held.duration = deltaUs > 0 ? Math.max(1, Math.round(deltaUs * TIMESCALE / 1e6)) : this.defaultDuration;
      this.pending.push(this.held);
      // The incoming keyframe starts a new fragment, so each fragment is one GOP (~1 s)
      // and always begins with its keyframe.
      if (sample.key) this.flush();
    }
    this.held = sample;
    this.samples++;
  }

  flush() {
    if (!this.pending.length) return;
    this.fragments.push({ time: this.decodeTime, offset: this.bytes });
    this.write(fragment(++this.sequence, this.decodeTime, this.pending));
    this.decodeTime += this.pending.reduce((sum, s) => sum + s.duration, 0);
    this.pending = [];
  }

  /** @returns {number} duration in seconds */
  close() {
    if (this.held) {
      this.held.duration = this.pending.length ? this.pending[this.pending.length - 1].duration : this.defaultDuration;
      this.pending.push(this.held);
      this.held = null;
    }
    this.flush();
    this.#finalize();
    fs.closeSync(this.fd);
    return this.decodeTime / TIMESCALE;
  }

  /** Total duration in the headers + an mfra random-access index, for fast seeking. */
  #finalize() {
    for (const field of this.durationFields) {
      const value = field.ms ? Math.round(this.decodeTime * 1000 / TIMESCALE) : this.decodeTime;
      fs.writeSync(this.fd, u32(value), 0, 4, field.offset);
    }
    const entries = this.fragments.map((f) => [u64(f.time), u64(f.offset), u8(1), u8(1), u8(1)]).flat();
    const tfra = fullBox("tfra", 1, 0, u32(1), u32(0), u32(this.fragments.length), ...entries);
    const mfroSize = 16;
    const mfra = box("mfra", tfra, fullBox("mfro", 0, 0, u32(8 + tfra.length + mfroSize)));
    fs.writeSync(this.fd, mfra, 0, mfra.length, this.bytes);
    this.bytes += mfra.length;
  }
}
