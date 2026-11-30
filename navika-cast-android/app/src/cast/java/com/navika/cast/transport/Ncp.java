package com.navika.cast.transport;

import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.EOFException;
import java.io.IOException;

/**
 * NCP/1 (NAVIKA Cast Protocol) framing, carried over `adb forward` on the USB cable.
 *
 * <pre>
 * frame   = u8 type | u32 length (big-endian) | payload[length]      (length ≤ 16 MiB)
 * D→P  0x01 HELLO   JSON session/device/encoder description (target vs actual)
 *      0x02 CONFIG  u16 width | u16 height | u16 fps | Annex-B SPS+PPS
 *      0x03 KEY     u64 ptsUs | Annex-B IDR access unit
 *      0x04 DELTA   u64 ptsUs | Annex-B access unit
 *      0x05 EVENT   JSON {"event": ...}
 *      0x06 PONG    u64 nonce
 * P→D  0x81 AUTH    UTF-8 per-session token (must be the first frame)
 *      0x82 KEYFRAME_REQ, 0x83 STOP (empty)
 *      0x84 PING    u64 nonce
 * </pre>
 * Unknown types are ignored, so either side can be extended without breaking the other.
 */
public final class Ncp {

    public static final int PROTOCOL = 1;
    public static final int HELLO = 0x01;
    public static final int CONFIG = 0x02;
    public static final int KEY = 0x03;
    public static final int DELTA = 0x04;
    public static final int EVENT = 0x05;
    public static final int PONG = 0x06;
    public static final int AUTH = 0x81;
    public static final int KEYFRAME_REQ = 0x82;
    public static final int STOP = 0x83;
    public static final int PING = 0x84;

    public static final int MAX_PAYLOAD = 16 * 1024 * 1024;

    private Ncp() {
    }

    public static final class Frame {
        public final int type;
        public final byte[] payload;

        Frame(int type, byte[] payload) {
            this.type = type;
            this.payload = payload;
        }
    }

    public static void write(DataOutputStream out, int type, byte[] payload) throws IOException {
        out.writeByte(type);
        out.writeInt(payload.length);
        out.write(payload);
    }

    public static Frame read(DataInputStream in) throws IOException {
        int type = in.read();
        if (type < 0) throw new EOFException();
        int length = in.readInt();
        if (length < 0 || length > MAX_PAYLOAD) throw new IOException("NCP payload too large: " + length);
        byte[] payload = new byte[length];
        in.readFully(payload);
        return new Frame(type, payload);
    }

    /** u64 ptsUs followed by the access unit. */
    public static byte[] video(long ptsUs, byte[] accessUnit) {
        byte[] out = new byte[8 + accessUnit.length];
        for (int i = 0; i < 8; i++) out[i] = (byte) (ptsUs >>> (56 - 8 * i));
        System.arraycopy(accessUnit, 0, out, 8, accessUnit.length);
        return out;
    }

    public static byte[] config(int width, int height, int fps, byte[] spsPps) {
        byte[] out = new byte[6 + spsPps.length];
        out[0] = (byte) (width >>> 8);
        out[1] = (byte) width;
        out[2] = (byte) (height >>> 8);
        out[3] = (byte) height;
        out[4] = (byte) (fps >>> 8);
        out[5] = (byte) fps;
        System.arraycopy(spsPps, 0, out, 6, spsPps.length);
        return out;
    }
}
