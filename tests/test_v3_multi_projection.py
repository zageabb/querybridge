"""Multi-object lineage: isolated synthetic stores, no external SQL."""
import copy
from unittest.mock import patch
from uuid import uuid4

import pytest

from v3_authoring import AuthoringDenied, WarehouseProjection
from v3_metadata import SQLiteMetadataRepository, StoreError, StaleRevision


@pytest.fixture
def ctx(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "multi.sqlite")
    model = repo.create_model("Demo", actor="setup")
    system = repo.create_system(model, "ERP", actor="setup")
    instance = repo.create_instance(model, system, "Dev", actor="setup")
    source = repo.create_namespace(model, instance, "source", catalog="erp", actor="setup")
    raw = repo.create_namespace(model, instance, "warehouse", catalog="raw", actor="setup")
    target = repo.create_namespace(model, instance, "warehouse", catalog="curated", actor="setup")
    orders, fields = repo.create_dictionary_object(model, source, "source", "ORDERS", "table",
        [{"technical_key":"ID","data_type":"INT"}, {"technical_key":"QTY","data_type":"INT"}], actor="setup")
    prices, price_fields = repo.create_dictionary_object(model, raw, "warehouse", "PRICES", "table",
        [{"technical_key":"ID","data_type":"INT"}, {"technical_key":"PRICE","data_type":"DECIMAL"}], actor="setup")
    grants = {("source","read"), ("warehouse","read"), ("warehouse","write")}
    svc = WarehouseProjection(repo, authorize=lambda a,m,l,op: a=="editor" and m==model and (l,op) in grants)
    def inp(f):
        return {"source_field_id":f.id,"expected_revision":f.revision}
    args = {"actor":"editor","model_id":model,"namespace_id":target,"technical_key":"COMBINED",
            "kind":"view","upstream_objects":[
                {"object_id":orders.id,"expected_revision":0,"layer":"source"},
                {"object_id":prices.id,"expected_revision":0,"layer":"warehouse"}],
            "mappings":[
                {"kind":"direct","technical_key":"ORDER_ID","inputs":[inp(fields[0])]},
                {"kind":"direct","technical_key":"PRICE_ID","inputs":[inp(price_fields[0])]},
                {"kind":"derived","technical_key":"VALUE","inputs":[inp(fields[1]),inp(price_fields[1])],
                 "expression":"ORDERS.QTY * PRICES.PRICE","data_type":"DECIMAL","nullable":None}]}
    return repo, model, source, raw, target, orders, fields, prices, price_fields, grants, svc, args


def test_multi_object_preview_and_persistence(ctx):
    repo, model, _, _, target, orders, fields, prices, price_fields, _, svc, args = ctx
    preview = svc.preview_multi(**args)
    assert preview["plan"]["relationship_validation"] == "not_defined_no_joins_inferred"
    assert [x["object"]["id"] for x in preview["plan"]["upstream_objects"]] == [orders.id, prices.id]
    assert repo.list_objects(model, target) == []
    result = svc.commit_multi(**args, preview_digest=preview["preview_digest"])
    reopened = SQLiteMetadataRepository(repo.path)
    rows = reopened.list_projection_lineage(model, result["object"]["id"])
    derived = next(row for row in rows if row["kind"] == "derived")
    assert [i["source_object_id"] for i in derived["inputs"]] == [orders.id, prices.id]
    assert [i["source_field_id"] for i in derived["inputs"]] == [fields[1].id, price_fields[1].id]
    assert [i["source_layer"] for i in derived["inputs"]] == ["source","warehouse"]
    assert [i["ordinal_position"] for i in derived["inputs"]] == [1,2]
    assert derived["expression"] == "ORDERS.QTY * PRICES.PRICE"
    assert repo.get_field(model, fields[1].id) == fields[1]
    with repo._connection(read_only=True) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT count(*) FROM v3_lineage").fetchone()[0] == 3
        assert conn.execute("SELECT count(*) FROM v3_lineage_input").fetchone()[0] == 4


def test_two_source_objects_are_supported(ctx):
    repo, model, source, _, _, _, _, _, _, _, svc, args = ctx
    obj, fields = repo.create_dictionary_object(model, source, "source", "PRODUCTS", "table",
        [{"technical_key":"ID"},{"technical_key":"PRICE"}], actor="setup")
    args = copy.deepcopy(args)
    args["upstream_objects"][1] = {"object_id":obj.id,"expected_revision":0,"layer":"source"}
    args["mappings"][1]["inputs"][0]["source_field_id"] = fields[0].id
    args["mappings"][2]["inputs"][1]["source_field_id"] = fields[1].id
    result = svc.commit_multi(**args, preview_digest=svc.preview_multi(**args)["preview_digest"])
    rows = repo.list_projection_lineage(model, result["object"]["id"])
    assert {i["source_object_id"] for row in rows for i in row["inputs"]} == {
        args["upstream_objects"][0]["object_id"], obj.id}


def test_scope_duplicate_unused_and_undeclared_rejection(ctx):
    repo, model, source, raw, target, _, _, _, _, _, svc, args = ctx
    bad = copy.deepcopy(args)
    bad["upstream_objects"][1]["layer"] = "source"
    with pytest.raises(StoreError):
        svc.preview_multi(**bad)
    bad = copy.deepcopy(args)
    bad["upstream_objects"][1]["object_id"] = str(uuid4())
    with pytest.raises(StoreError):
        svc.preview_multi(**bad)
    bad = copy.deepcopy(args)
    bad["upstream_objects"][1] = bad["upstream_objects"][0]
    with pytest.raises(ValueError, match="Duplicate"):
        svc.preview_multi(**bad)
    with pytest.raises(ValueError, match="Every declared"):
        svc.preview_multi(**{**args,"mappings":args["mappings"][:1]})
    obj, fields = repo.create_dictionary_object(model, source, "source", "UNDECLARED", "table",
        [{"technical_key":"ID"}], actor="setup")
    bad = copy.deepcopy(args)
    bad["mappings"][0]["inputs"][0]["source_field_id"] = fields[0].id
    with pytest.raises(StoreError, match="outside"):
        svc.preview_multi(**bad)
    assert repo.list_objects(model, target) == []


def test_foreign_model_and_unassigned_warehouse_rejected(ctx):
    repo, model, _, _, _, _, _, _, _, _, svc, args = ctx
    foreign = repo.create_model("Foreign", actor="setup")
    system = repo.create_system(foreign, "ERP", actor="setup")
    instance = repo.create_instance(foreign, system, "Dev", actor="setup")
    scope = repo.create_namespace(foreign, instance, "source", actor="setup")
    obj, _ = repo.create_dictionary_object(foreign, scope, "source", "FOREIGN", "table", [], actor="setup")
    bad = copy.deepcopy(args)
    bad["upstream_objects"][0]["object_id"] = obj.id
    with pytest.raises(StoreError):
        svc.preview_multi(**bad)
    local_system = repo.create_system(model, "Unassigned", actor="setup")
    local_instance = repo.create_instance(model, local_system, "Dev", actor="setup")
    scope = repo.create_namespace(model, local_instance, "warehouse", assignment="unassigned", actor="setup")
    obj, _ = repo.create_dictionary_object(model, scope, "warehouse", "UNKNOWN", "table", [], actor="setup")
    bad = copy.deepcopy(args)
    bad["upstream_objects"][1]["object_id"] = obj.id
    with pytest.raises(StoreError):
        svc.preview_multi(**bad)


def test_revisions_digest_and_revoked_grants(ctx):
    repo, model, _, _, target, _, fields, _, price_fields, grants, svc, args = ctx
    preview = svc.preview_multi(**args)
    bad = copy.deepcopy(args)
    bad["mappings"][2]["inputs"].reverse()
    with pytest.raises(StaleRevision):
        svc.commit_multi(**bad, preview_digest=preview["preview_digest"])
    grants.remove(("warehouse","write"))
    with pytest.raises(AuthoringDenied):
        svc.commit_multi(**args, preview_digest=preview["preview_digest"])
    grants.add(("warehouse","write"))
    repo.update_field(model, price_fields[1].id, expected_revision=0,
                      changes={"description":"Updated"}, actor="setup")
    with pytest.raises(StaleRevision):
        svc.commit_multi(**args, preview_digest=preview["preview_digest"])
    assert repo.list_objects(model, target) == []


def test_cycle_and_atomic_rollback(ctx):
    repo, model, _, _, target, _, _, _, price_fields, _, svc, args = ctx
    preview = svc.preview_multi(**args)
    original = repo._audit
    def fail(conn, model_id, entity_type, entity_id, action, actor, before, after):
        if entity_type == "lineage" and after["kind"] == "derived":
            raise RuntimeError("Synthetic failure")
        original(conn, model_id, entity_type, entity_id, action, actor, before, after)
    with patch.object(repo, "_audit", side_effect=fail):
        with pytest.raises(RuntimeError, match="Synthetic"):
            svc.commit_multi(**args, preview_digest=preview["preview_digest"])
    assert repo.list_objects(model, target) == []
    with repo._connection(read_only=False) as conn:
        assert conn.execute("SELECT count(*) FROM v3_lineage").fetchone()[0] == 0
        identifier = str(uuid4())
        conn.execute("INSERT INTO v3_lineage VALUES (?,?,?,?,?,?)",
                     (identifier, model, price_fields[1].id, "direct", 0, "fixture"))
        conn.execute("INSERT INTO v3_lineage_input VALUES (?,?,?,?,?)",
                     (model, identifier, 1, price_fields[1].id, 0))
    with pytest.raises(StoreError, match="Circular"):
        svc.preview_multi(**args)
    with pytest.raises(StoreError, match="Circular"):
        svc.commit_multi(**args, preview_digest=preview["preview_digest"])
    assert repo.list_objects(model, target) == []
