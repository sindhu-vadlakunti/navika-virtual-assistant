# Phase 3 final remediation verification

Date: 2026-10-26

Verdict: **READY FOR FINAL PHASE 3 REVIEW**.

This report covers only the five confirmed final-audit findings. It supersedes the
initial implementation report's verification claims for those areas. Implementation
and verification ran in a detached disposable checkout, with synthetic installations
and package data. Existing Phase 1 authentication changes were copied into that
checkout for compatibility testing but were not changed or delivered by this task.

## Finding results

| Finding | Changed files and exact fix | Added regression coverage | Result |
| --- | --- | --- | --- |
| 1. Payload markers affect startup | `backend/storage_resolver.py`: root ownership detection treats ship import payloads and their backup/quarantine mirrors as data, never installation markers. Directory reparse checks still run; ancestor/nested-root checks remain. Windows marker-name casing is handled. Import control-filename rejection remains intact. | Malformed marker files in partial/ready inbox, work, published, quarantine and backup locations; real child-interpreter worker startup; declared/unlisted forbidden files; nested roots inside/outside payload namespaces; actual Windows junction and marker-case tests. | Passed. |
| 2. Windows asset integrity cache | `backend/import_store.py`: removed the cache and timestamp/file-identity shortcut. Every asset access hashes the content before returning the file to GET/HEAD/Range handling. | Warm an asset, change bytes without changing size/file identity, restore original mtime, confirm unchanged Windows creation time, then require direct-reader and authenticated GET/HEAD/Range rejection. Untouched requests succeed first. | Passed. |
| 3. Pending imports stranded by rollback | `backend/platform_metadata.py`, `backend/import_store.py`: logical snapshots capture pending current-ship/current-generation import journals. Before restore, verify journal/registry identity, full source or completed work/published dataset, complete work files, and every partial prefix. Restore eligible operation state and new generation in the same transaction as logical binding/package restoration and rollback journal state. The existing reset/recovery orchestrator is reused. | Actual multichunk media interruption, complete private copy with missing canonical inbox, moved dataset before SQLite commit; explicit and new-interpreter startup resume; no duplicate published identity/files; unknown partial/dataset rejection; unrelated stale operation denial; before/after rollback-transaction interruption; migration rollback to legacy; insufficient old snapshot fails closed. | Passed. |
| 4. Renamed macro Office files | `backend/import_contract.py`: bounded in-place ZIP inspection checks the expected non-macro OOXML family/main part, content-type XML and root relationship. Reject VBA parts/signatures, macrosheet parts, macro/VBA content types/relationships, encrypted/linked parts, duplicate/unsafe names, malformed ZIP/XML and XML DTDs. No extraction. | Normal synthetic DOCX/XLSX/PPTX; renamed DOCM/XLSM/PPTM; independent VBA/signature parts/types/relationships; wrong family; malformed metadata; UTF-8/UTF-16 DTDs; unsafe/duplicate members; per-part/total XML limits; actual default 10,000-member and 256 MiB expanded-size boundaries. Actual openpyxl-generated XLSX also accepted separately. | Passed. |
| 5. Manifest encoding | `backend/import_contract.py`: hash the exact original bytes, then strict UTF-8 decode and JSON parse. No UTF-8 BOM, UTF-16/32 autodetection or reserialization. | UTF-16/32 with/without BOM rejected even with matching raw digest; invalid UTF-8 and UTF-8 BOM rejected; Unicode UTF-8 accepted; envelope/manifest newline combinations preserve original hashes; reformatting cannot reuse a published UUID. | Passed. |

All new regression cases are in `backend/test_phase3_remediation.py`.
`docs/IMPORTED_PACKAGE_CONTRACT.md` records the corrected boundaries and limits.

## Executed verification

Final combined result: **496 passed, 0 failed, 15 subtests passed**, in 408.36 seconds.
This includes all **72 new remediation cases**. No selected tests were skipped or blocked.

Command: project venv Python, `-B -m pytest`, the following files, and
`-q --tb=short -p no:cacheprovider`:

```text
backend/test_phase1_security.py backend/test_phase1_remediation.py
backend/test_developer_time_login.py backend/test_device_trust.py
backend/test_headset_access.py backend/test_admin_user_update.py
backend/test_documents_library.py backend/test_conversations.py
backend/test_logbook.py backend/test_maintenance_schedule.py
backend/test_spares_stock.py backend/test_reference_pictures.py
backend/test_video_library.py backend/test_quest_capture.py
backend/test_quest_gateway.py backend/test_visual_transport.py
backend/test_visual_guide_service.py backend/test_visual_guide_audio.py
backend/test_validation_service.py backend/test_phase2_platform.py
backend/test_superadmin_console.py backend/test_subsystem_detail_api.py
backend/test_parts_catalog.py backend/test_spare_parts_catalog.py
backend/test_text_cleanup.py backend/test_phase2_remediation.py
backend/test_imports.py backend/test_phase3_remediation.py
```

- Earlier original import/platform/remediation run: 134 passed. Earlier focused
  remediation runs: 65 and then 67 passed before the last test-only additions.
  These overlap the final run; counts must not be summed.
- Phase 2 fresh headless Edge browser check passed: real fixture login, inventory
  approval, registration, restart verification, exact reset preview, incorrect/correct
  confirmation, reset verification and mobile layout.
- Phase 3 fresh headless Edge browser check passed: empty state, valid/invalid
  receipts, source identities, overlapping history, document response, image loading,
  actual WebM playback, logs/reports, missing-media state, ordinary User browsing
  and responsive containment.
- Protected GET/HEAD/Range, real Windows junction/hardlink/path boundaries, and
  lifecycle interruption tests are included in the combined command.
- Python compilation, JavaScript syntax and `git diff --check`: passed.
- The existing Starlette/httpx deprecation warning remains. No unresolved pre-existing
  failure was observed in the executed suites.

Browser fixtures start no AI, ADB or Unity. Their restart route is test-only simulation;
separate subprocess tests exercise actual interpreter restart and persisted SQLite/files.
No full deployed AI startup or physical Quest/Unity acceptance was performed by this task.

## Deliberate safety behavior

- Hashing every media request costs additional I/O for large files, including HEAD
  and byte ranges. There is no unproven Windows immutability/cache shortcut.
- Unknown restored work bytes block rollback before metadata rebinding; maintenance
  and recovery artifacts remain intact. Partial work needs its matching full source;
  complete verified work or a moved dataset can recover without the canonical inbox.
- Unrelated stale generations remain invalid. Migration rollback into legacy does
  not reactivate the rejected managed ship's imports.
- Older snapshots containing pending packages but lacking their operation journals
  fail closed for explicit verified recovery. No guessed journal reconstruction,
  live migration or automatic alteration of old recovery artifacts is performed.
- Office checks are structural/container validation, not Office rendering or antivirus.
  Metadata XML is capped at 1 MiB per part and 8 MiB total, in addition to the existing
  10,000-member/256 MiB expanded-container limits.

## Data safety and delivery

No live migration, reset, production import, credential modification or live operational
data change was performed. The pre-existing authentication source changes remain
byte-identical. Before source delivery, 5,450 fingerprinted live files matched their
initial hashes; this covers domain data, credentials, selected operational media and
branding files below 256 MiB, not every file on the machine.

Only these seven source/test/documentation files are delivered, uncommitted:

```text
backend/storage_resolver.py
backend/import_store.py
backend/import_contract.py
backend/platform_metadata.py
backend/test_phase3_remediation.py             (new)
docs/IMPORTED_PACKAGE_CONTRACT.md
docs/PHASE3_REMEDIATION.md                     (new)
```

No Ship and Storage page redesign, external transfer utility, authentication change,
new phase or live server restart is included.
