"""Synthetic legacy SQLite fixtures; no live QueryBridge database access."""
import json
import sqlite3

import pytest

from scripts.v3_baseline_inventory import inventory, main


def fixture(path):
    with sqlite3.connect(path) as conn:
        conn.executescript("""
        CREATE TABLE qb_tables (
            id INTEGER PRIMARY KEY, catalog TEXT, schema_name TEXT,
            table_name TEXT, application_name TEXT
        );
        CREATE TABLE qb_columns (
            id INTEGER PRIMARY KEY, table_id INTEGER REFERENCES qb_tables(id)
        );
        CREATE TABLE qb_relationships (
            id INTEGER PRIMARY KEY, left_table_id INTEGER, right_table_id INTEGER,
            left_column_id INTEGER, right_column_id INTEGER, source TEXT
        );
        CREATE TABLE qb_layer_objects (id INTEGER PRIMARY KEY, kind TEXT);
        CREATE TABLE qb_layer_lineage (
            id INTEGER PRIMARY KEY, source_column_id INTEGER, upstream_field_id INTEGER
        );
        CREATE TABLE qb_custom_private (secret TEXT);
        INSERT INTO qb_custom_private VALUES ('NEVER_PRINT_THIS');
        INSERT INTO qb_tables VALUES (1,NULL,NULL,'SYNTHETIC_ORDER','source-A');
        INSERT INTO qb_tables VALUES (2,'','','SYNTHETIC_ORDER','source-B');
        INSERT INTO qb_tables VALUES (3,'db','s','SYNTHETIC_OTHER',NULL);
        INSERT INTO qb_columns VALUES (1,1),(2,2);
        INSERT INTO qb_relationships VALUES (1,2,2,1,2,'auto');
        INSERT INTO qb_layer_objects VALUES (1,'databricks'),(2,'application');
        INSERT INTO qb_layer_lineage VALUES (1,1,NULL),(2,NULL,1);
        """)


def test_inventory_is_count_only_and_non_mutating(tmp_path):
    path = tmp_path / "metadata.sqlite"
    fixture(path)
    before = path.read_bytes()
    result = inventory(path)
    assert result["quick_check_ok"]
    assert result["foreign_key_violation_count"] == 0
    assert result["known_table_counts"]["qb_tables"] == 3
    assert result["known_table_counts"]["qb_layer_fields"] is None
    assert result["unknown_qb_table_count"] == 1
    risks = result["risks"]
    assert risks["unassigned_source_tables"] == 1
    assert risks["legacy_snapshot_identity_collision_groups"] == 1
    assert risks["legacy_snapshot_identity_collision_rows"] == 2
    assert risks["source_relationships_marked_auto"] == 1
    assert risks["relationship_column_owner_mismatches"] == 1
    assert risks["databricks_objects"] == risks["application_objects"] == 1
    assert risks["lineage_from_source"] == risks["lineage_from_upstream"] == 1
    assert not result["legacy_snapshot_includes_layer_metadata"]
    encoded = json.dumps(result)
    for value in ("SYNTHETIC_ORDER", "source-A", "NEVER_PRINT_THIS", "qb_custom_private"):
        assert value not in encoded
    assert before == path.read_bytes()


def test_missing_database_is_not_created(tmp_path):
    path = tmp_path / "missing.sqlite"
    with pytest.raises(FileNotFoundError):
        inventory(path)
    assert not path.exists()


def test_foreign_key_violation_and_cli(tmp_path, capsys):
    path = tmp_path / "broken.sqlite"
    fixture(path)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO qb_columns VALUES (3,999)")
    assert main([str(path)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["foreign_key_violation_count"] == 1
    assert result["known_table_counts"]["qb_columns"] == 3


def test_cli_refuses_invalid_database_without_path_disclosure(tmp_path, capsys):
    path = tmp_path / "private-name.sqlite"
    path.write_text("invalid")
    with pytest.raises(SystemExit) as error:
        main([str(path)])
    assert error.value.code == 2
    assert "private-name" not in capsys.readouterr().err
