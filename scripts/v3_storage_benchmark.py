"""Synthetic SQLite/PostgreSQL comparison; never opens an existing application DB.

PostgreSQL is optional and must be an explicitly selected disposable qb_bench_*
database, with a non-superuser role. No connection credentials are printed.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import sqlite3
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager

DDL = (
    "CREATE TABLE qb_b_object (id INTEGER PRIMARY KEY, namespace TEXT NOT NULL, name TEXT NOT NULL, UNIQUE(namespace,name))",
    "CREATE TABLE qb_b_field (id INTEGER PRIMARY KEY, object_id INTEGER NOT NULL REFERENCES qb_b_object(id), name TEXT COLLATE {field_collation} NOT NULL, revision INTEGER NOT NULL DEFAULT 0, UNIQUE(object_id,name))",
    "CREATE TABLE qb_b_predicate (id INTEGER PRIMARY KEY, left_id INTEGER NOT NULL REFERENCES qb_b_field(id), right_id INTEGER NOT NULL REFERENCES qb_b_field(id))",
    "CREATE INDEX qb_b_pred_left ON qb_b_predicate(left_id)",
    "CREATE INDEX qb_b_pred_right ON qb_b_predicate(right_id)",
    "CREATE TABLE qb_b_lineage (source_id INTEGER NOT NULL REFERENCES qb_b_field(id), target_id INTEGER NOT NULL REFERENCES qb_b_field(id), PRIMARY KEY(source_id,target_id))",
    "CREATE INDEX qb_b_lineage_target ON qb_b_lineage(target_id)",
    "CREATE TABLE qb_b_consumer (id INTEGER PRIMARY KEY)",
    "CREATE TABLE qb_b_input (consumer_id INTEGER NOT NULL REFERENCES qb_b_consumer(id), object_id INTEGER NOT NULL REFERENCES qb_b_object(id), PRIMARY KEY(consumer_id,object_id))",
)
TABLES = ("qb_b_object", "qb_b_field", "qb_b_predicate", "qb_b_lineage", "qb_b_consumer", "qb_b_input")
BROWSE = "SELECT id,name FROM qb_b_field WHERE object_id=? AND name>=? AND name<? ORDER BY name,id LIMIT 50"
# Fixed ASCII prefix with an exclusive bytewise successor, not a Unicode sentinel.
BROWSE_BOUNDS = ("field_", "field`")
TRACE = """WITH RECURSIVE walk(id,depth) AS (
    SELECT id,0 FROM qb_b_field WHERE id=?
    UNION
    SELECT l.target_id,w.depth+1 FROM walk w JOIN qb_b_lineage l
      ON l.source_id=w.id WHERE w.depth<10
) SELECT DISTINCT id FROM walk ORDER BY id"""
RELATIONS = "SELECT id,left_id,right_id FROM qb_b_predicate WHERE left_id=? ORDER BY id"


class Store:
    def __init__(self, engine, path=None, schema=None):
        self.engine = engine
        self.path = path
        self.schema = schema

    def connect(self):
        if self.engine == "sqlite":
            conn = sqlite3.connect(self.path, isolation_level=None, timeout=1)
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=1000")
            return conn
        import psycopg
        conn = psycopg.connect(dbname=os.environ["PGDATABASE"], autocommit=True, connect_timeout=5)
        try:
            conn.execute("SET statement_timeout='15s'")
            conn.execute("SET lock_timeout='1s'")
            if self.schema:
                conn.execute('SET search_path TO "' + self.schema + '", pg_catalog')
            return conn
        except BaseException:
            conn.close()
            raise

    def sql(self, query):
        # All SQL templates are constant, with ? used only for placeholders.
        return query if self.engine == "sqlite" else query.replace("?", "%s")

    def execute(self, conn, sql, args=()):
        return conn.execute(self.sql(sql), args)

    def many(self, conn, sql, rows):
        cursor = conn.cursor()
        try:
            # Bounded chunks also avoid materializing all rows in the driver.
            batch = []
            for row in rows:
                batch.append(row)
                if len(batch) >= 1000:
                    cursor.executemany(self.sql(sql), batch)
                    batch.clear()
            if batch:
                cursor.executemany(self.sql(sql), batch)
        finally:
            cursor.close()

    @contextmanager
    def connection(self):
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self, conn, write=False):
        conn.execute("BEGIN IMMEDIATE" if write and self.engine == "sqlite" else "BEGIN")
        try:
            yield
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


@contextmanager
def disposable_store(engine):
    if engine == "sqlite":
        with tempfile.TemporaryDirectory(prefix="qb-v3-benchmark-") as directory:
            yield Store(engine, path=str(Path(directory) / "metadata.sqlite"))
        return
    if engine != "postgresql":
        raise ValueError("Unsupported engine")
    # Database name is mandatory, explicit and restricted. No arbitrary DSN,
    # no existing DB path, no database creation, no elevated role required.
    if not re.fullmatch(r"qb_bench_[a-z0-9_]{1,40}", os.environ.get("PGDATABASE", "")):
        raise ValueError("Set PGDATABASE to a dedicated qb_bench_* database")
    root = Store(engine)
    schema = "qb_run_" + uuid.uuid4().hex
    with root.connection() as conn:
        database, elevated = conn.execute("""
            SELECT current_database(), rolsuper OR rolcreaterole OR rolcreatedb
            FROM pg_roles WHERE rolname=current_user
        """).fetchone()
        if database != os.environ["PGDATABASE"] or elevated:
            raise ValueError("Disposable database and restricted role required")
        # Refuse a database containing application/user tables or views.
        if conn.execute("""
            SELECT EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
              WHERE c.relkind IN ('r','p','v','m','f')
                AND n.nspname NOT IN ('pg_catalog','information_schema')
                AND n.nspname NOT LIKE 'pg_toast%'
                AND n.nspname NOT LIKE 'pg_temp%')
        """).fetchone()[0]:
            raise ValueError("Benchmark database is not empty")
        conn.execute('CREATE SCHEMA "' + schema + '"')
        try:
            yield Store(engine, schema=schema)
        finally:
            # No CASCADE: refuse unexpected dependencies instead of deleting them.
            for table in reversed(TABLES):
                conn.execute('DROP TABLE IF EXISTS "' + schema + '"."' + table + '"')
            conn.execute('DROP SCHEMA "' + schema + '"')


def edges(n):
    # Independent groups with a chain and deterministic skip edges. All edges
    # point forward, so the fixture is acyclic; exactly n edges for n>=4.
    primary = [(i, i+1) for i in range(1,n) if i % 20 != 0]
    extra = n - len(primary)
    secondary = [(i,i+2) for i in range(1,n-1) if i % 20 not in (0,19)]
    if len(secondary) < extra:
        raise ValueError("Fixture too small")
    return primary + secondary[:extra]


def fixture(store, objects, fields_per_object, predicates):
    n = objects * fields_per_object
    pairs = edges(n)
    with store.connection() as conn:
        if store.engine == "sqlite":
            assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        with store.transaction(conn, write=True):
            for stmt in DDL:
                conn.execute(stmt.format(field_collation="BINARY" if store.engine=="sqlite" else '"C"'))
            store.many(conn,"INSERT INTO qb_b_object VALUES (?,?,?)",
                       ((i,"schema_%02d" % (i % 10),"object_%06d" % i) for i in range(1,objects+1)))
            store.many(conn,"INSERT INTO qb_b_field(id,object_id,name) VALUES (?,?,?)",
                       ((i,(i-1)//fields_per_object+1,"field_%08d" % i) for i in range(1,n+1)))
            store.many(conn,"INSERT INTO qb_b_predicate VALUES (?,?,?)",
                       ((i,(i-1)%n+1,(i-1+fields_per_object)%n+1) for i in range(1,predicates+1)))
            store.many(conn,"INSERT INTO qb_b_lineage VALUES (?,?)",pairs)
            store.many(conn,"INSERT INTO qb_b_consumer VALUES (?)",((i,) for i in range(1,11)))
            store.many(conn,"INSERT INTO qb_b_input VALUES (?,?)",
                       ((c,i) for i in range(1,objects+1) for c in ((i%10)+1,((i+1)%10)+1)))
        conn.execute("ANALYZE")
    adjacency = {}
    for left,right in pairs:
        adjacency.setdefault(left,[]).append(right)
    return adjacency


def expected_trace(adjacency, start):
    visited = {start}
    frontier = {start}
    for _ in range(10):
        frontier = {target for field in frontier for target in adjacency.get(field,())} - visited
        visited.update(frontier)
    return sorted(visited)


def content_digest(store, *, include_revisions):
    orders = ("id","id","id","source_id,target_id","id","consumer_id,object_id")
    h = hashlib.sha256()
    counts = {}
    with store.connection() as conn:
        for table,order in zip(TABLES,orders):
            h.update((table+"\n").encode())
            columns = "id,object_id,name" if table=="qb_b_field" and not include_revisions else "*"
            count = 0
            for row in conn.execute(f"SELECT {columns} FROM {table} ORDER BY {order}"):
                h.update((json.dumps(list(row),separators=(",",":"))+"\n").encode())
                count += 1
            counts[table] = count
    return counts,h.hexdigest()


def latency(samples):
    if not samples:
        return {"count":0,"p50_ms":None,"p95_ms":None}
    ordered = sorted(samples)
    def percentile(p):
        return round(ordered[max(0,math.ceil(len(ordered)*p)-1)]*1000,3)
    return {"count":len(ordered),"p50_ms":percentile(.5),"p95_ms":percentile(.95)}


def error_kind(exc):
    if isinstance(exc, sqlite3.OperationalError) and getattr(exc,"sqlite_errorcode",0) & 255 in (5,6):
        return "busy"
    if getattr(exc,"sqlstate",None) in ("55P03","40001","40P01"):
        return "busy"
    return "other"


def one_round(store, *, objects, fields_per_object, predicates, adjacency,
              editors, operations, seed):
    n = objects * fields_per_object
    start = threading.Event()

    def reader(index):
        rng = random.Random(seed+100+index)
        measurements = {"browse":[],"lineage":[],"relationships":[]}
        failures = {"busy":0,"conflict":0,"other":0,"incorrect":0}
        with store.connection() as conn:
            start.wait()
            for _ in range(operations):
                oid = rng.randrange(1,objects+1)
                fid = rng.randrange(1,n+1)
                first = (oid-1)*fields_per_object+1
                expected_fields = [(i,"field_%08d" % i)
                                   for i in range(first,first+min(fields_per_object,50))]
                expected_predicates = [(i,fid,(i-1+fields_per_object)%n+1)
                                       for i in range(fid,predicates+1,n)]
                for name,query,args,expected in (
                    ("browse",BROWSE,(oid,*BROWSE_BOUNDS),expected_fields),
                    ("lineage",TRACE,(fid,),[(i,) for i in expected_trace(adjacency,fid)]),
                    ("relationships",RELATIONS,(fid,),expected_predicates),
                ):
                    t = time.perf_counter()
                    try:
                        actual = store.execute(conn,query,args).fetchall()
                        elapsed = time.perf_counter()-t
                        if actual != expected:
                            failures["incorrect"] += 1
                        else:
                            measurements[name].append(elapsed)
                    except Exception as exc:
                        failures[error_kind(exc)] += 1
        return measurements,failures

    def writer(index):
        fid = index+1
        measurements = {"write":[]}
        failures = {"busy":0,"conflict":0,"other":0,"incorrect":0}
        with store.connection() as conn:
            start.wait()
            for _ in range(operations):
                t = time.perf_counter()
                try:
                    with store.transaction(conn,write=True):
                        revision = store.execute(conn,"SELECT revision FROM qb_b_field WHERE id=?",(fid,)).fetchone()[0]
                        count = store.execute(conn,"UPDATE qb_b_field SET revision=revision+1 WHERE id=? AND revision=?",(fid,revision)).rowcount
                        if count != 1:
                            failures["conflict"] += 1
                    if count == 1:
                        measurements["write"].append(time.perf_counter()-t)
                except Exception as exc:
                    failures[error_kind(exc)] += 1
        return measurements,failures

    measurements = {name:[] for name in ("browse","lineage","relationships","write")}
    failures = {"busy":0,"conflict":0,"other":0,"incorrect":0}
    with ThreadPoolExecutor(max_workers=editors+4) as pool:
        tasks = [pool.submit(reader,i) for i in range(4)] + [pool.submit(writer,i) for i in range(editors)]
        start.set()
        for task in tasks:
            values,errors = task.result()
            for k,v in values.items():
                measurements[k].extend(v)
            for k,v in errors.items():
                failures[k] += v
    return measurements,failures


def benchmark(store, *, objects=2000, fields_per_object=50, predicates=20000,
              operations=20, seed=42, repeats=3):
    if not (2<=objects<=10000 and 2<=fields_per_object<=100 and
            1<=predicates<=200000 and 1<=operations<=200 and 1<=repeats<=5):
        raise ValueError("Fixture/operation limits exceeded")
    t = time.perf_counter()
    adjacency = fixture(store,objects,fields_per_object,predicates)
    load_seconds = round(time.perf_counter()-t,3)
    counts, static_hash = content_digest(store,include_revisions=False)
    scenarios = []
    for editors in (1,4):
        samples = {name:[] for name in ("browse","lineage","relationships","write")}
        failures = {"busy":0,"conflict":0,"other":0,"incorrect":0}
        with store.connection() as conn:
            conn.execute("UPDATE qb_b_field SET revision=0")
        # One warmup plus measured rounds. Warmup errors and successful writes
        # are separately recorded and included in reconciliation.
        warm,warm_errors = one_round(store,objects=objects,fields_per_object=fields_per_object,
            predicates=predicates,adjacency=adjacency,editors=editors,operations=operations,seed=seed)
        for i in range(repeats):
            measured,errors = one_round(store,objects=objects,fields_per_object=fields_per_object,
                predicates=predicates,adjacency=adjacency,editors=editors,operations=operations,seed=seed+i+1)
            for k,v in measured.items():
                samples[k].extend(v)
            for k,v in errors.items():
                failures[k]+=v
        with store.connection() as conn:
            actual = conn.execute("SELECT sum(revision) FROM qb_b_field").fetchone()[0]
            # Deterministic stale revision test; actual application must reject
            # stale edits without silently overwriting the accepted revision.
            with store.transaction(conn,write=True):
                old = conn.execute("SELECT revision FROM qb_b_field WHERE id=1").fetchone()[0]
                first = store.execute(conn,"UPDATE qb_b_field SET revision=revision+1 WHERE id=1 AND revision=?",(old,)).rowcount
                stale = store.execute(conn,"UPDATE qb_b_field SET revision=revision+1 WHERE id=1 AND revision=?",(old,)).rowcount
        expected = len(warm["write"])+len(samples["write"])
        stats = {k:latency(v) for k,v in samples.items()}
        targets = {"browse":300,"lineage":1000,"relationships":1000,"write":1000}
        scenarios.append({
            "editors":editors,"readers":4,"warmup_failures":warm_errors,
            "failures":failures,"latency":stats,"successful_writes":expected,
            "observed_revision_sum":actual,"reconciled":actual==expected,
            "stale_revision_rejected":first==1 and stale==0,
            "latency_targets_met":all(stats[k]["p95_ms"] is not None and stats[k]["p95_ms"]<=v
                                      for k,v in targets.items()),
        })
    after_counts,after_hash = content_digest(store,include_revisions=False)
    with store.connection() as conn:
        if store.engine=="sqlite":
            integrity=conn.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not conn.execute("PRAGMA foreign_key_check").fetchone()
            engine_version=sqlite3.sqlite_version
        else:
            # Constraints enforced by the server; explicit orphan checks cover
            # every fixture FK independently of declared constraint state.
            checks = (
                "SELECT count(*) FROM qb_b_field f LEFT JOIN qb_b_object o ON o.id=f.object_id WHERE o.id IS NULL",
                "SELECT count(*) FROM qb_b_predicate p LEFT JOIN qb_b_field l ON l.id=p.left_id LEFT JOIN qb_b_field r ON r.id=p.right_id WHERE l.id IS NULL OR r.id IS NULL",
                "SELECT count(*) FROM qb_b_lineage p LEFT JOIN qb_b_field l ON l.id=p.source_id LEFT JOIN qb_b_field r ON r.id=p.target_id WHERE l.id IS NULL OR r.id IS NULL",
                "SELECT count(*) FROM qb_b_input i LEFT JOIN qb_b_object o ON o.id=i.object_id LEFT JOIN qb_b_consumer c ON c.id=i.consumer_id WHERE o.id IS NULL OR c.id IS NULL",
            )
            integrity=all(conn.execute(q).fetchone()[0]==0 for q in checks)
            engine_version=conn.execute("SHOW server_version").fetchone()[0]
    passed = integrity and counts==after_counts and static_hash==after_hash and all(
        s["reconciled"] and s["stale_revision_rejected"] and s["latency_targets_met"]
        and not any(s["failures"].values()) and not any(s["warmup_failures"].values())
        for s in scenarios)
    return {
        "format":"querybridge-v3-storage-benchmark","version":2,
        "browse_collation":"BINARY" if store.engine=="sqlite" else "C",
        "engine":store.engine,"engine_version":engine_version,
        "fixture":{"objects":objects,"fields_per_object":fields_per_object,"predicates":predicates,
                   "seed":seed,"operations_per_client":operations,"repeats":repeats},
        "counts":counts,"fixture_sha256":static_hash,"fixture_preserved":counts==after_counts and static_hash==after_hash,
        "load_seconds":load_seconds,"integrity_ok":integrity,"scenarios":scenarios,
        "workload_passed":passed,
        "limitations":["Synthetic simplified schema, not V3 production DDL",
                       "No backup/restore, real migration, authorization or application UI tested",
                       "No automatic database engine selection"],
    }


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("sqlite","postgresql"),default="sqlite")
    p.add_argument("--confirm-disposable-postgresql",action="store_true")
    p.add_argument("--objects",type=int,default=2000)
    p.add_argument("--fields-per-object",type=int,default=50)
    p.add_argument("--predicates",type=int,default=20000)
    p.add_argument("--operations",type=int,default=20)
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--repeats",type=int,default=3)
    args=p.parse_args(argv)
    if args.engine=="postgresql" and not args.confirm_disposable_postgresql:
        p.error("Explicit disposable PostgreSQL confirmation required")
    try:
        with disposable_store(args.engine) as store:
            result=benchmark(store,objects=args.objects,fields_per_object=args.fields_per_object,
                             predicates=args.predicates,operations=args.operations,seed=args.seed,repeats=args.repeats)
    except Exception as exc:
        # Avoid leaking server/role/path/credential information in error output.
        print(json.dumps({"error":type(exc).__name__,"engine":args.engine,
                          "workload_passed":False}))
        return 2
    print(json.dumps(result,indent=2,sort_keys=True))
    return 0 if result["workload_passed"] else 1


if __name__=="__main__":
    raise SystemExit(main())
