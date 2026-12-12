import json
import sqlite3

import pytest

from scripts.v3_backup_rehearsal import copy_database, main, rehearsal


def test_online_backup_and_independent_restore():
    result = rehearsal(objects=8, fields_per_object=6, predicates=30)
    assert result["passed"]
    assert all(result["checks"].values())
    assert result["counts"]["qb_b_field"] == 48
    assert result["snapshot_sha256"] == result["backup_sha256"]
    assert result["snapshot_sha256"] == result["restored_sha256_before_edit"]


def test_backup_refuses_existing_destination(tmp_path):
    target = tmp_path / "existing.sqlite"
    target.write_bytes(b"preserve")
    with sqlite3.connect(":memory:") as source:
        with pytest.raises(FileExistsError):
            copy_database(source, target)
    assert target.read_bytes() == b"preserve"


def test_cli_rejects_invalid_fixture(capsys):
    assert main(["--objects", "0"]) == 2
    assert json.loads(capsys.readouterr().out) == {
        "passed": False, "error": "ValueError"
    }


def test_copy_database_closes_destination_after_backup(tmp_path):
    target = tmp_path / "backup.sqlite"
    source = sqlite3.connect(":memory:")
    try:
        source.execute("CREATE TABLE example (value INTEGER)")
        source.execute("INSERT INTO example VALUES (42)")
        source.commit()
        copy_database(source, target)
        assert source.execute("SELECT value FROM example").fetchone() == (42,)
    finally:
        source.close()
    restored = sqlite3.connect(target)
    try:
        assert restored.execute("SELECT value FROM example").fetchone() == (42,)
    finally:
        restored.close()
