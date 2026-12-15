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


def test_derived_routes_and_grouped_lineage():
    with synthetic_host() as (app, passwords, fixture):
        client = app.test_client()
        e, v = auth("editor", passwords["editor"]), auth("viewer", passwords["viewer"])
        data = draft(fixture)
        selections = data.pop("selections")
        inputs = [{k: value for k, value in field.items() if k != "technical_key"} for field in selections]
        data["mappings"] = [
            {"kind": "direct", "technical_key": "ID_ALIAS", "inputs": [inputs[0]]},
            {"kind": "derived", "technical_key": "TOTAL", "inputs": inputs,
             "expression": "<script>alert(1)</script>", "data_type": "DECIMAL", "nullable": None}]
        path = BASE + "/api/derived"
        assert client.post(path + "/preview", headers=e, json=data).status_code == 403
        e["X-CSRF-Token"] = client.get(BASE + "/api/session", headers=e).json["csrf_token"]
        assert client.post(path + "/preview", headers=e, json={**data, "model_id": fixture["model"]}).status_code == 400
        preview = client.post(path + "/preview", headers=e, json=data)
        assert preview.status_code == 200
        data["preview_digest"] = preview.json["preview_digest"]
        assert client.post(path + "/commit", headers={**v, "X-CSRF-Token": e["X-CSRF-Token"]}, json=data).status_code == 403
        result = client.post(path + "/commit", headers=e, json=data)
        assert result.status_code == 201
        page = client.get(BASE, headers=v, query_string={"object": result.json["object"]["id"]})
        assert b"TOTAL" in page.data and b"Calculated" in page.data
        assert b"ORDERS.ORDER_ID" in page.data and b"ORDERS.NET_AMOUNT" in page.data
        assert b"&lt;script&gt;alert(1)&lt;/script&gt;" in page.data
        assert b"<script>alert(1)</script>" not in page.data
        assert b"not executed or SQL-validated" in page.data


def test_calculated_editor_prefix_and_stale_input():
    with synthetic_host() as (app, passwords, fixture):
        client = app.test_client()
        e = auth("editor", passwords["editor"])
        page = client.get(BASE + "/new", query_string={"source": fixture["orders"]}, headers=e,
                          environ_overrides={"SCRIPT_NAME": "/apps/querybridge"})
        assert b"/apps/querybridge/design/databricks/api/derived/preview" in page.data
        assert b"qb14-calculated-template" in page.data
        e["X-CSRF-Token"] = client.get(BASE + "/api/session", headers=e).json["csrf_token"]
        data = draft(fixture)
        inputs = [{k: v for k, v in field.items() if k != "technical_key"} for field in data.pop("selections")]
        data["mappings"] = [{"kind": "derived", "technical_key": "TOTAL", "inputs": inputs,
                             "expression": "NET_AMOUNT", "data_type": "DECIMAL", "nullable": None}]
        preview = client.post(BASE + "/api/derived/preview", json=data, headers=e)
        assert preview.status_code == 200
        field = inputs[1]
        fixture["repo"].update_field(fixture["model"], field["source_field_id"], actor="setup",
                                     expected_revision=field["expected_revision"], changes={"description": "Changed"})
        data["preview_digest"] = preview.json["preview_digest"]
        assert client.post(BASE + "/api/derived/commit", json=data, headers=e).status_code == 409
        assert fixture["repo"].search_dictionary_objects(fixture["model"], "warehouse", query="PROJECTED") == []


def test_chain_routes_and_scope_navigation():
    with synthetic_host() as (app, passwords, fixture):
        client = app.test_client()
        repo, model = fixture["repo"], fixture["model"]
        e, v = auth("editor", passwords["editor"]), auth("viewer", passwords["viewer"])
        first = draft(fixture)
        e["X-CSRF-Token"] = client.get(BASE + "/api/session", headers=e).json["csrf_token"]
        preview = client.post(BASE + "/api/preview", json=first, headers=e)
        first["preview_digest"] = preview.json["preview_digest"]
        raw = client.post(BASE + "/api/commit", json=first, headers=e).json
        raw_id = raw["object"]["id"]
        warehouse = fixture["warehouse_namespace"]
        other = repo.create_system(model, "Curated warehouse", actor="setup")
        instance = repo.create_instance(model, other, "Curated instance", actor="setup")
        target_ns = repo.create_namespace(model, instance, "warehouse", catalog="curated", schema_name="reporting", actor="setup")
        path = BASE + "/new"
        args = {"upstream_layer": "warehouse", "upstream_namespace": warehouse, "source": raw_id}
        page = client.get(path, query_string=args, headers=e, environ_overrides={"SCRIPT_NAME": "/apps/querybridge"})
        assert page.status_code == 200
        assert b"DEST_ORDER_ID" in page.data
        assert b'data-upstream-layer="warehouse"' in page.data
        assert b"/apps/querybridge/design/databricks/api/chain/preview" in page.data
        assert client.get(path, headers=v, query_string=args).status_code == 403
        assert client.get(path, headers=e, query_string={**args, "upstream_namespace": target_ns}).status_code == 404
        assert client.get(path, headers=e, query_string={**args, "source": fixture["orders"]}).status_code == 404
        assert client.get(path, headers=e, query_string={**args, "source": fixture["foreign"]}).status_code == 404
        assert client.get(path, headers=e, query_string={**args, "upstream_layer": "native"}).status_code == 400
        body = {"namespace_id": target_ns, "technical_key": "CURATED", "kind": "view",
                "upstream_object_id": raw_id, "expected_upstream_revision": 0,
                "mappings": [{"kind": "direct", "technical_key": "ORDER_KEY",
                              "inputs": [{"source_field_id": raw["fields"][0]["id"], "expected_revision": 0}]}]}
        api = BASE + "/api/chain"
        assert client.post(api + "/preview", headers=auth("editor", passwords["editor"]), json=body).status_code == 403
        assert client.post(api + "/preview", headers=e, json={**body, "actor":"spoof"}).status_code == 400
        plan = client.post(api + "/preview", headers=e, json=body)
        assert plan.status_code == 200
        assert repo.list_objects(model, target_ns) == []
        body["preview_digest"] = plan.json["preview_digest"]
        assert client.post(api + "/commit", headers={**v, "X-CSRF-Token": e["X-CSRF-Token"]}, json=body).status_code == 403
        result = client.post(api + "/commit", headers=e, json=body)
        assert result.status_code == 201
        target_id = result.json["object"]["id"]
        page = client.get(BASE, headers=v, query_string={"object": target_id})
        assert b"PROJECTED.DEST_ORDER_ID" in page.data
        assert ("/design/databricks?object=" + raw_id).encode() in page.data
        upstream = client.get(BASE, headers=v, query_string={"object": raw_id})
        assert b"ORDERS.ORDER_ID" in upstream.data
        assert ("/design/sources?object=" + fixture["orders"]).encode() in upstream.data
        assert b"Use as upstream" not in upstream.data


def test_chain_cycle_rejected_at_http_boundary():
    with synthetic_host() as (app, passwords, fixture):
        client = app.test_client()
        repo, model = fixture["repo"], fixture["model"]
        e = auth("editor", passwords["editor"])
        e["X-CSRF-Token"] = client.get(BASE + "/api/session", headers=e).json["csrf_token"]
        data = draft(fixture)
        preview = client.post(BASE + "/api/preview", headers=e, json=data)
        data["preview_digest"] = preview.json["preview_digest"]
        raw = client.post(BASE + "/api/commit", headers=e, json=data).json
        field = raw["fields"][0]["id"]
        body = {"namespace_id": fixture["warehouse_namespace"], "technical_key": "CHAIN",
                "kind": "view", "upstream_object_id": raw["object"]["id"],
                "expected_upstream_revision": 0,
                "mappings": [{"kind":"direct","technical_key":"ID",
                              "inputs":[{"source_field_id":field,"expected_revision":0}]}]}
        plan = client.post(BASE + "/api/chain/preview", headers=e, json=body)
        assert plan.status_code == 200
        with repo._connection(read_only=False) as conn:
            conn.execute("UPDATE v3_lineage_input SET source_field_id=? WHERE lineage_id=?",
                         (field, raw["lineage"][0]["id"]))
        assert client.post(BASE + "/api/chain/preview", headers=e, json=body).status_code == 409
        body["preview_digest"] = plan.json["preview_digest"]
        assert client.post(BASE + "/api/chain/commit", headers=e, json=body).status_code == 409
        assert repo.search_dictionary_objects(model, "warehouse", query="CHAIN") == []


def test_multi_picker_and_protected_mapping():
    with synthetic_host() as (app, passwords, fixture):
        client = app.test_client()
        repo, model = fixture["repo"], fixture["model"]
        editor, viewer = auth("editor", passwords["editor"]), auth("viewer", passwords["viewer"])
        ns = fixture["warehouse_namespace"]
        obj, fields = repo.create_dictionary_object(model, ns, "warehouse", "PRICES", "table",
            [{"technical_key":"PRICE","data_type":"DECIMAL"}], actor="setup")
        tokens = ["source:" + fixture["orders"], "warehouse:" + obj.id]
        path = BASE + "/multi/new"
        assert client.get(path, headers=viewer).status_code == 403
        page = client.get(path, headers=editor, query_string={"upstream":tokens, "edit":"1"},
                          environ_overrides={"SCRIPT_NAME":"/apps/querybridge"})
        assert page.status_code == 200
        assert b'data-multi-mode="yes"' in page.data and b"PRICES.PRICE" in page.data
        assert b"/apps/querybridge/design/databricks/api/multi/preview" in page.data
        assert client.get(path, headers=editor, query_string={"upstream":[tokens[0],tokens[0]]}).status_code == 400
        assert client.get(path, headers=editor, query_string={"upstream":["source:"+fixture["foreign"]]}).status_code == 404
        assert client.get(path, headers=editor, query_string={"upstream":["warehouse:"+fixture["orders"]]}).status_code == 404
        body = {"namespace_id":ns,"technical_key":"MULTI","kind":"view",
                "upstream_objects":[{"object_id":fixture["orders"],"layer":"source","expected_revision":0},
                                    {"object_id":obj.id,"layer":"warehouse","expected_revision":0}],
                "mappings":[{"kind":"derived","technical_key":"VALUE","data_type":"DECIMAL","nullable":None,
                             "expression":"ORDERS.NET_AMOUNT * PRICES.PRICE",
                             "inputs":[{"source_field_id":fixture["amount"],"expected_revision":0},
                                       {"source_field_id":fields[0].id,"expected_revision":0}]}]}
        api = BASE + "/api/multi"
        assert client.post(api+"/preview",headers=editor,json=body).status_code == 403
        editor["X-CSRF-Token"] = client.get(BASE+"/api/session",headers=editor).json["csrf_token"]
        assert client.post(api+"/preview",headers=editor,json={**body,"actor":"spoof"}).status_code == 400
        plan = client.post(api+"/preview",headers=editor,json=body)
        assert plan.status_code == 200
        assert repo.search_dictionary_objects(model,"warehouse",query="MULTI") == []
        body["preview_digest"] = plan.json["preview_digest"]
        assert client.post(api+"/commit",headers={**viewer,"X-CSRF-Token":editor["X-CSRF-Token"]},json=body).status_code == 403
        result = client.post(api+"/commit",headers=editor,json=body)
        assert result.status_code == 201
        page = client.get(BASE,headers=viewer,query_string={"object":result.json["object"]["id"]})
        assert b"ORDERS.NET_AMOUNT" in page.data and b"PRICES.PRICE" in page.data
