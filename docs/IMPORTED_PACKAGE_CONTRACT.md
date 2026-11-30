# NAVIKA imported package handoff, version 1

NAVIKA exports its local ship through `POST /imports/export` (Platform Admin or Ship Super Admin).
It creates a complete UUID folder under that ship's `exports/` directory. Copy the entire
folder into the receiving ship's inbox; transport remains an explicit operator action.
NAVIKA validates, registers, publishes and browses the delivered dataset. Accounts,
credentials, conversations, shared defaults and previously imported data are excluded. No USB or arbitrary-folder scanning,
archive extraction, local reconciliation, or imported-data merge is performed.

## Storage and delivery

The layout adapts Phase 2's local deployment boundary:

```text
NAVIKA_DATA/
  company/platform.sqlite3
  ships/<local-ship-uuid>/imports/
    staging/inbox/<package-uuid>/
      manifest.json
      manifest.sha256
      documents/ images/ videos/ logs/ reports/
    staging/work/<publication-operation-uuid>/
      dataset/
      parts/
    published/<source-ship-uuid>/<package-uuid>/
      manifest.json
      manifest.sha256
      documents/ images/ videos/ logs/ reports/
```

Only manifest-listed files may exist in a completed delivery, plus the two envelope files.
Empty category folders are permitted; unrelated directories/files are rejected. Asset paths
must begin with their category. Platform control filenames such as storage_root.json,
platform.sqlite3 and backend.lock are forbidden. Deliver directories, not ZIP transfer archives.

A Platform Admin or Ship Super Admin can query `GET /imports/staging` to obtain the authoritative inbox.
The default follows the current local ship UUID. Optional `NAVIKA_IMPORT_STAGING_ROOT` must
be an absolute directory inside that deployment's inbox, never an external/application folder.
After reset/re-registration the utility must query the new inbox; old inbox paths are rejected.

Build a delivery as `<package-uuid>.partial` inside the inbox and rename it to the canonical
lowercase UUID only after all writes and hashes are complete. Partial names are not discovered.
Do not modify or remove a completed delivery before publication acknowledgement. Normal use of
this handoff is by the same permitted OS account that owns the private NAVIKA root.
The package directory name must equal manifest.package_id.

`manifest.json` must be strict UTF-8 without a BOM. UTF-16/UTF-32 and malformed UTF-8 are rejected.
`manifest.sha256` is the lowercase SHA-256 of the exact original UTF-8 bytes of manifest.json, optionally
followed by a newline. It is not a hash of a reserialized object and is not stored inside the
manifest itself. Same package UUID plus same digest is idempotent; same UUID plus another digest
is rejected, including across retained deployment history. Do not reformat a manifest and reuse
its package UUID. Source display names are snapshots and never identifiers.

## Manifest

The following example's log asset contains exactly the UTF-8 bytes `{"ser":"701"}`, with no newline.

```json
{
  "schema_version": 1,
  "package_id": "11111111-1111-4111-8111-111111111111",
  "source": {
    "ship_id": "22222222-2222-4222-8222-222222222222",
    "ship_name": "INS Example",
    "installation_id": null
  },
  "created_at": "2026-10-26T09:00:00+05:30",
  "exported_at": "2026-10-26T09:01:00+05:30",
  "selection": {
    "start": "2026-10-01",
    "end": "2026-11-01",
    "basis": "operational_date",
    "timezone": "Asia/Kolkata",
    "semantics": "start-inclusive/end-exclusive",
    "unknown_dates": "preserve"
  },
  "records": [
    {
      "record_id": "log-701-v1",
      "origin_id": "701",
      "revision": 1,
      "category": "logs",
      "operational_date": "2026-10-24",
      "created_at": null,
      "updated_at": null,
      "source_timezone": null,
      "data": {
        "ser": "701"
      }
    }
  ],
  "files": [
    {
      "asset_id": "log-701-json",
      "path": "logs/log-701.json",
      "category": "logs",
      "mime": "application/json",
      "size": 13,
      "sha256": "aa5f51fd6271401f2d410463aad51882438a82464cb085a28c3ea8a4c76b27e5",
      "record_ids": [
        "log-701-v1"
      ]
    }
  ],
  "counts": {
    "files": 1,
    "records": 1,
    "bytes": 13
  }
}
```

All top-level members shown are required; unknown members and unsupported schema versions are
rejected. Source installation UUID may be absent or null. Ship/package IDs must be canonical UUIDs.
Record IDs are unique within a package; origin_id retains the stable source-system identity
(for example the Logbook serial). Revision may be string, integer or null. Asset IDs are unique,
printable single URL segments and must not be '.' or '..'. File record_ids refer to package
record IDs, which resolve to the source origin/revision. Record content stays in the manifest;
it is never copied into operational JSON or SQLite journals.

Supported categories are documents, images, videos, logs and reports. Packages are independent
snapshots: overlapping ranges, repeated source records/revisions, and identical filenames in
other packages are retained without merging. Files include normalized forward-slash relative
paths, category, MIME, byte size, SHA-256 and source record relationships. Duplicate NFC/case-folded
paths are rejected. Drive/UNC/ADS paths, '..', aliases, reserved Windows names, links, junctions
and reparse points are rejected. Hard-linked delivery files are also rejected.

Supported media: PDF, UTF-8 text/CSV/JSON, PNG/JPEG/WebP, MP4/WebM, and download-only DOCX/XLSX/PPTX.
MIME and extension must agree; media signatures are checked. Office containers have member-name,
member-count and expanded-size checks and are not extracted. Their content-type XML must identify
the matching non-macro document family and their root relationship must target its main part.
VBA projects/signatures, macro-enabled types/relationships, encrypted/linked parts and XML DTDs
are rejected, even when renamed DOCX/XLSX/PPTX. XML metadata is bounded to 1 MiB per part and
8 MiB total; malformed XML/ZIPs are rejected. HTML, executable and macro-enabled
Office extensions are unsupported. File/media responses are authenticated, private/no-store,
nosniff and sandboxed. No credentials occur in URLs.

## Date semantics

- Selection basis: operational_date, created_at or updated_at.
- Calendar ranges use YYYY-MM-DD; timestamp ranges require RFC3339 with explicit offset or Z.
- All ranges are start-inclusive/end-exclusive, with start strictly before end.
- The timezone is an IANA timezone name; date/timestamp provenance is retained.
- Known record basis dates must belong to the declared selection. Unknown legacy dates remain null,
  under the explicit unknown_dates=preserve policy. They are never invented from file timestamps.
- Original created/updated timestamps and record timezone remain null when unavailable.
- Package creation/export timestamps and NAVIKA receipt/validation timestamps are separate facts.
- Filesystem modification times are never an export/import filter or proof of content integrity.
  Each asset access verifies size/link state and SHA-256 before serving GET/HEAD/Range responses;
  there is no timestamp/identity-based integrity cache.

## Validation and publication

Platform Admin is required to discover/receive/resume staged packages. Normal local User,
Admin and Company sessions may browse published imports. Every metadata/GET/HEAD/media request
uses local authentication and current local ship context plus source/package/record or asset identity.
Device credentials cannot access these routes.

Intake validates manifest/digest/identity/date/count/type/limit rules, then exact file correspondence,
sizes and hashes before publication. Receipt and operation IDs, timestamps, statuses and sanitized
results are retained. SQLite stores package/receipt metadata only. Manifest record bodies stay in
dataset files and are not written to operation journals.

Publication uses a journal, private work directory and verified resumable partial prefixes. A
completed work dataset is renamed into the immutable published namespace before the SQLite
publication status is committed. Restart can finish a verified moved dataset, resume a matching
partial copy, or fail closed on unknown bytes. Re-delivery cannot replace another package.
A missing staged source can be recovered from a complete verified work dataset; incomplete work
requires the matching delivery again. Unapproved new deliveries are never auto-published at startup.

Installation ownership detection never parses package payload markers in owned ship import
namespaces or their backup/quarantine mirrors, including unfinished `.partial` deliveries.
Directory reparse checks still apply. Actual nested installations remain forbidden, including
attempts to initialize one beneath a payload directory. Completed packages cannot contain
platform control filenames.

Reset snapshots include eligible pending import journals for the current ship and generation.
Rollback verifies their source/work/published manifests, complete files and private partial
prefixes before rebinding them to the resulting generation in the same logical-restore
transaction. Restart recovery and explicit resume can continue that work. Unrelated/stale
operations are not rebound; migration rollback to legacy does not activate rejected ship imports.
Unknown bytes block recovery. Older snapshots that contain pending packages without their
operation journals require explicit verified recovery and fail closed rather than guessing.

Source identity is preserved claimed metadata in v1. Hashes establish integrity; authenticating the
producing ship/transfer is the future external utility's responsibility.

## Limits

All limits are positive process environment settings:
| Setting suffix after NAVIKA_IMPORT_ | Default |
|---|---:|
| MAX_MANIFEST_BYTES | 4 MiB |
| MAX_RECORDS | 50,000 |
| MAX_FILES | 10,000 |
| MAX_FILE_BYTES | 2 GiB |
| MAX_TOTAL_BYTES | 16 GiB per package |
| MAX_TEXT_BYTES | 16 MiB |
| MAX_STORED_BYTES | 64 GiB declared deployment assets |
| MAX_PACKAGES | 1,000 reserved/published deployment packages |

Office expanded size is capped at 256 MiB and 10,000 entries. Package limits are logical asset
budgets, not disk-free-space guarantees: reserve capacity for inbox/work/published copies and
Phase 2 backups/quarantine. Rejected validation attempts do not consume published-asset reservations;
validated failed publications retain their reservation until recovered/reset. No automatic purge is included.

## API

- GET /imports/context: registered Local Ship and validated source ship summaries.
- GET /imports/packages: current deployment package history.
- GET /imports/sources/{source-uuid}/packages: one source's package history.
- GET /imports/sources/{source-uuid}/packages/{package-uuid}: read-only records and asset descriptors.
- GET/HEAD .../{package-uuid}/assets/{asset-id}: protected media/downloads; byte ranges supported.
- GET /imports/staging: Company-only candidates and configured inbox.
- GET /imports/receipts: Company-only receipt history.
- POST /imports/staging/{package-uuid}/receive: explicit Company intake/validation/publication.
- POST /imports/operations/{operation-uuid}/resume: Company-only retry of an existing import operation.

The frontend adds Local Ship identity, source ship summaries, package history, category browsing,
source records, images/video playback and document/report links. Every dataset is labelled
'Imported from ...'. Ordinary users have no receiving or mutation controls.

There is no casual package deletion endpoint. Removal is deferred. Deployment reset includes the
entire imports namespace (including staging/work), shows package counts, backs it up and moves it
with the ship into quarantine. Registry status changes occur in the reset transaction; rollback
restores saved package metadata with the files. New ship registration never adopts old import data.

## Acceptance still outside this implementation

The external utility and real cross-ship transfer acceptance remain separate. Existing Quest/Unity
workflows were not changed; physical validation is still needed for the Phase 2 gateway-finalization
behavior. Browser tests use synthetic, local disposable packages and an actual generated WebM clip.

Catalogue record categories `tools`, `spares`, `maintenance` and `stock` are also accepted in v1.
They carry JSON records; they never update the receiving ship's operational catalogues or stock.
Older receivers that do not recognize these categories reject the package rather than partially importing it.
