# Phase 2 local ship storage and recovery

Phase 2 retains FastAPI, opaque browser sessions, the existing role/permission system,
and the domain JSON formats. It introduces no imported datasets or export/import utility.
No live migration or reset is performed by installation, module import, login, or normal startup.

## Persistent root and deployment

Set `NAVIKA_DATA_ROOT` to an absolute, dedicated persistent directory before starting NAVIKA.
The default is `<application>/NAVIKA_DATA`, excluded from Git. Keep the same setting across
launcher/server restarts. The existing launcher inherits the environment; no launcher replacement
is required. `NAVIKA_LEGACY_ROOT` is intended for isolated rehearsals; normally it is the
application directory. Do not point either setting at another running installation.

An explicit root ownership marker shares the installation UUID with SQLite. A nonempty,
unrecognized directory is refused before changing its access controls or adopting credentials.
The root rejects drive roots, application/data/media overlaps, parent traversal, hard-linked
write targets, symlinks and Windows junction/reparse points. Relative children also reject
UNC/drive/ADS paths, reserved device names, and Windows trailing-dot/space aliases.
The process requires exclusive ownership of `backend.lock`: a second backend for the same
persistent root fails before model startup. Stop independent ingestion/repair/maintenance
scripts before lifecycle operations. The existing application supports one backend worker.

Layout actually used:

- `company/platform.sqlite3`: schema version 1; installation UUID/binding/generation,
  ship UUID/status, stable accounts, memberships/revisions, operations and default versions.
- `company/credentials/superadmin.json`: copied existing company bcrypt credential.
  Company settings, audit history and reference/vector runtime data also survive reset.
- `company/revisions/`: editable company reference working copies, separate from the baseline.
- `defaults/published/<version-uuid>/`: approved baseline files and SHA-256 manifest.
- `ships/<ship-uuid>/`: existing domain JSON, operational files/media, captures and runtime state.
- `backups/<operation-uuid>/`: verified file snapshots, SQLite snapshots, private account backups.
- `staging/<operation-uuid>/source/`: migration rehearsal copies.
- `quarantine/<operation-uuid>/`: recoverable reset/rejected migration data.

Names never determine folder identity. A single unique metadata constraint permits one ready
or incomplete local ship; reset/rolled-back historical rows remain as recovery history.

Legacy mode continues to resolve the original paths. Managed mode never falls back to legacy
operational data, including when reset leaves no active ship. Model/application assets stay in
their existing application locations. Approved reference pictures/videos receive independent ship
working copies so existing media URLs and path-based video IDs keep working. Local media edits
do not modify the baseline or the approved company copy used for a later fresh deployment.

## Authorization and accounts

Only Platform Admin can call `/platform/*`. Existing ship Admin/User roles retain their
existing permissions. Managed browser sessions include ship UUID, stable account ID, membership
revision and storage generation; these are revalidated on use. Removing membership invalidates
the account's browser sessions and device credentials. The last active ship Admin is protected.

Usernames, hashes, permissions and roles remain in the users JSON. SQLite holds stable identities
and scope only. Account mutations journal the JSON/metadata boundary, back up original bytes,
and fail closed into maintenance if a committed JSON write cannot finish metadata synchronization.
Startup completes a matching journal or flags recovery rather than guessing.

Managed conversation ownership uses stable account IDs while retaining historical usernames,
conversation IDs and dates. Reusing a deleted username does not grant old history. Orphan legacy
owners receive retired identities without ship membership.

Any signed-in User, Admin or Platform Admin can still connect a headset. Persistent device
trust remains the default; no new twelve-hour timeout or Admin-only pairing is introduced.
Migration adds scope metadata to existing approved credentials without replacing their token hashes.
Device permissions remain limited by Phase 1. Reset/binding changes invalidate old operational access.
Reconnect devices through the existing signed-in connection flow after a reset or rollback.

## Existing installation: explicit migration

1. Sign in as Platform Admin and open **Ship and storage**.
2. Stop independent writers, finish current work, and enter maintenance. Quest recording is
   finalized and the gateway must stop successfully; active request/background writers drain.
3. Select the existing accounts explicitly, including an existing Admin. Register in preparation
   mode. This allocates one immutable ship ID and journals incomplete initialization; it does
   not switch the legacy operational binding.
4. Preview the inventory. Every ambiguous reference/catalog/image/video/unknown file needs an
   explicit classification. Filenames alone do not establish an official published baseline.
   Known operational stores cannot become defaults. Quarantined files cannot satisfy active links.
5. Rehearse. Original files remain in place. Files are copied to private staging and an independent
   verified backup; SQLite is backed up consistently. Validation checks JSON, counts, hashes,
   IDs/Logbook serials, links and video references. Stock and maintenance business logic is not replayed.
   Old timestamps are retained.
6. Review the rehearsal report. Enter fresh Platform Admin password and the displayed
   `ACTIVATE <ship-uuid>` confirmation. Only then are validated copies installed and the binding switched.
7. Restart NAVIKA using the same persistent root. Startup verifies storage identity, memberships,
   company credential and published-default integrity before marking the ship ready. The old worker
   is blocked from operational writes immediately after the binding generation changes.
8. Validate real operational use before accepting the migrated installation. Keep originals,
   backups and quarantine until that acceptance and a separately approved retention decision.

After metadata initialization in legacy mode, new audit events go to the company maintenance audit stream, so a
fresh login cannot change an approved legacy source inventory. Both streams remain readable.
Do not edit original data between inventory and activation: additions, removals and hash changes
invalidate the rehearsal. Broken links/corrupt stores require explicit source recovery and a new
inventory, never silent normalization or data reconstruction.

## Empty installation

Enter maintenance, inventory and explicitly approve references first. Uncheck migration preparation
and provide the first ship Admin username and a user-supplied password of at least 14 characters
(at most 72 UTF-8 bytes). Existing populated legacy installations must use migration instead.
No administrator password is generated or replaced. Retry uses the original request UUID and ship UUID.

## Controlled deployment reset

Reset is available only for a managed, bound local ship; it deliberately cannot erase an unmigrated
legacy installation. The preview requires fresh Platform Admin authentication and enters
maintenance. It displays the exact UUID root, file list, byte count, preserved resources, expiry,
and `RESET <ship-uuid>` confirmation. Preview expiry is ten minutes. Cancel an unexecuted preview
to resume work, or generate a new one after expiry.

Execution reauthenticates, checks confirmation/generation/snapshot, verifies backups, and moves the
exact ship directory to quarantine. There is no recursive delete. Memberships/binding are cleared,
operational accounts retired, device/runtime/capture files leave the active namespace, and
company administrator/defaults/revisions/configuration/audit/backups/app assets remain.

Success is **awaiting_restart**, not complete. Restart verifies no local ship is active and company
credential/default integrity survived. The company console then permits registration again. A fresh
registration gets a new UUID even if its display name or usernames are reused; old media is not seeded
from reset ship files. Approved company reference copies may be seeded intentionally.
Manifest-referenced guide audio requires explicit reference classification and receives a retained
company copy; ordinary generated TTS cache remains ship-owned and is removed from active storage.

## Failure and recovery

Operations expose ID, kind, state, step, timestamps, ship ID, sanitized error and recovery status.
Request passwords, bearer tokens and bcrypt password values are not stored in metadata journals.
File manifests use SHA-256 integrity hashes.

- Registration: load the incomplete operation for retry; keep its original request and ship UUID.
  Partially initialized storage is retained, owned by an installation/operation marker.
- Rehearsal: retry with the same request ID after fixing disk/permission errors. Existing destination
  files must match their expected bytes; collisions fail rather than overwrite.
- Activation/reset: retry the journaled operation after fixing the cause, or use **Recover previous
  binding** with fresh company authentication. Quarantine is preserved until verification.
- Migration rollback verifies untouched original files and restores the prior logical binding,
  retaining the rejected managed ship copy in quarantine and reopening registration preparation.
  Create a new rehearsal after rollback. A changed company credential requires an explicit,
  credential-preserving recovery procedure; rollback refuses to resurrect an older credential.
- Reset rollback restores the exact quarantined snapshot (or its verified backup), then restores
  logical metadata. A newer storage operation/other ship blocks stale rollback.
- All rollback completion also requires restart verification. An interrupted account write matches
  journaled before/after hashes; unknown bytes require recovery and are never overwritten.
- Interrupted reset-rollback copies retain operation-owned partial files in the backup's
  `restore_parts` directory. Retry verifies each existing prefix against the source, appends the
  remaining bytes, verifies size/SHA-256, and publishes without replacing an existing target.
  Unknown partial or destination bytes block recovery and must be preserved for inspection.
  Other inventory mismatches/collisions remain blocking; preserve the operation directory.
- Preserve an unexpected recovery destination. Never replace it to force a retry.
- Metadata schema mismatch/corruption requires restoring a verified platform backup with NAVIKA
  stopped and the original root retained for investigation. Do not overwrite the current database
  during a running operation. Normal rollback keeps journal history; it does not replace SQLite
  wholesale with an old snapshot.
  SQLite backups include the root ownership marker; retain that marker with the installation identity.
- There is no automated purge. Backups/quarantine intentionally contain sensitive operational
  history and private credential snapshots; secure them with the host's access controls.

Read-only diagnostics: `python backend/platform_cli.py status`.
Inventory requires maintenance: `python backend/platform_cli.py inventory`.
With the server stopped, explicit fresh authentication can run
`python backend/platform_cli.py verify-restart`. It refuses another worker's root lock.

## Verification and limits

`backend/test_phase2_platform.py` uses generated disposable roots. Existing Phase 1/domain
suites remain applicable. `scripts/phase2_fixture_server.py` refuses a root without the
`NAVIKA_PHASE2_DISPOSABLE` marker and starts no AI/ADB/Unity. It exposes a **test-only**
simulated-restart route; that route is absent from production. `scripts/test_phase2_page.cjs`
refuses a server without the fixture health marker and tests real browser login and services.

A real interpreter-restart test separately verifies persistence. Browser fixture restart is a
simulation and does not prove full model startup or headset behavior. Full AI startup, deployed
root permissions/launcher environment, and actual Quest recording/guide/cast behavior after an
approved disposable migration still require deployment validation before live migration.
No Unity source or date-wise export/import transfer utility is included.

## Remediation and imported reference datasets

Rollback intent/progress precede filesystem changes. Logical restore, generation, device
authorization epoch and rollback journal transition commit together; boot verification likewise
commits operation completion, readiness and maintenance clearance together. Interrupted rollback
is resumed on boot, with unknown bytes failing closed. Reset completion verifies quarantine and
backup contents, not just their existence. See `PHASE2_REMEDIATION.md` for the seven-finding gate.

The installation device authorization epoch is monotonic across logical rollback. Renewed
legacy-mode device authorization uses a company-runtime overlay, preserving the original legacy
credential file. Users reconnect through the existing signed-in flow; no password replacement is
performed. Company conversations use separate company storage and stable Company account identity;
they remain available without ship membership after reset and migration rollback.

Imported references are isolated under each local ship's `imports` directory. Reset preview
includes their package count and logical asset bytes; the full ship manifest includes published,
inbox and work files. Reset quarantines their registry state, and rollback restores the saved
registry with the verified files. Returning to legacy mode leaves imported registries quarantined
and skips import startup recovery. See `IMPORTED_PACKAGE_CONTRACT.md` for the handoff contract.

