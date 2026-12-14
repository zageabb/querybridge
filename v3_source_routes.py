"""Opt-in QB-13 routes. Not registered by app.py; no implicit store or identity."""
from __future__ import annotations

from dataclasses import asdict
import secrets
import sqlite3

from flask import Blueprint, abort, g, jsonify, render_template, request, session

from v3_authoring import AuthoringDenied, DictionaryAuthoring
from v3_metadata import StoreError, StaleRevision, canonical_uuid, key

PAGE_SIZE = 50
TOKEN_KEY = "qb13_csrf"


def source_manager_blueprint(repository, *, model_id, identity, authorize):
    """Trusted host supplies existing V3 repository, fixed model and identity policy.

    identity() must resolve a verified authenticated principal server-side.
    Never derive it from a request header or a client-supplied actor without a
    separately secured authentication adapter. No default identity or grants.
    The host owns session secret, TLS, cookie settings and trusted proxy config.
    """
    model_id = canonical_uuid(model_id)
    if not callable(identity) or not callable(authorize):
        raise TypeError("Trusted identity and authorization providers required")
    service = DictionaryAuthoring(repository, authorize=authorize)
    bp = Blueprint("v3_sources", __name__, template_folder="templates")
    base = "/design/sources"

    @bp.before_request
    def authenticate():
        actor = identity()
        if actor is None:
            abort(401)
        try:
            g.qb13_actor = key(actor)
        except ValueError:
            abort(401)
        if authorize(g.qb13_actor, model_id, "source", "read") is not True:
            abort(403)

    @bp.after_request
    def no_cache(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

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

    def can_write():
        return authorize(g.qb13_actor, model_id, "source", "write") is True

    def csrf_token():
        binding = [g.qb13_actor, model_id]
        entry = session.get(TOKEN_KEY)
        if not isinstance(entry, dict) or entry.get("binding") != binding:
            entry = {"binding": binding, "token": secrets.token_urlsafe(32)}
            session[TOKEN_KEY] = entry
        return entry["token"]

    def checked_json(required, optional=()):
        if not can_write():
            abort(403)
        entry = session.get(TOKEN_KEY)
        supplied = request.headers.get("X-CSRF-Token", "")
        if (not isinstance(entry, dict)
                or entry.get("binding") != [g.qb13_actor, model_id]
                or not isinstance(entry.get("token"), str)
                or not supplied.isascii()
                or not secrets.compare_digest(entry["token"], supplied)):
            abort(403)
        if not request.is_json:
            abort(415)
        data = request.get_json()
        if (not isinstance(data, dict) or not set(required) <= set(data)
                or set(data) - set(required) - set(optional)):
            raise ValueError("Unexpected request shape")
        return data

    def cursor(first, second, *, integer=False):
        a, b = request.args.get(first), request.args.get(second)
        if a is None and b is None:
            return None
        if a is None or b is None:
            raise ValueError("Incomplete cursor")
        return (int(a) if integer else a, b)

    def selected_scope():
        namespace_id = request.args.get("namespace") or None
        if namespace_id is None:
            return None
        scope = repository.get_dictionary_namespace(model_id, "source", namespace_id)
        if scope is None:
            abort(404)
        return scope

    def search():
        query = request.args.get("q", "")
        scope = selected_scope()
        namespace_id = scope["id"] if scope else None
        after = cursor("after_name", "after_id")
        rows = service.search(actor=g.qb13_actor, model_id=model_id, layer="source",
                              query=query, namespace_id=namespace_id,
                              after=after, limit=PAGE_SIZE)
        return query, scope, rows

    def detail(object_id):
        value = repository.dictionary_detail(
            model_id, "source", object_id,
            after=cursor("after_position", "after_field", integer=True),
            limit=PAGE_SIZE)
        if value is None:
            abort(404)
        return value

    @bp.get(base)
    def screen():
        query, scope, objects = search()
        namespace_id = scope["id"] if scope else None
        selected = request.args.get("object")
        selected_detail = detail(selected) if selected else None
        if scope and selected_detail and selected_detail["object"]["namespace_id"] != namespace_id:
            abort(404)
        return render_template("v3_sources.html", query=query, namespace_id=namespace_id,
                               scope=scope, objects=objects, detail=selected_detail,
                               can_write=can_write(), page_size=PAGE_SIZE)

    @bp.get(base + "/scopes")
    def scopes():
        scope_query = request.args.get("scope_q", "")
        namespaces = repository.list_dictionary_namespaces(
            model_id, "source", query=scope_query,
            after_id=request.args.get("after_namespace"), limit=PAGE_SIZE)
        return render_template("v3_source_scopes.html", namespaces=namespaces,
                               scope_query=scope_query, page_size=PAGE_SIZE)

    @bp.get(base + "/new")
    def new_object():
        if not can_write():
            abort(403)
        scope = selected_scope()
        namespaces = [scope] if scope else repository.list_dictionary_namespaces(
            model_id, "source", after_id=request.args.get("after_namespace"), limit=PAGE_SIZE)
        return render_template("v3_source_create.html", namespaces=namespaces,
                               selected_scope=scope, page_size=PAGE_SIZE)

    @bp.get(base + "/api/objects")
    def objects():
        _, _, rows = search()
        return jsonify(objects=[asdict(row) for row in rows],
                       next_cursor=([rows[-1].technical_key, rows[-1].id]
                                    if len(rows) == PAGE_SIZE else None))

    @bp.get(base + "/api/objects/<object_id>")
    def object_detail(object_id):
        return jsonify(detail(object_id))

    @bp.get(base + "/api/session")
    def edit_session():
        return jsonify(can_write=can_write(), csrf_token=csrf_token() if can_write() else None)

    @bp.post(base + "/api/objects")
    def create():
        data = checked_json(("namespace_id", "technical_key", "kind", "fields"))
        obj, fields = service.create(actor=g.qb13_actor, model_id=model_id,
                                     layer="source", **data)
        return jsonify(object=asdict(obj), fields=[asdict(field) for field in fields]), 201

    @bp.post(base + "/api/objects/<object_id>/preview")
    def preview(object_id):
        data = checked_json(("expected_revision", "field_edits"), ("technical_key",))
        return jsonify(service.preview_edit(actor=g.qb13_actor, model_id=model_id,
                                            layer="source", object_id=object_id, **data))

    @bp.post(base + "/api/objects/<object_id>/commit")
    def commit(object_id):
        data = checked_json(("expected_revision", "field_edits", "preview_digest"),
                            ("technical_key",))
        return jsonify(service.commit_edit(actor=g.qb13_actor, model_id=model_id,
                                           layer="source", object_id=object_id, **data))

    return bp
