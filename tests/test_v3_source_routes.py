import pytest
from flask import Flask

from v3_metadata import SQLiteMetadataRepository
from v3_source_routes import source_manager_blueprint

BASE = "/design/sources"
API = BASE + "/api"


@pytest.fixture
def ctx(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path / "v3.sqlite")
    model = repo.create_model("Demo", actor="setup")
    other = repo.create_model("Other", actor="setup")
    def ns(m, layer):
        s = repo.create_system(m, "ERP", actor="setup") if m == other else system
        i = repo.create_instance(m, s, "Prod", actor="setup") if m == other else instance
        return repo.create_namespace(m, i, layer, catalog="erp", actor="setup")
    system = repo.create_system(model, "ERP", actor="setup")
    instance = repo.create_instance(model, system, "Prod", actor="setup")
    source = ns(model, "source")
    warehouse = ns(model, "warehouse")
    foreign = ns(other, "source")
    obj, fields = repo.create_dictionary_object(model, source, "source", "ORDERS", "table",
        [{"technical_key": "ID", "description": "<script>alert(1)</script>"}], actor="setup")
    hidden = repo.create_object(model, warehouse, "HIDDEN_WAREHOUSE", "table", actor="setup")
    outsider = repo.create_object(other, foreign, "HIDDEN_OTHER", "table", actor="setup")
    state = {"actor": "editor", "write": True}
    def allow(actor, m, layer, op):
        return (m == model and layer == "source" and actor in ("editor", "viewer")
                and (op == "read" or actor == "editor" and state["write"]))
    app = Flask(__name__, template_folder="../templates", static_folder="../static")
    app.config.update(TESTING=True, SECRET_KEY="synthetic-test-only")
    app.register_blueprint(source_manager_blueprint(
        repo, model_id=model, identity=lambda: state["actor"], authorize=allow))
    return app.test_client(), repo, model, obj, fields[0], hidden, outsider, state, source


def token(client):
    return {"X-CSRF-Token": client.get(API + "/session").json["csrf_token"]}


def edit(obj, field):
    return {"expected_revision": obj.revision, "field_edits": [
        {"field_id": field.id, "expected_revision": field.revision,
         "changes": {"display_name": "Order ID"}}]}


def test_requires_verified_identity_and_read_permission(ctx):
    client, _, _, _, _, _, _, state, _ = ctx
    state["actor"] = None
    assert client.get(BASE, headers={"X-Remote-User": "editor"}).status_code == 401
    state["actor"] = "unknown"
    assert client.get(API + "/objects").status_code == 403


def test_browser_and_json_scope_and_escaping(ctx):
    client, _, _, obj, _, hidden, outsider, _, _ = ctx
    response = client.get(BASE, query_string={"object": obj.id})
    assert response.status_code == 200
    assert b"ORDERS" in response.data and b"&lt;script&gt;" in response.data
    assert b"HIDDEN_WAREHOUSE" not in response.data and b"HIDDEN_OTHER" not in response.data
    assert response.headers["Cache-Control"] == "no-store"
    assert [r["id"] for r in client.get(API + "/objects").json["objects"]] == [obj.id]
    for item in (hidden, outsider):
        assert client.get(API + "/objects/" + item.id).status_code == 404
        assert client.get(BASE, query_string={"object": item.id}).status_code == 404


def test_prefixed_links_and_assets(ctx):
    client, _, _, obj, _, _, _, _, _ = ctx
    response = client.get(BASE, query_string={"object": obj.id},
                          environ_overrides={"SCRIPT_NAME": "/apps/querybridge"})
    assert response.status_code == 200
    assert b"/apps/querybridge/static/style.css" in response.data
    assert b"/apps/querybridge/design/sources" in response.data


def test_preview_commit_csrf_and_permission_recheck(ctx):
    client, repo, model, obj, field, _, _, state, _ = ctx
    path = API + "/objects/" + obj.id
    args = edit(obj, field)
    assert client.post(path + "/preview", json=args).status_code == 403
    headers = token(client)
    response = client.post(path + "/preview", json=args, headers=headers)
    assert response.status_code == 200
    assert repo.get_field(model, field.id) == field
    args["preview_digest"] = response.json["preview_digest"]
    state["write"] = False
    assert client.post(path + "/commit", json=args, headers=headers).status_code == 403
    state["write"] = True
    assert client.post(path + "/commit", json=args, headers=headers).status_code == 200
    assert repo.get_field(model, field.id).display_name == "Order ID"
    assert client.post(path + "/commit", json=args, headers=headers).status_code == 409


def test_actor_binding_and_client_supplied_scope_refusal(ctx):
    client, _, _, obj, field, _, _, state, source = ctx
    headers = token(client)
    path = API + "/objects/" + obj.id + "/preview"
    args = edit(obj, field)
    assert client.post(path, json={**args, "actor": "spoof"}, headers=headers).status_code == 400
    assert client.post(path, json={**args, "layer": "warehouse"}, headers=headers).status_code == 400
    state["actor"] = "viewer"
    assert client.get(API + "/session").json == {"can_write": False, "csrf_token": None}
    assert client.post(path, json=args, headers=headers).status_code == 403
    assert b"Read-only access" in client.get(BASE).data


def test_create_and_conflict(ctx):
    client, repo, model, _, _, _, _, _, source = ctx
    headers = token(client)
    data = {"namespace_id": source, "technical_key": "NEW", "kind": "table",
            "fields": [{"technical_key": "ID"}]}
    result = client.post(API + "/objects", json=data, headers=headers)
    assert result.status_code == 201
    assert repo.get_object(model, result.json["object"]["id"]).technical_key == "NEW"
    assert client.post(API + "/objects", json=data, headers=headers).status_code == 409


def test_invalid_cursor_and_json_shape(ctx):
    client, _, _, obj, _, _, _, _, _ = ctx
    assert client.get(API + "/objects?after_name=X").status_code == 400
    assert client.get(API + "/objects/" + obj.id + "?after_position=bad&after_field=bad").status_code == 400
    headers = token(client)
    assert client.post(API + "/objects", json=[], headers=headers).status_code == 400
    assert client.post(API + "/objects", data="x", headers=headers).status_code == 415


def test_editor_markup_and_prefix_for_writer_only(ctx):
    client, _, _, obj, _, _, _, state, _ = ctx
    response = client.get(BASE, query_string={"object": obj.id},
                          environ_overrides={"SCRIPT_NAME": "/apps/querybridge"})
    assert response.status_code == 200
    assert b'id="qb13-authoring"' in response.data
    assert b'id="qb13-edit-fields" disabled' in response.data
    assert b'id="qb13-save" class="primary" type="button" disabled' in response.data
    assert b"/apps/querybridge/static/v3-source-editor.js" in response.data
    assert ("/apps/querybridge/design/sources/api/objects/" + obj.id + "/preview").encode() in response.data
    assert b"<script>alert(1)</script>" not in response.data
    state["actor"] = "viewer"
    response = client.get(BASE, query_string={"object": obj.id})
    assert b'id="qb13-authoring"' not in response.data
    assert b"Stored field definitions" in response.data


def test_new_object_scope_page_and_permissions(ctx):
    client, repo, model, obj, _, hidden, outsider, state, source = ctx
    response = client.get(BASE + "/new",
                          environ_overrides={"SCRIPT_NAME": "/apps/querybridge"})
    assert response.status_code == 200
    assert source.encode() in response.data
    assert hidden.namespace_id.encode() not in response.data
    assert outsider.namespace_id.encode() not in response.data
    assert b"/apps/querybridge/static/v3-source-create.js" in response.data
    assert b"/apps/querybridge/design/sources/api/objects" in response.data
    assert b"Add table / view" in client.get(BASE).data
    namespaces = repo.list_dictionary_namespaces(model, "source", limit=1)
    assert namespaces[0]["id"] == source
    assert repo.list_dictionary_namespaces(model, "source", after_id=source) == []
    state["actor"] = "viewer"
    assert client.get(BASE + "/new").status_code == 403
    assert b"Add table / view" not in client.get(BASE).data


def test_create_rejects_foreign_namespace_and_duplicate_fields(ctx):
    client, repo, model, obj, _, hidden, outsider, _, source = ctx
    auth = token(client)
    data = {"namespace_id": source, "technical_key": "NEW", "kind": "table",
            "fields": [{"technical_key": "ID"}]}
    for foreign in (hidden.namespace_id, outsider.namespace_id):
        assert client.post(API + "/objects", json={**data, "namespace_id": foreign},
                           headers=auth).status_code == 409
    assert client.post(API + "/objects", json={**data, "fields": data["fields"] * 2},
                       headers=auth).status_code == 400
    assert repo.search_dictionary_objects(model, "source", query="NEW") == []


def test_scope_navigation_includes_empty_and_rejects_wrong_layer(ctx):
    client, repo, model, obj, _, hidden, outsider, state, source = ctx
    system = repo.create_system(model, "Finance demo", actor="setup")
    instance = repo.create_instance(model, system, "Sandbox", actor="setup")
    empty = repo.create_namespace(model, instance, "source", catalog="ledger",
                                  schema_name="EMPTY_SCOPE", actor="setup")
    response = client.get(BASE + "/scopes?scope_q=Finance",
                          environ_overrides={"SCRIPT_NAME": "/apps/querybridge"})
    assert response.status_code == 200
    assert b"Finance demo" in response.data and b"EMPTY_SCOPE" in response.data
    assert source.encode() not in response.data
    assert ("/apps/querybridge/design/sources?namespace=" + empty).encode() in response.data
    page = client.get(BASE, query_string={"namespace": empty})
    assert b"This source namespace has no tables or views." in page.data
    assert b"ORDERS" not in page.data
    assert client.get(BASE, query_string={"namespace": empty, "object": obj.id}).status_code == 404
    for ns in (hidden.namespace_id, outsider.namespace_id):
        assert client.get(BASE, query_string={"namespace": ns}).status_code == 404
        assert client.get(BASE + "/api/objects", query_string={"namespace": ns}).status_code == 404
        assert client.get(BASE + "/new", query_string={"namespace": ns}).status_code == 404
    selected = client.get(BASE + "/new", query_string={"namespace": empty})
    assert empty.encode() in selected.data and b"selected" in selected.data
    assert source.encode() not in selected.data
    state["actor"] = "viewer"
    assert client.get(BASE + "/scopes").status_code == 200
    assert client.get(BASE + "/new", query_string={"namespace": empty}).status_code == 403


def test_namespace_literal_search_and_pagination(ctx):
    _, repo, model, _, _, _, _, _, source = ctx
    system = repo.create_system(model, "Finance_%", actor="setup")
    instance = repo.create_instance(model, system, "Sandbox", actor="setup")
    ns = repo.create_namespace(model, instance, "source", catalog="ledger", actor="setup")
    assert [r["id"] for r in repo.list_dictionary_namespaces(model, "source", query="_%")] == [ns]
    assert repo.list_dictionary_namespaces(model, "source", query="' OR 1=1 --") == []
    first = repo.list_dictionary_namespaces(model, "source", limit=1)
    second = repo.list_dictionary_namespaces(model, "source", after_id=first[0]["id"])
    assert {r["id"] for r in first + second} == {source, ns}
