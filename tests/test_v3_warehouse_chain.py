"""Warehouse-to-warehouse lineage, synthetic stores only."""
import sqlite3
from uuid import uuid4

import pytest

from v3_authoring import AuthoringDenied, WarehouseProjection
from v3_metadata import SQLiteMetadataRepository, StoreError, StaleRevision


@pytest.fixture
def chain(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "chain.sqlite")
    model = repo.create_model("Demo", actor="setup")
    erp = repo.create_system(model, "ERP", actor="setup")
    erp_instance = repo.create_instance(model, erp, "Dev", actor="setup")
    db = repo.create_system(model, "Databricks", actor="setup")
    raw_instance = repo.create_instance(model, db, "Raw", actor="setup")
    curated_instance = repo.create_instance(model, db, "Curated", actor="setup")
    source = repo.create_namespace(model, erp_instance, "source", actor="setup")
    raw = repo.create_namespace(model, raw_instance, "warehouse", catalog="raw", actor="setup")
    curated = repo.create_namespace(model, curated_instance, "warehouse", catalog="curated", actor="setup")
    obj, fields = repo.create_dictionary_object(model, source, "source", "ORDERS", "table",
        [{"technical_key": "QTY", "data_type": "INT"}, {"technical_key": "PRICE", "data_type": "DECIMAL"}],
        actor="setup")
    grants = {("source", "read"), ("warehouse", "read"), ("warehouse", "write")}
    svc = WarehouseProjection(repo, authorize=lambda a,m,l,op: a=="editor" and m==model and (l,op) in grants)
    first = dict(actor="editor", model_id=model, namespace_id=raw, technical_key="RAW_ORDERS",
                 kind="table", source_object_id=obj.id, expected_source_revision=obj.revision,
                 selections=[dict(source_field_id=f.id, expected_revision=f.revision, technical_key=f.technical_key)
                             for f in fields])
    saved = svc.commit(**first, preview_digest=svc.preview(**first)["preview_digest"])
    inputs = [dict(source_field_id=f["id"], expected_revision=f["revision"]) for f in saved["fields"]]
    args = dict(actor="editor", model_id=model, namespace_id=curated, technical_key="CURATED_ORDERS",
                kind="view", upstream_object_id=saved["object"]["id"], expected_upstream_revision=0,
                mappings=[dict(kind="direct", technical_key="QUANTITY", inputs=[inputs[0]]),
                          dict(kind="derived", technical_key="TOTAL", inputs=inputs,
                               expression="QTY * PRICE", data_type="DECIMAL", nullable=None)])
    return repo, model, obj, fields, raw, curated, saved, grants, svc, args


def test_chain_mixed_projection_across_instances_and_endpoints(chain):
    repo, model, obj, fields, raw, curated, saved, grants, svc, args = chain
    preview = svc.preview_chain(**args)
    assert preview["plan"]["source_object"]["layer"] == "warehouse"
    assert repo.list_objects(model, curated) == []
    result = svc.commit_chain(**args, preview_digest=preview["preview_digest"])
    rows = svc.projection_lineage(actor="editor", model_id=model, target_object_id=result["object"]["id"])
    derived = next(row for row in rows if row["kind"] == "derived")
    assert [i["source_field_id"] for i in derived["inputs"]] == [f["id"] for f in saved["fields"]]
    assert all(i["source_layer"] == "warehouse" and i["source_catalog"] == "raw" for i in derived["inputs"])
    original = repo.list_projection_lineage(model, saved["object"]["id"])
    assert {i["source_field_id"] for row in original for i in row["inputs"]} == {f.id for f in fields}
    assert len(repo.list_objects(model, raw)) == 1
    assert repo.get_field(model, fields[0].id) == fields[0]
    with sqlite3.connect(repo.path) as conn:
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()


def test_stale_and_permission_revocation(chain):
    repo, model, _, _, _, curated, saved, grants, svc, args = chain
    preview = svc.preview_chain(**args)
    grants.remove(("source", "read"))
    with pytest.raises(AuthoringDenied):
        svc.commit_chain(**args, preview_digest=preview["preview_digest"])
    grants.add(("source", "read"))
    repo.update_field(model, saved["fields"][0]["id"], expected_revision=0,
                      changes={"description": "Changed"}, actor="setup")
    with pytest.raises(StaleRevision):
        svc.commit_chain(**args, preview_digest=preview["preview_digest"])
    assert repo.list_objects(model, curated) == []


def test_layer_isolation_and_conflict(chain):
    repo, model, obj, fields, raw, curated, saved, grants, svc, args = chain
    with pytest.raises(StoreError):
        svc.preview_chain(**{**args, "upstream_object_id": obj.id})
    with pytest.raises(StoreError):
        svc.preview_chain(**{**args, "namespace_id": raw, "technical_key": "RAW_ORDERS"})
    with pytest.raises(StoreError):
        svc.preview_derived(actor="editor",model_id=model,namespace_id=curated,technical_key="WRONG",
                            kind="view",source_object_id=saved["object"]["id"],expected_source_revision=0,
                            mappings=args["mappings"])
    with pytest.raises(StoreError):
        svc.preview_chain(**{**args,"upstream_object_id":str(uuid4())})


def test_existing_cycle_rejected_on_preview_and_commit(chain):
    repo, model, _, _, _, curated, saved, _, svc, args = chain
    preview = svc.preview_chain(**args)
    # Deliberately inject malformed historical state using internal SQL only.
    with repo._connection(read_only=False) as conn:
        conn.execute("UPDATE v3_lineage_input SET source_field_id=? WHERE lineage_id=?",
                     (saved["fields"][0]["id"], saved["lineage"][0]["id"]))
    with pytest.raises(StoreError, match="Circular"):
        svc.preview_chain(**args)
    with pytest.raises(StoreError, match="Circular"):
        svc.commit_chain(**args, preview_digest=preview["preview_digest"])
    assert repo.list_objects(model, curated) == []


def test_third_stage_and_unmapped_physical_field(chain):
    repo, model, _, _, raw, curated, saved, _, svc, args = chain
    second = svc.commit_chain(**args, preview_digest=svc.preview_chain(**args)["preview_digest"])
    third = {**args,"technical_key":"THIRD","namespace_id":raw,
             "upstream_object_id":second["object"]["id"],
             "mappings":[{"kind":"direct","technical_key":"FINAL",
                          "inputs":[{"source_field_id":second["fields"][1]["id"],"expected_revision":0}]}]}
    final = svc.commit_chain(**third, preview_digest=svc.preview_chain(**third)["preview_digest"])
    assert repo.list_projection_lineage(model,final["object"]["id"])[0]["inputs"][0]["source_field_id"] == second["fields"][1]["id"]
    physical, fields = repo.create_dictionary_object(model,raw,"warehouse","PHYSICAL","table",
        [{"technical_key":"NATIVE"}],actor="setup")
    fourth = {**third,"technical_key":"FOURTH","upstream_object_id":physical.id,
              "mappings":[{"kind":"direct","technical_key":"ALIAS",
                           "inputs":[{"source_field_id":fields[0].id,"expected_revision":0}]}]}
    assert svc.preview_chain(**fourth)["plan"]["fields"][0]["inputs"][0]["id"] == fields[0].id
