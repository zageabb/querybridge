import json
import os

import pytest

from scripts.v3_storage_benchmark import (
    BROWSE, BROWSE_BOUNDS, benchmark, disposable_store, edges, expected_trace, fixture, latency, main,
)


def test_fixture_edges_and_trace():
    pairs=edges(100)
    assert len(pairs)==len(set(pairs))==100
    assert all(1<=left<right<=100 for left,right in pairs)
    adj={}
    for l,r in pairs:
        adj.setdefault(l,[]).append(r)
    result=expected_trace(adj,1)
    assert 1 in result and 2 in result and 21 not in result
    assert latency([.001,.002,.003])=={"count":3,"p50_ms":2.0,"p95_ms":3.0}


def test_sqlite_disposable_reconciliation():
    with disposable_store("sqlite") as store:
        path=store.path
        result=benchmark(store,objects=8,fields_per_object=6,predicates=30,
                         operations=2,repeats=1)
        assert result["counts"]["qb_b_field"]==48
        assert result["counts"]["qb_b_lineage"]==48
        assert result["counts"]["qb_b_input"]==16
        assert result["fixture_preserved"] and result["integrity_ok"]
        assert all(s["reconciled"] and s["stale_revision_rejected"] for s in result["scenarios"])
        assert all(not any(s["failures"].values()) for s in result["scenarios"])
        assert all(s["latency"]["browse"]["count"]==8 for s in result["scenarios"])
    assert not os.path.exists(path)


def test_postgresql_requires_explicit_opt_in(monkeypatch,capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--engine","postgresql"])
    assert exc.value.code==2
    monkeypatch.setenv("PGDATABASE","production")
    assert main(["--engine","postgresql","--confirm-disposable-postgresql"])==2
    data=json.loads(capsys.readouterr().out)
    assert data["error"]=="ValueError"
    assert not data["workload_passed"]


def test_cli_small_sqlite(capsys):
    rc=main(["--objects","4","--fields-per-object","4","--predicates","8",
             "--operations","1","--repeats","1"])
    result=json.loads(capsys.readouterr().out)
    # Do not turn wall-clock performance targets into flaky CI assertions.
    assert rc in (0,1)
    assert result["counts"]["qb_b_field"]==16
    assert result["fixture_preserved"]
    assert all(s["reconciled"] for s in result["scenarios"])


def test_browse_literal_prefix_boundaries():
    with disposable_store("sqlite") as store:
        fixture(store, 2, 2, 1)
        with store.connection() as conn:
            names = ["field_", "field_zz", "field`", "fieldX", "Field_0", "field0"]
            store.many(conn, "INSERT INTO qb_b_field(id,object_id,name) VALUES (?,?,?)",
                       ((i+5,1,name) for i,name in enumerate(names)))
            rows = store.execute(conn, BROWSE, (1,*BROWSE_BOUNDS)).fetchall()
            assert [name for _,name in rows] == [
                "field_", "field_00000001", "field_00000002", "field_zz"
            ]


def test_optional_postgresql_disposable_benchmark():
    if os.environ.get("QB_BENCH_TEST_POSTGRESQL") != "1":
        pytest.skip("Requires explicit disposable PostgreSQL environment")
    with disposable_store("postgresql") as store:
        result = benchmark(store, objects=8, fields_per_object=6, predicates=30,
                           operations=2, repeats=1)
        assert result["fixture_preserved"] and result["integrity_ok"]
        assert result["browse_collation"] == "C"
        assert all(s["reconciled"] and s["stale_revision_rejected"] for s in result["scenarios"])
        assert all(not any(s["failures"].values()) for s in result["scenarios"])
        assert all(s["latency"]["browse"]["count"] == 8 for s in result["scenarios"])
