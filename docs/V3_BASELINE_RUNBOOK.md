# V3-001 baseline runbook

This increment is read-only with respect to the existing database. It does not migrate or initialize the application. Run the script from the exact accepted checkout, preferably against an owner-protected consistent backup. The tool emits counts, integrity status and ambiguity indicators only; no table/field names from corporate records, credentials, paths, snapshot contents or chat data are included. A missing legacy table or unavailable diagnostic is null rather than zero; nonzero risks need review, not deletion. SQLite read-only mode may still require access to WAL/SHM sidecars; use a consistent copy for production assessment.

Example (adjust absolute database path locally, never put it in Git):

```bash
python3 -B scripts/v3_baseline_inventory.py /absolute/path/to/consistent-copy.sqlite
```

Exit 0: quick check and FK check passed (other risks may remain).
Exit 1: integrity or FK violations, stop migration.
Exit 2: input cannot be inspected. Do not initialize or overwrite it.
The script deliberately does not read snapshot JSON or claim all legacy snapshots have identical contents; the format-1 coverage flag describes current serializer capability. Keep the original database and its backup. No automatic remediation.

Run synthetic tests via the registered ForgeBridge full pytest plan (includes tests/test_v3_baseline_inventory.py), plus normal hosted workflows when available. Independent exact-head status is required before merge; test counts and actual local inventory pending. PostgreSQL evaluation targets and decision criteria are in V3_001_ARCHITECTURE_ADR.md. No PostgreSQL benchmark has yet run. No connection information is needed until the disposable comparison environment is planned.


For protected-copy backup/restore comparison and count-only reconciliation, see [V3_LEGACY_RECOVERY.md](V3_LEGACY_RECOVERY.md). The JSON snapshot cannot substitute for a complete legacy database backup.
