import copy
import json
from uuid import uuid4

import pytest

from scripts.v3_snapshot_preflight import inspect_snapshot, load_snapshot, main


def snapshot():
    def endpoint(table, field="ID"):
        return {"catalog": "demo", "schema_name": "raw", "table_name": table,
                "column_name": field}
    def table(name, label):
        row = endpoint(name)
        del row["column_name"]
        return {**row, "application_name": label,
                "columns": [{"column_name": "ID"}, {"column_name": "Amount"}]}
    return {"format": "querybridge-schema", "format_version": 1,
            "tables": [table("A", "Example"), table("B", "Other")],
            "relationships": [{"left": endpoint("A"), "right": endpoint("B"),
                               "source": "manual"}],
            "knowledge": [{"title": "Example", "content": "Synthetic"}]}


def test_preflight_counts_and_does_not_mutate():
    payload = snapshot()
    before = copy.deepcopy(payload)
    result = inspect_snapshot(payload)
    assert result["counts"] == {"tables": 2, "fields": 4, "relationships": 1,
                               "knowledge": 1, "assignment_labels": 2,
                               "catalog_schema_pairs": 1}
    assert result["structural_preflight_passed"]
    assert not result["full_database_backup"]
    assert not result["migration_authorized"]
    assert result["requires_scope_review"]
    assert result["identity_plan"] is None
    assert payload == before
    assert "Synthetic" not in json.dumps(result)


def test_ambiguous_identity_across_application_labels_blocks():
    payload = snapshot()
    duplicate = copy.deepcopy(payload["tables"][0])
    duplicate["application_name"] = "Third"
    payload["tables"].append(duplicate)
    result = inspect_snapshot(payload)
    assert not result["structural_preflight_passed"]
    assert result["risks"]["duplicate_table_identities"] == 1
    assert result["risks"]["duplicate_field_identities"] == 2
    assert result["risks"]["ambiguous_relationship_endpoints"] == 1


def test_missing_endpoint_and_duplicate_direction_block():
    payload = snapshot()
    payload["relationships"][0]["right"]["column_name"] = "MISSING"
    payload["relationships"].append(copy.deepcopy(payload["relationships"][0]))
    result = inspect_snapshot(payload)
    assert not result["structural_preflight_passed"]
    assert result["risks"]["missing_relationship_endpoints"] == 2
    assert result["risks"]["duplicate_directed_relationships"] == 1


def test_null_namespace_normalization_collision():
    payload = snapshot()
    payload["tables"][0]["catalog"] = None
    duplicate = copy.deepcopy(payload["tables"][0])
    duplicate["catalog"] = ""
    payload["tables"].append(duplicate)
    result = inspect_snapshot(payload)
    assert not result["structural_preflight_passed"]
    assert result["risks"]["duplicate_table_identities"] == 1
    assert result["risks"]["null_namespace_components"] == 1


def test_identity_proposal_is_order_independent_and_scoped():
    payload = snapshot()
    model, dataset, other = (str(uuid4()) for _ in range(3))
    first = inspect_snapshot(payload, model_id=model, dataset_id=dataset)
    payload["tables"].reverse()
    for table in payload["tables"]:
        table["columns"].reverse()
    second = inspect_snapshot(payload, model_id=model, dataset_id=dataset)
    assert first["identity_plan"] == second["identity_plan"]
    assert first["identity_plan"]["count"] == 7
    assert not first["identity_plan"]["persisted"]
    assert first["identity_plan"] != inspect_snapshot(payload, model_id=model,
                                                       dataset_id=other)["identity_plan"]
    with pytest.raises(ValueError):
        inspect_snapshot(payload, model_id=model)


def test_unknown_sections_and_bad_format():
    payload = snapshot()
    payload["future_layer_data"] = []
    assert not inspect_snapshot(payload)["structural_preflight_passed"]
    payload["format_version"] = True
    with pytest.raises(ValueError):
        inspect_snapshot(payload)


def test_cli_readonly_and_duplicate_json_property(tmp_path, capsys):
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(snapshot()))
    before = path.read_bytes()
    assert main([str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["structural_preflight_passed"]
    assert path.read_bytes() == before
    path.write_text('{"format":"a","format":"b"}')
    with pytest.raises(ValueError):
        load_snapshot(path)
    assert main([str(path)]) == 2
    assert str(path) not in capsys.readouterr().out
