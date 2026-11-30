package com.navika.cast.probe;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.media.projection.MediaProjectionConfig;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;

/**
 * Invisible activity whose only job is the system MediaProjection consent prompt.
 *
 * <p>Flow: consent → (granted) start ProbeService as a mediaProjection foreground service and
 * hand it the single-use consent result → relaunch the app the wearer was using (return_to) →
 * finish. Denial is recorded as a result file without ever calling startForeground().
 */
public final class ProbeActivity extends Activity {

    private static final int REQUEST_CONSENT = 0x4E43;
    private static final String STATE_REQUESTED = "consent_requested";

    private boolean consentRequested;
    private ProbeConfig config;
    private String consentVariantUsed;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        config = ProbeConfig.from(getIntent());
        // If the activity is recreated while the dialog is up, don't prompt twice.
        consentRequested = savedInstanceState != null && savedInstanceState.getBoolean(STATE_REQUESTED);
        consentVariantUsed = savedInstanceState != null ? savedInstanceState.getString("variant") : null;
        if (!consentRequested) {
            consentRequested = true;
            startActivityForResult(buildConsentIntent(), REQUEST_CONSENT);
        }
    }

    private Intent buildConsentIntent() {
        MediaProjectionManager manager = getSystemService(MediaProjectionManager.class);
        if ("default_display".equals(config.consentVariant)) {
            try {
                // API 34: ask for the entire display rather than a single app.
                consentVariantUsed = "default_display";
                return manager.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay());
            } catch (RuntimeException fallBack) {
                // Fall through to the plain intent; the result records which variant was used.
            }
        }
        consentVariantUsed = "plain";
        return manager.createScreenCaptureIntent();
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        outState.putBoolean(STATE_REQUESTED, consentRequested);
        outState.putString("variant", consentVariantUsed);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQUEST_CONSENT) return;
        long consentAtMs = System.currentTimeMillis();
        if (resultCode == RESULT_OK && data != null) {
            Intent service = new Intent(this, ProbeService.class);
            service.putExtras(getIntent());
            service.putExtra(ProbeService.EXTRA_RESULT_CODE, resultCode);
            service.putExtra(ProbeService.EXTRA_RESULT_DATA, data);
            service.putExtra(ProbeService.EXTRA_CONSENT_VARIANT, consentVariantUsed);
            startForegroundService(service);
        } else {
            ProbeResults.writeDenied(this, config.runId, consentVariantUsed);
        }
        recordReturn(returnToCaller(), consentAtMs);
        finish();
    }

    /** Brings the wearer's app (e.g. the NAVIKA Unity activity) back to the foreground. */
    private String returnToCaller() {
        if (config.returnTo == null || config.returnTo.isEmpty()) return "not_requested";
        ComponentName target = ComponentName.unflattenFromString(config.returnTo);
        if (target == null) return "invalid_component";
        try {
            Intent intent = new Intent(Intent.ACTION_MAIN).setComponent(target)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(intent);
            return "started";
        } catch (RuntimeException e) {
            return "failed: " + e.getClass().getSimpleName();
        }
    }

    private void recordReturn(String outcome, long consentAtMs) {
        try {
            JSONObject r = new JSONObject();
            r.put("returnTo", config.returnTo);
            r.put("outcome", outcome);
            r.put("consentAnsweredAtMs", consentAtMs);
            ProbeResults.write(ProbeResults.runDir(this, config.runId), "return.json", r);
        } catch (IOException | JSONException ignored) {
            // Optional evidence; the PC script treats a missing file as "unknown".
        }
    }
}
