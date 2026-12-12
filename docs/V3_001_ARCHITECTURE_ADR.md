# ADR V3-001 — Canonical metadata and persistence decision

Status: COMPLETE for architecture and synthetic storage gates; SQLite selected. Actual legacy backup/restore and migration approval remain outstanding. No runtime schema change.
Product milestone: v3.0.0-alpha.1. References: V3_DEVELOPMENT_ROADMAP.md, DID.md, AGENTS.md.
Baseline main: 8bdcfcfe24d4be9de2b98c247d6dfd8a9137d8e7.

## Context and baseline findings

- app.py defines 13 qb_* tables and enables SQLite foreign keys. application_layers.py defines three more tables. Existing source object uniqueness omits application_name and permits NULL namespace components; snapshot_key collapses NULL and empty. Multiple sources can therefore collide on export/restore even where separate rows exist.
- qb_relationships stores single endpoint pairs, not a composite condition group or ownership scope. layer_graph.py projects source joins to mapped Databricks and application fields; projections are candidates, not evidence of actual SQL usage. Current lineage API restricts source→Databricks→application and cannot express intra-warehouse or downstream application lineage.
- Format 1 serialize_working_schema exports source tables/fields, relationships and knowledge, not layered objects/fields/lineage. restore_working_schema deletes source fields, which cascade-delete source lineage under foreign keys; unresolved joins are skipped. Do not use a v1 export as the sole migration backup.
- Existing physical SQLite store is instance/querybridge.db. Local AI SQL builds a separate read-only in-memory SQLite projection; preserve that security boundary even if primary metadata moves to PostgreSQL. No database connection or production row content inspected in this ADR.
- Retain Flask/Jinja/JS, Graphviz/interactive exports and current routes; V3 is additive until rehearsal and explicit cutover.

## Logical model (proposed, not DDL)

| Entity | Identity and ownership | Purpose |
|---|---|---|
| model | UUID, unique key within installation | Metadata workspace/snapshot boundary; revision for optimistic writes |
| system | model + stable UUID/key | Logical source, warehouse or application; may produce and consume |
| system_instance | system + instance key | Environment/region; non-secret connection reference only |
| namespace | instance + layer + catalog/schema/module path, normalized non-null components | Source, warehouse, application consumption/native/interface scope |
| object | namespace + stable UUID + technical key + kind | Table, view, query context/output, screen; distinct identities for shared warehouse objects vs application-native objects |
| field | object + stable UUID + technical key | Native technical name, type, nullability, description, ordinal, optional expression; interface control identity distinct from display label |
| object_key / key_member | object + key UUID; ordered member field IDs | Primary/unique/logical candidate keys, explicit evidence |
| consumption_input | query context + alias + upstream object ID | Shared warehouse object references, self-joins via independent input aliases |
| consumption_output | query context + output field ID | Selected field/alias and upstream mapping; no copied warehouse object |
| lineage / lineage_input | target field + mapping UUID; ordered input field IDs | Fan-in/out, typed direct/derived/manual mappings and expression/provenance; target may be native or interface |
| relationship | model + owner scope + UUID | Source, warehouse optional, consumption or native join; cardinality, status and evidence |
| predicate_group / predicate | relationship + parent group + order | AND/OR groups; field endpoints, operators, literal values as typed parameters, no arbitrary SQL execution |
| relationship_policy | consumer scope + inherited relationship ID | explicit inherit/override/exclude; review state and optional replacement ID |
| interface_binding | screen/control field ID + binding UUID | Links control to native field or query output; display label and optional API property independent |
| evidence / knowledge / audit | model and stable referenced entity ID | provenance, review, audit and documentation; secrets and chat excluded from portable metadata |
| migration_ledger / legacy_identity | migration version + old entity kind/ID + stable target ID | idempotent translation, provenance and reconciliation |

IDs remain stable through renames, exports and imports; natural-key uniqueness uses explicit model/system-instance/namespace/object scoping and a reviewed case policy (preserve original spelling, do not lowercase across different dialects without a documented rule). Legacy NULL namespace components map to explicit unknown/unassigned values; collisions are reported, not merged automatically. Native app data can feed downstream consumers without duplication. Enforce model-scoped foreign keys and ownership server-side, including relationship and lineage endpoints. Keep immutable evidence and revision checks, transactional previews and audit. FK deletion defaults to restrict where dependents exist; explicit removal previews with confirmation. Never infer join equality from lineage; inherit only complete semantically compatible predicates, with local override/exclusion isolation. Validate DAG cycles for lineage independently of valid cyclic relational graphs.

### Example (synthetic)
Source instance A and B each own ORDERS.ID; warehouse instance W has raw.orders.id and curated.orders.order_key. Applications X and Y both select W's curated object, each with its own output alias and join context. X has a native local_notes table with manually entered text and an interface control labelled Order reference; Y can consume X's native output only via an explicit reference. Renaming X's display label never renames source or warehouse. Each original join condition remains independently reviewable; no inferred joins are promoted on import.

### Service boundary
V3-002 introduces a repository interface for transactions, object identity lookup, query pagination and dependency/impact operations, with engine-specific SQL confined to persistence. Never rewrite the 5,000-line legacy app in one step. Feature routes can use an isolated V3 store during alpha; existing routes continue using the current store. Interface authoring screens QB-13–19 share a field selector, scoped editors, revision-aware preview/validate/save and advanced drawers. Before UI coding, review shared capability registry and screen specs; no new UI dependency in this ADR.

## Storage recommendation and decision gate

Initial hypothesis: PostgreSQL if shared concurrent editing requires it. Corrected local comparison now passes on both engines; see [storage evaluation and proposed decision](V3_STORAGE_DECISION.md). Recommend retaining SQLite for initial V3, subject to owner acceptance and backup/restore gates. PostgreSQL remains a candidate when operational requirements justify it. PostgreSQL supports row-level write concurrency, stronger role separation and richer indexing; SQLite remains reasonable for single-user local mode, has no server credentials and simple file-based backups. Do not promise permanent dual-backend support. Keep portable UUIDs, parameterized SQL, explicit transaction boundaries, and logical snapshot format independent of the engine.

| Evaluation | SQLite candidate | PostgreSQL candidate | Proposed acceptance |
|---|---|---|---|
| representative load | isolated local file, FK ON, WAL tested | isolated dedicated database, least-privilege role | 2,000 objects, 100,000 fields, 20,000 relationship predicates, 100,000 lineage edges, 10 consumers; same seeded fixture and indexes |
| browse/search | indexed name/context, page of 50 | same logical query | p95 <= 300 ms on local test host |
| lineage and relationship view | bounded recursive traversal | same traversal | p95 <= 1 s at depth <= 10 on representative graph, no wrong endpoints |
| mixed read/write | 1 and 4 concurrent editors plus 4 readers | same clients | no lost updates, no partial changes, p95 write <= 1 s; record busy/conflict/retry counts |
| snapshot/migration | full copy + canonical export | transactional import + backup | equal counts, canonical record hashes, FK checks; no silent loss |
| operational | SQLite online backup or stopped copy incl WAL, restore rehearsal | pg_dump/restore dedicated database, TLS/roles if required | independently restore, prove old application still works |
| infrastructure | stdlib SQLite in current ForgeBridge image | disposable PostgreSQL server and driver, isolated test network or external approved rehearsal | no prod credentials, no test access to existing app DBs |

Targets are proposed, not measured results or service guarantees. Record host, engine/version, fixture seed, index set, query plans, p50/p95, failure counts and recovery evidence. Run three warmed iterations after one warmup; compare same data and workloads, distinguish single-host from network latency. Choose SQLite if workload remains single-user and meets gates; choose PostgreSQL if the shared workload, role requirements and operations justify it and rehearsal succeeds. If PostgreSQL unavailable, mark comparison BLOCKED, do not silently claim benchmark parity. No actual migration or PostgreSQL server details authorized. Existing ForgeBridge runs offline; PostgreSQL integration requires separately approved disposable test infrastructure; never connect arbitrary PR tests to a live database.

## Migration strategy and rollback

1. Run the count-only baseline inventory on a consistent SQLite copy or with explicit local approval on the current DB. Record counts without sharing corporate names, contents, credentials or snapshots. Retain all 16 legacy tables, including settings/history/audit separately from portable metadata; report unknown qb_* tables as count, not names.
2. Before any change, create SQLite online backup (or stop writers and copy coherently including WAL); verify integrity and restore into an isolated path. Record counts/hash and protect file permissions. Never rely on v1 schema JSON alone.
3. Implement V3-002 migration dry run with deterministic legacy ID map, explicit unassigned identities, ambiguity report, lineage and join reconciliation. Do not guess source roles, group composite joins without evidence, or copy heuristic links as verified.
4. Import into disposable V3 store; preserve source and layered metadata, knowledge and legacy references. Preserve unresolved records separately, with reason and review queue. Full count/content and referential checks, idempotent rerun, rollback and read-only shadow comparison.
5. Cutover requires owner acceptance and explicit approval. Keep old runtime/config and backup unchanged; on failure restore original service/database, not a reverse transformation. Post-cutover writes require separately designed reconciliation before rollback.

## Evidence and outstanding gates

PR #26 merged 8bdcfcfe24d4be9de2b98c247d6dfd8a9137d8e7 from accepted head 91597488a50f755b4f63c6938ee6d35835c6f885. ForgeBridge status success 2026-12-11 18:29:24 UTC, hosted Python/UDA checks also passed; per-test counts not available from status. New CI image dependencies confirmed by successful status; full hosted smoke parity and Python 3.11 parity not independently verified. This increment adds read-only baseline inventory and synthetic regression tests; no runtime changes. V3-001 remains IN PROGRESS until baseline test results, comparison and decision are recorded. See V3_BASELINE_RUNBOOK.md. No tag or production change.


## Synthetic benchmark implementation

[Storage benchmark runbook](V3_STORAGE_BENCHMARK.md) defines the executable common workload, fixture, safety boundaries and limitations. This measures indexed browse, bounded lineage and relationship queries, revision-based writes under one/four editors plus four readers. It does not yet measure production query plans, actual migration/restore or simultaneous same-row edit contention. No performance results or engine choice are claimed until independent local runs. The PostgreSQL driver is optional and benchmark-only; no change to existing runtime requirements.


## Corrected comparison evidence

See [V3 storage decision](V3_STORAGE_DECISION.md) for operator-reported revision 2 results, recommendation, limits, and synthetic online backup/restore rehearsal. Both engines passed; actual legacy copy/restore, owner decision and new CI still pending. This supersedes the initial hypothesis, not the migration or safety requirements.


## Accepted storage direction

See V3_STORAGE_DECISION.md for both benchmark passes and full-size SQLite recovery acceptance. Retain SQLite for initial V3; V3_002_FOUNDATION.md defines the isolated first persistence increment. No live database migration or release approval.
