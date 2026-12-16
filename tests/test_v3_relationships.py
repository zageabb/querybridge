"""V3 relationship foundation: synthetic metadata, no data queries."""
import copy
import sqlite3
from uuid import uuid4
from unittest.mock import patch

import pytest

from v3_authoring import AuthoringDenied, RelationshipAuthoring
from v3_metadata import APPLICATION_ID, MIGRATIONS, SCHEMA_VERSION, SQLiteMetadataRepository, StoreError, StaleRevision


@pytest.fixture
def ctx(tmp_path):
    repo = SQLiteMetadataRepository.create(tmp_path/"relations.sqlite")
    model = repo.create_model("Demo",actor="setup")
    system = repo.create_system(model,"ERP",actor="setup")
    instance = repo.create_instance(model,system,"Dev",actor="setup")
    ns = repo.create_namespace(model,instance,"source",schema_name="orders",actor="setup")
    other = repo.create_namespace(model,instance,"source",schema_name="vendors",actor="setup")
    wh = repo.create_namespace(model,instance,"warehouse",catalog="raw",actor="setup")
    left, lf = repo.create_dictionary_object(model,ns,"source","ORDERS","table",
        [{"technical_key":"TENANT"},{"technical_key":"VENDOR"},{"technical_key":"ALT_VENDOR"}],actor="setup")
    right, rf = repo.create_dictionary_object(model,other,"source","VENDORS","table",
        [{"technical_key":"TENANT"},{"technical_key":"ID"}],actor="setup")
    def pred(a,b,op="="):
        return dict(left_field_id=a.id,right_field_id=b.id,left_field_revision=0,right_field_revision=0,operator=op)
    definition = dict(technical_key="ORDER_VENDOR",left_object_id=left.id,right_object_id=right.id,
        left_object_revision=0,right_object_revision=0,cardinality="many_to_one",
        review_state="reviewed",evidence="Synthetic dictionary specification",
        groups=[[pred(lf[0],rf[0]),pred(lf[1],rf[1])],[pred(lf[0],rf[0]),pred(lf[2],rf[1])]])
    grants = {("source","read"),("source","write"),("warehouse","read"),("warehouse","write")}
    svc = RelationshipAuthoring(repo,authorize=lambda a,m,l,o:a=="editor" and m==model and (l,o) in grants)
    args = dict(actor="editor",model_id=model,layer="source",owner_namespace_id=ns,definition=definition)
    return repo,model,ns,other,wh,left,lf,right,rf,grants,svc,args


def test_composite_grouped_relationship_roundtrip(ctx):
    repo,model,ns,_,_,left,lf,right,rf,_,svc,args=ctx
    plan=svc.preview(**args)
    assert plan["plan"]["group_semantics"]=="OR_of_AND"
    assert repo.list_relationships(model,"source",ns)==[]
    saved=svc.commit(**args,preview_digest=plan["preview_digest"])
    reopened=SQLiteMetadataRepository(repo.path)
    result=reopened.get_relationship(model,"source",saved["id"])
    assert result["review_state"]=="reviewed" and not result["review_required"]
    assert [[p["left_field_id"] for p in group] for group in result["groups"]]==[
        [lf[0].id,lf[1].id],[lf[0].id,lf[2].id]]
    assert [p["predicate_position"] for p in result["groups"][0]]==[1,2]
    assert repo.get_relationship(model,"warehouse",saved["id"]) is None
    with repo._connection(read_only=True) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall()==[]
        assert conn.execute("SELECT count(*) FROM v3_lineage").fetchone()[0]==0
        assert conn.execute("SELECT count(*) FROM v3_audit WHERE entity_type='relationship'").fetchone()[0]==1


def test_duplicate_and_reversed_definition(ctx):
    repo,model,ns,_,_,_,_,_,_,_,svc,args=ctx
    svc.commit(**args,preview_digest=svc.preview(**args)["preview_digest"])
    definition=copy.deepcopy(args["definition"])
    definition["technical_key"]="OTHER_NAME"
    definition["groups"].reverse()
    for group in definition["groups"]:
        group.reverse()
    with pytest.raises(StoreError,match="equivalent"):
        svc.preview(**{**args,"definition":definition})
    definition["left_object_id"],definition["right_object_id"]=definition["right_object_id"],definition["left_object_id"]
    for group in definition["groups"]:
        for pred in group:
            pred["left_field_id"],pred["right_field_id"]=pred["right_field_id"],pred["left_field_id"]
    with pytest.raises(StoreError,match="equivalent"):
        svc.preview(**{**args,"definition":definition})


def test_scope_and_invalid_predicates(ctx):
    repo,model,ns,other,wh,left,lf,right,rf,_,svc,args=ctx
    with pytest.raises(StoreError):
        svc.preview(**{**args,"owner_namespace_id":wh})
    for change in ("wrong_field","duplicate","empty","operator","review"):
        d=copy.deepcopy(args["definition"])
        if change=="wrong_field":
            d["groups"][0][0]["left_field_id"]=rf[0].id
        elif change=="duplicate":
            d["groups"][0].append(d["groups"][0][0])
        elif change=="empty":
            d["groups"]=[[]]
        elif change=="operator":
            d["groups"][0][0]["operator"]="SQL"
        else:
            d["evidence"]=""
        with pytest.raises((StoreError,ValueError)):
            svc.preview(**{**args,"definition":d})
    obj,_=repo.create_dictionary_object(model,wh,"warehouse","OTHER","table",[],actor="setup")
    d={**args["definition"],"right_object_id":obj.id}
    with pytest.raises(StoreError):
        svc.preview(**{**args,"definition":d})
    assert repo.list_relationships(model,"source",ns)==[]


def test_stale_preview_and_grants(ctx):
    repo,model,ns,_,_,_,lf,_,_,grants,svc,args=ctx
    preview=svc.preview(**args)
    grants.remove(("source","write"))
    with pytest.raises(AuthoringDenied):
        svc.commit(**args,preview_digest=preview["preview_digest"])
    grants.add(("source","write"))
    repo.update_field(model,lf[1].id,expected_revision=0,changes={"description":"Changed"},actor="setup")
    with pytest.raises(StaleRevision):
        svc.commit(**args,preview_digest=preview["preview_digest"])
    assert repo.list_relationships(model,"source",ns)==[]


def test_scope_isolation_current_names_and_rollback(ctx):
    repo,model,ns,other,_,left,lf,_,_,_,svc,args=ctx
    preview=svc.preview(**args)
    with patch.object(repo,"_audit",side_effect=RuntimeError("Synthetic failure")):
        with pytest.raises(RuntimeError,match="Synthetic"):
            svc.commit(**args,preview_digest=preview["preview_digest"])
    assert repo.list_relationships(model,"source",ns)==[]
    saved=svc.commit(**args,preview_digest=preview["preview_digest"])
    assert repo.list_relationships(model,"source",other)==[]
    repo.update_field(model,lf[1].id,expected_revision=0,changes={"technical_key":"VENDOR_KEY"},actor="setup")
    result=repo.get_relationship(model,"source",saved["id"])
    assert result["review_required"]
    assert result["groups"][0][1]["left_field_name"]=="VENDOR_KEY"
    assert result["groups"][0][1]["left_field_revision"]==0
    assert result["groups"][0][1]["current_left_field_revision"]==1


def test_v6_upgrade_preserves_lineage_and_ledger(tmp_path):
    path=tmp_path/"v6.sqlite"
    model,system,instance,ns,wh,src,target,sf,tf,link=[str(uuid4()) for _ in range(10)]
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        for version,statements,checksum in MIGRATIONS:
            if version<=6:
                for statement in statements:
                    conn.execute(statement)
                conn.execute("INSERT INTO v3_schema_migration VALUES (?,?,?)",(version,checksum,"fixture"))
        conn.execute("INSERT INTO v3_model VALUES (?,'Demo',0)",(model,))
        conn.execute("INSERT INTO v3_system VALUES (?,?,'ERP',0)",(system,model))
        conn.execute("INSERT INTO v3_instance VALUES (?,?,?,'Dev',0)",(instance,model,system))
        for nid,layer in ((ns,"source"),(wh,"warehouse")):
            conn.execute("INSERT INTO v3_namespace VALUES (?,?,?,?,?,?,?,?)",(nid,model,instance,layer,"demo","","","assigned"))
        for oid,nid,name in ((src,ns,"SOURCE"),(target,wh,"TARGET")):
            conn.execute("INSERT INTO v3_object VALUES (?,?,?,?,?,0)",(oid,model,nid,name,"table"))
        for fid,oid in ((sf,src),(tf,target)):
            conn.execute("INSERT INTO v3_field VALUES (?,?,?,?,?,?,?,?,?,?,?)",(fid,model,oid,"ID",None,"INT",0,1,None,None,0))
        conn.execute("INSERT INTO v3_lineage VALUES (?,?,?,?,?,?)",(link,model,tf,"direct",0,"fixture"))
        conn.execute("INSERT INTO v3_lineage_input VALUES (?,?,?,?,?)",(model,link,1,sf,0))
        conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
        conn.execute("PRAGMA user_version=6")
        before={t:conn.execute("SELECT * FROM "+t).fetchall() for t in
                ("v3_lineage","v3_lineage_input","v3_field","v3_schema_migration")}
    with pytest.raises(StoreError):
        SQLiteMetadataRepository.upgrade_from_v6(path)
    repo=SQLiteMetadataRepository.upgrade_from_v6(path,confirm_disposable_copy=True)
    with repo._connection(read_only=True) as conn:
        for table,rows in before.items():
            sql="SELECT * FROM "+table+(" WHERE version<=6 ORDER BY version" if table=="v3_schema_migration" else "")
            assert [tuple(row) for row in conn.execute(sql)]==rows
        assert conn.execute("PRAGMA user_version").fetchone()[0]==SCHEMA_VERSION
        assert conn.execute("PRAGMA foreign_key_check").fetchall()==[]
        assert conn.execute("SELECT count(*) FROM v3_relationship").fetchone()[0]==0
    assert repo.list_projection_lineage(model,target)[0]["id"]==link
