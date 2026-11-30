# Phase 2 implementation report

**Verdict: READY FOR PHASE 2 REVIEW.** This is source/review readiness, not approval for live migration.
Phase 3 and the separate export/import utility were not implemented.

## Implemented boundaries

- Versioned SQLite platform metadata, shared installation/root identity, immutable ship UUIDs,
  one active/incomplete local ship, stable account IDs and explicit memberships.
- Existing user/admin/superadmin roles, password hashes, permissions and JSON domain stores retained.
  Browser/device scope is revalidated. Company administration remains outside ship deletion scope.
- Late-bound central paths, Windows containment/reparse/alias protection, dedicated-root ownership,
  exclusive backend process ownership, operational request/background leases, drain and restart barriers.
- Explicit classification and immutable hash-checked published versions, editable company revisions,
  ship media working copies, and preserved approved guide audio.
- Retryable registration, verified migration staging/backup, explicit fresh-authenticated activation,
  restart verification, journaled rollback, and recoverable reset quarantine.
- Reset previews exact files and requires fresh company password plus typed UUID confirmation.
  Company credentials/config/revisions/defaults/audit/backups/app assets survive.
- The existing Super Admin console has a Ship and storage panel. There are no Unity changes.
  Any signed-in User, Admin or Platform Admin can still connect a headset; persistent trust
  remains the default. No administrator password was changed or generated.

See [operating and recovery procedure](PHASE2_STORAGE.md) for exact storage layout and execution steps.

## Latest tests actually executed

- Combined 23-file backend run: **289 passed, zero failed, 15 subtests passed**.
  This includes **48 Phase 2 tests** and 241 existing security/domain tests.
- Separate text cleanup suite: **4 passed**, zero failed.
- Unique Python total across these final runs: **293 passed**, plus 15 subtests.
- Browser: **passed** using headless Edge against the disposable fixture server. Actual browser login,
  reference inventory/approval, registration, status, exact reset preview, wrong/valid typed confirmation,
  reset verification and 390-pixel viewport containment were exercised. These requests used real services
  and disposable files. Browser restart was simulated; a separate Python test uses a new interpreter.
- Compile check: Python compileall passed for backend and fixture server.
- JavaScript syntax checks: web/script.js and scripts/test_phase2_page.cjs passed.
- Git whitespace check passed.
- One existing Starlette/httpx deprecation warning appeared in the final combined run.

Final combined command:

```powershell
.venv\Scripts\python.exe -m pytest backend/test_phase1_security.py backend/test_phase1_remediation.py backend/test_device_trust.py backend/test_headset_access.py backend/test_admin_user_update.py backend/test_documents_library.py backend/test_conversations.py backend/test_logbook.py backend/test_maintenance_schedule.py backend/test_spares_stock.py backend/test_reference_pictures.py backend/test_video_library.py backend/test_quest_capture.py backend/test_quest_gateway.py backend/test_visual_transport.py backend/test_visual_guide_service.py backend/test_visual_guide_audio.py backend/test_validation_service.py backend/test_phase2_platform.py backend/test_superadmin_console.py backend/test_subsystem_detail_api.py backend/test_parts_catalog.py backend/test_spare_parts_catalog.py -q --tb=short
.venv\Scripts\python.exe -m pytest backend/test_text_cleanup.py -q --tb=short
```

Tests cover permission/disk-full failures, retry/concurrency, wrong/no membership, revocation,
old-worker rejection, real process locks/restart, Windows junction/root alias protection,
baseline integrity, preserved IDs/hashes/links/stock/maintenance/conversations, persistent device
credentials, reset backup failure, interruptions before/after metadata commit, recovery, stale
confirmation/cancelled-preview rejection, stale rollback rejection and re-registration.
Existing test fixture imports/namespaces were updated for the added storage dependency/middleware;
their behavioral assertions remain.

## Unexecuted/blocked validation and pre-existing failures

No pre-existing functional failure was confirmed. An earlier broader collection attempt included
test_visual_guide_identity.py and test_visual_guide_resolution.py; both could not collect because
the isolated checkout does not contain media/huggingface/bge-base-en-v1.5. They are not counted
as passing or described as demonstrated regressions. Full AI/model startup was not verified.

Physical Quest recording finalization, casting, guide delivery and device reconnection after an
approved disposable migration/reset need deployed validation. The backend recording-finalization
ordering and failure guard were tested with a controlled gateway double; this is not physical
headset proof. The existing launcher environment and host permissions for the selected production
persistent root also need deployment validation.

## Migration/reset safety

Development and all migration/reset executions used a detached disposable checkout or generated
temporary roots. No migration/reset was executed against the current installation. No live
credential was replaced. The live server was not restarted.

Baseline integrity verification checked **5,451 existing live files; zero changed hashes/sizes**,
including company/device credentials, users, operational JSON, reference data and captured media.
The snapshot excludes individual media files above 256 MiB and application/model assets outside its
declared inventory; no tool wrote those paths. Source/test/documentation files alone were transferred.

Disposable rehearsal verified staging/backup hashes, JSON/IDs/counts and links; rollback and reset
recovery were executed in tests. Root identity accompanies SQLite backups. Recovery destinations
are exclusive/hash-checked and existing unrelated bytes are not overwritten.

## Remaining acceptance work

1. Review the focused source changes and run the full deployed AI stack against an explicitly approved
   disposable migrated copy.
2. Validate Quest capture finalization, casting and visual/audio guidance with the physical headset.
3. Classify the actual legacy inventory explicitly and size disk capacity for staging, baseline,
   working copies and retained backups/quarantine before any live migration.
4. Preserve backups/quarantine until acceptance. A killed copy or conflicting destination may require
   explicit inspection/recovery; it is intentionally not silently purged.

The identity/storage foundation is implemented and ready for review. Hold Phase 3 until Phase 2
review and deployment validation are accepted. No Phase 3 work has started.

## Complete changed-file inventory

- Existing: `.gitignore`
- Existing: `backend/audit_log.py`
- Existing: `backend/auth.py`
- Existing: `backend/cleanup_low_value_chunks.py`
- New: `backend/content_registry.py`
- Existing: `backend/conversations.py`
- Existing: `backend/documents.py`
- Existing: `backend/fault_data_store.py`
- Existing: `backend/fault_router.py`
- Existing: `backend/file_safety.py`
- Existing: `backend/generate_visual_guide_step_audio.py`
- Existing: `backend/ingest_excel_faults.py`
- Existing: `backend/ingest_rag_chunks.py`
- Existing: `backend/ingest_reference_json.py`
- Existing: `backend/language_detect.py`
- Existing: `backend/logbook.py`
- Existing: `backend/maintenance_schedule.py`
- New: `backend/migration_service.py`
- Existing: `backend/parts_catalog.py`
- New: `backend/platform_api.py`
- New: `backend/platform_cli.py`
- New: `backend/platform_metadata.py`
- New: `backend/platform_recovery.py`
- Existing: `backend/query_correction.py`
- Existing: `backend/quest_capture.py`
- Existing: `backend/quest_gateway.py`
- Existing: `backend/rag_server.py`
- Existing: `backend/reference_content_store.py`
- Existing: `backend/reference_gallery.py`
- Existing: `backend/reference_videos.py`
- Existing: `backend/repair_mojibake_data.py`
- Existing: `backend/retrieval.py`
- Existing: `backend/rewrite_fixed_fault_wording.py`
- Existing: `backend/runtime_security.py`
- Existing: `backend/sessions.py`
- Existing: `backend/settings_store.py`
- New: `backend/ship_registry.py`
- Existing: `backend/spare_parts.py`
- Existing: `backend/spares_stock.py`
- New: `backend/storage_resolver.py`
- New: `backend/storage_runtime.py`
- Existing: `backend/stt_module.py`
- Existing: `backend/subsystem_detail_service.py`
- Existing: `backend/subsystem_walkthrough.py`
- Existing: `backend/test_documents_library.py`
- Existing: `backend/test_phase1_security.py`
- New: `backend/test_phase2_platform.py`
- Existing: `backend/test_superadmin_console.py`
- Existing: `backend/translate_fixed_answers.py`
- Existing: `backend/tts_module.py`
- Existing: `backend/validation_service.py`
- Existing: `backend/visual_guide_audio.py`
- Existing: `backend/visual_guide_service.py`
- Existing: `backend/visual_transport.py`
- Existing: `backend/warm_tts_cache.py`
- New: `docs/PHASE2_REPORT.md`
- New: `docs/PHASE2_STORAGE.md`
- New: `scripts/phase2_fixture_server.py`
- New: `scripts/test_phase2_page.cjs`
- Existing: `web/assets/superadmin.css`
- Existing: `web/index.html`
- Existing: `web/script.js`
