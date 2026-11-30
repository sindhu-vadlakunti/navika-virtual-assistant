package com.navika.cast.encode;

import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaFormat;
import android.os.Bundle;
import android.view.Surface;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Surface-input H.264 encoder (MediaCodec) producing Annex-B access units.
 *
 * <p>The requested size is a TARGET. {@link #select} checks the encoder's real capabilities
 * and, when the target is not supported, scales it down while keeping the aspect ratio, so any
 * resolution change is intentional, happens in the encoder, and is reported (never a crop).
 */
public final class H264Encoder {

    private static final String MIME = MediaFormat.MIMETYPE_VIDEO_AVC;

    public interface Listener {
        /** SPS+PPS in Annex-B form; called whenever the encoder (re)announces its configuration. */
        void onCodecConfig(byte[] annexB);

        void onFrame(byte[] annexB, long ptsUs, boolean keyFrame);

        void onOutputFormat(MediaFormat format);

        void onEncoderError(Exception error);
    }

    /** Encoder choice for a target size/rate. */
    public static final class Selection {
        public final String codecName;
        public final boolean hardware;
        public final int width;
        public final int height;
        public final int fps;
        public final boolean adjusted;
        public final String reason;

        Selection(String codecName, boolean hardware, int width, int height, int fps, boolean adjusted, String reason) {
            this.codecName = codecName;
            this.hardware = hardware;
            this.width = width;
            this.height = height;
            this.fps = fps;
            this.adjusted = adjusted;
            this.reason = reason;
        }
    }

    private MediaCodec codec;
    private Surface inputSurface;
    private Thread drainThread;
    private volatile boolean running;
    private byte[] lastConfig;
    private String profileName = "default";
    private int level = -1;
    private boolean vbr;

    public static Selection select(int targetWidth, int targetHeight, int fps) {
        List<MediaCodecInfo> candidates = new ArrayList<>();
        for (MediaCodecInfo info : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
            if (!info.isEncoder()) continue;
            if (Arrays.asList(info.getSupportedTypes()).contains(MIME)) candidates.add(info);
        }
        if (candidates.isEmpty()) throw new IllegalStateException("no H.264 encoder on this device");
        // Hardware encoders first: they keep the MR app's CPU budget intact.
        candidates.sort((a, b) -> Boolean.compare(b.isHardwareAccelerated(), a.isHardwareAccelerated()));

        for (MediaCodecInfo info : candidates) {
            MediaCodecInfo.VideoCapabilities caps = info.getCapabilitiesForType(MIME).getVideoCapabilities();
            if (caps.areSizeAndRateSupported(targetWidth, targetHeight, fps)) {
                return new Selection(info.getName(), info.isHardwareAccelerated(), targetWidth, targetHeight, fps, false, null);
            }
        }
        // Target not supported: scale down, aspect preserved, aligned to the encoder's grid.
        double[] scales = {0.875, 0.75, 2.0 / 3.0, 0.5};
        for (MediaCodecInfo info : candidates) {
            MediaCodecInfo.VideoCapabilities caps = info.getCapabilitiesForType(MIME).getVideoCapabilities();
            int wa = Math.max(2, caps.getWidthAlignment());
            int ha = Math.max(2, caps.getHeightAlignment());
            for (double s : scales) {
                int w = align((int) Math.round(targetWidth * s), wa);
                int h = align((int) Math.round(targetHeight * s), ha);
                if (caps.areSizeAndRateSupported(w, h, fps)) {
                    return new Selection(info.getName(), info.isHardwareAccelerated(), w, h, fps, true,
                            "target " + targetWidth + "x" + targetHeight + "@" + fps + " unsupported by " + info.getName());
                }
            }
        }
        MediaCodecInfo first = candidates.get(0);
        return new Selection(first.getName(), first.isHardwareAccelerated(), targetWidth, targetHeight, fps, false,
                "capabilities did not confirm target; trying it anyway");
    }

    private static int align(int value, int alignment) {
        return Math.max(alignment, (value / alignment) * alignment);
    }

    /** Configures and starts the encoder; returns the input Surface to hand to the VirtualDisplay. */
    public Surface start(Selection selection, int bitrate, int iFrameIntervalSeconds, Listener listener) throws IOException {
        codec = MediaCodec.createByCodecName(selection.codecName);
        MediaCodecInfo.CodecCapabilities caps = codec.getCodecInfo().getCapabilitiesForType(MIME);

        MediaFormat format = baseFormat(selection, bitrate, iFrameIntervalSeconds, caps);
        int[] profile = chooseProfile(caps);
        if (profile != null) {
            format.setInteger(MediaFormat.KEY_PROFILE, profile[0]);
            format.setInteger(MediaFormat.KEY_LEVEL, profile[1]);
        }
        try {
            codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            if (profile != null) {
                profileName = profileName(profile[0]);
                level = profile[1];
            }
        } catch (RuntimeException firstAttempt) {
            // Some encoders reject explicit profile/level or optional keys; retry with the minimum set.
            codec.reset();
            format = baseFormat(selection, bitrate, iFrameIntervalSeconds, caps);
            format.setInteger(MediaFormat.KEY_PREPEND_HEADER_TO_SYNC_FRAMES, 0);
            codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            profileName = "default";
            level = -1;
        }
        inputSurface = codec.createInputSurface();
        codec.start();
        running = true;
        drainThread = new Thread(() -> drain(listener), "navika-h264-drain");
        drainThread.start();
        return inputSurface;
    }

    private MediaFormat baseFormat(Selection s, int bitrate, int iFrameIntervalSeconds, MediaCodecInfo.CodecCapabilities caps) {
        MediaFormat f = MediaFormat.createVideoFormat(MIME, s.width, s.height);
        f.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
        f.setInteger(MediaFormat.KEY_BIT_RATE, bitrate);
        vbr = caps.getEncoderCapabilities().isBitrateModeSupported(MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_VBR);
        if (vbr) f.setInteger(MediaFormat.KEY_BITRATE_MODE, MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_VBR);
        f.setInteger(MediaFormat.KEY_FRAME_RATE, s.fps);
        f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, iFrameIntervalSeconds);
        f.setInteger(MediaFormat.KEY_PRIORITY, 0); // realtime
        f.setInteger(MediaFormat.KEY_MAX_B_FRAMES, 0); // decode order == display order for the browser
        f.setInteger(MediaFormat.KEY_PREPEND_HEADER_TO_SYNC_FRAMES, 1);
        // The compositor runs at 72-120 Hz; cap what reaches the encoder at the target rate.
        f.setFloat("max-fps-to-encoder", s.fps);
        // Keep producing frames on a static scene so late viewers and recordings don't stall.
        f.setLong(MediaFormat.KEY_REPEAT_PREVIOUS_FRAME_AFTER, 100_000L);
        return f;
    }

    /** Returns {profile, level} preferring High, then Main, then Baseline; null if none listed. */
    private static int[] chooseProfile(MediaCodecInfo.CodecCapabilities caps) {
        int[] order = {
                MediaCodecInfo.CodecProfileLevel.AVCProfileHigh,
                MediaCodecInfo.CodecProfileLevel.AVCProfileMain,
                MediaCodecInfo.CodecProfileLevel.AVCProfileBaseline,
        };
        for (int wanted : order) {
            int bestLevel = -1;
            for (MediaCodecInfo.CodecProfileLevel pl : caps.profileLevels) {
                if (pl.profile == wanted && pl.level > bestLevel) bestLevel = pl.level;
            }
            if (bestLevel > 0) return new int[]{wanted, bestLevel};
        }
        return null;
    }

    private static String profileName(int profile) {
        switch (profile) {
            case MediaCodecInfo.CodecProfileLevel.AVCProfileHigh: return "high";
            case MediaCodecInfo.CodecProfileLevel.AVCProfileMain: return "main";
            case MediaCodecInfo.CodecProfileLevel.AVCProfileBaseline: return "baseline";
            default: return "profile-" + profile;
        }
    }

    private void drain(Listener listener) {
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        try {
            while (running) {
                int index = codec.dequeueOutputBuffer(info, 10_000);
                if (index == MediaCodec.INFO_TRY_AGAIN_LATER) continue;
                if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    MediaFormat out = codec.getOutputFormat();
                    listener.onOutputFormat(out);
                    byte[] csd = concat(out.getByteBuffer("csd-0"), out.getByteBuffer("csd-1"));
                    if (csd.length > 0) emitConfig(csd, listener);
                    continue;
                }
                if (index < 0) continue;
                ByteBuffer buffer = codec.getOutputBuffer(index);
                if (buffer != null && info.size > 0) {
                    byte[] data = new byte[info.size];
                    buffer.position(info.offset);
                    buffer.limit(info.offset + info.size);
                    buffer.get(data);
                    if ((info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) != 0) {
                        emitConfig(data, listener);
                    } else {
                        listener.onFrame(data, info.presentationTimeUs, (info.flags & MediaCodec.BUFFER_FLAG_KEY_FRAME) != 0);
                    }
                }
                codec.releaseOutputBuffer(index, false);
                if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) break;
            }
        } catch (RuntimeException e) {
            if (running) listener.onEncoderError(e);
        }
    }

    private void emitConfig(byte[] config, Listener listener) {
        if (lastConfig != null && Arrays.equals(lastConfig, config)) return;
        lastConfig = config;
        listener.onCodecConfig(config);
    }

    private static byte[] concat(ByteBuffer... parts) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        for (ByteBuffer part : parts) {
            if (part == null) continue;
            ByteBuffer copy = part.duplicate();
            byte[] bytes = new byte[copy.remaining()];
            copy.get(bytes);
            out.write(bytes, 0, bytes.length);
        }
        return out.toByteArray();
    }

    /** Asks the encoder for an IDR as soon as possible (e.g. a viewer joined or dropped frames). */
    public void requestSyncFrame() {
        MediaCodec c = codec;
        if (c == null || !running) return;
        Bundle params = new Bundle();
        params.putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0);
        try {
            c.setParameters(params);
        } catch (IllegalStateException ignored) {
            // Codec is stopping; nothing to do.
        }
    }

    public String profileName() {
        return profileName;
    }

    public int level() {
        return level;
    }

    public boolean isVbr() {
        return vbr;
    }

    /** Stops draining and releases the codec and its input surface. Detach the VirtualDisplay first. */
    public void release() {
        running = false;
        Thread t = drainThread;
        if (t != null) {
            try {
                t.join(1000);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }
        if (codec != null) {
            try {
                codec.stop();
            } catch (RuntimeException ignored) {
                // Already stopped or in error state.
            }
            codec.release();
            codec = null;
        }
        if (inputSurface != null) {
            inputSurface.release();
            inputSurface = null;
        }
    }
}
