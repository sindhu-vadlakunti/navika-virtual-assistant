# Phase 2 remediation gate

Verdict: **APPROVE PHASE 2** (automated remediation/self-review gate; no live deployment performed).

- Rollback intent, manifests and progress are durable before filesystem changes; partial copies are hash-verified and resumable. Metadata, generation, device epoch and rollback journal finalization share one SQLite transaction.
- Revocation epoch survives managed-to-legacy rollback. Renewed legacy-mode credentials use a company runtime overlay; preserved legacy credential files are not changed.
- Root ownership validation rejects ancestor/descendant installations before ACL, locking or metadata writes, including actual Windows paths.
- Restart completion/readiness/maintenance are committed together; old split-commit states are recovered.
- Reset completion verifies quarantine files/directories, backup content/SQLite identity and absence of the old ship path.
- Company conversation identity is mapped correctly and Company history is stored separately, survives reset and remains authoritative after migration rollback. No Company ship membership is created.
- Gallery apply operations refuse managed mode. Import dry runs no longer create destination directories.

Verification performed in the detached disposable checkout:
- Combined Phase 1/domain/Phase 2/remediation run: 314 passed, 15 subtests passed.
- Final focused remediation run including added legacy-tool/HTTP/old-state cases: 26 passed.
  These runs overlap; do not sum their totals.
- Disposable headless Edge Phase 2 workflow: passed.
- Python compilation, JavaScript syntax and git diff whitespace checks: passed.
- Self-review checked all seven findings against source and the failure/recovery tests.

Physical Quest/full-model startup were not exercised. No live migration, reset or credential replacement occurred.
Phase 3 work begins only after this gate.

