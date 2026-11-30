package com.navika.cast.probe;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.media.Image;
import android.media.ImageReader;
import android.media.MediaFormat;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.Surface;

import com.navika.cast.capture.ProjectionSession;
import com.navika.cast.encode.H264Encoder;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.PrintWriter;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * Gate G1 measurement run. Everything reported here is measured on the device; nothing about
 * resolution, aspect or frame rate is assumed.
 *
 * <ul>
 *   <li>Stage A: for each requested surface size, an ImageReader receives the projection for
 *       measure_ms. Records delivered frame rate, where the picture lands (content box, letter/
 *       pillarbox) and saves one PNG for human review. A square surface exposes the source's
 *       native aspect.</li>
 *   <li>Stage B: the same VirtualDisplay is pointed at the real H.264 encoder for duration_s.
 *       Writes capture.h264 (Annex-B) + frames.csv and reports encoder facts and achieved rates.</li>
 * </ul>
 */
public final class ProbeService extends Service {

    static final String EXTRA_RESULT_CODE = "navika.result_code";
    static final String EXTRA_RESULT_DATA = "navika.result_data";
    static final String EXTRA_CONSENT_VARIANT = "navika.consent_variant";

    private static final String TAG = "NavikaCastProbe";
    private static final String CHANNEL_ID = "navika_cast_probe";
    private static final int NOTIFICATION_ID = 1;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final long startedAtMs = SystemClock.elapsedRealtime();
    private final JSONArray events = new JSONArray();
    private final JSONArray errors = new JSONArray();
    private final JSONArray contentResizes = new JSONArray();

    private HandlerThread workerThread;
    private HandlerThread callbackThread;
    private Handler callbackHandler;
    private boolean busy;
    private volatile boolean releasing;
    private volatile boolean projectionStoppedEarly;
    private volatile boolean encoderFailed;
    private volatile int contentWidth = -1;
    private volatile int contentHeight = -1;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null || busy) return START_NOT_STICKY;
        busy = true;
        // Must be in the foreground with type mediaProjection BEFORE getMediaProjection (Android 14).
        startForeground(NOTIFICATION_ID, buildNotification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);

        ProbeConfig config = ProbeConfig.from(intent);
        int resultCode = intent.getIntExtra(EXTRA_RESULT_CODE, 0);
        @SuppressWarnings("deprecation") // typed overload is API 33+, minSdk is 32
        Intent consent = intent.getParcelableExtra(EXTRA_RESULT_DATA);
        String variant = intent.getStringExtra(EXTRA_CONSENT_VARIANT);

        callbackThread = new HandlerThread("probe-callbacks");
        callbackThread.start();
        callbackHandler = new Handler(callbackThread.getLooper());
        workerThread = new HandlerThread("probe-worker");
        workerThread.start();
        new Handler(workerThread.getLooper()).post(() -> {
            try {
                run(config, resultCode, consent, variant);
            } finally {
                mainHandler.post(this::shutdown);
            }
        });
        return START_NOT_STICKY;
    }

    private void shutdown() {
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
    }

    @Override
    public void onDestroy() {
        if (workerThread != null) workerThread.quitSafely();
        if (callbackThread != null) callbackThread.quitSafely();
        super.onDestroy();
    }

    private Notification buildNotification() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL_ID, "NAVIKA Cast probe", NotificationManager.IMPORTANCE_LOW));
        return new Notification.Builder(this, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.presence_video_online)
                .setContentTitle("NAVIKA Cast probe")
                .setContentText("Measuring the headset cast view")
                .setOngoing(true)
                .build();
    }

    // ---------------------------------------------------------------- run

    private void run(ProbeConfig config, int resultCode, Intent consent, String variant) {
        File dir = ProbeResults.runDir(this, config.runId);
        JSONObject result = new JSONObject();
        ProjectionSession session = null;
        int dpi = 320;
        try {
            result.put("schema", ProbeResults.SCHEMA);
            result.put("runId", config.runId);
            result.put("startedAt", ProbeResults.isoNow());
            result.put("projection", "MediaProjection");
            result.put("consent", "granted");
            result.put("consentVariant", variant);
            result.put("device", ProbeResults.deviceInfo());
            JSONObject display = ProbeResults.defaultDisplay(this);
            result.put("defaultDisplay", display);
            dpi = display.optInt("densityDpi", dpi);
            JSONObject requested = new JSONObject();
            requested.put("width", config.width);
            requested.put("height", config.height);
            requested.put("fps", config.fps);
            requested.put("bitrate", config.bitrate);
            requested.put("durationS", config.durationS);
            requested.put("iFrameIntervalS", config.iFrameIntervalS);
            JSONArray sizes = new JSONArray();
            for (int[] s : config.stageASizes) sizes.put(s[0] + "x" + s[1]);
            requested.put("stageASizes", sizes);
            result.put("requested", requested);

            session = ProjectionSession.open(this, resultCode, consent, projectionListener(), callbackHandler);
            event("projection_started", null);

            JSONArray stageA = new JSONArray();
            Boolean resizeSupported = null;
            for (int[] size : config.stageASizes) {
                if (projectionStoppedEarly) break;
                boolean firstSurface = !session.hasDisplay();
                JSONObject entry = measureSurface(session, size[0], size[1], dpi, config, dir);
                if (!firstSurface) {
                    boolean worked = !entry.has("retargetError") && entry.optInt("framesReceived") > 0;
                    resizeSupported = (resizeSupported == null || resizeSupported) && worked;
                }
                stageA.put(entry);
            }
            result.put("stageA", stageA);
            result.put("resizeSupported", resizeSupported == null ? JSONObject.NULL : resizeSupported);

            if (!projectionStoppedEarly) {
                result.put("stageB", encode(session, config, dpi, dir));
            }
        } catch (Exception e) {
            error("run", e);
        } finally {
            releasing = true;
            if (session != null) {
                try {
                    session.release();
                } catch (RuntimeException e) {
                    error("release", e);
                }
            }
        }
        try {
            if (contentWidth > 0) {
                JSONObject cs = new JSONObject();
                cs.put("width", contentWidth);
                cs.put("height", contentHeight);
                result.put("capturedContentSize", cs);
            } else {
                result.put("capturedContentSize", JSONObject.NULL);
            }
            result.put("capturedContentResizeEvents", contentResizes);
            result.put("projectionStoppedEarly", projectionStoppedEarly);
            result.put("events", events);
            result.put("errors", errors);
            result.put("completed", errors.length() == 0 && !projectionStoppedEarly && !encoderFailed);
            result.put("finishedAt", ProbeResults.isoNow());
            ProbeResults.write(dir, "result.json", result);
        } catch (IOException | JSONException e) {
            Log.e(TAG, "could not write result", e);
        }
    }

    private ProjectionSession.Listener projectionListener() {
        return new ProjectionSession.Listener() {
            @Override
            public void onProjectionStopped() {
                if (!releasing) projectionStoppedEarly = true;
                event(releasing ? "projection_released" : "projection_stopped_by_system", null);
            }

            @Override
            public void onCapturedContentResize(int width, int height) {
                contentWidth = width;
                contentHeight = height;
                event("captured_content_resize", width + "x" + height);
                synchronized (contentResizes) {
                    contentResizes.put(width + "x" + height);
                }
            }

            @Override
            public void onCapturedContentVisibilityChanged(boolean visible) {
                event("captured_content_visibility", String.valueOf(visible));
            }
        };
    }

    // ---------------------------------------------------------------- stage A

    private JSONObject measureSurface(ProjectionSession session, int w, int h, int dpi,
                                      ProbeConfig config, File dir) throws JSONException, InterruptedException {
        JSONObject entry = new JSONObject();
        entry.put("requestedWidth", w);
        entry.put("requestedHeight", h);
        ImageReader reader = ImageReader.newInstance(w, h, PixelFormat.RGBA_8888, 3);
        List<Long> timestamps = Collections.synchronizedList(new ArrayList<>());
        CountDownLatch done = new CountDownLatch(1);
        FrameAnalyzer.Analysis[] analysis = new FrameAnalyzer.Analysis[1];
        long[] firstFrameAt = {-1};

        reader.setOnImageAvailableListener(r -> {
            Image image;
            try {
                image = r.acquireNextImage();
            } catch (IllegalStateException e) {
                return;
            }
            if (image == null) return;
            try {
                if (done.getCount() == 0) return;
                long now = SystemClock.elapsedRealtime();
                if (firstFrameAt[0] < 0) firstFrameAt[0] = now;
                timestamps.add(image.getTimestamp());
                if (now - firstFrameAt[0] >= config.measureMs) {
                    analysis[0] = FrameAnalyzer.analyze(image, true);
                    done.countDown();
                }
            } catch (RuntimeException e) {
                error("stageA analyze " + w + "x" + h, e);
                done.countDown();
            } finally {
                image.close();
            }
        }, callbackHandler);

        try {
            if (!session.hasDisplay()) {
                session.attach("navika-cast-probe", w, h, dpi, reader.getSurface());
            } else {
                session.retarget(w, h, dpi, reader.getSurface());
            }
        } catch (RuntimeException e) {
            entry.put("retargetError", e.getClass().getSimpleName() + ": " + e.getMessage());
            reader.close();
            return entry;
        }

        boolean finished = done.await(config.measureMs + 4000L, TimeUnit.MILLISECONDS);
        session.detachSurface();
        reader.setOnImageAvailableListener(null, null);
        reader.close();

        List<Long> ts;
        synchronized (timestamps) {
            ts = new ArrayList<>(timestamps);
        }
        entry.put("framesReceived", ts.size());
        entry.put("timedOut", !finished);
        addIntervalStats(entry, ts, 1_000_000.0);
        if (analysis[0] != null) {
            JSONObject a = analysis[0].toJson();
            for (java.util.Iterator<String> it = a.keys(); it.hasNext(); ) {
                String k = it.next();
                entry.put(k, a.get(k));
            }
            String png = "stageA_" + w + "x" + h + ".png";
            try (FileOutputStream out = new FileOutputStream(new File(dir, png))) {
                analysis[0].bitmap.compress(Bitmap.CompressFormat.PNG, 100, out);
                entry.put("png", png);
            } catch (IOException e) {
                error("png " + png, e);
            } finally {
                analysis[0].bitmap.recycle();
            }
        }
        event("stage_a_measured", w + "x" + h + " frames=" + ts.size());
        return entry;
    }

    // ---------------------------------------------------------------- stage B

    private JSONObject encode(ProjectionSession session, ProbeConfig config, int dpi, File dir) throws Exception {
        JSONObject stage = new JSONObject();
        H264Encoder.Selection sel = H264Encoder.select(config.width, config.height, config.fps);
        JSONObject selection = new JSONObject();
        selection.put("codec", sel.codecName);
        selection.put("hardware", sel.hardware);
        selection.put("width", sel.width);
        selection.put("height", sel.height);
        selection.put("fps", sel.fps);
        selection.put("adjusted", sel.adjusted);
        selection.put("reason", sel.reason == null ? JSONObject.NULL : sel.reason);
        stage.put("selection", selection);
        stage.put("targetBitrate", config.bitrate);

        EncodeStats stats = new EncodeStats();
        H264Encoder encoder = new H264Encoder();
        File h264File = new File(dir, "capture.h264");
        try (FileOutputStream h264 = new FileOutputStream(h264File);
             PrintWriter csv = new PrintWriter(new File(dir, "frames.csv"), "UTF-8")) {
            csv.println("index,pts_us,bytes,key,arrival_ms");
            Surface input = encoder.start(sel, config.bitrate, config.iFrameIntervalS, new H264Encoder.Listener() {
                @Override
                public void onCodecConfig(byte[] annexB) {
                    synchronized (stats) {
                        stats.configs++;
                        write(h264, annexB);
                    }
                }

                @Override
                public void onFrame(byte[] annexB, long ptsUs, boolean keyFrame) {
                    long arrival = SystemClock.elapsedRealtime() - startedAtMs;
                    synchronized (stats) {
                        write(h264, annexB);
                        csv.println(stats.frames + "," + ptsUs + "," + annexB.length + "," + (keyFrame ? 1 : 0) + "," + arrival);
                        stats.add(ptsUs, annexB.length, keyFrame, arrival);
                    }
                }

                @Override
                public void onOutputFormat(MediaFormat format) {
                    synchronized (stats) {
                        stats.outputFormat = format;
                    }
                }

                @Override
                public void onEncoderError(Exception error) {
                    encoderFailed = true;
                    error("encoder", error);
                }
            });
            stage.put("profile", encoder.profileName());
            stage.put("level", encoder.level());
            stage.put("bitrateMode", encoder.isVbr() ? "vbr" : "default");

            if (!session.hasDisplay()) {
                session.attach("navika-cast-probe", sel.width, sel.height, dpi, input);
            } else {
                session.retarget(sel.width, sel.height, dpi, input);
            }
            event("stage_b_started", sel.width + "x" + sel.height + "@" + sel.fps + " " + sel.codecName);

            long durationMs = config.durationS * 1000L;
            long begin = SystemClock.elapsedRealtime();
            boolean syncRequested = false;
            while (SystemClock.elapsedRealtime() - begin < durationMs && !projectionStoppedEarly && !encoderFailed) {
                if (!syncRequested && SystemClock.elapsedRealtime() - begin >= durationMs / 2) {
                    syncRequested = true;
                    synchronized (stats) {
                        stats.syncRequestedAt = SystemClock.elapsedRealtime() - startedAtMs;
                    }
                    encoder.requestSyncFrame();
                    event("keyframe_requested", null);
                }
                Thread.sleep(100);
            }
            session.detachSurface();
            event("stage_b_stopped", null);
        } finally {
            encoder.release();
        }

        synchronized (stats) {
            stage.put("file", h264File.getName());
            stats.writeTo(stage, config.durationS);
        }
        return stage;
    }

    private static void write(FileOutputStream out, byte[] data) {
        try {
            out.write(data);
        } catch (IOException e) {
            throw new IllegalStateException("capture write failed", e);
        }
    }

    /** Encoder output statistics (guarded by its own monitor). */
    private static final class EncodeStats {
        int configs;
        long frames;
        long keyFrames;
        long bytes;
        long firstPts = -1;
        long lastPts = -1;
        final List<Long> ptsList = new ArrayList<>();
        long syncRequestedAt = -1;
        long firstKeyAfterSyncAt = -1;
        MediaFormat outputFormat;

        void add(long ptsUs, int size, boolean key, long arrivalMs) {
            frames++;
            bytes += size;
            if (key) {
                keyFrames++;
                if (syncRequestedAt >= 0 && firstKeyAfterSyncAt < 0 && arrivalMs >= syncRequestedAt) {
                    firstKeyAfterSyncAt = arrivalMs;
                }
            }
            if (firstPts < 0) firstPts = ptsUs;
            lastPts = ptsUs;
            ptsList.add(ptsUs);
        }

        void writeTo(JSONObject o, int durationS) throws JSONException {
            o.put("configs", configs);
            o.put("frames", frames);
            o.put("keyFrames", keyFrames);
            o.put("bytes", bytes);
            double spanS = (lastPts - firstPts) / 1_000_000.0;
            o.put("ptsSpanS", spanS);
            o.put("achievedFps", spanS > 0 ? (frames - 1) / spanS : JSONObject.NULL);
            o.put("achievedBitrate", spanS > 0 ? (long) (bytes * 8 / spanS) : JSONObject.NULL);
            addIntervalStats(o, ptsList, 1000.0);
            JSONObject kf = new JSONObject();
            kf.put("requestedAtMs", syncRequestedAt);
            kf.put("honored", firstKeyAfterSyncAt >= 0);
            kf.put("latencyMs", firstKeyAfterSyncAt >= 0 ? firstKeyAfterSyncAt - syncRequestedAt : JSONObject.NULL);
            o.put("keyframeRequest", kf);
            if (outputFormat != null) {
                JSONObject f = new JSONObject();
                for (String key : new String[]{MediaFormat.KEY_WIDTH, MediaFormat.KEY_HEIGHT,
                        "crop-left", "crop-top", "crop-right", "crop-bottom", MediaFormat.KEY_MIME}) {
                    if (!outputFormat.containsKey(key)) continue;
                    if (MediaFormat.KEY_MIME.equals(key)) f.put(key, outputFormat.getString(key));
                    else f.put(key, outputFormat.getInteger(key));
                }
                o.put("outputFormat", f);
            }
        }
    }

    // ---------------------------------------------------------------- helpers

    /** Adds interval p50/p95/max (ms) and the implied fps from a list of monotonically increasing timestamps. */
    private static void addIntervalStats(JSONObject o, List<Long> stamps, double unitsPerMs) throws JSONException {
        if (stamps.size() < 2) {
            o.put("deliveredFps", JSONObject.NULL);
            return;
        }
        List<Double> intervals = new ArrayList<>();
        for (int i = 1; i < stamps.size(); i++) intervals.add((stamps.get(i) - stamps.get(i - 1)) / unitsPerMs);
        List<Double> sorted = new ArrayList<>(intervals);
        Collections.sort(sorted);
        double spanMs = (stamps.get(stamps.size() - 1) - stamps.get(0)) / unitsPerMs;
        o.put("deliveredFps", spanMs > 0 ? (stamps.size() - 1) * 1000.0 / spanMs : JSONObject.NULL);
        o.put("intervalP50Ms", sorted.get(sorted.size() / 2));
        o.put("intervalP95Ms", sorted.get(Math.min(sorted.size() - 1, (int) Math.ceil(sorted.size() * 0.95) - 1)));
        o.put("intervalMaxMs", sorted.get(sorted.size() - 1));
    }

    private void event(String name, String detail) {
        try {
            JSONObject e = new JSONObject();
            e.put("tMs", SystemClock.elapsedRealtime() - startedAtMs);
            e.put("event", name);
            if (detail != null) e.put("detail", detail);
            synchronized (events) {
                events.put(e);
            }
        } catch (JSONException ignored) {
            // Event log is best effort.
        }
        Log.i(TAG, name + (detail != null ? " " + detail : ""));
    }

    private void error(String where, Throwable t) {
        Log.e(TAG, where, t);
        try {
            JSONObject e = new JSONObject();
            e.put("where", where);
            e.put("type", t.getClass().getName());
            e.put("message", String.valueOf(t.getMessage()));
            synchronized (errors) {
                errors.put(e);
            }
        } catch (JSONException ignored) {
            // Already logged to logcat.
        }
    }
}
