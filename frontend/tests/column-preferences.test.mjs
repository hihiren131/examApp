import {test} from "node:test";
import assert from "node:assert/strict";
import {defaultColumns,readColumns,toggleColumn} from "../lib/columnPreferences.ts";

const users=[
  {id:"id",defaultHidden:true},{id:"username"},{id:"email"},{id:"role"},{id:"actions"}
];
const subjects=[{id:"id",defaultHidden:true},{id:"name"},{id:"description"},{id:"actions"}];
test("preserves previous user defaults, including optional ID",()=>{
  assert.deepEqual(defaultColumns(users),["username","email","role","actions"]);
  assert.deepEqual(defaultColumns([{id:"id",defaultHidden:true}]),["id"]);
});
test("loads previous user preference, keeps schema order, removes duplicates and obsolete IDs",()=>{
  assert.deepEqual(readColumns(users,'["actions","obsolete","id","id","email"]'),["id","email","actions"]);
});
test("invalid preferences and empty selections fall back to defaults",()=>{
  for(const value of [null,"invalid","[]","null","{}",'["old-column"]']){
    assert.deepEqual(readColumns(users,value),defaultColumns(users));
  }
});
test("columns toggle independently and keep at least one visible",()=>{
  assert.deepEqual(toggleColumn(subjects,["name","actions"],"id"),["id","name","actions"]);
  assert.deepEqual(toggleColumn(subjects,["name","actions"],"actions"),["name"]);
  assert.deepEqual(toggleColumn(subjects,["name"],"name"),["name"]);
  assert.deepEqual(toggleColumn(subjects,["name"],"unknown"),["name"]);
});
test("preferences remain isolated per schema and do not mutate defaults",()=>{
  assert.deepEqual(readColumns(subjects,'["description"]'),["description"]);
  assert.deepEqual(readColumns(users,'["description"]'),defaultColumns(users));
  assert.deepEqual(defaultColumns(subjects),["name","description","actions"]);
});
