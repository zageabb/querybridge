import sqlite3
from unittest.mock import patch

import pytest

from v3_metadata import SQLiteMetadataRepository, StoreError


def setup(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "v3.sqlite")
    model = repo.create_model("example", actor="tester")
    other = repo.create_model("other", actor="tester")
    system = repo.create_system(model, "system", actor="tester")
    instance = repo.create_instance(model, system, "dev", actor="tester")
    source = repo.create_namespace(model, instance, "source", catalog="a", actor="tester")
    warehouse = repo.create_namespace(model, instance, "warehouse", catalog="a", actor="tester")
    native = repo.create_namespace(model, instance, "native", catalog="a", actor="tester")
    return repo, model, other, system, instance, source, warehouse, native


def test_directory_browses_empty_scopes_and_isolates_models(tmp_path):
    repo, model, other, system, instance, source, warehouse, native = setup(tmp_path)
    models = repo.list_models(limit=1)
    assert len(models) == 1
    assert {m["id"] for m in models + repo.list_models(after_id=models[0]["id"])} == {model, other}
    assert repo.list_systems(model)[0]["id"] == system
    assert repo.list_systems(other) == []
    assert repo.list_instances(model, system)[0]["id"] == instance
    assert repo.list_instances(other, system) == []
    assert repo.list_namespaces(model, instance, "source")[0]["id"] == source
    assert repo.list_namespaces(model, instance, "warehouse")[0]["id"] == warehouse
    assert repo.list_namespaces(other, instance, "source") == []
    with pytest.raises(ValueError):
        repo.list_namespaces(model, instance, "native")


def test_search_keeps_scopes_distinct_and_treats_query_literally(tmp_path):
    repo, model, other, system, instance, source, warehouse, native = setup(tmp_path)
    a = repo.create_object(model, source, "ORDER_%", "table", actor="tester")
    b = repo.create_object(model, warehouse, "ORDER_%", "table", actor="tester")
    repo.create_object(model, native, "ORDER_%", "table", actor="tester")
    repo.create_object(model, source, "ORDER_1", "table", actor="tester")
    repo.create_object(model, source, "ORDER_2", "screen", actor="tester")
    result = repo.search_dictionary_objects(model, "source", query="_%")
    assert [r.id for r in result] == [a.id]
    assert result[0].system_key == "system" and result[0].instance_key == "dev"
    assert result[0].catalog == "a" and result[0].layer == "source"
    assert [r.id for r in repo.search_dictionary_objects(model, "warehouse")] == [b.id]
    assert repo.search_dictionary_objects(model, "source", namespace_id=warehouse) == []
    assert repo.search_dictionary_objects(other, "source") == []
    assert repo.search_dictionary_objects(model, "source", query="' OR 1=1 --") == []


def test_search_stable_page_with_duplicate_names(tmp_path):
    repo, model, other, system, instance, source, warehouse, native = setup(tmp_path)
    second = repo.create_namespace(model, instance, "source", catalog="b", actor="tester")
    objects = [repo.create_object(model, ns, name, "view", actor="tester")
               for ns, name in ((source, "Z"), (source, "A"), (second, "A"))]
    first = repo.search_dictionary_objects(model, "source", limit=1)
    cursor = (first[-1].technical_key, first[-1].id)
    rest = repo.search_dictionary_objects(model, "source", after=cursor)
    assert [r.id for r in first + rest] == [o.id for o in sorted(objects, key=lambda o: (o.technical_key,o.id))]
    with pytest.raises(ValueError):
        repo.search_dictionary_objects(model, "source", limit=0)


def test_atomic_dictionary_create_preserves_fields_and_audit(tmp_path):
    repo, model, other, system, instance, source, warehouse, native = setup(tmp_path)
    obj, fields = repo.create_dictionary_object(model, warehouse, "warehouse", "Example", "table",
        [{"technical_key": "ID", "nullable": False, "ordinal_position": 1},
         {"technical_key": "Value", "data_type": "DECIMAL(18,2)", "description": "Example"}],
        actor="tester")
    assert repo.get_object(model, obj.id) == obj
    assert {f.id for f in repo.list_fields(model, obj.id)} == {f.id for f in fields}
    assert fields[0].nullable is False and fields[1].nullable is None
    with sqlite3.connect(repo.path) as conn:
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE entity_type IN ('object','field')").fetchone()[0] == 3
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_dictionary_object(model, warehouse, "warehouse", "Example", "table",
                                      [], actor="tester")


def test_scope_and_validation_refusal(tmp_path):
    repo, model, other, system, instance, source, warehouse, native = setup(tmp_path)
    for scope_model, ns, layer in ((model, warehouse, "source"), (other, source, "source"),
                                    (model, native, "warehouse")):
        with pytest.raises(StoreError):
            repo.create_dictionary_object(scope_model, ns, layer, "A", "table", [], actor="tester")
    with pytest.raises(ValueError):
        repo.create_dictionary_object(model, source, "source", "A", "table",
             [{"technical_key": "ID"}, {"technical_key": "ID"}], actor="tester")
    with pytest.raises(ValueError):
        repo.create_dictionary_object(model, source, "source", "A", "screen", [], actor="tester")
    assert repo.search_dictionary_objects(model, "source") == []


def test_mid_batch_failure_rolls_back_object_fields_and_audit(tmp_path):
    repo, model, other, system, instance, source, warehouse, native = setup(tmp_path)
    original = repo._audit
    def failing_audit(conn, model_id, entity_type, entity_id, action, actor, before, after):
        if entity_type == "field":
            raise RuntimeError("Synthetic mid-transaction failure")
        original(conn, model_id, entity_type, entity_id, action, actor, before, after)
    with patch.object(repo, "_audit", side_effect=failing_audit):
        with pytest.raises(RuntimeError):
            repo.create_dictionary_object(model, source, "source", "A", "table",
                                          [{"technical_key": "ID"}], actor="tester")
    assert repo.search_dictionary_objects(model, "source") == []
    with sqlite3.connect(repo.path) as conn:
        assert conn.execute("SELECT count(*) FROM v3_field").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE entity_type IN ('object','field')").fetchone()[0] == 0
