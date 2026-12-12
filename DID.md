# QueryBridge — Design Intent & Decisions

## Purpose
Capture source application/Databricks metadata, curate field-level joins and source-to-EDP-to-consuming-application lineage, search/inspect dictionaries, build SQL, and export readable offline schema diagrams.

## Personas and permissions
Schema analysts, data architects, authorised metadata maintainers and administrators. Read-only exploration and export must not silently enable editing. Admin-managed data-layer additions and record edits retain their existing API permissions and audit controls.

## Architecture
Existing Flask/Jinja + vanilla JavaScript with local SQLite and Graphviz, client-side HTML5/SVG view and export. Server authority remains the canonical `layer_graph.py` / `schema_map.py` metadata API. Never infer an unrecorded join, field availability or actual UI control from a label.

## Visual approach
Adopt Application-Standard v1.0 screen governance. Use shared app shell, semantic colour/type/space/density tokens, navigation patterns, keyboard focus, light and dark themes, responsive desktop/tablet/mobile. Use Material 3/MUI-compatible component patterns when appropriate but keep specialist schema canvas as a documented custom extension.

## Data layer interaction
- Source dictionary — captured SAP or other source application tables and fields.
- Databricks / EDP — explicitly selected physical/derived fields, catalog.schema.table where available.
- Application consumption — recorded consuming application's technical fields, UI labels only where specifically documented.
- Combined — both Databricks and Application entities with directional recorded field mappings; excludes source dictionary noise.
- End-to-end — source → EDP → application provenance, distinct join/lineage semantics.

## Confirmed product choices
Keep old Graphviz and new draggable HTML5 canvas as user-selectable modes. PNG/SVG image export should reflect the currently chosen renderer and filters. Offline HTML remains an immutable, read-only snapshot. Preserve filters, table positions, themes and accessibility where supported.

## Exceptions and controls
Flask is grandfathered; rewrite requires a separately approved architectural decision. Ubuntu UDA prefix compatibility uses trusted `ProxyFix` conventions; separately verify direct and `/apps/querybridge/` routes. Enterprise integrations remain optional, with `not_configured` distinct from legitimate empty result. No sensitive corporate source screenshots or records in public repositories or Figma.

## Design and delivery status
Figma draft created 2026-11-12: https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5
Design/CI/application implementation and user acceptance are separate gates; Figma designs are proposals and do not change deployed screens.


## V3 architecture direction (2026-12-11)

The agreed future product direction is documented in [V3 development roadmap](docs/V3_DEVELOPMENT_ROADMAP.md). It supersedes the rigid two-kind derived-layer assumption for future V3 development, not the current runtime. Preserve source metadata, shared Databricks identity, inherited relationship candidates with optional warehouse-specific joins, and independent consumer-specific query relationships. Each application has consumption, native database and interface sublevels. Keep native application objects distinguishable from original source objects, but reference them as downstream producers when required. Technical field identity and UI labels are separate; lineage and joins are separate. The current Flask stack remains the baseline; PostgreSQL is available as a candidate and requires a storage ADR, migration rehearsal and rollback before selection or cutover. No production migration or framework rewrite is approved by this planning change.


## V3 authoring UX and CI decision

Dedicated authoring screens QB-13–19 make scope selection, table/field creation, field inclusion, aliases, mappings and joins explicit. Prefer simple grid/wizard workflows with advanced drawers and atomic previews, not a single large Admin form. Keep source names, consumer aliases and interface labels separate; no external DDL, no guessed committed links. Implement screen work alongside corresponding V3 metadata features. ForgeBridge is the alternative exact-SHA independent CI gate during hosted Actions billing blockage, subject to approved test plan, equivalent coverage, signed receipt and current-head status verification.


## V3-001 proposed architecture ADR

See [V3-001 architecture and persistence ADR](docs/V3_001_ARCHITECTURE_ADR.md). Stable model-scoped identity and shared warehouse references, scoped relationship policies, grouped predicates, lineage and interface binding separation are proposed. PostgreSQL is recommended conditionally for concurrent shared use, not yet selected. Existing Flask/SQLite runtime and read-only AI analysis are preserved; migration/restore evidence and owner approval required before switching. Count-only baseline CLI does not initialize or change the application database.


## V3 storage selection and isolated foundation

SQLite selected following the successful cross-engine comparison and full-size synthetic recovery. See docs/V3_STORAGE_DECISION.md and docs/V3_002_FOUNDATION.md. V3 uses explicit separate stores, repository boundary, scoped UUIDs and versioned DDL; existing Flask/SQLite runtime remains unchanged. No permanent dual-engine promise or production cutover authorization.
