import base64

import pytest

from scripts.v3_source_test_host import synthetic_host, main, BASE


def headers(user, password):
    encoded = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": "Basic " + encoded}


def test_synthetic_host_credentials_scope_and_cleanup():
    with synthetic_host() as (app, passwords, fixture):
        client = app.test_client()
        path = fixture["repo"].path
        assert path.exists()
        assert passwords["editor"] != passwords["viewer"]
        assert client.get(BASE).status_code == 401
        assert client.get(BASE, headers=headers("editor", "wrong")).status_code == 401
        assert client.get(BASE, headers={"X-Remote-User": "editor"}).status_code == 401
        auth = headers("editor", passwords["editor"])
        result = client.get(BASE, headers=auth)
        assert result.status_code == 200
        assert b"ORDERS" in result.data and b"ORDER_STATUS" in result.data
        assert b"WAREHOUSE_ONLY" not in result.data and b"OTHER_MODEL_ONLY" not in result.data
        for key in ("warehouse", "foreign"):
            assert client.get(BASE + "/api/objects/" + fixture[key],
                              headers=auth).status_code == 404
        assert client.get("/").status_code == 401
        assert client.get("/", headers=auth).status_code == 404
    assert not path.exists()


def test_loopback_and_host_validation():
    with synthetic_host() as (app, passwords, _):
        client = app.test_client()
        auth = headers("editor", passwords["editor"])
        assert client.get(BASE, headers=auth,
                          environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403
        assert client.get(BASE, headers={**auth, "Host": "untrusted.example"}).status_code == 400
        assert client.get(BASE, headers={**auth, "X-Forwarded-For": "192.0.2.1"},
                          environ_overrides={"REMOTE_ADDR": "127.0.0.1"}).status_code == 200


def test_editor_preview_commit_and_viewer_denial():
    with synthetic_host() as (app, passwords, fixture):
        editor, viewer = app.test_client(), app.test_client()
        e = headers("editor", passwords["editor"])
        v = headers("viewer", passwords["viewer"])
        target = BASE + "/api/objects/" + fixture["orders"]
        detail = editor.get(target, headers=e).json
        field = next(f for f in detail["fields"] if f["id"] == fixture["amount"])
        args = {"expected_revision": detail["object"]["revision"], "field_edits": [
            {"field_id": field["id"], "expected_revision": field["revision"],
             "changes": {"display_name": "Updated amount", "nullable": False}}]}
        token = editor.get(BASE + "/api/session", headers=e).json["csrf_token"]
        assert token
        assert viewer.get(BASE + "/api/session", headers=v).json == {
            "can_write": False, "csrf_token": None}
        assert b'id="qb13-authoring"' not in viewer.get(
            BASE, query_string={"object": fixture["orders"]}, headers=v).data
        assert editor.post(target + "/preview", headers=e, json=args).status_code == 403
        assert viewer.post(target + "/preview", headers={**v, "X-CSRF-Token": token},
                           json=args).status_code == 403
        e["X-CSRF-Token"] = token
        preview = editor.post(target + "/preview", headers=e, json=args)
        assert preview.status_code == 200
        assert fixture["repo"].get_field(fixture["model"], field["id"]).display_name == "Net amount"
        args["preview_digest"] = preview.json["preview_digest"]
        assert editor.post(target + "/commit", headers=e, json=args).status_code == 200
        assert editor.post(target + "/commit", headers=e, json=args).status_code == 409
        saved = viewer.get(target, headers=v).json
        updated = next(f for f in saved["fields"] if f["id"] == field["id"])
        assert updated["display_name"] == "Updated amount" and updated["nullable"] is False


def test_fresh_invocation_has_new_store_and_credentials():
    with synthetic_host() as (a, first, fixture1):
        with synthetic_host() as (b, second, fixture2):
            assert first != second
            assert a.secret_key != b.secret_key
            assert a.config["SESSION_COOKIE_NAME"] != b.config["SESSION_COOKIE_NAME"]
            assert fixture1["repo"].path != fixture2["repo"].path
            assert b.test_client().get(BASE, headers=headers("editor", first["editor"])).status_code == 401


def test_cli_requires_confirmation_and_rejects_bind_or_store_arguments():
    for args in ([], ["--confirm-synthetic-only", "--port", "80"],
                 ["--confirm-synthetic-only", "--host", "0.0.0.0"],
                 ["--confirm-synthetic-only", "--database", "existing.sqlite"]):
        with pytest.raises(SystemExit) as exc:
            main(args)
        assert exc.value.code == 2


def test_relationship_api_test_host_scope_csrf_and_prefix():
    from v3_relationship_routes import BASE as relationship_base

    with synthetic_host() as (app, passwords, fixture):
        editor, viewer = app.test_client(), app.test_client()
        e = headers("editor", passwords["editor"])
        v = headers("viewer", passwords["viewer"])
        session_path = relationship_base + "/session"
        assert editor.get(session_path).status_code == 401
        assert editor.get(session_path, headers={"X-Remote-User": "editor"}).status_code == 401
        assert editor.get(session_path, headers=e,
                          environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403
        session = editor.get(session_path, headers=e).json
        assert session["can_write_policy"] is True
        qb13_token = editor.get(BASE + "/api/session", headers=e).json["csrf_token"]
        assert qb13_token != session["csrf_token"]
        path = relationship_base + "/source/relationships/preview"
        assert editor.post(path, headers={**e, "X-CSRF-Token": qb13_token}, json={}).status_code == 403
        assert viewer.post(path, headers={**v, "X-CSRF-Token": session["csrf_token"]},
                           json={}).status_code == 403
        assert viewer.get(session_path, headers=v).json["csrf_token"] is None
        prefix = "/apps/querybridge"
        mounted = editor.get(session_path, headers=e, environ_overrides={"SCRIPT_NAME": prefix})
        assert mounted.json["api_base"] == prefix + relationship_base
        detail = relationship_base + "/source/objects/"
        assert editor.get(detail + fixture["orders"], headers=e).status_code == 200
        assert editor.get(detail + fixture["foreign"], headers=e).status_code == 404
        assert editor.get(detail + fixture["warehouse"], headers=e).status_code == 404
