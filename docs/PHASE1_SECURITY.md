# Phase 1 security and reliability

This change retains FastAPI, opaque sessions and the existing JSON domain stores.
It adds no ship registration, ship database, migration, reset, or imported datasets.

## Deployment prerequisites

Do not run provisioning or tests against the operational dataset implicitly.
Stop NAVIKA before explicitly changing company credentials. Ordinary user
credentials and records are not automatically migrated. A legacy username-only
company credential file no longer authorizes any password.

Run the local interactive command only when credential replacement is approved:

```powershell
.\.venv\Scripts\python.exe -B backend\provision_security.py --username <company-username> --replace --backup-dir <protected-backup-directory>
```

For a fresh installation without an existing credential file, omit `--replace`
and `--backup-dir`. Replacement requires a typed confirmation and a hash-verified
backup. Passwords are entered through a hidden prompt, never command arguments.
Use at least 14 characters, at most 72 UTF-8 bytes. The company credential and
device credential hashes get current-user/System/Administrators ACLs on Windows
(owner-only permissions on POSIX). Treat backups as sensitive and protect their
directory too. Recovery is an explicit local replacement with a new password;
do not enable the optional developer mode as ordinary password recovery. Restart NAVIKA after replacement
to revoke existing in-memory sessions. No live provisioning was run during development.

### Optional direct-local developer maintenance mode

The explicit process setting `NAVIKA_ENABLE_DEVELOPER_TIME_LOGIN=true` enables an
additional developer fallback for `superadmin`, only when that is the configured
Company identity (or the unprovisioned default identity). It is disabled by default.
The fixed bcrypt credential is checked first and retains its normal validation.
The fallback uses the login display's server-local clock, accepting only the current
and immediately previous minute, with the existing lockout and session/logout behavior.
It does not provision or persist credentials. This opt-in supersedes the earlier
blanket prohibition on clock-derived authentication for this maintenance context only.

Only direct loopback requests with a literal localhost/loopback Host qualify.
Forwarded/proxy headers and nonmatching Origins disqualify this fallback; it is not
supported through a reverse proxy, tunnel, remote client or arbitrary hostname.
Ordinary accounts, fixed Company authentication and device authorization are unchanged.
Audit records identify the method, outcome and context, never the submitted value or
derived digits. No public UI exposes the setting or calculation. Enable it only for
controlled local maintenance and remove the setting afterward. Existing opaque sessions
remain valid until logout/revocation/expiry or server restart, as before.

## Browser authentication

`/login` retains its bearer-token response and additionally sets an HttpOnly,
SameSite=Strict cookie for same-origin media/iframe requests. This installation
uses loopback HTTP; use one consistent hostname (`127.0.0.1` or `localhost`).
Cookie-authenticated mutations require a matching Origin. Bearer API/device
clients do not require an Origin, but a supplied cross-origin Origin is denied.
Operational responses use private/no-store caching and nosniff. Logout and
session revocation invalidate both header and cookie access to the same token.
Operational polling and the cast iframe are deferred until authentication.

Published login assets remain public. Operational API routes, uploaded documents,
Logbook media, procedure videos, screenshots and recording previews require
authentication. Deleted documents are checked against the active registry even
if physical cleanup was blocked. Existing browser fixtures that fabricate a
successful login without a token cannot exercise authenticated backend behavior.

## Unity/device integration

Any signed-in NAVIKA User, Admin or Super Admin can POST `/security/devices` with JSON
`{"device_id":"<stable-device-id>"}`. By default this enrolls a trusted device
without automatic expiry. The response contains a random
credential once; only its SHA-256 hash is persisted in `backend/.devices.json`.
Use `Authorization: Bearer <device-credential>` on Unity HTTP requests. Keep it
in protected device configuration, not source, URLs or logs. Pair again to
replace it, or DELETE `/security/devices/<device-id>` to revoke it. Account
session invalidation also revokes device credentials issued by that account.
Users can revoke their own enrollment (including failed-setup cleanup); Admins
and Super Admins can revoke any enrollment. Device credentials cannot enroll
another device or access account administration. No Admin session is required
to connect, cast or send guidance to an enrolled headset.
The device credential persists across USB reconnects, APK restarts and server
restarts. An explicit `hours` value (1–720) is available for temporary devices;
it is not required for ordinary use. Missing/invalid enrollment and revoked
credentials still fail closed. Browser login/session lifetimes are unchanged.

For a previously approved, unexpired enrollment, the local administrator can
explicitly retain its token while removing its time limit:
`backend/provision_security.py --trust-device <device-id> --backup-dir <protected-directory>`.
This command requires an exact device match, current issuer approval and a
verified byte-exact private backup before writing. It never runs on startup.
Recovery: stop NAVIKA, restore the verified device-store backup with private
permissions, then restart. This restores the prior time limit without replacing
the headset's token; it does not affect Company/user passwords or domain data.

The credential can access visual guidance, validation, speech/assistant runtime
routes and Logbook acknowledgement, but not account management, reference
administration, file browsing or gateway controls. Device identity and existing
session ownership are checked. Device assistant requests remain ephemeral rather
than appending to the pairing administrator's private conversation history.

There is no anonymous compatibility switch. Existing Unity clients must attach
the credential. Actual Unity/headset acceptance is required before deployment.
This repository's Android casting NCP token is a separate transport credential.

## Casting

Python generates a private per-process gateway control credential and passes it
to its Node child. Direct unauthenticated control/snapshot requests are denied.
Browser WebSockets require an allowed Origin and a user cookie validated against
FastAPI. Active browser streams are rechecked every five seconds and closed when
the session is invalid, revoked, or the backend becomes unavailable. The control
credential is never returned in browser status or included in a URL.

## Uploads and recovery

`NAVIKA_MAX_UPLOAD_BYTES` limits total HTTP bodies (default 512 MiB); do not raise
it without considering disk and memory. Multipart parsing may spool files to the
OS temporary directory. Document/video persistence copies spooled uploads in
chunks; acknowledgement filenames are random and independent of record IDs.
Unknown records and unsupported suffixes are rejected before creating media.

Account saves and last-administrator checks share a mutation lock, with atomic
file replacement. Concurrent deletions/demotions cannot remove the final administrator.
Device credentials also verify their issuing administrator's current credential
fingerprint; role/password changes fail closed even if credential cleanup fails.
Document registration rolls back failed writes; deletion commits metadata before physical cleanup.
Recording saves copy first and remove the source/sidecar only after metadata
registration succeeds. Failed metadata commits preserve source recordings.
Video replacement preserves original bytes until metadata commits; hidden
`.recovery` copies may remain after interruption. Do not delete such copies
without reconciling the video metadata and backing up both versions.

Corrupt JSON stores cannot be overwritten by a fallback state in the affected
settings, maintenance, Logbook, visual/validation and document save paths.
Preserve the corrupt file, suspend writers, inspect a backup, and restore into a
disposable installation first. There is no automatic dataset repair or migration.
Reference backup names include microseconds and a random suffix.

Audit details redact credential-related fields. An audit disk-write failure is
reported to server logging without misreporting an already committed domain
operation as failed. This is not a tamper-evident audit system.

The current single-process JSON design still has no transaction spanning every
domain store and media file. Process-local locks do not support simultaneous
external writers. Retain verified operational backups and do not run maintenance
scripts concurrently with the server. Interrupted post-commit cleanup can leave
recoverable duplicates; no automatic destructive cleanup was introduced.

## Isolated verification

Run backend tests from a disposable repository/data copy. Importing `auth` no
longer writes credentials, but several existing services and tests still have
runtime initialization behavior. Do not point tests at live stores.

`backend/test_phase1_security.py` tests real routes/session middleware without
AI startup, and can also start an explicitly disposable browser fixture:

```powershell
.\.venv\Scripts\python.exe -B backend\test_phase1_security.py
# In another terminal, use the PHASE1_BROWSER_URL printed above:
$env:NAVIKA_PREVIEW_URL = '<printed-url>'
$env:PLAYWRIGHT_MODULE = '<existing-playwright-module-path>'
node scripts\test_phase1_browser.cjs
```

The browser script refuses a server without the disposable fixture marker.
It verifies deferred pre-login requests, actual login, HttpOnly media cookies,
range downloads, advancing MP4 playback, Documents rendering and logout.
Fake-headset gateway tests prove the PC pipeline, not physical MediaProjection
consent, deployed Unity headers or headset behavior.

### Verification performed on 2026-10-24

- Disposable pre-change baselines: 89 domain/account tests, 50 visual/validation/
  reference tests, and 10 gateway tests passed.
- Final selected backend regression run: **185 passed**, plus **215 subtests**.
  One existing Starlette/httpx deprecation warning remains.
- Edge browser checks passed for login/responsive behavior, Documents,
  fixture H.264 casting, and the real HTTP/session/media disposable fixture.
- Python AST parsing, four JavaScript syntax checks and `git diff --check` passed.
- Fingerprints of 23 live top-level data/credential files were unchanged.
  No live device credential file was created and no live provisioning was run.
- Older DOM-only video/history scripts could not execute because their optional
  `jsdom` dependency was unavailable. No dependency was installed.

Full AI-model startup, physical Quest consent/capture and deployed Unity/device
credential handling were not tested. Treat this as code-review-ready Phase 1;
operational acceptance requires controlled provisioning and real-device checks.

### Final-review remediation on 2026-10-24

- Device ownership checks now use FastAPI's parsed request models and shared
  route/query dependencies. JSON media-type variants receive the same checks;
  duplicate identity query parameters are rejected before route execution.
- Video upload and replacement share one allocation lock and exclusively reserve
  destination files. Failed replacement removes only its own reservation.
- Missing stock storage can initialize normally. Corrupt or invalid existing
  stock storage blocks writes and returns a recovery-required HTTP 503; retain
  the original bytes and recover explicitly from a verified backup.
- Logout hides operational views immediately, awaits recording shutdown before
  revocation, and confirms the server response before clearing session state.
  Failed shutdown/revocation offers retry and keeps sign-in disabled. An expired
  session clears the HttpOnly cookie; unconfirmed recording shutdown is reported.
- Windows containment rejects rooted, drive-relative, UNC and alternate-stream
  paths and checks resolved junction targets against the storage root.

Verification used disposable storage only: the combined regression run passed
219 backend tests and 215 subtests; the final targeted remediation run passed
39 tests (34 overlap the combined run and five additional recovery/path cases).
The existing Starlette/httpx deprecation warning remains. Browser authentication,
HttpOnly media/range/playback, Documents, login/responsive UI, casting and five
logout failure/retry scenarios passed. The login UI fixture now explicitly
expects expired-session logout for its deliberately tokenless mock login;
real-session revocation is covered separately. No live provisioning, data
migration or Phase 2 work was performed.
Python AST parsing, six JavaScript syntax checks and `git diff --check` passed.
All 24 recorded live data/credential paths matched their original fingerprints,
including the continued absence of the live device-credential file.
