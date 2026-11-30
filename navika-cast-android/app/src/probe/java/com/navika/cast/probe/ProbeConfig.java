package com.navika.cast.probe;

import android.content.Intent;
import android.os.Bundle;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/** Probe run parameters, read from launch-intent extras (set by scripts/quest_cast_probe.py). */
final class ProbeConfig {

    final String runId;
    final int width;
    final int height;
    final int fps;
    final int bitrate;
    final int durationS;
    final int measureMs;
    final int iFrameIntervalS;
    final List<int[]> stageASizes;
    final String returnTo;
    final String consentVariant;

    private ProbeConfig(Bundle e) {
        String id = e.getString("run_id");
        runId = (id != null && id.matches("[A-Za-z0-9_-]{1,64}")) ? id
                : new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(new Date());
        width = clamp(e.getInt("width", 1920), 160, 4096);
        height = clamp(e.getInt("height", 1080), 160, 4096);
        fps = clamp(e.getInt("fps", 30), 5, 120);
        bitrate = clamp(e.getInt("bitrate", 12_000_000), 1_000_000, 60_000_000);
        durationS = clamp(e.getInt("duration_s", 20), 3, 600);
        measureMs = clamp(e.getInt("measure_ms", 2000), 500, 10_000);
        iFrameIntervalS = clamp(e.getInt("i_frame_interval", 1), 1, 10);
        stageASizes = parseSizes(e.getString("sizes", "1920x1080,1280x720,2560x1440,1440x1440"));
        returnTo = e.getString("return_to", "");
        consentVariant = e.getString("consent_variant", "default_display");
    }

    static ProbeConfig from(Intent intent) {
        Bundle extras = intent.getExtras();
        return new ProbeConfig(extras != null ? extras : new Bundle());
    }

    private static int clamp(int v, int lo, int hi) {
        return Math.max(lo, Math.min(hi, v));
    }

    private static List<int[]> parseSizes(String spec) {
        List<int[]> out = new ArrayList<>();
        if (spec == null || spec.trim().isEmpty()) return out;
        for (String part : spec.split(",")) {
            String[] wh = part.trim().toLowerCase(Locale.US).split("x");
            if (wh.length != 2) continue;
            try {
                out.add(new int[]{clamp(Integer.parseInt(wh[0]), 160, 4096), clamp(Integer.parseInt(wh[1]), 160, 4096)});
            } catch (NumberFormatException ignored) {
                // Skip malformed entries; the result lists what was actually measured.
            }
        }
        return out;
    }
}
