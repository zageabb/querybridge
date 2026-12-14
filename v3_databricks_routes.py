"""Opt-in QB-14 direct projection routes; not registered by app.py."""
from __future__ import annotations

from dataclasses import asdict
import secrets
import sqlite3

from flask import Blueprint, abort, g, jsonify, render_template, request, session

from v3_authoring import AuthoringDenied, WarehouseProjection
from v3_metadata import StoreError, StaleRevision, canonical_uuid, key

PAGE_SIZE = 50
TOKEN_KEY = "qb14_csrf"


def databricks_designer_blueprint(repository, *, model_id, identity, authorize):
    """Trusted host supplies existing V3 repository, fixed model and identity policy.

    identity() must resolve a verified authenticated principal server-side.
    Never derive it from a request header or a client-supplied actor without a
    separately secured authentication adapter. No default identity or grants.
    The host owns session secret, TLS, cookie settings and trusted proxy config.
    """
    model_id = canonical_uuid(model_id)
    if not callable(identity) or not callable(authorize):
        raise TypeError("Trusted identity and authorization providers required")
    service = WarehouseProjection(repository, authorize=authorize)
    bp = Blueprint("v3_databricks", __name__, template_folder="templates")
    base = "/design/databricks"

    @bp.before_request
    def authenticate():
        actor = identity()
        if actor is None:
            abort(401)
        try:
            g.qb14_actor = key(actor)
        except ValueError:
            abort(401)
        if any(authorize(g.qb14_actor, model_id, layer, "read") is not True
               for layer in ("source", "warehouse")):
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
        return authorize(g.qb14_actor, model_id, "warehouse", "write") is True

    def csrf_token():
        binding = [g.qb14_actor, model_id]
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
                or entry.get("binding") != [g.qb14_actor, model_id]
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


    required_projection = ("namespace_id", "technical_key", "kind", "source_object_id",
                           "expected_source_revision", "selections")

    def search(layer):
        query = request.args.get("q", "")
        return query, service.search(
            actor=g.qb14_actor, model_id=model_id, layer=layer, query=query,
            after=cursor("after_name", "after_id"), limit=PAGE_SIZE)

    def get_detail(layer, identifier, *, after=None, limit=PAGE_SIZE):
        value = repository.dictionary_detail(model_id, layer, identifier,
                                             after=after, limit=limit)
        if value is None:
            abort(404)
        return value

    @bp.get(base)
    def screen():
        query, objects = search("warehouse")
        selected = request.args.get("object")
        detail = get_detail("warehouse", selected,
                            after=cursor("after_position", "after_field", integer=True)) if selected else None
        lineage = service.projection_lineage(actor=g.qb14_actor, model_id=model_id,
                                  target_object_id=selected,
                                  after_id=request.args.get("after_lineage"), limit=PAGE_SIZE) if selected else []
        return render_template("v3_databricks.html", query=query, objects=objects,
                               detail=detail, lineage=lineage, can_write=can_write(),
                               page_size=PAGE_SIZE)

    @bp.get(base + "/new")
    def new_projection():
        if not can_write():
            abort(403)
        query, objects = search("source")
        selected = request.args.get("source")
        detail = None
        too_many = False
        if selected:
            detail = get_detail("source", selected, limit=200)
            # Collect all eligible fields, not only the first page. Commit still
            # revalidates every selected field and the source object's revision.
            last = detail["fields"]
            while len(last) == 200:
                tail = last[-1]
                page = get_detail("source", selected,
                                  after=(tail["ordinal_position"], tail["id"]), limit=200)
                if page["object"] != detail["object"]:
                    raise StaleRevision("Source object changed while browsing")
                last = page["fields"]
                detail["fields"].extend(last)
                if len(detail["fields"]) > 1000:
                    too_many = True
                    detail["fields"] = []
                    break
            ids = [field["id"] for field in detail["fields"]]
            if len(ids) != len(set(ids)):
                raise StaleRevision("Source fields changed while browsing")
        namespaces = repository.list_dictionary_namespaces(
            model_id, "warehouse", after_id=request.args.get("after_namespace"), limit=PAGE_SIZE)
        return render_template("v3_databricks_new.html", query=query, objects=objects,
                               detail=detail, namespaces=namespaces, too_many=too_many,
                               page_size=PAGE_SIZE)

    @bp.get(base + "/api/session")
    def edit_session():
        return jsonify(can_write=can_write(), csrf_token=csrf_token() if can_write() else None)

    @bp.post(base + "/api/preview")
    def preview():
        data = checked_json(required_projection)
        return jsonify(service.preview(actor=g.qb14_actor, model_id=model_id, **data))

    @bp.post(base + "/api/commit")
    def commit():
        data = checked_json((*required_projection, "preview_digest"))
        return jsonify(service.commit(actor=g.qb14_actor, model_id=model_id, **data)), 201


    required_derived = ("namespace_id", "technical_key", "kind", "source_object_id",
                        "expected_source_revision", "mappings")

    @bp.post(base + "/api/derived/preview")
    def derived_preview():
        data = checked_json(required_derived)
        return jsonify(service.preview_derived(actor=g.qb14_actor, model_id=model_id, **data))

    @bp.post(base + "/api/derived/commit")
    def derived_commit():
        data = checked_json((*required_derived, "preview_digest"))
        return jsonify(service.commit_derived(actor=g.qb14_actor, model_id=model_id, **data)), 201

    return bp
