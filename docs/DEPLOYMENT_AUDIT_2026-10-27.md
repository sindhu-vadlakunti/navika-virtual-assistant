# Deployment and source-data audit — 27 October 2026

The existing FastAPI/Python backend, JSON domain stores, SQLite lifecycle metadata,
and plain HTML/CSS/JavaScript frontend are retained. Related changes already present
in the working tree were preserved and included in the scoped commits. No live
ship, user, credential, document, conversation, or default asset was cleared.

## Changes

- `backend/auth.py`, `settings_store.py`, `lifecycle_errors.py`: one visible
  **Platform Admin** name. The provisioned bcrypt credential remains valid; an
  additional server-local current/previous-minute credential is available only
  when `NAVIKA_DEV_TIME_PASSWORD` is explicitly enabled. The flag fails closed
  when unset. The stored `superadmin` role ID remains the Platform Admin identity
  for compatibility. Ship roles remain `ship_superadmin`, `admin`, and `user`;
  Admin/User/Ship Super Admin authorization remains unchanged.
- `web/index.html`, `web/script.js`: both login tabs share the same hint. Removed
  username remembering and the password-help link; prior saved usernames are
  cleared on page load. The project has no forgot-password backend endpoint.
- `Tools/NavikaLauncher/Program.cs`: Start_NAVIKA reads the single
  `NAVIKA_DEV_TIME_PASSWORD` setting from its process environment or the
  persistent Windows user environment, normalizes it to `1`/`0`, and passes it
  to the backend. Backend-launched child processes inherit that value. Unset or
  unrecognized values are off; set it to `0` for ship builds.
- `backend/platform_api.py`, `ship_registry.py`, `platform_recovery.py`: existing
  Platform-only registration/reset gates, journaled registration/retry, fresh
  password, typed reset confirmation, backup, quarantine, restart verification,
  and rollback are retained. Reset now also clears active Platform Admin chat,
  verifies its quarantine, and restores it on rollback. Legacy ship chat is no
  longer copied into active Platform storage during a new clear operation.
- `backend/shared_defaults.py`, `ship_content_api.py`, `rag_server.py`: explicit
  **Shared defaults** and **Local ship** edit scopes. Platform Admin and Ship
  Super Admin can edit shared reference content, including tools, spares, safety,
  maintenance and test procedures. Shared changes survive reset/re-registration;
  local changes stay in the ship override store. Raw reference/specification and
  maintenance APIs also permit these two roles. Admin/User access is unchanged.
- `backend/ship_export.py`, `import_api.py`, `import_contract.py`: export only the
  active ship's local catalogue changes, stock/maintenance state, logs and allowed
  media into a versioned, hashed package with source ship UUID/name. Preserve
  filenames/titles as metadata and associate Logbook video assets. Exclude shared
  defaults, credentials, accounts, private chat and previous imports. Validate
  before publication, stream copies, enforce budgets, and clean failed generated
  partial packages. Copy the resulting UUID folder to the receiver's inbox; no
  automatic USB/network transfer or archive extraction is introduced.
- Existing import validation retains traversal, junction/hardlink, file type,
  Office-container, size, hash, source-identity and duplicate-package checks.
  Ship Super Admin can receive/export packages; Admin/User cannot. Imported data
  stays separate and read-only. New catalogue/state categories extend v1;
  older receivers reject unsupported categories rather than partially importing.
- `backend/combined_library.py`: authenticated, source-filtered listings for
  tools, spares, documents, logs, images and videos, with bounded `limit`/`offset`
  and search. Sources include Default, Local, Imported and source ship UUID.
- `backend/reference_gallery.py`, `spare_parts.py`, `import_store.py`: cache
  default JSON and Tools photo matches with file-change invalidation, resolve
  scoped image directories once per listing/index, remove per-package database
  connection loops, and add a source/received-date import index.
- `backend/image_thumbnails.py`, `reference_videos.py`: bounded cached image
  previews and explicit media provenance. Existing local video thumbnails and
  authenticated range playback remain. Imported image previews verify source
  integrity before deriving a thumbnail.
- `web/script.js`, `web/assets/ship-content.js`, `imported-ships.js`: explicit
  badges and source controls on existing screens, imported Tools/Spares,
  debounced Tools search, session checks before committing async results, and
  local/default rendering before imported manifests finish. Shared/default edit
  selection and operator export/receive controls reuse the existing dialog/UI.
- `.gitignore`: runtime stock and Platform chat stores and local environment
  secrets are ignored. `data/spares_stock.json` was removed from Git tracking;
  the file still exists locally. No operational data was physically deleted.

## Latency evidence

Same machine and real local reference dataset; these are Python service reads,
not browser/LAN measurements. Before: three successive calls. After: five calls,
including the initial Tools photo-cache fill. No artificial sleep is subtracted.

| Read | Before samples (ms) | Before median | After samples (ms) | After median |
|---|---|---:|---|---:|
| Tools | 269.32, 264.49, 258.98 | 264.49 | 206.32, 10.44, 11.21, 9.83, 11.47 | 11.21 |
| Spares | 2310.50, 2424.33, 2330.49 | 2330.49 | 26.35, 26.59, 25.88, 27.55, 28.11 | 26.59 |

Tools repeated photo matching and Spares repeated scoped-path resolution dominated
the measured time. Tools returned approximately 14 KB JSON and Spares 58 KB; no
base64 media was present. Reproduce with:
`python scripts/benchmark_reference_lists.py` in the project virtual environment.

## Live runtime and browser verification (27 October 2026)

The app was restarted with the existing `Stop_NAVIKA.exe` / `Start_NAVIKA.exe` launcher and checked on this machine:

- Listener: `127.0.0.1:8030`, serving from this checkout: `C:\Users\ajay\Development\AI Projects\navika-virtual-assistant`.
- Launcher PID 43244 starts `.venv\Scripts\python.exe backend\rag_server.py`; the serving child was PID 8284 at verification. The startup log records the same project root. Git history in that working tree contains the five commits listed above; the pagination implementation in this audit is additional, uncommitted work.
- No `NAVIKA_DATA_ROOT` or `NAVIKA_LEGACY_ROOT` override was set. The persistent derived-index root is `NAVIKA_DATA\company\runtime\library_index.sqlite3`. This installation is in legacy mode, so existing operational stores resolve to this checkout's `data\` and `media\` folders.
- FastAPI serves the frontend directly from `web\` (`web/index.html`, `web/script.js`, and `web/assets`). There is no separate app build folder. `npm.cmd run build --prefix web` passed; that build only bundles the existing subsystem and radar viewers. The regular page files are served directly after restart/hard reload.
- Restart in PowerShell from the project folder: `& .\Stop_NAVIKA.exe`, then `Start-Process -FilePath '.\Start_NAVIKA.exe' -WorkingDirectory (Get-Location).Path`. This launcher also restarts Ollama and the backend. On this host, backend readiness took about one minute while the offline TTS model loaded.
- Platform Admin signs in as `PlatformAdmin`. In legacy mode its credential is stored in `backend\.superadmin.json` as a bcrypt hash. To replace it, run from the project root:
  ```powershell
  .\.venv\Scripts\python.exe backend\provision_security.py --username PlatformAdmin --replace --backup-dir "$env:USERPROFILE\NAVIKA-backups"
  ```
  Type `REPLACE PLATFORM CREDENTIAL`, then enter and confirm a new password of at least 14 characters. The tool verifies a private backup and the new login hash. Restart NAVIKA to expire existing Platform Admin sessions. No password or hash is included here.

Headless Microsoft Edge, cache disabled, three independent sign-ins per screen against the live server. Timings start at screen navigation and stop at the first visible catalogue row; request count/bytes cover the screen's list, stock, and image requests. Bytes are encoded transfer KB. These are local-host browser measurements, not LAN measurements.

| Screen | Before first visible rows (ms) | Before median | Before requests / KB | After first visible rows (ms) | After median | After requests / KB |
|---|---:|---:|---:|---:|---:|---:|
| Tools | 290.1, 272.7, 241.1 | 272.7 | 23 / 457.71 | 181.2, 60.2, 102.9 | 102.9 | 8 / 37.02 |
| Spares | 2943.9, 2762.2, 2729.3 | 2762.2 | 2 / 53.90 | 100.4, 79.4, 70.1 | 79.4 | 2 / 21.14 |

Tools median first-row time fell 62%; transfer fell 92%. Spares median fell 97%; transfer fell 61%. The first Tools run includes the first visible photos; the following runs were 60.2 ms and 102.9 ms. Slowest requests before were `/reference/tools` at 202-218 ms and `/reference/spares` at 2682-2905 ms. After, Tools' slowest individual requests were near-viewport cached `/library/assets/image-thumbnail` responses at 82-83 ms for 2.8-5.3 KB each; the Spares stock snapshot was 90 ms / 13.04 KB and its paged catalogue call was 41-50 ms / 8.1 KB.

The live browser also followed Tools and Spares from offset 0 to 24 (24 rows each; totals 55 and 215), loaded all 22 Documents and the current one Logbook row through `/library/{category}`, and confirmed a Logs offset-1 request returned zero rows. No page errors occurred. Page reads use the persistent SQLite combined index and do not reopen imported manifests; source manifests are read when that index is first built or invalidated. The stock side request now asks for 10 recent movements. Tools cards use bounded cached previews while detail view retains the original image.

## Verification

- Broad role, registration, lifecycle, recovery, import, and security run:
  **199 passed** (before the final thumbnail/additional export checks).
- Media/catalogue/reference console regression run: **41 passed**.
- Final shared-edit/role/lifecycle/export/thumbnail/reference-console run: **65 passed**.
- Separate thumbnail/video/picture regression run: **37 passed**.
- Follow-up transfer suite: **63 passed**; added tests cover defaults surviving a
  second ship, cross-ship transfer, duplicate delivery, filtering/pagination,
  Platform chat reset/rollback, failed-export cleanup, and thumbnail invalidation.
- Browser `scripts/test_deployment_sources.cjs`: badges, all source choices,
  specific ship, debounced search, desktop/mobile overflow, no page exceptions.
- Browser `scripts/test_phase3_page.cjs` against a marker-guarded disposable
  installation: real login/intake, multiple source ships, combined Documents,
  Reports, Logbook, Pictures and Videos, playback, role restrictions, read-only
  imports, missing media and controlled reset.
- `npm ci` and `npm run build` in `web`: passed; npm reported zero vulnerabilities.
  Changed JavaScript syntax and Python compilation checks passed.
- Targeted current tracked-text scan found no private-key, AWS-access-key or
  OpenAI-key signatures. This is not a full Git-history/binary secret audit.

## Remaining limits — production sign-off is still open

1. **Reset is recoverable, not a permanent purge.** Verified backups, quarantine,
   retired metadata, operation journals and audit history remain intentionally.
   Therefore it does not meet a literal requirement for zero historical rows or
   files anywhere on disk. Permanently purging those needs an explicit retention
   policy and approval to delete them. Do not distribute a live data root or its
   recovery directories as a clean deployment image.
2. **LAN and large-import performance are still unproven.** The live browser
   results above measure this host's real HTTP/render path with the current
   55 Tools, 215 Spares, 22 Documents, one Logbook row, and no imported package.
   They do not establish timings on a target LAN or at large imported volumes.
   Combined list pages now use the persistent SQLite index and server-side
   filtering/offsets; imported manifests are read for index creation/invalidation,
   not on each page request.
3. **Shared media editing is incomplete.** Shared structured references are
   editable by both privileged roles; default PDF/DOCX/image/video asset replacement
   is not exposed as a complete shared-media authoring workflow. Existing uploads
   remain ship-owned. Unclassified legacy media requires migration classification
   to distinguish authored defaults from historical uploads reliably.
4. The installation still supports **one active local ship** plus imported ships.
   Shared references persist between registered ships on this installation;
   synchronizing default edits between separate physical installations is not added.
5. Live data reset/migration, real LAN timing, AI/model startup and deployment on
   another machine were not performed. Successful fixture/API/build checks do not
   establish a clean production installation or headset/runtime acceptance.

## Manual acceptance checklist

Use a disposable installation for destructive lifecycle checks.

- [ ] Verify current-minute and previous-minute Platform Admin credentials,
  two-minute-old and incorrect values, failed-login lockout, and the provisioned
  bcrypt credential. Verify `NAVIKA_DEV_TIME_PASSWORD=off` disables only the
  clock credential. Admin, User, and Ship Super Admin retain their login behavior.
- [ ] Register Ship A; verify its UUID folder, complete registration/restart,
  create Ship Super Admin, Admin and User; sign in as each.
- [ ] Call registration/reset directly as Ship Super Admin, Admin and User: 403.
  Verify an old ship's sessions fail after reset/re-registration.
- [ ] Edit a shared Tool/Spare as each privileged role; verify Default labeling
  and persistence for Ship B. Add a Local item; verify its ship-only scope.
- [ ] Export Ship A; inspect source name/UUID/version and absence of shared
  defaults, credentials/accounts, private chat and imported packages.
- [ ] Copy the entire exported UUID folder to Ship B's inbox and receive it
  twice. Verify one package, source identity, media, catalogue items and logs.
  Reject tampered hashes, unsupported media, excessive sizes and traversal paths.
- [ ] Check All / Default / Local / Imported / specific-ship filters on Tools,
  Spares, Documents, Logs, Images and Videos; imported stock cannot be changed.
- [ ] Confirm reset with the Platform password and typed phrase; restart.
  Verify no active ship/users/operational chat, logs, stock or maintenance state;
  verify original defaults and the Platform login. Inspect retained recovery
  artifacts separately, then test rollback on the disposable installation.
- [ ] Measure cold/warm list loads on the intended LAN and realistic import
  volume, including first visible content and image/video request sizes.
