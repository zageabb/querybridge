# V3-001 — Storage evaluation results and proposed decision

Status: COMPLETE for engine selection and synthetic performance/recovery gates. SQLite selected for initial V3 following operator continuation and full-size recovery acceptance; actual legacy recovery remains a migration prerequisite. This is not a production cutover or permanent dual-engine commitment.

## Operator evidence

Benchmark revision 2, merged PR #29, exact merge commit db59aea790a80b9172150867ed5dd49badde59a0. Reported by operator from Ubuntu on 2026-12-12; PostgreSQL 16.16 in temporary local container, SQLite 3.37.2 in temporary file. Default synthetic workload: 2,000 objects, 100,000 fields, 20,000 predicates, 100,000 lineage edges, ten consumers, 4,000 input references. Same fixture SHA-256: 09051504c433d5cf7c62256220bbd93ebdca4e640d9ab8f6c294232635f98a3a. Operator reported matching counts, matching hash and both workload gates true. Raw result files and detailed query plans not collected by reviewer; numbers below are transcribed from the supplied summary.

| Operation | SQLite | PostgreSQL |
|---|---:|---:|
| Collation | BINARY | C |
| Initial load (seconds) | 0.930 | 8.191 |
| 1 editor, 4 readers: browse p95 ms | 14.343 | 4.869 |
| lineage p95 ms | 2.866 | 4.571 |
| relationships p95 ms | 0.674 | 3.437 |
| write p95 ms | 18.088 | 17.640 |
| 4 editors, 4 readers: browse p95 ms | 12.030 | 7.251 |
| lineage p95 ms | 2.197 | 6.489 |
| relationships p95 ms | 0.604 | 5.142 |
| write p95 ms | 23.440 | 22.831 |

Both scenarios on both engines: no busy/conflict/incorrect/other failures in measured or warmup rounds, revision reconciliation true, stale update rejected true. Both integrity checks true. Original revision 1 PostgreSQL browse mismatch is resolved in revision 2; do not use revision 1 as engine-disqualifying evidence. The fix changed the synthetic browse collation and range bounds together, so it does not establish the exact internal cause independently.

## Recommendation

Retain SQLite for the initial V3 implementation. Both engines satisfy performance targets by wide margins; SQLite is simpler to deploy and operate in the current single-server metadata application, avoids a new runtime dependency, and has strong observed load, lineage and join lookup performance. PostgreSQL is faster at this browse workload and marginally faster at concurrent writes. Container/network overhead, SQLite durability settings, simplified query shapes and distinct-field writes mean this is not a general engine performance ranking. No production query plans, simultaneous same-row editing, multi-instance use or restore of actual legacy data has been tested.

Use a separate V3 SQLite store in development, with foreign keys on, WAL on a local filesystem (not a network share), explicit transactional writes, bounded busy timeout, optimistic revisions, stable UUIDs, scoped keys and audit. Preserve the existing isolated in-memory read-only AI projection. Separate repository/service interfaces from persistence, keep SQL dialect-specific details in the adapter, portable snapshot semantics and stable IDs. Do not build two runtime backends in parallel. Revisit PostgreSQL when requirements include multiple application hosts writing a common store, database-managed role separation, sustained write contention, or a measurable failure to meet workload targets. Re-evaluate on the real query/workload and perform rehearsed migration before switching. Single-writer serialization is still a SQLite limitation even in WAL mode.

## Backup/restore gate

The new synthetic rehearsal creates a separate WAL database, captures an online SQLite backup with a committed revision still in the WAL, modifies the source after the backup, restores into a third disposable file and verifies exact canonical record hashes (including revisions), counts, integrity, referential consistency, source independence and backup independence. Nothing is read from an existing database. Run from the accepted checkout with:

```bash
python3 -B -m scripts.v3_backup_rehearsal
```

Exit 0 = all synthetic checks passed, exit 1 = failed check, exit 2 = setup error. The result is count/hash evidence only. Small fixture tests are part of the normal CI; default full fixture must also be rehearsed on the operator host. This is not a backup tool for production. The actual legacy database inventory, protected online backup, independent restore and old-app smoke on a copy remain prerequisites to migration/cutover; never use only v1 export for rollback. Owner must accept the engine recommendation before V3-002 persistence implementation; do not claim release or production readiness from this evidence alone.

## Integration evidence

PR #29 merged db59aea790a80b9172150867ed5dd49badde59a0 from head 9dc6f2e60270265b036fb4ad958407afad669b4a, ForgeBridge success 2026-12-12 00:13:38 UTC and hosted Python/UDA success. Individual test counts not available from published status. This increment's exact-head CI and local backup rehearsal are pending.


## Full-size recovery acceptance — 2026-12-12

Operator provided successful JSON and exit output from merged PR #30, 0692a32c7205f2ca6cae657451bf5724de7a90ba, on Ubuntu / SQLite 3.37.2. All eleven checks true; backup 0.108 s, restore 0.088 s. Counts: 10 consumers, 100,000 fields, 4,000 inputs, 100,000 lineage edges, 2,000 objects, 20,000 predicates (226,010 total). Snapshot, backup and pre-edit restore SHA-256 all 02d7fdf7efb72fb4f7e7b3965c69699ac451ded56c225c86ee8ee3a642669921. WAL, independent source/restore writes and all three integrity checks passed. Operator supplied evidence, not independently retrieved raw artifact. PR #30 exact head 6f4ae290a5b4db4739c01406cc9eed60fcafd2fe had ForgeBridge success 01:03:09 UTC and hosted Python 75 passed, 1 skipped (opt-in PostgreSQL), UDA success. Proceed with SQLite foundation based on the prior continuation instruction and successful operator rehearsal; actual legacy copy and application rollback remain untested. No production approval inferred.
