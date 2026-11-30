package com.navika.cast.capture;

import android.content.Context;
import android.content.Intent;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Handler;
import android.view.Surface;

/**
 * One MediaProjection session plus its single VirtualDisplay.
 *
 * <p>Horizon OS rules this class enforces (Meta "MediaProjection API on Meta Quest" doc
 * plus Android 14 platform rules):
 * <ul>
 *   <li>The consent result Intent is single-use: {@link #open} must be called once per consent,
 *       from a service that is already in the foreground with type mediaProjection.</li>
 *   <li>The callback is registered before the VirtualDisplay is created (Android 14 requirement).</li>
 *   <li>A projection may create only ONE VirtualDisplay. Changing the consumer (ImageReader to
 *       encoder, or a restarted encoder) goes through {@link #retarget}, never a second display.</li>
 *   <li>On Quest the compositor fills the Surface directly; the VirtualDisplay object itself does
 *       not render, so resize behaviour must be measured on the device, not assumed.</li>
 * </ul>
 */
public final class ProjectionSession {

    public interface Listener {
        /** The system ended the projection (user stopped it, another app projected, device locked). */
        void onProjectionStopped();

        /** Size of the captured content as reported by the platform (API 34+). */
        void onCapturedContentResize(int width, int height);

        void onCapturedContentVisibilityChanged(boolean visible);
    }

    private final MediaProjection projection;
    private VirtualDisplay display;
    private boolean released;

    private ProjectionSession(MediaProjection projection) {
        this.projection = projection;
    }

    public static ProjectionSession open(Context context, int resultCode, Intent consentData,
                                         Listener listener, Handler callbackHandler) {
        MediaProjectionManager manager = context.getSystemService(MediaProjectionManager.class);
        MediaProjection projection = manager.getMediaProjection(resultCode, consentData);
        if (projection == null) {
            throw new IllegalStateException("getMediaProjection returned null (consent not granted or already used)");
        }
        ProjectionSession session = new ProjectionSession(projection);
        projection.registerCallback(new MediaProjection.Callback() {
            @Override
            public void onStop() {
                listener.onProjectionStopped();
            }

            @Override
            public void onCapturedContentResize(int width, int height) {
                listener.onCapturedContentResize(width, height);
            }

            @Override
            public void onCapturedContentVisibilityChanged(boolean isVisible) {
                listener.onCapturedContentVisibilityChanged(isVisible);
            }
        }, callbackHandler);
        return session;
    }

    public boolean hasDisplay() {
        return display != null;
    }

    /** Creates the session's only VirtualDisplay. */
    public void attach(String name, int width, int height, int densityDpi, Surface surface) {
        if (released) throw new IllegalStateException("session released");
        if (display != null) throw new IllegalStateException("VirtualDisplay already created for this projection");
        display = projection.createVirtualDisplay(name, width, height, densityDpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, surface, null, null);
        if (display == null) throw new IllegalStateException("createVirtualDisplay returned null");
    }

    /** Points the existing VirtualDisplay at a new consumer surface and size. */
    public void retarget(int width, int height, int densityDpi, Surface surface) {
        if (display == null) throw new IllegalStateException("no VirtualDisplay attached");
        display.setSurface(null);
        display.resize(width, height, densityDpi);
        display.setSurface(surface);
    }

    /** Detaches the current consumer but keeps the display (and the projection) alive. */
    public void detachSurface() {
        if (display != null) display.setSurface(null);
    }

    /** Stops frames reaching the consumer; call before releasing the encoder/reader. */
    public void releaseDisplay() {
        if (display != null) {
            display.setSurface(null);
            display.release();
            display = null;
        }
    }

    /** Releases the display (if still attached) and ends the projection. Idempotent. */
    public void release() {
        if (released) return;
        released = true;
        releaseDisplay();
        projection.stop();
    }
}
