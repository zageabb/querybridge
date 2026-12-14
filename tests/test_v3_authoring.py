import sqlite3
from unittest.mock import patch

import pytest

from v3_authoring import AuthoringDenied, DictionaryAuthoring
from v3_metadata import SQLiteMetadataRepository, StaleRevision, StoreError


def setup(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "v3.sqlite")
    model = repo.create_model("example", actor="tester")
    other = repo.create_model("other", actor="tester")
    system = repo.create_system(model, "system", actor="tester")
    instance = repo.create_instance(model, system, "dev", actor="tester")
    ns = repo.create_namespace(model, instance, "source", actor="tester")
    obj, fields = repo.create_dictionary_object(
        model, ns, "source", "ORDERS", "table",
        [{"technical_key": "ID"}, {"technical_key": "AMOUNT"}], actor="tester")
    allowed = {("editor", model, "source", "read"), ("editor", model, "source", "write"),
               ("viewer", model, "source", "read")}
    service = DictionaryAuthoring(repo, authorize=lambda *args: args in allowed)
    return repo, service, allowed, model, other, ns, obj, fields


def request(model, obj, fields):
    return {"actor": "editor", "model_id": model, "layer": "source",
            "object_id": obj.id, "expected_revision": obj.revision,
            "technical_key": "ORDER_HEADER",
            "field_edits": [
                {"field_id": fields[0].id, "expected_revision": fields[0].revision,
                 "changes": {"display_name": "Order ID"}},
                {"field_id": fields[1].id, "expected_revision": fields[1].revision,
                 "changes": {"technical_key": "NET_AMOUNT", "nullable": False}},
            ]}


def test_preview_readonly_and_commit_atomic(tmp_path):
    repo, service, allowed, model, other, ns, obj, fields = setup(tmp_path)
    args = request(model, obj, fields)
    preview = service.preview_edit(**args)
    assert repo.get_object(model, obj.id) == obj
    assert repo.get_field(model, fields[0].id) == fields[0]
    result = service.commit_edit(**args, preview_digest=preview["preview_digest"])
    assert result["object_changed"] and result["changed_fields"] == 2
    assert repo.get_object(model, obj.id).technical_key == "ORDER_HEADER"
    assert repo.get_field(model, fields[0].id).display_name == "Order ID"
    assert repo.get_field(model, fields[1].id).nullable is False
    assert repo.get_field(model, fields[1].id).revision == 1
    with sqlite3.connect(repo.path) as conn:
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE actor='editor'").fetchone()[0] == 3


def test_viewer_denied_and_permission_revocation_rechecked(tmp_path):
    repo, service, allowed, model, other, ns, obj, fields = setup(tmp_path)
    args = request(model, obj, fields)
    assert len(service.search(actor="viewer", model_id=model, layer="source")) == 1
    with pytest.raises(AuthoringDenied):
        service.preview_edit(**{**args, "actor": "viewer"})
    with pytest.raises(AuthoringDenied):
        service.create(actor="viewer", model_id=model, layer="source", namespace_id=ns,
                       technical_key="X", kind="table", fields=[])
    preview = service.preview_edit(**args)
    allowed.remove(("editor", model, "source", "write"))
    with pytest.raises(AuthoringDenied):
        service.commit_edit(**args, preview_digest=preview["preview_digest"])
    assert repo.get_object(model, obj.id) == obj


def test_model_and_layer_isolation(tmp_path):
    repo, service, allowed, model, other, ns, obj, fields = setup(tmp_path)
    args = request(model, obj, fields)
    for altered in ({"model_id": other}, {"layer": "warehouse"}):
        with pytest.raises(AuthoringDenied):
            service.preview_edit(**{**args, **altered})
        allowed.add(("editor", altered.get("model_id", model),
                     altered.get("layer", "source"), "write"))
        with pytest.raises(StoreError):
            service.preview_edit(**{**args, **altered})
    foreign = repo.create_object(model, ns, "OTHER", "table", actor="tester")
    foreign_field = repo.create_field(model, foreign.id, "ID", actor="tester")
    args["field_edits"][0]["field_id"] = foreign_field.id
    with pytest.raises(StoreError):
        service.preview_edit(**args)


def test_stale_field_and_tampered_preview_refused(tmp_path):
    repo, service, allowed, model, other, ns, obj, fields = setup(tmp_path)
    args = request(model, obj, fields)
    preview = service.preview_edit(**args)
    with pytest.raises(StaleRevision):
        service.commit_edit(**{**args, "technical_key": "DIFFERENT"},
                            preview_digest=preview["preview_digest"])
    repo.update_field(model, fields[0].id, expected_revision=0, actor="tester",
                      changes={"description": "Concurrent edit"})
    with pytest.raises(StaleRevision):
        service.commit_edit(**args, preview_digest=preview["preview_digest"])
    assert repo.get_object(model, obj.id) == obj
    assert repo.get_field(model, fields[1].id) == fields[1]


def test_name_conflicts_and_duplicate_edits(tmp_path):
    repo, service, allowed, model, other, ns, obj, fields = setup(tmp_path)
    args = request(model, obj, fields)
    repo.create_object(model, ns, "ORDER_HEADER", "table", actor="tester")
    with pytest.raises(StoreError):
        service.preview_edit(**args)
    args["technical_key"] = None
    args["field_edits"][1]["changes"] = {"technical_key": "ID"}
    with pytest.raises(StoreError):
        service.preview_edit(**args)
    args["field_edits"][1]["changes"] = {"display_name": "Amount"}
    args["field_edits"].append(args["field_edits"][0])
    with pytest.raises(ValueError):
        service.preview_edit(**args)


def test_noop_does_not_increment_or_audit(tmp_path):
    repo, service, allowed, model, other, ns, obj, fields = setup(tmp_path)
    args = request(model, obj, fields)
    args["technical_key"] = obj.technical_key
    args["field_edits"] = [{"field_id": fields[0].id, "expected_revision": 0,
                           "changes": {"display_name": None}}]
    preview = service.preview_edit(**args)
    result = service.commit_edit(**args, preview_digest=preview["preview_digest"])
    assert not result["object_changed"] and result["changed_fields"] == 0
    assert repo.get_object(model, obj.id) == obj
    assert repo.get_field(model, fields[0].id) == fields[0]
    with sqlite3.connect(repo.path) as conn:
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE actor='editor'").fetchone()[0] == 0


def test_failure_rolls_back_all_edits(tmp_path):
    repo, service, allowed, model, other, ns, obj, fields = setup(tmp_path)
    args = request(model, obj, fields)
    preview = service.preview_edit(**args)
    original = repo._audit
    def fail(conn, model_id, entity_type, entity_id, action, actor, before, after):
        if entity_type == "field":
            raise RuntimeError("Synthetic audit failure")
        original(conn, model_id, entity_type, entity_id, action, actor, before, after)
    with patch.object(repo, "_audit", side_effect=fail):
        with pytest.raises(RuntimeError):
            service.commit_edit(**args, preview_digest=preview["preview_digest"])
    assert repo.get_object(model, obj.id) == obj
    assert all(repo.get_field(model, f.id) == f for f in fields)
    with sqlite3.connect(repo.path) as conn:
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE actor='editor'").fetchone()[0] == 0


def test_policy_is_mandatory_and_truthy_nonbool_denied(tmp_path):
    repo, _, _, model, _, _, _, _ = setup(tmp_path)
    with pytest.raises(TypeError):
        DictionaryAuthoring(repo, authorize=None)
    service = DictionaryAuthoring(repo, authorize=lambda *args: 1)
    with pytest.raises(AuthoringDenied):
        service.search(actor="tester", model_id=model, layer="source")
