"""QB-18 Chromium HTTP checks against the disposable, same-origin test host.

No graphical QB-18 screen, live authentication, real proxy or database access.
The browser reads and mutates synthetic metadata through the protected API.
"""
from urllib.parse import urlencode

TEST_PREFIX = "/apps/querybridge"


def prepare_relationship_fixture(repo, model):
    """Create a separate fictional relationship scope after QB-13/14 checks."""
    actor = "fixture-setup"
    system = repo.create_system(model, "Relationship demo", actor=actor)
    instance = repo.create_instance(model, system, "Training", actor=actor)
    source = repo.create_namespace(model, instance, "source", schema_name="notices", actor=actor)
    warehouse = repo.create_namespace(model, instance, "warehouse", catalog="demo",
                                      schema_name="notices", actor=actor)

    def create(name, names):
        return repo.create_dictionary_object(
            model, source, "source", name, "table",
            [{"technical_key": n, "data_type": "STRING", "nullable": False}
             for n in names], actor=actor)

    left, lf = create("NOTICE_HEADER", ["TENANT", "NOTICE_ID", "ALT_ID"])
    right, rf = create("NOTICE_DETAIL", ["TENANT", "NOTICE_ID"])

    def project(obj, fields):
        args = (model, warehouse, "P_" + obj.technical_key, "view", obj.id, obj.revision)
        selections = [{"source_field_id": f.id, "expected_revision": f.revision,
                       "technical_key": "P_" + f.technical_key} for f in fields]
        preview = repo.preview_warehouse_projection(*args, selections)
        saved = repo.commit_warehouse_projection(
            *args, selections, preview_digest=preview["preview_digest"], actor=actor)
        return saved["object"]["id"]

    return {"source": source, "warehouse": warehouse,
            "left": left.id, "right": right.id,
            "target_left": project(left, lf), "target_right": project(right, rf)}


def _request(page, path, *, params=None, data=None, token=None, status=200):
    if params is not None:
        path += "?" + urlencode(params)
    result = page.evaluate("""async ({path, data, token}) => {
        const headers = {"Accept": "application/json"};
        if (data !== null) headers["Content-Type"] = "application/json";
        if (token !== null) headers["X-CSRF-Token"] = token;
        const res = await fetch(path, {method: data === null ? "GET" : "POST",
            credentials: "same-origin", headers,
            body: data === null ? undefined : JSON.stringify(data)});
        return {status: res.status, cache: res.headers.get("Cache-Control"),
                nosniff: res.headers.get("X-Content-Type-Options"),
                data: await res.json()};
    }""", {"path": path, "data": data, "token": token})
    assert result["status"] == status, (path, status, result["status"])
    assert result["cache"] == "no-store"
    assert result["nosniff"] == "nosniff"
    return result["data"]


def _definition(left, right, *, prefix="", name="NOTICE_LINK", composite=True):
    """Compose the request from the browser-retrieved current revision records."""
    lf = {f["technical_key"]: f for f in left["fields"]}
    rf = {f["technical_key"]: f for f in right["fields"]}

    def predicate(l, r, operator="="):
        a, b = lf[prefix + l], rf[prefix + r]
        return {"left_field_id": a["id"], "right_field_id": b["id"],
                "left_field_revision": a["revision"], "right_field_revision": b["revision"],
                "operator": operator}

    groups = [[predicate("TENANT", "TENANT"), predicate("NOTICE_ID", "NOTICE_ID")]]
    if composite:
        groups.append([predicate("TENANT", "TENANT"), predicate("ALT_ID", "NOTICE_ID", "<=")])
    lo, ro = left["object"], right["object"]
    return {"technical_key": name, "left_object_id": lo["id"], "right_object_id": ro["id"],
            "left_object_revision": lo["revision"], "right_object_revision": ro["revision"],
            "cardinality": "one_to_many", "review_state": "reviewed",
            "evidence": "Synthetic documented notice mapping", "groups": groups}


def manual_relationship_acceptance(page, viewer, origin, scope):
    from v3_relationship_routes import BASE

    # Both authenticated browser pages are already on the synthetic same origin.
    assert page.url.startswith(origin + "/") and viewer.url.startswith(origin + "/")
    session = _request(page, BASE + "/session")
    assert session["api_base"] == BASE
    assert session["layers"]["source"] == {"read": True, "write": True}
    token = session["csrf_token"]
    reader = _request(viewer, BASE + "/session")
    assert reader["csrf_token"] is None
    assert reader["layers"]["source"] == {"read": True, "write": False}
    directory = _request(page, BASE + "/source/objects",
                         params={"namespace_id": scope["source"], "q": "NOTICE"})
    assert {o["id"] for o in directory["objects"]} == {scope["left"], scope["right"]}
    left = _request(page, BASE + "/source/objects/" + scope["left"])
    right = _request(page, BASE + "/source/objects/" + scope["right"])
    _request(page, BASE + "/warehouse/objects/" + scope["left"], status=404)
    path = BASE + "/source/relationships"
    data = {"owner_namespace_id": scope["source"], "definition": _definition(left, right)}
    listing = {"owner_namespace_id": scope["source"]}
    assert _request(page, path, params=listing)["relationships"] == []
    _request(viewer, path + "/preview", data=data, token=token, status=403)
    _request(page, path + "/preview", data=data, token="bad-token", status=403)
    preview = _request(page, path + "/preview", data=data, token=token)
    assert preview["plan"]["group_semantics"] == "OR_of_AND"
    assert len(preview["plan"]["groups"]) == 2
    assert _request(page, path, params=listing)["relationships"] == []
    commit = {**data, "preview_digest": preview["preview_digest"]}
    saved = _request(page, path + "/commit", data=commit, token=token, status=201)
    _request(page, path + "/commit", data=commit, token=token, status=409)
    detail = _request(viewer, path + "/" + saved["id"])
    assert detail["groups"][1][1]["operator"] == "<="
    assert len(_request(viewer, path, params=listing)["relationships"]) == 1
    return saved["id"]


def policy_acceptance(page, viewer, origin, scope, relationship_id):
    from v3_relationship_routes import BASE

    assert page.url.startswith(origin + "/")
    # Test a real WSGI prefix mount and assert the API advertises that exact base.
    base = TEST_PREFIX + BASE
    session = _request(page, base + "/session")
    assert session["api_base"] == base and session["can_write_policy"]
    token = session["csrf_token"]
    reader = _request(viewer, base + "/session")
    assert reader["can_inspect_inheritance"] and not reader["can_write_policy"]
    candidate_scope = {"upstream_layer": "source", "relationship_id": relationship_id,
                       "owner_namespace_id": scope["warehouse"],
                       "left_object_id": scope["target_left"], "right_object_id": scope["target_right"]}
    candidate = _request(page, base + "/inherited", params=candidate_scope)
    assert candidate["status"] == "candidate" and not candidate["effective"]
    assert candidate["groups"][1][1]["operator"] == "<="
    resolve = base + "/policies/resolve"
    assert _request(viewer, resolve, params=candidate_scope)["status"] == "no_policy"
    data = {**candidate_scope, "decision": "inherit", "replacement_relationship_id": None,
            "evidence": "Synthetic reviewed inheritance", "expected_revision": None}
    path = base + "/policies"

    def preview_commit(body, status):
        preview = _request(page, path + "/preview", data=body, token=token)
        commit = {**body, "preview_digest": preview["preview_digest"]}
        return _request(page, path + "/commit", data=commit, token=token, status=status)

    _request(viewer, path + "/preview", data=data, token=token, status=403)
    preview = _request(page, path + "/preview", data=data, token=token)
    assert _request(viewer, resolve, params=candidate_scope)["status"] == "no_policy"
    _request(page, path + "/commit", data={**data, "evidence": "Changed after review",
             "preview_digest": preview["preview_digest"]}, token=token, status=409)
    assert _request(viewer, resolve, params=candidate_scope)["status"] == "no_policy"
    inherited = preview_commit(data, 201)
    effective = _request(viewer, resolve, params=candidate_scope)
    assert effective["effective"] and effective["effective_join"]["kind"] == "inherited"

    # A new independent reviewed local join blocks the selected inherited join.
    left = _request(page, base + "/warehouse/objects/" + scope["target_left"])
    right = _request(page, base + "/warehouse/objects/" + scope["target_right"])
    local = {"owner_namespace_id": scope["warehouse"],
             "definition": _definition(left, right, prefix="P_", name="LOCAL_NOTICE_LINK", composite=False)}
    manual = base + "/warehouse/relationships"
    preview = _request(page, manual + "/preview", data=local, token=token)
    saved = _request(page, manual + "/commit",
                     data={**local, "preview_digest": preview["preview_digest"]}, token=token, status=201)
    assert not _request(viewer, resolve, params=candidate_scope)["effective"]
    override = {**data, "decision": "override", "replacement_relationship_id": saved["id"],
                "expected_revision": inherited["revision"], "evidence": "Reviewed local alternative"}
    overridden = preview_commit(override, 200)
    effective = _request(viewer, resolve, params=candidate_scope)
    assert effective["effective"] and effective["effective_join"]["relationship_id"] == saved["id"]
    exclude = {**override, "decision": "exclude", "replacement_relationship_id": None,
               "expected_revision": overridden["revision"], "evidence": "Excluded for this scope"}
    preview_commit(exclude, 200)
    current = _request(viewer, resolve, params=candidate_scope)
    assert current["status"] == "excluded" and not current["effective"]
    plans = _request(viewer, path, params={"owner_namespace_id": scope["warehouse"]})
    assert len(plans["policies"]) == 1 and plans["policies"][0]["decision"] == "exclude"
    # Upstream relation preserved and direct URL sees the same policy state.
    assert _request(viewer, BASE + "/source/relationships/" + relationship_id)["id"] == relationship_id
    assert _request(viewer, BASE + "/policies/resolve", params=candidate_scope)["status"] == "excluded"
