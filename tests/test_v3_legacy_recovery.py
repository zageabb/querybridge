import json
import sqlite3
from contextlib import closing

import pytest

from scripts.v3_baseline_inventory import TABLES
from scripts.v3_legacy_recovery import rehearsal, fingerprint, main, open_readonly


def fixture(path, *, omit=None):
    with closing(sqlite3.connect(path)) as conn:
        for table in TABLES:
            if table != omit:
                conn.execute(f'CREATE TABLE "{table}" (id INTEGER PRIMARY KEY, value)')
                conn.execute(f'INSERT INTO "{table}" VALUES (1,?)', ("fictional",))
        conn.execute('CREATE TABLE "extra""table" (value)')
        conn.executemany('INSERT INTO "extra""table" VALUES (?)',
                         [(b"\x00\xff",), (None,), (1.5,), ("1.5",), (1.5,)])
        conn.execute("PRAGMA user_version=7")
        conn.commit()


def test_protected_copy_recovery_all_tables_and_types(tmp_path):
    path = tmp_path / "legacy.sqlite"
    fixture(path)
    before = path.read_bytes()
    result = rehearsal(path, confirm_protected_copy=True)
    assert result["passed"]
    assert all(result["checks"].values())
    assert result["unknown_table_count"] == 1
    assert result["total_rows"] == len(TABLES) + 5
    assert not result["old_app_smoke_performed"]
    assert not result["migration_authorized"]
    assert before == path.read_bytes()
    assert list(tmp_path.iterdir()) == [path]


def test_missing_known_table_is_not_full_acceptance(tmp_path):
    path = tmp_path / "legacy.sqlite"
    fixture(path, omit="qb_layer_lineage")
    result = rehearsal(path, confirm_protected_copy=True)
    assert not result["passed"]
    assert not result["checks"]["all_known_legacy_tables_present"]
    assert result["checks"]["restore_matches_source"]
    assert result["counts"]["qb_layer_lineage"] is None


def test_requires_explicit_copy_confirmation_and_existing_db(tmp_path):
    path = tmp_path / "legacy.sqlite"
    fixture(path)
    with pytest.raises(ValueError):
        rehearsal(path)
    with pytest.raises(ValueError):
        rehearsal(tmp_path / "absent.sqlite", confirm_protected_copy=True)
    with pytest.raises(ValueError):
        rehearsal(tmp_path, confirm_protected_copy=True)


def test_refuse_unrelated_database_and_json(tmp_path):
    other = tmp_path / "other.sqlite"
    with closing(sqlite3.connect(other)) as conn:
        conn.execute("CREATE TABLE something (id INTEGER)")
    with pytest.raises(ValueError):
        rehearsal(other, confirm_protected_copy=True)
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text('{"format":"querybridge-schema"}')
    with pytest.raises(sqlite3.Error):
        rehearsal(snapshot, confirm_protected_copy=True)


def test_fingerprint_detects_changed_type_and_duplicate_multiplicity(tmp_path):
    path = tmp_path / "legacy.sqlite"
    fixture(path)
    with closing(open_readonly(path)) as conn:
        first = fingerprint(conn)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute('UPDATE "extra""table" SET value=? WHERE typeof(value)=?', ("1.5", "real"))
        conn.commit()
    with closing(open_readonly(path)) as conn:
        second = fingerprint(conn)
    assert first[0] == second[0] and first[1] != second[1]
    with closing(sqlite3.connect(path)) as conn:
        conn.execute('DELETE FROM "extra""table" WHERE rowid=5')
        conn.commit()
    with closing(open_readonly(path)) as conn:
        assert fingerprint(conn) != second


def test_cli_count_only(tmp_path, capsys):
    path = tmp_path / "legacy.sqlite"
    fixture(path)
    assert main([str(path), "--confirm-protected-copy"]) == 0
    output = capsys.readouterr().out
    assert json.loads(output)["passed"]
    assert "fictional" not in output and str(path) not in output
    assert main([str(path)]) == 2
