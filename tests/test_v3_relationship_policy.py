"""Scoped relationship decisions, synthetic metadata and protected migration only."""
import copy
from pathlib import Path
import sqlite3
from unittest.mock import patch

from test_v3_relationship_inheritance import RelationshipInheritanceFixture
from v3_authoring import AuthoringDenied
from v3_metadata import APPLICATION_ID, MIGRATIONS, SCHEMA_VERSION, SQLiteMetadataRepository, StaleRevision, StoreError


class RelationshipPolicyTests(RelationshipInheritanceFixture):
    def setUp(self):
        super().setUp()
        (self.target_l,self.target_lf),(self.target_r,self.target_rf)=self.pair()

    def scope(self, *, left=None, right=None, owner=None, relation=None, upstream_layer="source"):
        return dict(actor="editor",model_id=self.model,upstream_layer=upstream_layer,
                    relationship_id=(relation or self.relation)["id"],owner_namespace_id=owner or self.warehouse,
                    left_object_id=(left or self.target_l).id,right_object_id=(right or self.target_r).id)

    def policy(self, decision="inherit", *, scope=None, replacement=None, revision=None, evidence="Reviewed synthetic join"):
        args={**(scope or self.scope()),"decision":decision,"replacement_relationship_id":replacement,
              "expected_revision":revision,"evidence":evidence}
        return self.svc.commit_policy(**args,preview_digest=self.svc.preview_policy(**args)["preview_digest"])

    def reviewed_local(self, *, reverse=False, reviewed=True, name="LOCAL"):
        d=self.make_definition(self.target_l,self.target_r,self.target_lf,self.target_rf)
        d["technical_key"]=name
        if reverse:
            d=self.reverse(d)
        if not reviewed:
            d.update(review_state="candidate",evidence="")
        return self.save_relationship("warehouse",self.curated,d)

    @staticmethod
    def reverse(definition):
        d=copy.deepcopy(definition)
        for key in ("object_id","object_revision"):
            d["left_"+key],d["right_"+key]=d["right_"+key],d["left_"+key]
        for group in d["groups"]:
            for p in group:
                for key in ("field_id","field_revision"):
                    p["left_"+key],p["right_"+key]=p["right_"+key],p["left_"+key]
        return d

    def decisions(self, owner=None):
        return self.svc.list_policies(actor="editor",model_id=self.model,owner_namespace_id=owner or self.warehouse)

    def resolve(self, scope=None):
        return self.svc.resolve_policy(**(scope or self.scope()))

    def test_explicit_inherit_and_exclude_do_not_modify_originals(self):
        before=self.counts()
        self.assertEqual(self.resolve()["status"],"no_policy")
        self.assertFalse(self.resolve()["effective"])
        first=self.policy()
        result=self.resolve()
        self.assertTrue(result["effective"])
        self.assertEqual(result["effective_join"]["kind"],"inherited")
        self.assertEqual(result["effective_join"]["cardinality"],"unknown")
        self.assertEqual(result["effective_join"]["groups"][0][1]["operator"],"<=")
        self.assertEqual(result["effective_join"]["groups"][0][1]["left_field_id"],self.target_lf[1].id)
        excluded=self.policy("exclude",revision=first["revision"])
        self.assertEqual(excluded["id"],first["id"])
        self.assertEqual(excluded["revision"],1)
        self.assertEqual(self.resolve()["status"],"excluded")
        self.assertIsNone(self.resolve()["effective_join"])
        self.assertEqual(self.policy("inherit",revision=1)["revision"],2)
        after=self.counts()
        self.assertEqual({k:v for k,v in after.items() if k!="v3_audit"},
                         {k:v for k,v in before.items() if k!="v3_audit"})
        self.assertEqual(after["v3_audit"]-before["v3_audit"],3)
        self.assertEqual(self.decisions()[0]["revision"],2)
        self.assertEqual(self.svc.list_policies(actor="editor",model_id=self.model,owner_namespace_id=self.warehouse,
                                               after_id=first["id"],limit=1),[])

    def test_local_override_normalizes_reverse_comparison_and_cardinality(self):
        local=self.reviewed_local(reverse=True)
        with self.assertRaisesRegex(StoreError,"local_relationship_conflict"):
            self.policy()
        with self.assertRaisesRegex(StoreError,"outside_local_pair"):
            self.policy("override",replacement=self.relation["id"])
        self.policy("override",replacement=local["id"])
        result=self.resolve()
        join=result["effective_join"]
        self.assertEqual(join["relationship_id"],local["id"])
        self.assertEqual(join["cardinality"],"one_to_many")
        self.assertEqual(join["groups"][0][1]["operator"],">=")
        self.assertEqual(join["groups"][0][1]["left_field_id"],self.target_lf[1].id)
        self.assertEqual(join["groups"][0][1]["right_field_id"],self.target_rf[1].id)
        self.assertEqual(self.repo.get_relationship(self.model,"warehouse",local["id"])["groups"][0][1]["operator"],"<=")

    def test_override_requires_review_and_stale_replacement_cannot_fall_back(self):
        unreviewed=self.reviewed_local(reviewed=False)
        with self.assertRaisesRegex(StoreError,"replacement_review_required"):
            self.policy("override",replacement=unreviewed["id"])
        local=self.reviewed_local(reverse=True,name="DIFFERENT")
        self.policy("override",replacement=local["id"])
        self.repo.update_field(self.model,self.target_lf[1].id,expected_revision=0,
                               changes={"description":"Changed"},actor="setup")
        result=self.resolve()
        self.assertEqual(result["status"],"review_required")
        self.assertFalse(result["effective"])
        self.assertIn("replacement_review_required",result["issues"])
        self.assertIsNone(result["effective_join"])

    def test_new_local_join_invalidates_inherit_even_if_reviewed(self):
        p=self.policy()
        local=self.reviewed_local()
        result=self.resolve()
        self.assertFalse(result["effective"])
        self.assertIn("local_relationship_conflict",result["issues"])
        self.assertEqual(self.policy("override",replacement=local["id"],revision=p["revision"])["revision"],1)
        self.assertEqual(self.resolve()["effective_join"]["relationship_id"],local["id"])

    def test_exclusion_is_safe_when_inheritance_is_blocked(self):
        incomplete,_=self.project(self.left,self.lfields[:1],"INCOMPLETE")
        scope=self.scope(left=incomplete)
        with self.assertRaisesRegex(StoreError,"incomplete_inherited_candidate"):
            self.policy(scope=scope)
        self.policy("exclude",scope=scope)
        self.assertEqual(self.resolve(scope)["status"],"excluded")
        self.assertFalse(self.resolve(scope)["effective"])
        self.assertEqual(self.resolve()["status"],"no_policy")

    def test_incomplete_mapping_can_use_explicit_reviewed_local_join(self):
        incomplete,fields=self.project(self.left,self.lfields[:1],"INCOMPLETE")
        scope=self.scope(left=incomplete)
        d=copy.deepcopy(self.definition)
        d.update(technical_key="INDEPENDENT",left_object_id=incomplete.id,right_object_id=self.target_r.id,
                 groups=[[dict(left_field_id=fields[0].id,right_field_id=self.target_rf[0].id,
                               left_field_revision=0,right_field_revision=0,operator="=")]])
        local=self.save_relationship("warehouse",self.warehouse,d)
        p=self.policy("override",scope=scope,replacement=local["id"])
        result=self.resolve(scope)
        self.assertEqual(result["candidate"]["status"],"blocked")
        self.assertTrue(result["effective"])
        self.assertEqual(result["effective_join"]["groups"][0][0]["left_field_id"],fields[0].id)
        self.policy("exclude",scope=scope,revision=p["revision"])
        self.repo.update_field(self.model,self.rfields[0].id,expected_revision=0,
                               changes={"description":"Upstream changed"},actor="setup")
        result=self.resolve(scope)
        self.assertEqual(result["status"],"review_required")
        self.assertFalse(result["effective"])
        self.assertIsNone(result["effective_join"])

    def test_pair_conflict_reverse_direction_and_namespace_isolation(self):
        p=self.policy()
        reversed_definition=self.reverse(self.definition)
        reversed_definition.update(technical_key="ALT_DIRECTION")
        alternate=self.save_relationship("source",self.source,reversed_definition)
        scope=self.scope(left=self.target_r,right=self.target_l,relation=alternate)
        self.assertEqual(self.resolve(scope)["candidate"]["status"],"candidate")
        self.assertEqual(self.resolve(scope)["competing_policies"][0]["id"],p["id"])
        with self.assertRaisesRegex(StoreError,"Conflicting selected policy"):
            self.policy(scope=scope)
        excluded=self.policy("exclude",scope=scope)
        other=self.scope(owner=self.curated)
        self.assertTrue(self.policy(scope=other)["id"]!=p["id"])
        self.assertEqual(len(self.decisions(self.curated)),1)
        self.policy("exclude",revision=p["revision"])
        self.policy(scope=scope,revision=excluded["revision"])
        self.assertTrue(self.resolve(scope)["effective"])
        self.assertTrue(self.resolve(other)["effective"])
        self.assertFalse(self.resolve()["effective"])

    def test_stale_preview_and_revision_and_permission_denial_are_atomic(self):
        args={**self.scope(),"decision":"inherit","replacement_relationship_id":None,
              "evidence":"Reviewed synthetic join","expected_revision":None}
        preview=self.svc.preview_policy(**args)
        self.assertFalse(preview["plan"]["effective"])
        self.assertIsNotNone(preview["plan"]["proposed_join"])
        self.assertIsNone(self.resolve()["effective_join"])
        self.grants.discard(("warehouse","write"))
        with self.assertRaises(AuthoringDenied):
            self.svc.commit_policy(**args,preview_digest=preview["preview_digest"])
        self.grants.add(("warehouse","write"))
        self.assertEqual(self.decisions(),[])
        with self.assertRaises(StaleRevision):
            self.svc.commit_policy(**{**args,"evidence":"Different review"},preview_digest=preview["preview_digest"])
        self.repo.update_field(self.model,self.target_lf[0].id,expected_revision=0,
                               changes={"description":"Changed"},actor="setup")
        with self.assertRaises(StaleRevision):
            self.svc.commit_policy(**args,preview_digest=preview["preview_digest"])
        self.assertEqual(self.decisions(),[])
        p=self.policy()
        with self.assertRaises(StaleRevision):
            self.policy()
        self.assertEqual(self.decisions()[0]["id"],p["id"])
        self.grants.discard(("warehouse","write"))
        self.assertTrue(self.resolve()["effective"])
        self.grants.discard(("source","read"))
        with self.assertRaises(AuthoringDenied):
            self.resolve()
        with self.assertRaises(AuthoringDenied):
            self.decisions()

    def test_database_conflict_constraint_and_audit_rollback(self):
        with patch.object(self.repo,"_audit",side_effect=RuntimeError("Synthetic audit failure")):
            with self.assertRaisesRegex(RuntimeError,"Synthetic audit failure"):
                self.policy()
        self.assertEqual(self.decisions(),[])
        p=self.policy()
        reversed_definition=self.reverse(self.definition)
        reversed_definition["technical_key"]="ALTERNATE"
        alt=self.save_relationship("source",self.source,reversed_definition)
        scope=self.scope(left=self.target_r,right=self.target_l,relation=alt)
        q=self.policy("exclude",scope=scope)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.repo._connection(read_only=False) as conn:
                conn.execute("UPDATE v3_relationship_policy SET decision='inherit' WHERE id=?",(q["id"],))
        self.assertEqual(self.resolve()["policy"]["id"],p["id"])
        self.assertEqual(self.resolve(scope)["status"],"excluded")

    def test_explicit_revision_seven_copy_upgrade_preserves_prior_tables(self):
        path=Path(self.temp.name)/"v7.sqlite"
        # Build actual revision-seven DDL/ledger, then copy only synthetic rows.
        tables=("v3_model","v3_system","v3_instance","v3_namespace","v3_object","v3_field",
                "v3_lineage","v3_lineage_input","v3_relationship","v3_predicate_group","v3_predicate","v3_audit")
        conn=sqlite3.connect(path)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            for version,ddl,checksum in MIGRATIONS:
                if version>7:
                    break
                for statement in ddl:
                    conn.execute(statement)
                conn.execute("INSERT INTO v3_schema_migration VALUES (?,?,?)",(version,checksum,"fixture"))
            with self.repo._connection(read_only=True) as source:
                for table in tables:
                    rows=source.execute("SELECT * FROM "+table).fetchall()
                    if rows:
                        conn.executemany("INSERT INTO "+table+" VALUES ("+",".join("?" for _ in rows[0])+")",rows)
            conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
            conn.execute("PRAGMA user_version=7")
            conn.commit()
            before={table:conn.execute("SELECT * FROM "+table+" ORDER BY rowid").fetchall()
                    for table in (*tables,"v3_schema_migration")}
        finally:
            conn.close()
        with self.assertRaises(StoreError):
            SQLiteMetadataRepository(path)
        with self.assertRaisesRegex(StoreError,"confirmation"):
            SQLiteMetadataRepository.upgrade_from_v7(path)
        upgraded=SQLiteMetadataRepository.upgrade_from_v7(path,confirm_disposable_copy=True)
        with upgraded._connection(read_only=True) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0],SCHEMA_VERSION)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(),[])
            for table in tables:
                self.assertEqual([tuple(r) for r in conn.execute("SELECT * FROM "+table+" ORDER BY rowid")],before[table])
            self.assertEqual([tuple(r) for r in conn.execute("SELECT * FROM v3_schema_migration WHERE version<=7 ORDER BY rowid")],
                             before["v3_schema_migration"])
            self.assertEqual(conn.execute("SELECT count(*) FROM v3_relationship_policy").fetchone()[0],0)
        self.assertEqual(upgraded.resolve_relationship_policy(self.model,"source",self.relation["id"],self.warehouse,
                                                               self.target_l.id,self.target_r.id)["status"],"no_policy")
