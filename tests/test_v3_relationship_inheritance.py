"""Read-only inherited-candidate checks; isolated synthetic V3 stores."""
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from v3_authoring import AuthoringDenied, RelationshipAuthoring
from v3_metadata import SQLiteMetadataRepository, StoreError


class RelationshipInheritanceFixture(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = SQLiteMetadataRepository.create(Path(self.temp.name)/"inheritance.sqlite")
        r = self.repo
        self.model = r.create_model("Demo",actor="setup")
        system = r.create_system(self.model,"System",actor="setup")
        instance = r.create_instance(self.model,system,"Demo",actor="setup")
        self.source = r.create_namespace(self.model,instance,"source",schema_name="demo",actor="setup")
        self.warehouse = r.create_namespace(self.model,instance,"warehouse",catalog="demo",schema_name="raw",actor="setup")
        self.curated = r.create_namespace(self.model,instance,"warehouse",catalog="demo",schema_name="curated",actor="setup")
        self.left,self.lfields = self.create_source("LEFT",["TENANT","KEY","ALT"])
        self.right,self.rfields = self.create_source("RIGHT",["TENANT","ID"])
        self.grants = {("source","read"),("warehouse","read"),("source","write"),("warehouse","write")}
        self.svc = RelationshipAuthoring(r,authorize=lambda a,m,l,o:
                                         a=="editor" and m==self.model and (l,o) in self.grants)
        self.definition = self.make_definition(self.left,self.right,self.lfields,self.rfields)
        self.relation = self.save_relationship("source",self.source,self.definition)

    def create_source(self,name,fields):
        return self.repo.create_dictionary_object(self.model,self.source,"source",name,"table",
            [{"technical_key":name,"data_type":"INT","nullable":False} for name in fields],actor="setup")

    @staticmethod
    def make_definition(left,right,lf,rf):
        def pred(a,b,op="="):
            return dict(left_field_id=a.id,right_field_id=b.id,left_field_revision=a.revision,
                        right_field_revision=b.revision,operator=op)
        return dict(technical_key="LINK",left_object_id=left.id,right_object_id=right.id,
                    left_object_revision=left.revision,right_object_revision=right.revision,
                    cardinality="many_to_one",review_state="reviewed",evidence="Synthetic document",
                    groups=[[pred(lf[0],rf[0]),pred(lf[1],rf[1],"<=")],
                            [pred(lf[0],rf[0]),pred(lf[2],rf[1])]])

    def save_relationship(self,layer,ns,definition):
        args=dict(actor="editor",model_id=self.model,layer=layer,owner_namespace_id=ns,definition=definition)
        return self.svc.commit(**args,preview_digest=self.svc.preview(**args)["preview_digest"])

    def project(self,obj,fields,name,*,namespace=None,chain=False,mappings=None):
        ns=namespace or self.warehouse
        args=(self.model,ns,name,"view",obj.id,obj.revision)
        if chain or mappings is not None:
            mappings=mappings if mappings is not None else [
                {"kind":"direct","technical_key":"P_"+f.technical_key,
                 "inputs":[{"source_field_id":f.id,"expected_revision":f.revision}]} for f in fields]
            preview,commit=(self.repo.preview_warehouse_chain,self.repo.commit_warehouse_chain) if chain else (
                self.repo.preview_derived_projection,self.repo.commit_derived_projection)
            plan=preview(*args,mappings)
            saved=commit(*args,mappings,preview_digest=plan["preview_digest"],actor="setup")
        else:
            choices=[{"source_field_id":f.id,"expected_revision":f.revision,"technical_key":"P_"+f.technical_key} for f in fields]
            plan=self.repo.preview_warehouse_projection(*args,choices)
            saved=self.repo.commit_warehouse_projection(*args,choices,preview_digest=plan["preview_digest"],actor="setup")
        return self.repo.get_object(self.model,saved["object"]["id"]),[
            self.repo.get_field(self.model,f["id"]) for f in saved["fields"]]

    def pair(self):
        return (self.project(self.left,self.lfields,"L"),
                self.project(self.right,self.rfields,"R",namespace=self.curated))

    def candidate(self,left,right,*,relation=None,upstream_layer="source",owner=None):
        return self.svc.inherited_candidate(actor="editor",model_id=self.model,upstream_layer=upstream_layer,
            relationship_id=(relation or self.relation)["id"],owner_namespace_id=owner or self.warehouse,
            left_object_id=left.id,right_object_id=right.id)

    def counts(self):
        with self.repo._connection(read_only=True) as conn:
            return {t:conn.execute("SELECT count(*) FROM "+t).fetchone()[0]
                    for t in ("v3_relationship","v3_predicate","v3_lineage","v3_audit")}


class RelationshipInheritanceTests(RelationshipInheritanceFixture):
    def test_complete_grouped_candidate_is_read_only_and_renamed_fields_are_mapped(self):
        (left,lf),(right,rf)=self.pair()
        before=self.counts()
        result=self.candidate(left,right)
        self.assertEqual(result["status"],"candidate")
        self.assertEqual(result["group_semantics"],"OR_of_AND")
        self.assertEqual(result["review_state"],"candidate")
        self.assertFalse(result["effective"])
        self.assertEqual(result["cardinality"],"unknown")
        self.assertEqual(result["upstream_cardinality"],"many_to_one")
        self.assertEqual([[p["left_field_id"] for p in g] for g in result["groups"]],
                         [[lf[0].id,lf[1].id],[lf[0].id,lf[2].id]])
        self.assertEqual(result["groups"][0][1]["operator"],"<=")
        self.assertEqual(result["groups"][0][1]["right_field_id"],rf[1].id)
        self.assertEqual(result["groups"][0][1]["left_lineage"]["path"][0]["source_field_id"],self.lfields[1].id)
        self.assertEqual(result["candidate_digest"],self.candidate(left,right)["candidate_digest"])
        self.assertEqual(self.counts(),before)

    def test_missing_or_calculated_alternate_blocks_entire_composite(self):
        left,_=self.project(self.left,self.lfields[:2],"L")
        right,_=self.project(self.right,self.rfields,"R")
        result=self.candidate(left,right)
        self.assertEqual(result["status"],"blocked")
        self.assertEqual(result["groups"],[])
        self.assertIn(self.lfields[2].id,[p["upstream_field_id"] for p in result["issues"]])
        mappings=[{"kind":"direct","technical_key":f.technical_key,
                   "inputs":[{"source_field_id":f.id,"expected_revision":0}]} for f in self.lfields[:2]]
        mappings.append({"kind":"derived","technical_key":"ALT","expression":"ALT + 1","data_type":"INT",
                         "nullable":False,"inputs":[{"source_field_id":self.lfields[2].id,"expected_revision":0}]})
        derived,_=self.project(self.left,self.lfields,"DERIVED",mappings=mappings)
        self.assertEqual(self.candidate(derived,right)["groups"],[])

    def test_multiple_direct_aliases_are_ambiguous(self):
        mappings=[{"kind":"direct","technical_key":f.technical_key,
                   "inputs":[{"source_field_id":f.id,"expected_revision":0}]} for f in self.lfields]
        mappings.append({**mappings[1],"technical_key":"ANOTHER_KEY"})
        left,lf=self.project(self.left,self.lfields,"L",mappings=mappings)
        right,_=self.project(self.right,self.rfields,"R")
        result=self.candidate(left,right)
        self.assertEqual(result["groups"],[])
        issue=next(i for i in result["issues"] if i["reason"]=="ambiguous_mapping")
        self.assertEqual(set(issue["candidate_target_field_ids"]),{lf[1].id,lf[3].id})

    def test_transitive_direct_chain_and_stale_intermediate(self):
        (raw,raw_fields),(right,_)=self.pair()
        left,lf=self.project(raw,raw_fields,"CHAIN",chain=True)
        result=self.candidate(left,right)
        self.assertEqual(result["status"],"candidate")
        path=result["groups"][0][1]["left_lineage"]["path"]
        self.assertEqual([p["source_field_id"] for p in path],[raw_fields[1].id,self.lfields[1].id])
        self.repo.update_field(self.model,raw_fields[1].id,expected_revision=0,changes={"description":"Changed"},actor="setup")
        self.assertEqual(self.candidate(left,right)["groups"],[])

    def test_changed_target_type_and_stale_upstream_block(self):
        (left,lf),(right,_)=self.pair()
        self.repo.update_field(self.model,lf[1].id,expected_revision=0,changes={"data_type":"TEXT"},actor="setup")
        self.assertEqual(self.candidate(left,right)["status"],"blocked")
        self.repo.update_field(self.model,self.rfields[1].id,expected_revision=0,changes={"description":"Changed"},actor="setup")
        result=self.candidate(left,right)
        self.assertEqual(result["issues"],[{"reason":"upstream_review_required"}])
        self.assertEqual(result["groups"],[])

    def test_unreviewed_upstream_and_local_relationship_never_auto_activate(self):
        (left,lf),(right,rf)=self.pair()
        local=self.save_relationship("warehouse",self.curated,self.make_definition(left,right,lf,rf))
        result=self.candidate(left,right)
        self.assertIn(local["id"],result["local_relationship_ids"])
        self.assertFalse(result["effective"])
        definition=copy.deepcopy(self.definition)
        definition.update(technical_key="UNREVIEWED",review_state="candidate",evidence="")
        definition["groups"]=definition["groups"][:1]
        pending=self.save_relationship("source",self.source,definition)
        self.assertEqual(self.candidate(left,right,relation=pending)["issues"],[{"reason":"upstream_review_required"}])

    def test_warehouse_relationship_can_be_inherited_without_rewriting_upstream(self):
        (raw_left,lf),(raw_right,rf)=self.pair()
        original=self.save_relationship("warehouse",self.warehouse,self.make_definition(raw_left,raw_right,lf,rf))
        left,_=self.project(raw_left,lf,"CHAIN_L",namespace=self.curated,chain=True)
        right,_=self.project(raw_right,rf,"CHAIN_R",namespace=self.curated,chain=True)
        result=self.candidate(left,right,relation=original,upstream_layer="warehouse",owner=self.curated)
        self.assertEqual(result["status"],"candidate")
        self.assertEqual(result["groups"][0][0]["left_lineage"]["path"][0]["source_field_id"],lf[0].id)
        self.assertFalse(result["effective"])

    def test_scope_direction_and_permissions(self):
        (left,_),(right,_)=self.pair()
        self.grants.remove(("source","read"))
        with self.assertRaises(AuthoringDenied):
            self.candidate(left,right)
        self.grants.add(("source","read"))
        self.grants.discard(("warehouse","write"))
        self.assertEqual(self.candidate(left,right)["status"],"candidate")
        self.assertEqual(self.candidate(right,left)["status"],"blocked")
        with self.assertRaises(StoreError):
            self.candidate(left,right,owner=self.source)
        with self.assertRaises(StoreError):
            self.repo.inherited_relationship_candidate(self.model,"source",str(uuid4()),self.warehouse,left.id,right.id)
        with self.assertRaises(StoreError):
            self.repo.inherited_relationship_candidate(self.model,"source",self.relation["id"],self.warehouse,left.id,self.right.id)
        other=self.repo.create_model("Other",actor="setup")
        with self.assertRaises(StoreError):
            self.repo.inherited_relationship_candidate(other,"source",self.relation["id"],self.warehouse,left.id,right.id)

    def test_malformed_historical_cycle_fails_closed(self):
        (left,lf),(right,_)=self.pair()
        with self.repo._connection(read_only=False) as conn:
            mapping=conn.execute("SELECT id FROM v3_lineage WHERE model_id=? AND target_field_id=?",
                                 (self.model,lf[0].id)).fetchone()[0]
            conn.execute("UPDATE v3_lineage_input SET source_field_id=? WHERE model_id=? AND lineage_id=?",
                         (lf[0].id,self.model,mapping))
        with self.assertRaisesRegex(StoreError,"Circular"):
            self.candidate(left,right)


if __name__=="__main__":
    unittest.main()
