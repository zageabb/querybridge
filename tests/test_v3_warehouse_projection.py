import copy
import sqlite3
from unittest.mock import patch
from uuid import uuid4

import pytest

from v3_authoring import AuthoringDenied, WarehouseProjection
from v3_metadata import (
    APPLICATION_ID, MIGRATIONS, SCHEMA_VERSION, SQLiteMetadataRepository,
    StaleRevision, StoreError,
)


@pytest.fixture
def ctx(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "v3.sqlite")
    model = repo.create_model("Example", actor="setup")
    other = repo.create_model("Other", actor="setup")
    system = repo.create_system(model, "ERP", actor="setup")
    instance = repo.create_instance(model, system, "Dev", actor="setup")
    source = repo.create_namespace(model, instance, "source", catalog="erp", actor="setup")
    warehouse = repo.create_namespace(model, instance, "warehouse", catalog="curated", actor="setup")
    unassigned = repo.create_namespace(model, instance, "warehouse", assignment="unassigned", actor="setup")
    obj, fields = repo.create_dictionary_object(model, source, "source", "ORDERS", "table",
        [{"technical_key": "ID", "data_type": "STRING", "nullable": False, "ordinal_position": 5},
         {"technical_key": "AMOUNT", "data_type": "DECIMAL(18,2)", "description": "Amount",
          "nullable": None, "ordinal_position": 9}], actor="setup")
    other_source = repo.create_object(model, source, "OTHER", "table", actor="setup")
    wrong_field = repo.create_field(model, other_source.id, "ID", actor="setup")
    grants = {("editor", model, "source", "read"), ("editor", model, "warehouse", "read"),
              ("editor", model, "warehouse", "write"), ("viewer", model, "source", "read"),
              ("viewer", model, "warehouse", "read")}
    service = WarehouseProjection(repo, authorize=lambda *args: args in grants)
    args = {"actor": "editor", "model_id": model, "namespace_id": warehouse,
            "technical_key": "ORDER_SUMMARY", "kind": "view", "source_object_id": obj.id,
            "expected_source_revision": 0, "selections": [
                {"source_field_id": fields[0].id, "expected_revision": 0, "technical_key": "ORDER_KEY"},
                {"source_field_id": fields[1].id, "expected_revision": 0, "technical_key": "NET_VALUE"}]}
    return repo, model, other, source, warehouse, unassigned, obj, fields, wrong_field, grants, service, args


def test_projection_preview_commit_reopen_and_independent_aliases(ctx):
    repo, model, _, _, warehouse, _, obj, fields, _, _, service, args = ctx
    preview = service.preview(**args)
    assert repo.list_objects(model, warehouse) == []
    assert preview["plan"]["fields"][0]["destination"]["technical_key"] == "ORDER_KEY"
    saved = service.commit(**args, preview_digest=preview["preview_digest"])
    target = saved["object"]["id"]
    assert target != obj.id
    assert [f["ordinal_position"] for f in saved["fields"]] == [1, 2]
    assert saved["fields"][0]["nullable"] is False
    assert saved["fields"][1]["nullable"] is None
    assert saved["fields"][1]["description"] == "Amount"
    assert [repo.get_field(model, f.id) for f in fields] == fields
    reopened = SQLiteMetadataRepository(repo.path)
    links = reopened.list_direct_lineage(model, target, limit=1)
    links += reopened.list_direct_lineage(model, target, after_id=links[0]["id"])
    assert {x["source_field_id"] for x in links} == {f.id for f in fields}
    assert {x["target_name"] for x in links} == {"ORDER_KEY", "NET_VALUE"}
    assert {x["source_revision"] for x in links} == {0}
    assert service.lineage(actor="viewer", model_id=model, target_object_id=target) == links
    with sqlite3.connect(repo.path) as conn:
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE actor='editor'").fetchone()[0] == 5
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()


def test_reuse_source_in_separate_warehouse_objects_and_source_rename(ctx):
    repo, model, _, _, _, _, _, fields, _, _, service, args = ctx
    first = service.commit(**args, preview_digest=service.preview(**args)["preview_digest"])
    second_args = {**args, "technical_key": "SECOND"}
    second = service.commit(**second_args, preview_digest=service.preview(**second_args)["preview_digest"])
    assert first["fields"][0]["id"] != second["fields"][0]["id"]
    repo.update_field(model, fields[0].id, expected_revision=0, actor="setup",
                      changes={"technical_key": "RENAMED_ID"})
    rows = repo.list_direct_lineage(model, first["object"]["id"])
    row = next(x for x in rows if x["source_field_id"] == fields[0].id)
    assert row["source_name"] == "RENAMED_ID" and row["target_name"] == "ORDER_KEY"
    assert row["source_revision"] == 0 and row["current_source_revision"] == 1


def test_stale_and_changed_preview_refused(ctx):
    repo, model, _, _, warehouse, _, obj, fields, _, _, service, args = ctx
    preview = service.preview(**args)
    with pytest.raises(StaleRevision):
        service.commit(**{**args, "technical_key": "DIFFERENT"},
                       preview_digest=preview["preview_digest"])
    repo.update_field(model, fields[0].id, expected_revision=0, actor="setup",
                      changes={"description": "Concurrent source change"})
    with pytest.raises(StaleRevision):
        service.commit(**args, preview_digest=preview["preview_digest"])
    new_args = copy.deepcopy(args)
    new_args["selections"][0]["expected_revision"] = 1
    preview = service.preview(**new_args)
    repo.rename_object(model, obj.id, "ORDERS_NEW", expected_revision=0, actor="setup")
    with pytest.raises(StaleRevision):
        service.commit(**new_args, preview_digest=preview["preview_digest"])
    assert repo.list_objects(model, warehouse) == []


def test_scope_selection_and_duplicate_validation(ctx):
    repo, model, other, source, warehouse, unassigned, obj, fields, wrong_field, grants, service, args = ctx
    for ns in (source, unassigned, str(uuid4())):
        with pytest.raises(StoreError):
            service.preview(**{**args, "namespace_id": ns})
    bad = copy.deepcopy(args)
    bad["selections"][0]["source_field_id"] = wrong_field.id
    with pytest.raises(StoreError):
        service.preview(**bad)
    for selection in ([], args["selections"] * 2,
                      [args["selections"][0], {**args["selections"][1], "technical_key": "ORDER_KEY"}],
                      [{**args["selections"][0], "expected_revision": True}]):
        with pytest.raises(ValueError):
            service.preview(**{**args, "selections": selection})
    warehouse_source = repo.create_object(model, warehouse, "UPSTREAM_WAREHOUSE", "table", actor="setup")
    with pytest.raises(StoreError):
        service.preview(**{**args, "source_object_id": warehouse_source.id})
    grants.update({("editor", other, "source", "read"), ("editor", other, "warehouse", "read"),
                   ("editor", other, "warehouse", "write")})
    with pytest.raises(StoreError):
        service.preview(**{**args, "model_id": other})
    assert repo.list_direct_lineage(other, obj.id) == []


def test_permissions_checked_for_both_layers_and_rechecked_on_commit(ctx):
    repo, model, _, _, warehouse, _, _, _, _, grants, service, args = ctx
    with pytest.raises(AuthoringDenied):
        service.preview(**{**args, "actor": "viewer"})
    preview = service.preview(**args)
    grants.remove(("editor", model, "source", "read"))
    with pytest.raises(AuthoringDenied):
        service.commit(**args, preview_digest=preview["preview_digest"])
    with pytest.raises(AuthoringDenied):
        service.lineage(actor="editor", model_id=model, target_object_id=str(uuid4()))
    assert repo.list_objects(model, warehouse) == []


def test_conflict_and_mid_transaction_rollback(ctx):
    repo, model, _, _, warehouse, _, _, _, _, _, service, args = ctx
    preview = service.preview(**args)
    original_audit = repo._audit
    def fail(conn, model_id, entity_type, entity_id, action, actor, before, after):
        if entity_type == "lineage":
            raise RuntimeError("Synthetic audit error")
        original_audit(conn, model_id, entity_type, entity_id, action, actor, before, after)
    with patch.object(repo, "_audit", side_effect=fail):
        with pytest.raises(RuntimeError):
            service.commit(**args, preview_digest=preview["preview_digest"])
    assert repo.list_objects(model, warehouse) == []
    with sqlite3.connect(repo.path) as conn:
        for table in ("v3_lineage", "v3_lineage_input"):
            assert conn.execute("SELECT count(*) FROM " + table).fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE actor='editor'").fetchone()[0] == 0
    service.commit(**args, preview_digest=preview["preview_digest"])
    with pytest.raises(StoreError):
        service.commit(**args, preview_digest=preview["preview_digest"])
    assert len(repo.list_objects(model, warehouse)) == 1


def test_model_scoped_foreign_keys_and_restrict_delete(ctx):
    repo, model, other, _, _, _, _, fields, _, _, service, args = ctx
    result = service.commit(**args, preview_digest=service.preview(**args)["preview_digest"])
    with repo._connection(read_only=False) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM v3_field WHERE id=?", (fields[0].id,))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO v3_lineage VALUES (?,?,?,?,?,?)",
                         (str(uuid4()), other, result["fields"][0]["id"], "direct", 0, "fixture"))


def test_v4_upgrade_explicit_and_preserves_ledger(tmp_path):
    path = tmp_path / "v4.sqlite"
    model = str(uuid4())
    expected = [(v, checksum) for v, _, checksum in MIGRATIONS if v <= 4]
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        for version, statements, checksum in MIGRATIONS:
            if version <= 4:
                for statement in statements:
                    conn.execute(statement)
                conn.execute("INSERT INTO v3_schema_migration VALUES (?,?,'fixture')", (version, checksum))
        conn.execute("INSERT INTO v3_model VALUES (?,'original',0)", (model,))
        conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
        conn.execute("PRAGMA user_version=4")
    with pytest.raises(StoreError):
        SQLiteMetadataRepository.upgrade_from_v4(path)
    repo = SQLiteMetadataRepository.upgrade_from_v4(path, confirm_disposable_copy=True)
    with repo._connection(read_only=True) as conn:
        assert [tuple(r) for r in conn.execute(
            "SELECT version,checksum FROM v3_schema_migration WHERE version<=4 ORDER BY version")] == expected
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert conn.execute("SELECT technical_key FROM v3_model WHERE id=?", (model,)).fetchone()[0] == "original"
        assert conn.execute("SELECT count(*) FROM v3_lineage").fetchone()[0] == 0
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
