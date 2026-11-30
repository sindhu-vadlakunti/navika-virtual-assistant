/* H.264 Annex-B helpers for the NAVIKA Cast gateway.
 *
 * The actual picture size and codec string always come from the SPS the Quest encoder
 * produced, never from what was requested, so the UI and recordings report real values.
 */

export const NAL = Object.freeze({ IDR: 5, SEI: 6, SPS: 7, PPS: 8, AUD: 9 });

/** @returns {{type: number, start: number, end: number}[]} NAL payload ranges (start codes excluded). */
export function splitNals(buf) {
  const starts = [];
  for (let i = 0; i + 2 < buf.length; i++) {
    if (buf[i] === 0 && buf[i + 1] === 0 && buf[i + 2] === 1) {
      starts.push({ codeAt: i > 0 && buf[i - 1] === 0 ? i - 1 : i, payloadAt: i + 3 });
      i += 2;
    }
  }
  return starts.map((s, n) => {
    const end = n + 1 < starts.length ? starts[n + 1].codeAt : buf.length;
    return { type: buf[s.payloadAt] & 0x1f, start: s.payloadAt, end };
  }).filter((nal) => nal.end > nal.start);
}

export function containsNal(buf, type) {
  return splitNals(buf).some((nal) => nal.type === type);
}

/** SPS/PPS NAL payloads (no start codes) found in an Annex-B buffer. */
export function parameterSets(buf) {
  const sps = [], pps = [];
  for (const nal of splitNals(buf)) {
    if (nal.type === NAL.SPS) sps.push(buf.subarray(nal.start, nal.end));
    if (nal.type === NAL.PPS) pps.push(buf.subarray(nal.start, nal.end));
  }
  return { sps, pps };
}

/** Annex-B access unit → 4-byte length-prefixed (AVCC/MP4) sample; drops SPS/PPS/AUD. */
export function annexBToAvcc(buf) {
  const nals = splitNals(buf).filter((n) => n.type !== NAL.SPS && n.type !== NAL.PPS && n.type !== NAL.AUD);
  const out = Buffer.alloc(nals.reduce((sum, n) => sum + 4 + (n.end - n.start), 0));
  let at = 0;
  for (const n of nals) {
    out.writeUInt32BE(n.end - n.start, at);
    buf.copy(out, at + 4, n.start, n.end);
    at += 4 + (n.end - n.start);
  }
  return out;
}

function unescapeRbsp(nal) {
  const out = [];
  for (let i = 0; i < nal.length; i++) {
    if (i + 2 < nal.length && nal[i] === 0 && nal[i + 1] === 0 && nal[i + 2] === 3) {
      out.push(0, 0);
      i += 2;
    } else out.push(nal[i]);
  }
  return Uint8Array.from(out);
}

class BitReader {
  constructor(bytes) { this.bytes = bytes; this.pos = 0; }
  bit() {
    const byte = this.bytes[this.pos >> 3];
    if (byte === undefined) throw new Error("SPS truncated");
    const value = (byte >> (7 - (this.pos & 7))) & 1;
    this.pos++;
    return value;
  }
  bits(n) { let v = 0; for (let i = 0; i < n; i++) v = v * 2 + this.bit(); return v; }
  ue() { let zeros = 0; while (this.bit() === 0) { zeros++; if (zeros > 31) throw new Error("bad exp-golomb"); } return (2 ** zeros - 1) + this.bits(zeros); }
  se() { const k = this.ue(); return k & 1 ? (k + 1) / 2 : -(k / 2); }
}

function skipScalingList(r, size) {
  let last = 8, next = 8;
  for (let j = 0; j < size; j++) {
    if (next !== 0) next = (last + r.se() + 256) % 256;
    last = next === 0 ? last : next;
  }
}

/** Parses an SPS NAL payload (no start code). */
export function parseSps(sps) {
  const r = new BitReader(unescapeRbsp(sps));
  r.bits(8); // nal header
  const profileIdc = r.bits(8);
  const constraintFlags = r.bits(8);
  const levelIdc = r.bits(8);
  r.ue(); // seq_parameter_set_id
  let chromaFormatIdc = 1, bitDepthLuma = 8, bitDepthChroma = 8, separateColourPlane = 0;
  if ([100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135].includes(profileIdc)) {
    chromaFormatIdc = r.ue();
    if (chromaFormatIdc === 3) separateColourPlane = r.bit();
    bitDepthLuma = r.ue() + 8;
    bitDepthChroma = r.ue() + 8;
    r.bit(); // qpprime_y_zero_transform_bypass_flag
    if (r.bit()) { // seq_scaling_matrix_present_flag
      for (let i = 0; i < (chromaFormatIdc !== 3 ? 8 : 12); i++) {
        if (r.bit()) skipScalingList(r, i < 6 ? 16 : 64);
      }
    }
  }
  r.ue(); // log2_max_frame_num_minus4
  const pocType = r.ue();
  if (pocType === 0) r.ue();
  else if (pocType === 1) {
    r.bit(); r.se(); r.se();
    const cycle = r.ue();
    for (let i = 0; i < cycle; i++) r.se();
  }
  r.ue(); // max_num_ref_frames
  r.bit(); // gaps_in_frame_num_value_allowed_flag
  const widthMbs = r.ue() + 1;
  const heightMapUnits = r.ue() + 1;
  const frameMbsOnly = r.bit();
  if (!frameMbsOnly) r.bit();
  r.bit(); // direct_8x8_inference_flag
  let cropLeft = 0, cropRight = 0, cropTop = 0, cropBottom = 0;
  if (r.bit()) { cropLeft = r.ue(); cropRight = r.ue(); cropTop = r.ue(); cropBottom = r.ue(); }
  const chromaArrayType = separateColourPlane ? 0 : chromaFormatIdc;
  const cropUnitX = chromaArrayType === 0 ? 1 : (chromaFormatIdc === 3 ? 1 : 2);
  const cropUnitY = (chromaArrayType === 0 ? 1 : (chromaFormatIdc === 1 ? 2 : 1)) * (2 - frameMbsOnly);
  return {
    profileIdc, constraintFlags, levelIdc, chromaFormatIdc, bitDepthLuma, bitDepthChroma,
    width: widthMbs * 16 - cropUnitX * (cropLeft + cropRight),
    height: (2 - frameMbsOnly) * heightMapUnits * 16 - cropUnitY * (cropTop + cropBottom),
  };
}

const hex = (v) => v.toString(16).padStart(2, "0");

/** WebCodecs/MP4 codec string, e.g. "avc1.640028". */
export function codecString(info) {
  return `avc1.${hex(info.profileIdc)}${hex(info.constraintFlags)}${hex(info.levelIdc)}`;
}

/** Annex-B bytes for a set of parameter-set NAL payloads. */
export function toAnnexB(nals) {
  return Buffer.concat(nals.flatMap((n) => [Buffer.from([0, 0, 0, 1]), Buffer.from(n)]));
}
