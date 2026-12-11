"""Count-only, read-only V3 migration preflight for an existing SQLite database."""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

TABLES = (
    "qb_tables", "qb_columns", "qb_imports", "qb_relationships",
    "qb_saved_queries", "qb_schema_snapshots", "qb_llm_settings",
    "qb_knowledge", "qb_chat_messages", "qb_ai_skills", "qb_schema_proposals",
    "qb_admin_audit", "qb_relationship_settings", "qb_layer_objects",
    "qb_layer_fields", "qb_layer_lineage",
)


def inventory(path: Path) -> dict:
    # Never import app or initialize a schema. mode=ro refuses nonexistent files.
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Expected an existing SQLite file")
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN")
        present = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        counts = {
            table: conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            if table in present else None
            for table in TABLES
        }
        def has(table, *columns):
            if table not in present:
                return False
            # Only fixed, code-owned table names are passed to this helper.
            actual = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
            return set(columns) <= actual

        def scalar(sql):
            return conn.execute(sql).fetchone()[0]

        risks = {
            "unassigned_source_tables": None,
            "legacy_snapshot_identity_collision_groups": None,
            "legacy_snapshot_identity_collision_rows": None,
            "source_relationships_marked_auto": None,
            "relationship_column_owner_mismatches": None,
            "databricks_objects": None,
            "application_objects": None,
            "lineage_from_source": None,
            "lineage_from_upstream": None,
        }
        if has("qb_tables", "application_name"):
            risks["unassigned_source_tables"] = scalar(
                "SELECT COUNT(*) FROM qb_tables WHERE trim(coalesce(application_name,''))=''"
            )
        if has("qb_tables", "catalog", "schema_name", "table_name"):
            # snapshot_key() normalizes NULL to empty; app identity is omitted.
            collisions = """SELECT count(*) AS n FROM qb_tables
                GROUP BY coalesce(catalog,''), coalesce(schema_name,''),
                         coalesce(table_name,'') HAVING count(*)>1"""
            risks["legacy_snapshot_identity_collision_groups"] = scalar(
                "SELECT count(*) FROM (" + collisions + ")"
            )
            risks["legacy_snapshot_identity_collision_rows"] = scalar(
                "SELECT coalesce(sum(n),0) FROM (" + collisions + ")"
            )
        if has("qb_relationships", "source"):
            risks["source_relationships_marked_auto"] = scalar(
                "SELECT count(*) FROM qb_relationships WHERE source='auto'"
            )
        if has("qb_relationships", "left_column_id", "right_column_id",
               "left_table_id", "right_table_id") and has("qb_columns", "id", "table_id"):
            risks["relationship_column_owner_mismatches"] = scalar("""
                SELECT count(*) FROM qb_relationships r
                LEFT JOIN qb_columns l ON l.id=r.left_column_id
                LEFT JOIN qb_columns q ON q.id=r.right_column_id
                WHERE l.id IS NULL OR q.id IS NULL
                   OR l.table_id IS NOT r.left_table_id
                   OR q.table_id IS NOT r.right_table_id
            """)
        if has("qb_layer_objects", "kind"):
            for kind in ("databricks", "application"):
                risks[kind + "_objects"] = conn.execute(
                    "SELECT count(*) FROM qb_layer_objects WHERE kind=?", (kind,)
                ).fetchone()[0]
        if has("qb_layer_lineage", "source_column_id", "upstream_field_id"):
            risks["lineage_from_source"] = scalar(
                "SELECT count(*) FROM qb_layer_lineage WHERE source_column_id IS NOT NULL"
            )
            risks["lineage_from_upstream"] = scalar(
                "SELECT count(*) FROM qb_layer_lineage WHERE upstream_field_id IS NOT NULL"
            )
        integrity = all(row[0] == "ok" for row in conn.execute("PRAGMA quick_check"))
        fk_violations = sum(1 for _ in conn.execute("PRAGMA foreign_key_check"))
        return {
            "format": "querybridge-v3-baseline",
            "version": 1,
            "sqlite_version": sqlite3.sqlite_version,
            "quick_check_ok": integrity,
            "foreign_key_violation_count": fk_violations,
            "known_table_counts": counts,
            "unknown_qb_table_count": sum(
                name.startswith("qb_") and name not in TABLES for name in present
            ),
            "risks": risks,
            "legacy_snapshot_includes_layer_metadata": False,
        }
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="Existing SQLite database or consistent copy")
    args = parser.parse_args(argv)
    try:
        result = inventory(args.database)
    except (OSError, ValueError, sqlite3.Error) as exc:
        # Exception messages can contain local paths or metadata names.
        parser.exit(2, "Inventory refused: " + type(exc).__name__ + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["quick_check_ok"] and not result["foreign_key_violation_count"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
