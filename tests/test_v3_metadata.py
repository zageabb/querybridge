import sqlite3
from uuid import uuid4

import pytest

from v3_metadata import (
    SQLiteMetadataRepository, StaleRevision, StoreError, legacy_identity,
    APPLICATION_ID, SCHEMA_VERSION,
)


def setup_namespace(repo, model, system_key="SAP", *, layer="source"):
    system = repo.create_system(model, system_key, actor="tester")
    instance = repo.create_instance(model, system, "development", actor="tester")
    return repo.create_namespace(model, instance, layer, catalog="CAT",
                                 schema_name="SCHEMA", actor="tester")


def test_isolated_initialization_and_reopen(tmp_path):
    path = tmp_path / "v3.sqlite"
    repo = SQLiteMetadataRepository.create(path)
    model = repo.create_model("demo", actor="tester")
    ns = setup_namespace(repo, model)
    obj = repo.create_object(model, ns, "ORDERS", "table", actor="tester")
    assert SQLiteMetadataRepository(path).get_object(model, obj.id) == obj
    with pytest.raises(FileExistsError):
        SQLiteMetadataRepository.create(path)
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("SELECT count(*) FROM v3_schema_migration").fetchone()[0] == SCHEMA_VERSION
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        conn.close()


def test_same_names_are_distinct_by_scope_and_case(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "v3.sqlite")
    model = repo.create_model("demo", actor="tester")
    a = setup_namespace(repo, model, "SAP_A")
    b = setup_namespace(repo, model, "SAP_B")
    one = repo.create_object(model, a, "ORDERS", "table", actor="tester")
    two = repo.create_object(model, b, "ORDERS", "table", actor="tester")
    lower = repo.create_object(model, a, "orders", "table", actor="tester")
    assert len({one.id, two.id, lower.id}) == 3
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_object(model, a, "ORDERS", "view", actor="tester")
    rows = repo.list_objects(model, a, limit=1)
    assert len(rows) == 1
    assert len(repo.list_objects(model, a, after_id=rows[0].id)) == 1


def test_cross_model_parent_rejected_and_read_is_scoped(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "v3.sqlite")
    a = repo.create_model("A", actor="tester")
    b = repo.create_model("B", actor="tester")
    ns = setup_namespace(repo, a)
    obj = repo.create_object(a, ns, "ORDERS", "table", actor="tester")
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_object(b, ns, "ORDERS", "table", actor="tester")
    assert repo.get_object(b, obj.id) is None
    assert repo.list_objects(b, ns) == []


def test_rename_preserves_id_rejects_stale_and_audits_atomically(tmp_path):
    path = tmp_path / "v3.sqlite"
    repo = SQLiteMetadataRepository.create(path)
    model = repo.create_model("demo", actor="tester")
    ns = setup_namespace(repo, model)
    obj = repo.create_object(model, ns, "OLD", "table", actor="tester")
    new = repo.rename_object(model, obj.id, "NEW", expected_revision=0, actor="tester")
    assert new.id == obj.id and new.revision == 1
    with pytest.raises(StaleRevision):
        repo.rename_object(model, obj.id, "STALE", expected_revision=0, actor="tester")
    with pytest.raises(ValueError):
        repo.rename_object(model, obj.id, "INVALID", expected_revision=1, actor="")
    assert repo.get_object(model, obj.id) == new
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE action='rename'").fetchone()[0] == 1
    finally:
        conn.close()


def test_legacy_database_and_unknown_version_refused(tmp_path):
    path = tmp_path / "legacy.sqlite"
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE qb_tables(id INTEGER PRIMARY KEY)")
        conn.commit()
    finally:
        conn.close()
    before = path.read_bytes()
    with pytest.raises(StoreError):
        SQLiteMetadataRepository(path)
    with pytest.raises(FileExistsError):
        SQLiteMetadataRepository.create(path)
    assert path.read_bytes() == before
    v3 = tmp_path / "v3.sqlite"
    SQLiteMetadataRepository.create(v3)
    conn = sqlite3.connect(v3)
    try:
        conn.execute("PRAGMA user_version=999")
    finally:
        conn.close()
    with pytest.raises(StoreError):
        SQLiteMetadataRepository(v3)


def test_legacy_identity_is_stable_and_scoped():
    model, other_model, dataset, other_dataset = (str(uuid4()) for _ in range(4))
    value = legacy_identity(model, dataset, "table", 1)
    assert legacy_identity(model, dataset, "table", 1) == value
    assert len({value, legacy_identity(model, other_dataset, "table", 1),
                legacy_identity(other_model, dataset, "table", 1),
                legacy_identity(model, dataset, "column", 1),
                legacy_identity(model, dataset, "table", 2)}) == 5
    with pytest.raises(ValueError):
        legacy_identity(model, dataset, "table", True)


def test_native_and_source_namespace_are_distinct(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "v3.sqlite")
    model = repo.create_model("demo", actor="tester")
    system = repo.create_system(model, "application", actor="tester")
    instance = repo.create_instance(model, system, "dev", actor="tester")
    source = repo.create_namespace(model, instance, "source", actor="tester")
    native = repo.create_namespace(model, instance, "native", actor="tester")
    unknown = repo.create_namespace(model, instance, "source", assignment="unassigned", actor="tester")
    assert len({source, native, unknown}) == 3
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_namespace(model, instance, "native", actor="tester")
