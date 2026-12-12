import copy
import json
import sqlite3
from uuid import uuid4

import pytest

from scripts.v3_snapshot_rehearsal import (
    archive_snapshot, rehearsal, scope_plan,
)
from v3_metadata import (
    SQLiteMetadataRepository, StoreError, APPLICATION_ID, DDL, DDL2, DDL3,
    SCHEMA_CHECKSUM, SCHEMA_CHECKSUM_2, SCHEMA_CHECKSUM_3, SCHEMA_VERSION,
)


def snapshot():
    table = {
        "catalog": "example", "schema_name": "raw", "table_name": "A",
        "application_name": "Original label", "table_type": "MANAGED",
        "description": None, "raw_source": '{"example":"exact original string"}',
        "columns": [{"column_name": "ID", "data_type": "INT", "nullable": 1,
                     "ordinal_position": 1, "comment": "", "raw_json": '{"type":"int"}'}],
    }
    other = copy.deepcopy(table)
    other["table_name"] = "B"
    other["application_name"] = None
    def endpoint(name):
        return {"catalog": "example", "schema_name": "raw",
                "table_name": name, "column_name": "ID"}
    return {"format": "querybridge-schema", "format_version": 1,
            "tables": [table, other],
            "relationships": [{"left": endpoint("A"), "right": endpoint("B"),
                               "source": "manual", "notes": "Original evidence",
                               "confidence": 0.7}],
            "knowledge": [{"title": "Synthetic", "content": "Original knowledge"}]}


def defaults():
    return [{"catalog": "example", "schema_name": "raw", "system": "warehouse",
             "instance": "dev", "layer": "warehouse"}]


def override():
    return {**defaults()[0], "table_name": "B", "system": "local",
            "layer": "native"}


def test_mixed_table_scopes_and_archive_reconcile():
    result = rehearsal(snapshot(), defaults() + [override()])
    assert result["passed"]
    assert result["counts"]["resolved_table_scopes"] == 2
    assert result["checks"]["scope_matches"]
    assert result["checks"]["archive_inserted_once"]
    assert result["checks"]["archive_matches_complete_payload"]
    assert result["original_assignment_labels_archived"]
    assert result["relationship_provenance_archived"]
    assert result["knowledge_archived"]
    assert not result["full_payload_imported"]
    assert not result["original_raw_attributes_imported"]


def test_only_table_rules_can_cover_snapshot():
    first = {**defaults()[0], "table_name": "A"}
    result = scope_plan(snapshot(), [first, override()])
    assert result[("example", "raw", "A")][-1] == "warehouse"
    assert result[("example", "raw", "B")][-1] == "native"
    with pytest.raises(ValueError):
        scope_plan(snapshot(), [first])
    with pytest.raises(ValueError):
        scope_plan(snapshot(), [first, override(), override()])
    with pytest.raises(ValueError):
        scope_plan(snapshot(), defaults() + [{**override(), "table_name": "missing"}])


def test_archive_retains_exact_parsed_payload_and_rejects_changes(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "test.sqlite")
    model = repo.create_model("test", actor="tester")
    dataset = str(uuid4())
    payload = snapshot()
    scope = scope_plan(payload, defaults())
    repo.reserve_snapshot(model, dataset, payload, actor="tester")
    with repo._connection(read_only=False) as conn:
        assert archive_snapshot(conn, model, dataset, payload, scope)
        assert not archive_snapshot(conn, model, dataset, payload, scope)
    with repo._connection(read_only=True) as conn:
        row = conn.execute("SELECT payload_json,scope_json FROM v3_snapshot_archive").fetchone()
        assert json.loads(row[0]) == payload
        assert len(json.loads(row[1])) == 2
    changed = copy.deepcopy(payload)
    changed["tables"][0]["application_name"] = "Changed label"
    with pytest.raises(StoreError):
        with repo._connection(read_only=False) as conn:
            archive_snapshot(conn, model, dataset, changed, scope)
    with pytest.raises(StoreError):
        with repo._connection(read_only=False) as conn:
            archive_snapshot(conn, model, dataset, payload,
                             scope_plan(payload, defaults() + [override()]))
    with repo._connection(read_only=True) as conn:
        assert conn.execute("SELECT count(*) FROM v3_snapshot_archive").fetchone()[0] == 1


def test_upgrade_revision3_to4_preserves_existing_ledger(tmp_path):
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        for stmt in DDL + DDL2 + DDL3:
            conn.execute(stmt)
        expected = [(1, SCHEMA_CHECKSUM), (2, SCHEMA_CHECKSUM_2), (3, SCHEMA_CHECKSUM_3)]
        conn.executemany("INSERT INTO v3_schema_migration VALUES (?,?,'fixture')", expected)
        conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
        conn.execute("PRAGMA user_version=3")
    with pytest.raises(StoreError):
        SQLiteMetadataRepository.upgrade_from_v3(path)
    repo = SQLiteMetadataRepository.upgrade_from_v3(path, confirm_disposable_copy=True)
    with repo._connection(read_only=True) as conn:
        assert [tuple(r) for r in conn.execute(
            "SELECT version,checksum FROM v3_schema_migration WHERE version<4 ORDER BY version")] == expected
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert conn.execute("SELECT count(*) FROM v3_snapshot_archive").fetchone()[0] == 0
