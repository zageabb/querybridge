import sqlite3
from uuid import uuid4

import pytest

from v3_metadata import (SQLiteMetadataRepository, StoreError, APPLICATION_ID,
                         DDL, SCHEMA_CHECKSUM, SCHEMA_VERSION, legacy_identity)
from scripts.v3_snapshot_preflight import proposal_id


def fixture_snapshot():
    def endpoint(table):
        return {"catalog": "demo", "schema_name": "raw", "table_name": table,
                "column_name": "ID"}
    return {"format": "querybridge-schema", "format_version": 1,
            "tables": [{"catalog": "demo", "schema_name": "raw", "table_name": name,
                        "application_name": "Group", "columns": [{"column_name": "ID"}]}
                       for name in ("A", "B")],
            "relationships": [{"left": endpoint("A"), "right": endpoint("B")}],
            "knowledge": []}


def setup(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "store.sqlite")
    model = repo.create_model("demo", actor="tester")
    return repo, model, str(uuid4())


def test_snapshot_reservations_reopen_and_idempotent(tmp_path):
    repo, model, dataset = setup(tmp_path)
    payload = fixture_snapshot()
    assert repo.reserve_snapshot(model, dataset, payload, actor="tester") == {
        "inserted": 5, "reused": 0, "materialized": False}
    first = repo.list_identity_reservations(model, dataset)
    assert len(first) == 5
    assert proposal_id(model, dataset, "table", ("demo", "raw", "A")) in {
        row["target_id"] for row in first}
    repo = SQLiteMetadataRepository(repo.path)
    payload["tables"].reverse()
    assert repo.reserve_snapshot(model, dataset, payload, actor="tester") == {
        "inserted": 0, "reused": 5, "materialized": False}
    assert first == repo.list_identity_reservations(model, dataset)
    assert repo.list_identity_reservations(model, dataset, after_id=first[0]["target_id"]) == first[1:]
    conn = sqlite3.connect(repo.path)
    try:
        assert conn.execute("SELECT count(*) FROM v3_object").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE action='reserve'").fetchone()[0] == 1
    finally:
        conn.close()


def test_sqlite_and_snapshot_datasets_do_not_merge(tmp_path):
    repo, model, dataset = setup(tmp_path)
    assert repo.reserve_legacy_rows(model, dataset, [("table", 1), ("column", 1)],
                                   actor="tester")["inserted"] == 2
    assert legacy_identity(model, dataset, "table", 1) in {
        row["target_id"] for row in repo.list_identity_reservations(model, dataset)}
    with pytest.raises(StoreError):
        repo.reserve_snapshot(model, dataset, fixture_snapshot(), actor="tester")
    other = str(uuid4())
    assert repo.reserve_snapshot(model, other, fixture_snapshot(), actor="tester")["inserted"] == 5
    assert repo.list_identity_reservations(str(uuid4()), dataset) == []


def test_invalid_preflight_and_duplicates_write_nothing(tmp_path):
    repo, model, dataset = setup(tmp_path)
    payload = fixture_snapshot()
    payload["relationships"][0]["right"]["column_name"] = "missing"
    with pytest.raises(StoreError):
        repo.reserve_snapshot(model, dataset, payload, actor="tester")
    with pytest.raises(StoreError):
        repo.reserve_legacy_rows(model, dataset, [("table", 1), ("table", 1)], actor="tester")
    assert repo.list_identity_reservations(model, dataset) == []
    assert repo.reserve_legacy_rows(model, dataset, [("table", 1)], actor="tester")["inserted"] == 1


def test_conflicting_persisted_id_rolls_back_entire_batch(tmp_path):
    repo, model, dataset = setup(tmp_path)
    repo.reserve_legacy_rows(model, dataset, [("table", 1)], actor="tester")
    with sqlite3.connect(repo.path) as conn:
        conn.execute("UPDATE v3_identity_reservation SET target_id=?", (str(uuid4()),))
    with pytest.raises(StoreError):
        repo.reserve_legacy_rows(model, dataset, [("table", 2), ("table", 1)], actor="tester")
    assert len(repo.list_identity_reservations(model, dataset)) == 1


def test_explicit_upgrade_keeps_v1_records_and_checksum(tmp_path):
    path = tmp_path / "v1.sqlite"
    model = str(uuid4())
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        for statement in DDL:
            conn.execute(statement)
        conn.execute("INSERT INTO v3_schema_migration VALUES (1,?,'fixture')", (SCHEMA_CHECKSUM,))
        conn.execute("INSERT INTO v3_model VALUES (?,'original',0)", (model,))
        conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
        conn.execute("PRAGMA user_version=1")
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(StoreError):
        SQLiteMetadataRepository(path)
    with pytest.raises(StoreError):
        SQLiteMetadataRepository.upgrade_from_v1(path)
    repo = SQLiteMetadataRepository.upgrade_from_v1(path, confirm_disposable_copy=True)
    assert repo.reserve_legacy_rows(model, str(uuid4()), [("table", 1)], actor="tester")["inserted"] == 1
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("SELECT checksum FROM v3_schema_migration WHERE version=1").fetchone()[0] == SCHEMA_CHECKSUM
        assert conn.execute("SELECT technical_key FROM v3_model WHERE id=?", (model,)).fetchone()[0] == "original"
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        conn.close()


def test_upgrade_rejects_non_v3_database(tmp_path):
    path = tmp_path / "legacy.sqlite"
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE qb_tables(id INTEGER)")
        conn.commit()
    finally:
        conn.close()
    before = path.read_bytes()
    with pytest.raises(StoreError):
        SQLiteMetadataRepository.upgrade_from_v1(path, confirm_disposable_copy=True)
    assert path.read_bytes() == before
