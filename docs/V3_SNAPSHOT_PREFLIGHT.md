# V3-002 — Format-1 snapshot migration preflight

Status: IN PROGRESS. This is a read-only structural preview, not a migration or full legacy inventory. The format-1 JSON serializer contains tables, columns, relationships and knowledge, not the full layered metadata, saved queries, settings or histories. A full SQLite backup and recovery on a protected copy remain required for actual legacy migration/cutover.

Run locally against an owner-protected export:

```bash
python3 -B -m scripts.v3_snapshot_preflight /absolute/path/to/export.querybridge.json
```

The output contains counts only, never private table names, assignment labels, field names, knowledge contents or join details. Checks normalized legacy keys (NULL catalog/schema becomes empty), duplicates, relationship endpoint existence and ambiguity, directed duplicate edges, unknown sections; counts self/reverse edges, missing assignments and null namespace components for review. Exit 0 = structural checks pass, 1 = blocking issues, 2 = malformed or unavailable input. This does not validate all metadata attributes or relationship semantics; preserve original payload, do not repair automatically.

Format-1 exports have no persistent legacy integer IDs. Optional --model-id and --dataset-id accept operator-assigned canonical UUIDs and generate a deterministic UUID5 proposal digest from normalized table keys, field keys and directed endpoint pairs. These IDs are separate from SQLite legacy row-ID proposals, are not persisted or materialized, and are not proof of continuity across renamed legacy keys or between unrelated exports. Keep the same dataset and model scope when repeating a preview. Do not use array positions, filename or generated_at as identity. Knowledge is counted only. Unknown sections block the identity plan. The next migration step must persist reviewed identity mappings, reconcile actual target entities and decide how snapshot identity and legacy SQLite identity correspond; never conflate them.

Application_name is an assignment label, not proof of a physical source system or a V3 layer. Preserve exact original values, require an explicit scope/instance/namespace assignment plan; do not split shared warehouse objects or classify application-native objects from names. Preserve all relationship provenance/notes, do not elevate candidates to verified joins, and do not infer new joins. Field names, data types, raw descriptions and knowledge content must be preserved during future import. This preflight does not write either source or V3 database. Tests use fictional fixtures only; actual business exports must never be committed to public GitHub or sent to CI.

Dependencies: V3-002 foundation PR #31 merged afbb5e92ae60324788f1e2827fd659df9d1fa4f8. No UI/service change, new runtime dependency, live DB access, persistent mapping or tag.
