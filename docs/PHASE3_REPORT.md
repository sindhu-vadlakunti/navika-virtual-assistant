# Phase 2 remediation and Phase 3 implementation verification

Date: 2026-10-26

Verdict: **READY FOR PHASE 3 REVIEW**.

Phase 2 gate: **APPROVE PHASE 2**. The seven findings were fixed and the automated,
browser and source-review gate passed before Phase 3 implementation began. This is
an implementation/review verdict, not approval to migrate or reset live storage.

## Phase 2 findings

| Finding | Fix and changed files | Executed regression coverage | Result |
| --- | --- | --- | --- |
| 1. Interrupted rollback | `backend/platform_recovery.py`, `platform_metadata.py`, `file_safety.py`: durable intent/manifests/progress; operation-owned partial prefixes verified before append; no unknown-byte overwrite; logical binding/generation/epoch/journal transition committed together; automatic boot resume. | `test_rollback_resumes_each_transaction_boundary`, `test_backup_restore_partial_resume` (directory, mid-file and completed-file boundaries), `test_unknown_partial_restore_bytes_fail_closed`. | Passed. |
| 2. Revocation after rollback | `backend/storage_resolver.py`, `runtime_security.py`, `migration_service.py`, `platform_metadata.py`: installation authorization epoch excluded from logical snapshots; renewed legacy device credentials use a company-runtime overlay. | `test_revocation_survives_rollback_and_legacy_file_unchanged`; existing device trust/headset access suites. | Passed: old credential denied, re-pair works, original credential bytes preserved. |
| 3. Nested roots | `backend/storage_resolver.py`: ancestor/descendant NAVIKA ownership checks before ACL, marker, locking or metadata initialization; only own recognized backup markers exempted. | `test_nested_windows_root_refused_before_acl`, existing containment/reparse tests. Tests ran on Windows, including case aliases and descendant markers. | Passed. |
| 4. Boot finalization | `backend/ship_registry.py`, `storage_runtime.py`, `rag_server.py`: readiness/operation/maintenance/finalized-generation transaction; old split states repaired; rollback is a blocking lifecycle state; gateway quiesce hook installed before boot recovery. | `test_boot_finalization_atomic` before/after transaction; old split/reset-state recovery; explicit-maintenance preservation. | Passed. |
| 5. Reset verification | `backend/platform_recovery.py`, `content_registry.py`: exact quarantine file/directory manifest, SHA/size/count, verified backup and SQLite identity/integrity, no old source path or active binding. | `test_reset_artifacts_required_before_completion`: missing root/file, modified/extra file, corrupt backup, source reappears; rollback-specific verification. | Passed; damaged recovery artifacts block completion. |
| 6. Company conversations | `backend/conversations.py`, `migration_service.py`, `ship_registry.py`, `storage_resolver.py`, `storage_runtime.py`: stable Company account owner mapping; separate Company history; authenticated Company history accessible without a ship; no Company membership. | `test_company_conversations_survive_migration_reset_and_rollback`, `test_company_history_http_after_reset`; existing conversation tests. | Passed across migration, restart, reset and rollback. |
| 7. Gallery tools | `scripts/import_ietm_media.py`, `dedupe_gallery_images.py`: managed `--apply` refusal; read-only dry run does not create destinations. | Parameterized managed-refusal and legacy/dry-run behavior tests using disposable paths. | Passed; legacy rollback sources unchanged. |

All targeted finding tests are in `backend/test_phase2_remediation.py` (27 cases).
The initial Phase 2 gate is recorded in `PHASE2_REMEDIATION.md`; later full runs
also cover the mid-file copy refinement and Phase 3 integration.

## Phase 3 architecture and behavior

- `backend/import_contract.py` defines strict manifest v1. Canonical source/package UUIDs,
  optional installation UUID, name snapshot, raw-manifest SHA-256, created/exported times,
  explicit selection basis/timezone/range semantics, source record IDs/revisions/dates,
  asset IDs/paths/MIME/sizes/hashes/record references and exact counts are retained.
  Unknown dates remain null. Selection never uses filesystem timestamps.
- `backend/import_store.py` adds versioned import metadata tables to the existing platform
  SQLite database; domain JSON stores remain unchanged. Record bodies stay in the package
  manifest, not SQLite or lifecycle journals. Receipt and publication states remain visible.
- Discovery is confined to the registered ship's configured inbox. Canonical UUID delivery
  directories are discovered; in-progress `.partial` directories are ignored. No USB or
  arbitrary external-directory scanning is implemented.
- Validation checks schema, raw manifest digest, identity/collisions, exact files/directories,
  MIME/signatures, sizes/SHA-256, explicit dates, normalized/case-colliding paths, Windows
  aliases/UNC/ADS/reserved names, reparse/junction/hardlink escapes, and configurable limits.
  The same UUID/digest is idempotent; a changed digest for that UUID is rejected.
- Publication uses durable operations, a private copy directory and verified resumable
  partials, an atomic directory move, then a combined registry/journal transaction.
  Restart resumes approved pending operations; new deliveries still require Company action.
- Published layout is `ships/<local-uuid>/imports/published/<source-uuid>/<package-uuid>`.
  Each package retains its own records/files, even for overlapping dates, repeated record
  IDs or identical filenames. Source names never identify folders or registry keys.
- `backend/import_api.py` provides separate read-only readers. Authenticated local browser
  users can browse; Platform Admin alone receives/resumes staged packages. Every
  metadata/media request retains local authorization and deployment context. Device/gateway
  credentials do not gain import or account privileges. GET/HEAD and byte ranges use existing
  authenticated sessions, with no URL credentials. Downloads pin MIME and use nosniff/sandbox.
- `web/assets/imported-ships.js`, `imported-ships.css`, `web/index.html`, `web/script.js`
  extend the current UI with local identity/status, source lists, package history/provenance,
  documents/images/videos/logs/reports, receipts, empty/missing states and responsive layout.
  Imported records remain clearly labeled and have no operational mutation controls.
- Reset preview reports imported package count/asset bytes; the existing full ship manifest
  protects inbox/work/published bytes. Reset quarantines import metadata and files; verified
  rollback restores snapshot metadata. Migration rollback quarantines retained import rows
  and skips import startup recovery in legacy mode.
- Imports do not write Logbook, stock, maintenance, conversations, defaults, company revisions,
  local upload folders, RAG indexes or the local ship UUID. Casual package deletion is deferred.

See `IMPORTED_PACKAGE_CONTRACT.md` for the exact JSON example, staging handoff, routes,
limits and responsibilities of the future external transfer utility. Digests establish
content integrity; they do not authenticate a foreign ship's asserted identity. Source
authentication belongs to the future trusted transfer process.

## Verification

All writes/tests ran in a detached disposable checkout and temporary installation roots.
No test imported the full AI server or started ADB/Unity/Quest. Browser fixture routes are
test-only and absent from the production router.

Final combined result: **379 passed, 0 failed, 15 subtests passed**, in 283.36 seconds.
No tests were skipped or blocked within that selected command. Full AI-model and physical
device checks listed below are outside the executed command.

The combined command was the project venv Python with `-B -m pytest`, the following files,
and `-q --tb=short -p no:cacheprovider`:

```text
backend/test_phase1_security.py backend/test_phase1_remediation.py
backend/test_device_trust.py backend/test_headset_access.py
backend/test_admin_user_update.py backend/test_documents_library.py
backend/test_conversations.py backend/test_logbook.py
backend/test_maintenance_schedule.py backend/test_spares_stock.py
backend/test_reference_pictures.py backend/test_video_library.py
backend/test_quest_capture.py backend/test_quest_gateway.py
backend/test_visual_transport.py backend/test_visual_guide_service.py
backend/test_visual_guide_audio.py backend/test_validation_service.py
backend/test_phase2_platform.py backend/test_superadmin_console.py
backend/test_subsystem_detail_api.py backend/test_parts_catalog.py
backend/test_spare_parts_catalog.py backend/test_text_cleanup.py
backend/test_phase2_remediation.py backend/test_imports.py
```

- Final focused import suite: **59 passed, 0 failed** (overlaps the combined run).
- Earlier combined run before the last legacy-startup regression: **378 passed,
  15 subtests passed**. Counts from overlapping runs must not be added together.
- Fresh headless Microsoft Edge Phase 2 check (`scripts/test_phase2_page.cjs`): passed
  real fixture login, inventory approval, registration, restart state, exact reset preview,
  incorrect/correct confirmation, reset verification and mobile layout.
- Fresh headless Microsoft Edge Phase 3 check (`scripts/test_phase3_page.cjs`): passed
  empty state, accepted/rejected receipts, identical source names, overlapping history,
  document response, image loading, actual generated WebM playback, logs/reports,
  missing media feedback, normal User browsing and mobile layout.
- Recovery coverage includes interruption during validation, every copy/move/SQLite boundary,
  complete private-work recovery without the inbox, unknown partial rejection, a new
  interpreter recovering pending publication, reset/rollback metadata restoration and
  legacy rollback startup. `backend/test_imports.py` holds the 59 import cases.
- Windows junction/hardlink tests executed; package budget tests use synthetic limits and
  streamed files rather than production-sized datasets. Isolation tests compare local domain
  bytes/default hashes/ship identity before and after intake.
- Python `compileall` for backend/scripts, Node syntax checks for main/imported UI and both
  browser checks, and `git diff --check`: passed.
- No unresolved pre-existing failure was observed in the executed suites. The single warning
  is the existing Starlette/httpx deprecation warning.
- Full AI-model startup and physical Quest/deployed Unity acceptance were not executed;
  their results are not inferred from these fixture tests.

## Data safety and Git delivery

No live migration, live reset, production import, credential replacement or local operational
data modification was performed. Before source delivery, all **5,450** fingerprinted live
files matched their original size/SHA-256. The fingerprint covers existing domain data,
credentials, selected operational media and branding files below 256 MiB; it is a supporting
check, not a claim that every file on the machine was hashed. All executing tests were isolated.

Only changed source/tests/docs are copied into the actual project after concurrent-edit checks;
no temporary datasets, databases, secrets or fixture media are delivered. Changes are left
uncommitted for review. No live server restart is performed.

## Remaining acceptance work

- Implement the separate external transfer utility against the documented handoff.
- Perform real cross-ship transfer acceptance using approved disposable copies.
- Perform physical Quest/deployed Unity validation of existing connect/guide/cast/recording
  workflows, including writer quiescence during approved disposable lifecycle validation;
  include full deployed AI startup in that end-to-end validation.

No additional phase is started automatically.
