# Final ship UX consolidation

Verdict: READY FOR FINAL UI REVIEW

## Audit and scope

The persistent Retry sign out button was a CSS visibility defect: the ID-scoped
login button display rule overrode the browser hidden attribute. The actual
logoutUnconfirmed flag is in-memory and represents failed revocation or capture
shutdown; it was not persisted on reload. An explicit hidden selector now wins.
The existing logout ordering, server revocation, HttpOnly cookie clearing and
401 handling remain intact. Actual failures still retain a temporary retry.

The removed Imported Ships screen read /imports/context, /imports/packages and
per-source/package manifests and assets. Those protected readers now feed a
presentation adapter used by existing Documents, Logbook, Pictures and Videos.
Reports appear in Documents, including records without an associated file.
Nothing is copied into operational domain stores. Composite presentation IDs
include local ship, source ship, package and original record/asset identity.
Source names are labels only. Imported entries retain their source/package
UUIDs, dates and metadata; visible Imported badges and read-only details identify
them. Source-provided URLs are not trusted. Mutation controls, upload destinations
and edit entry points exclude imported items. Local Logbook summary counts still
come from local operations. Session-bound caches discard late signed-out reads.

## Deployment controls

The normal Platform Admin flow shows ship-name registration, a registered
status card, Refresh and Reset NAVIKA for New Ship. Registration reuses the
existing /platform/registrations service. A follow-up dialog collects the existing
backend-required administrator membership or a new first administrator password;
no password is generated or bypassed. Incomplete requests retain their UUID/key.

Advanced deployment tools retains maintenance/resume, legacy preparation and
membership approval, inventory/classification, reference approval, rehearsal,
activation and operation retry/rollback. Company package intake, receipt history
and source/package metadata are also retained here. No backend capability was
removed. Activation/rollback password fields appear only in an action dialog.

Reset uses the existing /platform/reset/preview and /platform/reset/{id}/execute
routes. Fresh Company authentication produces the exact backend preview and
confirmation. Execute requires fresh authentication again and the exact text.
Cancel/Escape after preview waits for backend cancellation; errors stay visible.
Existing previews can be reopened after refresh. The existing backup, quarantine,
journaling, restart verification and preservation policy are unchanged. Company
credentials, published defaults, approved company revisions, runtime assets and
required audit/backup/recovery data survive under that policy. No live reset,
migration, import, credential provisioning or server restart was performed.

## Files

- web/index.html: remove standalone import navigation/screen; streamlined ship UI/dialogs; asset cache versions.
- web/script.js: merge imported references into existing loaders/renderers; read-only guards; clean auth UI; legacy route safety and scoped cache clearing.
- web/assets/login.css: hidden retry visibility correction.
- web/assets/superadmin.css: scoped ship cards, dialogs and advanced/mobile layout.
- web/assets/imported-ships.js: protected presentation adapter and advanced Company intake/history.
- web/assets/imported-ships.css: shared provenance/read-only styling.
- web/assets/ship-storage.js: extracted existing deployment UI orchestration and new dialogs.
- scripts/phase2_fixture_server.py: marker-guarded disposable local/import fixtures and safety fingerprint probes.
- scripts/test_ship_login.cjs: eight real browser session/logout regression scenarios.
- scripts/test_phase2_page.cjs: streamlined registration/reset and retry/readiness coverage.
- scripts/test_phase3_page.cjs: unified module, role, collision, playback, reset and read-only coverage.
- docs/SHIP_UX_CONSOLIDATION.md: audit and validation record.

## Executed verification

Backend regression: 496 tests and 15 subtests passed, no failures, in 357.00s.
The run covered all 28 test modules listed below using pytest -q --tb=short
-p no:cacheprovider, the existing .venv interpreter and isolated temporary stores:

```
test_phase1_security test_phase1_remediation test_developer_time_login
test_device_trust test_headset_access test_admin_user_update
test_documents_library test_conversations test_logbook test_maintenance_schedule
test_spares_stock test_reference_pictures test_video_library test_quest_capture
test_quest_gateway test_visual_transport test_visual_guide_service
test_visual_guide_audio test_validation_service test_phase2_platform
test_superadmin_console test_subsystem_detail_api test_parts_catalog
test_spare_parts_catalog test_text_cleanup test_phase2_remediation
test_imports test_phase3_remediation
```

Headless Microsoft Edge / Playwright against marker-guarded disposable services:

- test_ship_login.cjs: 8 scenarios passed: clean login, ordered capture shutdown,
  network/server/recording failures and successful retry, expired/revoked sessions,
  HttpOnly cookie removal, clean reload, late imported response isolation.
- test_phase2_page.cjs: passed simple registration, incomplete retry with the same
  UUID, reference approval, restart readiness, reset dialog, cancellation, wrong
  confirmation rejection, successful reset/restart, new ship UUID and mobile view.
  A screenshot caught a stale restart message; the final rerun passed its new
  readiness-message assertion.
- test_phase3_page.cjs: passed local/multiple source coexistence, duplicate names
  and origin IDs, provenance, record-only reports, escaped record content, all
  three browser roles, protected PDFs/images, advancing video playback, missing
  media handling, no domain mutation, direct Admin/User deployment API denial,
  mobile navigation and reset preserving Company/default hashes.
- node --check passed main/import/ship modules and all three browser scripts.
- Python fixture syntax and HTML ID uniqueness checks passed.
- git diff --check passed. Desktop/mobile screenshots were inspected.

Browser commands require PLAYWRIGHT_MODULE and NAVIKA_PHASE2_FIXTURE_URL or
NAVIKA_PHASE3_FIXTURE_URL. Fixtures must be started only with an explicit
NAVIKA_PHASE2_DISPOSABLE marker under disposable --fixture-root storage; use
--phase3 for content tests. Fixture-only endpoints never enter the production app.

## Limits and acceptance

No failing test remains in the executed set. Existing Starlette/httpx deprecation
warnings do not affect its result. Backend routes/services and authentication were
not modified. Backend test coverage is not physical Quest/Unity, full AI startup,
or a production deployment restart demonstration. Those were not exercised by
this UI task. Final human UI acceptance remains appropriate on the deployed app.
Source delivery is guarded by baseline hashes and verifies the original live-data
fingerprint; no operational or credential data is included in the delivery.
