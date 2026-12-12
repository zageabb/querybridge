"""Rehearse an online SQLite backup and independent restore on synthetic data.

No existing database path is accepted. All three database files are created
inside a private temporary directory and removed at exit.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import tempfile
import time

from scripts.v3_storage_benchmark import Store, content_digest, fixture


def integrity(store):
    with store.connection() as conn:
        return (
            conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            and not conn.execute("PRAGMA foreign_key_check").fetchone()
        )


def copy_database(source, target):
    # The caller owns the disposable directory; never overwrite a file.
    if target.exists() or target.is_symlink():
        raise FileExistsError("Backup destination must be new")
    with sqlite3.connect(target) as dest:
        try:
            source.backup(dest, pages=128, sleep=0.01)
        finally:
            dest.close()


def rehearsal(*, objects=2000, fields_per_object=50, predicates=20000):
    if not (2 <= objects <= 10000 and 2 <= fields_per_object <= 100
            and 1 <= predicates <= 200000):
        raise ValueError("Fixture limits exceeded")
    with tempfile.TemporaryDirectory(prefix="qb-v3-restore-") as directory:
        root = Path(directory)
        source = Store("sqlite", path=str(root / "source.sqlite"))
        backup = Store("sqlite", path=str(root / "backup.sqlite"))
        restored = Store("sqlite", path=str(root / "restored.sqlite"))
        fixture(source, objects, fields_per_object, predicates)
        with source.connection() as writer:
            writer.execute("PRAGMA wal_autocheckpoint=0")
            with source.transaction(writer, write=True):
                writer.execute("UPDATE qb_b_field SET revision=7 WHERE id=1")
            wal = Path(source.path + "-wal")
            wal_present = wal.is_file() and wal.stat().st_size > 32
            expected_counts, expected_hash = content_digest(
                source, include_revisions=True
            )
            started = time.perf_counter()
            with source.connection() as reader:
                copy_database(reader, Path(backup.path))
            backup_seconds = round(time.perf_counter() - started, 3)
            # The original keeps advancing after the backup. The recovered
            # copy must reflect the earlier committed revision, not this one.
            with source.transaction(writer, write=True):
                writer.execute("UPDATE qb_b_field SET revision=8 WHERE id=1")
            source_counts, source_hash = content_digest(
                source, include_revisions=True
            )
        backup_counts, backup_hash = content_digest(backup, include_revisions=True)
        started = time.perf_counter()
        with backup.connection() as reader:
            copy_database(reader, Path(restored.path))
        restore_seconds = round(time.perf_counter() - started, 3)
        restored_counts, restored_hash = content_digest(
            restored, include_revisions=True
        )
        with restored.connection() as conn:
            recovered_revision = conn.execute(
                "SELECT revision FROM qb_b_field WHERE id=1"
            ).fetchone()[0]
            with restored.transaction(conn, write=True):
                conn.execute("UPDATE qb_b_field SET revision=9 WHERE id=1")
        _, changed_restore_hash = content_digest(restored, include_revisions=True)
        final_backup_counts, final_backup_hash = content_digest(
            backup, include_revisions=True
        )
        final_source_counts, final_source_hash = content_digest(
            source, include_revisions=True
        )
        checks = {
            "committed_wal_present_at_backup": wal_present,
            "backup_matches_snapshot": (backup_counts, backup_hash)
                == (expected_counts, expected_hash),
            "restore_matches_snapshot": (restored_counts, restored_hash)
                == (expected_counts, expected_hash),
            "committed_revision_recovered": recovered_revision == 7,
            "source_advanced_after_backup": source_counts == expected_counts
                and source_hash != expected_hash,
            "restored_copy_independently_writable": changed_restore_hash
                != restored_hash,
            "backup_unchanged_by_restore_edit": (final_backup_counts, final_backup_hash)
                == (backup_counts, backup_hash),
            "source_unchanged_by_restore_edit": (final_source_counts, final_source_hash)
                == (source_counts, source_hash),
            "source_integrity": integrity(source),
            "backup_integrity": integrity(backup),
            "restore_integrity": integrity(restored),
        }
        return {
            "format": "querybridge-v3-synthetic-backup-rehearsal",
            "version": 1,
            "sqlite_version": sqlite3.sqlite_version,
            "counts": expected_counts,
            "snapshot_sha256": expected_hash,
            "backup_sha256": backup_hash,
            "restored_sha256_before_edit": restored_hash,
            "backup_seconds": backup_seconds,
            "restore_seconds": restore_seconds,
            "checks": checks,
            "passed": all(checks.values()),
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--objects", type=int, default=2000)
    parser.add_argument("--fields-per-object", type=int, default=50)
    parser.add_argument("--predicates", type=int, default=20000)
    args = parser.parse_args(argv)
    try:
        result = rehearsal(objects=args.objects,
                           fields_per_object=args.fields_per_object,
                           predicates=args.predicates)
    except Exception as exc:
        print(json.dumps({"passed": False, "error": type(exc).__name__}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
