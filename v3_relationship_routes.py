"""Opt-in QB-18 JSON boundary; no app.py registration, HTML or implicit grants."""
from __future__ import annotations

from dataclasses import asdict
import secrets
import sqlite3

from flask import Blueprint, abort, g, jsonify, request, session, url_for
from werkzeug.exceptions import HTTPException

from v3_authoring import AuthoringDenied, RelationshipAuthoring
from v3_metadata import StoreError, StaleRevision, canonical_uuid, directory_layer, key

PAGE_SIZE = 50
MAX_BODY = 1024 * 1024
TOKEN_KEY = "qb18_csrf"
BASE = "/design/relationships/api"
CANDIDATE_FIELDS = ("upstream_layer", "relationship_id", "owner_namespace_id", "left_object_id", "right_object_id")
POLICY_FIELDS = (*CANDIDATE_FIELDS, "decision", "replacement_relationship_id", "evidence", "expected_revision")


def relationship_designer_blueprint(repository, *, model_id, identity, authorize):
    """Trusted host supplies existing repository, fixed model and verified actor.

    Host owns authentication, grant provider, session secret, TLS, cookies and
    trusted proxy boundaries. No caller-provided actor or model selection.
    """
    model_id = canonical_uuid(model_id)
    if not callable(identity) or not callable(authorize):
        raise TypeError("Trusted identity and authorization providers required")
    service = RelationshipAuthoring(repository, authorize=authorize)
    bp = Blueprint("v3_relationships", __name__)

    def permitted(layer, operation):
        return authorize(g.qb18_actor, model_id, directory_layer(layer), operation) is True

    def require_read(layer):
        if not permitted(layer, "read"):
            abort(403)
        return layer

    def require_inheritance():
        require_read("source")
        require_read("warehouse")

    @bp.before_request
    def authenticate():
        actor = identity()
        if actor is None:
            abort(401)
        try:
            g.qb18_actor = key(actor)
        except ValueError:
            abort(401)
        if not any(permitted(layer, "read") for layer in ("source", "warehouse")):
            abort(403)
        # Respect a stricter host-wide limit, but independently bound this API.
        current_limit = request.max_content_length
        request.max_content_length = MAX_BODY if current_limit is None else min(current_limit, MAX_BODY)

    @bp.after_request
    def no_cache(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @bp.errorhandler(HTTPException)
    def http_error(exc):
        codes = {400: "invalid_request", 401: "authentication_required", 403: "no_permission",
                 404: "not_found", 413: "request_too_large", 415: "json_required"}
        return jsonify(error=codes.get(exc.code, "request_failed")), exc.code

    @bp.errorhandler(AuthoringDenied)
    def denied(exc):
        return jsonify(error="no_permission"), 403

    @bp.errorhandler(StaleRevision)
    def stale(exc):
        return jsonify(error="stale_revision"), 409

    @bp.errorhandler(StoreError)
    @bp.errorhandler(sqlite3.IntegrityError)
    def conflict(exc):
        return jsonify(error="metadata_conflict"), 409

    @bp.errorhandler(ValueError)
    @bp.errorhandler(TypeError)
    @bp.errorhandler(KeyError)
    def invalid(exc):
        return jsonify(error="invalid_request"), 400

    @bp.errorhandler(sqlite3.Error)
    def unavailable(exc):
        return jsonify(error="metadata_unavailable"), 503

    def can_write(layer):
        return permitted(layer, "read") and permitted(layer, "write")

    def binding():
        return [g.qb18_actor, model_id]

    def csrf_token():
        entry = session.get(TOKEN_KEY)
        if (not isinstance(entry, dict) or entry.get("binding") != binding()
                or not isinstance(entry.get("token"), str)):
            entry = {"binding": binding(), "token": secrets.token_urlsafe(32)}
            session[TOKEN_KEY] = entry
        return entry["token"]

    def checked_json(required, *, layer):
        require_read(layer)
        if not can_write(layer):
            abort(403)
        entry = session.get(TOKEN_KEY)
        token = request.headers.get("X-CSRF-Token", "")
        if (not isinstance(entry, dict) or entry.get("binding") != binding()
                or not isinstance(entry.get("token"), str) or not token.isascii()
                or not secrets.compare_digest(entry["token"], token)):
            abort(403)
        if request.args:
            raise ValueError("Unexpected query parameters")
        if not request.is_json:
            abort(415)
        data = request.get_json()
        if not isinstance(data, dict) or set(data) != set(required):
            raise ValueError("Unexpected request fields")
        return data

    def query(required=(), optional=()):
        names = set(request.args)
        if (not set(required) <= names or not names <= set(required) | set(optional)
                or any(len(request.args.getlist(k)) != 1 for k in names)):
            raise ValueError("Unexpected or repeated query fields")
        return request.args.to_dict()

    def cursor(args, first, second, *, integer=False):
        a,b = args.get(first),args.get(second)
        if a is None and b is None:
            return None
        if a is None or b is None:
            raise ValueError("Incomplete cursor")
        return (int(a) if integer else a,b)

    def page_result(rows, cursor_fn):
        return cursor_fn(rows[-1]) if len(rows)==PAGE_SIZE else None

    @bp.get(BASE + "/session")
    def edit_session():
        query()
        layers = {layer:{"read":permitted(layer,"read"),"write":can_write(layer)}
                  for layer in ("source","warehouse")}
        inheritance = layers["source"]["read"] and layers["warehouse"]["read"]
        token = csrf_token() if any(value["write"] for value in layers.values()) else None
        return jsonify(layers=layers,can_inspect_inheritance=inheritance,
                       can_write_policy=inheritance and layers["warehouse"]["write"],csrf_token=token,
                       api_base=url_for("v3_relationships.edit_session").rsplit("/",1)[0])

    @bp.get(BASE + "/<layer>/namespaces")
    def namespaces(layer):
        require_read(layer)
        args = query(optional=("q","after_id"))
        rows = repository.list_dictionary_namespaces(model_id,layer,query=args.get("q",""),
                                                    after_id=args.get("after_id"),limit=PAGE_SIZE)
        return jsonify(namespaces=rows,next_cursor=page_result(rows,lambda row:row["id"]))

    @bp.get(BASE + "/<layer>/objects")
    def objects(layer):
        require_read(layer)
        args = query(optional=("q","namespace_id","after_name","after_id"))
        ns = args.get("namespace_id")
        if ns is not None and repository.get_dictionary_namespace(model_id,layer,ns) is None:
            abort(404)
        rows = service.search(actor=g.qb18_actor,model_id=model_id,layer=layer,query=args.get("q",""),
                              namespace_id=ns,after=cursor(args,"after_name","after_id"),limit=PAGE_SIZE)
        return jsonify(objects=[asdict(row) for row in rows],
                       next_cursor=page_result(rows,lambda row:[row.technical_key,row.id]))

    @bp.get(BASE + "/<layer>/objects/<object_id>")
    def object_detail(layer, object_id):
        require_read(layer)
        args = query(optional=("after_position","after_field"))
        detail = repository.dictionary_detail(model_id,layer,object_id,
            after=cursor(args,"after_position","after_field",integer=True),limit=PAGE_SIZE)
        if detail is None:
            abort(404)
        return jsonify(**detail,next_cursor=page_result(detail["fields"],lambda row:[row["ordinal_position"],row["id"]]))

    @bp.get(BASE + "/<layer>/relationships")
    def relationships(layer):
        require_read(layer)
        args = query(required=("owner_namespace_id",),optional=("after_id",))
        rows = service.list(actor=g.qb18_actor,model_id=model_id,layer=layer,
                            owner_namespace_id=args["owner_namespace_id"],after_id=args.get("after_id"),limit=PAGE_SIZE)
        return jsonify(relationships=rows,next_cursor=page_result(rows,lambda row:row["id"]))

    @bp.get(BASE + "/<layer>/relationships/<relationship_id>")
    def relationship_detail(layer, relationship_id):
        require_read(layer)
        query()
        detail = service.detail(actor=g.qb18_actor,model_id=model_id,layer=layer,relationship_id=relationship_id)
        if detail is None:
            abort(404)
        return jsonify(detail)

    @bp.post(BASE + "/<layer>/relationships/preview")
    def relationship_preview(layer):
        data = checked_json(("owner_namespace_id","definition"),layer=layer)
        return jsonify(service.preview(actor=g.qb18_actor,model_id=model_id,layer=layer,**data))

    @bp.post(BASE + "/<layer>/relationships/commit")
    def relationship_commit(layer):
        data = checked_json(("owner_namespace_id","definition","preview_digest"),layer=layer)
        return jsonify(service.commit(actor=g.qb18_actor,model_id=model_id,layer=layer,**data)),201

    @bp.get(BASE + "/inherited")
    def inherited():
        require_inheritance()
        args = query(required=CANDIDATE_FIELDS)
        return jsonify(service.inherited_candidate(actor=g.qb18_actor,model_id=model_id,**args))

    @bp.get(BASE + "/policies")
    def policies():
        require_inheritance()
        args = query(required=("owner_namespace_id",),optional=("after_id",))
        rows = service.list_policies(actor=g.qb18_actor,model_id=model_id,**args,limit=PAGE_SIZE)
        return jsonify(policies=rows,next_cursor=page_result(rows,lambda row:row["id"]))

    @bp.get(BASE + "/policies/resolve")
    def policy_resolve():
        require_inheritance()
        args = query(required=CANDIDATE_FIELDS)
        return jsonify(service.resolve_policy(actor=g.qb18_actor,model_id=model_id,**args))

    @bp.post(BASE + "/policies/preview")
    def policy_preview():
        require_inheritance()
        data = checked_json(POLICY_FIELDS,layer="warehouse")
        return jsonify(service.preview_policy(actor=g.qb18_actor,model_id=model_id,**data))

    @bp.post(BASE + "/policies/commit")
    def policy_commit():
        require_inheritance()
        data = checked_json((*POLICY_FIELDS,"preview_digest"),layer="warehouse")
        result = service.commit_policy(actor=g.qb18_actor,model_id=model_id,**data)
        return jsonify(result),201 if data["expected_revision"] is None else 200

    return bp
