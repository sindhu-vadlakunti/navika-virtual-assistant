# Final Ship Management

This completes the Ship Management work identified by the final completion audit. It
builds on the Phase 1–3 foundations (authentication, ship-scoped storage, registration,
migration, reset/quarantine/rollback, imported packages) without replacing them.

## Role hierarchy

"Platform Admin" is the display name of the installation-wide administrator (formerly
"Platform Admin"). The internal role value stays `superadmin`; ship roles stay
`ship_superadmin`, `admin` and `user`. The installation-level data layer is shown as
"Platform" content/defaults; its storage scope and paths keep the internal name `company`
(`NAVIKA_DATA/company/...`).

| Role | Source of authority | Belongs to |
|---|---|---|
| Platform Admin (`superadmin`) | Provisioned credential file only. A `users.json` row claiming `superadmin` never authenticates. | No ship; survives reset |
| Ship Super Admin (`ship_superadmin`) | Ship account + membership | The registered ship |
| Admin (`admin`) | Ship account + membership | The registered ship |
| User (`user`) | Ship account + membership, optional named permissions | The registered ship |

Backend-enforced matrix (`backend/test_ship_management.py::test_role_by_route_matrix`):

| Action | Platform SA | Ship SA | Admin | User |
|---|:-:|:-:|:-:|:-:|
| Register ship / reset deployment / migration and recovery (`/platform/*`) | Allow | Deny | Deny | Deny |
| Edit Company defaults (`/superadmin/reference`, `/superadmin/maintenance`) | Allow | Deny | Deny | Deny |
| Ship customization (`/ship-content/*`) | Allow | Allow | Deny | Deny |
| Spares required quantity (`PUT /reference/spares/{id}/quantity`) | Allow | Allow | Allow | Deny |
| Create, edit or remove a Ship Super Admin | Allow | Deny | Deny | Deny |
| Create, edit or remove an Admin | Allow | Allow | Create and remove; editing another Admin stays protected (unchanged) | Deny |
| Create, edit or remove a User | Allow | Allow | Allow | Only with `users.manage` |
| View imported data | Allow | Allow | Allow | Allow |

Invariants: the last administrator (Admin or Ship SA) cannot be removed or demoted;
the last Ship Super Admin cannot be removed, demoted or lose membership (appoint
another first). A Ship Super Admin can be created only while a ship is registered.
Every account change still invalidates sessions and paired devices.

The first account bound by a fresh registration is the ship's Ship Super Admin. A
migrated legacy installation keeps its account roles; the Company then appoints a Ship
Super Admin in **User access**.

## Data hierarchy

```text
Company published defaults   NAVIKA_DATA/defaults/published/<version>   immutable, hash-verified
Company approved revisions   NAVIKA_DATA/company/revisions/...          edited only by the Company
Ship overrides               NAVIKA_DATA/ships/<uuid>/overrides/<category>.json
Local operational data       NAVIKA_DATA/ships/<uuid>/...
Imported packages            NAVIKA_DATA/ships/<uuid>/imports/published/... (read-only)
```

`overrides` is one new ship-scoped key in `storage_resolver.SPECS` (legacy location
`data/ship_overrides`). Because it lives in the ship root it is included in backup,
migration, reset quarantine, rollback and storage-generation checks automatically.

### Effective content

`backend/ship_overrides.py` is the single resolver:

```text
effective = Company revision + ship overrides (edit / hide / add)
```

Each Company item keeps a stable identity (its id field, or a normalized name where the
dataset has none). Entries are `edit` (changed fields), `hide`, or `add` (a ship-only
item with a `SHIP-…` id). **Restore** removes the entry and the Company version returns.
Company edits still flow through to ship-edited items for the fields the ship did not change.
A damaged override file never hides Company content (readers fall back to the Company
version and log); writes refuse until it is recovered.

| Content | Model |
|---|---|
| Tools (`tools_reference.json`) | Company baseline + Ship override |
| Safety warnings, safety equipment (`safety_precautions.json`) | Company baseline + Ship override |
| First aid for electric shock, general practices | Company-only (ordered medical procedure / Company wording) |
| Spares catalogue sections (`spare_parts_catalog.json`) | Company baseline + Ship override (incl. required quantity) |
| Maintenance tasks (`<SUBSYSTEM>/data.json`) | Company baseline + Ship override; the schedule uses the effective tasks |
| Test procedures (`<SUBSYSTEM>/data.json`) | Company baseline + Ship override |
| Startup procedures, system specifications | Company-only (ordered energisation sequence / design data) |
| Fault catalogue, approved answers, validation workflows, visual guides | Company-only (AI routing and retrieval index) |
| Stock on hand, Logbook, maintenance history, documents, videos, pictures | Ship operational |
| Imported packages | Imported read-only, presented with `Imported · <source ship>` |

The AI retrieval index is built from Company content; ship overrides change what pages
and APIs show, not assistant answers.

**Spares fix:** the Spares quantity editor previously rewrote the Company catalogue. It
now stores a ship override; the Company catalogue changes only through the Company
reference editor.

### Provenance badges

`Local · <ship name>` marks ship-added, edited or hidden items on Tools, Safety and Spares
and in the customization editor. `Default` appears in the editor, where it matters for
editing; on reading pages an unmarked item is a Company default. `Imported · <source
ship>` is unchanged.

## Registration

**Fresh installation (State A).** The Platform Admin enters ship name, Ship Super
Admin username and password and selects **Register Ship**. On the very first registration
NAVIKA asks once for **Approve Company Content** (inventory and classification of the
reference files), then **Continue Registration** with the same ship UUID and operation
(the password is re-entered; it is never stored). Restart verification marks the ship ready.

**Existing installation.** If legacy operational data exists, direct registration is
refused with *Existing NAVIKA data must be prepared before this installation can be
registered* and the page offers **Prepare Existing Installation**: ship name and accounts
→ inventory and classification → verified backup and rehearsal → activation (Company
password and typed confirmation) → restart. This is the existing Phase 2 path.

## Ship and Storage page

| State | Shown |
|---|---|
| No ship | Registration form, or Prepare Existing Installation |
| Registration incomplete / preparing | Reason and the one next step (Approve Company Content, Continue Registration, Continue Preparation) |
| Restart required | Restart instruction and Refresh |
| Ready | Ship name, Active · Ready, registration date, short id; Manage Ship Users, Data Summary, Reset NAVIKA for New Ship; Imported ship packages |
| Recovery required | Reason and the single correct action (Retry Reset, Retry Activation, Resume Roll Back, Leave Maintenance) with Roll Back where applicable |

### Clear / Reset (Platform Admin only)

One destructive action, worded by state: **Reset NAVIKA for New Ship** (registered) or
**Clear NAVIKA and Start Fresh** (unregistered legacy installation, also while a
preparation is started). On a clean installation it is shown disabled with
"Nothing to clear". Both use the Phase 2 reset lifecycle in `platform_recovery.py`:
preview (fresh Platform Admin password) → typed confirmation (`RESET <ship id>` or
`RESET NAVIKA`) → verified backup → quarantine by move → journal → restart verification
→ roll back available.

The legacy clear moves the ship-scoped legacy stores from `storage_resolver.SPECS`
(accounts, documents, Logbook, stock, maintenance state, conversations, videos, captures,
paired devices, runtime sessions, ship overrides) to `quarantine/<operation>/legacy`. It
keeps `data/` Company content and pictures, the Company-referenced audio cache, the
Platform credential, settings, audit, branding and models in place. Platform Admin
conversations move to Company storage first (the migration rule). A started
preparation is cancelled and its empty ship folder quarantined. The installation stays
in legacy mode with no operational data, so the fresh registration path follows.

A backend older than the page (no `deployment` field) is shown as *Restart required*,
never as *No ship registered*.

Maintenance, inventory hashes, classification tables, rehearsal reports, persistent paths
and the operation journal moved to **Recovery / Migration Tools** (developer only).

Lifecycle errors reach pages as operator sentences (`backend/lifecycle_errors.py`); the
journal and the protected log keep the full diagnostic.

## Live installation: operator steps before live acceptance

1. **Provision the Platform credential.** The current credential file uses a legacy format
   that the secure login does not accept. Run the existing backup-verified tool:
   `.\.venv\Scripts\python.exe backend\provision_security.py --username PlatformAdmin --replace --backup-dir <folder outside the application>`.
   Login, reset, activation and roll back require this provisioned password.
2. **Regenerate the Visual Guide audio cache.** On 2026-10-26 the live
   `data/visual_guide_audio_manifest.json` referenced 2,422 clips, of which 2,329 were
   missing from the (git-ignored) `media/tts_cache`. The rehearsal safeguard correctly
   refuses to activate data whose references would break ("A referenced operational
   file is excluded from activation"). Regenerate the clips with the existing resumable
   tool (`backend\generate_visual_guide_step_audio.py`, check with `--status`) before
   preparation. Do not remove manifest entries or bypass the check.
3. Run **Prepare Existing Installation** on the live installation (approved migration).
4. Appoint the Ship Super Admin in **User access**.

## Defect found by real-data acceptance

Lifecycle manifests are written as UTF-8 (`file_safety.atomic_json`), but nine readers in
`platform_recovery.py`, `content_registry.py`, `migration_service.py` and
`ship_registry.py` used `read_text()` without an encoding, i.e. the Windows code page.
The real dataset contains `Equipment’s Control and BITE Unit (ECBU) Replacement .png`,
so reset restart verification ("Reset backup does not match the journal") and
published-default verification ("Stored files do not match their verified inventory")
refused valid data. The readers now use UTF-8; the safeguards are unchanged.
`test_non_ascii_file_names_survive_publication_reset_and_restart` fails without the fix.

## Verification

- `backend/test_ship_management.py`: role matrix, escalation attempts, last Ship SA,
  overrides per category with Company hashes unchanged, spares fix, damaged store, schedule,
  friendly errors, deployment states, legacy preparation with override migration, full
  reset → re-registration cycle with an imported package.
- Browser: `scripts/test_phase2_page.cjs` (fresh registration, approval, continue,
  ready, users, reset, recovery state, mobile) and `scripts/test_ship_final_page.cjs`
  (Ship SA customization and badges, Prepare Existing Installation) on
  `scripts/phase2_fixture_server.py` (`--phase3`, `--legacy`).

The 2026-10-27 deployment audit in `DEPLOYMENT_AUDIT_2026-10-27.md` supersedes the older
role labels, developer-password behavior, active Platform chat retention and shared-edit policy above.
