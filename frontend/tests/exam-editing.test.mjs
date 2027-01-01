import {test} from "node:test";
import assert from "node:assert/strict";
import {examEditMode} from "../lib/examEditing.ts";

test("unused draft can be edited directly",()=>{
  assert.equal(examEditMode({published:false,attempt_count:0}),"edit");
});
test("published unused exam outside a published set can return to draft",()=>{
  assert.equal(examEditMode({published:true,attempt_count:0,sets:[{published:false}]}),"return-to-draft");
  assert.equal(examEditMode({published:true,attempt_count:0,sets:[]}),"return-to-draft");
});
test("exam belonging to a published set must be duplicated",()=>{
  assert.equal(examEditMode({published:true,attempt_count:0,sets:[{published:true}]}),"duplicate");
});
test("student attempt history always requires duplication",()=>{
  assert.equal(examEditMode({published:true,attempt_count:1}),"duplicate");
  assert.equal(examEditMode({published:false,attempt_count:1}),"duplicate");
});
