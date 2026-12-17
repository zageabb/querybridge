# QueryBridge

QueryBridge is a lightweight Flask application for harvesting Databricks schema metadata through SQL-only access and turning that metadata into a local graphical SQL query builder.

## Initial workflow

1. QueryBridge shows the SQL to run in Databricks.
2. Copy the result grid from Databricks and paste it into QueryBridge.
3. QueryBridge stores the metadata in local SQLite.
4. It generates the next metadata query for each discovered table.
5. Paste each result back into the matching table record.
6. The Query Builder uses the captured tables, fields and inferred relationships to generate SQL.

## Databricks metadata queries

Start with:

```sql
SHOW TABLES;
```

For each table QueryBridge generates:

```sql
DESCRIBE TABLE EXTENDED schema_name.table_name AS JSON;
```

The JSON form requires Databricks Runtime / SQL support for `DESCRIBE TABLE ... AS JSON`. QueryBridge also accepts the older human-readable `DESCRIBE TABLE` result as a fallback.

## Local development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://localhost:5086

## Storage

Local metadata is stored in `instance/querybridge.db`. No Databricks credentials are required because metadata is transferred manually by copy/paste.


## Named schema snapshots

Captured metadata can be saved as a named schema snapshot from the Metadata page.

A snapshot contains:

- catalogs, schemas and tables
- fields and Databricks data types
- field comments and nullability where available
- captured/inferred relationships
- enough metadata to reopen the schema later without reconnecting to Databricks

Snapshots are stored in the local SQLite database and are not removed when the working metadata is cleared.

### Save

Use **Save current schema** and give the current working schema a name. Saving again with the same name updates the saved snapshot.

### Load

Use **Load** on a saved snapshot to replace the current working metadata with that saved schema. The Query Builder then works against the restored schema.

### Export

Use **Export** to create a portable file named like:

```text
SCM_Production.querybridge.json
```

The export uses table/schema/column identities rather than local SQLite row IDs, so relationships can be rebuilt on another QueryBridge installation.

### Import

Use **Import schema** to add an exported QueryBridge JSON file to the local schema library. You can optionally load it immediately into the working area.


## Local LLM and schema intelligence

QueryBridge can use a locally hosted Ollama model to reason about the captured schema without requiring a live Databricks connection.

### LLM Setup

Open **LLM Setup** and configure:

- Ollama base URL
- model name
- temperature
- request timeout

Use **Load models** to query the configured Ollama server and **Save & test connection** to verify access.

### Schema Chat

**Schema Chat** sends the current working schema, known/inferred relationships and schema knowledge to the configured model. It can be used to:

- explain tables and fields
- identify likely source/target tables
- discuss joins
- draft Databricks SQL
- identify missing metadata or knowledge

QueryBridge instructs the model not to invent table or column names when answering schema-specific questions.

### Knowledge

The **Knowledge** page stores additional context such as:

- package or source-system information
- known relationship hints
- business rules
- naming conventions
- general schema notes

Knowledge is included in LLM context and is also saved inside named QueryBridge schema snapshots.

### AI Guess Links

From the Knowledge page, **AI Guess Links** asks the configured LLM to propose useful equality joins.

Each suggestion must identify real tables and fields from the captured schema. QueryBridge validates those names before storing the relationship. LLM-created links are marked with source `llm`, a confidence value and a reason supplied by the model.

The Query Builder can use those relationships when generating JOIN clauses.

### Schema snapshots and AI context

Named schema snapshots now carry:

- tables and fields
- Databricks types and comments
- heuristic relationships
- LLM-suggested relationships and reasons
- schema/package knowledge

Loading a different schema snapshot clears the previous schema-chat history so conversations do not mix context from different schemas.


### Built-in knowledge pack

The repository includes a curated TAIJU / SCM knowledge pack under `knowledge/`.

Open **Knowledge** and use **Import Knowledge Pack** to load the manifest-driven Markdown documents into the local QueryBridge Knowledge database.

The importer is idempotent by title:

- missing entries are added
- existing pack entries are refreshed
- user-created entries with different titles are retained

After a future `git pull`, use **Refresh Knowledge Pack** to bring any updated repository knowledge into the local database.


## Markdown knowledge documents

QueryBridge knowledge is Markdown-native. Knowledge documents support headings, lists, fenced code and Markdown tables. Open any knowledge item to view the rendered document or edit the raw Markdown with a live preview.

The renderer escapes raw HTML before rendering Markdown, keeping the local document viewer safe while preserving Markdown structures.

## AI Skills and reviewable schema changes

QueryBridge includes built-in local AI skills inspired by the bounded skill/action patterns in Context Studio and the review-first schema workflow in System Knowledge Designer.

Built-in skills cover:

- relationship analysis
- schema curation
- field type review
- knowledge-grounded schema reasoning

AI can propose local metadata-model operations including:

- add/remove/rename tables
- add/remove/rename fields
- change field data types
- change nullability
- add/remove relationships

AI proposals never alter Databricks and never apply automatically. They are stored in the **AI Skills** review queue and must be explicitly **Applied** or **Rejected**. QueryBridge validates the proposal when generated and again immediately before application.


### Local Schema SQL Analysis

Schema Chat can use the built-in **Local Schema SQL Analysis** skill to run read-only SQLite `SELECT` statements over QueryBridge's locally captured metadata.

It does **not** connect to Databricks.

For each analysis request QueryBridge builds an isolated in-memory database containing only:

- `schema_tables`
- `schema_fields`
- `schema_relationships`
- `schema_knowledge`

The LLM can use joins, filters, CTEs, grouping and aggregates across those local analysis tables. It can issue multiple SELECTs in one chat turn before producing its final answer.

The sandbox has no access to QueryBridge chat history, LLM settings or other application tables, and is switched to SQLite `query_only` mode before the AI can query it.

Other enabled AI skills are also included in Schema Chat context, so relationship analysis, field-type review, schema curation and custom skills can reason over the same locally stored schema.


## Import Databricks SQL into Query Builder

The Query Builder supports round-trip import of existing Databricks SELECT statements.

Use **Import SQL** to paste a query from Databricks. QueryBridge parses it with the Databricks SQL dialect and attempts to map the query back to the locally stored schema.

The importer currently reconstructs or preserves:

- SELECT fields
- field aliases
- raw expressions such as CASE or aggregates
- FROM table
- table aliases
- JOIN clauses
- WHERE
- GROUP BY
- HAVING
- QUALIFY
- ORDER BY
- LIMIT
- OFFSET
- DISTINCT
- WITH / CTE prefix where it can be preserved safely

Fields that match the stored schema are loaded as normal Query Builder fields and highlighted in the schema browser. Expressions that cannot be reduced to a single stored field are preserved as expression items rather than discarded.

After import, fields can be added or removed in the normal visual builder. If a newly selected field comes from a table that was not part of the imported query, QueryBridge uses stored relationships to add an appropriate JOIN where possible; otherwise it uses a CROSS JOIN and shows a warning.

If the imported query contains equality JOINs that are not already known to QueryBridge, the builder offers **Create relationship proposal from imported JOINs**. These links go to the AI Skills proposal queue for explicit review before they become trusted schema relationships.

The import process uses only the locally stored schema for matching. It does not connect to Databricks.


## Relationship cleanup and provenance

QueryBridge records the source of every stored relationship. The **Knowledge** page now includes **Relationship controls** so old heuristic relationships can be removed without losing links created through newer workflows.

**Clear auto-generated links** deletes only relationships with source `auto`. It preserves relationships whose source is `llm`, `ai-approved`, `manual`, snapshot/restored provenance, and approved relationships observed in imported SQL.

Legacy heuristic inference is disabled by default. This prevents cleared `auto` links from being recreated when table metadata is refreshed, an AI schema proposal is applied, or a snapshot without explicit relationships is loaded. It can be explicitly re-enabled from the Relationship controls panel if needed.


## Schema Explorer

Open **Schema Explorer** from the top navigation to browse the **current working schema** as a searchable table.

- Search over application label, catalog, schema, table name, field name, field type and field comment. Search is case-insensitive and runs against local SQLite (75 rows per page).
- The **Application** filter uses an optional source-application label, separate from Databricks catalog and schema. Select any field, type an application name (for example SAP S/4HANA, P6 or TAIJU), and select **Save application** to label its table. An unlabelled table appears as *Unassigned*. The app name is a user-assigned description, not an inferred Databricks identity.
- Selecting a field opens the inspector with all stored relationships in either direction, the target field, equality join condition, relationship source, confidence and notes. Fields with no stored join show an explicit no-relationships state; no joins are guessed by the browser.
- Application labels are preserved in named schema snapshots and portable exports. Older snapshot files still load, leaving application labels unassigned.
- A table with no captured columns is still visible in the browser. Application assignments are stored locally only; they never write to Databricks.

The browser displays the active working schema, **not all saved schema snapshots at once**. Load a saved snapshot from the Metadata page to explore it.


## Metadata Administration

**Admin** opens directly from the navigation with **no separate password or sign-in**.
It edits QueryBridge's locally captured SQLite metadata, not physical Databricks tables.

The dashboard shows totals for tables, fields, stored joins, snapshots and knowledge,
a searchable table browser, a field editor, join controls, and the last 25 recorded
administrative changes.

You can:
- add, rename and remove captured tables and update application, catalog, schema and type;
- add, rename, retype, reorder, change nullability, describe or delete captured fields;
- add a documented manual equality join between different tables, or remove a saved join.

Deleting a local table or field also removes its stored joins, so these actions
require exact-name and second-step confirmation. Existing named snapshots are not
modified; save a new snapshot before major editing. Existing saved SQL and knowledge
may still refer to renamed or deleted metadata.

### Access and security

The Admin screen **inherits QueryBridge's existing network/application access**.
Anyone who can reach QueryBridge can open Admin and modify local metadata. Do not
expose QueryBridge directly to the public internet; restrict access at the existing
UDA/Caddy proxy or your private network. The Admin API uses a dedicated browser cookie with an anti-CSRF token
sent by the page on write requests. This does not depend on a Flask session
or an application-wide signing secret. The cookie is scoped to QueryBridge's
UDA path, including when the application runs behind a reverse proxy.
Cross-origin administration changes are rejected. **No admin password
or configuration is required.**

An optional QUERYBRIDGE_SESSION_SECRET environment variable provides a stable
Flask session signing key across restarts and multiple workers; otherwise a strong
random per-process key is generated. For HTTPS-only reverse-proxy deployments,
QUERYBRIDGE_COOKIE_SECURE=1 is still recommended. Keep the backend shielded
behind the trusted reverse proxy, with HTTPS at the browser.

This removal applies to the separate Admin password only; it does not change
QueryBridge's existing metadata capture or AI schema workflows or grant live
Databricks access.


## Schema Map: visualise table and field relationships

Open **Schema Map** from the QueryBridge navigation. This is a *read-only* view of
the current working metadata in the local SQLite database: neither Databricks nor
saved schema snapshots are queried or modified.

- **Overview:** every represented table is one node; recorded field-level joins
  are counted between table pairs, so a pair with three joins has one labelled line.
- **Detail:** Graphviz renders fields as rows in table-shaped nodes and attaches
  each recorded relationship to its exact source and target field ports (as in
  the ER workbench of system-knowledge-designer). Select a field to
  highlight that field's relationships.
- **Application:** filter by the user-assigned application label, including
  **Unassigned**, or select all applications. Optionally include linked tables
  from other applications; external tables are coloured separately. Joins
  between external-only tables are not inferred or added to a filtered view.
- **Unjoined:** the sidebar always lists tables lacking stored joins *within
  the current filter*. **Show all tables, including unjoined** includes these in
  the diagram; you may also focus on an unjoined table individually.
- **Focus:** narrow to one table plus its directly joined tables, useful for
  large schemas. Use **Fit / Reset**, zoom, and the scrollable canvas.
- **Export:** download Graphviz SVG and DOT, or copy/export equivalent Mermaid
  .mmd text for use in Mermaid Final. Mermaid is exported, not required to
  render the Schema Map page.

The view uses only **saved relationships** (manual, inferred, or AI-approved)
and does not invent new joins, foreign-key direction or cardinality. Saved
relationship provenance, confidence and notes appear in the sidebar.

### Graphviz runtime dependency

The server needs the Graphviz dot executable to render SVG:

    sudo apt-get update
    sudo apt-get install -y graphviz
    dot -V

Graphviz is already used by the ER visualisation in
system-knowledge-designer; no connection to that app is required.
If Graphviz is missing, Schema Map shows an explicit error and the Mermaid
source/export remains available. The GitHub Python CI workflow checks SVG
rendering with Graphviz installed. For very large maps, the SVG renderer
limits diagrams to 250 tables; filter by application or select a focus table.

The rendering and API routes respect QueryBridge's existing UDA reverse-proxy
prefix, including /apps/querybridge/. Do not expose the underlying Flask
service outside the existing trusted network/application boundary.

## AI schema proposals and Application labels

The **AI Skills & Schema Proposals** page works with the current locally captured
schema. Every table's optional `application_name` is included in the LLM's
schema description. AI read-only SQL can now use `application_name` in
`schema_tables` and `schema_fields`, and the endpoint application labels
`left_application` / `right_application` in `schema_relationships`.

For example, the AI can count captured tables belonging to **SAP S/4HANA**
without confusing that user-assigned application label with the actual
Databricks catalog/schema. Unassigned tables have NULL application names in
the SQL views. The original catalog/schema/table and field identifiers are
unchanged. These metadata views are isolated and read-only.

**Review with no changes:** If the LLM returns `"operations": []`, the result
is an informational *no changes* review, not a broken or stale proposal.
There is nothing to apply; use **Dismiss** to close it. This also corrects
previously saved no-operation reviews when the page reloads. For proposals
with actual invalid or outdated operations, the page shows the validation
reason and keeps Apply disabled. The server rejects direct attempts to apply
empty proposals while retaining review history and approval requirements.



## Ask questions about schema (without creating a change proposal)

On **AI Skills**, choose **Ask about schema** for read-only questions, or
**Generate change proposal** when you want edits reviewed before application.
Answers are saved in the same history but have an **answer** status and no
Apply button; use Dismiss when finished.

Straightforward table inventory requests such as **List of tables**, **Show
all tables** and **List tables for SAP S/4HANA** are answered by reading
QueryBridge's SQLite working schema directly, without relying on the LLM's
interpretation or requiring Ollama to be online. Results show table names,
application labels, catalog/schema (if known), and counts of fields and saved
joins. Long results are bounded to 500 displayed tables; Schema Explorer
remains available for complete browsing.

Other questions use the configured LLM as a read-only schema assistant. That
assistant is directed to answer the actual information request, using the
local SQL metadata tool where needed, rather than reporting that no schema
changes were necessary. Information requests do not create or apply schema
changes. Original change-proposal workflow remains governed and unchanged,
including older saved proposals (which can be dismissed normally).

## Import SAP S/4HANA table links into the current subset

Open **Admin → SAP S/4HANA relationship import**, and download the starter
JSON file. The same file is stored in
`samples/sap_s4hana_links_template.json` in this repository.

The format is **querybridge-sap-links, version 1** and includes:
- `application`: must be `SAP S/4HANA`;
- `tables`: optional table definitions and field names. Fields can be strings
  or objects with `name` and optional `data_type`;
- `links`: individual equality join candidates with `left` and `right`
  objects containing `table` and `field`, and optional `confidence`
  (number from 0 to 1) and `reason`.

Example link:

    {
      "left": {"table": "EKKO", "field": "EBELN"},
      "right": {"table": "EKPO", "field": "EBELN"},
      "confidence": 0.95,
      "reason": "Purchasing header to purchasing item"
    }

To import:

1. Edit the starter JSON with the SAP tables, fields and links you actually
   want. **Review and validate the sample joins against your SAP extraction
   before using them**, including client-key (e.g. MANDT) conditions and
   S/4HANA Business Partner transformations.
2. Select it in Admin and click **Preview import**. QueryBridge lists new
   tables, fields and joins, and identifies existing joins to skip.
3. Click **Confirm and import** and approve the confirmation dialog. The
   changes appear in Schema Explorer and Schema Map.

If a referenced table or field is missing from your **current local subset**,
QueryBridge adds it so the relationship can be represented. **New tables are
labelled SAP S/4HANA but have NULL Catalog and NULL Schema**; the importer
does not invent Databricks locations or field types. Existing tables and
fields are reused unchanged, even if their application is currently blank.
Ambiguous duplicate table names fail validation rather than guessing.

The import is additive, idempotent, and atomic. It records the source
`sap-import` on new joins and logs the operation in Admin audit. Repeating the
same file skips existing tables, fields and relationships. **No named schema
snapshot is created, updated or overwritten.** The importer does not connect
to or modify SAP, Databricks or external data. It is available to anyone who
can reach the existing password-free Admin screen, with the same CSRF
validation. Files are limited to 1 MB in the browser and the importer
enforces table/field/join counts server-side.



## Bulk import the SAP S/4HANA ABAP Dictionary (table and field descriptions)

There is no single version-independent public inventory of **all** SAP S/4HANA
tables and fields. The reliable source is the **installed SAP system's**
activated ABAP Dictionary. Different S/4HANA versions, editions, modules,
extensions, and customer modifications change the actual metadata.

A read-only HANA export template is available in
`scripts/export_sap_ddic_hana.sql` and as a download in
**Admin → SAP S/4HANA full dictionary import**. It collects:

| CSV column | Source |
|---|---|
| TABLE_NAME | DD02L-TABNAME |
| TABLE_DESCRIPTION | DD02T-DDTEXT, English |
| FIELD_NAME | DD03L-FIELDNAME |
| FIELD_DESCRIPTION | DD04T-DDTEXT (data-element text), fallback DD03T-DDTEXT |
| DATA_TYPE | DD03L-DATATYPE |
| POSITION | DD03L-POSITION |
| LENGTH | DD03L-LENG |
| DECIMALS | DD03L-DECIMALS |

The export template uses HANA SQL for an authorised administrator with
access to the ABAP database schema. Replace its `SAPABAP1` example with the
real database schema. It filters for active transparent DDIC tables, skips
.include pseudo-fields, and removes table names beginning with Z/Y. **This
is an approximation of "standard tables", not a certified SAP software
component/ownership classification**; partner namespaces may still be
present. Only tables with matching field definitions are returned.
For S/4HANA Cloud Public Edition, an equivalent dictionary export through
supported/released APIs or your SAP team is required, rather than direct DB SQL.
CDS views and released APIs are separate metadata sets, not the same as the
physical DDIC TRANSP table list.

Export the query result as a UTF-8 CSV with a header and rows sorted by
TABLE_NAME / POSITION. Then stop QueryBridge writes during the bulk import
and back up its SQLite database before applying the change.

From the QueryBridge repository on the Ubuntu server:

    # Dry-run: preview counts; nothing is written
    python scripts/import_sap_ddic.py sap_ddic.csv --db instance/querybridge.db

    # Apply only after reviewing the counts
    python scripts/import_sap_ddic.py sap_ddic.csv --db instance/querybridge.db --apply

    # Optional: use SAP's original unprefixed table names, rather than sap_ekko
    python scripts/import_sap_ddic.py sap_ddic.csv --db instance/querybridge.db --prefix "" --apply

The default `sap_` prefix matches the user's captured `sap_ekko` and
`sap_ekpo` naming convention. Tables missing from QueryBridge are added to
the **working local metadata** with `application_name = SAP S/4HANA`,
`catalog = NULL` and `schema_name = NULL`. Field types are kept as ABAP
Dictionary type labels (e.g. `CHAR(10)`), not guessed Databricks types.
Table descriptions are in `qb_tables.description` and field descriptions
in `qb_columns.comment`. An existing table or field is *not overwritten*;
the importer fills only blank descriptions and blank data types.

Import is stream/grouped by table, transactional, and repeatable. A malformed
file or ambiguous duplicate table identity aborts and rolls back the whole
import. A dry run is available without writes. It does **not** save or alter
named schema snapshots, create joins, run automatic relationship inference,
connect to SAP, or write Databricks. Relationship evidence must be reviewed
and imported separately with **Admin → SAP S/4HANA relationship import**.

QueryBridge persists table descriptions in schema snapshots **only when you
explicitly save one later**. Older snapshots without a table description still
restore normally. Field descriptions are editable in Admin, and table descriptions
are now editable there as well. AI's read-only `schema_tables` view exposes
`description` and the schema text context includes it; Schema Explorer searches
both table and field descriptions.

**Scale:** Full-system DDIC exports can be very large. The small JSON join
upload accepts only curated subsets; the bulk CSV utility is the supported
large-import path. For very large systems consider importing the SCM/SAP MM
modules you actually need first, or run the import on a maintenance copy of
the SQLite database and swap it into service after successful validation.


## Application Data Layers (TAIJU and other consumers)

**Admin → Application Data Layers** keeps source-system dictionaries independent from
the smaller Databricks views and application-specific field selections. No live
source systems or Databricks objects are modified.

Three levels are represented:
1. **Source dictionary:** existing `qb_tables` and `qb_columns`, including
   fields not used by any application.
2. **Databricks:** `qb_layer_objects` with kind `databricks` and their
   explicitly selected `qb_layer_fields`. Map fields from one or more source
   dictionary columns; document transformations with `expression`.
3. **Application consumption:** `qb_layer_objects` with kind `application`
   (e.g. TAIJU/DPPP) and selected `qb_layer_fields`, linked to the corresponding
   Databricks fields. The underlying source dictionary remains intact.

`qb_layer_lineage` records edges, allowing a Databricks field to derive from
multiple source columns. Mapping an application field directly to source
dictionary columns is intentionally rejected to preserve the Databricks layer.
Lineage is descriptive metadata, not executed SQL or proof that live processing
matches the mapping.

### Application layer JSON import

Download or copy `samples/application_layer_template.json`, then import it
from Admin. The format is `querybridge-application-layer`, version `1`.
Each object needs a `kind` (`databricks` or `application`),
`application_name`, `object_name`, and a selected `fields` array of names
or objects with `field_name`, `data_type`, and `expression`.
The importer has a dry-run preview and an additive atomic apply. It does not
remove unused source fields or overwrite existing layer definitions. Lineage
is added separately from Admin against verified existing field identities.

### Source-independent dictionary import

For any source application, export a sorted UTF-8 CSV with `TABLE_NAME` and
`FIELD_NAME`, plus optional `TABLE_DESCRIPTION`, `FIELD_DESCRIPTION`,
`DATA_TYPE`, `POSITION`, and `LENGTH`. Run:

```bash
python scripts/import_sap_ddic.py procure_dictionary.csv --application Procure --db instance/querybridge.db
python scripts/import_sap_ddic.py procure_dictionary.csv --application Procure --db instance/querybridge.db --apply
```

The filename is kept for backward compatibility; SAP imports retain their
existing defaults. For non-SAP applications the default prefix is empty,
and Y/Z table name filtering is disabled. Importing over a table explicitly
assigned to a different application is rejected.

### Application-independent relationship import

The existing SAP `querybridge-sap-links` version 1 JSON format remains valid.
For a different application use `querybridge-links` version 1 instead, with
`application` set to the source-system name. See
`samples/generic_links_template.json`. The Admin Preview/Confirm UI works
with either format. These relationship joins are stored on the source dictionary
rather than the application lineage layer.

**Scope:** The new Application Data Layers editor currently offers a
list-based mapping and lineage browser under Admin. Existing Schema Explorer,
Schema Map and Query Builder retain their source-metadata views; adding a
dedicated selectable Databricks/application diagram and SQL generation from
layer objects is a subsequent integration step, not implemented by this change.


## Layer-aware Schema Explorer and Schema Map

Use the **Data layer** selector in Schema Explorer or Schema Map:
- **Source dictionaries**: the original full captured tables, fields and stored
  equality joins; unchanged by application selection and lineage mappings.
- **Databricks selections**: mapped Databricks objects and only their selected
  fields, alongside source columns used by those mappings.
- **Application consumption**: selected fields for TAIJU (or another application)
  and their recorded upstream Databricks fields.
- **End-to-end lineage**: all three levels connected by field-level provenance.

Use **Application** to filter consuming applications, **Focus** to isolate one
object and adjacent provenance, and **Detail** to show mapped fields. Existing
Graphviz SVG, DOT and Mermaid exports work with the selected layer, with
lineage edges labelled as *mappings* rather than SQL equality joins.
The Explorer's layer list can be searched by field, object, source or
transformation. The Source mode still uses its established paginated browser.

Layer views do **not** discover, infer or verify Databricks transformations.
They only display mappings recorded in Admin. An unmapped field has no
fabricated source lineage. They do not change the SQL Query Builder's existing
source-based semantics.


## Data Tables: local SQLite record editor

Use **Data Tables** in the top navigation to browse QueryBridge's own local
metadata records. Select a `qb_*` table, search across its values, move
through pages (50 records/page), select a row, edit fields, or create a record.
Each save/delete requires confirmation. Record IDs are never editable.

Only curated metadata tables are exposed:
`qb_tables`, `qb_columns`, `qb_relationships`, `qb_knowledge`,
`qb_layer_objects`, `qb_layer_fields`, `qb_layer_lineage`,
`qb_schema_snapshots` and `qb_saved_queries` (when present). Chat history,
LLM settings, audit history, raw imports, and unknown tables are intentionally
excluded. Admin's existing network access policy and CSRF/origin guard apply.
The editor is for local SQLite metadata **only**; it never accesses live
Databricks, SAP, Procure or operational records.

The editor uses database introspection for the selected table's fields, an
allowlist for SQL identifiers, parameterised SQL for values, transaction-scoped
operations, SQLite foreign-key enforcement, record-version comparison to avoid
lost updates, and Admin audit entries containing before/after snapshots.
Deletes are rejected when another SQLite record references the target, even
if its FK is configured with cascading deletion. Search results are capped at
50/page, and text inputs are limited in size.

Back up `instance/querybridge.db` before substantial changes. Editing IDs,
schema definitions or operational settings is deliberately outside the scope
of this screen. Changes to local metadata may affect schema diagrams, SQL
builder results or saved mappings. Existing source-dictionary table definitions
are not modified by merely browsing records.


### Field-level schema diagrams for selected Databricks and TAIJU layers

In Schema Map, **Source dictionaries** retains the original relationship overview
and detailed schema. **Databricks selections** and **Application consumption**
display *only the recorded selected objects and fields in that layer*, using
the same detailed table/field Graphviz cards as the source schema. A Databricks
object's title uses `catalog.schema.table` when catalog/schema are stored.
**End-to-end lineage** shows the selected source fields, Databricks fields
and consuming application fields together.

Where both ends of an existing, recorded source dictionary equality join have
explicit mappings, QueryBridge projects it to the corresponding Databricks
fields and then to consuming application fields where mapped. Those connections
retain `mapped:<source>` provenance and are *candidate schema joins*, not
verification that a SQL join produces valid business results. End-to-end view
also retains directional field lineage; it never substitutes an equality join
for a lineage mapping. Unmapped source fields are never included in derived
tables. Focus, field highlighting, SVG/DOT and Mermaid follow the selected
schema layer. Even the derived-layer Overview selection deliberately displays
field rows to avoid collapsing the important links into table-only lines.


## Field descriptions for source, Databricks and application layers

Every source dictionary field retains its `qb_columns.comment` description.
The Databricks and application layer fields now have a separate
`qb_layer_fields.description` column, independent from their SQL
`expression`. Existing layer records are migrated in place without losing
any mappings. Edit source or layer descriptions under **Admin → Application
Data Layers → Edit field description** (or source descriptions through the
existing field administration editor). Application-specific wording does not
overwrite the original source or Databricks description.

Blank layer descriptions inherit the upstream description only when the
recorded lineage yields exactly one distinct non-empty upstream description.
When multiple upstream descriptions disagree the resolved value is left blank
until an explicit local description is supplied. Clearing a local description
restores inheritance. Imports accept a `description` string for every field
and fill blank existing field descriptions without overwriting authored ones.

Schema Explorer displays the resolved description in a dedicated column.
Schema Map detailed field rows expose descriptions as hover tooltips and offer
a **Show field descriptions** checkbox for inline text in Graphviz SVG/DOT
exports. The toggle applies to source and derived layers; plain Source mode
retains its existing default presentation.


## Combined Databricks + Application UI schema and offline export

Schema Map now includes **Databricks + Application (UI)** alongside Source,
Databricks, Application and End-to-end. The combined view shows captured
Databricks/EDP tables and explicitly mapped consuming-application fields
together, with directional field-to-field lineage arrows. Source dictionaries
remain available in the End-to-end view and are not shown by default in the
combined view. A field's application data-model name is displayed as recorded:
screen/control labels are **not inferred** if not supplied in metadata.

Select **Export Interactive HTML** for all captured schema layers, or\n**Export current view HTML** to save only the filtered layer/application/focus\nscope. Omitted metadata cannot be retrieved when viewing offline. Download a standalone
read-only HTML snapshot with all five data-layer choices and embedded tables,
fields and links. The saved file can be explored offline using application,
focus, search, overview/detail, show-unjoined and cross-application controls;
use wheel/buttons to zoom and drag empty canvas to pan. Expand table headers
and select fields to highlight recorded mappings. The exported HTML contains
metadata, including potentially sensitive field names and transformation
notes, but not source business rows. Share it only with appropriate recipients.

The live view and exported HTML show only documented field mappings; they
never invent joins, a user-interface label, source availability or cardinality.
The active layer and application filter are selected when the export opens.


### Graphviz-quality links in standalone HTML

The interactive HTML export now uses Graphviz's `dot -Tplain` algorithm at export time to determine table ranks and relationship-aware ordering. The output remains a **single standalone HTML5 file**: semantic HTML cards display fields and descriptions while an SVG overlay renders rounded orthogonal field-to-field connectors, with directional arrows for lineage. The file does **not** require Graphviz, JavaScript packages, a network connection or a server to view. Moving a table by dragging its header, expanding/collapsing a table or changing filters immediately recalculates its connectors in the browser; pan, zoom and field highlight still work. When Graphviz is missing during export, the viewer uses a fallback automatic layout.


## Light and dark themes and interactive live schema canvas

QueryBridge now follows the Notes application theme pattern: the top bar's **Light mode / Dark mode** button switches the application palette and stores the choice in `localStorage` under `querybridge.theme`. The theme is shared by QueryBridge's pages and does not require a server setting. The original light interface remains the default.

Schema Map also provides **Canvas: Interactive · move tables / Graphviz · original**. Interactive mode displays the same HTML5/SVG viewer as the offline export inside the live Schema Map, including draggable table headers, automatic field-to-field connector rerouting, zoom/pan, field descriptions and field highlighting. Positions are saved locally per data layer under `querybridge.schema.map.positions.v1` and can be cleared with **Reset positions**. Graphviz mode retains the previous server-rendered diagram and its zoom controls. Both the live viewer and standalone exported HTML contain light/dark controls; the export works offline without a server or API. No schema records are modified by moving a visual table.


## Consumption views and renderer-aware PNG/SVG exports

Schema Map's **Application consumption** layer lists consuming application fields recorded under Admin → Application Data Layers. Its Application dropdown includes only applications with consumption objects; an empty view gives actionable guidance rather than looking like a rendering failure. Use **Databricks + Application (UI)** to see the recorded field mappings between both layers. No unrecorded UI fields or lineage connections are inferred.

Schema Explorer now offers the same **Source, Databricks, Application, Databricks + Application, End-to-end** choices. Derived layer tables show actual selected fields, types, descriptions, transformation expressions, recorded upstream/related fields, and a field inspector. An Application-only explorer obtains upstream Databricks names from recorded combined lineage for the inspector without showing the Databricks tables as application UI fields.

**Export SVG** and **Export PNG** in Schema Map now follow the selected **Canvas** renderer. Graphviz · original produces the server-rendered Graphviz diagram as SVG or PNG. Interactive · move tables exports the current dragged/expanded HTML canvas and its displayed field links as standalone SVG or PNG. The HTML export also contains its own SVG/PNG buttons for offline viewing. Interactive PNG conversion is performed locally by the browser and may require a smaller filtered scope for very large diagrams.


## Screen design governance and Figma redesign (November 2026)

QueryBridge adopts the **Application-Standard v1.0** screen/development governance from [zageabb/Application-Standard](https://github.com/zageabb/Application-Standard). The current Flask/Jinja/vanilla-JS/SQLite application stays intact while its screens are progressively aligned. A React or database-stack migration is **not** a requirement.

- [Design intent and decisions](DID.md) · [Adopted standard/version](STANDARD_VERSION.md)
- [Screen gap audit and adoption roadmap](docs/SCREEN_STANDARDS_ADOPTION.md)
- [Screen inventory](docs/SCREEN_INVENTORY.md) · [Screen specification template](docs/SCREEN_SPEC.md)
- [Figma handoff](docs/FIGMA_HANDOFF.md) · [Editable draft Figma redesign](https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5)

The draft covers twelve desktop workflow screens including Metadata, Schema Explorer, Schema Map, Query Builder, Data Tables, Knowledge, Schema Chat, AI Skills, Administration, LLM Setup, Knowledge Document and Snapshots; dark Schema Map, three mobile views and shared state patterns. These are design proposals, **not** deployed replacements. Any future UI change must link the relevant screen spec and update the user manual, maintain original Graphviz/HTML5 functionality and real metadata lineage semantics, and verify CI, responsive/keyboard QA and live deployment separately.

Upstream standard snapshots are checked into `docs/standards/` so agents can use the same screen-building, design-system, Figma component and QA guidance without guessing. Their theme tokens are draft and must be approved before implementation. See `docs/screens/` for per-screen scope and handoff.


## V3 Source Manager — isolated development

The QB-13 read-only browser view and protected JSON authoring routes are available as an opt-in blueprint for an explicitly configured test host only. They are not enabled in the existing application. See [isolated HTTP increment](docs/V3_SOURCE_ROUTES.md) for scope, security requirements and test instructions. The isolated writer view now supports editing existing table and field metadata with preview, atomic save and discard. Graphical creation of source tables/views with fields is also available in the isolated writer view; production integration remains pending.


### Run the synthetic Source Manager acceptance host

For isolated local browser testing only: `python3 -B -m scripts.v3_source_test_host --confirm-synthetic-only --port 5186`. See [QB-13 browser acceptance](docs/V3_SOURCE_BROWSER_ACCEPTANCE.md) for SSH tunnelling, temporary credentials, acceptance cases and cleanup. Never expose this host via UDA or use it for actual metadata.


The hosted Python Check also runs an isolated Chromium acceptance job. See the same browser acceptance guide for the optional local Playwright runner and its limitations.


Choose source scope to browse/search namespaces by system, instance, catalog, schema or module. Table search and new-object creation use the explicitly selected namespace; use All source namespaces to reset. The host-configured model and source layer remain fixed.


## V3 Databricks Designer — isolated development

The same synthetic host offers `/design/databricks` for direct source-to-warehouse projections, aliasing, preview/save and lineage inspection. See [warehouse projection guide](docs/V3_WAREHOUSE_PROJECTION.md). No registration in the live app; no physical Databricks writes.


Calculated field cards in the isolated Databricks Designer allow explicit ordered inputs, result type and documented expression alongside direct mappings. See [derived projection guide](docs/V3_DERIVED_PROJECTION.md). Expressions are not executed or SQL-validated.


The isolated Databricks Designer supports warehouse-to-warehouse projections using the upstream layer and namespace picker, with immediate lineage navigation between warehouse objects and Source Manager. See the derived projection guide. No physical database writes.


Choose Multiple upstream objects in the isolated Databricks Designer to assemble a mixed source/warehouse selection and map fields from several objects. No joins are inferred; see the derived projection guide.


## V3 Relationship Designer — isolated API development

The synthetic acceptance host also exposes `/design/relationships/api/session` and the protected source/warehouse relationship API. Editor and viewer use its existing temporary synthetic credentials; preview/commit requires editor permission and the QB-18 CSRF token. The API supports grouped manual predicates and explicit inherited, overridden or excluded decisions; it does not execute SQL or alter physical databases. See [QB-18 API contract](docs/screens/QB-18.md) and [browser acceptance guide](docs/V3_SOURCE_BROWSER_ACCEPTANCE.md). The graphical Relationship Designer and production registration are not available yet. Do not expose this disposable host through UDA or use real metadata.
