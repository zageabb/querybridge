# Development Status

Last reviewed: 2026-10-02
Current development state: ACTIVE

## Purpose

This file is the common development ledger for both the user and AI agents. Existing project-specific planning documents remain valid; this file standardises status and completion evidence.

## Current objective

Continue the schema, SQL-builder, graphical join and AI-assisted query workflow with verifiable delivery evidence.

## Existing planning and evidence sources

- `README.md`
- `knowledge/`
- `GitHub pull requests`
- `GitHub Actions`

## Status values

- 🔵 IN PROGRESS
- 🔨 COMPLETE
- 🚫 BLOCKED
- ⏳ AWAITING ACCEPTANCE
- ✅ COMPLETE
- 💤 DEFERRED

## Evidence standard

Do not mark an item COMPLETE because a person or AI says it is complete. Verify all applicable evidence:

1. implementation exists;
2. expected files changed;
3. a non-empty diff or equivalent implementation evidence exists;
4. tests exist or a reason for no test is recorded;
5. relevant tests pass;
6. CI passes where available;
7. commit/PR evidence is recorded;
8. the change is merged into the intended branch where required;
9. external/user acceptance is recorded separately.

If evidence is missing, use IN PROGRESS, BLOCKED or AWAITING ACCEPTANCE.

For coding work, an empty result, no write/edit action, unchanged branch HEAD, empty diff and missing requested validation are evidence that the task is not complete.

## Development ledger

### OPS-UDA-001 — UDA application subpath
Status: 🔨 IN PROGRESS
Scope: registered QueryBridge application only.
Changes: Flask single-hop trusted forwarded prefix; Jinja page base and static routing; same-origin API fetch adapter.
Security: backend ingress must be proxy-restricted. No UDA public proxy enablement.
Evidence: `tests/test_uda_subpath.py` and `.github/workflows/uda-tests.yml`; awaiting CI.
- [ ] Full CI passes and merged into main for UDA deployment
- [ ] User verifies GUI, AI chat, schema capture and SQL generation through UDA


### DEV-000 — Establish evidence-based development ledger

Status: ✅ COMPLETE

Requirement:
Give the user and AI agents one persistent place to see plans, progress and proof of completion.

Evidence:
- Files: `DEVELOPMENT.md`, `AGENTS.md`
- Git history records the commits creating this standard.
- Tests: not required for this documentation/process-only change.
- User acceptance: requested 2026-10-02.

Completion criteria:
- [x] Common statuses defined.
- [x] Evidence rules defined.
- [x] False-completion rule defined.
- [x] AI maintenance rule added.

## New item template

### DEV-XXX — Short title

Status: 🔵 PLANNED
Priority: Medium

Requirement:

Implementation:

Evidence:
- Commit:
- PR:
- Files:
- Tests:
- CI:
- Merged to intended branch:
- User/business acceptance:

Completion criteria:
- [ ] Implementation exists.
- [ ] Relevant files changed.
- [ ] Tests added/updated, or reason recorded.
- [ ] Relevant tests pass.
- [ ] CI passes where applicable.
- [ ] Commit/PR evidence recorded.
- [ ] Merged where required.
- [ ] External/user acceptance separated from development completion.

Notes:

## Parallel development coordination

Use the coordination fields on every active DEV item when parallel work is possible.

- **Owner/Agent** — the person or AI agent currently responsible for the item.
- **Branch** — the working branch or worktree used for the item.
- **Depends on** — DEV items, decisions or external prerequisites that must complete first.
- **Can run in parallel with** — DEV items that are safe to develop concurrently without conflicting ownership or sequencing.
- **Integration status** — for example: not started, isolated, ready for integration, integrated, or integration blocked.

Before starting parallel work, agents should check these fields and avoid claiming the same item, branch or overlapping integration responsibility. If two items touch the same subsystem or files, record the conflict explicitly and sequence or coordinate integration rather than assuming they are independent.

Parallel execution does not weaken the completion standard: each DEV item still requires its own implementation, tests/validation, CI evidence where applicable, and integration/merge evidence before it can be marked COMPLETE.

## Maintenance rule

Update this file during the same development pass that changes implementation. When prose and repository evidence disagree, repository evidence wins.


### DEV-001 — Searchable schema explorer with field joins

Status: ⏳ AWAITING ACCEPTANCE
Priority: High
Owner/Agent: ChatGPT
Branch: feature/searchable-schema-catalogue
Depends on: existing captured SQLite schema and relationship provenance
Can run in parallel with: non-overlapping development outside app.py, templates, styling and tests
Integration status: merged to main via PR #2 (squash commit 52e45a3930293a8ee3bf3893fb0a34b5ba6bfe02); user validation pending

Requirement:
A user-facing table of application, catalog, schema, table and field metadata, searchable
across identifiers and descriptions; selecting a field shows all recorded joins.

Implementation:
- New /catalogue page with server-side filtered, paginated metadata search
  and responsive field inspector.
- Bidirectional relationship lookup with SQL equality condition, target,
  confidence, source and notes; unlinked fields are explicitly identified.
- Optional explicit application name per table, without conflating it with
  Databricks catalog/schema. Label is editable and survives schema snapshot round trip.
- SQLite migration for legacy tables and backwards-compatible snapshot loading.
- Navigation entry on every existing application page.

Evidence:
- Files: app.py; templates/catalogue.html; templates/* navigation;
  static/style.css; tests/test_catalogue.py; README.md.
- Tests: tests/test_catalogue.py covers search, app filter, injection-like text,
  relationship direction/provenance, snapshot compatibility, legacy DB migration,
  write validation and reverse-proxy path.
- CI: QueryBridge Python Check (includes pytest) and UDA Compatibility passed on PR #2.
- Commit/PR: feature/searchable-schema-catalogue, https://github.com/zageabb/querybridge/pull/2.
- Merged to intended branch: main, squash commit 52e45a3930293a8ee3bf3893fb0a34b5ba6bfe02.
- User/business acceptance: pending user test in UDA.

Completion criteria:
- [x] Implementation exists on feature branch.
- [x] Relevant files changed.
- [x] Tests written.
- [x] Automated tests pass.
- [x] CI passes.
- [x] PR reviewed and merged.
- [ ] User verifies schema search and joins in deployed UI.

Notes:
This feature uses local metadata only, and does not infer new relationships.
The optional application label is intentionally separate from Databricks catalog and schema.


### DEV-002 — Authenticated local metadata administration

Status: ⏳ AWAITING ACCEPTANCE
Priority: High
Owner/Agent: ChatGPT
Branch: feature/metadata-admin-console
Depends on: DEV-001 Schema Explorer and current SQLite schema
Can run in parallel with: changes outside schema metadata/navigation
Integration status: merged into main via PR #3; user deployment/acceptance pending

Requirement:
Provide an administrative data overview and controlled create, update, delete capabilities
for locally stored application/table/field/relationship metadata.

Implementation:
- Admin dashboard with table search, field editor, relationship controls and recent-change log.
- Fail-closed password + signing-secret configuration, session login, four-hour session
  expiry, CSRF protection for admin writes, and logout.
- Validation against missing/duplicate names and invalid types/nullability/ordering.
- Deletion prompts with cascade counts and explicit acknowledgement.
- Persistent qb_admin_audit records for changes.
- Reverse-proxy-safe script/API links.
- Existing Databricks source data remains untouched.

Evidence:
- Files: admin_console.py, app.py, templates/admin.html, static/admin.js,
  static/style.css, tests/test_admin.py, navigation templates, README.md.
- Tests: tests/test_admin.py for login, disabled mode, CSRF, UDA subpath,
  CRUD, join direction, deletion impacts, audit and input validation.
- CI: QueryBridge Python Check (pytest + JS syntax) and UDA Compatibility passed on PR #3.
- PR: https://github.com/zageabb/querybridge/pull/3
- Merged to main: yes (squash commit cef1f09a57ced42bbf7b7f871d412abbee958135).
- User acceptance: pending.

Completion criteria:
- [x] Backend and frontend implemented on feature branch.
- [x] Tests written.
- [x] Automated tests pass.
- [x] CI checks pass.
- [x] PR merged into main.
- [ ] Admin verifies UI and database data on deployed installation.

Notes:
Admin protects the *new* endpoints, not QueryBridge's other legacy metadata
mutation workflows. Before major deletions, save a named schema snapshot.


### DEV-003 — Remove separate Admin password

Status: ⏳ AWAITING ACCEPTANCE
Priority: High
Owner/Agent: ChatGPT
Branch: feature/admin-no-password
Depends on: DEV-002 metadata administration
Can run in parallel with: non-admin changes
Integration status: merged to main via PR #4, user deployment/acceptance pending

Requirement:
Open the Admin screen immediately in this single-user QueryBridge installation
without a separate password or administrator sign-in step.

Implementation:
- Remove admin login, logout, account-configuration gate and sign-in UI.
- Preserve server-side input validation, audit logging and confirmations for deletes.
- Preserve session-based anti-CSRF token on admin mutations; issue it automatically on
  Admin page load without any login, and return 403 on missing/invalid tokens.
- Generate a secure random Flask session signing key by default; optionally use the
  configured shared QUERYBRIDGE_SESSION_SECRET for stable multi-worker sessions.
- Keep UDA subpath compatibility and update user documentation.

Security boundary:
Anyone who can access the QueryBridge app can use Admin. Network/reverse-proxy
access control must restrict the entire application. This does not add Databricks writes.

Evidence:
- Files: admin_console.py, templates/admin.html, app.py, tests/test_admin.py,
  README.md, DEVELOPMENT.md.
- Tests: password-free page/API access, CSRF rejection, UDA route, CRUD and audit.
- CI: QueryBridge Python Check and UDA Compatibility both passed on PR #4.
- PR: https://github.com/zageabb/querybridge/pull/4
- Merged: yes, squash commit 070a8c5609ff8ab867f42da4052694a9ed20332a.
- User acceptance: pending.

Completion criteria:
- [x] Implementation and revised tests exist.
- [x] Automated tests pass.
- [x] CI checks pass.
- [x] PR merged into main.
- [ ] Deployed UI confirmed by user.


### DEV-004 — Fix Admin security-token error in UDA deployment

Status: ⏳ AWAITING ACCEPTANCE
Priority: High
Owner/Agent: ChatGPT
Branch: fix/admin-csrf-worker-safe
Depends on: DEV-003 password-free Admin
Integration status: merged into main via PR #5; deployed user confirmation pending

Observed:
User reported "Invalid administration security token. Reload Admin and retry."
after removal of Admin password. The prior implementation stored the anti-CSRF
token in a signed Flask session while app.py now generates random signing
secrets per process by default. Different workers may reject each other's
session cookie; a missing/undelivered cookie can yield the same symptom.

Implementation:
- Use a dedicated double-submit CSRF cookie and matching request header in
  Admin, independent of Flask's session-signing key.
- Scope the cookie to the app's UDA forwarded mount path; mark HttpOnly and
  SameSite=Lax, Secure for HTTPS.
- Check same-origin browser request headers when present; continue rejecting
  missing/mismatched tokens.
- Keep password-free Admin, existing validation, audit and delete prompts.
- Add regression for different worker secrets and reverse-proxy cookie path.

Evidence:
- Files: admin_console.py, tests/test_admin.py, README.md.
- Tests: passed, including secret-rotation, forwarded prefix/cookie path, missing cookie and cross-origin guards.
- CI: QueryBridge Python Check and UDA Compatibility both passed on PR #5.
- PR: https://github.com/zageabb/querybridge/pull/5
- Merged to main: yes, squash commit e50461e7e6abe12c1c6b726ae62a7242e0a828d2.
- User acceptance: pending after UDA deployment.

Completion criteria:
- [x] Code and regression tests added.
- [x] Tests pass.
- [x] Both CI workflows green.
- [x] PR merged to main.
- [ ] User verifies editing in deployed Admin.


### DEV-005 — Visual Schema Map with Graphviz field links and Mermaid export

Status: ⏳ AWAITING ACCEPTANCE
Priority: High
Owner/Agent: ChatGPT
Branch: feature/schema-relationship-map
Depends on: DEV-001 Schema Explorer and captured metadata/joins
Integration status: merged to main through PR #6; UDA user acceptance pending

Requirement:
Provide an overview of stored table relationships, a detailed field-level
relationship diagram, the option to include unjoined tables, and application
filtering. Compare and reuse ideas from Mermaid Final and the entity diagram
capability of System Knowledge Designer.

Architecture:
- Graphviz HTML table rows/field ports from System Knowledge Designer's
  established renderer are adapted for precise local schema visualisation.
- Mermaid Final compatibility remains through .mmd export.
- New read-only Schema Map Flask blueprint and JSON/SVG/DOT endpoints.
- New canvas, table search/inspector, application, unassigned, unjoined,
  cross-application and one-hop focus filters, field highlighting and zoom.
- Distinct style for isolated and cross-application tables.
- Client-side labels escaped for Mermaid export; server-side data escaped for
  Graphviz. No AI-generated or hypothetical joins.

Evidence:
- Files: schema_map.py, schema_graphviz.py, templates/schema_map.html,
  static/schema-map.js, static/schema-diagram.js, static/style.css,
  app.py, navigation templates, tests/test_schema_map.py,
  tests/test_schema_diagram.cjs, README.md, Python CI workflow.
- Tests: new Graphviz API/UI/field ports/UDA tests and Node Mermaid generator tests.
- CI: QueryBridge Python Check (Graphviz, Node, pytest) and UDA Compatibility passed for e28c32635999001c7b5b8fdcf8fbd73b78ea613f.
- PR: https://github.com/zageabb/querybridge/pull/6
- Merged: yes; squash commit 6426330d23eb4eb7f5de3869d72a9decd87f4634.
- User acceptance: pending on deployed Ubuntu app.

Completion criteria:
- [x] Implementation and tests written.
- [x] Automated tests green.
- [x] CI workflows green.
- [x] PR merged into main.
- [ ] User confirms diagram works with live metadata in UDA.


### DEV-006 — Restore application awareness and no-change proposal handling

Status: ⏳ AWAITING ACCEPTANCE
Priority: High
Owner/Agent: ChatGPT
Branch: fix/ai-proposals-application-awareness
Depends on: DEV-001 application label, AI Skills and local schema SQL analysis
Integration status: merged to main via PR #7, user UDA verification pending

Observed:
AI Skills proposal #8 ("No schema changes required") displayed "This proposal
no longer validates against the current schema" in the screenshot despite
having no operations. AI schema context and isolated SQL analysis omitted the
newly introduced application_name, so AI could not reliably scope review by
source application.

Implementation:
- Carry application_name through LLM schema context and read-only
  schema_tables/schema_fields metadata, plus left/right application labels
  for schema_relationships.
- Explain the distinction between application and catalog/schema in AI SQL
  reference and planner instructions.
- Classify proposed records into ready, no_changes, invalid; keep real stale
  operations blocked, with per-operation validation reasons.
- Show an informative no-change state and Dismiss action instead of a
  misleading stale warning. Reject applying empty lists even by direct POST.
- Preserve existing schema identities, snapshot format and approved operations.

Evidence:
- Files: app.py, templates/ai_skills.html, static/style.css,
  tests/test_ai_application_proposals.py, README.md, DEVELOPMENT.md.
- Automated tests: metadata SQL application filters, no-op review, invalid
  proposal reasons, valid apply and LLM prompt application context.
- CI: QueryBridge Python Check and UDA Compatibility green for PR #7, head 848ad50cdf594a3245fcb7865a314e4dcd64c4e4.
- PR: https://github.com/zageabb/querybridge/pull/7
- Merged to main: yes, squash commit cacf6bf59a9d3cabbc8bc3e42690d46971702864.
- User acceptance: pending deployed UDA verification.

Completion criteria:
- [x] Implementation and regression tests added.
- [x] Automated tests pass.
- [x] CI green before merge.
- [x] PR merged into main.
- [ ] User verifies proposal #8 warning removed and app-specific review accurate.



### DEV-007 — Actual schema answers and SAP link imports

Status: AWAITING ACCEPTANCE
Priority: High
Owner/Agent: ChatGPT
Branch: fix/ai-schema-informational-answers
Depends on: DEV-006 application metadata, Admin and schema proposal validation
Integration status: merged to main via PR #8, deployed user acceptance pending

Observed:
AI Skills "List of tables" produced proposal #9 with a generic "no schema
changes required" statement, not an answer with the actual captured tables.
Its no-op proposal displayed a disabled Apply button. Subsequent user request
requires an SAP S/4HANA relationship import format that can add missing
tables/fields to the working subset without assigning a schema or saving a
schema snapshot.

Implemented:
- Separate read-only Ask about schema from Generate change proposal, with
  distinct history/status and no Apply for read-only answers.
- Local deterministic table inventory responses, optionally filtered by
  application, with field/join counts and no Ollama dependency.
- Other informational questions use a read-only LLM prompt.
- Backward-compatible request_kind/request_text migration on proposals.
- Dedicated SAP JSON manifest, sample purchasing/supplier relationship data,
  upload preview and explicit confirm in Admin.
- Atomic, idempotent import of missing local tables/fields/links. Newly added
  tables have NULL catalog/schema and SAP S/4HANA application; existing data
  and named snapshots remain unchanged.
- Admin CSRF and audit preserved.

Evidence:
- Files: app.py, schema_answers.py, sap_links_import.py, admin_console.py,
  templates/ai_skills.html, templates/admin.html, static/sap-links.js,
  static/style.css, samples/sap_s4hana_links_template.json,
  tests/test_schema_answers_and_sap_import.py, README.md, CI workflow.
- CI: QueryBridge Python Check and UDA Compatibility both green for PR #8 head 7a57e691ab39bccffad146ffa9456111b2f3e8f3.
- PR: https://github.com/zageabb/querybridge/pull/8
- Merge to main: yes, squash commit 30b31ced88d2d2258242b96ce2c104ed4f0f192d.
- UDA user acceptance: pending.

Completion criteria:
- [x] Code, sample and tests added.
- [x] Full tests and CI green.
- [x] PR merged into main.
- [ ] User verifies file import, table listing and missing metadata in deployed UDA.



### DEV-008 — SAP DDIC complete dictionary import with descriptions

Status: AWAITING ACCEPTANCE
Priority: High
Owner/Agent: ChatGPT
Branch: feature/sap-ddic-full-dictionary-import
Depends on: DEV-007 SAP link JSON import, metadata application labels
Integration status: merged via PR #9, actual SAP DDIC data and Ubuntu acceptance pending

User requirement:
Pull the full standard SAP S/4HANA table dictionary with field descriptions
and allow importing all metadata without assigning Databricks catalog/schema
or creating named schema snapshots.

Limitations:
There is no single externally available, release-independent "complete" SAP
table and field dictionary. The installed system's DDIC is the authoritative
source. Access/permission to the specific SAP environment is not connected,
so the importer accepts its exported records but cannot fetch them remotely.

Implementation:
- Supply a read-only HANA SQL template exporting activated DD02L/DD02T/DD03L
  plus English description text from DD04T/DD03T to CSV.
- Add scripts/import_sap_ddic.py for efficient CSV streaming import of all
  captured table/field rows (dry-run default; explicit --apply).
- Preserve existing table/field records; fill blank descriptions/types only.
- Add qb_tables.description with old-database migration; maintain snapshot
  roundtrip and backward compatibility.
- Expose descriptions to Admin, Schema Explorer search and AI schema context.
- Default names match sap_* convention; leave new local Catalog/Schema NULL.
- No synthetic relationships, snapshot saves, source database writes, or
  automatic Databricks operations.
- Add Admin discoverability and downloadable SQL template, README documentation.
- Test rollback, duplicate table ambiguity, idempotence, descriptions and
  snapshot compatibility.

Evidence:
- Files: scripts/export_sap_ddic_hana.sql, scripts/import_sap_ddic.py, app.py,
  admin_console.py, templates/admin.html, static/admin.js,
  tests/test_sap_ddic_bulk_import.py, README.md and DEVELOPMENT.md.
- Tests: all Python tests passed, including full DDIC CSV import and snapshot tests.
- CI: QueryBridge Python Check and UDA Compatibility both green on PR #9, head 735809e9d54b395e54c259f138e718957af48cf6.
- PR: https://github.com/zageabb/querybridge/pull/9
- Merged to main: yes, squash commit 89cda2fea065b83638e0385e9b6482524ff98561.
- User acceptance: pending actual SAP CSV and Ubuntu bulk run.

Completion criteria:
- [x] Read-only export template, importer, metadata model and tests added.
- [x] Relevant tests passing.
- [x] CI green.
- [x] PR merged.
- [ ] Real SAP dictionary export/Ubuntu deployment verified.


### DEV-016 — P0 combined Databricks + Application UI schema and offline HTML

Status: REBASED ON PR15 — CI AND USER ACCEPTANCE PENDING
Priority: P0
Owner/Agent: ChatGPT
Branch: fix/p0-export-rebase-pr15
Depends on: DEV-005, merged source→EDP→application layer features PRs #11–14
Integration status: PR #17 superseded by reconciled branch; **not merged**; old export PR #10 overlaps and must not be merged independently

Requirement:
Show Databricks/EDP selected technical fields side by side with consuming
application fields, joined by explicitly recorded directional field mappings.
Supply that combined view in both Schema Map and a single offline interactive
HTML export with filter, pan/zoom, expand/collapse and field highlighting.

Implementation:
- New `combined` layer graph projection reuses explicit layer lineage metadata;
  includes recorded Databricks→application field mappings, excludes source dictionaries
  from this focused two-layer view and maintains source lineage in End-to-end.
- Schema Map layer selector, API and Graphviz/Mermaid mapping directions.
- Offline HTML snapshot contains Source, Databricks, Application, Combined and
  End-to-end graphs; interactive layer/application/focus/unjoined/cross-app
  filters, search, zoom/pan and exact field-endpoint mapping links.
- Read-only export with escaped JSON; does not access source business records.
- Tests for different-named UI fields, multi-source and fan-out lineage,
  Graphviz field ports and portable HTML bundle.

Evidence:
- PR: https://github.com/zageabb/querybridge/pull/17
- Issue: https://github.com/zageabb/querybridge/issues/16
- Tests added: tests/test_combined_schema_export.py
- CI: **No checks or workflow runs reported at review time**. No green-CI claim.
- User/business acceptance: pending deployment.

Completion criteria:
- [x] Implementation committed to feature branch.
- [x] Regression tests written.
- [ ] Python and Node tests verified passing.
- [ ] UDA compatibility CI verified green.
- [ ] PR merged to main.
- [ ] User confirms combined map and offline export against real TAIJU mappings.

Notes:
The application metadata layer holds consumed application fields; actual UI
screen/control display labels require explicitly captured UI metadata and
must not be inferred from technical field names.


### DEV-017 — Graphviz-quality field connector routing in exported HTML

Status: IMPLEMENTED IN FEATURE BRANCH; CI / USER ACCEPTANCE PENDING
Priority: High
Branch: feature/html-export-graphviz-routing
Depends on: DEV-016 (combined UI/export), Graphviz on export server
Requirement: Replace simplistic fixed-grid diagram lines with Graphviz-ranked table layout and live HTML5/SVG orthogonal connectors that attach to exact field rows.
Implementation: server-side Graphviz dot -Tplain node rank/order; self-contained HTML SVG connector routing with rounded orthogonal corners, obstacle-aware gutter candidates, directional lineage arrows, draggable table cards and link redraw on drag, expand/collapse and filter updates. No external runtime dependencies.
Evidence: tests/test_combined_schema_export.py extended with Graphviz metadata and HTML interaction checks; CI and merge pending.
Completion criteria:
- [x] Source implementation and regression tests committed
- [ ] Full automated tests green
- [ ] UDA CI green
- [ ] Merged to main
- [ ] Manual test of representative complex TAIJU mapped schema


### DEV-018 — Notes-style themes and a draggable live Schema Map

Status: IMPLEMENTED ON FEATURE BRANCH — CI AND USER ACCEPTANCE PENDING
Priority: High
Branch: feature/schema-map-live-interactive-themes
Depends on: DEV-017 merged Graphviz-quality offline HTML renderer
Requirement: Give both QueryBridge and its exported schema viewer persistent light/dark themes like Notes; allow moving tables and rerouting links in both the live map and export.
Implementation: Shared `static/theme.js` and dark CSS palette across QueryBridge pages; themed self-contained offline HTML; live Schema Map switch between draggable embedded offline-renderer engine and original Graphviz output; same recorded field-to-field mappings and filters; saved positions and reset.
Evidence: `tests/test_combined_schema_export.py` includes theme and embedded view coverage; automated CI pending.
Completion criteria:
- [x] Code and tests added
- [ ] Full CI green
- [ ] Merged main
- [ ] Manually verified in light/dark and live/standalone views


### DEV-019 — Application consumption, Schema Explorer layers, and canvas-aware image export

Status: IMPLEMENTED ON FEATURE BRANCH — CI/USER ACCEPTANCE PENDING
Branch: fix/application-consumption-view-aware-exports
Scope: Layer-specific application choices and actionable empty consumption state; Schema Explorer Databricks + Application and field inspector; PNG/SVG export of currently selected Graphviz or draggable HTML5 canvas; CI syntax check for explorer.
Tests: tests/test_combined_schema_export.py (consumption layer, explorer, Graphviz PNG, interactive exporter availability), existing schema tests.
Safety: No guessed mappings. Canvas export respects local placement, visible fields and selected layer. No business data rows embedded.
- [x] Feature code and regression tests committed
- [ ] CI green
- [ ] Merge to main
- [ ] Verify with real TAIJU application mapping data


### DEV-020 — Adopt Application-Standard screen governance and create Figma redesign
- **Status:** IN PROGRESS — documentation/Figma draft, CI and manual visual/user acceptance pending.
- **Priority:** high; future UI work must follow the adopted governance gate.
- **Branch:** `docs/adopt-application-standard-and-figma`.
- **Reference:** `zageabb/Application-Standard` v1.0, not a verified separate `standard_template` repository.
- **Requirements:** inspect current screens, align non-destructively with standard's AGENTS, development register, DID, versions, screen specs, Figma handoff, component reuse and user manual. Do **not** rewrite Flask/SQLite merely to match preferred React/FastAPI examples.
- **Gap assessment:** see `docs/SCREEN_STANDARDS_ADOPTION.md`; inherited QueryBridge AGENTS/DEVELOPMENT present but DID, STANDARD_VERSION, screen inventory/spec and Figma handoff missing prior to this change.
- **Figma draft:** https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5 ; nine desktop screens, dark schema map, three mobile screens; editable concept art, not code parity or accepted implementation.
- **Documentation paths:** `STANDARD_VERSION.md`, `DID.md`, `docs/SCREEN_STANDARDS_ADOPTION.md`, `docs/SCREEN_INVENTORY.md`, `docs/SCREEN_SPEC.md`, `docs/FIGMA_HANDOFF.md`; update README and AGENTS.
- **Capability reuse assessment:** Application-Standard registry identifies `schema-graph` as a QueryBridge-originated candidate; no published compatible shared package verified; retain existing implementation and review reuse before new features.
- **Manual impact:** documentation/design-only change; current user-visible routes and workflows untouched. README remains current user guide; actual UI implementation PRs must update manual concurrently.
- **Security:** synthetic demo data only; Figma does not contain production/source corporate records. Enterprise connectors remain optional.
- **Completion evidence:** files [x]; Figma draft [x]; automated docs/code CI [ ]; merged [ ]; direct/UDA [not applicable to docs change]; owner design acceptance [ ].
- **Next:** create per-screen QB-XX specs; approve common tokens and Figma frames; implement shared shell and screen updates in focused green-CI PRs with responsive/manual QA.

**Design inventory update:** 12 desktop frames, 1 dark-mode frame, 3 mobile browser frames and 1 system-state reference frame. `docs/standards/` vendors the upstream v1.0 screen building/design/QA/component guidance; screen-frame links recorded in `docs/SCREEN_INVENTORY.md`.


## QueryBridge V3.0 programme — 2026-12-11

Status: IN PROGRESS. Architecture direction agreed; V3-001 in progress. Canonical plan: [V3 development roadmap](docs/V3_DEVELOPMENT_ROADMAP.md). Target version tags are not released tags. Existing DEV items and their historical evidence remain intact.

| ID | Target | Work package | Status | Depends on |
|---|---|---|---|---|
| V3-001 | alpha.1 | Architecture ADR, SQLite/PostgreSQL evaluation, baseline | IN PROGRESS | — |
| V3-002 | alpha.1 | Stable identity and safe migration foundation | PLANNED | 001 |
| V3-003 | alpha.2 | Source dictionary and shared Databricks objects | PLANNED | 002 |
| V3-004 | alpha.2 | Flexible validated field lineage | PLANNED | 003 |
| V3-005 | alpha.3 | Scoped joins, composite keys, inheritance and overrides | PLANNED | 003–004 |
| V3-006 | alpha.4 | Application consumption and query context | PLANNED | 005 |
| V3-007 | alpha.4 | Native application database and relationships | PLANNED | 006 |
| V3-008 | alpha.5 | Interface fields and downstream application lineage | PLANNED | 007 |
| V3-009 | beta.1 | Lossless snapshots and migration reconciliation | PLANNED | 008 |
| V3-010 | beta.1 | Schema comparison and merge | PLANNED | 009 |
| V3-011 | beta.2 | Explorer, schema maps, admin and export parity | PLANNED | 009 |
| V3-012 | beta.2 | Scope-aware SQL generation and import | PLANNED | 005–009 |
| V3-013 | beta.3 | AI grounding and golden queries | PLANNED | 009, 012 |
| V3-014 | rc.1 | Independent acceptance and deployment rehearsal | PLANNED | 010–013 |
| V3-015 | 3.0.0 | Accepted production release | PLANNED | 014 |

Next work: V3-001. PostgreSQL is available in principle; evaluate it against SQLite rather than mandate a database switch. No connection parameters, production access, migration or service changes are authorized by the plan. Every active item must acquire owner/branch/dependency/parallel-work/integration fields, relevant tests, CI, merge SHA and external acceptance evidence as work proceeds. Preserve existing metadata and use synthetic examples in public GitHub. Do not tag a milestone before acceptance gates pass.


### V3 screen and CI delivery addendum (2026-12-11)

Status: PLANNED. User requested dedicated table/field/relationship authoring screens with straightforward workflows and powerful advanced controls. See `docs/screens/QB-13.md` through `QB-19.md` and [roadmap](docs/V3_DEVELOPMENT_ROADMAP.md). Screen design is an acceptance gate in V3-003 through 008, not just V3-011; shared editor components are reused. Existing design specs remain. V3-001 also includes ForgeBridge exact-SHA validation setup and parity with hosted workflows because user reports hosted billing blocked. No runner registration, execution, Figma frame creation or screen implementation verified by this documentation. Record plan, receipt, test counts and current-head status before each merge.


### V3-001 — architecture and safe baseline inventory

Status: IN PROGRESS. Owner: ChatGPT / repository maintainer. Branch: feature/v3-001-architecture-baseline. Depends on merged PR #26; no parallel migration or UI changes. Integration: target main, no automatic merge. PR #26 merged 8bdcfcfe24d4be9de2b98c247d6dfd8a9137d8e7; exact accepted head 91597488a50f755b4f63c6938ee6d35835c6f885 had ForgeBridge success (18:29:24 UTC), Python and UDA checks green. Individual ForgeBridge counts unavailable; no full hosted smoke parity or Python 3.11 local parity verified.

- Proposed logical entities, scoped identity, lineage, join ownership and storage/rollback ADR: docs/V3_001_ARCHITECTURE_ADR.md.
- Count-only read-only baseline CLI and synthetic tests: scripts/v3_baseline_inventory.py, tests/test_v3_baseline_inventory.py; docs/V3_BASELINE_RUNBOOK.md.
- Tests added: four synthetic cases. Exact-head CI pending; no live metadata inspection, PostgreSQL test or migration performed.
- No runtime/UI change, so no user manual UI update or browser QA required for this increment. Shared capability review and Figma frame gate before screen implementation; no third-party dependency added.
- Next: run baseline against consistent local copy; compare SQLite and disposable PostgreSQL under proposed workload, record actual evidence and approve engine before V3-002. No release tag yet.


### V3-001 — synthetic storage comparison

Status: IN PROGRESS. Owner: ChatGPT / repository maintainer. Branch: feature/v3-001-storage-benchmark. Depends on PR #27 merged 427371a7b5e369cb2a8b7548585da791474a5d08; exact accepted head 3011aad828c08e7a8dbf0e0b6197f7220b7db66f had ForgeBridge success 2026-12-11 21:23:17 UTC, Python and UDA checks green. Individual test counts unavailable. No parallel migration/UI work. Target main; exact-head green CI and separate acceptance before merge.

- Adds scripts/v3_storage_benchmark.py, four synthetic regression tests and docs/V3_STORAGE_BENCHMARK.md. Uses isolated SQLite WAL and opt-in disposable PostgreSQL via optional psycopg. Same synthetic fixture and workload, latency metrics, expected-row validation, revision reconciliation and stale update rejection, integrity and count/hash checks. No runtime dependency change.
- Full-size SQLite and PostgreSQL benchmark execution pending; optional PostgreSQL driver/test server and restricted role require local operator setup. Backup/restore, actual migration, simultaneous same-row contention and production authorization are separate gates. No permanent backend choice or release tag. New exact-head CI pending. No UI/service change or live DB access.
- Next: run benchmark and baseline locally, record actual evidence; choose engine and advance to V3-002 only after decision.


### V3-001 — first local comparison and portable browse correction

Status: IN PROGRESS. Owner: ChatGPT / repository maintainer. Branch: fix/v3-benchmark-portable-browse. Depends on merged PR #28 (166045cd82893a4dd5690bc8e23812009da3bbfa); accepted head ad1b61b2c4eb724195984bf3353ad2273ec9f3fe ForgeBridge success 2026-12-11 23:52:09 UTC; Python/UDA success. No migration/UI work. Operator supplied full-size synthetic workload results from Ubuntu; identical fixture hash 09051504c433d5cf7c62256220bbd93ebdca4e640d9ab8f6c294232635f98a3a for both. No independently collected raw logs or query result samples.

| Metric | SQLite 3.37.2 | PostgreSQL 16.16 |
|---|---:|---:|
| load seconds | 0.912 | 8.860 |
| 1 editor / 4 readers browse p95 ms | 12.837 | unavailable |
| lineage p95 ms | 2.636 | 4.581 |
| relationship p95 ms | 0.419 | 3.740 |
| write p95 ms | 17.448 | 16.085 |
| 4 editors / 4 readers browse p95 ms | 9.508 | unavailable |
| lineage p95 ms | 1.648 | 7.143 |
| relationship p95 ms | 0.349 | 5.921 |
| write p95 ms | 25.439 | 22.074 |

Both integrity and revision reconciliation passed; no busy/conflict/other errors. SQLite workload passed; PostgreSQL returned 240 incorrect results in each measured editor scenario, all browse reads. Investigated nonportable Unicode upper bound/collation. Corrected fixture column to explicit BINARY/C collation and ASCII bounds, added literal-prefix boundary test and opt-in PostgreSQL smoke test; pending exact-head CI and operator rerun on both engines. No engine decision, production changes or tag. Backup/restore and live baseline remain separate gates.


### V3-001 — corrected benchmark acceptance and proposed SQLite decision

Status: IN PROGRESS. Owner: ChatGPT / repository maintainer. Branch: feature/v3-001-storage-decision-rehearsal. Depends on merged PR #29 (db59aea790a80b9172150867ed5dd49badde59a0); exact accepted head 9dc6f2e60270265b036fb4ad958407afad669b4a passed ForgeBridge 2026-12-12 00:13:38 UTC, Python/UDA checks passed. No test counts from status. No parallel UI or migration changes. Operator revision 2 results: both engines PASS with equal counts/hash and zero measured/warmup failures, correct integrity/revisions and stale-update rejection. Full measured p95 values and rationale in docs/V3_STORAGE_DECISION.md. Recommend SQLite for initial V3, owner acceptance pending; repository/service boundary retains future PostgreSQL migration option without promising dual backends.

Adds synthetic online backup and restore rehearsal, 3 regression tests. New exact-head CI and full-size local rehearsal pending. Actual legacy inventory, backup and restore on a protected copy still outstanding; no production data or service touched. V3-002 remains planned pending owner decision and acceptance gates. No tags.


#### PR #30 CI correction

Hosted Python Check run 48909564989 on head f408b8225d1507ed21b726089d3b7e3693df2303: 73 passed, 1 failed, 1 skipped; UDA passed, no ForgeBridge status at review. Failure in test_online_backup_and_independent_restore: destination sqlite3 connection closed inside its transaction context, causing context exit ProgrammingError. Fix explicit connection lifetime (try/finally close without transaction context) and add focused successful copy regression; retain full restore test and all integrity checks. No failed CI bypass. New head CI pending, full-size operator rehearsal and legacy recovery still pending.


### V3-001 acceptance and V3-002 increment 1

V3-001 synthetic storage/architecture gate: COMPLETE, subject to integration of this evidence. Operator supplied full-size recovery PASS (11/11), SQLite 3.37.2, backup 0.108 s, restore 0.088 s, matching canonical hashes and 226,010 fixture rows. See docs/V3_STORAGE_DECISION.md. PR #30 merged 0692a32c7205f2ca6cae657451bf5724de7a90ba; exact head 6f4ae290a5b4db4739c01406cc9eed60fcafd2fe passed ForgeBridge at 01:03:09 UTC, hosted Python 75 passed/1 skipped, UDA PASS. SQLite selection proceeds based on continuation and acceptance evidence; actual legacy inventory/backup/restore still required before import or cutover.

V3-002 status: IN PROGRESS. Owner ChatGPT / repository maintainer. Branch feature/v3-002-metadata-foundation; depends on V3-001 accepted synthetic evidence. No parallel UI/migration changes; target main, exact-head CI required. Adds v3_metadata.py and seven synthetic tests; schema revision 1, exclusive new-store initialization, version/checksum gate, model/system/instance/namespace/object scoped UUID identities, transactional audit, paged lookup, stale revision rejection, deterministic proposed legacy IDs. No existing app integration, no legacy mapping persisted, no field/lineage/join implementation, no auth exposed. See docs/V3_002_FOUNDATION.md. Test results and external acceptance pending; no runtime dependency, UI, deployment or tag changes. Next: mapping ledger, legacy dry run/reconciliation, protected-copy acceptance and field metadata. V3-002 not complete.


### V3-002 — format-1 snapshot preflight

Status: IN PROGRESS. Owner ChatGPT / repository maintainer. Branch feature/v3-002-snapshot-preflight; depends on PR #31 merged afbb5e92ae60324788f1e2827fd659df9d1fa4f8, exact accepted head 4f9604bac4a57ebd1ad0016b0304d17e2e029650 with ForgeBridge PASS at 2026-12-12 01:13:55 UTC, hosted Python 82 passed/1 skipped and UDA PASS. Independent user acceptance remains separate. No parallel UI/migration changes; target main, exact-head CI required.

Operator supplied a format-1 schema export rather than complete SQLite backup. Private export stays outside GitHub and CI. This increment adds generic structural preflight (scripts/v3_snapshot_preflight.py), optional deterministic snapshot identity proposal digest (distinct from row-ID identity), seven fictional-fixture tests and docs/V3_SNAPSHOT_PREFLIGHT.md. No actual import, persisted identity mapping, classification of system/layer scope, relationship verification or full payload validation. New CI pending. Next: canonical mapping ledger with explicit scope review, field repository and legacy dry run/reconciliation. Full legacy backup/restore remains required before importing actual database data. No service changes or tag.


### V3-002 — Persistent identity reservations

Status: IN PROGRESS. Owner: ChatGPT / repository maintainer. Branch feature/v3-002-persistent-identity-ledger; depends on merged PR #32 (e3faffd9b5a7420716e9df2547afa98022f6c9ca); accepted head cdfd098077581461fb464f8fa7a1e8abfcb38120, ForgeBridge PASS 2026-12-12 01:35:33 UTC, hosted Python 89 passed/1 skipped, UDA PASS. Target main; no parallel UI or production changes. Adds additive schema revision 2, explicit protected-copy upgrade, dataset/source-format separation, atomic deterministic reservation batches, scoped lookup, audit and six synthetic regression tests. Existing revision-1 checksum unchanged. See docs/V3_IDENTITY_RESERVATIONS.md. Exact-head CI pending; actual snapshot preflight and legacy recovery outstanding. No corporate metadata committed; no materialization or migration authorized. Next: field metadata and explicit scope mapping, canonical reconciliation. No release tag.


### V3-002 — Canonical field metadata

Status: IN PROGRESS. Owner ChatGPT / repository maintainer. Branch feature/v3-002-field-metadata; depends on merged PR #33 82ec0f98f2bab96bbed97194160de866db31da3b; accepted head fab88e8d5e4702e4fd53f71614dcac7e96cedef6, ForgeBridge PASS 2026-12-12 01:42:03 UTC, hosted Python 95 passed/1 skipped, UDA PASS. Target main, exact-head CI required. Adds schema revision 3, stable field identity and model-scoped parent, field metadata and pagination, optimistic updates with atomic audit, explicit V3 upgrade from revision 1 or 2, seven synthetic tests. Prior DDL checksums preserved. See docs/V3_FIELD_METADATA.md. No runtime routes, new dependencies, production changes, reserved-ID materialization or external acceptance. New CI pending. Next: scope mapping, migration dry-run/reconciliation and materialization; full legacy copy recovery outstanding. No tag.


### V3-002 — Disposable snapshot materialization rehearsal

Status: IN PROGRESS. Owner ChatGPT / repository maintainer. Branch feature/v3-002-snapshot-materialization-rehearsal; depends on PR #34 merged 958ef0b7a4eb8327fe6918b764f039260c44cca5, exact accepted head 8e471fd0fedabd54fa45e61762d5c4992df72e58, ForgeBridge PASS 2026-12-12 01:51:44 UTC, hosted Python 102 passed/1 skipped, UDA PASS. Target main; exact-head CI required. Adds explicit catalog/schema scope rules and a disposable V3 object/field reserved-ID materialization rehearsal, exact read-back reconciliation and repeat-import checks, six fictional-fixture tests and docs/V3_SNAPSHOT_REHEARSAL.md. No persistent actual import, raw attribute/assignment preservation, relationship or knowledge materialization; original JSON retained. Full legacy backup/recovery remains required. No UI/service changes or tag. Actual operator rehearsal and new CI pending.


### V3-002 — Snapshot provenance and per-table scope

Status: IN PROGRESS. Owner ChatGPT / repository maintainer. Branch feature/v3-002-snapshot-provenance; depends on PR #35 merged 16701930a3e863354b6bcf449f25851b9ffaed60, exact accepted head 0341b47740be8175c41617625c1019c72489aaed, ForgeBridge PASS 2026-12-12 02:01:24 UTC, hosted Python 108 passed/1 skipped, UDA PASS. Adds schema revision 4 snapshot archive, exact parsed-payload and scope readback, table-level overrides, atomic archive/materialization and replay refusal on changed source/scope. Four new fictional tests, existing rehearsal assertion updated; prior checksums unchanged. See docs/V3_SNAPSHOT_REHEARSAL.md. New exact-head CI and actual operator rehearsal pending. Archive is disposable evidence, not active joins, knowledge or application mappings. No production changes, data committed or tag. Next: operator real snapshot rehearsal, canonical source/warehouse editing and remaining legacy migration acceptance.


### V3-002 — Protected legacy SQLite recovery acceptance

Status: IN PROGRESS. Owner ChatGPT / repository maintainer. Branch feature/v3-002-legacy-recovery-acceptance; depends on PR #36 merged 5bfb1f924e563c7c11d2644cd1d8575dae45481c, accepted head 78375f527eef2f07383a935de2ca993e5784f32b, ForgeBridge PASS 2026-12-12 02:08:58 UTC, hosted Python 112 passed/1 skipped, UDA PASS. Adds read-only protected-copy recovery tool with complete ordinary-table schema/content fingerprints, two private temporary copies, count-only baseline and integrity checks, six synthetic tests, docs/V3_LEGACY_RECOVERY.md. Exact-head CI and actual operator backup recovery pending. JSON snapshot rehearsal remains separate; actual old-app smoke not implemented or claimed. No production access or changes, no new dependencies, no private data committed, no tag. Next: operator acceptance and Source Manager implementation after applicable gates.


### V3-003 — Source/warehouse directory backend

Status: IN PROGRESS. Owner ChatGPT / repository maintainer. Branch feature/v3-003-source-warehouse-directory; depends on PR #37 merged c861a505167ae55ea5fa3b7a5a03224b4a5f32f7, accepted head a1b21d960137c759479cbfd04915cf51feef7513, ForgeBridge PASS 2026-12-12 02:17:38 UTC, hosted Python 118 passed/1 skipped, UDA PASS. V3-002 implementation increments merged; actual snapshot, legacy recovery and old-app smoke acceptance remain outstanding. Begin isolated V3-003 backend only, no production cutover. Adds layer-scoped directory browse/search and atomic manual table/view + fields creation, six synthetic tests, docs/V3_DIRECTORY.md. No new DDL, routes, UI dependency or runtime changes; QB-13/14 Figma and permission/CSRF gate pending. New exact-head CI pending. Next: authoring service validation/permissions and Figma screen gate, shared warehouse projection and lineage. No release tag.


### V3-003 — Dictionary authoring preview and commit

Status: IN PROGRESS. Owner ChatGPT / repository maintainer. Branch feature/v3-003-dictionary-authoring-preview; depends on PR #38 merged af2823331af2e6cb8946641d68abd22a69b0b495, accepted head b8d0a5f7165fc1222a1c7c5d659c6f81243f430f, ForgeBridge PASS 2026-12-14 11:06:49 UTC, hosted Python 124 passed/1 skipped, UDA PASS. Adds explicit selected-record preview and atomic revision-aware commit, internal injected permission boundary and eight fictional tests. See docs/V3_DICTIONARY_AUTHORING.md. No new DDL, public routes, Figma approval, real grant store or production changes. Exact-head CI pending; QB-13/14 browser design and permission/CSRF integration remain outstanding. Actual V3-002 legacy acceptance separate. Next: Figma and route design gate, warehouse lineage. No release tag.


### V3-003 — QB-13 Source Manager design handoff

Status: AWAITING ACCEPTANCE (design draft); implementation PLANNED. Owner ChatGPT / repository maintainer. Branch feature/v3-003-source-manager-design-handoff; depends on PR #39 merged a6d707d036549073132392ff6b80a5232c042bb1, exact accepted head fe355727dac92cdf554d61bb6c18f6497680f75a, ForgeBridge PASS 2026-12-14 11:11:08 UTC, hosted Python 132 passed/1 skipped, UDA PASS. Two editable Figma draft frames created and screenshots reviewed: https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5?node-id=21-183 and https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5?node-id=21-320. QB-13 spec, inventory and handoff updated with explicit backend mapping, required permission/CSRF controls, responsive and state checklist. No new runtime code or schema changes; no new automated tests for this documentation-only PR (existing CI still required). Existing Inter font verified; library neutral button styling differs from product blue primary, final implementation should map semantic roles to existing CSS. Owner approval, preview/add designs, actual browser parity and responsive/accessibility acceptance pending. Next: finish route security and implement isolated QB-13 browser workflow without production cutover; V3-002 real data acceptance separate. No tag.


### V3-003 — QB-13 isolated HTTP boundary and read-only browser

Status: IN PROGRESS. Branch feature/v3-003-source-manager-http-boundary; depends on PR #40 merged 642026198fc464b111bbc595793d8fbdc1ad4085, accepted head da342dda7c193012950f7e3f4182a596d8ad2370; ForgeBridge PASS 2026-12-14 11:17:28 UTC, Python 132 passed/1 skipped, UDA PASS. Adds opt-in fixed-model/source-layer blueprint, scoped detail read, read-only Jinja browser and protected JSON create/preview/commit, session CSRF and seven synthetic tests. Figma QB-13 draft links in spec, existing CSS/theme reused. Shared registry checked; unpublished UDA auth candidate not adopted. No registration in app.py, real identity/grant integration, browser editing, new schema or production changes. Exact-head CI pending. Browser screenshots, accessibility and owner acceptance outstanding; V3-002 real data acceptance separate. Next: browser authoring controls and approved host integration. No tag.


### V3-003 — QB-13 graphical existing-record authoring

Status: IN PROGRESS. Branch feature/v3-003-source-manager-browser-edits; depends on PR #41 merged 9b0531467ba360ad52bb04d19c852f344fd93cfc, accepted head 2d438885bf593c08c6a4ca7e95a527cd578d010e; ForgeBridge PASS 2026-12-14 11:25:05 UTC, Python 139 passed/1 skipped, UDA PASS. Adds writer-only native expandable field forms, local draft diff, session CSRF, preview invalidation, explicit save and discard, stale/error feedback and reload after commit. Existing protected APIs unchanged. JS unit assertions via pytest Node wrapper, Flask template permission/escape/prefix regression test. Figma references in QB-13; accordion and inline preview implementation chosen instead of unapproved modal. Existing Flask/Jinja/JS reused, no new dependencies or shared capability (prior registry review applies). Documentation updated. No registration in app.py, real grant provider, graphical creation or production changes. Exact-head CI pending; actual browser interaction/visual/keyboard/responsive/dark/contrast QA, design approval and real data acceptance outstanding. Next: isolated test host and browser acceptance. No tag.


### V3-003 — QB-13 synthetic browser acceptance host

Status: IN PROGRESS. Branch feature/v3-003-source-manager-test-host; depends on PR #42 merged ccbe1f32f72b883924fe2e8cb37ca31806ca1917, exact accepted head 9aa30e127ca30d81f200dc7b14c561c2a607cf63, ForgeBridge PASS 2026-12-14 12:18:08 UTC, hosted Python 141 passed/1 skipped, UDA PASS. Adds explicitly confirmed, loopback-only synthetic Flask host with private temporary V3 fixture, random separate editor/viewer credentials, fixed source/model authorization and no production registration, five test-client/CLI tests and operator browser acceptance checklist. Existing Flask/Werkzeug and standard library only, no new dependencies, no shared package adopted (prior registry review applies). No arbitrary bind/store path. No existing app.py or live service changes; actual browser/visual/keyboard/contrast/zoom, UDA live and enterprise auth acceptance remain outstanding. Exact-head CI pending. Next: operator synthetic browser acceptance, graphical create/scope selection and Databricks Designer. No tag.


### V3-003 — QB-13 automated browser acceptance

Status: IN PROGRESS. Branch feature/v3-003-source-browser-automation; depends on PR #43 merged d91e99200a98f61168311ef41daf6cff7db54e56, accepted head a0dbde6baabb07348cbef352a6ef873aa3ea2183, ForgeBridge PASS 2026-12-14 12:33:18 UTC, hosted Python 146 passed/1 skipped, UDA PASS. Adds synthetic-only real Chromium runner with eleven acceptance groups, five viewport checks, desktop/mobile screenshots and machine-readable results, hosted browser job using test-only pinned Playwright 1.57.0 and existing Flask. Existing offline ForgeBridge plan unchanged; hosted browser CI must pass in addition to ForgeBridge and UDA. No production dependency or application changes; no arbitrary bind/store/URL. New CI and browser execution pending; actual browser zoom, complete keyboard/contrast/visual approval and UDA/enterprise identity acceptance outstanding. Local container cannot clone GitHub (DNS unavailable) or run the full fixture (Flask not installed), so no local browser pass claimed. Next: review exact-head browser evidence, resolve defects and proceed to graphical creation/scope selection. No tag.


### V3-003 — QB-13 graphical source table/view creation

Status: IN PROGRESS. Branch feature/v3-003-source-graphical-create; PR #44 merged 621f791cfb891295ace9e9e4c0983606a14470f0, exact accepted head f22ce4faf17fc2b207fee332536e7d35ab9383e3; ForgeBridge PASS 2026-12-14 12:41:58 UTC; hosted Python 146 passed/1 skipped, Chromium 11/11 and UDA PASS (run 49288355027). Adds writer-only new-object page, paginated model/source namespace list, native multiple-field editor, local review and atomic existing API create. Two new Flask regression tests and new B13 Chromium group. Existing dependencies and CSS reused; no new shared package, prior registry review applies. Uses separate form based on QB-13 Add action rather than unapproved modal; detailed Figma create-state approval, visual/zoom/WCAG, real UDA auth and actual data acceptance outstanding. Exact-head CI pending; no production registration or migration. Next: scoped browsing and warehouse designer. No tag.


### V3-003 — QB-13 source scope navigation

Status: IN PROGRESS. Branch feature/v3-003-source-scope-navigation; PR #45 merged 510bcc85c720b61adc327e383a0232721e9b665b, exact accepted head 7c644a04122b0b619bbbcee7fbf45a193e0dd798; ForgeBridge PASS 2026-12-14 14:05:18 UTC; hosted Python 148 passed/1 skipped, Chromium 12/12, UDA PASS (run 49304046204). Adds searchable paginated source namespace chooser, scoped empty state, selected scope persistence and preselected create, scoped detail mismatch refusal, two Flask regression tests and B14 browser group. Native separate page implements existing QB-13 draft context selectors without new dependencies; prior shared registry review applies. No namespace provisioning, multi-model switching, production registration or migration. Exact-head CI pending; detailed design/actual visual/accessibility/zoom and UDA/enterprise auth acceptance separate. Next: QB-14 Databricks Designer and source field projection. No tag.


### V3-003 — QB-14 Databricks Designer design handoff

Status: AWAITING ACCEPTANCE (design draft); implementation PLANNED. Branch feature/v3-003-databricks-designer-handoff; PR #46 merged b089928ed460b411035f10b13f7d7ed3f33c19ff, exact accepted head 003aaf3c7bc304e6dd88f5803099d41ad1c0737b, ForgeBridge PASS 2026-12-14 14:49:53 UTC; Python 150 passed/1 skipped, Chromium 13/13, UDA PASS (run 49313208511). Created editable desktop/mobile Figma drafts https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5?node-id=24-130 and https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5?node-id=24-304, reviewed both rendered screenshots, verified Inter and reused library controls. Updated QB-14 spec, inventory and handoff; proposed direct-source-field projection first, with stable identities and atomic creation/lineage, no implicit joins. Broader calculated, multi-input and warehouse-to-warehouse support deferred to subsequent increments. Documentation-only; existing CI required, no new runtime tests in this PR. No new dependency, live registration, schema migration or production changes. Actual Figma owner approval, visual/keyboard/accessibility/zoom and enterprise/UDA acceptance still required. Next: scoped direct projection repository with additive lineage schema and regression tests. No tag.


### V3-004 — Direct source-to-warehouse projection foundation

Status: IN PROGRESS. Branch feature/v3-004-direct-warehouse-projection; dependent on QB-14 design PR #47 head fc4d15407430b5d8b449680f309ff302c93ec0b0. At implementation start, PR #47 hosted Python 150 passed/1 skipped, ForgeBridge PASS 2026-12-14 14:54:09 UTC, UDA PASS; Chromium pending. Adds additive V3 schema revision 5 with stable lineage and ordered direct input identities, protected revision-4 upgrade, scoped read-only preview, atomic source-to-new-warehouse object/fields/lineage/audit creation, permission-aware internal service and eight synthetic tests. No source renames, joins, source system queries, external DDL, real auth or route registration. Direct-only constraints are deliberate; later derived/multi-input and warehouse-to-warehouse mappings require schema evolution. Existing metadata repository and stdlib SQLite reused; no new dependency. See docs/V3_WAREHOUSE_PROJECTION.md. Exact-head CI pending, no tag or production changes. Actual legacy migration, QB-14 owner approval and browser acceptance remain separate. Next: review lineage tests then protected QB-14 warehouse browsing and selection.


### V3-004 — QB-14 protected direct projection browser

Status: IN PROGRESS. Branch feature/v3-004-databricks-projection-browser; PR #48 merged a17163f2ae3669e357e0eef5f12bbf41fee0bcfd, exact accepted head dcf219091dd19c974ad090ccedd32b9899b53965; ForgeBridge PASS 2026-12-14 15:00:33 UTC, Python 158 passed/1 skipped, Chromium 13/13, UDA PASS (run 49315560798). Adds opt-in warehouse directory and direct projection editor, fixed-model scoped source/target selection, visible checkboxes and aliases, server preview and atomic save, separate CSRF, stored lineage inspection. Reuses existing QB-13 route boundary pattern, CSS, Flask/Jinja/JS and synthetic host; no new dependencies or schema. Three synthetic Flask tests and B15 browser group with five widths and screenshots. QB-14 Figma references 24:130/24:304; separate native creation page and rows, no advanced calculated UI yet. Prior shared registry review applies; no external dependency. Exact-head CI pending; actual visual/keyboard/zoom/WCAG, live UDA/enterprise auth and real snapshot acceptance separate. No production changes. Next: verify B15 then expand lineage capabilities. No tag.


### V3-004 — Derived projection and ordered input lineage

Status: IN PROGRESS. Branch feature/v3-004-derived-lineage-foundation; PR #49 merged 800a1cf4c606c3ec6a829273d1de29f7f5c1483c, exact accepted head e29d61e22e74ab6c0b3724fe0b9f622b7166c09b; ForgeBridge PASS 2026-12-14 15:09:04 UTC, hosted Python 161 passed/1 skipped, Chromium 14/14 and UDA PASS (run 49317621917). Adds V3 revision 6 transactional lineage-table evolution retaining v5 records and ledger, protected v5 upgrade, mixed direct/derived projection backend, explicit ordered inputs and grouped read, shared persistence, six synthetic tests. Expressions metadata only, one source object, no evaluation or implied joins. Existing direct API/UI preserved; derived UI and inspector integration pending. See docs/V3_DERIVED_PROJECTION.md. No new dependency, production registration, deployment or actual database upgrade; exact-head CI pending. Real migration and browser visual/enterprise acceptance separate. Next: expose derived mapping editor and grouped inspector. No tag.


### V3-004 — QB-14 graphical calculated-field editor

Status: IN PROGRESS. Branch feature/v3-004-calculated-field-editor; PR #50 merged b8a9f0afa360247273d4464838083fa5f9f24cf5, exact accepted head 60ddd7325ac8006ab6dbb28e076771345090ddfd; ForgeBridge PASS 2026-12-14 15:15:33 UTC, Python 167 passed/1 skipped, Chromium 14/14, UDA PASS (run 49318788164). Adds derived preview/commit routes, mixed editor with native calculated cards and ordered input rows, grouped lineage inspector, two Flask route tests and B16 browser group with five viewport widths/screenshots. Existing direct API unchanged, no schema change, new dependency or live registration. Reuses QB-14 Figma draft and shared CSS; native cards chosen for touch/keyboard accessibility, detailed design review outstanding. Prior shared registry review applies. Expressions opaque, no SQL execution or inferred joins. Exact-head CI pending. Actual browser evidence review, owner design, full keyboard/contrast/zoom, enterprise auth, live UDA and real migration acceptance remain separate. Next: warehouse-to-warehouse mappings and cycle validation. No tag.


### V3-004 — Warehouse-to-warehouse lineage foundation

Status: IN PROGRESS. Branch feature/v3-004-warehouse-chain-lineage; depends on PR #51 exact head 8e4c407a5765f54c78518920e5a3e39324222a59; hosted Python 169 passed/1 skipped, Chromium 15/15, UDA PASS (run 49323920774); independent ForgeBridge result absent at branch creation. Adds separate internal chain preview/commit, same-model warehouse scope and permission checks, direct/derived ordered mappings, iterative ancestor cycle/integrity validation with limits, grouped upstream scope metadata and five synthetic tests. Revision 6 unchanged; existing source-only API and direct listing remain compatible. New-target-only, one upstream object, immediate revision checks; no transitive freshness certification, cross-object inputs, physical SQL or existing mapping edits. No new dependencies, UI, migration or production deployment. Exact-head CI and prerequisite PR #51 merge required. Next: warehouse upstream selection and lineage navigation UI. No tag.


### V3-004 — QB-14 warehouse chaining browser

Status: IN PROGRESS. Branch feature/v3-004-warehouse-chain-browser. PR #51 merged 3eb7b001586c58f3001a3994d738ce36d10265da, exact head 8e4c407a5765f54c78518920e5a3e39324222a59, hosted 169 passed/1 skipped, Chromium 15/15, UDA PASS; ForgeBridge PASS 2026-12-14 16:49:46 UTC. PR #52 merged c5ede6d45ec23fd4a830b3d48ced55add90bd2a8, exact head 17215b1c29e888f8bffa13eab9aed1a150237c66, hosted 174 passed/1 skipped, Chromium 15/15, UDA PASS; ForgeBridge PASS 2026-12-14 16:49:44 UTC (run 49331340091). Adds protected warehouse-chain browser, upstream layer and namespace picker, same-model scope and assigned checks, direct/derived chain routes, upstream inspector navigation, two route tests and B17 Chromium workflow with five widths. Reuses QB-14 draft and native components; no schema change, additional dependency or live registration. CI pending. Actual visual parity, 200% zoom, full keyboard/contrast, real authorization, UDA and migration acceptance separate. No production changes. Next: cross-object input selection and scoped relationship foundation. No tag.


### V3-004 — Multiple upstream object projection foundation

Status: IN PROGRESS. Branch feature/v3-004-multi-object-projection. PR #53 merged cd82b362b8a3a47d54b15d9c98990f26793097ef, exact accepted head b79bd817036176b0fec777bdde2fed26bffe15df; hosted Python 176 passed/1 skipped, Chromium 16/16, UDA PASS and independent ForgeBridge PASS (run 49588762072). Adds internal multi-object projection preview/commit (2–64 explicit upstream object IDs/layers/revisions), shared direct/derived field validation, cross-object ordered inputs, scope/permission checks, ancestor validation and atomic reuse of revision-6 lineage persistence. Six synthetic regression tests. Existing single-object APIs unchanged. No inferred join, SQL execution, schema change, dependency, route or live deployment. Actual exact-head CI pending. Multi-object graphical selector and separate scoped relationship design next. No tag.


### V3-004 — Graphical multi-object selection

Status: IN PROGRESS. Branch feature/v3-004-multi-object-browser. PR #54 merged d9bec721f2ff58c818311c1d4dbdf31b39ed7c43, exact accepted head 4e67468519253efcc24cd778181049a3de804a07, Python 182 passed/1 skipped, Chromium 16/16, UDA PASS and ForgeBridge PASS (run 49590264840). Adds separate two-step multi-object picker and existing editor integration, stable scoped IDs, fully qualified field labels, protected multi preview/commit, one route regression and B18 Chromium group with five widths. Reuses existing QB-14 draft/native components and shared backend, no new dependency/schema/runtime registration. Browser max 64 objects/1000 loaded fields. No guessed joins, SQL execution or edits to committed mappings. Exact-head CI pending; actual visual parity, owner design, 200% zoom, keyboard/contrast/WCAG, real UDA/enterprise and migration acceptance separate. Next: V3-005 relationship foundation and explicit scoped composite predicates. No tag or production change.


### V3-005 — Scoped relationship foundation

Status: IN PROGRESS. Branch feature/v3-005-relationship-foundation. PR #55 merged 82e67b6130cbbc4f7a3ae9ee888c2d1eccd3034c, accepted head d1ce05b13ca06b748d19e76ed9e4dd35deda4ef5; Python 183 passed/1 skipped, Chromium 17/17, UDA PASS and independent ForgeBridge PASS (run 49597563111). Adds additive isolated V3 revision 7, explicit protected v6 upgrade and immutable earlier migrations, owner-scoped source/warehouse relationships, grouped composite field predicates, evidence/cardinality/review, canonical duplicate rejection, permission-aware preview/commit/list/detail and six synthetic tests. See docs/V3_RELATIONSHIP_FOUNDATION.md. Scope: same assigned instance/layer, owner endpoint namespace, OR of AND groups, comparison only, new relationship only. No guessed joins, inferred policies, external SQL, production migration, new dependency or UI. Exact-head CI pending. Next: inherited relationship candidates and scoped policy foundation, followed by graphical relationship designer. No tag.


### V3-005 — Inherited relationship candidate inspection

Status: IN PROGRESS. Branch feature/v3-005-inherited-relationship-candidates. PR #56 merged d0dd6cadcf872bb19f4d22ce41e43b45f7466e7e, exact accepted head 70062a3833658cbed5e7bf836a98e0691a1e4464; Python 189 passed/1 skipped, Chromium 17/17, UDA PASS (runs 49605810297 and 49605810362), independent ForgeBridge PASS job 175 (all ten commands successful). Adds internal explicit-pair candidate inspection from reviewed source/warehouse relationships with ordered grouped predicates, unambiguous current direct lineage (including warehouse chains), exact known type/nullable metadata and conservative rejection of partial/derived/stale/ambiguous mappings. Separates upstream evidence, local relationship IDs and candidate status from any effective relationship. Both layer read grants required, no writes or schema change. Nine synthetic tests passed locally using unittest and compile passed; full exact-head CI pending. Documentation: docs/V3_RELATIONSHIP_INHERITANCE.md. Deliberately no bulk discovery, cardinality inference, automatic approval, policy persistence, SQL generation, UI, real grant integration or production registration. No new dependencies or tag. Next: namespace/pair-scoped inheritance, override/exclusion policy and conflict handling, then QB-18 design and protected browser.


### V3-005 — Scoped relationship policies

Status: IN PROGRESS. Branch feature/v3-005-scoped-relationship-policies. PR #57 merged fca4b9f70b2bbe7314de563f9f2829af38457d2b, exact accepted head 19db8bea8566c65a1a7f1ed08d3a392ced8bd3fc; Python 198 passed/1 skipped, Chromium 17/17, UDA PASS (runs 49785435049 and 49785434963), independent ForgeBridge PASS job 191 (ten successful commands). Adds additive V3 revision 8 with explicit protected revision-7 upgrade, model-scoped relationship policy persistence, trusted preview/commit/list/resolve, current evidence/digest/revision checks, auditable decisions and an unordered-pair unique selection constraint per warehouse owner. Inherit requires complete current candidate with no local conflict; override explicitly selects a current reviewed local join and normalizes reversed comparisons/cardinality; exclude never activates a join. No implicit fallback or original relationship edits. Ten new unittest cases and nine candidate regression cases passed locally; syntax compile passed. Full hosted and ForgeBridge exact-head CI pending. See docs/V3_RELATIONSHIP_POLICIES.md. No new dependency, UI, SQL execution, consumer-scope creation, runtime registration or production migration/deployment. Application-specific scopes and effective query generation remain future work. Next: QB-18 Relationship Designer design and protected browser authoring. No tag.


### V3-005 — QB-18 protected relationship designer API

Status: IN PROGRESS. Branch feature/v3-005-relationship-designer-api. PR #58 merged e6b2c2426557544c3ae3c6979c19080cbe237aff, exact accepted head 8f12468143ae596e6ef51c6e252f5ab20cf66344; hosted Python 208 passed/1 skipped, Chromium 17/17, UDA PASS and independent ForgeBridge PASS job 193 (ten successful commands). Adds opt-in fixed-model relationship JSON blueprint with trusted identity/current layer permissions, actor/model-bound CSRF, bounded request and paged reads, structured no-store responses, source/warehouse manual preview/create and inherited candidate/policy preview/commit/resolve. Eight synthetic Flask regression tests added; Python compilation and 19 pre-existing inheritance/policy unittest cases passed locally. Flask and pytest unavailable locally; new HTTP tests and full suite require exact-head hosted/ForgeBridge CI. No metadata schema change, new dependency, graphical UI, app.py registration, live auth integration, production migration or deployment. QB-18 draft contract updated; QB-14 Figma references inspected, but Starter plan call limit prevented new QB-18 frames. Actual design, owner approval, browser acceptance and application-specific scopes remain separate. Next: verify API gates, complete design frames and implement protected graphical relationship designer. No tag.


### V3-005 — QB-18 synthetic host integration and real browser API acceptance

Status: IN PROGRESS. Branch feature/v3-005-relationship-browser-api-acceptance. PR #59 merged e90b96fd34cfafc77a63ac05413529114113a1a4, exact accepted head 58ab41d908b80630d31aec3fc2c2f705e803d444; hosted Python 216 passed/1 skipped (including all eight new HTTP tests), Chromium 17/17, UDA PASS (runs 49793536159 and 49793536139), independent ForgeBridge PASS job 194 (ten successful commands). Registers existing QB-18 blueprint only in the disposable QB-13/14 loopback test host; adds one synthetic host security/prefix regression and B19–B20 real Chromium HTTP acceptance for editor/viewer, scoped grouped manual join preview/commit/duplicate rejection, inherited candidate and explicit policy transitions, stale evidence and token, upstream preservation; test-only WSGI mount for prefix-aware session URLs (LOCAL_UBUNTU_PROXY_COMPAT verification, not a production proxy change). Existing 17 browser groups retained. Python compile, 19 inheritance/policy unittest regressions, actual fixture-builder and definition-builder repository smoke with grouped join/inherit/override/exclude passed locally. Flask/pytest/Playwright unavailable locally, so new HTTP and Chromium acceptance require exact-head hosted CI; no browser result claimed yet. No additional dependency, graphical UI, production WSGI registration, deployment, migration or data access. README, QB-18 spec and browser acceptance guide updated. Figma limit from prior increment still leaves the graphical design handoff outstanding; no new frame, visual approval or user acceptance. Next: verify new browser gate and complete graphical design/implementation when Figma access permits. No tag.
