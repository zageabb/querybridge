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
SCHEMA_VERSION = 8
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
# Immutable earlier migration checksums; add only the new field table.
DDL3 = (
    """CREATE TABLE v3_field (
        id TEXT PRIMARY KEY NOT NULL, model_id TEXT NOT NULL, object_id TEXT NOT NULL,
        technical_key TEXT NOT NULL, display_name TEXT, data_type TEXT,
        nullable INTEGER CHECK(nullable IN (0,1)),
        ordinal_position INTEGER NOT NULL CHECK(ordinal_position>=0),
        description TEXT, expression TEXT,
        revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        UNIQUE(model_id,id), UNIQUE(model_id,object_id,technical_key),
        FOREIGN KEY(model_id,object_id) REFERENCES v3_object(model_id,id) ON DELETE RESTRICT
    )""",
    "CREATE INDEX v3_field_order ON v3_field(model_id,object_id,ordinal_position,id)",
)
SCHEMA_CHECKSUM_3 = hashlib.sha256("\n".join(DDL3).encode()).hexdigest()
# Original parsed JSON is evidence, not the active canonical metadata.
DDL4 = (
    """CREATE TABLE v3_snapshot_archive (
        model_id TEXT NOT NULL, dataset_id TEXT NOT NULL,
        source_format TEXT NOT NULL CHECK(source_format='snapshot-key-v1'),
        payload_sha256 TEXT NOT NULL, payload_json TEXT NOT NULL,
        scope_sha256 TEXT NOT NULL, scope_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY(model_id,dataset_id,payload_sha256,scope_sha256),
        FOREIGN KEY(model_id,dataset_id,source_format)
            REFERENCES v3_legacy_dataset(model_id,dataset_id,source_format) ON DELETE RESTRICT
    )""",
)
SCHEMA_CHECKSUM_4 = hashlib.sha256("\n".join(DDL4).encode()).hexdigest()
# Lineage is independent of relationship/join semantics. A mapping has an
# independent identity and ordered inputs, even in the direct-only increment.
DDL5 = (
    """CREATE TABLE v3_lineage (
        id TEXT PRIMARY KEY NOT NULL, model_id TEXT NOT NULL, target_field_id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind='direct'),
        revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        created_at TEXT NOT NULL,
        UNIQUE(model_id,id), UNIQUE(model_id,target_field_id),
        FOREIGN KEY(model_id,target_field_id) REFERENCES v3_field(model_id,id) ON DELETE RESTRICT
    )""",
    """CREATE TABLE v3_lineage_input (
        model_id TEXT NOT NULL, lineage_id TEXT NOT NULL,
        ordinal_position INTEGER NOT NULL CHECK(ordinal_position=1),
        source_field_id TEXT NOT NULL, source_revision INTEGER NOT NULL CHECK(source_revision>=0),
        PRIMARY KEY(model_id,lineage_id,ordinal_position),
        FOREIGN KEY(model_id,lineage_id) REFERENCES v3_lineage(model_id,id) ON DELETE RESTRICT,
        FOREIGN KEY(model_id,source_field_id) REFERENCES v3_field(model_id,id) ON DELETE RESTRICT
    )""",
    "CREATE INDEX v3_lineage_source ON v3_lineage_input(model_id,source_field_id,lineage_id)",
)
SCHEMA_CHECKSUM_5 = hashlib.sha256("\n".join(DDL5).encode()).hexdigest()
# Revision 6 rebuilds the two lineage tables transactionally to relax
# direct-only constraints. All existing columns, IDs and audit rows survive.
DDL6 = (
    "ALTER TABLE v3_lineage_input RENAME TO v3_lineage_input_v5",
    "ALTER TABLE v3_lineage RENAME TO v3_lineage_v5",
    """CREATE TABLE v3_lineage (
        id TEXT PRIMARY KEY NOT NULL, model_id TEXT NOT NULL, target_field_id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('direct','derived')),
        revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        created_at TEXT NOT NULL,
        UNIQUE(model_id,id), UNIQUE(model_id,target_field_id),
        FOREIGN KEY(model_id,target_field_id) REFERENCES v3_field(model_id,id) ON DELETE RESTRICT
    )""",
    """CREATE TABLE v3_lineage_input (
        model_id TEXT NOT NULL, lineage_id TEXT NOT NULL,
        ordinal_position INTEGER NOT NULL CHECK(ordinal_position>=1),
        source_field_id TEXT NOT NULL, source_revision INTEGER NOT NULL CHECK(source_revision>=0),
        PRIMARY KEY(model_id,lineage_id,ordinal_position),
        UNIQUE(model_id,lineage_id,source_field_id),
        FOREIGN KEY(model_id,lineage_id) REFERENCES v3_lineage(model_id,id) ON DELETE RESTRICT,
        FOREIGN KEY(model_id,source_field_id) REFERENCES v3_field(model_id,id) ON DELETE RESTRICT
    )""",
    "INSERT INTO v3_lineage SELECT * FROM v3_lineage_v5",
    "INSERT INTO v3_lineage_input SELECT * FROM v3_lineage_input_v5",
    "DROP TABLE v3_lineage_input_v5",
    "DROP TABLE v3_lineage_v5",
    "CREATE INDEX v3_lineage_source ON v3_lineage_input(model_id,source_field_id,lineage_id)",
    """CREATE TRIGGER v3_lineage_direct_input_insert BEFORE INSERT ON v3_lineage_input
       WHEN NEW.ordinal_position<>1 AND EXISTS (
           SELECT 1 FROM v3_lineage WHERE model_id=NEW.model_id AND id=NEW.lineage_id AND kind='direct')
       BEGIN SELECT RAISE(ABORT,'Direct lineage permits one input'); END""",
    """CREATE TRIGGER v3_lineage_direct_input_update BEFORE UPDATE ON v3_lineage_input
       WHEN NEW.ordinal_position<>1 AND EXISTS (
           SELECT 1 FROM v3_lineage WHERE model_id=NEW.model_id AND id=NEW.lineage_id AND kind='direct')
       BEGIN SELECT RAISE(ABORT,'Direct lineage permits one input'); END""",
    """CREATE TRIGGER v3_lineage_direct_kind_update BEFORE UPDATE OF kind ON v3_lineage
       WHEN NEW.kind='direct' AND EXISTS (
           SELECT 1 FROM v3_lineage_input WHERE model_id=NEW.model_id AND lineage_id=NEW.id
             AND ordinal_position<>1)
       BEGIN SELECT RAISE(ABORT,'Direct lineage permits one input'); END""",
)
SCHEMA_CHECKSUM_6 = hashlib.sha256("\n".join(DDL6).encode()).hexdigest()
# Relationship ownership and predicates are deliberately separate from lineage.
DDL7 = (
    """CREATE TABLE v3_relationship (
        id TEXT PRIMARY KEY NOT NULL, model_id TEXT NOT NULL,
        owner_namespace_id TEXT NOT NULL, technical_key TEXT NOT NULL,
        left_object_id TEXT NOT NULL, right_object_id TEXT NOT NULL,
        left_object_revision INTEGER NOT NULL CHECK(left_object_revision>=0),
        right_object_revision INTEGER NOT NULL CHECK(right_object_revision>=0),
        cardinality TEXT NOT NULL CHECK(cardinality IN ('unknown','one_to_one','one_to_many','many_to_one','many_to_many')),
        review_state TEXT NOT NULL CHECK(review_state IN ('candidate','reviewed')),
        evidence TEXT NOT NULL, provenance TEXT NOT NULL CHECK(provenance='manual'),
        semantic_key TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        created_at TEXT NOT NULL, CHECK(left_object_id<>right_object_id),
        CHECK(review_state<>'reviewed' OR length(trim(evidence))>0),
        UNIQUE(model_id,id), UNIQUE(model_id,owner_namespace_id,technical_key),
        UNIQUE(model_id,owner_namespace_id,semantic_key),
        FOREIGN KEY(model_id,owner_namespace_id) REFERENCES v3_namespace(model_id,id) ON DELETE RESTRICT,
        FOREIGN KEY(model_id,left_object_id) REFERENCES v3_object(model_id,id) ON DELETE RESTRICT,
        FOREIGN KEY(model_id,right_object_id) REFERENCES v3_object(model_id,id) ON DELETE RESTRICT
    )""",
    """CREATE TABLE v3_predicate_group (
        model_id TEXT NOT NULL, relationship_id TEXT NOT NULL,
        group_position INTEGER NOT NULL CHECK(group_position>=1),
        PRIMARY KEY(model_id,relationship_id,group_position),
        FOREIGN KEY(model_id,relationship_id) REFERENCES v3_relationship(model_id,id) ON DELETE RESTRICT
    )""",
    """CREATE TABLE v3_predicate (
        model_id TEXT NOT NULL, relationship_id TEXT NOT NULL,
        group_position INTEGER NOT NULL, predicate_position INTEGER NOT NULL CHECK(predicate_position>=1),
        left_field_id TEXT NOT NULL, right_field_id TEXT NOT NULL,
        left_field_revision INTEGER NOT NULL CHECK(left_field_revision>=0),
        right_field_revision INTEGER NOT NULL CHECK(right_field_revision>=0),
        operator TEXT NOT NULL CHECK(operator IN ('=','<>','<','<=','>','>=')),
        PRIMARY KEY(model_id,relationship_id,group_position,predicate_position),
        UNIQUE(model_id,relationship_id,group_position,left_field_id,right_field_id,operator),
        FOREIGN KEY(model_id,relationship_id,group_position)
            REFERENCES v3_predicate_group(model_id,relationship_id,group_position) ON DELETE RESTRICT,
        FOREIGN KEY(model_id,left_field_id) REFERENCES v3_field(model_id,id) ON DELETE RESTRICT,
        FOREIGN KEY(model_id,right_field_id) REFERENCES v3_field(model_id,id) ON DELETE RESTRICT
    )""",
    "CREATE INDEX v3_relationship_owner ON v3_relationship(model_id,owner_namespace_id,id)",
    "CREATE INDEX v3_relationship_left ON v3_relationship(model_id,left_object_id,id)",
    "CREATE INDEX v3_relationship_right ON v3_relationship(model_id,right_object_id,id)",
    "CREATE INDEX v3_predicate_left ON v3_predicate(model_id,left_field_id,relationship_id)",
    "CREATE INDEX v3_predicate_right ON v3_predicate(model_id,right_field_id,relationship_id)",
)
SCHEMA_CHECKSUM_7 = hashlib.sha256("\n".join(DDL7).encode()).hexdigest()
# Decisions reference, rather than copy or alter, the original relationship.
DDL8 = (
    """CREATE TABLE v3_relationship_policy (
        id TEXT PRIMARY KEY NOT NULL, model_id TEXT NOT NULL, owner_namespace_id TEXT NOT NULL,
        upstream_relationship_id TEXT NOT NULL, upstream_layer TEXT NOT NULL CHECK(upstream_layer IN ('source','warehouse')),
        left_object_id TEXT NOT NULL, right_object_id TEXT NOT NULL,
        decision TEXT NOT NULL CHECK(decision IN ('inherit','override','exclude')),
        replacement_relationship_id TEXT, evidence TEXT NOT NULL CHECK(length(trim(evidence))>0),
        candidate_digest TEXT NOT NULL CHECK(length(candidate_digest)=64),
        basis_digest TEXT NOT NULL CHECK(length(basis_digest)=64),
        revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        CHECK(left_object_id<>right_object_id),
        CHECK((decision='override' AND replacement_relationship_id IS NOT NULL)
              OR (decision<>'override' AND replacement_relationship_id IS NULL)),
        UNIQUE(model_id,id), UNIQUE(model_id,owner_namespace_id,upstream_relationship_id,left_object_id,right_object_id),
        FOREIGN KEY(model_id,owner_namespace_id) REFERENCES v3_namespace(model_id,id) ON DELETE RESTRICT,
        FOREIGN KEY(model_id,upstream_relationship_id) REFERENCES v3_relationship(model_id,id) ON DELETE RESTRICT,
        FOREIGN KEY(model_id,replacement_relationship_id) REFERENCES v3_relationship(model_id,id) ON DELETE RESTRICT,
        FOREIGN KEY(model_id,left_object_id) REFERENCES v3_object(model_id,id) ON DELETE RESTRICT,
        FOREIGN KEY(model_id,right_object_id) REFERENCES v3_object(model_id,id) ON DELETE RESTRICT
    )""",
    # One selected relationship per unordered pair in a namespace context.
    # Exclusions of other upstream candidates do not reserve the active slot.
    """CREATE UNIQUE INDEX v3_relationship_policy_active_pair ON v3_relationship_policy(
        model_id,owner_namespace_id,min(left_object_id,right_object_id),max(left_object_id,right_object_id))
        WHERE decision IN ('inherit','override')""",
    "CREATE INDEX v3_relationship_policy_owner ON v3_relationship_policy(model_id,owner_namespace_id,id)",
    "CREATE INDEX v3_relationship_policy_upstream ON v3_relationship_policy(model_id,upstream_relationship_id,id)",
    "CREATE INDEX v3_relationship_policy_replacement ON v3_relationship_policy(model_id,replacement_relationship_id,id)",
)
SCHEMA_CHECKSUM_8 = hashlib.sha256("\n".join(DDL8).encode()).hexdigest()
MIGRATIONS = ((1, DDL, SCHEMA_CHECKSUM), (2, DDL2, SCHEMA_CHECKSUM_2),
              (3, DDL3, SCHEMA_CHECKSUM_3), (4, DDL4, SCHEMA_CHECKSUM_4),
              (5, DDL5, SCHEMA_CHECKSUM_5), (6, DDL6, SCHEMA_CHECKSUM_6),
              (7, DDL7, SCHEMA_CHECKSUM_7), (8, DDL8, SCHEMA_CHECKSUM_8))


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


@dataclass(frozen=True)
class MetadataField:
    id: str
    model_id: str
    object_id: str
    technical_key: str
    display_name: str | None
    data_type: str | None
    nullable: bool | None
    ordinal_position: int
    description: str | None
    expression: str | None
    revision: int


FIELD_ATTRIBUTES = ("technical_key", "display_name", "data_type", "nullable",
                    "ordinal_position", "description", "expression")


def field_values(values):
    result = dict(values)
    if set(result) != set(FIELD_ATTRIBUTES):
        raise ValueError("Expected complete field metadata")
    result["technical_key"] = key(result["technical_key"])
    for name, limit in (("display_name", 512), ("data_type", 4096),
                        ("description", 65536), ("expression", 65536)):
        value = result[name]
        if value is not None and (not isinstance(value, str) or len(value) > limit
                                  or "\x00" in value):
            raise ValueError("Invalid field metadata")
    if result["nullable"] is not None and type(result["nullable"]) is not bool:
        raise ValueError("Nullability must be true, false or unknown")
    position = result["ordinal_position"]
    if type(position) is not int or not 0 <= position <= 2147483647:
        raise ValueError("Invalid ordinal position")
    return result


def field_record(row):
    data = dict(row)
    if data["nullable"] is not None:
        data["nullable"] = bool(data["nullable"])
    return data



@dataclass(frozen=True)
class DictionaryObject:
    id: str
    model_id: str
    namespace_id: str
    technical_key: str
    kind: str
    revision: int
    system_id: str
    system_key: str
    instance_id: str
    instance_key: str
    layer: str
    catalog: str
    schema_name: str
    module: str
    assignment: str


def directory_layer(layer):
    if layer not in ("source", "warehouse"):
        raise ValueError("Source or warehouse layer required")
    return layer


def directory_page(limit, after_id):
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("Page size must be 1–200")
    return "" if after_id is None else canonical_uuid(after_id)


def dictionary_fields(fields):
    if not isinstance(fields, list) or len(fields) > 10000:
        raise ValueError("Expected a field list of at most 10000 records")
    result = []
    names = set()
    defaults = {"display_name": None, "data_type": None, "nullable": None,
                "ordinal_position": 0, "description": None, "expression": None}
    for field in fields:
        if not isinstance(field, dict) or set(field) - set(FIELD_ATTRIBUTES):
            raise ValueError("Unsupported field attributes")
        values = field_values({**defaults, **field})
        if values["technical_key"] in names:
            raise ValueError("Duplicate field technical key")
        names.add(values["technical_key"])
        result.append(values)
    return result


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


    def create_field(self, model_id: str, object_id: str, technical_key: str, *,
                     actor: str, display_name: str | None = None,
                     data_type: str | None = None, nullable: bool | None = None,
                     ordinal_position: int = 0, description: str | None = None,
                     expression: str | None = None) -> MetadataField: ...
    def get_field(self, model_id: str, field_id: str) -> MetadataField | None: ...
    def list_fields(self, model_id: str, object_id: str, *,
                    after: tuple[int, str] | None = None,
                    limit: int = 50) -> list[MetadataField]: ...
    def update_field(self, model_id: str, field_id: str, *, expected_revision: int,
                     actor: str, changes: dict) -> MetadataField: ...



    def list_models(self, *, after_id: str | None = None, limit: int = 50) -> list[dict]: ...
    def list_systems(self, model_id: str, *, after_id: str | None = None,
                     limit: int = 50) -> list[dict]: ...
    def list_instances(self, model_id: str, system_id: str, *,
                       after_id: str | None = None, limit: int = 50) -> list[dict]: ...
    def list_namespaces(self, model_id: str, instance_id: str, layer: str, *,
                        after_id: str | None = None, limit: int = 50) -> list[dict]: ...
    def search_dictionary_objects(self, model_id: str, layer: str, *,
                                  query: str = "", namespace_id: str | None = None,
                                  after: tuple[str, str] | None = None,
                                  limit: int = 50) -> list[DictionaryObject]: ...
    def create_dictionary_object(self, model_id: str, namespace_id: str, layer: str,
                                 technical_key: str, kind: str, fields: list[dict], *,
                                 actor: str) -> tuple[MetadataObject, list[MetadataField]]: ...


    def preview_dictionary_edit(self, model_id: str, layer: str, object_id: str, *,
                                expected_revision: int, technical_key: str | None = None,
                                field_edits: list[dict]) -> dict: ...
    def commit_dictionary_edit(self, model_id: str, layer: str, object_id: str, *,
                               expected_revision: int, technical_key: str | None = None,
                               field_edits: list[dict], preview_digest: str,
                               actor: str) -> dict: ...


    def dictionary_detail(self, model_id: str, layer: str, object_id: str, *,
                          after: tuple[int, str] | None = None,
                          limit: int = 50) -> dict | None: ...


    def list_dictionary_namespaces(self, model_id: str, layer: str, *,
                                   query: str = "", after_id: str | None = None,
                                   limit: int = 50) -> list[dict]: ...
    def get_dictionary_namespace(self, model_id: str, layer: str, namespace_id: str) -> dict | None: ...


    def preview_warehouse_projection(self, model_id: str, namespace_id: str, technical_key: str,
                                     kind: str, source_object_id: str, expected_source_revision: int,
                                     selections: list[dict]) -> dict: ...
    def commit_warehouse_projection(self, model_id: str, namespace_id: str, technical_key: str,
                                    kind: str, source_object_id: str, expected_source_revision: int,
                                    selections: list[dict], *, preview_digest: str, actor: str) -> dict: ...
    def list_direct_lineage(self, model_id: str, target_object_id: str, *,
                            after_id: str | None = None, limit: int = 50) -> list[dict]: ...


    def preview_derived_projection(self, model_id: str, namespace_id: str, technical_key: str,
                                   kind: str, source_object_id: str, expected_source_revision: int,
                                   mappings: list[dict]) -> dict: ...
    def commit_derived_projection(self, model_id: str, namespace_id: str, technical_key: str,
                                  kind: str, source_object_id: str, expected_source_revision: int,
                                  mappings: list[dict], *, preview_digest: str, actor: str) -> dict: ...
    def list_projection_lineage(self, model_id: str, target_object_id: str, *,
                                after_id: str | None = None, limit: int = 50) -> list[dict]: ...


    def preview_warehouse_chain(self, model_id: str, namespace_id: str, technical_key: str,
                                kind: str, upstream_object_id: str, expected_upstream_revision: int,
                                mappings: list[dict]) -> dict: ...
    def commit_warehouse_chain(self, model_id: str, namespace_id: str, technical_key: str,
                               kind: str, upstream_object_id: str, expected_upstream_revision: int,
                               mappings: list[dict], *, preview_digest: str, actor: str) -> dict: ...


    def preview_multi_projection(self, model_id: str, namespace_id: str, technical_key: str,
                                 kind: str, upstream_objects: list[dict], mappings: list[dict]) -> dict: ...
    def commit_multi_projection(self, model_id: str, namespace_id: str, technical_key: str,
                                kind: str, upstream_objects: list[dict], mappings: list[dict],
                                *, preview_digest: str, actor: str) -> dict: ...


    def preview_relationship(self, model_id: str, layer: str, owner_namespace_id: str,
                             definition: dict) -> dict: ...
    def commit_relationship(self, model_id: str, layer: str, owner_namespace_id: str,
                            definition: dict, *, preview_digest: str, actor: str) -> dict: ...
    def list_relationships(self, model_id: str, layer: str, owner_namespace_id: str,
                           *, after_id: str | None = None, limit: int = 50) -> list[dict]: ...
    def get_relationship(self, model_id: str, layer: str, relationship_id: str) -> dict | None: ...
    def inherited_relationship_candidate(self, model_id: str, upstream_layer: str,
                                         relationship_id: str, owner_namespace_id: str,
                                         left_object_id: str, right_object_id: str) -> dict: ...
    def preview_relationship_policy(self, model_id: str, upstream_layer: str, relationship_id: str,
                                    owner_namespace_id: str, left_object_id: str, right_object_id: str,
                                    *, decision: str, replacement_relationship_id: str | None,
                                    evidence: str, expected_revision: int | None) -> dict: ...
    def commit_relationship_policy(self, model_id: str, upstream_layer: str, relationship_id: str,
                                   owner_namespace_id: str, left_object_id: str, right_object_id: str,
                                   *, decision: str, replacement_relationship_id: str | None,
                                   evidence: str, expected_revision: int | None,
                                   preview_digest: str, actor: str) -> dict: ...
    def resolve_relationship_policy(self, model_id: str, upstream_layer: str, relationship_id: str,
                                    owner_namespace_id: str, left_object_id: str, right_object_id: str) -> dict: ...
    def list_relationship_policies(self, model_id: str, owner_namespace_id: str,
                                   *, after_id: str | None = None, limit: int = 50) -> list[dict]: ...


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
        """Explicit upgrade of a protected V3 revision-1 copy to current."""
        return cls._upgrade(path, from_version=1,
                            confirm_disposable_copy=confirm_disposable_copy)

    @classmethod
    def upgrade_from_v2(cls, path, *, confirm_disposable_copy=False):
        """Explicit upgrade of a protected V3 revision-2 copy to current."""
        return cls._upgrade(path, from_version=2,
                            confirm_disposable_copy=confirm_disposable_copy)

    @classmethod
    def upgrade_from_v3(cls, path, *, confirm_disposable_copy=False):
        """Explicit upgrade of a protected V3 revision-3 copy to current."""
        return cls._upgrade(path, from_version=3,
                            confirm_disposable_copy=confirm_disposable_copy)

    @classmethod
    def upgrade_from_v4(cls, path, *, confirm_disposable_copy=False):
        """Explicit upgrade of a protected V3 revision-4 copy to current."""
        return cls._upgrade(path, from_version=4,
                            confirm_disposable_copy=confirm_disposable_copy)

    @classmethod
    def upgrade_from_v5(cls, path, *, confirm_disposable_copy=False):
        """Explicit upgrade of a protected V3 revision-5 copy to current."""
        return cls._upgrade(path, from_version=5,
                            confirm_disposable_copy=confirm_disposable_copy)

    @classmethod
    def upgrade_from_v6(cls, path, *, confirm_disposable_copy=False):
        """Explicit upgrade of a protected V3 revision-6 copy to current."""
        return cls._upgrade(path, from_version=6,
                            confirm_disposable_copy=confirm_disposable_copy)

    @classmethod
    def upgrade_from_v7(cls, path, *, confirm_disposable_copy=False):
        """Explicit upgrade of a protected V3 revision-7 copy to current."""
        return cls._upgrade(path, from_version=7,
                            confirm_disposable_copy=confirm_disposable_copy)

    @classmethod
    def _upgrade(cls, path, *, from_version, confirm_disposable_copy):
        # Only known V3 revisions; no automatic or legacy upgrades.
        if confirm_disposable_copy is not True:
            raise StoreError("Explicit disposable-copy confirmation required")
        path = Path(path).absolute()
        if path.is_symlink() or not path.is_file():
            raise StoreError("V3 store must be an existing regular file")
        uri = path.as_uri()
        conn = sqlite3.connect(uri + "?mode=ro", uri=True)
        try:
            cls._verify(conn, from_version)
        finally:
            conn.close()
        conn = sqlite3.connect(uri + "?mode=rw", uri=True, isolation_level=None, timeout=1)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=1000")
            conn.execute("BEGIN IMMEDIATE")
            cls._verify(conn, from_version)
            if conn.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                raise StoreError("V3 writes require WAL mode")
            for version, statements, checksum in MIGRATIONS:
                if version <= from_version:
                    continue
                for statement in statements:
                    conn.execute(statement)
                conn.execute("INSERT INTO v3_schema_migration VALUES (?,?,?)",
                             (version, checksum, timestamp()))
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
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
                for table in ("v3_model", "v3_system", "v3_instance", "v3_namespace", "v3_object", "v3_field", "v3_lineage", "v3_relationship", "v3_relationship_policy"):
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


    def create_field(self, model_id, object_id, technical_key, *, actor,
                     display_name=None, data_type=None, nullable=None,
                     ordinal_position=0, description=None, expression=None):
        values = field_values({
            "technical_key": technical_key, "display_name": display_name,
            "data_type": data_type, "nullable": nullable,
            "ordinal_position": ordinal_position, "description": description,
            "expression": expression,
        })
        model_id, object_id = canonical_uuid(model_id), canonical_uuid(object_id)
        identifier = str(uuid4())
        data = {"id": identifier, "model_id": model_id, "object_id": object_id,
                **values, "revision": 0}
        with self._connection(read_only=False) as conn:
            if conn.execute("SELECT 1 FROM v3_identity_reservation WHERE target_id=?",
                            (identifier,)).fetchone():
                raise StoreError("Field UUID collides with reserved identity")
            conn.execute(
                """INSERT INTO v3_field
                   (id,model_id,object_id,technical_key,display_name,data_type,
                    nullable,ordinal_position,description,expression,revision)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (identifier, model_id, object_id,
                 *(values[name] for name in FIELD_ATTRIBUTES), 0))
            self._audit(conn, model_id, "field", identifier, "create", actor, None, data)
        return MetadataField(**data)

    def get_field(self, model_id, field_id):
        with self._connection(read_only=True) as conn:
            row = conn.execute("SELECT * FROM v3_field WHERE model_id=? AND id=?",
                               (canonical_uuid(model_id), canonical_uuid(field_id))).fetchone()
            return MetadataField(**field_record(row)) if row is not None else None

    def list_fields(self, model_id, object_id, *, after=None, limit=50):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("Page size must be 1–200")
        if after is None:
            position, identifier = -1, ""
        else:
            if (not isinstance(after, tuple) or len(after) != 2
                    or type(after[0]) is not int or not 0 <= after[0] <= 2147483647):
                raise ValueError("Invalid field page cursor")
            position, identifier = after[0], canonical_uuid(after[1])
        with self._connection(read_only=True) as conn:
            rows = conn.execute(
                """SELECT * FROM v3_field WHERE model_id=? AND object_id=?
                   AND (ordinal_position,id)>(?,?)
                   ORDER BY ordinal_position,id LIMIT ?""",
                (canonical_uuid(model_id), canonical_uuid(object_id),
                 position, identifier, limit))
            return [MetadataField(**field_record(row)) for row in rows]

    def update_field(self, model_id, field_id, *, expected_revision, actor, changes):
        model_id, field_id = canonical_uuid(model_id), canonical_uuid(field_id)
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("Nonnegative revision required")
        if not isinstance(changes, dict) or not changes or set(changes) - set(FIELD_ATTRIBUTES):
            raise ValueError("Only field metadata attributes may be edited")
        key(actor)
        with self._connection(read_only=False) as conn:
            row = conn.execute("SELECT * FROM v3_field WHERE model_id=? AND id=?",
                               (model_id, field_id)).fetchone()
            if row is None:
                raise StoreError("Field not found in model")
            before = field_record(row)
            if before["revision"] != expected_revision:
                raise StaleRevision("Field changed since read")
            values = field_values({**{name: before[name] for name in FIELD_ATTRIBUTES}, **changes})
            if all(values[name] == before[name] for name in FIELD_ATTRIBUTES):
                return MetadataField(**before)
            if conn.execute(
                """UPDATE v3_field SET technical_key=?,display_name=?,data_type=?,
                   nullable=?,ordinal_position=?,description=?,expression=?,revision=revision+1
                   WHERE model_id=? AND id=? AND revision=?""",
                (*(values[name] for name in FIELD_ATTRIBUTES),
                 model_id, field_id, expected_revision)).rowcount != 1:
                raise StaleRevision("Field changed since read")
            after = {**before, **values, "revision": expected_revision + 1}
            self._audit(conn, model_id, "field", field_id, "update", actor, before, after)
            return MetadataField(**after)


    def list_models(self, *, after_id=None, limit=50):
        cursor = directory_page(limit, after_id)
        with self._connection(read_only=True) as conn:
            return [dict(r) for r in conn.execute(
                "SELECT id,technical_key,revision FROM v3_model WHERE id>? ORDER BY id LIMIT ?",
                (cursor, limit))]

    def list_systems(self, model_id, *, after_id=None, limit=50):
        cursor = directory_page(limit, after_id)
        with self._connection(read_only=True) as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM v3_system WHERE model_id=? AND id>? ORDER BY id LIMIT ?",
                (canonical_uuid(model_id), cursor, limit))]

    def list_instances(self, model_id, system_id, *, after_id=None, limit=50):
        cursor = directory_page(limit, after_id)
        with self._connection(read_only=True) as conn:
            return [dict(r) for r in conn.execute(
                """SELECT * FROM v3_instance WHERE model_id=? AND system_id=?
                   AND id>? ORDER BY id LIMIT ?""",
                (canonical_uuid(model_id), canonical_uuid(system_id), cursor, limit))]

    def list_namespaces(self, model_id, instance_id, layer, *, after_id=None, limit=50):
        cursor = directory_page(limit, after_id)
        with self._connection(read_only=True) as conn:
            return [dict(r) for r in conn.execute(
                """SELECT * FROM v3_namespace WHERE model_id=? AND instance_id=?
                   AND layer=? AND id>? ORDER BY id LIMIT ?""",
                (canonical_uuid(model_id), canonical_uuid(instance_id),
                 directory_layer(layer), cursor, limit))]

    def search_dictionary_objects(self, model_id, layer, *, query="", namespace_id=None,
                                  after=None, limit=50):
        directory_page(limit, None)
        model_id, layer = canonical_uuid(model_id), directory_layer(layer)
        query = key(query, allow_empty=True)
        params = [model_id, layer, query, query]
        extra = ""
        if namespace_id is not None:
            extra += " AND o.namespace_id=?"
            params.append(canonical_uuid(namespace_id))
        if after is not None:
            if not isinstance(after, tuple) or len(after) != 2:
                raise ValueError("Invalid dictionary page cursor")
            extra += " AND (o.technical_key,o.id)>(?,?)"
            params.extend((key(after[0]), canonical_uuid(after[1])))
        params.append(limit)
        with self._connection(read_only=True) as conn:
            rows = conn.execute(
                """SELECT o.*,s.id AS system_id,s.technical_key AS system_key,
                   i.id AS instance_id,i.technical_key AS instance_key,n.layer,
                   n.catalog,n.schema_name,n.module,n.assignment
                   FROM v3_object o
                   JOIN v3_namespace n ON n.model_id=o.model_id AND n.id=o.namespace_id
                   JOIN v3_instance i ON i.model_id=n.model_id AND i.id=n.instance_id
                   JOIN v3_system s ON s.model_id=i.model_id AND s.id=i.system_id
                   WHERE o.model_id=? AND n.layer=? AND o.kind IN ('table','view')
                     AND (?='' OR instr(o.technical_key,?)>0)"""
                + extra + " ORDER BY o.technical_key,o.id LIMIT ?", params)
            return [DictionaryObject(**dict(r)) for r in rows]

    def create_dictionary_object(self, model_id, namespace_id, layer, technical_key,
                                 kind, fields, *, actor):
        """Create one table/view with explicitly entered fields atomically.

        No external DDL, no inferred lineage or relationship, no overwrite.
        The future route must enforce model permissions independently.
        """
        model_id, namespace_id = canonical_uuid(model_id), canonical_uuid(namespace_id)
        layer, technical_key = directory_layer(layer), key(technical_key)
        key(actor)
        if kind not in ("table", "view"):
            raise ValueError("Dictionary object must be a table or view")
        values = dictionary_fields(fields)
        obj = MetadataObject(str(uuid4()), model_id, namespace_id, technical_key, kind, 0)
        records = [MetadataField(id=str(uuid4()), model_id=model_id, object_id=obj.id,
                                 **value, revision=0) for value in values]
        identifiers = [obj.id] + [f.id for f in records]
        if len(set(identifiers)) != len(identifiers):
            raise StoreError("Generated identity collision")
        with self._connection(read_only=False) as conn:
            namespace = conn.execute(
                "SELECT layer FROM v3_namespace WHERE model_id=? AND id=?",
                (model_id, namespace_id)).fetchone()
            if namespace is None or namespace[0] != layer:
                raise StoreError("Namespace is outside the selected dictionary scope")
            for identifier in identifiers:
                if conn.execute("SELECT 1 FROM v3_identity_reservation WHERE target_id=?",
                                (identifier,)).fetchone():
                    raise StoreError("Generated identity collides with a reservation")
            conn.execute(
                """INSERT INTO v3_object
                   (id,model_id,namespace_id,technical_key,kind,revision)
                   VALUES (?,?,?,?,?,?)""",
                (obj.id, model_id, namespace_id, technical_key, kind, 0))
            self._audit(conn, model_id, "object", obj.id, "create", actor, None, vars(obj))
            for f in records:
                conn.execute(
                    """INSERT INTO v3_field
                       (id,model_id,object_id,technical_key,display_name,data_type,
                        nullable,ordinal_position,description,expression,revision)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (f.id, model_id, obj.id, *(getattr(f, name) for name in FIELD_ATTRIBUTES), 0))
                self._audit(conn, model_id, "field", f.id, "create", actor, None, vars(f))
        return obj, records


    @staticmethod
    def _dictionary_edit_plan(conn, model_id, layer, object_id, expected_revision,
                              technical_key, field_edits):
        model_id, object_id = canonical_uuid(model_id), canonical_uuid(object_id)
        layer = directory_layer(layer)
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("Nonnegative object revision required")
        if not isinstance(field_edits, list) or len(field_edits) > 10000:
            raise ValueError("Expected a list of at most 10000 field edits")
        row = conn.execute(
            """SELECT o.* FROM v3_object o JOIN v3_namespace n
               ON n.model_id=o.model_id AND n.id=o.namespace_id
               WHERE o.model_id=? AND o.id=? AND n.layer=?
                 AND o.kind IN ('table','view')""",
            (model_id, object_id, layer)).fetchone()
        if row is None:
            raise StoreError("Object not found in selected dictionary")
        before = dict(row)
        if before["revision"] != expected_revision:
            raise StaleRevision("Object changed since read")
        name = before["technical_key"] if technical_key is None else key(technical_key)
        if conn.execute(
            """SELECT 1 FROM v3_object WHERE model_id=? AND namespace_id=?
               AND technical_key=? AND id<>?""",
            (model_id, before["namespace_id"], name, object_id)).fetchone():
            raise StoreError("Object technical key already exists")
        after = {**before, "technical_key": name,
                 "revision": expected_revision + int(name != before["technical_key"])}
        seen, proposed_names, edits = set(), set(), []
        for edit in field_edits:
            if not isinstance(edit, dict) or set(edit) != {
                "field_id", "expected_revision", "changes"
            }:
                raise ValueError("Invalid field edit")
            field_id = canonical_uuid(edit["field_id"])
            revision, changes = edit["expected_revision"], edit["changes"]
            if field_id in seen:
                raise ValueError("Duplicate field edit")
            seen.add(field_id)
            if type(revision) is not int or revision < 0:
                raise ValueError("Nonnegative field revision required")
            if (not isinstance(changes, dict) or not changes
                    or set(changes) - set(FIELD_ATTRIBUTES)):
                raise ValueError("Only field metadata attributes may be edited")
            field_row = conn.execute(
                """SELECT * FROM v3_field WHERE model_id=? AND object_id=? AND id=?""",
                (model_id, object_id, field_id)).fetchone()
            if field_row is None:
                raise StoreError("Field not found in selected object")
            old = field_record(field_row)
            if old["revision"] != revision:
                raise StaleRevision("Field changed since read")
            values = field_values({**{attr: old[attr] for attr in FIELD_ATTRIBUTES}, **changes})
            field_name = values["technical_key"]
            if field_name in proposed_names:
                raise StoreError("Duplicate proposed field technical key")
            proposed_names.add(field_name)
            # Deliberately refuse renaming onto any currently occupied name,
            # including swaps. Avoid implicit temporary names or ordering effects.
            if conn.execute(
                """SELECT 1 FROM v3_field WHERE model_id=? AND object_id=?
                   AND technical_key=? AND id<>?""",
                (model_id, object_id, field_name, field_id)).fetchone():
                raise StoreError("Field technical key already exists")
            changed = any(values[attr] != old[attr] for attr in FIELD_ATTRIBUTES)
            new = {**old, **values, "revision": revision + int(changed)}
            edits.append({"before": old, "after": new})
        return {"version": 1, "model_id": model_id, "layer": layer,
                "object": {"before": before, "after": after},
                "fields": sorted(edits, key=lambda item: item["before"]["id"])}

    @staticmethod
    def _dictionary_edit_digest(plan):
        return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=True,
                                         separators=(",", ":")).encode()).hexdigest()

    def preview_dictionary_edit(self, model_id, layer, object_id, *,
                                expected_revision, technical_key=None, field_edits):
        """Read-only preview of explicitly selected existing metadata records."""
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            plan = self._dictionary_edit_plan(conn, model_id, layer, object_id,
                                              expected_revision, technical_key, field_edits)
        return {"plan": plan, "preview_digest": self._dictionary_edit_digest(plan)}

    def commit_dictionary_edit(self, model_id, layer, object_id, *,
                               expected_revision, technical_key=None, field_edits,
                               preview_digest, actor):
        """Recompute preview under write lock; apply exact reviewed changes atomically."""
        key(actor)
        if not isinstance(preview_digest, str) or len(preview_digest) != 64:
            raise ValueError("Preview digest required")
        with self._connection(read_only=False) as conn:
            plan = self._dictionary_edit_plan(conn, model_id, layer, object_id,
                                              expected_revision, technical_key, field_edits)
            if self._dictionary_edit_digest(plan) != preview_digest:
                raise StaleRevision("Preview differs from current edit plan")
            before, after = plan["object"]["before"], plan["object"]["after"]
            object_changed = before != after
            if object_changed:
                if conn.execute(
                    """UPDATE v3_object SET technical_key=?,revision=?
                       WHERE model_id=? AND id=? AND revision=?""",
                    (after["technical_key"], after["revision"], model_id,
                     object_id, before["revision"])).rowcount != 1:
                    raise StaleRevision("Object changed since preview")
                self._audit(conn, model_id, "object", object_id, "rename", actor, before, after)
            changed_fields = 0
            for edit in plan["fields"]:
                old, new = edit["before"], edit["after"]
                if old == new:
                    continue
                if conn.execute(
                    """UPDATE v3_field SET technical_key=?,display_name=?,data_type=?,
                       nullable=?,ordinal_position=?,description=?,expression=?,revision=?
                       WHERE model_id=? AND object_id=? AND id=? AND revision=?""",
                    (*(new[attr] for attr in FIELD_ATTRIBUTES), new["revision"], model_id,
                     object_id, old["id"], old["revision"])).rowcount != 1:
                    raise StaleRevision("Field changed since preview")
                self._audit(conn, model_id, "field", old["id"], "update", actor, old, new)
                changed_fields += 1
            return {"object": after, "fields": [item["after"] for item in plan["fields"]],
                    "object_changed": object_changed, "changed_fields": changed_fields}


    def dictionary_detail(self, model_id, layer, object_id, *, after=None, limit=50):
        """Read one dictionary object and field page from one consistent snapshot."""
        directory_page(limit, None)
        model_id, object_id = canonical_uuid(model_id), canonical_uuid(object_id)
        layer = directory_layer(layer)
        if after is None:
            position, identifier = -1, ""
        else:
            if (not isinstance(after, tuple) or len(after) != 2
                    or type(after[0]) is not int or not 0 <= after[0] <= 2147483647):
                raise ValueError("Invalid field page cursor")
            position, identifier = after[0], canonical_uuid(after[1])
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            row = conn.execute(
                """SELECT o.*,s.id AS system_id,s.technical_key AS system_key,
                   i.id AS instance_id,i.technical_key AS instance_key,n.layer,
                   n.catalog,n.schema_name,n.module,n.assignment
                   FROM v3_object o
                   JOIN v3_namespace n ON n.model_id=o.model_id AND n.id=o.namespace_id
                   JOIN v3_instance i ON i.model_id=n.model_id AND i.id=n.instance_id
                   JOIN v3_system s ON s.model_id=i.model_id AND s.id=i.system_id
                   WHERE o.model_id=? AND o.id=? AND n.layer=? AND o.kind IN ('table','view')""",
                (model_id, object_id, layer)).fetchone()
            if row is None:
                return None
            fields = [field_record(r) for r in conn.execute(
                """SELECT * FROM v3_field WHERE model_id=? AND object_id=?
                   AND (ordinal_position,id)>(?,?) ORDER BY ordinal_position,id LIMIT ?""",
                (model_id, object_id, position, identifier, limit))]
            return {"object": dict(row), "fields": fields}


    def list_dictionary_namespaces(self, model_id, layer, *, query="", after_id=None, limit=50):
        """Model/layer-scoped directory including empty namespaces, literal search."""
        cursor = directory_page(limit, after_id)
        query = key(query, allow_empty=True)
        with self._connection(read_only=True) as conn:
            return [dict(r) for r in conn.execute(
                """SELECT n.*,s.technical_key AS system_key,i.technical_key AS instance_key
                   FROM v3_namespace n
                   JOIN v3_instance i ON i.model_id=n.model_id AND i.id=n.instance_id
                   JOIN v3_system s ON s.model_id=i.model_id AND s.id=i.system_id
                   WHERE n.model_id=? AND n.layer=? AND n.id>?
                     AND (?='' OR instr(s.technical_key,?)>0 OR instr(i.technical_key,?)>0
                          OR instr(n.catalog,?)>0 OR instr(n.schema_name,?)>0 OR instr(n.module,?)>0)
                   ORDER BY n.id LIMIT ?""",
                (canonical_uuid(model_id), directory_layer(layer), cursor, *([query] * 6), limit))]

    def get_dictionary_namespace(self, model_id, layer, namespace_id):
        with self._connection(read_only=True) as conn:
            row = conn.execute(
                """SELECT n.*,s.technical_key AS system_key,i.technical_key AS instance_key
                   FROM v3_namespace n
                   JOIN v3_instance i ON i.model_id=n.model_id AND i.id=n.instance_id
                   JOIN v3_system s ON s.model_id=i.model_id AND s.id=i.system_id
                   WHERE n.model_id=? AND n.layer=? AND n.id=?""",
                (canonical_uuid(model_id), directory_layer(layer), canonical_uuid(namespace_id))).fetchone()
            return None if row is None else dict(row)


    @staticmethod
    def _projection_context(conn, model_id, namespace_id, technical_key, kind,
                            source_object_id, expected_source_revision, *, upstream_layer="source"):
        upstream_layer = directory_layer(upstream_layer)
        model_id = canonical_uuid(model_id)
        namespace_id = canonical_uuid(namespace_id)
        source_object_id = canonical_uuid(source_object_id)
        technical_key = key(technical_key)
        if kind not in ("table", "view"):
            raise ValueError("Warehouse target must be a table or view")
        if type(expected_source_revision) is not int or expected_source_revision < 0:
            raise ValueError("Nonnegative source object revision required")
        scope = conn.execute(
            """SELECT * FROM v3_namespace WHERE model_id=? AND id=? AND layer='warehouse'
               AND assignment='assigned'""", (model_id, namespace_id)).fetchone()
        if scope is None:
            raise StoreError("Assigned warehouse target namespace required")
        if conn.execute(
            "SELECT 1 FROM v3_object WHERE model_id=? AND namespace_id=? AND technical_key=?",
            (model_id, namespace_id, technical_key)).fetchone():
            raise StoreError("Warehouse object technical key already exists")
        source = conn.execute(
            """SELECT o.*,n.layer,n.assignment FROM v3_object o JOIN v3_namespace n
               ON n.model_id=o.model_id AND n.id=o.namespace_id
               WHERE o.model_id=? AND o.id=? AND n.layer=?
                 AND o.kind IN ('table','view')""", (model_id, source_object_id, upstream_layer)).fetchone()
        if source is None or (upstream_layer == "warehouse" and source["assignment"] != "assigned"):
            raise StoreError("Eligible upstream object not found in selected model")
        if source["revision"] != expected_source_revision:
            raise StaleRevision("Source object changed since selection")
        return {"version": 1, "model_id": model_id, "source_object": dict(source),
                "target_namespace": dict(scope),
                "target": {"namespace_id": namespace_id, "technical_key": technical_key, "kind": kind}}

    @staticmethod
    def _projection_plan(conn, model_id, namespace_id, technical_key, kind,
                         source_object_id, expected_source_revision, selections):
        if not isinstance(selections, list) or not 1 <= len(selections) <= 1000:
            raise ValueError("Select between 1 and 1000 source fields")
        plan = SQLiteMetadataRepository._projection_context(
            conn, model_id, namespace_id, technical_key, kind,
            source_object_id, expected_source_revision)
        fields, seen, aliases = [], set(), set()
        for position, selection in enumerate(selections, 1):
            if not isinstance(selection, dict) or set(selection) != {
                    "source_field_id", "expected_revision", "technical_key"}:
                raise ValueError("Explicit field identity, revision and destination name required")
            field_id = canonical_uuid(selection["source_field_id"])
            revision = selection["expected_revision"]
            alias = key(selection["technical_key"])
            if type(revision) is not int or revision < 0:
                raise ValueError("Nonnegative source field revision required")
            if field_id in seen or alias in aliases:
                raise ValueError("Duplicate source selection or destination technical key")
            seen.add(field_id)
            aliases.add(alias)
            row = conn.execute(
                "SELECT * FROM v3_field WHERE model_id=? AND object_id=? AND id=?",
                (model_id, source_object_id, field_id)).fetchone()
            if row is None:
                raise StoreError("Field not found in selected source object")
            original = field_record(row)
            if original["revision"] != revision:
                raise StaleRevision("Source field changed since selection")
            destination = field_values({
                "technical_key": alias, "display_name": original["display_name"],
                "data_type": original["data_type"], "nullable": original["nullable"],
                "ordinal_position": position, "description": original["description"],
                "expression": None,
            })
            fields.append({"source": original, "destination": destination, "kind": "direct"})
        return {**plan, "fields": fields}

    def preview_warehouse_projection(self, model_id, namespace_id, technical_key, kind,
                                     source_object_id, expected_source_revision, selections):
        """Read-only preview. No IDs allocated and no joins inferred."""
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            plan = self._projection_plan(conn, model_id, namespace_id, technical_key, kind,
                                         source_object_id, expected_source_revision, selections)
        return {"plan": plan, "preview_digest": self._dictionary_edit_digest(plan)}

    def commit_warehouse_projection(self, model_id, namespace_id, technical_key, kind,
                                    source_object_id, expected_source_revision, selections,
                                    *, preview_digest, actor):
        """Create a shared warehouse object, fields and direct lineage in one transaction."""
        key(actor)
        if not isinstance(preview_digest, str) or len(preview_digest) != 64:
            raise ValueError("Preview digest required")
        with self._connection(read_only=False) as conn:
            plan = self._projection_plan(conn, model_id, namespace_id, technical_key, kind,
                                         source_object_id, expected_source_revision, selections)
            if self._dictionary_edit_digest(plan) != preview_digest:
                raise StaleRevision("Projection differs from reviewed plan")
            return self._persist_projection(conn, plan, actor)

    def _persist_projection(self, conn, plan, actor):
        model_id = plan["model_id"]
        target = plan["target"]
        namespace_id, technical_key, kind = target["namespace_id"], target["technical_key"], target["kind"]
        obj = MetadataObject(str(uuid4()), model_id, namespace_id, technical_key, kind, 0)
        fields = [MetadataField(id=str(uuid4()), model_id=model_id, object_id=obj.id,
                                **item["destination"], revision=0) for item in plan["fields"]]
        mappings = []
        inputs_by_id = {}
        for f, item in zip(fields, plan["fields"]):
            mapping = {"id": str(uuid4()), "model_id": model_id, "target_field_id": f.id,
                       "kind": item["kind"], "revision": 0, "created_at": timestamp()}
            originals = item["inputs"] if "inputs" in item else [item["source"]]
            inputs = [{"ordinal_position": position, "source_field_id": original["id"],
                       "source_revision": original["revision"]}
                      for position, original in enumerate(originals, 1)]
            inputs_by_id[mapping["id"]] = inputs
            if item["kind"] == "direct":
                mapping.update(source_field_id=inputs[0]["source_field_id"],
                               source_revision=inputs[0]["source_revision"])
            else:
                mapping.update(inputs=inputs, expression=f.expression)
            mappings.append(mapping)
        ids = [obj.id] + [f.id for f in fields] + [item["id"] for item in mappings]
        if len(set(ids)) != len(ids):
            raise StoreError("Generated identity collision")
        # Check all materialized identity kinds and legacy reservations.
        for identifier in ids:
            if conn.execute("SELECT 1 FROM v3_identity_reservation WHERE target_id=?",
                            (identifier,)).fetchone():
                raise StoreError("Generated identity collides with a reservation")
            for table in ("v3_model", "v3_system", "v3_instance", "v3_namespace",
                          "v3_object", "v3_field", "v3_lineage", "v3_relationship", "v3_relationship_policy"):
                if conn.execute("SELECT 1 FROM " + table + " WHERE id=?",
                                (identifier,)).fetchone():
                    raise StoreError("Generated identity already exists")
        conn.execute(
            """INSERT INTO v3_object(id,model_id,namespace_id,technical_key,kind,revision)
               VALUES (?,?,?,?,?,?)""",
            (obj.id, model_id, namespace_id, technical_key, kind, 0))
        self._audit(conn, model_id, "object", obj.id, "create", actor, None, vars(obj))
        for f, mapping in zip(fields, mappings):
            conn.execute(
                """INSERT INTO v3_field
                   (id,model_id,object_id,technical_key,display_name,data_type,
                    nullable,ordinal_position,description,expression,revision)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (f.id, model_id, obj.id, *(getattr(f, attr) for attr in FIELD_ATTRIBUTES), 0))
            self._audit(conn, model_id, "field", f.id, "create", actor, None, vars(f))
            conn.execute(
                """INSERT INTO v3_lineage(id,model_id,target_field_id,kind,revision,created_at)
                   VALUES (?,?,?,?,?,?)""",
                tuple(mapping[attr] for attr in ("id","model_id","target_field_id",
                                                 "kind","revision","created_at")))
            for item in inputs_by_id[mapping["id"]]:
                conn.execute(
                    """INSERT INTO v3_lineage_input
                       (model_id,lineage_id,ordinal_position,source_field_id,source_revision)
                       VALUES (?,?,?,?,?)""",
                    (model_id, mapping["id"], item["ordinal_position"],
                     item["source_field_id"], item["source_revision"]))
            self._audit(conn, model_id, "lineage", mapping["id"], "create", actor, None, mapping)
        return {"object": vars(obj), "fields": [vars(f) for f in fields], "lineage": mappings}

    def list_direct_lineage(self, model_id, target_object_id, *, after_id=None, limit=50):
        """Current endpoint names plus original reviewed source revision; no joins inferred."""
        cursor = directory_page(limit, after_id)
        model_id, target_object_id = canonical_uuid(model_id), canonical_uuid(target_object_id)
        with self._connection(read_only=True) as conn:
            return [dict(row) for row in conn.execute(
                """SELECT l.id,l.model_id,l.kind,l.revision,l.created_at,l.target_field_id,
                          tf.technical_key AS target_name,tf.revision AS target_revision,
                          li.source_field_id,li.source_revision,
                          sf.technical_key AS source_name,sf.revision AS current_source_revision,
                          so.id AS source_object_id,so.technical_key AS source_object_name
                   FROM v3_lineage l
                   JOIN v3_lineage_input li ON li.model_id=l.model_id AND li.lineage_id=l.id
                   JOIN v3_field tf ON tf.model_id=l.model_id AND tf.id=l.target_field_id
                   JOIN v3_object t ON t.model_id=tf.model_id AND t.id=tf.object_id
                   JOIN v3_namespace tn ON tn.model_id=t.model_id AND tn.id=t.namespace_id
                   JOIN v3_field sf ON sf.model_id=li.model_id AND sf.id=li.source_field_id
                   JOIN v3_object so ON so.model_id=sf.model_id AND so.id=sf.object_id
                   JOIN v3_namespace sn ON sn.model_id=so.model_id AND sn.id=so.namespace_id
                   WHERE l.model_id=? AND t.id=? AND tn.layer='warehouse'
                     AND sn.layer='source' AND l.kind='direct' AND l.id>?
                   ORDER BY l.id LIMIT ?""", (model_id, target_object_id, cursor, limit))]


    @staticmethod
    def _projection_fields(conn, model_id, upstream_ids, mappings):
        """Validate ordered direct/derived fields against explicitly declared objects."""
        if not isinstance(mappings, list) or not 1 <= len(mappings) <= 1000:
            raise ValueError("Define between 1 and 1000 destination fields")
        aliases, fields = set(), []
        total_inputs = 0
        for position, mapping in enumerate(mappings, 1):
            if not isinstance(mapping, dict):
                raise ValueError("Invalid mapping")
            mode = mapping.get("kind")
            required = {"kind", "technical_key", "inputs"}
            if mode == "derived":
                required |= {"expression", "data_type", "nullable"}
            elif mode != "direct":
                raise ValueError("Direct or derived mapping required")
            if set(mapping) != required:
                raise ValueError("Unexpected mapping attributes")
            alias = key(mapping["technical_key"])
            if alias in aliases:
                raise ValueError("Duplicate destination technical key")
            aliases.add(alias)
            inputs = mapping["inputs"]
            if (not isinstance(inputs, list) or not 1 <= len(inputs) <= 64
                    or (mode == "direct" and len(inputs) != 1)):
                raise ValueError("Direct mapping requires one input; derived requires 1–64")
            total_inputs += len(inputs)
            if total_inputs > 10000:
                raise ValueError("Too many input references")
            originals, seen = [], set()
            for item in inputs:
                if not isinstance(item, dict) or set(item) != {"source_field_id", "expected_revision"}:
                    raise ValueError("Explicit input ID and revision required")
                field_id = canonical_uuid(item["source_field_id"])
                revision = item["expected_revision"]
                if type(revision) is not int or revision < 0 or field_id in seen:
                    raise ValueError("Invalid input revision or duplicate input")
                seen.add(field_id)
                row = conn.execute(
                    "SELECT * FROM v3_field WHERE model_id=? AND id=?",
                    (model_id, field_id)).fetchone()
                if row is None or row["object_id"] not in upstream_ids:
                    raise StoreError("Input is outside the selected source object(s)")
                original = field_record(row)
                if original["revision"] != revision:
                    raise StaleRevision("Input field changed since selection")
                originals.append(original)
            if mode == "direct":
                original = originals[0]
                attributes = {attr: original[attr] for attr in FIELD_ATTRIBUTES}
                attributes.update(technical_key=alias, ordinal_position=position, expression=None)
            else:
                expression = mapping["expression"]
                data_type = mapping["data_type"]
                if not isinstance(expression, str) or not expression.strip():
                    raise ValueError("Derived mapping requires a documented expression")
                if not isinstance(data_type, str) or not data_type.strip():
                    raise ValueError("Derived mapping requires an explicit destination type")
                attributes = {"technical_key": alias, "display_name": None, "data_type": data_type,
                              "nullable": mapping["nullable"], "ordinal_position": position,
                              "description": None, "expression": expression}
            fields.append({"kind": mode, "inputs": originals,
                           "destination": field_values(attributes)})
        return fields

    @staticmethod
    def _derived_projection_plan(conn, model_id, namespace_id, technical_key, kind,
                                 source_object_id, expected_source_revision, mappings,
                                 *, upstream_layer="source"):
        plan = SQLiteMetadataRepository._projection_context(
            conn, model_id, namespace_id, technical_key, kind,
            source_object_id, expected_source_revision, upstream_layer=upstream_layer)
        fields = SQLiteMetadataRepository._projection_fields(
            conn, model_id, {source_object_id}, mappings)
        if upstream_layer == "warehouse":
            SQLiteMetadataRepository._validate_upstream_graph(
                conn, model_id, {item["id"] for field in fields for item in field["inputs"]})
        return {**plan, "version": 3 if upstream_layer == "warehouse" else 2, "fields": fields,
                "expression_validation": "metadata_only_not_parsed_or_executed"}

    def preview_derived_projection(self, model_id, namespace_id, technical_key, kind,
                                   source_object_id, expected_source_revision, mappings):
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            plan = self._derived_projection_plan(conn, model_id, namespace_id, technical_key, kind,
                                                 source_object_id, expected_source_revision, mappings)
        return {"plan": plan, "preview_digest": self._dictionary_edit_digest(plan)}

    def commit_derived_projection(self, model_id, namespace_id, technical_key, kind,
                                  source_object_id, expected_source_revision, mappings,
                                  *, preview_digest, actor):
        key(actor)
        if not isinstance(preview_digest, str) or len(preview_digest) != 64:
            raise ValueError("Preview digest required")
        with self._connection(read_only=False) as conn:
            plan = self._derived_projection_plan(conn, model_id, namespace_id, technical_key, kind,
                                                 source_object_id, expected_source_revision, mappings)
            if self._dictionary_edit_digest(plan) != preview_digest:
                raise StaleRevision("Projection differs from reviewed plan")
            return self._persist_projection(conn, plan, actor)

    def list_projection_lineage(self, model_id, target_object_id, *, after_id=None, limit=50):
        """Page complete mappings; upstream may be source or warehouse in the same model."""
        cursor = directory_page(limit, after_id)
        model_id, target_object_id = canonical_uuid(model_id), canonical_uuid(target_object_id)
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            mappings = [dict(row) for row in conn.execute(
                """SELECT l.*,f.technical_key AS target_name,f.expression,
                          f.revision AS target_revision
                   FROM v3_lineage l
                   JOIN v3_field f ON f.model_id=l.model_id AND f.id=l.target_field_id
                   JOIN v3_object o ON o.model_id=f.model_id AND o.id=f.object_id
                   JOIN v3_namespace n ON n.model_id=o.model_id AND n.id=o.namespace_id
                   WHERE l.model_id=? AND o.id=? AND n.layer='warehouse' AND l.id>?
                   ORDER BY l.id LIMIT ?""", (model_id, target_object_id, cursor, limit))]
            for mapping in mappings:
                mapping["inputs"] = [dict(row) for row in conn.execute(
                    """SELECT li.ordinal_position,li.source_field_id,li.source_revision,
                              f.technical_key AS source_name,f.revision AS current_source_revision,
                              o.id AS source_object_id,o.technical_key AS source_object_name,
                              n.layer AS source_layer,n.catalog AS source_catalog,
                              n.schema_name AS source_schema,n.instance_id AS source_instance_id
                       FROM v3_lineage_input li
                       JOIN v3_field f ON f.model_id=li.model_id AND f.id=li.source_field_id
                       JOIN v3_object o ON o.model_id=f.model_id AND o.id=f.object_id
                       JOIN v3_namespace n ON n.model_id=o.model_id AND n.id=o.namespace_id
                       WHERE li.model_id=? AND li.lineage_id=? AND n.layer IN ('source','warehouse')
                       ORDER BY li.ordinal_position""", (model_id, mapping["id"]))]
                count = conn.execute(
                    "SELECT count(*) FROM v3_lineage_input WHERE model_id=? AND lineage_id=?",
                    (model_id, mapping["id"])).fetchone()[0]
                if count != len(mapping["inputs"]) or not count or (
                        mapping["kind"] == "direct" and count != 1):
                    raise StoreError("Unsupported or incomplete lineage")
                mapping["source_changed"] = any(
                    item["source_revision"] != item["current_source_revision"]
                    for item in mapping["inputs"])
            return mappings


    @staticmethod
    def _validate_upstream_graph(conn, model_id, roots):
        """Iterative DFS over selected ancestors; reject cycles and malformed edges.

        Unmapped warehouse fields are permitted as explicitly captured physical
        fields; absence of recorded lineage is not evidence of ultimate origin.
        No arbitrary existing-target edit is allowed by the chain API.
        """
        active, done = set(), set()
        edges = 0
        for root in sorted(roots):
            stack = [(root, False)]
            while stack:
                identifier, leaving = stack.pop()
                if leaving:
                    active.remove(identifier)
                    done.add(identifier)
                    continue
                if identifier in active:
                    raise StoreError("Circular upstream lineage")
                if identifier in done:
                    continue
                if len(done) + len(active) >= 20000:
                    raise StoreError("Upstream lineage exceeds validation limit")
                field = conn.execute(
                    """SELECT n.layer,n.assignment,o.kind FROM v3_field f
                       JOIN v3_object o ON o.model_id=f.model_id AND o.id=f.object_id
                       JOIN v3_namespace n ON n.model_id=o.model_id AND n.id=o.namespace_id
                       WHERE f.model_id=? AND f.id=?""", (model_id, identifier)).fetchone()
                if (field is None or field["layer"] not in ("source", "warehouse")
                        or field["kind"] not in ("table", "view")):
                    raise StoreError("Unsupported upstream lineage endpoint")
                mapping = conn.execute(
                    "SELECT id,kind FROM v3_lineage WHERE model_id=? AND target_field_id=?",
                    (model_id, identifier)).fetchone()
                active.add(identifier)
                stack.append((identifier, True))
                if mapping is None:
                    continue
                if field["layer"] != "warehouse":
                    raise StoreError("Source fields cannot have upstream mappings in this workflow")
                inputs = conn.execute(
                    """SELECT ordinal_position,source_field_id FROM v3_lineage_input
                       WHERE model_id=? AND lineage_id=? ORDER BY ordinal_position""",
                    (model_id, mapping["id"])).fetchall()
                if (not 1 <= len(inputs) <= 64
                        or (mapping["kind"] == "direct" and len(inputs) != 1)
                        or [r["ordinal_position"] for r in inputs] != list(range(1,len(inputs)+1))):
                    raise StoreError("Incomplete or invalid upstream mapping")
                edges += len(inputs)
                if edges > 100000:
                    raise StoreError("Upstream lineage exceeds edge validation limit")
                stack.extend((r["source_field_id"], False) for r in reversed(inputs))

    def preview_warehouse_chain(self, model_id, namespace_id, technical_key, kind,
                                upstream_object_id, expected_upstream_revision, mappings):
        """Read-only warehouse-to-new-warehouse projection; no inferred joins."""
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            plan = self._derived_projection_plan(
                conn, model_id, namespace_id, technical_key, kind, upstream_object_id,
                expected_upstream_revision, mappings, upstream_layer="warehouse")
        return {"plan": plan, "preview_digest": self._dictionary_edit_digest(plan)}

    def commit_warehouse_chain(self, model_id, namespace_id, technical_key, kind,
                               upstream_object_id, expected_upstream_revision, mappings,
                               *, preview_digest, actor):
        key(actor)
        if not isinstance(preview_digest, str) or len(preview_digest) != 64:
            raise ValueError("Preview digest required")
        with self._connection(read_only=False) as conn:
            plan = self._derived_projection_plan(
                conn, model_id, namespace_id, technical_key, kind, upstream_object_id,
                expected_upstream_revision, mappings, upstream_layer="warehouse")
            if self._dictionary_edit_digest(plan) != preview_digest:
                raise StaleRevision("Projection differs from reviewed plan")
            return self._persist_projection(conn, plan, actor)


    @staticmethod
    def _multi_projection_plan(conn, model_id, namespace_id, technical_key, kind,
                               upstream_objects, mappings):
        """Create metadata only, never infer joins between upstream objects."""
        if not isinstance(upstream_objects, list) or not 2 <= len(upstream_objects) <= 64:
            raise ValueError("Declare between 2 and 64 upstream objects")
        objects, ids, target = [], set(), None
        for item in upstream_objects:
            if not isinstance(item, dict) or set(item) != {"object_id", "expected_revision", "layer"}:
                raise ValueError("Explicit upstream object ID, revision and layer required")
            identifier = canonical_uuid(item["object_id"])
            if identifier in ids:
                raise ValueError("Duplicate upstream object")
            ids.add(identifier)
            context = SQLiteMetadataRepository._projection_context(
                conn, model_id, namespace_id, technical_key, kind,
                identifier, item["expected_revision"], upstream_layer=item["layer"])
            if target is None:
                target = {"model_id": context["model_id"], "target_namespace": context["target_namespace"],
                          "target": context["target"]}
            # Record the exact namespace as part of the preview. Object IDs,
            # not labels or guessed names, identify each input.
            original = context["source_object"]
            scope = conn.execute("SELECT * FROM v3_namespace WHERE model_id=? AND id=?",
                                 (model_id, original["namespace_id"])).fetchone()
            if scope is None:
                raise StoreError("Upstream namespace unavailable")
            objects.append({"object": original, "namespace": dict(scope)})
        fields = SQLiteMetadataRepository._projection_fields(conn, model_id, ids, mappings)
        actual = {item["object_id"] for field in fields for item in field["inputs"]}
        if actual != ids:
            raise ValueError("Every declared upstream object must contribute an input")
        # Both layers are checked, including deliberately malformed historical
        # source mappings. New destination identity cannot create a back edge.
        SQLiteMetadataRepository._validate_upstream_graph(
            conn, model_id, {item["id"] for field in fields for item in field["inputs"]})
        return {**target, "version": 4, "upstream_objects": objects, "fields": fields,
                "expression_validation": "metadata_only_not_parsed_or_executed",
                "relationship_validation": "not_defined_no_joins_inferred"}

    def preview_multi_projection(self, model_id, namespace_id, technical_key, kind,
                                 upstream_objects, mappings):
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            plan = self._multi_projection_plan(conn, model_id, namespace_id, technical_key, kind,
                                               upstream_objects, mappings)
        return {"plan": plan, "preview_digest": self._dictionary_edit_digest(plan)}

    def commit_multi_projection(self, model_id, namespace_id, technical_key, kind,
                                upstream_objects, mappings, *, preview_digest, actor):
        key(actor)
        if not isinstance(preview_digest, str) or len(preview_digest) != 64:
            raise ValueError("Preview digest required")
        with self._connection(read_only=False) as conn:
            plan = self._multi_projection_plan(conn, model_id, namespace_id, technical_key, kind,
                                               upstream_objects, mappings)
            if self._dictionary_edit_digest(plan) != preview_digest:
                raise StaleRevision("Projection differs from reviewed plan")
            return self._persist_projection(conn, plan, actor)


    @staticmethod
    def _relationship_scope(conn, model_id, layer, owner_namespace_id):
        model_id, layer, owner_namespace_id = (
            canonical_uuid(model_id), directory_layer(layer), canonical_uuid(owner_namespace_id))
        owner = conn.execute(
            """SELECT * FROM v3_namespace WHERE model_id=? AND id=? AND layer=?
               AND assignment='assigned'""", (model_id, owner_namespace_id, layer)).fetchone()
        if owner is None:
            raise StoreError("Assigned relationship owner namespace required")
        return dict(owner)

    @staticmethod
    def _relationship_plan(conn, model_id, layer, owner_namespace_id, definition):
        owner = SQLiteMetadataRepository._relationship_scope(conn, model_id, layer, owner_namespace_id)
        required = {"technical_key","left_object_id","right_object_id","left_object_revision",
                    "right_object_revision","cardinality","review_state","evidence","groups"}
        if not isinstance(definition, dict) or set(definition) != required:
            raise ValueError("Explicit relationship definition required")
        name = key(definition["technical_key"])
        cardinality, review, evidence = (definition[x] for x in ("cardinality","review_state","evidence"))
        if cardinality not in ("unknown","one_to_one","one_to_many","many_to_one","many_to_many"):
            raise ValueError("Invalid cardinality")
        if (review not in ("candidate","reviewed") or not isinstance(evidence,str)
                or len(evidence)>65536 or "\x00" in evidence or (review=="reviewed" and not evidence.strip())):
            raise ValueError("Invalid review state or evidence")
        endpoints = []
        for side in ("left","right"):
            oid = canonical_uuid(definition[side+"_object_id"])
            revision = definition[side+"_object_revision"]
            if type(revision) is not int or revision < 0:
                raise ValueError("Object revision required")
            row = conn.execute(
                """SELECT o.*,n.instance_id,n.layer,n.assignment FROM v3_object o
                   JOIN v3_namespace n ON n.model_id=o.model_id AND n.id=o.namespace_id
                   WHERE o.model_id=? AND o.id=? AND n.instance_id=? AND n.layer=?
                   AND n.assignment='assigned' AND o.kind IN ('table','view')""",
                (model_id,oid,owner["instance_id"],layer)).fetchone()
            if row is None:
                raise StoreError("Endpoint outside assigned owner instance and layer")
            if row["revision"] != revision:
                raise StaleRevision("Relationship endpoint object changed")
            endpoints.append(dict(row))
        left, right = endpoints
        if left["id"] == right["id"]:
            raise ValueError("Self-join aliases are not supported by this foundation")
        if owner_namespace_id not in (left["namespace_id"],right["namespace_id"]):
            raise StoreError("Owner must be an endpoint namespace")
        groups = definition["groups"]
        if not isinstance(groups,list) or not 1 <= len(groups) <= 32:
            raise ValueError("Define 1–32 OR groups of AND predicates")
        operators = {"=":"=", "<>":"<>", "<":">", "<=":">=", ">":"<", ">=":"<="}
        normalized, seen_groups, planned, total = [], set(), [], 0
        for group in groups:
            if not isinstance(group,list) or not 1 <= len(group) <= 64:
                raise ValueError("Define 1–64 predicates per group")
            total += len(group)
            if total > 256:
                raise ValueError("Maximum 256 predicates")
            seen, predicates = set(), []
            for pred in group:
                if not isinstance(pred,dict) or set(pred) != {
                        "left_field_id","right_field_id","left_field_revision","right_field_revision","operator"}:
                    raise ValueError("Explicit field IDs, revisions and comparison required")
                op = pred["operator"]
                if not isinstance(op,str) or op not in operators:
                    raise ValueError("Unsupported comparison")
                fields = []
                for side,obj in (("left",left),("right",right)):
                    fid = canonical_uuid(pred[side+"_field_id"])
                    rev = pred[side+"_field_revision"]
                    if type(rev) is not int or rev < 0:
                        raise ValueError("Field revision required")
                    row = conn.execute("SELECT * FROM v3_field WHERE model_id=? AND object_id=? AND id=?",
                                       (model_id,obj["id"],fid)).fetchone()
                    if row is None:
                        raise StoreError("Predicate field outside declared endpoint")
                    if row["revision"] != rev:
                        raise StaleRevision("Predicate field changed")
                    fields.append(field_record(row))
                lf, rf = fields
                signature = (lf["id"],op,rf["id"]) if left["id"] < right["id"] else (rf["id"],operators[op],lf["id"])
                if signature in seen:
                    raise ValueError("Duplicate predicate")
                seen.add(signature)
                predicates.append({"left":lf,"operator":op,"right":rf})
            group_key = tuple(sorted(seen))
            if group_key in seen_groups:
                raise ValueError("Duplicate predicate group")
            seen_groups.add(group_key)
            normalized.append(group_key)
            planned.append(predicates)
        semantic_key = SQLiteMetadataRepository._dictionary_edit_digest(
            {"objects":sorted((left["id"],right["id"])),"groups":sorted(normalized)})
        if conn.execute(
                """SELECT 1 FROM v3_relationship WHERE model_id=? AND owner_namespace_id=?
                   AND (technical_key=? OR semantic_key=?)""",
                (model_id,owner_namespace_id,name,semantic_key)).fetchone():
            raise StoreError("Relationship name or equivalent predicates already exist in owner scope")
        return {"version":1,"model_id":model_id,"owner":owner,"technical_key":name,
                "left":left,"right":right,"cardinality":cardinality,"review_state":review,
                "evidence":evidence,"provenance":"manual","semantic_key":semantic_key,
                "group_semantics":"OR_of_AND","groups":planned}

    def preview_relationship(self, model_id, layer, owner_namespace_id, definition):
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            plan = self._relationship_plan(conn, model_id, layer, owner_namespace_id, definition)
        return {"plan":plan,"preview_digest":self._dictionary_edit_digest(plan)}

    def commit_relationship(self, model_id, layer, owner_namespace_id, definition, *, preview_digest, actor):
        key(actor)
        if not isinstance(preview_digest,str) or len(preview_digest)!=64:
            raise ValueError("Preview digest required")
        with self._connection(read_only=False) as conn:
            plan = self._relationship_plan(conn, model_id, layer, owner_namespace_id, definition)
            if self._dictionary_edit_digest(plan) != preview_digest:
                raise StaleRevision("Relationship differs from reviewed plan")
            identifier = str(uuid4())
            if conn.execute("SELECT 1 FROM v3_identity_reservation WHERE target_id=?",(identifier,)).fetchone():
                raise StoreError("Generated identity collides with reservation")
            for table in ("v3_model","v3_system","v3_instance","v3_namespace","v3_object",
                          "v3_field","v3_lineage","v3_relationship","v3_relationship_policy"):
                if conn.execute("SELECT 1 FROM "+table+" WHERE id=?",(identifier,)).fetchone():
                    raise StoreError("Generated identity collision")
            record = {"id":identifier,"model_id":model_id,"owner_namespace_id":owner_namespace_id,
                      "technical_key":plan["technical_key"],"left_object_id":plan["left"]["id"],
                      "right_object_id":plan["right"]["id"],"left_object_revision":plan["left"]["revision"],
                      "right_object_revision":plan["right"]["revision"],
                      **{k:plan[k] for k in ("cardinality","review_state","evidence","provenance","semantic_key")},
                      "revision":0,"created_at":timestamp()}
            conn.execute("""INSERT INTO v3_relationship
                (id,model_id,owner_namespace_id,technical_key,left_object_id,right_object_id,
                 left_object_revision,right_object_revision,cardinality,review_state,evidence,provenance,
                 semantic_key,revision,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",tuple(record.values()))
            for gi, group in enumerate(plan["groups"],1):
                conn.execute("INSERT INTO v3_predicate_group VALUES (?,?,?)",(model_id,identifier,gi))
                for pi,pred in enumerate(group,1):
                    lf,rf = pred["left"],pred["right"]
                    conn.execute("INSERT INTO v3_predicate VALUES (?,?,?,?,?,?,?,?,?)",
                                 (model_id,identifier,gi,pi,lf["id"],rf["id"],lf["revision"],rf["revision"],pred["operator"]))
            self._audit(conn,model_id,"relationship",identifier,"create",actor,None,
                        {"relationship":record,"plan":plan})
            return {**record,"groups":plan["groups"],"group_semantics":plan["group_semantics"]}

    @staticmethod
    def _relationship_record(conn, model_id, relationship_id, layer):
        row = conn.execute(
            """SELECT r.*,lo.technical_key AS left_object_name,ro.technical_key AS right_object_name,
                      lo.revision AS current_left_object_revision,ro.revision AS current_right_object_revision
               FROM v3_relationship r
               JOIN v3_namespace n ON n.model_id=r.model_id AND n.id=r.owner_namespace_id
               JOIN v3_object lo ON lo.model_id=r.model_id AND lo.id=r.left_object_id
               JOIN v3_object ro ON ro.model_id=r.model_id AND ro.id=r.right_object_id
               WHERE r.model_id=? AND r.id=? AND n.layer=? AND n.assignment='assigned'""",
            (model_id,relationship_id,layer)).fetchone()
        if row is None:
            return None
        record = dict(row)
        groups = []
        for group in conn.execute("SELECT group_position FROM v3_predicate_group WHERE model_id=? AND relationship_id=? ORDER BY group_position",
                                  (model_id,relationship_id)):
            if group["group_position"] != len(groups)+1:
                raise StoreError("Invalid stored predicate group order")
            preds = [dict(p) for p in conn.execute(
                """SELECT p.*,lf.technical_key AS left_field_name,rf.technical_key AS right_field_name,
                          lf.revision AS current_left_field_revision,rf.revision AS current_right_field_revision
                   FROM v3_predicate p
                   JOIN v3_field lf ON lf.model_id=p.model_id AND lf.id=p.left_field_id
                   JOIN v3_field rf ON rf.model_id=p.model_id AND rf.id=p.right_field_id
                   WHERE p.model_id=? AND p.relationship_id=? AND p.group_position=?
                     AND lf.object_id=? AND rf.object_id=?
                   ORDER BY p.predicate_position""",
                (model_id,relationship_id,group["group_position"],record["left_object_id"],record["right_object_id"]))]
            count = conn.execute("SELECT count(*) FROM v3_predicate WHERE model_id=? AND relationship_id=? AND group_position=?",
                                 (model_id,relationship_id,group["group_position"])).fetchone()[0]
            if not preds or count!=len(preds) or [p["predicate_position"] for p in preds]!=list(range(1,len(preds)+1)):
                raise StoreError("Invalid stored predicate endpoints or order")
            groups.append(preds)
        if not groups:
            raise StoreError("Incomplete stored relationship")
        record["groups"] = groups
        record["group_semantics"] = "OR_of_AND"
        record["review_required"] = (
            record["left_object_revision"] != record["current_left_object_revision"]
            or record["right_object_revision"] != record["current_right_object_revision"]
            or any(p["left_field_revision"] != p["current_left_field_revision"]
                   or p["right_field_revision"] != p["current_right_field_revision"]
                   for group in groups for p in group))
        return record

    def get_relationship(self, model_id, layer, relationship_id):
        model_id, layer, relationship_id = canonical_uuid(model_id), directory_layer(layer), canonical_uuid(relationship_id)
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            return self._relationship_record(conn,model_id,relationship_id,layer)

    def list_relationships(self, model_id, layer, owner_namespace_id, *, after_id=None, limit=50):
        cursor = directory_page(limit,after_id)
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            self._relationship_scope(conn,model_id,layer,owner_namespace_id)
            ids = [row["id"] for row in conn.execute(
                "SELECT id FROM v3_relationship WHERE model_id=? AND owner_namespace_id=? AND id>? ORDER BY id LIMIT ?",
                (model_id,owner_namespace_id,cursor,limit))]
            return [self._relationship_record(conn,model_id,identifier,layer) for identifier in ids]

    @staticmethod
    def _inheritance_object(conn, model_id, object_id, layer, instance_id):
        row = conn.execute(
            """SELECT o.*,n.instance_id,n.layer,n.assignment FROM v3_object o
               JOIN v3_namespace n ON n.model_id=o.model_id AND n.id=o.namespace_id
               WHERE o.model_id=? AND o.id=? AND n.layer=? AND n.instance_id=?
                 AND n.assignment='assigned' AND o.kind IN ('table','view')""",
            (model_id,object_id,layer,instance_id)).fetchone()
        if row is None:
            raise StoreError("Relationship endpoint outside assigned instance and layer")
        return dict(row)

    @staticmethod
    def _inheritance_field(conn, model_id, field_id):
        row = conn.execute(
            """SELECT f.*,o.revision AS object_revision,o.kind AS object_kind,
                      n.layer,n.assignment,n.instance_id
               FROM v3_field f
               JOIN v3_object o ON o.model_id=f.model_id AND o.id=f.object_id
               JOIN v3_namespace n ON n.model_id=o.model_id AND n.id=o.namespace_id
               WHERE f.model_id=? AND f.id=?""", (model_id,field_id)).fetchone()
        if row is None:
            raise StoreError("Missing lineage endpoint")
        return field_record(row)

    @staticmethod
    def _inheritance_paths(conn, model_id, target_object_id, upstream_fields, budget):
        """Find compatible direct paths from explicitly selected target fields.

        No traversal from expressions/derived mappings or by technical name.
        A terminal is a predicate field of the selected upstream relationship.
        A warehouse terminal may itself be calculated: the upstream relation
        already describes that value; only downstream hops must be direct.
        """
        ids = [row["id"] for row in conn.execute(
            "SELECT id FROM v3_field WHERE model_id=? AND object_id=? ORDER BY id LIMIT 1001",
            (model_id,target_object_id))]
        if len(ids)>1000:
            raise StoreError("Inheritance target exceeds 1000-field validation limit")
        matches = {fid:[] for fid in upstream_fields}
        for target_id in ids:
            field = SQLiteMetadataRepository._inheritance_field(conn,model_id,target_id)
            target, path, seen = field, [], set()
            while True:
                budget[0] += 1
                if budget[0]>20000 or len(path)>32:
                    raise StoreError("Inheritance lineage validation limit exceeded")
                fid = field["id"]
                if fid in seen:
                    raise StoreError("Circular inheritance lineage")
                seen.add(fid)
                if (field["assignment"]!="assigned" or field["object_kind"] not in ("table","view")
                        or field["layer"] not in ("source","warehouse")):
                    break
                if path and fid in upstream_fields:
                    matches[fid].append({"target":target,"path":path})
                    break
                if field["layer"]!="warehouse" or field["expression"] is not None:
                    break
                mapping = conn.execute(
                    "SELECT * FROM v3_lineage WHERE model_id=? AND target_field_id=?",
                    (model_id,fid)).fetchone()
                if mapping is None or mapping["kind"]!="direct":
                    break
                inputs = conn.execute(
                    "SELECT * FROM v3_lineage_input WHERE model_id=? AND lineage_id=? ORDER BY ordinal_position",
                    (model_id,mapping["id"])).fetchall()
                if len(inputs)!=1 or inputs[0]["ordinal_position"]!=1:
                    raise StoreError("Incomplete direct inheritance lineage")
                source = SQLiteMetadataRepository._inheritance_field(conn,model_id,inputs[0]["source_field_id"])
                if (source["revision"]!=inputs[0]["source_revision"]
                        or not source["data_type"] or not source["data_type"].strip()
                        or source["data_type"]!=field["data_type"] or source["nullable"]!=field["nullable"]):
                    break
                path.append({"mapping_id":mapping["id"],"mapping_revision":mapping["revision"],
                             "target_field_id":fid,"target_revision":field["revision"],
                             "source_field_id":source["id"],"source_revision":source["revision"],
                             "target_object_revision":field["object_revision"],
                             "source_object_revision":source["object_revision"]})
                field = source
        return matches

    @staticmethod
    def _inherited_relationship_candidate(conn, model_id, upstream_layer, relationship_id,
                                          owner_namespace_id, left_object_id, right_object_id):
        model_id, relationship_id = canonical_uuid(model_id), canonical_uuid(relationship_id)
        owner_namespace_id = canonical_uuid(owner_namespace_id)
        left_object_id, right_object_id = canonical_uuid(left_object_id), canonical_uuid(right_object_id)
        upstream_layer = directory_layer(upstream_layer)
        owner = SQLiteMetadataRepository._relationship_scope(conn,model_id,"warehouse",owner_namespace_id)
        targets = [SQLiteMetadataRepository._inheritance_object(conn,model_id,oid,"warehouse",owner["instance_id"])
                   for oid in (left_object_id,right_object_id)]
        if left_object_id==right_object_id or owner_namespace_id not in {t["namespace_id"] for t in targets}:
            raise StoreError("Distinct warehouse endpoints and an endpoint owner are required")
        upstream = SQLiteMetadataRepository._relationship_record(conn,model_id,relationship_id,upstream_layer)
        if upstream is None:
            raise StoreError("Upstream relationship unavailable in selected model and layer")
        upstream_owner = SQLiteMetadataRepository._relationship_scope(
            conn,model_id,upstream_layer,upstream["owner_namespace_id"])
        originals = [SQLiteMetadataRepository._inheritance_object(
            conn,model_id,upstream[side+"_object_id"],upstream_layer,upstream_owner["instance_id"])
                     for side in ("left","right")]
        if upstream_owner["id"] not in {o["namespace_id"] for o in originals}:
            raise StoreError("Invalid upstream relationship owner")
        local_ids = [row["id"] for row in conn.execute(
            """SELECT r.id FROM v3_relationship r JOIN v3_namespace n
               ON n.model_id=r.model_id AND n.id=r.owner_namespace_id
               WHERE r.model_id=? AND n.layer='warehouse' AND n.instance_id=? AND n.assignment='assigned'
               AND ((r.left_object_id=? AND r.right_object_id=?) OR (r.left_object_id=? AND r.right_object_id=?))
               ORDER BY r.id LIMIT 1001""",
            (model_id,owner["instance_id"],left_object_id,right_object_id,right_object_id,left_object_id))]
        if len(local_ids)>1000:
            raise StoreError("Local relationship conflict inspection limit exceeded")
        issues, groups, selected = [], [], {}
        if upstream["review_state"]!="reviewed" or upstream["review_required"]:
            issues.append({"reason":"upstream_review_required"})
        if not issues:
            budget = [0]
            for side,target in zip(("left","right"),targets):
                required = {p[side+"_field_id"] for group in upstream["groups"] for p in group}
                matches = SQLiteMetadataRepository._inheritance_paths(conn,model_id,target["id"],required,budget)
                for fid in sorted(required):
                    paths = matches[fid]
                    if len(paths)!=1:
                        issues.append({"side":side,"upstream_field_id":fid,
                                       "reason":"missing_or_incompatible_mapping" if not paths else "ambiguous_mapping",
                                       "candidate_target_field_ids":[p["target"]["id"] for p in paths]})
                    else:
                        selected[(side,fid)] = paths[0]
            # Never return a partial predicate set, even if only one OR arm fails.
            if not issues:
                for group in upstream["groups"]:
                    predicates = []
                    for p in group:
                        left = selected[("left",p["left_field_id"])]
                        right = selected[("right",p["right_field_id"])]
                        predicates.append({"left_field_id":left["target"]["id"],
                                           "left_field_revision":left["target"]["revision"],
                                           "right_field_id":right["target"]["id"],
                                           "right_field_revision":right["target"]["revision"],
                                           "operator":p["operator"],"left_lineage":left,"right_lineage":right})
                    groups.append(predicates)
        result = {"model_id":model_id,"owner":owner,"upstream_layer":upstream_layer,"upstream":upstream,
                  "left":targets[0],"right":targets[1],"group_semantics":"OR_of_AND","groups":groups,
                  "status":"blocked" if issues else "candidate","issues":issues,
                  "local_relationship_ids":local_ids,"effective":False,
                  "review_state":"candidate","provenance":"inherited",
                  "upstream_cardinality":upstream["cardinality"],"cardinality":"unknown"}
        return {**result,"candidate_digest":SQLiteMetadataRepository._dictionary_edit_digest(result)}

    def inherited_relationship_candidate(self, model_id, upstream_layer, relationship_id,
                                          owner_namespace_id, left_object_id, right_object_id):
        """Inspect one explicit upstream relation and ordered warehouse object pair.

        A candidate is never an effective join, persisted record or SQL proof.
        """
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            return self._inherited_relationship_candidate(conn,model_id,upstream_layer,relationship_id,
                                                          owner_namespace_id,left_object_id,right_object_id)

    @staticmethod
    def _relationship_policy_row(conn, candidate):
        row = conn.execute(
            """SELECT * FROM v3_relationship_policy WHERE model_id=? AND owner_namespace_id=?
               AND upstream_relationship_id=? AND left_object_id=? AND right_object_id=?""",
            (candidate["model_id"],candidate["owner"]["id"],candidate["upstream"]["id"],
             candidate["left"]["id"],candidate["right"]["id"])).fetchone()
        if row is None:
            return None
        if row["upstream_layer"]!=candidate["upstream_layer"]:
            raise StoreError("Stored policy upstream layer mismatch")
        return dict(row)

    @staticmethod
    def _competing_relationship_policies(conn, candidate, current):
        a,b = sorted((candidate["left"]["id"],candidate["right"]["id"]))
        return [dict(row) for row in conn.execute(
            """SELECT id,revision,decision,upstream_relationship_id,left_object_id,right_object_id
               FROM v3_relationship_policy WHERE model_id=? AND owner_namespace_id=?
                 AND min(left_object_id,right_object_id)=? AND max(left_object_id,right_object_id)=?
                 AND decision IN ('inherit','override') AND id<>? ORDER BY id""",
            (candidate["model_id"],candidate["owner"]["id"],a,b,current["id"] if current else ""))]

    @staticmethod
    def _relationship_policy_basis(conn, candidate, decision, replacement_relationship_id):
        """Re-evaluate only the exact reviewed candidate/replacement; never choose a join."""
        if decision not in ("inherit","override","exclude"):
            raise ValueError("Explicit inherit, override or exclude decision required")
        if decision=="override":
            replacement_relationship_id = canonical_uuid(replacement_relationship_id)
        elif replacement_relationship_id is not None:
            raise ValueError("Only override accepts a replacement relationship")
        issues, replacement, effective = [], None, None
        if decision=="inherit":
            if candidate["status"]!="candidate":
                issues.append("incomplete_inherited_candidate")
            if candidate["local_relationship_ids"]:
                issues.append("local_relationship_conflict")
            if not issues:
                fields = ("left_field_id","right_field_id","left_field_revision","right_field_revision","operator")
                effective = {"kind":"inherited","relationship_id":candidate["upstream"]["id"],
                             "cardinality":"unknown","groups":[[{k:p[k] for k in fields}
                                                                    for p in g] for g in candidate["groups"]]}
        elif decision=="override":
            if (replacement_relationship_id not in candidate["local_relationship_ids"]
                    or replacement_relationship_id==candidate["upstream"]["id"]):
                issues.append("replacement_outside_local_pair")
            else:
                replacement = SQLiteMetadataRepository._relationship_record(
                    conn,candidate["model_id"],replacement_relationship_id,"warehouse")
                if replacement is None or replacement["review_state"]!="reviewed" or replacement["review_required"]:
                    issues.append("replacement_review_required")
                else:
                    # Explicitly normalize direction, including non-equality
                    # comparisons and asymmetric cardinality, to the candidate.
                    reverse = replacement["left_object_id"]!=candidate["left"]["id"]
                    expected = (candidate["right"]["id"],candidate["left"]["id"]) if reverse else (
                                candidate["left"]["id"],candidate["right"]["id"])
                    if (replacement["left_object_id"],replacement["right_object_id"])!=expected:
                        raise StoreError("Replacement endpoint mismatch")
                    if replacement["owner_namespace_id"] not in (candidate["left"]["namespace_id"],candidate["right"]["namespace_id"]):
                        raise StoreError("Invalid replacement relationship owner")
                    operators = {"=":"=","<>":"<>","<":">","<=":">=",">":"<",">=":"<="}
                    groups = []
                    for group in replacement["groups"]:
                        predicates = []
                        for p in group:
                            left,right = ("right","left") if reverse else ("left","right")
                            predicates.append({"left_field_id":p[left+"_field_id"],"right_field_id":p[right+"_field_id"],
                                               "left_field_revision":p[left+"_field_revision"],
                                               "right_field_revision":p[right+"_field_revision"],
                                               "operator":operators[p["operator"]] if reverse else p["operator"]})
                        groups.append(predicates)
                    cardinality = replacement["cardinality"]
                    if reverse:
                        cardinality = {"many_to_one":"one_to_many","one_to_many":"many_to_one"}.get(cardinality,cardinality)
                    effective = {"kind":"override","relationship_id":replacement_relationship_id,
                                 "cardinality":cardinality,"groups":groups}
        if effective is not None:
            effective.update(left_object_id=candidate["left"]["id"],right_object_id=candidate["right"]["id"],
                             group_semantics="OR_of_AND")
        basis = {"version":1,"candidate_digest":candidate["candidate_digest"],"decision":decision,
                 "replacement_relationship_id":replacement_relationship_id,"replacement":replacement}
        return {"basis_digest":SQLiteMetadataRepository._dictionary_edit_digest(basis),
                "replacement":replacement,"issues":issues,"effective_join":effective}

    @staticmethod
    def _relationship_policy_plan(conn, model_id, upstream_layer, relationship_id,
                                  owner_namespace_id, left_object_id, right_object_id, *,
                                  decision, replacement_relationship_id, evidence, expected_revision):
        if not isinstance(evidence,str) or not evidence.strip() or len(evidence)>65536 or "\x00" in evidence:
            raise ValueError("Explicit policy review evidence required")
        if expected_revision is not None and (type(expected_revision) is not int or expected_revision<0):
            raise ValueError("Expected nonnegative policy revision or null for creation")
        candidate = SQLiteMetadataRepository._inherited_relationship_candidate(
            conn,model_id,upstream_layer,relationship_id,owner_namespace_id,left_object_id,right_object_id)
        current = SQLiteMetadataRepository._relationship_policy_row(conn,candidate)
        if (current["revision"] if current else None)!=expected_revision:
            raise StaleRevision("Policy revision changed or creation was already committed")
        basis = SQLiteMetadataRepository._relationship_policy_basis(conn,candidate,decision,replacement_relationship_id)
        competing = SQLiteMetadataRepository._competing_relationship_policies(conn,candidate,current)
        if basis["issues"]:
            raise StoreError("Policy cannot be selected: "+", ".join(basis["issues"]))
        if decision!="exclude" and competing:
            raise StoreError("Conflicting selected policy for this namespace and warehouse pair; exclude it first")
        proposed_join = basis.pop("effective_join")
        return {"version":1,"candidate":candidate,"decision":decision,"evidence":evidence,
                "replacement_relationship_id":replacement_relationship_id,"current":current,
                "competing_policies":competing,"proposed_join":proposed_join,"effective":False,**basis}

    def preview_relationship_policy(self, model_id, upstream_layer, relationship_id,
                                    owner_namespace_id, left_object_id, right_object_id, *,
                                    decision, replacement_relationship_id, evidence, expected_revision):
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            plan = self._relationship_policy_plan(conn,model_id,upstream_layer,relationship_id,
                owner_namespace_id,left_object_id,right_object_id,decision=decision,
                replacement_relationship_id=replacement_relationship_id,evidence=evidence,expected_revision=expected_revision)
            return {"plan":plan,"preview_digest":self._dictionary_edit_digest(plan)}

    def commit_relationship_policy(self, model_id, upstream_layer, relationship_id,
                                   owner_namespace_id, left_object_id, right_object_id, *,
                                   decision, replacement_relationship_id, evidence, expected_revision,
                                   preview_digest, actor):
        key(actor)
        if not isinstance(preview_digest,str) or len(preview_digest)!=64:
            raise ValueError("Preview digest required")
        with self._connection(read_only=False) as conn:
            plan = self._relationship_policy_plan(conn,model_id,upstream_layer,relationship_id,
                owner_namespace_id,left_object_id,right_object_id,decision=decision,
                replacement_relationship_id=replacement_relationship_id,evidence=evidence,expected_revision=expected_revision)
            if self._dictionary_edit_digest(plan)!=preview_digest:
                raise StaleRevision("Policy differs from reviewed preview")
            current = plan["current"]
            now = timestamp()
            fields = {"decision":decision,"replacement_relationship_id":replacement_relationship_id,"evidence":evidence,
                      "candidate_digest":plan["candidate"]["candidate_digest"],"basis_digest":plan["basis_digest"],
                      "updated_at":now}
            if current is None:
                identifier = str(uuid4())
                if conn.execute("SELECT 1 FROM v3_identity_reservation WHERE target_id=?",(identifier,)).fetchone():
                    raise StoreError("Generated identity collides with reservation")
                for table in ("v3_model","v3_system","v3_instance","v3_namespace","v3_object","v3_field",
                              "v3_lineage","v3_relationship","v3_relationship_policy"):
                    if conn.execute("SELECT 1 FROM "+table+" WHERE id=?",(identifier,)).fetchone():
                        raise StoreError("Generated identity collision")
                record = {"id":identifier,"model_id":model_id,"owner_namespace_id":owner_namespace_id,
                          "upstream_relationship_id":relationship_id,"upstream_layer":upstream_layer,
                          "left_object_id":left_object_id,"right_object_id":right_object_id,
                          **fields,"revision":0,"created_at":now}
                conn.execute("""INSERT INTO v3_relationship_policy
                    (id,model_id,owner_namespace_id,upstream_relationship_id,upstream_layer,left_object_id,right_object_id,
                     decision,replacement_relationship_id,evidence,candidate_digest,basis_digest,updated_at,revision,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",tuple(record.values()))
            else:
                identifier = current["id"]
                record = {**current,**fields,"revision":current["revision"]+1}
                changed = conn.execute("""UPDATE v3_relationship_policy SET decision=?,replacement_relationship_id=?,
                    evidence=?,candidate_digest=?,basis_digest=?,updated_at=?,revision=? WHERE model_id=? AND id=? AND revision=?""",
                    (*fields.values(),record["revision"],model_id,identifier,expected_revision)).rowcount
                if changed!=1:
                    raise StaleRevision("Policy revision changed")
            self._audit(conn,model_id,"relationship_policy",identifier,"create" if current is None else "update",actor,current,
                        {"policy":record,"reviewed_plan":plan})
            return record

    def resolve_relationship_policy(self, model_id, upstream_layer, relationship_id,
                                    owner_namespace_id, left_object_id, right_object_id):
        """Current metadata decision only: never fall back to unselected or stale joins."""
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            candidate = self._inherited_relationship_candidate(conn,model_id,upstream_layer,relationship_id,
                owner_namespace_id,left_object_id,right_object_id)
            policy = self._relationship_policy_row(conn,candidate)
            competing = self._competing_relationship_policies(conn,candidate,policy)
            result = {"candidate":candidate,"policy":policy,"competing_policies":competing,
                      "status":"no_policy","effective":False,"effective_join":None,"issues":[]}
            if policy is None:
                return result
            basis = self._relationship_policy_basis(conn,candidate,policy["decision"],policy["replacement_relationship_id"])
            if (policy["candidate_digest"]!=candidate["candidate_digest"] or policy["basis_digest"]!=basis["basis_digest"]):
                result["issues"].append("reviewed_basis_changed")
            result["issues"].extend(basis["issues"])
            if policy["decision"]!="exclude" and competing:
                result["issues"].append("competing_selected_policy")
            if result["issues"]:
                result["status"]="review_required"
            elif policy["decision"]=="exclude":
                result["status"]="excluded"
            elif basis["effective_join"] is not None:
                result.update(status="effective",effective=True,effective_join=basis["effective_join"])
            else:
                raise StoreError("Incomplete effective relationship decision")
            return result

    def list_relationship_policies(self, model_id, owner_namespace_id, *, after_id=None, limit=50):
        """Page stored decisions; use resolve for current effectiveness."""
        cursor = directory_page(limit,after_id)
        with self._connection(read_only=True) as conn:
            conn.execute("BEGIN")
            self._relationship_scope(conn,model_id,"warehouse",owner_namespace_id)
            return [dict(row) for row in conn.execute(
                "SELECT * FROM v3_relationship_policy WHERE model_id=? AND owner_namespace_id=? AND id>? ORDER BY id LIMIT ?",
                (model_id,owner_namespace_id,cursor,limit))]
