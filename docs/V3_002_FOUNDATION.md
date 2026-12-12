# V3-002 — Isolated metadata foundation (increment 1)

Status: IN PROGRESS. SQLite is the selected initial storage engine; no production cutover authorized. V3-001 benchmark and synthetic recovery evidence: V3_STORAGE_DECISION.md. Legacy baseline/restore on protected copy is still required before actual migration. This increment runs only on newly created or explicitly opened V3 stores and is not connected to Flask routes.

## Contract

v3_metadata.py provides a small service-facing MetadataRepository protocol and SQLiteMetadataRepository adapter. Schema revision 1 (independent of product version) contains model, logical system, system instance, namespace, object identity, schema migration ledger and transactional audit. Initial DDL runs atomically; existing files are refused for create, recognized store header and exact ledger required for open, unknown versions fail closed. There is no upgrade from a legacy schema and no automatic initialization. Future migration steps must be additive, checksummed and individually tested. Do not use a live legacy filename.

Objects use UUID4 on creation and keep their identity on rename. The UUID5 legacy_identity helper gives a deterministic proposed ID scoped by model, operator-assigned stable dataset UUID, entity type and legacy integer ID. It does not create a mapping ledger or import data; the future dry-run must detect collisions, reuse dataset IDs across copies, and reconcile persisted mappings. No inferred assignments or joins. Case-sensitive exact technical keys are a provisional non-destructive policy, not a claim about source database identifier rules. Namespace components are non-null; blank means not applicable, assignment is explicitly assigned/unassigned. Layer distinguishes source, warehouse, consumption, native and interface. A system can have multiple roles through its namespaces. Object keys are unique per namespace (not per kind); cross-model parent links are blocked by composite foreign keys. Fields, relationship predicates and lineage are later increments.

Writes use foreign keys, local WAL, one-second busy timeout, transaction rollback and optimistic object revisions. Audit is atomic with the mutation; actor is a caller-supplied local identifier, not an authenticated user, and audit is not tamper-proof against direct file access. Do not expose the repository directly as an API. Model IDs constrain reads but are not authorization; future routes must enforce permissions. New file creation is exclusive with mode 0600 on POSIX; use a protected local directory. Opening a V3 file requires valid application ID/version and ledger, not a full schema or corruption attestation. Do not manually modify the ledger. No secrets or data from external systems.

## Local synthetic smoke

From the accepted checkout:

```bash
python3 -B -m pytest -q tests/test_v3_metadata.py
```

Seven tests cover exclusive initialization/reopen, scoped duplicate names and paging, cross-model rejection, rename/stale revision/audit rollback, legacy/unknown version refusal, deterministic ID proposals and layer distinction. No new dependencies, no service restart, no UI routes; browser/UDA deployment acceptance remains future work. On rollback, revert code before integration; disposable V3 files are separate from legacy, never overwrite the legacy database. Keep failed initialization files for inspection; do not automatically delete arbitrary paths. Next: legacy inventory/dry-run on synthetic legacy schema, mapping ledger and reconciliation, fields/metadata service, then screen work subject to Application-Standard gate.


## Snapshot input preparation

See [format-1 snapshot preflight](V3_SNAPSHOT_PREFLIGHT.md). Snapshot natural-key proposals are separate from legacy integer IDs. No persisted mapping or actual migration yet.


## Revision 2

See [persistent identity reservations](V3_IDENTITY_RESERVATIONS.md) for the additive revision 2 ledger and explicit upgrade contract. Reservations are not materialized entities.


## Revision 3

See [canonical field metadata](V3_FIELD_METADATA.md) for field identity, scoped ownership, editable attributes and explicit upgrade to current from protected V3 copies. No legacy import yet.
