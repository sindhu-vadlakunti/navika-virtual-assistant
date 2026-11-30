package com.navika.cast;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.hardware.display.DisplayManager;
import android.media.MediaFormat;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.Looper;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.Display;
import android.view.Surface;

import com.navika.cast.capture.ProjectionSession;
import com.navika.cast.encode.H264Encoder;
import com.navika.cast.transport.Ncp;
import com.navika.cast.transport.NcpServer;

import org.json.JSONException;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.util.UUID;

/**
 * Headless NAVIKA cast service: MediaProjection → one VirtualDisplay → hardware H.264 →
 * NCP/1 on 127.0.0.1 (reached by the PC through `adb forward` on the USB cable).
 *
 * <p>Lifecycle (Android 14 / Horizon OS order, verified by the G1 probe):
 * startForeground(mediaProjection) → getMediaProjection → registerCallback → encoder →
 * createVirtualDisplay. Exactly one session exists; a new START ends the previous one first.
 * Every end path (gateway STOP, wearer stops sharing / quits from the Horizon menu, encoder
 * failure, no PC for the grace period, service destroyed) goes through {@link Session#end},
 * which releases VirtualDisplay → encoder → projection → socket, then stops the service.
 */
public final class CastService extends Service {

    static final String ACTION_START = "com.navika.cast.action.START";
    static final String ACTION_DENIED = "com.navika.cast.action.DENIED";
    static final String EXTRA_RESULT_CODE = "navika.result_code";
    static final String EXTRA_RESULT_DATA = "navika.result_data";

    private static final String TAG = "NavikaCast";
    private static final String CHANNEL_ID = "navika_cast";
    private static final int NOTIFICATION_ID = 1;
    /** How long a denial is reported to the gateway before the service exits. */
    private static final long DENIED_REPORT_MS = 15_000;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private HandlerThread callbackThread;
    private Handler callbackHandler;
    private Session session;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onCreate() {
        super.onCreate();
        callbackThread = new HandlerThread("navika-cast-callbacks");
        callbackThread.start();
        callbackHandler = new Handler(callbackThread.getLooper());
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) {
            stopSelf();
            return START_NOT_STICKY;
        }
        CastConfig config = CastConfig.from(intent);
        if (!config.valid()) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (ACTION_START.equals(intent.getAction())) {
            // Must be in the foreground with type mediaProjection BEFORE getMediaProjection.
            startForeground(NOTIFICATION_ID, buildNotification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
            endCurrent("replaced");
            int resultCode = intent.getIntExtra(EXTRA_RESULT_CODE, 0);
            @SuppressWarnings("deprecation") // typed overload is API 33+, minSdk is 32
            Intent consent = intent.getParcelableExtra(EXTRA_RESULT_DATA);
            session = new Session(config);
            session.startCapture(resultCode, consent);
        } else if (ACTION_DENIED.equals(intent.getAction())) {
            endCurrent("replaced");
            session = new Session(config);
            session.reportDenied();
        } else {
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    private void endCurrent(String reason) {
        Session s = session;
        session = null;
        if (s != null) s.end(reason, false);
    }

    @Override
    public void onDestroy() {
        endCurrent("service_destroyed");
        callbackThread.quitSafely();
        super.onDestroy();
    }

    private void sessionEnded(Session s) {
        mainHandler.post(() -> {
            if (session == s) session = null;
            if (session == null) {
                stopForeground(STOP_FOREGROUND_REMOVE);
                stopSelf();
            }
        });
    }

    private Notification buildNotification() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL_ID, "NAVIKA Cast", NotificationManager.IMPORTANCE_LOW));
        return new Notification.Builder(this, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.presence_video_online)
                .setContentTitle("NAVIKA Cast")
                .setContentText("Sharing the headset view with the NAVIKA PC over USB")
                .setOngoing(true)
                .build();
    }

    private int densityDpi() {
        Display display = getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY);
        if (display == null) return 320;
        DisplayMetrics m = new DisplayMetrics();
        display.getRealMetrics(m);
        return m.densityDpi > 0 ? m.densityDpi : 320;
    }

    /** One consent → one projection → one VirtualDisplay → one encoder → one NCP server. */
    private final class Session implements NcpServer.Listener, ProjectionSession.Listener, H264Encoder.Listener {
        private final CastConfig config;
        private final String sessionId = UUID.randomUUID().toString();
        private final NcpServer server;
        private ProjectionSession projection;
        private H264Encoder encoder;
        private H264Encoder.Selection selection;
        private boolean ended;

        Session(CastConfig config) {
            this.config = config;
            this.server = new NcpServer(config.port, config.token, config.graceMs, config.clientDeadMs, this);
        }

        void startCapture(int resultCode, Intent consent) {
            try {
                server.start();
                projection = ProjectionSession.open(CastService.this, resultCode, consent, this, callbackHandler);
                selection = H264Encoder.select(config.width, config.height, config.fps);
                encoder = new H264Encoder();
                Surface input = encoder.start(selection, config.bitrate, config.iFrameIntervalS, this);
                projection.attach("navika-cast", selection.width, selection.height, densityDpi(), input);
                server.setHello(hello("streaming"));
                Log.i(TAG, "casting " + selection.width + "x" + selection.height + "@" + selection.fps + " via " + selection.codecName);
            } catch (Exception e) {
                Log.e(TAG, "cast start failed", e);
                event("start_failed", e.getClass().getSimpleName() + ": " + e.getMessage());
                end("start_failed", true);
            }
        }

        void reportDenied() {
            try {
                server.start();
                server.setHello(hello("denied"));
                event("consent_denied", null);
                mainHandler.postDelayed(() -> end("consent_denied", true), DENIED_REPORT_MS);
            } catch (Exception e) {
                end("consent_denied", true);
            }
        }

        synchronized void end(String reason, boolean notifyService) {
            if (ended) return;
            ended = true;
            event("stopping", reason);
            try {
                if (projection != null) projection.releaseDisplay();
            } catch (RuntimeException e) {
                Log.w(TAG, "display release", e);
            }
            if (encoder != null) encoder.release();
            try {
                if (projection != null) projection.release();
            } catch (RuntimeException e) {
                Log.w(TAG, "projection release", e);
            }
            server.close(500);
            Log.i(TAG, "session ended: " + reason);
            if (notifyService) sessionEnded(this);
        }

        private byte[] hello(String state) {
            JSONObject h = new JSONObject();
            try {
                h.put("proto", Ncp.PROTOCOL);
                h.put("state", state);
                h.put("version_code", BuildConfig.VERSION_CODE);
                h.put("version_name", BuildConfig.VERSION_NAME);
                h.put("session_id", sessionId);
                JSONObject device = new JSONObject();
                device.put("model", Build.MODEL);
                device.put("product", Build.PRODUCT);
                device.put("sdk", Build.VERSION.SDK_INT);
                device.put("build", Build.DISPLAY);
                h.put("device", device);
                JSONObject target = new JSONObject();
                target.put("width", config.width);
                target.put("height", config.height);
                target.put("fps", config.fps);
                target.put("bitrate", config.bitrate);
                h.put("target", target);
                if (selection != null) {
                    JSONObject enc = new JSONObject();
                    enc.put("name", selection.codecName);
                    enc.put("hardware", selection.hardware);
                    enc.put("profile", encoder != null ? encoder.profileName() : JSONObject.NULL);
                    enc.put("level", encoder != null ? encoder.level() : JSONObject.NULL);
                    enc.put("adjusted", selection.adjusted);
                    if (selection.reason != null) enc.put("adjust_reason", selection.reason);
                    h.put("encoder", enc);
                    JSONObject actual = new JSONObject();
                    actual.put("width", selection.width);
                    actual.put("height", selection.height);
                    actual.put("fps", selection.fps);
                    h.put("actual", actual);
                }
            } catch (JSONException ignored) {
                // Fields are primitives; cannot fail in practice.
            }
            return h.toString().getBytes(StandardCharsets.UTF_8);
        }

        private void event(String name, String detail) {
            try {
                JSONObject e = new JSONObject();
                e.put("event", name);
                e.put("session_id", sessionId);
                if (detail != null) e.put("detail", detail);
                server.sendEvent(e.toString().getBytes(StandardCharsets.UTF_8));
            } catch (JSONException ignored) {
                // Best effort.
            }
        }

        // ---- NcpServer.Listener
        @Override
        public void onKeyframeRequested() {
            H264Encoder e = encoder;
            if (e != null) e.requestSyncFrame();
        }

        @Override
        public void onStopRequested() {
            callbackHandler.post(() -> end("stop_requested", true));
        }

        @Override
        public void onIdleTimeout() {
            callbackHandler.post(() -> end("no_client", true));
        }

        // ---- ProjectionSession.Listener
        @Override
        public void onProjectionStopped() {
            // The wearer stopped sharing / quit the app from the Horizon menu, or another app
            // started projecting. Consent cannot be reused: the gateway must start a new session.
            callbackHandler.post(() -> end("projection_stopped", true));
        }

        @Override
        public void onCapturedContentResize(int width, int height) {
            // On Horizon OS this reports the panel size (3664x1920), not the cast view; ignored.
        }

        @Override
        public void onCapturedContentVisibilityChanged(boolean visible) {
            event("content_visibility", String.valueOf(visible));
        }

        // ---- H264Encoder.Listener
        @Override
        public void onCodecConfig(byte[] annexB) {
            H264Encoder.Selection s = selection;
            if (s == null) return;
            server.setConfig(Ncp.config(s.width, s.height, s.fps, annexB));
        }

        @Override
        public void onFrame(byte[] annexB, long ptsUs, boolean keyFrame) {
            server.offerFrame(keyFrame, ptsUs, annexB);
        }

        @Override
        public void onOutputFormat(MediaFormat format) {
            // Actual size is also visible to the PC from the SPS; nothing else to do here.
        }

        @Override
        public void onEncoderError(Exception error) {
            Log.e(TAG, "encoder failed", error);
            callbackHandler.post(() -> {
                event("encoder_error", String.valueOf(error.getMessage()));
                end("encoder_error", true);
            });
        }
    }
}
