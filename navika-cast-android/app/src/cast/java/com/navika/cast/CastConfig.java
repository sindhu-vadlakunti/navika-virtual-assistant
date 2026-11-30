package com.navika.cast;

import android.content.Intent;
import android.os.Bundle;

/**
 * Cast session parameters from the launch intent (set by the NAVIKA gateway).
 *
 * <p>Width/height/fps are TARGETS: the encoder may choose the nearest supported size
 * (aspect preserved) and reports what it actually uses in the NCP/1 HELLO message.
 */
final class CastConfig {

    final String token;
    final int port;
    final int width;
    final int height;
    final int fps;
    final int bitrate;
    final int iFrameIntervalS;
    final long graceMs;
    final long clientDeadMs;
    final String returnTo;

    private CastConfig(Bundle e) {
        String t = e.getString("token", "");
        token = t.matches("[A-Za-z0-9]{16,128}") ? t : "";
        port = clamp(e.getInt("port", 47800), 1024, 65535);
        width = even(clamp(e.getInt("width", 1920), 320, 3840));
        height = even(clamp(e.getInt("height", 1080), 240, 2160));
        fps = clamp(e.getInt("fps", 30), 10, 72);
        bitrate = clamp(e.getInt("bitrate", 12_000_000), 1_000_000, 40_000_000);
        iFrameIntervalS = clamp(e.getInt("i_frame_interval", 1), 1, 10);
        graceMs = clamp(e.getInt("grace_s", 60), 10, 600) * 1000L;
        clientDeadMs = clamp(e.getInt("client_dead_s", 10), 3, 120) * 1000L;
        returnTo = e.getString("return_to", "");
    }

    static CastConfig from(Intent intent) {
        Bundle extras = intent.getExtras();
        return new CastConfig(extras != null ? extras : new Bundle());
    }

    boolean valid() {
        return !token.isEmpty();
    }

    private static int clamp(int v, int lo, int hi) {
        return Math.max(lo, Math.min(hi, v));
    }

    private static int even(int v) {
        return v & ~1;
    }
}
