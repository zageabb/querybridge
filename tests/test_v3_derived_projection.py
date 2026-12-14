"""Synthetic derived projection and migration tests."""
import copy
import sqlite3
from unittest.mock import patch
from uuid import uuid4

import pytest

from v3_metadata import APPLICATION_ID, MIGRATIONS, SCHEMA_VERSION, SQLiteMetadataRepository, StoreError, StaleRevision
from v3_authoring import AuthoringDenied, WarehouseProjection


@pytest.fixture
def ctx(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "v3.sqlite")
    model = repo.create_model("Demo", actor="setup")
    system = repo.create_system(model, "ERP", actor="setup")
    instance = repo.create_instance(model, system, "Dev", actor="setup")
    ns = repo.create_namespace(model, instance, "source", catalog="erp", actor="setup")
    warehouse = repo.create_namespace(model, instance, "warehouse", catalog="curated", actor="setup")
    obj, fields = repo.create_dictionary_object(model, ns, "source", "ORDERS", "table",
        [{"technical_key": "QUANTITY", "data_type": "INT", "nullable": False},
         {"technical_key": "PRICE", "data_type": "DECIMAL(18,2)"}], actor="setup")
    grants = {("editor", "source", "read"), ("editor", "warehouse", "read"),
              ("editor", "warehouse", "write"), ("viewer", "source", "read"),
              ("viewer", "warehouse", "read")}
    service = WarehouseProjection(repo, authorize=lambda a, m, l, op: m == model and (a,l,op) in grants)
    inputs = [{"source_field_id": f.id, "expected_revision": f.revision} for f in fields]
    args = {"actor": "editor", "model_id": model, "namespace_id": warehouse,
            "technical_key": "ORDER_VALUE", "kind": "view", "source_object_id": obj.id,
            "expected_source_revision": obj.revision, "mappings": [
                {"kind": "direct", "technical_key": "QTY", "inputs": [inputs[0]]},
                {"kind": "derived", "technical_key": "TOTAL", "inputs": inputs,
                 "expression": "QUANTITY * PRICE", "data_type": "DECIMAL(20,2)", "nullable": None}]}
    return repo, model, ns, warehouse, obj, fields, grants, service, args


def test_mixed_projection_and_grouped_lineage(ctx):
    repo, model, _, warehouse, _, fields, _, service, args = ctx
    preview = service.preview_derived(**args)
    assert preview["plan"]["expression_validation"] == "metadata_only_not_parsed_or_executed"
    assert repo.list_objects(model, warehouse) == []
    result = service.commit_derived(**args, preview_digest=preview["preview_digest"])
    target = result["object"]["id"]
    assert [f["technical_key"] for f in result["fields"]] == ["QTY", "TOTAL"]
    assert result["fields"][1]["expression"] == "QUANTITY * PRICE"
    assert result["fields"][1]["nullable"] is None
    assert [repo.get_field(model, f.id) for f in fields] == fields
    reopened = SQLiteMetadataRepository(repo.path)
    first = reopened.list_projection_lineage(model, target, limit=1)
    rows = first + reopened.list_projection_lineage(model, target, after_id=first[0]["id"])
    assert len(rows) == 2
    derived = next(x for x in rows if x["kind"] == "derived")
    assert [i["source_field_id"] for i in derived["inputs"]] == [f.id for f in fields]
    assert [i["ordinal_position"] for i in derived["inputs"]] == [1, 2]
    assert not derived["source_changed"]
    assert len(reopened.list_direct_lineage(model, target)) == 1
    assert service.projection_lineage(actor="viewer", model_id=model, target_object_id=target) == rows
    repo.update_field(model, fields[1].id, expected_revision=0, actor="setup",
                      changes={"technical_key": "UNIT_PRICE"})
    derived = next(x for x in reopened.list_projection_lineage(model, target) if x["kind"] == "derived")
    assert derived["source_changed"] and derived["inputs"][1]["source_name"] == "UNIT_PRICE"


def test_stale_or_tampered_preview_no_write(ctx):
    repo, model, _, warehouse, _, fields, _, service, args = ctx
    preview = service.preview_derived(**args)
    bad = copy.deepcopy(args)
    bad["mappings"][1]["expression"] = "PRICE + QUANTITY"
    with pytest.raises(StaleRevision):
        service.commit_derived(**bad, preview_digest=preview["preview_digest"])
    repo.update_field(model, fields[1].id, expected_revision=0, actor="setup",
                      changes={"description": "Changed"})
    with pytest.raises(StaleRevision):
        service.commit_derived(**args, preview_digest=preview["preview_digest"])
    assert repo.list_objects(model, warehouse) == []


def test_validation_and_scope(ctx):
    repo, model, ns, warehouse, _, fields, _, service, args = ctx
    other = repo.create_object(model, ns, "OTHER", "table", actor="setup")
    foreign = repo.create_field(model, other.id, "ID", actor="setup")
    bad = copy.deepcopy(args)
    bad["mappings"][1]["inputs"][0]["source_field_id"] = foreign.id
    with pytest.raises(StoreError):
        service.preview_derived(**bad)
    for changes in ({"expression": ""}, {"data_type": ""}, {"inputs": []},
                    {"nullable": 1}, {"technical_key": "QTY"},
                    {"inputs": [args["mappings"][1]["inputs"][0]] * 2}):
        bad = copy.deepcopy(args)
        bad["mappings"][1].update(changes)
        with pytest.raises(ValueError):
            service.preview_derived(**bad)
    with pytest.raises(StoreError):
        service.preview_derived(**{**args, "namespace_id": ns})
    assert repo.list_objects(model, warehouse) == []


def test_permission_revocation_and_rollback(ctx):
    repo, model, _, warehouse, _, _, grants, service, args = ctx
    with pytest.raises(AuthoringDenied):
        service.preview_derived(**{**args, "actor": "viewer"})
    preview = service.preview_derived(**args)
    grants.remove(("editor", "source", "read"))
    with pytest.raises(AuthoringDenied):
        service.commit_derived(**args, preview_digest=preview["preview_digest"])
    grants.add(("editor", "source", "read"))
    original = repo._audit
    def fail(conn, model_id, entity_type, entity_id, action, actor, before, after):
        if entity_type == "lineage" and after["kind"] == "derived":
            raise RuntimeError("Synthetic failure")
        original(conn, model_id, entity_type, entity_id, action, actor, before, after)
    with patch.object(repo, "_audit", side_effect=fail):
        with pytest.raises(RuntimeError):
            service.commit_derived(**args, preview_digest=preview["preview_digest"])
    assert repo.list_objects(model, warehouse) == []
    with sqlite3.connect(repo.path) as conn:
        assert conn.execute("SELECT count(*) FROM v3_lineage").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM v3_lineage_input").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE actor='editor'").fetchone()[0] == 0


def test_direct_input_constraint_after_upgrade(ctx):
    repo, model, _, _, _, fields, _, service, args = ctx
    result = service.commit_derived(**args, preview_digest=service.preview_derived(**args)["preview_digest"])
    direct = result["lineage"][0]
    derived = result["lineage"][1]
    with repo._connection(read_only=False) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO v3_lineage_input VALUES (?,?,?,?,?)",
                         (model, direct["id"], 2, fields[1].id, 0))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE v3_lineage SET kind='direct' WHERE id=?", (derived["id"],))
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()


def test_revision5_upgrade_preserves_existing_mapping_and_ledger(tmp_path):
    path = tmp_path / "v5.sqlite"
    model, system, instance, ns, wh, src, target, sf, tf, link = [str(uuid4()) for _ in range(10)]
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        for version, statements, checksum in MIGRATIONS:
            if version <= 5:
                for statement in statements:
                    conn.execute(statement)
                conn.execute("INSERT INTO v3_schema_migration VALUES (?,?,?)", (version, checksum, "fixture"))
        conn.execute("INSERT INTO v3_model VALUES (?,'Demo',0)", (model,))
        conn.execute("INSERT INTO v3_system VALUES (?,?,'ERP',0)", (system,model))
        conn.execute("INSERT INTO v3_instance VALUES (?,?,?,'Dev',0)", (instance,model,system))
        for nid, layer in ((ns,"source"),(wh,"warehouse")):
            conn.execute("INSERT INTO v3_namespace VALUES (?,?,?,?,?,?,?,?)",
                         (nid,model,instance,layer,"demo","","","assigned"))
        for oid, nid, name in ((src,ns,"SOURCE"),(target,wh,"TARGET")):
            conn.execute("INSERT INTO v3_object VALUES (?,?,?,?,?,0)", (oid,model,nid,name,"table"))
        for fid, oid, name in ((sf,src,"ID"),(tf,target,"KEY")):
            conn.execute("INSERT INTO v3_field VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (fid,model,oid,name,None,"INT",0,1,None,None,0))
        conn.execute("INSERT INTO v3_lineage VALUES (?,?,?,?,?,?)", (link,model,tf,"direct",0,"fixture"))
        conn.execute("INSERT INTO v3_lineage_input VALUES (?,?,?,?,?)", (model,link,1,sf,0))
        conn.execute("INSERT INTO v3_audit VALUES (?,?,?,?,?,?,?,?,?)",
                     (str(uuid4()),model,"lineage",link,"create","fixture",None,"{}","fixture"))
        conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
        conn.execute("PRAGMA user_version=5")
        before = {t:conn.execute("SELECT * FROM "+t).fetchall() for t in
                  ("v3_lineage","v3_lineage_input","v3_audit","v3_field","v3_schema_migration")}
    with pytest.raises(StoreError):
        SQLiteMetadataRepository.upgrade_from_v5(path)
    repo = SQLiteMetadataRepository.upgrade_from_v5(path, confirm_disposable_copy=True)
    with repo._connection(read_only=True) as conn:
        for t, rows in before.items():
            sql = "SELECT * FROM " + t + (" WHERE version<=5 ORDER BY version" if t == "v3_schema_migration" else "")
            assert [tuple(r) for r in conn.execute(sql)] == rows
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    assert repo.list_projection_lineage(model, target)[0]["id"] == link
