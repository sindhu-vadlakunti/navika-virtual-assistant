package com.navika.cast;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.media.projection.MediaProjectionConfig;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;

/**
 * Invisible activity whose only job is the system screen-sharing consent prompt.
 *
 * <p>Flow (verified on Quest 3S, see docs/QUEST_CASTING_AUDIT.md §6): consent →
 * (granted) start CastService as a mediaProjection foreground service with the single-use
 * consent result → relaunch the wearer's app (return_to, e.g. the NAVIKA Unity activity) →
 * finish. On denial CastService runs only long enough to tell the gateway, and never calls
 * startForeground().
 */
public final class ConsentActivity extends Activity {

    private static final int REQUEST_CONSENT = 0x4E43;
    private static final String STATE_REQUESTED = "consent_requested";

    private boolean consentRequested;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (!CastConfig.from(getIntent()).valid()) {
            // Not launched by the gateway (no session token): nothing to do.
            finish();
            return;
        }
        // If recreated while the dialog is up, don't prompt twice.
        consentRequested = savedInstanceState != null && savedInstanceState.getBoolean(STATE_REQUESTED);
        if (!consentRequested) {
            consentRequested = true;
            startActivityForResult(consentIntent(), REQUEST_CONSENT);
        }
    }

    private Intent consentIntent() {
        MediaProjectionManager manager = getSystemService(MediaProjectionManager.class);
        try {
            // API 34: request the entire display (what the wearer sees), not a single app.
            return manager.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay());
        } catch (RuntimeException fallBack) {
            return manager.createScreenCaptureIntent();
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        outState.putBoolean(STATE_REQUESTED, consentRequested);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQUEST_CONSENT) return;
        Intent service = new Intent(this, CastService.class).putExtras(getIntent());
        if (resultCode == RESULT_OK && data != null) {
            service.setAction(CastService.ACTION_START);
            service.putExtra(CastService.EXTRA_RESULT_CODE, resultCode);
            service.putExtra(CastService.EXTRA_RESULT_DATA, data);
            startForegroundService(service);
        } else {
            service.setAction(CastService.ACTION_DENIED);
            startService(service);
        }
        returnToCaller();
        finish();
    }

    /** Brings the wearer's app (e.g. NAVIKA) back in front; casting continues in the background. */
    private void returnToCaller() {
        String target = CastConfig.from(getIntent()).returnTo;
        if (target == null || target.isEmpty()) return;
        ComponentName component = ComponentName.unflattenFromString(target);
        if (component == null) return;
        try {
            startActivity(new Intent(Intent.ACTION_MAIN).setComponent(component).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (RuntimeException ignored) {
            // The cast still runs; the wearer can reopen the app themselves.
        }
    }
}
