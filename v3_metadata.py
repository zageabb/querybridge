"""Isolated V3 metadata foundation. No import from or connection to app.py.

Explicit create/open only. No automatic production initialization or migration.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Protocol
from uuid import UUID, uuid4, uuid5

APPLICATION_ID = 0x51425633  # QBV3, distinct from legacy SQLite files
SCHEMA_VERSION = 2
LAYERS = ("source", "warehouse", "consumption", "native", "interface")
DDL = (
    """CREATE TABLE v3_schema_migration (
        version INTEGER PRIMARY KEY, checksum TEXT NOT NULL, applied_at TEXT NOT NULL
    )""",
    """CREATE TABLE v3_model (
        id TEXT PRIMARY KEY NOT NULL, technical_key TEXT NOT NULL UNIQUE,
        revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0)
    )""",
    """CREATE TABLE v3_system (
        id TEXT PRIMARY KEY NOT NULL, model_id TEXT NOT NULL,
        technical_key TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        UNIQUE(model_id,id), UNIQUE(model_id,technical_key),
        FOREIGN KEY(model_id) REFERENCES v3_model(id) ON DELETE RESTRICT
    )""",
    """CREATE TABLE v3_instance (
        id TEXT PRIMARY KEY NOT NULL, model_id TEXT NOT NULL, system_id TEXT NOT NULL,
        technical_key TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        UNIQUE(model_id,id), UNIQUE(model_id,system_id,technical_key),
        FOREIGN KEY(model_id,system_id) REFERENCES v3_system(model_id,id) ON DELETE RESTRICT
    )""",
    """CREATE TABLE v3_namespace (
        id TEXT PRIMARY KEY NOT NULL, model_id TEXT NOT NULL, instance_id TEXT NOT NULL,
        layer TEXT NOT NULL CHECK(layer IN ('source','warehouse','consumption','native','interface')),
        catalog TEXT NOT NULL, schema_name TEXT NOT NULL, module TEXT NOT NULL,
        assignment TEXT NOT NULL CHECK(assignment IN ('assigned','unassigned')),
        UNIQUE(model_id,id),
        UNIQUE(model_id,instance_id,layer,catalog,schema_name,module,assignment),
        FOREIGN KEY(model_id,instance_id) REFERENCES v3_instance(model_id,id) ON DELETE RESTRICT
    )""",
    """CREATE TABLE v3_object (
        id TEXT PRIMARY KEY NOT NULL, model_id TEXT NOT NULL, namespace_id TEXT NOT NULL,
        technical_key TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('table','view','query','screen')),
        revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        UNIQUE(model_id,id), UNIQUE(model_id,namespace_id,technical_key),
        FOREIGN KEY(model_id,namespace_id) REFERENCES v3_namespace(model_id,id) ON DELETE RESTRICT
    )""",
    """CREATE TABLE v3_audit (
        id TEXT PRIMARY KEY NOT NULL, model_id TEXT NOT NULL,
        entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, action TEXT NOT NULL,
        actor TEXT NOT NULL, before_json TEXT, after_json TEXT NOT NULL, created_at TEXT NOT NULL,
        FOREIGN KEY(model_id) REFERENCES v3_model(id) ON DELETE RESTRICT
    )""",
    "CREATE INDEX v3_audit_entity ON v3_audit(model_id,entity_type,entity_id)",
)
SCHEMA_CHECKSUM = hashlib.sha256("\n".join(DDL).encode()).hexdigest()
# Keep revision 1 DDL/checksum immutable. Additive migration revision 2.
DDL2 = (
    """CREATE TABLE v3_legacy_dataset (
        model_id TEXT NOT NULL, dataset_id TEXT NOT NULL,
        source_format TEXT NOT NULL CHECK(source_format IN ('sqlite-row-v1','snapshot-key-v1')),
        created_at TEXT NOT NULL,
        PRIMARY KEY(model_id,dataset_id), UNIQUE(model_id,dataset_id,source_format),
        FOREIGN KEY(model_id) REFERENCES v3_model(id) ON DELETE RESTRICT
    )""",
    """CREATE TABLE v3_identity_reservation (
        model_id TEXT NOT NULL, dataset_id TEXT NOT NULL, source_format TEXT NOT NULL,
        entity_kind TEXT NOT NULL, source_key TEXT NOT NULL, target_id TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL,
        PRIMARY KEY(model_id,dataset_id,source_format,entity_kind,source_key),
        FOREIGN KEY(model_id,dataset_id,source_format)
            REFERENCES v3_legacy_dataset(model_id,dataset_id,source_format) ON DELETE RESTRICT
    )""",
)
SCHEMA_CHECKSUM_2 = hashlib.sha256("\n".join(DDL2).encode()).hexdigest()
MIGRATIONS = ((1, DDL, SCHEMA_CHECKSUM), (2, DDL2, SCHEMA_CHECKSUM_2))


class StoreError(RuntimeError):
    pass


class StaleRevision(StoreError):
    pass


def canonical_uuid(value: str) -> str:
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("Canonical UUID required")
    return value


def legacy_identity(model_id: str, source_dataset_id: str,
                    entity_kind: str, legacy_id: int) -> str:
    """Pure deterministic ID proposal; does not claim an imported record exists.

    Dataset ID is an operator-assigned stable identity for one legacy dataset,
    retained across copies/reruns, never derived from a changing file path.
    """
    model = UUID(canonical_uuid(model_id))
    canonical_uuid(source_dataset_id)
    if entity_kind not in (
        "table", "column", "relationship", "layer_object", "layer_field", "lineage"
    ) or type(legacy_id) is not int or legacy_id <= 0:
        raise ValueError("Unsupported legacy identity")
    return str(uuid5(model, json.dumps(
        ["querybridge-legacy-v1", source_dataset_id, entity_kind, legacy_id],
        separators=(",", ":")
    )))


def key(value, *, allow_empty=False):
    # Preserve original case and Unicode spelling. No implicit folding or trim.
    if (not isinstance(value, str) or len(value) > 512 or "\x00" in value
            or (not allow_empty and not value.strip())):
        raise ValueError("Invalid technical key")
    return value


def timestamp():
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class MetadataObject:
    id: str
    model_id: str
    namespace_id: str
    technical_key: str
    kind: str
    revision: int


class MetadataRepository(Protocol):
    """Initial service-facing contract; no engine-specific connection exposed."""
    def create_model(self, technical_key: str, *, actor: str) -> str: ...
    def create_system(self, model_id: str, technical_key: str, *, actor: str) -> str: ...
    def create_instance(self, model_id: str, system_id: str,
                        technical_key: str, *, actor: str) -> str: ...
    def create_namespace(self, model_id: str, instance_id: str, layer: str, *,
                         catalog: str, schema_name: str, module: str,
                         assignment: str, actor: str) -> str: ...
    def create_object(self, model_id: str, namespace_id: str, technical_key: str,
                      kind: str, *, actor: str) -> MetadataObject: ...
    def get_object(self, model_id: str, object_id: str) -> MetadataObject | None: ...
    def list_objects(self, model_id: str, namespace_id: str, *,
                     after_id: str | None = None, limit: int = 50) -> list[MetadataObject]: ...
    def rename_object(self, model_id: str, object_id: str, technical_key: str, *,
                      expected_revision: int, actor: str) -> MetadataObject: ...


class SQLiteMetadataRepository:
    def __init__(self, path):
        self.path = Path(path).absolute()
        # Validate existing files read-only before any write-capable connection.
        with self._connection(read_only=True):
            pass

    @classmethod
    def create(cls, path):
        path = Path(path).absolute()
        # Exclusive creation: refuse existing paths, symlinks, or legacy files.
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        conn = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, isolation_level=None)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            if conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise StoreError("Local WAL storage required")
            conn.execute("BEGIN IMMEDIATE")
            try:
                for version, statements, checksum in MIGRATIONS:
                    for statement in statements:
                        conn.execute(statement)
                    conn.execute("INSERT INTO v3_schema_migration VALUES (?,?,?)",
                                 (version, checksum, timestamp()))
                conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
                conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
        # On failed initialization the newly created file is deliberately not
        # deleted or retried automatically. Inspect it locally.
        return cls(path)

    @staticmethod
    def _verify(conn, version=SCHEMA_VERSION):
        if (conn.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
                or conn.execute("PRAGMA user_version").fetchone()[0] != version):
            raise StoreError("Not a supported V3 metadata store")
        try:
            ledger = conn.execute(
                "SELECT version,checksum FROM v3_schema_migration ORDER BY version"
            ).fetchall()
        except sqlite3.DatabaseError as exc:
            raise StoreError("Invalid V3 migration ledger") from exc
        expected = [(v, checksum) for v, _, checksum in MIGRATIONS if v <= version]
        if [tuple(row) for row in ledger] != expected:
            raise StoreError("Unknown V3 migration history")

    @classmethod
    def upgrade_from_v1(cls, path, *, confirm_disposable_copy=False):
        """Explicit upgrade of a protected V3 revision-1 copy only.

        Operator must retain a validated backup. Never upgrade a legacy store.
        No automatic schema changes on open.
        """
        if confirm_disposable_copy is not True:
            raise StoreError("Explicit disposable-copy confirmation required")
        path = Path(path).absolute()
        if path.is_symlink() or not path.is_file():
            raise StoreError("V3 store must be an existing regular file")
        uri = path.as_uri()
        conn = sqlite3.connect(uri + "?mode=ro", uri=True)
        try:
            cls._verify(conn, 1)
        finally:
            conn.close()
        conn = sqlite3.connect(uri + "?mode=rw", uri=True, isolation_level=None, timeout=1)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=1000")
            conn.execute("BEGIN IMMEDIATE")
            cls._verify(conn, 1)
            if conn.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                raise StoreError("V3 writes require WAL mode")
            for statement in DDL2:
                conn.execute(statement)
            conn.execute("INSERT INTO v3_schema_migration VALUES (?,?,?)",
                         (2, SCHEMA_CHECKSUM_2, timestamp()))
            conn.execute("PRAGMA user_version=2")
            cls._verify(conn)
            if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise StoreError("Foreign key integrity failure")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        return cls(path)

    @contextmanager
    def _connection(self, *, read_only):
        if self.path.is_symlink() or not self.path.is_file():
            raise StoreError("V3 store must be an existing regular file")
        mode = "ro" if read_only else "rw"
        conn = sqlite3.connect(self.path.as_uri() + "?mode=" + mode, uri=True,
                               isolation_level=None, timeout=1)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=1000")
            self._verify(conn)
            if read_only:
                conn.execute("PRAGMA query_only=ON")
            else:
                conn.execute("BEGIN IMMEDIATE")
                self._verify(conn)
                if conn.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                    raise StoreError("V3 writes require WAL mode")
            try:
                yield conn
                if not read_only:
                    conn.execute("COMMIT")
            except BaseException:
                if not read_only and conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    @staticmethod
    def _audit(conn, model_id, entity_type, entity_id, action, actor, before, after):
        conn.execute("INSERT INTO v3_audit VALUES (?,?,?,?,?,?,?,?,?)", (
            str(uuid4()), model_id, entity_type, entity_id, action, key(actor),
            None if before is None else json.dumps(before, sort_keys=True),
            json.dumps(after, sort_keys=True), timestamp()
        ))

    def create_model(self, technical_key, *, actor):
        entity_id = str(uuid4())
        data = {"id": entity_id, "technical_key": key(technical_key), "revision": 0}
        with self._connection(read_only=False) as conn:
            conn.execute("INSERT INTO v3_model VALUES (?,?,0)", (entity_id, data["technical_key"]))
            self._audit(conn, entity_id, "model", entity_id, "create", actor, None, data)
        return entity_id

    def _create(self, entity_type, data, actor):
        # Internal fixed whitelist; no caller-provided SQL identifiers.
        columns = {
            "system": ("id", "model_id", "technical_key", "revision"),
            "instance": ("id", "model_id", "system_id", "technical_key", "revision"),
            "namespace": ("id", "model_id", "instance_id", "layer", "catalog",
                          "schema_name", "module", "assignment"),
            "object": ("id", "model_id", "namespace_id", "technical_key", "kind", "revision"),
        }[entity_type]
        with self._connection(read_only=False) as conn:
            conn.execute("INSERT INTO v3_" + entity_type + " (" + ",".join(columns)
                         + ") VALUES (" + ",".join("?" for _ in columns) + ")",
                         tuple(data[c] for c in columns))
            self._audit(conn, data["model_id"], entity_type, data["id"], "create",
                        actor, None, data)
        return data["id"]

    def create_system(self, model_id, technical_key, *, actor):
        return self._create("system", {
            "id": str(uuid4()), "model_id": canonical_uuid(model_id),
            "technical_key": key(technical_key), "revision": 0
        }, actor)

    def create_instance(self, model_id, system_id, technical_key, *, actor):
        return self._create("instance", {
            "id": str(uuid4()), "model_id": canonical_uuid(model_id),
            "system_id": canonical_uuid(system_id), "technical_key": key(technical_key),
            "revision": 0
        }, actor)

    def create_namespace(self, model_id, instance_id, layer, *, catalog="",
                         schema_name="", module="", assignment="assigned", actor):
        if layer not in LAYERS or assignment not in ("assigned", "unassigned"):
            raise ValueError("Invalid namespace scope")
        return self._create("namespace", {
            "id": str(uuid4()), "model_id": canonical_uuid(model_id),
            "instance_id": canonical_uuid(instance_id), "layer": layer,
            "catalog": key(catalog, allow_empty=True),
            "schema_name": key(schema_name, allow_empty=True),
            "module": key(module, allow_empty=True), "assignment": assignment
        }, actor)

    def create_object(self, model_id, namespace_id, technical_key, kind, *, actor):
        if kind not in ("table", "view", "query", "screen"):
            raise ValueError("Invalid object kind")
        data = {
            "id": str(uuid4()), "model_id": canonical_uuid(model_id),
            "namespace_id": canonical_uuid(namespace_id),
            "technical_key": key(technical_key), "kind": kind, "revision": 0
        }
        self._create("object", data, actor)
        return MetadataObject(**data)

    def get_object(self, model_id, object_id):
        with self._connection(read_only=True) as conn:
            row = conn.execute("SELECT * FROM v3_object WHERE model_id=? AND id=?",
                               (canonical_uuid(model_id), canonical_uuid(object_id))).fetchone()
            return MetadataObject(**dict(row)) if row is not None else None

    def list_objects(self, model_id, namespace_id, *, after_id=None, limit=50):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("Page size must be 1–200")
        with self._connection(read_only=True) as conn:
            rows = conn.execute(
                "SELECT * FROM v3_object WHERE model_id=? AND namespace_id=? AND id>?"
                " ORDER BY id LIMIT ?",
                (canonical_uuid(model_id), canonical_uuid(namespace_id),
                 "" if after_id is None else canonical_uuid(after_id), limit))
            return [MetadataObject(**dict(row)) for row in rows]

    def rename_object(self, model_id, object_id, technical_key, *, expected_revision, actor):
        model_id, object_id = canonical_uuid(model_id), canonical_uuid(object_id)
        technical_key = key(technical_key)
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("Nonnegative revision required")
        with self._connection(read_only=False) as conn:
            row = conn.execute("SELECT * FROM v3_object WHERE model_id=? AND id=?",
                               (model_id, object_id)).fetchone()
            if row is None:
                raise StoreError("Object not found in model")
            before = dict(row)
            if conn.execute(
                "UPDATE v3_object SET technical_key=?,revision=revision+1"
                " WHERE model_id=? AND id=? AND revision=?",
                (technical_key, model_id, object_id, expected_revision)
            ).rowcount != 1:
                raise StaleRevision("Object changed since read")
            after = {**before, "technical_key": technical_key,
                     "revision": expected_revision + 1}
            self._audit(conn, model_id, "object", object_id, "rename", actor, before, after)
            return MetadataObject(**after)


    def reserve_snapshot(self, model_id, dataset_id, payload, *, actor):
        """Persist proposed UUIDs only; no object, field or join is imported."""
        from scripts.v3_snapshot_preflight import inspect_snapshot, table_key, field_key, proposal_id
        model_id, dataset_id = canonical_uuid(model_id), canonical_uuid(dataset_id)
        result = inspect_snapshot(payload, model_id=model_id, dataset_id=dataset_id)
        if not result["structural_preflight_passed"]:
            raise StoreError("Snapshot preflight failed")
        proposals = []
        for table in payload["tables"]:
            tk = table_key(table)
            proposals.append(("table", tk))
            proposals.extend(("field", (*tk, column["column_name"]))
                             for column in table["columns"])
        proposals.extend(("relationship", (field_key(rel["left"]), field_key(rel["right"])))
                         for rel in payload.get("relationships", []))
        entries = [(kind, json.dumps(identity, ensure_ascii=True, separators=(",", ":")),
                    proposal_id(model_id, dataset_id, kind, identity))
                   for kind, identity in proposals]
        return self._reserve(model_id, dataset_id, "snapshot-key-v1", entries, actor)

    def reserve_legacy_rows(self, model_id, dataset_id, identities, *, actor):
        """Reserve stable IDs for explicitly supplied legacy integer row IDs."""
        model_id, dataset_id = canonical_uuid(model_id), canonical_uuid(dataset_id)
        entries = [(kind, str(row_id), legacy_identity(model_id, dataset_id, kind, row_id))
                   for kind, row_id in identities]
        return self._reserve(model_id, dataset_id, "sqlite-row-v1", entries, actor)

    def _reserve(self, model_id, dataset_id, source_format, entries, actor):
        key(actor)
        if len({(kind, source_key) for kind, source_key, _ in entries}) != len(entries):
            raise StoreError("Duplicate reservation input")
        inserted = reused = 0
        with self._connection(read_only=False) as conn:
            dataset = conn.execute(
                "SELECT source_format FROM v3_legacy_dataset WHERE model_id=? AND dataset_id=?",
                (model_id, dataset_id)).fetchone()
            if dataset is None:
                conn.execute("INSERT INTO v3_legacy_dataset VALUES (?,?,?,?)",
                             (model_id, dataset_id, source_format, timestamp()))
            elif dataset[0] != source_format:
                raise StoreError("Dataset identity already belongs to a different source format")
            for kind, source_key, target_id in entries:
                existing = conn.execute(
                    """SELECT target_id FROM v3_identity_reservation
                       WHERE model_id=? AND dataset_id=? AND source_format=?
                         AND entity_kind=? AND source_key=?""",
                    (model_id, dataset_id, source_format, kind, source_key)).fetchone()
                if existing is not None:
                    if existing[0] != target_id:
                        raise StoreError("Persisted identity differs from deterministic proposal")
                    reused += 1
                    continue
                # A reservation cannot claim an existing object from another process.
                for table in ("v3_model", "v3_system", "v3_instance", "v3_namespace", "v3_object"):
                    if conn.execute("SELECT 1 FROM " + table + " WHERE id=?",
                                    (target_id,)).fetchone():
                        raise StoreError("Proposed identity already materialized")
                conn.execute("INSERT INTO v3_identity_reservation VALUES (?,?,?,?,?,?,?)",
                             (model_id, dataset_id, source_format, kind, source_key,
                              target_id, timestamp()))
                inserted += 1
            if inserted or dataset is None:
                self._audit(conn, model_id, "legacy_dataset", dataset_id, "reserve", actor, None,
                            {"source_format": source_format, "inserted": inserted, "reused": reused})
        return {"inserted": inserted, "reused": reused, "materialized": False}

    def list_identity_reservations(self, model_id, dataset_id, *, after_id=None, limit=50):
        """Read reserved identities locally; never expose directly through an API."""
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("Page size must be 1–200")
        with self._connection(read_only=True) as conn:
            rows = conn.execute(
                """SELECT entity_kind,source_key,target_id,source_format
                   FROM v3_identity_reservation
                   WHERE model_id=? AND dataset_id=? AND target_id>?
                   ORDER BY target_id LIMIT ?""",
                (canonical_uuid(model_id), canonical_uuid(dataset_id),
                 "" if after_id is None else canonical_uuid(after_id), limit))
            return [dict(row) for row in rows]
