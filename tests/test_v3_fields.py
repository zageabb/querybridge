import sqlite3
from uuid import uuid4

import pytest

from v3_metadata import (SQLiteMetadataRepository, StoreError, StaleRevision,
                         APPLICATION_ID, DDL, DDL2, SCHEMA_CHECKSUM,
                         SCHEMA_CHECKSUM_2, SCHEMA_VERSION)


def setup(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "v3.sqlite")
    model = repo.create_model("demo", actor="tester")
    system = repo.create_system(model, "source", actor="tester")
    instance = repo.create_instance(model, system, "dev", actor="tester")
    ns = repo.create_namespace(model, instance, "warehouse", actor="tester")
    obj = repo.create_object(model, ns, "Example", "table", actor="tester")
    return repo, model, obj


def test_fields_preserve_metadata_and_unknown_nullability(tmp_path):
    repo, model, obj = setup(tmp_path)
    f = repo.create_field(model, obj.id, "Amount", actor="tester",
                          display_name="Total amount", data_type="DECIMAL(18, 2)",
                          nullable=False, ordinal_position=2,
                          description="Example amount", expression="a + b")
    unknown = repo.create_field(model, obj.id, "Other", actor="tester")
    reopened = SQLiteMetadataRepository(repo.path)
    assert reopened.get_field(model, f.id) == f
    assert reopened.get_field(model, f.id).nullable is False
    assert reopened.get_field(model, unknown.id).nullable is None
    assert f.expression == "a + b"
    assert f.display_name != f.technical_key


def test_field_names_scoped_to_object_and_model(tmp_path):
    repo, model, obj = setup(tmp_path)
    other = repo.create_object(model, obj.namespace_id, "Other", "table", actor="tester")
    first = repo.create_field(model, obj.id, "ID", actor="tester")
    second = repo.create_field(model, other.id, "ID", actor="tester")
    lower = repo.create_field(model, obj.id, "id", actor="tester")
    assert len({first.id, second.id, lower.id}) == 3
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_field(model, obj.id, "ID", actor="tester")
    foreign = repo.create_model("other", actor="tester")
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_field(foreign, obj.id, "ID", actor="tester")
    assert repo.get_field(foreign, first.id) is None
    assert repo.list_fields(foreign, obj.id) == []


def test_ordered_cursor_pagination(tmp_path):
    repo, model, obj = setup(tmp_path)
    created = [repo.create_field(model, obj.id, name, ordinal_position=pos, actor="tester")
               for name, pos in (("C", 3), ("A", 1), ("B", 1), ("Unknown", 0))]
    expected = sorted(created, key=lambda f: (f.ordinal_position, f.id))
    first = repo.list_fields(model, obj.id, limit=2)
    cursor = (first[-1].ordinal_position, first[-1].id)
    assert first + repo.list_fields(model, obj.id, after=cursor) == expected
    with pytest.raises(ValueError):
        repo.list_fields(model, obj.id, limit=201)


def test_update_keeps_uuid_and_rejects_stale(tmp_path):
    repo, model, obj = setup(tmp_path)
    f = repo.create_field(model, obj.id, "ID", actor="tester")
    updated = repo.update_field(model, f.id, expected_revision=0, actor="tester",
                                changes={"technical_key": "OrderID", "display_name": "Order ID",
                                         "nullable": True, "ordinal_position": 5})
    assert updated.id == f.id and updated.object_id == obj.id and updated.revision == 1
    assert updated.nullable is True and updated.technical_key == "OrderID"
    with pytest.raises(StaleRevision):
        repo.update_field(model, f.id, expected_revision=0, actor="tester",
                          changes={"description": "stale"})
    assert repo.update_field(model, f.id, expected_revision=1, actor="tester",
                             changes={"display_name": "Order ID"}) == updated
    with sqlite3.connect(repo.path) as conn:
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE entity_type='field' AND action='update'").fetchone()[0] == 1


def test_invalid_edit_and_collision_rollback(tmp_path):
    repo, model, obj = setup(tmp_path)
    a = repo.create_field(model, obj.id, "A", actor="tester")
    repo.create_field(model, obj.id, "B", actor="tester")
    for changes in ({"nullable": 1}, {"ordinal_position": -1},
                    {"object_id": str(uuid4())}, {"technical_key": " "},
                    {"description": "bad\x00text"}):
        with pytest.raises(ValueError):
            repo.update_field(model, a.id, expected_revision=0, actor="tester", changes=changes)
    with pytest.raises(sqlite3.IntegrityError):
        repo.update_field(model, a.id, expected_revision=0, actor="tester",
                          changes={"technical_key": "B"})
    with pytest.raises(ValueError):
        repo.update_field(model, a.id, expected_revision=0, actor="",
                          changes={"description": "not committed"})
    assert repo.get_field(model, a.id) == a
    with sqlite3.connect(repo.path) as conn:
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE entity_type='field' AND action='update'").fetchone()[0] == 0


def test_upgrade_v2_keeps_reservations_and_original_checksums(tmp_path):
    path = tmp_path / "v2.sqlite"
    model, dataset, target = (str(uuid4()) for _ in range(3))
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        for stmt in DDL + DDL2:
            conn.execute(stmt)
        conn.executemany("INSERT INTO v3_schema_migration VALUES (?,?,'fixture')",
                         [(1, SCHEMA_CHECKSUM), (2, SCHEMA_CHECKSUM_2)])
        conn.execute("INSERT INTO v3_model VALUES (?,'original',0)", (model,))
        conn.execute("INSERT INTO v3_legacy_dataset VALUES (?,?,'sqlite-row-v1','fixture')",
                     (model, dataset))
        conn.execute("INSERT INTO v3_identity_reservation VALUES (?,?,'sqlite-row-v1','column','1',?,'fixture')",
                     (model, dataset, target))
        conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
        conn.execute("PRAGMA user_version=2")
    with pytest.raises(StoreError):
        SQLiteMetadataRepository(path)
    with pytest.raises(StoreError):
        SQLiteMetadataRepository.upgrade_from_v2(path)
    repo = SQLiteMetadataRepository.upgrade_from_v2(path, confirm_disposable_copy=True)
    assert repo.list_identity_reservations(model, dataset)[0]["target_id"] == target
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT version,checksum FROM v3_schema_migration WHERE version<3 ORDER BY version").fetchall() == [(1, SCHEMA_CHECKSUM), (2, SCHEMA_CHECKSUM_2)]
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()


def test_upgrade_rolls_back_if_field_table_already_exists(tmp_path):
    path = tmp_path / "conflict.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        for stmt in DDL + DDL2:
            conn.execute(stmt)
        conn.executemany("INSERT INTO v3_schema_migration VALUES (?,?,'fixture')",
                         [(1, SCHEMA_CHECKSUM), (2, SCHEMA_CHECKSUM_2)])
        conn.execute("CREATE TABLE v3_field (unexpected TEXT)")
        conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
        conn.execute("PRAGMA user_version=2")
    with pytest.raises(sqlite3.OperationalError):
        SQLiteMetadataRepository.upgrade_from_v2(path, confirm_disposable_copy=True)
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM v3_schema_migration").fetchone()[0] == 2
