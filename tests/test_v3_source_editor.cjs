const assert = require("node:assert/strict");
const {buildDraft, diffRows, convert, display} = require("../static/v3-source-editor.js");
const original = {object:{technical_key:"T",revision:2},
 fields:[{id:"f",revision:3,technical_key:"ID",display_name:null,data_type:"",nullable:null,
          ordinal_position:0,description:"line\r\none",expression:null}]};
const baseline = {name:"T",fields:{f:{technical_key:"ID",display_name:"",data_type:"",
 nullable:"",ordinal_position:"0",description:"line\none",expression:""}}};
const current = structuredClone(baseline);
assert.deepEqual(buildDraft(original,baseline,current),{expected_revision:2,field_edits:[]});
current.fields.f.display_name="Order ID"; current.fields.f.nullable="false"; current.name="T2";
assert.deepEqual(buildDraft(original,baseline,current),{expected_revision:2,technical_key:"T2",
 field_edits:[{field_id:"f",expected_revision:3,changes:{display_name:"Order ID",nullable:false}}]});
assert.equal(convert("description",""),null);
assert.equal(convert("ordinal_position","0"),0);
assert.throws(()=>convert("ordinal_position","-1"));
assert.throws(()=>convert("technical_key"," "));
assert.throws(()=>convert("nullable","maybe"));
assert.equal(display(null),"(unknown / null)");
assert.equal(display(""),"(empty string)");
const after={...original.fields[0],display_name:"<script>",nullable:false,revision:4};
assert.deepEqual(diffRows({object:{before:original.object,after:original.object},
 fields:[{before:original.fields[0],after}]}),[
 ["Field ID / display_name",null,"<script>"],["Field ID / nullable",null,false]]);
console.log("QB-13 draft and diff tests passed");
