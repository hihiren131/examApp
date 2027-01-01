import {test} from "node:test";
import assert from "node:assert/strict";
import {categoryExams,compatibleExam,toggleExam,MAX_SET_EXAMS} from "../lib/examSetSelection.ts";
const exams=[
  {id:1,title:"GPSC Mock One",category_id:10,requires_access:false},
  {id:2,title:"GPSC Mock Two",category_id:10,requires_access:false},
  {id:3,title:"GPSC Paid",category_id:10,requires_access:true},
  {id:4,title:"GPSC Mock Other",category_id:11,requires_access:false},
  {id:5,title:"Retired GPSC",category_id:10,requires_access:false,sample_retired:true}
];
test("picker lists selected-category nonretired exams, including paid entries",()=>{
  assert.deepEqual(categoryExams(exams,10,"").map(e=>e.id),[1,2,3]);
  assert.deepEqual(categoryExams(exams,0,""),[]);
  assert.deepEqual(categoryExams(exams,11,"").map(e=>e.id),[4]);
});
test("search is case-insensitive and remains limited to the category",()=>{
  assert.deepEqual(categoryExams(exams,10,"  MOCK ").map(e=>e.id),[1,2]);
  assert.deepEqual(categoryExams(exams,10,"2").map(e=>e.id),[2]);
  assert.deepEqual(categoryExams(exams,10,"nothing"),[]);
});
test("multiple selections retain order across search; toggle removes a selection",()=>{
  let ids=toggleExam([],exams[0],10,"free");
  ids=toggleExam(ids,exams[1],10,"free");
  assert.deepEqual(ids,[1,2]);
  assert.deepEqual(toggleExam(ids,exams[0],10,"free"),[2]);
});
test("paid, wrong-category, retired and full-set constraints stay intact",()=>{
  assert.equal(compatibleExam(exams[2],10,"free"),false);
  assert.equal(compatibleExam(exams[2],10,"paid"),true);
  assert.deepEqual(toggleExam([],exams[2],10,"free"),[]);
  assert.deepEqual(toggleExam([],exams[3],10,"paid"),[]);
  assert.deepEqual(toggleExam([],exams[4],10,"paid"),[]);
  assert.deepEqual(toggleExam([],exams[2],10,"paid"),[3]);
  const full=Array.from({length:MAX_SET_EXAMS},(_,i)=>100+i);
  assert.equal(toggleExam(full,exams[0],10,"free"),full);
});
