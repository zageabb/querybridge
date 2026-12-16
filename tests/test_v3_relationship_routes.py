"""HTTP boundary for QB-18, synthetic metadata only."""
import copy
from uuid import uuid4

from flask import Flask

from test_v3_relationship_inheritance import RelationshipInheritanceFixture
from v3_relationship_routes import BASE, MAX_BODY, relationship_designer_blueprint


class RelationshipRouteTests(RelationshipInheritanceFixture):
    def setUp(self):
        super().setUp()
        self.actor = "editor"
        (self.target_l, self.target_lf), (self.target_r, self.target_rf) = self.pair()
        self.app = Flask(__name__)
        self.app.config.update(TESTING=True, SECRET_KEY="synthetic-test-secret")
        self.app.register_blueprint(relationship_designer_blueprint(
            self.repo, model_id=self.model, identity=lambda: self.actor,
            authorize=lambda a, m, l, o: m == self.model and (
                (a == "editor" and (l, o) in self.grants) or
                (a == "viewer" and o == "read"))))
        self.client = self.app.test_client()

    def get(self, path, **kwargs):
        return self.client.get(BASE + path, **kwargs)

    def token(self):
        return self.get("/session").get_json()["csrf_token"]

    def post(self, path, data, token):
        return self.client.post(BASE + path, json=data, headers={"X-CSRF-Token": token or ""})

    def manual(self):
        definition = copy.deepcopy(self.definition)
        definition.update(technical_key="ALTERNATE", groups=definition["groups"][:1])
        return {"owner_namespace_id": self.source, "definition": definition}

    def scope(self):
        return dict(upstream_layer="source", relationship_id=self.relation["id"],
                    owner_namespace_id=self.warehouse, left_object_id=self.target_l.id,
                    right_object_id=self.target_r.id)

    def policy(self):
        return {**self.scope(), "decision": "inherit", "replacement_relationship_id": None,
                "evidence": "Reviewed synthetic mapping", "expected_revision": None}

    def test_authentication_read_only_and_layer_permissions(self):
        self.actor = None
        response = self.get("/session")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.get_json()["error"], "authentication_required")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.actor = "stranger"
        self.assertEqual(self.get("/source/namespaces").status_code, 403)
        self.actor = "viewer"
        session = self.get("/session").get_json()
        self.assertIsNone(session["csrf_token"])
        self.assertFalse(session["can_write_policy"])
        self.assertEqual(self.get("/source/namespaces").status_code, 200)
        self.assertEqual(self.post("/source/relationships/preview", self.manual(), "").status_code, 403)
        self.actor = "editor"
        self.grants.discard(("source", "read"))
        self.assertEqual(self.get("/source/namespaces").status_code, 403)
        self.assertEqual(self.get("/warehouse/namespaces").status_code, 200)
        self.assertEqual(self.get("/inherited", query_string=self.scope()).status_code, 403)
        self.assertFalse(self.get("/session").get_json()["can_write_policy"])

    def test_fixed_model_scope_reads_and_prefix(self):
        response = self.get("/session", environ_overrides={"SCRIPT_NAME": "/apps/querybridge"})
        self.assertEqual(response.get_json()["api_base"], "/apps/querybridge" + BASE)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        namespaces = self.get("/source/namespaces").get_json()["namespaces"]
        self.assertEqual([n["id"] for n in namespaces], [self.source])
        objects = self.get("/source/objects", query_string={"namespace_id": self.source, "q": "LEFT"}).get_json()["objects"]
        self.assertEqual([o["id"] for o in objects], [self.left.id])
        detail = self.get("/source/objects/" + self.left.id).get_json()
        self.assertEqual(detail["object"]["id"], self.left.id)
        self.assertEqual({f["id"] for f in detail["fields"]}, {f.id for f in self.lfields})
        self.assertEqual(self.get("/warehouse/objects/" + self.left.id).status_code, 404)
        self.assertEqual(self.get("/source/objects", query_string={"namespace_id": self.warehouse}).status_code, 404)
        self.assertEqual(self.get("/source/objects/" + str(uuid4())).status_code, 404)
        relations = self.get("/source/relationships", query_string={"owner_namespace_id": self.source}).get_json()["relationships"]
        self.assertEqual([r["id"] for r in relations], [self.relation["id"]])
        relation = self.get("/source/relationships/" + self.relation["id"]).get_json()
        self.assertEqual(relation["groups"][0][1]["operator"], "<=")
        self.assertEqual(self.get("/warehouse/relationships/" + self.relation["id"]).status_code, 404)

    def test_strict_query_body_size_and_csrf(self):
        token = self.token()
        path = "/source/relationships/preview"
        before = self.counts()
        self.assertEqual(self.post(path, self.manual(), "invalid").status_code, 403)
        self.assertEqual(self.post(path, {**self.manual(), "actor": "setup"}, token).status_code, 400)
        self.assertEqual(self.post(path, {**self.manual(), "model_id": self.model}, token).status_code, 400)
        self.assertEqual(self.client.post(BASE + path, data="not json",
            headers={"X-CSRF-Token": token}).status_code, 415)
        self.assertEqual(self.client.post(BASE + path, data="{" + " " * MAX_BODY,
            content_type="application/json", headers={"X-CSRF-Token": token}).status_code, 413)
        self.assertEqual(self.get("/source/objects?q=LEFT&q=RIGHT").status_code, 400)
        self.assertEqual(self.get("/source/objects?after_name=LEFT").status_code, 400)
        self.assertEqual(self.get("/source/objects?model_id=" + self.model).status_code, 400)
        self.assertEqual(self.get("/application/objects").status_code, 400)
        self.assertEqual(self.counts(), before)

    def test_csrf_bound_to_current_actor_model_and_live_grant(self):
        token = self.token()
        with self.client.session_transaction() as session:
            session["qb18_csrf"]["binding"] = ["editor", str(uuid4())]
            session.modified = True
        self.assertEqual(self.post("/source/relationships/preview", self.manual(), token).status_code, 403)
        new_token = self.token()
        self.assertNotEqual(token, new_token)
        with self.client.session_transaction() as session:
            session["qb18_csrf"]["binding"] = ["different-actor", self.model]
            session.modified = True
        self.assertEqual(self.post("/source/relationships/preview", self.manual(), new_token).status_code, 403)
        token = self.token()
        self.grants.discard(("source", "write"))
        self.assertEqual(self.post("/source/relationships/preview", self.manual(), token).status_code, 403)

    def test_manual_preview_commit_and_duplicate(self):
        data, token = self.manual(), self.token()
        before = self.counts()
        preview = self.post("/source/relationships/preview", data, token)
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(self.counts(), before)
        commit = {**data, "preview_digest": preview.get_json()["preview_digest"]}
        saved = self.post("/source/relationships/commit", commit, token)
        self.assertEqual(saved.status_code, 201)
        self.assertEqual(self.get("/source/relationships/" + saved.get_json()["id"]).status_code, 200)
        self.assertEqual(self.counts()["v3_relationship"], before["v3_relationship"] + 1)
        self.assertEqual(self.post("/source/relationships/commit", commit, token).status_code, 409)

    def test_stale_and_revoked_commit(self):
        data, token = self.manual(), self.token()
        preview = self.post("/source/relationships/preview", data, token).get_json()
        commit = {**data, "preview_digest": preview["preview_digest"]}
        before = self.counts()
        self.grants.discard(("source", "write"))
        self.assertEqual(self.post("/source/relationships/commit", commit, token).status_code, 403)
        self.grants.add(("source", "write"))
        self.repo.update_field(self.model, self.lfields[0].id, expected_revision=0,
                               changes={"description": "Changed"}, actor="setup")
        after = self.counts()
        response = self.post("/source/relationships/commit", commit, token)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.counts(), after)
        self.assertEqual(before["v3_relationship"], after["v3_relationship"])

    def test_inherited_policy_preview_commit_and_exclude(self):
        scope, data, token = self.scope(), self.policy(), self.token()
        before = self.counts()
        candidate = self.get("/inherited", query_string=scope).get_json()
        self.assertEqual(candidate["status"], "candidate")
        self.assertFalse(candidate["effective"])
        self.assertEqual(self.get("/policies/resolve", query_string=scope).get_json()["status"], "no_policy")
        preview = self.post("/policies/preview", data, token)
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(self.counts(), before)
        saved = self.post("/policies/commit", {**data, "preview_digest": preview.get_json()["preview_digest"]}, token)
        self.assertEqual(saved.status_code, 201)
        current = self.get("/policies/resolve", query_string=scope).get_json()
        self.assertTrue(current["effective"])
        self.assertEqual(current["effective_join"]["groups"][0][1]["operator"], "<=")
        excluded = {**data, "decision": "exclude", "expected_revision": saved.get_json()["revision"]}
        preview = self.post("/policies/preview", excluded, token).get_json()
        saved = self.post("/policies/commit", {**excluded, "preview_digest": preview["preview_digest"]}, token)
        self.assertEqual(saved.status_code, 200)
        self.assertFalse(self.get("/policies/resolve", query_string=scope).get_json()["effective"])
        self.assertEqual(self.get("/policies", query_string={"owner_namespace_id": self.warehouse}).get_json()["policies"][0]["decision"], "exclude")

    def test_policy_requires_both_reads_and_warehouse_write_and_fresh_evidence(self):
        data, token = self.policy(), self.token()
        preview = self.post("/policies/preview", data, token).get_json()
        commit = {**data, "preview_digest": preview["preview_digest"]}
        self.grants.discard(("warehouse", "write"))
        self.assertEqual(self.post("/policies/commit", commit, token).status_code, 403)
        self.grants.add(("warehouse", "write"))
        self.grants.discard(("source", "read"))
        self.assertEqual(self.post("/policies/commit", commit, token).status_code, 403)
        self.grants.add(("source", "read"))
        self.repo.update_field(self.model, self.target_lf[0].id, expected_revision=0,
                               changes={"description": "Changed"}, actor="setup")
        self.assertEqual(self.post("/policies/commit", commit, token).status_code, 409)
        self.assertEqual(self.get("/policies", query_string={"owner_namespace_id": self.warehouse}).get_json()["policies"], [])
