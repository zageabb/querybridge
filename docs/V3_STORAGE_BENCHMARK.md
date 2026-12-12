# V3-001 storage benchmark

This is a synthetic workload comparison, not a migration, production database test or storage decision. It exercises both engines using the same simplified tables, indexes, deterministic metadata and workload. Default: 2,000 objects in ten namespaces, 100,000 fields, 20,000 relationship predicates, 100,000 acyclic lineage edges, ten consuming applications and 4,000 consumption references. Names are invented; no QueryBridge database is opened.

## SQLite (no additional dependency)

From the exact accepted checkout, on the intended Ubuntu host:

```bash
python3 -B scripts/v3_storage_benchmark.py --engine sqlite > sqlite-benchmark.json
echo "exit=$?"
cat sqlite-benchmark.json
```

The database is a new file in an automatically removed temporary directory. WAL, foreign keys and explicit transactions are enabled. Do not provide a production database path; the script does not accept one.

## PostgreSQL (separate operator-controlled disposable test)

Use an empty, dedicated database whose name begins qb_bench_, with a restricted login role that owns the disposable database or has CREATE schema permission. No superuser, CREATE ROLE or CREATE DATABASE privileges. Do not reuse any existing QueryBridge, TAIJU or other application database. The script requires an explicit opt-in, rejects non-benchmark names, elevated roles and existing non-system tables/views, creates a fresh random schema and removes only its known tables/schema without CASCADE. If cleanup fails, inspect the dedicated database before retrying; never drop unrelated objects.

Install the optional benchmark-only driver in a local venv, not in the application runtime or ForgeBridge worker:
```bash
python3 -m venv ~/.venvs/querybridge-benchmark
~/.venvs/querybridge-benchmark/bin/python -m pip install 'psycopg[binary]>=3.2,<4'
```

Set libpq connection settings using your local test values; keep password in protected pgpass or your existing secure auth configuration. Never paste credentials into chat or Git. Example values below are placeholders, not verified server settings:
```bash
export PGHOST=127.0.0.1
export PGPORT=5432
export PGDATABASE=qb_bench_querybridge
export PGUSER=qb_bench_user
~/.venvs/querybridge-benchmark/bin/python -B scripts/v3_storage_benchmark.py \
  --engine postgresql --confirm-disposable-postgresql > postgresql-benchmark.json
echo "exit=$?"
cat postgresql-benchmark.json
```

Use the same host or record server/client placement and hardware. Use TLS appropriate to the host; no driver/server access from arbitrary PR tests. The optional psycopg dependency is solely for this benchmark and does not select a permanent application adapter.

## Comparison and limits

For each scenario (one or four editors plus four readers), execute one warmup and three measured rounds by default. Each reader issues 20 indexed browse, 20 bounded forward lineage and 20 indexed relationship lookups per round; each editor issues 20 transactional revision updates. Read results are checked against independently computed expected rows, write counts reconciled against actual revisions, stale optimistic updates rejected. Record p50/p95, errors and count-only fixture SHA-256 (excluding revision changes). SQLite quick/FK checks and PostgreSQL explicit orphan checks validate fixture integrity. Use identical flags, compare fixture hashes/counts, report failures including warmup, and record host and engine versions. Timing excludes connection setup and expected-result calculation. No retry is performed for lock/busy errors. Writers edit distinct fields; stale same-field update is a separate sequential conflict check, not simultaneous contention. These are simplified indexed query shapes, not actual application query plans. No restore/backup measurements or real migration performed; those remain separate ADR gates. No thresholds are asserted as guaranteed service performance in CI.

Exit 0 means synthetic workload and thresholds passed; 1 means workload/threshold gate not met; 2 means setup/validation error (safe exception class only). Missing PostgreSQL driver or test server is a blocker, not a failed application. Small synthetic SQLite regression tests run under the existing ForgeBridge full pytest plan; full-size runs and PostgreSQL are local acceptance, not hosted CI. No production changes. Report results and decide engine before V3-002; do not create an alpha release tag yet.


## Benchmark revision 2 — portable browse comparison

Operator run of merged PR #28 on Ubuntu reported SQLite 3.37.2 PASS and PostgreSQL 16.16 FAIL: every measured browse read was incorrect (240 in each editor scenario), while other read shapes, write reconciliation, integrity and fixture hashes agreed. The original browse bounds used a Unicode noncharacter as an exclusive upper bound under engine-dependent collations. That is not portable and is the leading explanation, not a confirmed PostgreSQL defect. Revision 2 uses explicit bytewise field-name collation (SQLite BINARY, PostgreSQL C) and ASCII prefix bounds [field_, field followed by backtick). This is specific to the synthetic ASCII fixture, not a proposed production Unicode search policy. Both engines must rerun revision 2 for fair comparison. JSON reports version 2 and browse collation. Optional PostgreSQL regression: run with QB_BENCH_TEST_POSTGRESQL=1 and the dedicated empty qb_bench_* environment only; otherwise skipped. No corrected PostgreSQL result yet.


## Corrected operator results

Revision 2 passed on both SQLite and PostgreSQL; see [V3 storage decision](V3_STORAGE_DECISION.md) for recorded measurements and proposed SQLite selection. No new database access or production migration authorized.
