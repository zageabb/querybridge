import base64

from flask import Flask

from scripts.v3_source_test_host import synthetic_host
from v3_databricks_routes import databricks_designer_blueprint

BASE = "/design/databricks"


def auth(user, password):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


def draft(fixture):
    repo, model = fixture["repo"], fixture["model"]
    source = repo.get_object(model, fixture["orders"])
    fields = repo.list_fields(model, source.id)
    return {"namespace_id": fixture["warehouse_namespace"], "technical_key": "PROJECTED",
            "kind": "view", "source_object_id": source.id,
            "expected_source_revision": source.revision,
            "selections": [{"source_field_id": f.id, "expected_revision": f.revision,
                            "technical_key": "DEST_" + f.technical_key} for f in fields[:2]]}


def test_browse_and_select_scope_prefix_and_viewer():
    with synthetic_host() as (app, passwords, fixture):
        client = app.test_client()
        e, v = auth("editor", passwords["editor"]), auth("viewer", passwords["viewer"])
        assert client.get(BASE).status_code == 401
        page = client.get(BASE, headers=v)
        assert b"WAREHOUSE_ONLY" in page.data and b"OTHER_MODEL_ONLY" not in page.data
        assert b"New warehouse object" not in page.data
        assert client.get(BASE + "/new", headers=v).status_code == 403
        page = client.get(BASE + "/new", query_string={"source": fixture["orders"]},
                          headers=e, environ_overrides={"SCRIPT_NAME": "/apps/querybridge"})
        assert page.status_code == 200
        assert b"ORDER_ID" in page.data and b"NET_AMOUNT" in page.data
        assert fixture["warehouse_namespace"].encode() in page.data
        assert b"/apps/querybridge/design/databricks/api/preview" in page.data
        assert b"/apps/querybridge/static/v3-databricks.js" in page.data
        for invalid in (fixture["warehouse"], fixture["foreign"]):
            assert client.get(BASE + "/new", query_string={"source": invalid}, headers=e).status_code == 404
        assert client.get(BASE, query_string={"object": fixture["orders"]}, headers=e).status_code == 404


def test_preview_commit_and_lineage_read():
    with synthetic_host() as (app, passwords, fixture):
        client = app.test_client()
        e, v = auth("editor", passwords["editor"]), auth("viewer", passwords["viewer"])
        data = draft(fixture)
        assert client.post(BASE + "/api/preview", json=data, headers=e).status_code == 403
        # Source Manager token is not valid for QB-14.
        old = client.get("/design/sources/api/session", headers=e).json["csrf_token"]
        assert client.post(BASE + "/api/preview", json=data,
                           headers={**e, "X-CSRF-Token": old}).status_code == 403
        e["X-CSRF-Token"] = client.get(BASE + "/api/session", headers=e).json["csrf_token"]
        assert client.post(BASE + "/api/preview", json={**data, "actor": "spoof"}, headers=e).status_code == 400
        preview = client.post(BASE + "/api/preview", json=data, headers=e)
        assert preview.status_code == 200
        assert fixture["repo"].search_dictionary_objects(fixture["model"], "warehouse", query="PROJECTED") == []
        data["preview_digest"] = preview.json["preview_digest"]
        assert client.post(BASE + "/api/commit", json=data,
                           headers={**v, "X-CSRF-Token": e["X-CSRF-Token"]}).status_code == 403
        result = client.post(BASE + "/api/commit", json=data, headers=e)
        assert result.status_code == 201
        detail = client.get(BASE, query_string={"object": result.json["object"]["id"]}, headers=v)
        assert b"ORDERS.ORDER_ID" in detail.data and b"DEST_ORDER_ID" in detail.data
        assert client.post(BASE + "/api/commit", json=data, headers=e).status_code == 409


def test_both_read_grants_required_and_revocation():
    with synthetic_host() as (_, _, fixture):
        app = Flask(__name__, template_folder="../templates", static_folder="../static")
        app.secret_key = "synthetic-test-only"
        grants = {("source", "read"), ("warehouse", "read"), ("warehouse", "write")}
        app.register_blueprint(databricks_designer_blueprint(
            fixture["repo"], model_id=fixture["model"], identity=lambda: "editor",
            authorize=lambda actor, model, layer, operation: (layer, operation) in grants))
        client = app.test_client()
        token = client.get(BASE + "/api/session").json["csrf_token"]
        headers = {"X-CSRF-Token": token}
        data = draft(fixture)
        preview = client.post(BASE + "/api/preview", json=data, headers=headers)
        assert preview.status_code == 200
        data["preview_digest"] = preview.json["preview_digest"]
        grants.remove(("source", "read"))
        assert client.get(BASE).status_code == 403
        assert client.post(BASE + "/api/commit", json=data, headers=headers).status_code == 403
        grants.add(("source", "read"))
        grants.remove(("warehouse", "write"))
        assert client.get(BASE).status_code == 200
        assert client.post(BASE + "/api/commit", json=data, headers=headers).status_code == 403
