# V3-002 — Protected legacy database recovery acceptance

Status: IN PROGRESS. Separate from the format-1 JSON snapshot rehearsal and the earlier synthetic storage benchmark. The operator must first create a consistent, protected SQLite backup of the current legacy QueryBridge database using the SQLite online backup API or a properly stopped/coherent copy, retaining the original. Do not point this command at the live service database. Do not upload database files, credentials, settings, audit/history or corporate metadata to GitHub or CI.

Run from the exact accepted checkout against the protected copy:

```bash
python3 -B -m scripts.v3_legacy_recovery /protected/legacy-copy.sqlite --confirm-protected-copy
```

Requires SQLite >=3.37. Opens source read-only, starts a consistent read transaction, checks ordinary table schema and storage-class-aware row fingerprints (including duplicate multiplicity, unknown tables, explicit values and BLOBs), integrity and foreign keys. Online backup into a new private temporary file, independent restore into another, verifies matching content/schema and counts, then reopens source to check logical content has not changed. All sixteen known legacy tables must be present for PASS; missing tables require review, not an automatic repair. Unsupported virtual/shadow tables or unrelated/V3 databases refused. Uses memory proportional to the largest table's row count for sorting row hashes, local temporary disk for two copies. SQLite read-only WAL access may need sidecars; use a protected coherent copy, not an uncoordinated file copy. No external network, app imports or extension loading. Output known counts, total rows, unknown-table count, checks and count-only baseline risks. Does not disclose raw data or hashes. Logical fingerprints exclude implicit rowids and file/page layout; this is not byte-identical validation, nor a guarantee that a live database is quiescent. No old-app smoke test performed. Temporary copies removed on exit, so this is not a permanent backup.

Exit 0 = recovery checks pass; 1 = a validation gate fails; 2 = refused or unavailable input. A passing result is not migration authorization. Retain the real protected backup, run legacy application smoke separately against an isolated restored copy with no live credentials, and reconcile actual V3 migration before cutover. Six fictional tests; CI never receives the real backup.
