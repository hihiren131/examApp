import {test} from "node:test";
import assert from "node:assert/strict";
import {defaultColumnWidth,defaultColumnWidths,readColumnWidths,resizeColumn,MAX_COLUMN_WIDTH} from "../lib/columnPreferences.ts";

const columns=[{id:"id",label:"ID",defaultWidth:80},{id:"title",label:"Exam"},{id:"description",label:"Description"},{id:"actions",label:"Actions"}];
test("every column receives a sensible visible default width",()=>{
  const widths=defaultColumnWidths(columns);
  assert.deepEqual(Object.keys(widths),columns.map(c=>c.id));
  assert.equal(widths.id,80);assert.ok(widths.description>widths.id);assert.ok(widths.actions>=128);
});
test("width persistence ignores old visibility arrays and malformed preferences",()=>{
  for(const value of [null,"invalid","[]","null","{}",'["id","actions"]','{"unknown":120}', '{"id":"90"}']){
    assert.equal(readColumnWidths(columns,value),null);
  }
});
test("valid widths are restored by ID, clamped and newly added columns get defaults",()=>{
  const result=readColumnWidths(columns,'{"id":10,"title":5000,"obsolete":120}');
  assert.deepEqual(result,{id:64,title:MAX_COLUMN_WIDTH,description:defaultColumnWidth(columns[2]),actions:defaultColumnWidth(columns[3])});
});
test("resize updates only the targeted width and respects minimum and maximum",()=>{
  const base=defaultColumnWidths(columns);
  const resized=resizeColumn(columns,base,"title",340.7);
  assert.equal(resized.title,341);assert.equal(resized.description,base.description);
  assert.equal(resizeColumn(columns,base,"actions",1).actions,128);
  assert.equal(resizeColumn(columns,base,"title",2000).title,MAX_COLUMN_WIDTH);
  assert.equal(resizeColumn(columns,base,"invalid",100),base);
  assert.equal(resizeColumn(columns,base,"title",NaN),base);
});
test("reset is the default width and table schemas remain independent",()=>{
  const widths=resizeColumn(columns,defaultColumnWidths(columns),"title",700);
  assert.equal(resizeColumn(columns,widths,"title",defaultColumnWidth(columns[1])).title,defaultColumnWidth(columns[1]));
  assert.equal(readColumnWidths([{id:"email",label:"Email"}],JSON.stringify(widths)),null);
});
