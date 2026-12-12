"""Read-only format-1 snapshot preflight. Never imports app or opens a database."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid5

MAX_BYTES = 64 * 1024 * 1024
KNOWN_SECTIONS = frozenset(("format", "format_version", "generated_at", "tables",
                            "relationships", "knowledge", "snapshot_name",
                            "description", "saved_at"))


def unique_keys(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("Duplicate JSON property")
        result[k] = v
    return result


def reject_constant(_):
    raise ValueError("Non-finite JSON number")


def load_snapshot(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Snapshot exceeds preflight size limit")
    return json.loads(raw, object_pairs_hook=unique_keys, parse_constant=reject_constant)


def record(value):
    if not isinstance(value, dict):
        raise ValueError("Expected JSON object")
    return value


def rows(value):
    if not isinstance(value, list):
        raise ValueError("Expected JSON array")
    return [record(item) for item in value]


def text(value, *, required=False):
    if value is None and not required:
        return ""
    if not isinstance(value, str) or "\x00" in value or (required and not value.strip()):
        raise ValueError("Invalid identifier")
    return value


def table_key(row):
    # Format 1 resolves references WITHOUT application_name. Detect ambiguity
    # rather than reproducing the old last-record-wins restore behavior.
    return (text(row.get("catalog")), text(row.get("schema_name")),
            text(row.get("table_name"), required=True))


def field_key(row):
    return (*table_key(row), text(row.get("column_name"), required=True))


def proposal_id(model_id, dataset_id, kind, identity):
    # JSON snapshots have no integer legacy IDs. Separate namespace from
    # legacy SQLite row identity; never equate the two automatically.
    if str(UUID(model_id)) != model_id or str(UUID(dataset_id)) != dataset_id:
        raise ValueError("Canonical model and dataset UUIDs required")
    if kind not in ("table", "field", "relationship"):
        raise ValueError("Unsupported snapshot entity")
    return str(uuid5(UUID(model_id), json.dumps(
        ["querybridge-snapshot-v1", dataset_id, kind, identity],
        ensure_ascii=True, separators=(",", ":")
    )))


def inspect_snapshot(payload, *, model_id=None, dataset_id=None):
    payload = record(payload)
    if (payload.get("format") != "querybridge-schema"
            or type(payload.get("format_version")) is not int
            or payload["format_version"] != 1):
        raise ValueError("Unsupported snapshot format")
    if (model_id is None) != (dataset_id is None):
        raise ValueError("Specify both identity scopes or neither")
    if model_id is not None:
        # Validate even an empty snapshot's scopes.
        proposal_id(model_id, dataset_id, "table", [])
    tables = rows(payload["tables"])
    relationships = rows(payload.get("relationships", []))
    knowledge = rows(payload.get("knowledge", []))
    table_counts, field_counts, relationship_counts = Counter(), Counter(), Counter()
    labels = set()
    locations = set()
    missing_assignments = 0
    null_namespace_components = 0
    for table in tables:
        tk = table_key(table)
        table_counts[tk] += 1
        locations.add(tk[:2])
        label = text(table.get("application_name"))
        if label.strip():
            labels.add(label)
        else:
            missing_assignments += 1
        null_namespace_components += sum(table.get(k) is None for k in ("catalog", "schema_name"))
        for column in rows(table["columns"]):
            fk = (*tk, text(column.get("column_name"), required=True))
            field_counts[fk] += 1
    missing = ambiguous = self_links = reverse_pairs = 0
    for rel in relationships:
        left, right = field_key(record(rel["left"])), field_key(record(rel["right"]))
        relationship_counts[(left, right)] += 1
        missing += (field_counts[left] == 0) + (field_counts[right] == 0)
        ambiguous += (field_counts[left] > 1) + (field_counts[right] > 1)
        self_links += left == right
    reverse_pairs = sum(1 for left, right in relationship_counts
                        if left < right and (right, left) in relationship_counts)
    risks = {
        "duplicate_table_identities": sum(n - 1 for n in table_counts.values()),
        "duplicate_field_identities": sum(n - 1 for n in field_counts.values()),
        "duplicate_directed_relationships": sum(n - 1 for n in relationship_counts.values()),
        "missing_relationship_endpoints": missing,
        "ambiguous_relationship_endpoints": ambiguous,
        "self_relationships": self_links,
        "reverse_relationship_pairs": reverse_pairs,
        "unassigned_tables": missing_assignments,
        "null_namespace_components": null_namespace_components,
        "unknown_top_level_sections": len(set(payload) - KNOWN_SECTIONS),
    }
    # Unassigned labels, self/reverse joins, and null namespace components
    # require review, not a fabricated repair or deletion. Unknown sections
    # block planning rather than silently dropping potentially useful data.
    blocking = ("duplicate_table_identities", "duplicate_field_identities",
                "duplicate_directed_relationships", "missing_relationship_endpoints",
                "ambiguous_relationship_endpoints", "unknown_top_level_sections")
    passed = not any(risks[k] for k in blocking)
    identity_plan = None
    if passed and model_id is not None:
        proposals = [
            (kind, proposal_id(model_id, dataset_id, kind, identity))
            for kind, keys in (("table", table_counts), ("field", field_counts),
                               ("relationship", relationship_counts))
            for identity in keys
        ]
        ids = {identifier for _, identifier in proposals}
        if len(ids) != len(proposals):
            raise ValueError("Proposed identity collision")
        # Digest only. No business identifiers, labels, descriptions, raw
        # column details or join predicates leave the protected workspace.
        digest = hashlib.sha256(json.dumps(sorted(proposals),
                                          separators=(",", ":")).encode()).hexdigest()
        identity_plan = {"count": len(proposals), "sha256": digest,
                         "persisted": False, "materialized": False}
    return {
        "format": "querybridge-v3-snapshot-preflight", "version": 1,
        "snapshot_format_version": 1,
        "counts": {"tables": len(tables), "fields": sum(field_counts.values()),
                   "relationships": len(relationships), "knowledge": len(knowledge),
                   "assignment_labels": len(labels), "catalog_schema_pairs": len(locations)},
        "risks": risks, "identity_plan": identity_plan,
        "structural_preflight_passed": passed,
        "requires_scope_review": True,
        "full_database_backup": False, "migration_authorized": False,
        "layered_metadata_available": False,
        "complete_payload_validation_performed": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--model-id")
    parser.add_argument("--dataset-id")
    args = parser.parse_args(argv)
    try:
        result = inspect_snapshot(load_snapshot(args.snapshot),
                                  model_id=args.model_id, dataset_id=args.dataset_id)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        # Never include file paths, raw values or private metadata in errors.
        print(json.dumps({"structural_preflight_passed": False,
                          "error": type(exc).__name__}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["structural_preflight_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
