# V3-002 — Disposable snapshot object and field rehearsal

Status: IN PROGRESS. After PR #34, this tool exercises reserved-ID materialization and exact read-back for the object/field subset of format-1 JSON. It creates a private temporary V3 store, requires explicit catalog/schema scope rules, imports tables/views and canonical field attributes, checks exact values and scopes, repeats reservations and inserts without duplicating entities, checks integrity/FKs and removes the temporary store. No existing database path is accepted. No production cutover or full snapshot import.

Create a private JSON scope plan (fictional example):
```json
[{"catalog":"demo","schema_name":"raw","system":"warehouse","instance":"demo","layer":"warehouse"}]
```
Run:
```bash
python3 -B -m scripts.v3_snapshot_rehearsal /protected/export.json /protected/scope.json
```
Exactly one rule per normalized catalog/schema pair; no guessing from application_name. Scope applies to the whole pair in this increment; mixed ownership inside a pair requires a later per-table mapping. Use source, warehouse, consumption, native or interface only when confirmed. Object types TABLE/MANAGED/EXTERNAL map to table, VIEW to view; any other type fails. Legacy nullable 0/1/NULL maps to false/true/unknown; absent ordinal is 0, comments become descriptions. Other raw table and column attributes, original assignment labels, knowledge and relationship provenance remain in the original snapshot; relationship identities are reserved but no actual joins imported. The output deliberately marks these limitations. The source snapshot must be retained unchanged. No guessed joins or scope assignments. No reusable permanent dataset is created; rerun UUID consistency tested within the same temporary model/dataset, not across separate rehearsal executions. Count-only output; no business values sent to CI. Exit 0 checks passed, 1 reconciliation failed, 2 setup/validation error. This is not a live migration or a substitute for a complete legacy DB backup. Next: persisted explicit scope mapping, original payload/provenance preservation, relationship/knowledge repositories and protected legacy migration dry-run. Six fictional-fixture tests; exact-head CI required.
