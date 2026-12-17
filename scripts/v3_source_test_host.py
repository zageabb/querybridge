"""Explicitly local, disposable QB-13 browser acceptance host.

Never import this as a production WSGI application or expose it through UDA.
No existing store, database path, user account or bind address is accepted.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from pathlib import Path
import secrets
import tempfile

from flask import Flask, Response, abort, request
from werkzeug.serving import make_server

from v3_metadata import SQLiteMetadataRepository
from v3_source_routes import source_manager_blueprint
from v3_databricks_routes import databricks_designer_blueprint
from v3_relationship_routes import relationship_designer_blueprint

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PORT = 5186
BASE = "/design/sources"


@contextmanager
def synthetic_host():
    """All state is new and private to this invocation, including credentials."""
    with tempfile.TemporaryDirectory(prefix="qb13-acceptance-") as tmp:
        repo = SQLiteMetadataRepository.create(Path(tmp) / "fixture.sqlite")
        actor = "fixture-setup"
        model = repo.create_model("Example workspace", actor=actor)
        system = repo.create_system(model, "ERP demo", actor=actor)
        instance = repo.create_instance(model, system, "Production", actor=actor)
        ns = repo.create_namespace(model, instance, "source", catalog="erp",
                                   schema_name="procurement", actor=actor)
        orders, fields = repo.create_dictionary_object(
            model, ns, "source", "ORDERS", "table", [
                {"technical_key": "ORDER_ID", "display_name": "Order ID",
                 "data_type": "STRING", "nullable": False, "ordinal_position": 1,
                 "description": "Order identifier"},
                {"technical_key": "NET_AMOUNT", "display_name": "Net amount",
                 "data_type": "DECIMAL(18,2)", "nullable": None, "ordinal_position": 2,
                 "description": "Net value before tax"},
                {"technical_key": "CURRENCY", "display_name": "Currency",
                 "data_type": "STRING", "nullable": False, "ordinal_position": 3},
                {"technical_key": "CREATED_AT", "data_type": "TIMESTAMP",
                 "ordinal_position": 4},
            ], actor=actor)
        repo.create_dictionary_object(model, ns, "source", "ORDER_ITEMS", "table",
            [{"technical_key": "ORDER_ID", "ordinal_position": 1},
             {"technical_key": "ITEM_ID", "ordinal_position": 2}], actor=actor)
        repo.create_dictionary_object(model, ns, "source", "ORDER_STATUS", "view",
            [{"technical_key": "STATUS", "ordinal_position": 1}], actor=actor)
        warehouse = repo.create_namespace(model, instance, "warehouse",
            catalog="demo", schema_name="warehouse", actor=actor)
        hidden = repo.create_object(model, warehouse, "WAREHOUSE_ONLY", "table", actor=actor)
        foreign_model = repo.create_model("Separate model", actor=actor)
        foreign_system = repo.create_system(foreign_model, "Other ERP", actor=actor)
        foreign_instance = repo.create_instance(foreign_model, foreign_system, "Test", actor=actor)
        foreign_ns = repo.create_namespace(foreign_model, foreign_instance, "source", actor=actor)
        foreign = repo.create_object(foreign_model, foreign_ns, "OTHER_MODEL_ONLY", "table", actor=actor)
        passwords = {role: secrets.token_urlsafe(24) for role in ("editor", "viewer")}
        app = Flask(__name__, template_folder=str(ROOT / "templates"),
                    static_folder=str(ROOT / "static"))
        app.config.update(
            SECRET_KEY=secrets.token_hex(32),
            SESSION_COOKIE_NAME="qb13_test_" + secrets.token_hex(8),
            SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
            SESSION_COOKIE_SECURE=False,  # local loopback HTTP only
            MAX_CONTENT_LENGTH=1024 * 1024,
            TRUSTED_HOSTS=["127.0.0.1", "localhost"],
        )

        def identity():
            auth = request.authorization
            if auth is None or auth.type.lower() != "basic":
                return None
            username, password = auth.username, auth.password
            if (username not in passwords or not isinstance(password, str)
                    or not password.isascii()):
                return None
            if secrets.compare_digest(passwords[username], password):
                return username
            return None

        def authorize(user, model_id, layer, operation):
            return (user in passwords and model_id == model and layer in ("source", "warehouse")
                    and (operation == "read" or (user == "editor" and operation == "write")))

        @app.before_request
        def protect_test_host():
            # Do not consult forwarded headers or enable ProxyFix. A tunnel
            # terminates at loopback. Direct non-loopback requests are refused.
            if request.remote_addr not in ("127.0.0.1", "::1"):
                abort(403)
            if identity() is None:
                return Response("Synthetic QB-13 test login required", 401,
                                {"WWW-Authenticate": 'Basic realm="QB13 synthetic acceptance"'})

        @app.after_request
        def protect_response(response):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
            return response

        app.register_blueprint(source_manager_blueprint(
            repo, model_id=model, identity=identity, authorize=authorize))
        app.register_blueprint(databricks_designer_blueprint(
            repo, model_id=model, identity=identity, authorize=authorize))
        app.register_blueprint(relationship_designer_blueprint(
            repo, model_id=model, identity=identity, authorize=authorize))
        yield app, passwords, {
            "model": model, "orders": orders.id, "amount": fields[1].id,
            "warehouse": hidden.id, "warehouse_namespace": warehouse,
            "foreign": foreign.id, "repo": repo,
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--confirm-synthetic-only", action="store_true",
                        help="Confirm disposable fictional data and local browser testing")
    args = parser.parse_args(argv)
    if not args.confirm_synthetic_only:
        parser.error("--confirm-synthetic-only is required")
    if not 1024 <= args.port <= 65535:
        parser.error("Port must be between 1024 and 65535")
    with synthetic_host() as (app, passwords, _):
        # No debug server/reloader, configurable interface or production app.
        server = make_server("127.0.0.1", args.port, app)
        try:
            print("SYNTHETIC QB-13 TEST ONLY — no live database or UDA registration", flush=True)
            print(f"Open http://127.0.0.1:{args.port}{BASE}", flush=True)
            print(f"Databricks Designer: http://127.0.0.1:{args.port}/design/databricks", flush=True)
            print(f"Relationship API session: http://127.0.0.1:{args.port}/design/relationships/api/session", flush=True)
            print("Temporary credentials (do not paste into logs or chat):", flush=True)
            for role, password in passwords.items():
                print(f"  {role}: {password}", flush=True)
            print("Use separate browser profiles for editor and viewer. Ctrl-C removes the fixture.", flush=True)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
