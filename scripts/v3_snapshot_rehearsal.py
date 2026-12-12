"""Disposable V3 snapshot object/field rehearsal; never opens an existing database."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
from uuid import uuid4

from scripts.v3_snapshot_preflight import (
    inspect_snapshot, load_snapshot, table_key, proposal_id, rows,
)
from v3_metadata import (
    SQLiteMetadataRepository, StoreError, LAYERS, FIELD_ATTRIBUTES, field_values,
    field_record, key, timestamp,
)

KINDS = {"TABLE": "table", "MANAGED": "table", "EXTERNAL": "table", "VIEW": "view"}
SCOPE_KEYS = {"catalog", "schema_name", "system", "instance", "layer"}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"),
                      allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def scope_plan(payload, rules):
    """Resolve explicit defaults and optional exact table-specific overrides.

    Assignment labels are never used to infer physical ownership.
    Every table needs an explicit override or matching catalog/schema default.
    """
    report = inspect_snapshot(payload)
    if not report["structural_preflight_passed"]:
        raise StoreError("Snapshot structural preflight failed")
    defaults, overrides = {}, {}
    required = {table_key(t) for t in payload["tables"]}
    locations = {tk[:2] for tk in required}
    for rule in rows(rules):
        if (set(rule) not in (SCOPE_KEYS, SCOPE_KEYS | {"table_name"})
                or rule["layer"] not in LAYERS):
            raise ValueError("Invalid scope rule")
        location = (key(rule["catalog"], allow_empty=True),
                    key(rule["schema_name"], allow_empty=True))
        scope = (key(rule["system"]), key(rule["instance"]), rule["layer"])
        if "table_name" in rule:
            tk = (*location, key(rule["table_name"]))
            if tk not in required or tk in overrides:
                raise ValueError("Unknown or duplicate table override")
            overrides[tk] = scope
        else:
            if location not in locations or location in defaults:
                raise ValueError("Unknown or duplicate scope default")
            defaults[location] = scope
    resolved = {}
    for tk in sorted(required):
        if tk in overrides:
            resolved[tk] = overrides[tk]
        elif tk[:2] in defaults:
            resolved[tk] = defaults[tk[:2]]
        else:
            raise ValueError("Missing explicit scope for a table")
    return resolved


def object_kind(table):
    kind = table.get("table_type")
    if kind not in KINDS:
        raise ValueError("Unrecognized table type; explicit mapping needed")
    return KINDS[kind]


def column_values(column):
    nullable = column.get("nullable")
    if nullable is not None:
        if type(nullable) not in (bool, int) or nullable not in (0, 1):
            raise ValueError("Invalid legacy nullability")
        nullable = bool(nullable)
    ordinal = column.get("ordinal_position")
    if ordinal is None:
        ordinal = 0
    return field_values({
        "technical_key": column["column_name"], "display_name": None,
        "data_type": column.get("data_type"), "nullable": nullable,
        "ordinal_position": ordinal, "description": column.get("comment"),
        "expression": None,
    })


def expected_records(payload, model, dataset, namespaces):
    objects, fields = [], []
    for table in payload["tables"]:
        tk = table_key(table)
        identifier = proposal_id(model, dataset, "table", tk)
        objects.append({"id": identifier, "model_id": model,
                        "namespace_id": namespaces[tk], "technical_key": key(tk[2]),
                        "kind": object_kind(table), "revision": 0})
        for column in table["columns"]:
            fields.append({
                "id": proposal_id(model, dataset, "field", (*tk, column["column_name"])),
                "model_id": model, "object_id": identifier,
                **column_values(column), "revision": 0,
            })
    return sorted(objects, key=lambda r: r["id"]), sorted(fields, key=lambda r: r["id"])


def archive_snapshot(conn, model, dataset, payload, resolved_scope):
    """Store all parsed source attributes and resolved scope, with exact replay checks.

    Payload retains array order, JSON nulls and original string values; whitespace
    and object property order are not part of the canonical representation.
    """
    payload_json = canonical(payload)
    scope_json = canonical([[list(tk), list(scope)]
                            for tk, scope in sorted(resolved_scope.items())])
    payload_hash = hashlib.sha256(payload_json.encode()).hexdigest()
    scope_hash = hashlib.sha256(scope_json.encode()).hexdigest()
    existing = conn.execute(
        """SELECT payload_json,scope_json FROM v3_snapshot_archive
           WHERE model_id=? AND dataset_id=? AND payload_sha256=? AND scope_sha256=?""",
        (model, dataset, payload_hash, scope_hash)).fetchone()
    if existing is not None:
        if tuple(existing) != (payload_json, scope_json):
            raise StoreError("Archive content differs from digest")
        return False
    # A new source or scope version must not be silently mixed into the same
    # rehearsal dataset. Version management is a separate migration increment.
    if conn.execute("SELECT 1 FROM v3_snapshot_archive WHERE model_id=? AND dataset_id=?",
                    (model, dataset)).fetchone():
        raise StoreError("Dataset archive differs from existing rehearsal")
    conn.execute(
        """INSERT INTO v3_snapshot_archive
           (model_id,dataset_id,source_format,payload_sha256,payload_json,
            scope_sha256,scope_json,created_at) VALUES (?,?,'snapshot-key-v1',?,?,?,?,?)""",
        (model, dataset, payload_hash, payload_json, scope_hash, scope_json, timestamp()))
    return True


def materialize(repo, model, dataset, objects, fields, payload, resolved_scope):
    """Internal rehearsal adapter: verify reservations, insert or exactly reuse.

    All object/field mutations share a transaction. No overwrite of changed rows.
    Only invoked on the temporary V3 database created by rehearsal().
    """
    inserted = {"objects": 0, "fields": 0}
    reused = {"objects": 0, "fields": 0}
    with repo._connection(read_only=False) as conn:
        for table, records, entity_kind, label in (
            ("v3_object", objects, "table", "objects"),
            ("v3_field", fields, "field", "fields"),
        ):
            for row in records:
                reservation = conn.execute(
                    """SELECT entity_kind FROM v3_identity_reservation
                       WHERE model_id=? AND dataset_id=? AND source_format='snapshot-key-v1'
                         AND target_id=?""",
                    (model, dataset, row["id"])).fetchone()
                if reservation is None or reservation[0] != entity_kind:
                    raise StoreError("Missing or mismatched identity reservation")
                existing = conn.execute("SELECT * FROM " + table + " WHERE id=?",
                                        (row["id"],)).fetchone()
                if existing is not None:
                    actual = field_record(existing) if label == "fields" else dict(existing)
                    if actual != row:
                        raise StoreError("Existing target metadata differs from plan")
                    reused[label] += 1
                    continue
                # Fixed code-owned row shapes, not identifiers from the snapshot.
                columns = (("id", "model_id", "namespace_id", "technical_key", "kind", "revision")
                           if label == "objects" else
                           ("id", "model_id", "object_id", *FIELD_ATTRIBUTES, "revision"))
                conn.execute("INSERT INTO " + table + " (" + ",".join(columns)
                             + ") VALUES (" + ",".join("?" for _ in columns) + ")",
                             tuple(row[c] for c in columns))
                inserted[label] += 1
        archive_inserted = archive_snapshot(conn, model, dataset, payload, resolved_scope)
        if any(inserted.values()) or archive_inserted:
            repo._audit(conn, model, "legacy_dataset", dataset, "rehearse_materialize",
                        "snapshot-rehearsal", None, {**inserted, "archive": archive_inserted})
    return {"inserted": inserted, "reused": reused, "archive_inserted": archive_inserted}


def reconcile(repo, model, dataset, expected_objects, expected_fields,
              namespace_expectations, payload, resolved_scope):
    with repo._connection(read_only=True) as conn:
        objects = [dict(r) for r in conn.execute(
            "SELECT * FROM v3_object WHERE model_id=? ORDER BY id", (model,))]
        fields = [field_record(r) for r in conn.execute(
            "SELECT * FROM v3_field WHERE model_id=? ORDER BY id", (model,))]
        scopes = [tuple(r) for r in conn.execute(
            """SELECT n.id,s.technical_key,i.technical_key,n.layer,n.catalog,n.schema_name
               FROM v3_namespace n JOIN v3_instance i
                 ON i.model_id=n.model_id AND i.id=n.instance_id
               JOIN v3_system s ON s.model_id=i.model_id AND s.id=i.system_id
               WHERE n.model_id=? ORDER BY n.id""", (model,))]
        archive = conn.execute(
            """SELECT payload_json,payload_sha256,scope_json,scope_sha256
               FROM v3_snapshot_archive WHERE model_id=? AND dataset_id=?""",
            (model, dataset)).fetchall()
        expected_scope = [[list(tk), list(scope)] for tk, scope in sorted(resolved_scope.items())]
        archive_matches = len(archive) == 1 and tuple(archive[0]) == (
            canonical(payload), digest(payload), canonical(expected_scope), digest(expected_scope))
        checks = {
            "archive_matches_complete_payload": archive_matches,
            "objects_match": objects == expected_objects,
            "fields_match": fields == expected_fields,
            "scope_matches": scopes == sorted(namespace_expectations),
            "integrity": conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
            "foreign_keys": not conn.execute("PRAGMA foreign_key_check").fetchone(),
        }
        return checks, digest([objects, fields, scopes, [tuple(r) for r in archive]])


def rehearsal(payload, rules):
    scope = scope_plan(payload, rules)
    # Validate metadata before creating any temporary store.
    for table in payload["tables"]:
        object_kind(table)
        key(table_key(table)[2])
        for column in table["columns"]:
            column_values(column)
    original_hash = digest(payload)
    with tempfile.TemporaryDirectory(prefix="qb-v3-snapshot-") as root:
        repo = SQLiteMetadataRepository.create(Path(root) / "rehearsal.sqlite")
        model = repo.create_model("rehearsal", actor="snapshot-rehearsal")
        dataset = str(uuid4())
        systems, instances, namespaces, namespace_cache = {}, {}, {}, {}
        scope_expectations = []
        for tk, (system, instance, layer) in sorted(scope.items()):
            location = tk[:2]
            if system not in systems:
                systems[system] = repo.create_system(model, system, actor="snapshot-rehearsal")
            if (system, instance) not in instances:
                instances[(system, instance)] = repo.create_instance(
                    model, systems[system], instance, actor="snapshot-rehearsal")
            namespace_key = (system, instance, layer, *location)
            if namespace_key not in namespace_cache:
                ns = repo.create_namespace(model, instances[(system, instance)], layer,
                                           catalog=location[0], schema_name=location[1],
                                           actor="snapshot-rehearsal")
                namespace_cache[namespace_key] = ns
                scope_expectations.append((ns, system, instance, layer, *location))
            namespaces[tk] = namespace_cache[namespace_key]
        reservation = repo.reserve_snapshot(model, dataset, payload, actor="snapshot-rehearsal")
        objects, fields = expected_records(payload, model, dataset, namespaces)
        first = materialize(repo, model, dataset, objects, fields, payload, scope)
        checks, first_hash = reconcile(repo, model, dataset, objects, fields, scope_expectations, payload, scope)
        repo = SQLiteMetadataRepository(repo.path)
        repeat_reservation = repo.reserve_snapshot(model, dataset, payload, actor="snapshot-rehearsal")
        second = materialize(repo, model, dataset, objects, fields, payload, scope)
        second_checks, second_hash = reconcile(repo, model, dataset, objects, fields, scope_expectations, payload, scope)
        checks.update({
            "first_insert_counts": first["inserted"] == {"objects": len(objects), "fields": len(fields)},
            "archive_inserted_once": first["archive_inserted"] and not second["archive_inserted"],
            "repeat_no_inserts": second["inserted"] == {"objects": 0, "fields": 0},
            "repeat_reuses_all": second["reused"] == {"objects": len(objects), "fields": len(fields)},
            "repeat_reservations_unchanged": repeat_reservation["inserted"] == 0
                and repeat_reservation["reused"] == reservation["inserted"],
            "repeat_reconciles": all(second_checks.values()) and first_hash == second_hash,
            "input_unchanged": digest(payload) == original_hash,
        })
        return {
            "format": "querybridge-v3-disposable-snapshot-rehearsal", "version": 2,
            "counts": {"objects": len(objects), "fields": len(fields),
                       "relationships_reserved_only": len(payload.get("relationships", [])),
                       "knowledge_not_imported": len(payload.get("knowledge", [])),
                       "scope_rules": len(rules), "resolved_table_scopes": len(scope),
                       "archived_snapshots": 1},
            "checks": checks, "passed": all(checks.values()),
            "materialized_in_disposable_store_only": True,
            "full_payload_imported": False, "migration_authorized": False,
            "original_assignment_labels_imported": False,
            "original_raw_attributes_imported": False,
            "complete_parsed_payload_archived": checks["archive_matches_complete_payload"],
            "original_assignment_labels_archived": checks["archive_matches_complete_payload"],
            "raw_attributes_archived": checks["archive_matches_complete_payload"],
            "relationship_provenance_archived": checks["archive_matches_complete_payload"],
            "knowledge_archived": checks["archive_matches_complete_payload"],
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("scope_plan", type=Path,
                        help="Private JSON array of explicit catalog/schema scope rules")
    args = parser.parse_args(argv)
    try:
        result = rehearsal(load_snapshot(args.snapshot), load_snapshot(args.scope_plan))
    except (OSError, ValueError, TypeError, KeyError, StoreError, sqlite3.Error,
            OverflowError, RecursionError) as exc:
        print(json.dumps({"passed": False, "error": type(exc).__name__}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
