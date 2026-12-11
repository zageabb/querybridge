# QueryBridge V3.0 — Development programme

Status: PLANNED — architecture direction agreed 2026-12-11; implementation and release acceptance outstanding.
Baseline: main 323b529e63c33e788e8184de4901c93efe79112b.
This document is a plan, not a release or a database migration. Follow AGENTS.md, DID.md, Application-Standard 1.0 and DEVELOPMENT.md.

## Product architecture

Three primary navigation levels:
1. **Source systems**: system/instance, namespace, original tables/views/fields, keys and documented source relationships. Application identity is not merely a label.
2. **Databricks**: independent shared physical/derived objects identified by system instance, catalog, schema and object. Select, rename, transform and combine upstream fields; multiple catalogs/schemas and Databricks-to-Databricks mappings. Source relationships are inherited candidates; optional warehouse-specific relationships may be documented, not required. Do not claim that Databricks itself enforces or stores these joins.
3. **Applications**: multiple consumers reference one shared Databricks object. Each has (A) data consumption: selected inputs, query definitions, application-specific joins, filters and business rules; (B) native database: independently owned tables, fields, keys and joins, including internal-only fields and external reference mappings; (C) interface: module/screen/control identity, technical binding, user-facing label, calculated/display fields, optional API property. Interfaces may consume query outputs or native data directly; no requirement to persist every field.

TAIJU native tables belong in 3B, not in the original source dictionary. A downstream application can reference TAIJU's native objects without cloning them. Systems can be producers and consumers. Distinguish physical object identity from usage context; never create a duplicate Databricks object merely because a second application consumes it.

## Metadata contract

Design stable system/instance, namespace, object and field identities, scoped to a model or workspace. Separate technical name, business description, display label, data type, nullability, keys and transformation expression. Model consumption as explicit references and query contexts rather than copied tables. Distinguish relationship (join semantics) from lineage (derivation). Relationships have stable identity, owner/scope, provenance, review state, cardinality, join condition groups and composite predicate order. Preserve source relations; inherit only when every necessary endpoint is mapped, transformations preserve semantics, and scope permits it. Candidates are not automatically verified. Local additions, exclusions and overrides are scoped; do not mutate upstream or unrelated consumer models. Prevent ambiguous/conflicting effective joins, duplicate predicates, orphan endpoints and invalid cross-context references. Lineage supports fan-in/out, warehouse-to-warehouse, native and direct interface bindings, and application-to-application dependencies; validate cycles and unresolved references, never guess a mapping from field names.

## Storage decision gate: SQLite or PostgreSQL

The user confirmed PostgreSQL is available if needed. Retain current SQLite as the baseline and preserve existing data; evaluate PostgreSQL before committing to the V3 persistence design. Compare typical metadata volume, concurrent editing/AI reads, locking, transaction isolation, access control, backup/restore, operational complexity and performance on synthetic representative large schemas. SQLite may suffice for single-user local operation; PostgreSQL is a strong candidate for shared multi-user use and richer concurrent writes. Document the decision in an ADR with measurable acceptance and rollback. Prefer a clean repository/service boundary and portable logical schema where practical, not a premature promise of two fully supported backends. If PostgreSQL is selected, use reviewed migrations, explicit configuration, least-privilege dedicated database/role, TLS where needed, parameterized SQL, secrets outside Git, transactional import, backup/restore drills and CI against a disposable PostgreSQL database. Do not assume server connection details or access, and do not touch any existing TAIJU or production database. Preserve stable identities and offer a rehearsed SQLite-to-PostgreSQL migration with count/content/FK reconciliation. Maintain local SQLite read-only AI analysis isolation regardless of primary store unless separately reviewed. No production cutover until explicit approval.

## Delivery increments

| Work ID | Target tag | Scope / dependency | Acceptance gate |
|---|---|---|---|
| V3-001 | v3.0.0-alpha.1 | Architecture ADR, storage evaluation, baseline inventory and synthetic fixtures | Document SQLite/PostgreSQL choice, no destructive changes, baseline CI and rollback plan |
| V3-002 | v3.0.0-alpha.1 | Canonical identity, repository boundary, migration/backup scaffold; after 001 | Stable IDs; duplicate source names distinct; idempotent migration dry-run and recoverable backup |
| V3-003 | v3.0.0-alpha.2 | Source dictionary and shared Databricks namespaces, tables and fields; after 002 | Multiple source instances, catalogs/schemas, no duplicated shared warehouse object |
| V3-004 | v3.0.0-alpha.2 | Mapping/lineage foundation; after 003 | Renames, expressions, many-to-many field provenance, warehouse-to-warehouse, cycle/orphan rejection |
| V3-005 | v3.0.0-alpha.3 | Scoped relationship model, grouped/composite predicates, provenance and review; after 003–004 | Complete composite joins, optional warehouse joins, inherited candidates and scoped overrides/exclusions |
| V3-006 | v3.0.0-alpha.4 | Application consumption and saved SQL context; after 005 | Two independent consumers of same warehouse object; consumer-specific joins/filters without upstream mutation |
| V3-007 | v3.0.0-alpha.4 | Application-native database objects, relationships and external references; after 006 | Native-only tables/fields and cross-system references; no duplication into source dictionary |
| V3-008 | v3.0.0-alpha.5 | Interface modules/screens/controls, labels, direct/native/derived bindings and downstream application lineage; after 007 | Different screen labels for same field, multiple control mappings, traceable calculated fields and downstream consumers |
| V3-009 | v3.0.0-beta.1 | Lossless portable snapshot format (separate format version), legacy import and full migration reconciliation; after 008 | Atomic validated roundtrip of all layers, identities, joins, lineage, knowledge; malformed/ambiguous legacy records reported; old snapshots retained |
| V3-010 | v3.0.0-beta.1 | Comparison/merge preview and conflict resolution; after 009 | Preserve source assignments and both valid join sets; no implicit overwrite, dry-run and rollback |
| V3-011 | v3.0.0-beta.2 | Explorer and maps, admin editing, scope filters and export parity; after 009 | Application-Standard screen specs, Graphviz/interactive HTML/PNG/SVG/Mermaid parity, accessibility and direct/UDA tests |
| V3-012 | v3.0.0-beta.2 | Scope-aware SQL builder and SQL import; after 005–009 | Generate correct grouped predicates, warn on missing joins, no silent CROSS JOIN or guessed SQL, no source writes |
| V3-013 | v3.0.0-beta.3 | AI context/retrieval, grounded explanations and golden query evaluation; after 009 and 012 | Trace field lineage, application context, join provenance and abstain on missing facts; no production data/credentials in tests |
| V3-014 | v3.0.0-rc.1 | Independent ForgeBridge acceptance, security, performance and UDA rehearsal; after 010–013 | Test migration on copy, reconcile counts/identities/content, verify rollback and restore, direct and prefixed URLs, user acceptance separately |
| V3-015 | v3.0.0 | Production release and versioned manual; after 014 | Explicit approval, green CI, independent acceptance, release notes, immutable tag and rollback procedure |

Migration safety is a cross-cutting requirement from V3-001 onward: no destructive schema replacement, snapshot or legacy mapping changes until backup and rehearsal; audit all writes, compare canonicalized records and preserve unresolved information instead of discarding it. Old v1 exports remain readable; new format must be explicitly versioned. Keep existing Graphviz and draggable HTML, knowledge, SAP imports, query import, local AI and current app usable during staged development. Existing UDA manifest PRs are separate review work and not production authorization.

## Representative acceptance scenario (synthetic)

Two source systems use identical table names without collision. SAP-like header/item relation uses two predicates. A shared warehouse has two schemas and renamed fields, a transformed identifier and an optional additional documented join. Two consumers use the same warehouse objects; one overrides a join and the other retains its candidate unchanged. One consumer has native project/order tables, a manual-only field and a UI field with a different display label. A downstream report references its native field. Verify forward/backward trace, independent relationships, SQL, export/import, comparison, rollback, and absence of cross-consumer leakage. Use synthetic data only in the public repository; actual corporate metadata acceptance stays on an authorized local host.

## Release and workflow rules

Use focused branches feature/v3-XXX-..., evidence ledger entries and green CI before merge. Tags above are intended milestones, not created yet. Create immutable tags only on accepted milestone commits; verify existing tag namespace before publishing. Separate product version from snapshot schema format and database migration version. Retain legacy main behaviour until reviewed migration/cutover; no live DB, service or UDA changes in the planning PR. All UI changes follow QB screen specs and update user manual. Independent test counts, failures and exact SHA should be recorded in DEVELOPMENT.md; no COMPLETE based on prose alone.


## V3 dedicated metadata-maintenance screens

The screens are part of the implementation increments, not deferred to the final visual redesign. Add shared design shell and field picker as V3-003/004 progress. Keep QB-02 Explorer and QB-03 Map for inspection; QB-09 Administration for policy/audit. Use the following screen specifications; routes and frame IDs are proposed/pending.

| Screen | Purpose | Route (proposed) | Work package | Design |
|---|---|---|---|---|
| QB-13 | Source Manager | `/design/sources` | V3-003 | PLANNED — Figma pending |
| QB-14 | Databricks Designer | `/design/databricks` | V3-003 / V3-004 | PLANNED — Figma pending |
| QB-15 | Field Mapping Studio | `/design/mappings` | V3-004 / V3-008 | PLANNED — Figma pending |
| QB-16 | Application Designer | `/design/applications` | V3-006 | PLANNED — Figma pending |
| QB-17 | Application Database | `/design/application-database` | V3-007 | PLANNED — Figma pending |
| QB-18 | Relationship Designer | `/design/relationships` | V3-005 / V3-006 | PLANNED — Figma pending |
| QB-19 | Interface Designer | `/design/interfaces` | V3-008 | PLANNED — Figma pending |

Every screen uses context-first selection (source/warehouse/app, namespace, object), search, explicit field checkboxes, inline technical aliases and a simple preview/validate/save flow. Advanced drawers expose transformations, multi-input mappings, predicate groups, cardinality, filters, provenance and verification. Preserve upstream names and stable IDs; distinguish technical rename vs consumption alias vs UI label. Bulk import/mapping may suggest exact-name matches but never commits them silently; detect conflicts and show affected downstream consumers. Large dictionaries use server-side search/pagination and virtualized or bounded rows, with explicit selected-visible vs all matching semantics. Read-only users cannot edit; authorized changes transactional, audited, revision checked, and preview destructive impacts. No data source DDL or business-data writes. Keep manual forms and keyboard alternatives to graphical operations.

## ForgeBridge independent CI route

Hosted Actions billing is reported blocked; use ForgeBridge as the primary independent exact-head validation route for V3 when hosted CI cannot run. Keep GitHub Actions workflows for future compatibility, but do not wait indefinitely for unavailable hosted jobs. V3-001 includes repository registration, reviewed isolated test plan, discovery/reporter enablement by operator, and parity evidence. Existing workflow coverage: Python 3.12 dependency install, app compile, Node syntax checks for admin.js/sap-links.js/schema-diagram.js/schema-map.js/layer-explorer.js, Node schema diagram test, Graphviz runtime, full pytest suite and Flask/database smoke assertions; UDA subpath tests also run under Python 3.11. Extract reusable smoke entrypoint in a focused PR if needed; approved runner commands must not be controlled by unreviewed PR code. Use disposable checkout and test DB, approved image with Python/Node/Graphviz/dependencies, no production credentials or DB access. If PostgreSQL selected, add disposable test DB, migration/restore and isolation tests. Capture exact SHA, plan digest, counts, failures and signed receipt; verify current PR head and actual `forgebridge/local-tests` status before merge. A missing, stale, failed, incomplete or infrastructure-error result is not green; respect branch protection and do not synthesize hosted status. Local runner access/configuration must be verified separately; documentation does not register or queue the repository.
