import copy
import json
import pytest

from scripts.v3_snapshot_rehearsal import rehearsal, main, scope_plan
from v3_metadata import StoreError


def snapshot():
    def endpoint(name):
        return {"catalog": "demo", "schema_name": "raw", "table_name": name,
                "column_name": "ID"}
    return {"format": "querybridge-schema", "format_version": 1,
            "tables": [
                {"catalog": "demo", "schema_name": "raw", "table_name": name,
                 "table_type": kind, "application_name": label,
                 "columns": [{"column_name": "ID", "data_type": "INT", "nullable": 0,
                              "ordinal_position": 1, "comment": "Example"},
                             {"column_name": "Text", "data_type": "STRING", "nullable": None}]}
                for name, kind, label in (("A", "MANAGED", "Group1"), ("B", "VIEW", "Group2"))],
            "relationships": [{"left": endpoint("A"), "right": endpoint("B"), "source": "manual"}],
            "knowledge": [{"title": "Example", "content": "Synthetic"}]}


def rules():
    return [{"catalog": "demo", "schema_name": "raw", "system": "warehouse",
             "instance": "demo", "layer": "warehouse"}]


def test_materialize_and_reconcile_repeat():
    payload = snapshot()
    original = copy.deepcopy(payload)
    result = rehearsal(payload, rules())
    assert result["passed"]
    assert result["counts"] == {"objects": 2, "fields": 4, "relationships_reserved_only": 1,
                               "knowledge_not_imported": 1, "scope_rules": 1,
                               "resolved_table_scopes": 2, "archived_snapshots": 1}
    assert all(result["checks"].values())
    assert not result["full_payload_imported"]
    assert not result["original_assignment_labels_imported"]
    assert payload == original


def test_explicit_scope_required_and_no_extra_rules():
    with pytest.raises(ValueError):
        rehearsal(snapshot(), [])
    with pytest.raises(ValueError):
        rehearsal(snapshot(), rules() + rules())
    extra = {**rules()[0], "schema_name": "extra"}
    with pytest.raises(ValueError):
        rehearsal(snapshot(), rules() + [extra])


def test_labels_do_not_change_physical_scope():
    payload = snapshot()
    first = scope_plan(payload, rules())
    payload["tables"][0]["application_name"] = "Unrelated"
    assert scope_plan(payload, rules()) == first


def test_unknown_table_type_or_invalid_field_refused():
    payload = snapshot()
    payload["tables"][0]["table_type"] = "OTHER"
    with pytest.raises(ValueError):
        rehearsal(payload, rules())
    payload = snapshot()
    payload["tables"][0]["columns"][0]["nullable"] = 2
    with pytest.raises(ValueError):
        rehearsal(payload, rules())


def test_bad_relationship_blocks_materialization():
    payload = snapshot()
    payload["relationships"][0]["right"]["column_name"] = "Missing"
    with pytest.raises(StoreError):
        rehearsal(payload, rules())


def test_cli_does_not_change_inputs_or_disclose_names(tmp_path, capsys):
    path, plan = tmp_path / "snapshot.json", tmp_path / "scope.json"
    path.write_text(json.dumps(snapshot()))
    plan.write_text(json.dumps(rules()))
    before = path.read_bytes(), plan.read_bytes()
    assert main([str(path), str(plan)]) == 0
    output = capsys.readouterr().out
    assert json.loads(output)["passed"]
    assert "Group1" not in output and "Example" not in output
    assert before == (path.read_bytes(), plan.read_bytes())
    assert sorted(p.name for p in tmp_path.iterdir()) == ["scope.json", "snapshot.json"]
