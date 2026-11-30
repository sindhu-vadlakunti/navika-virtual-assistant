package com.navika.cast.probe;

import android.content.Context;
import android.hardware.display.DisplayManager;
import android.os.Build;
import android.util.DisplayMetrics;
import android.view.Display;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/** Result files: getExternalFilesDir()/runs/&lt;runId&gt;/ so the PC can `adb pull` them. */
final class ProbeResults {

    static final String SCHEMA = "navika-cast-probe/1";

    private ProbeResults() {
    }

    static File runDir(Context context, String runId) {
        File dir = new File(context.getExternalFilesDir(null), "runs/" + runId);
        //noinspection ResultOfMethodCallIgnored
        dir.mkdirs();
        return dir;
    }

    static String isoNow() {
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US);
        f.setTimeZone(TimeZone.getTimeZone("UTC"));
        return f.format(new Date());
    }

    static JSONObject deviceInfo() throws JSONException {
        JSONObject d = new JSONObject();
        d.put("manufacturer", Build.MANUFACTURER);
        d.put("model", Build.MODEL);
        d.put("product", Build.PRODUCT);
        d.put("device", Build.DEVICE);
        d.put("androidVersion", Build.VERSION.RELEASE);
        d.put("sdk", Build.VERSION.SDK_INT);
        d.put("buildId", Build.ID);
        d.put("buildDisplay", Build.DISPLAY);
        d.put("fingerprint", Build.FINGERPRINT);
        return d;
    }

    /** Default-display facts, for context only: on Quest this is the two-eye panel, not the cast view. */
    static JSONObject defaultDisplay(Context context) throws JSONException {
        JSONObject o = new JSONObject();
        DisplayManager dm = context.getSystemService(DisplayManager.class);
        Display display = dm.getDisplay(Display.DEFAULT_DISPLAY);
        if (display == null) return o;
        DisplayMetrics m = new DisplayMetrics();
        display.getRealMetrics(m);
        o.put("width", m.widthPixels);
        o.put("height", m.heightPixels);
        o.put("densityDpi", m.densityDpi);
        o.put("refreshRate", display.getRefreshRate());
        o.put("rotation", display.getRotation());
        return o;
    }

    /** Atomic write: result.json only appears once complete, which is what the PC polls for. */
    static void write(File dir, String name, JSONObject json) throws IOException, JSONException {
        File tmp = new File(dir, name + ".tmp");
        try (FileOutputStream out = new FileOutputStream(tmp)) {
            out.write(json.toString(2).getBytes(StandardCharsets.UTF_8));
            out.getFD().sync();
        }
        File dest = new File(dir, name);
        if (!tmp.renameTo(dest)) throw new IOException("rename failed: " + dest);
    }

    static void writeDenied(Context context, String runId, String consentVariant) {
        try {
            JSONObject r = new JSONObject();
            r.put("schema", SCHEMA);
            r.put("runId", runId);
            r.put("finishedAt", isoNow());
            r.put("projection", "MediaProjection");
            r.put("consent", "denied");
            r.put("consentVariant", consentVariant);
            r.put("device", deviceInfo());
            r.put("completed", false);
            write(runDir(context, runId), "result.json", r);
        } catch (IOException | JSONException ignored) {
            // The PC side reports a timeout if no result file appears.
        }
    }
}
