"""Verify recovery of a protected legacy SQLite copy without opening the live app."""
from __future__ import annotations

import argparse
import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from scripts.v3_baseline_inventory import TABLES, inventory


def canonical(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def cell(value):
    # Type tags distinguish SQLite storage classes and preserve BLOBs/floats.
    if value is None:
        return ["null", None]
    if type(value) is int:
        return ["integer", value]
    if type(value) is float:
        return ["real", value.hex()]
    if isinstance(value, bytes):
        return ["blob", base64.b64encode(value).decode("ascii")]
    if isinstance(value, str):
        return ["text", value]
    raise ValueError("Unsupported SQLite storage class")


def quote_identifier(name):
    return '"' + name.replace('"', '""') + '"'


def open_readonly(path):
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN")
        # Establish the read snapshot before copying or hashing.
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return conn
    except BaseException:
        conn.close()
        raise


def fingerprint(conn):
    """Content comparison for ordinary SQLite tables, including unknown tables.

    Schema definitions and explicit column values are compared, not physical
    file bytes, implicit rowids, page layouts or runtime application behavior.
    """
    schema = conn.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name"
    ).fetchall()
    names = [row[1] for row in schema if row[0] == "table"]
    if not {"qb_tables", "qb_columns"} <= set(names):
        raise ValueError("Not a recognized legacy QueryBridge database")
    if conn.execute("PRAGMA application_id").fetchone()[0] != 0:
        raise ValueError("Unexpected application identifier")
    # Virtual/shadow tables require extension-specific validation; never load
    # arbitrary extensions or silently claim full coverage for them.
    if sqlite3.sqlite_version_info < (3, 37, 0):
        raise ValueError("SQLite 3.37 or later required")
    if any(row[2] in ("virtual", "shadow")
           for row in conn.execute("PRAGMA main.table_list")):
        raise ValueError("Unsupported virtual or shadow table")
    content = hashlib.sha256()
    content.update(canonical([
        conn.execute("PRAGMA application_id").fetchone()[0],
        conn.execute("PRAGMA user_version").fetchone()[0],
        schema,
    ]).encode())
    counts = {}
    for name in names:
        hashes = []
        for row in conn.execute("SELECT * FROM main." + quote_identifier(name)):
            hashes.append(hashlib.sha256(canonical([cell(v) for v in row]).encode()).digest())
        # Sort fixed-size row hashes; duplicate rows retain multiplicity.
        counts[name] = len(hashes)
        content.update(canonical([name, len(hashes)]).encode())
        for row_hash in sorted(hashes):
            content.update(row_hash)
    return counts, content.hexdigest()


def integrity(conn):
    return (conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            and conn.execute("PRAGMA foreign_key_check").fetchone() is None)


def copy_database(source, target):
    if target.exists() or target.is_symlink():
        raise FileExistsError("Disposable target must be new")
    with closing(sqlite3.connect(target)) as dest:
        source.backup(dest, pages=128, sleep=0.01)


def rehearsal(path, *, confirm_protected_copy=False):
    if confirm_protected_copy is not True:
        raise ValueError("Explicit protected-copy confirmation required")
    path = Path(path).absolute()
    if path.is_symlink() or not path.is_file():
        raise ValueError("Existing regular legacy database copy required")
    with tempfile.TemporaryDirectory(prefix="qb-legacy-recovery-") as directory:
        root = Path(directory)
        backup, restored = root / "backup.sqlite", root / "restored.sqlite"
        with closing(open_readonly(path)) as source:
            expected = fingerprint(source)
            source_ok = integrity(source)
            if not source_ok:
                return {"format": "querybridge-v3-legacy-recovery",
                        "version": 1, "passed": False,
                        "checks": {"source_integrity": False},
                        "old_app_smoke_performed": False}
            copy_database(source, backup)
        with closing(open_readonly(backup)) as reader:
            backup_result = fingerprint(reader)
            backup_ok = integrity(reader)
            copy_database(reader, restored)
        with closing(open_readonly(restored)) as reader:
            restored_result = fingerprint(reader)
            restored_ok = integrity(reader)
        # Reopen the original independently; detect changes since the read
        # snapshot, without modifying it or pretending to prove quiescence.
        with closing(open_readonly(path)) as reader:
            unchanged = fingerprint(reader) == expected
        baseline = inventory(restored)
        counts = expected[0]
        checks = {
            "source_integrity": source_ok,
            "backup_integrity": backup_ok,
            "restored_integrity": restored_ok,
            "backup_matches_source": backup_result == expected,
            "restore_matches_source": restored_result == expected,
            "source_logical_content_unchanged": unchanged,
            "all_known_legacy_tables_present": all(name in counts for name in TABLES),
            "baseline_integrity": baseline["quick_check_ok"]
                and baseline["foreign_key_violation_count"] == 0,
        }
        return {
            "format": "querybridge-v3-legacy-recovery", "version": 1,
            "sqlite_version": sqlite3.sqlite_version,
            "counts": baseline["known_table_counts"],
            "unknown_table_count": len(set(counts) - set(TABLES)),
            "total_rows": sum(counts.values()),
            "checks": checks, "passed": all(checks.values()),
            "baseline_risks": baseline["risks"],
            "old_app_smoke_performed": False,
            "temporary_copies_removed_on_exit": True,
            "migration_authorized": False,
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="Protected, consistent legacy SQLite copy")
    parser.add_argument("--confirm-protected-copy", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = rehearsal(args.database, confirm_protected_copy=args.confirm_protected_copy)
    except (OSError, ValueError, sqlite3.Error, OverflowError) as exc:
        # Never publish paths, schema names, row values or exception details.
        print(json.dumps({"passed": False, "error": type(exc).__name__}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
