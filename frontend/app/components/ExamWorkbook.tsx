"use client";
import {useState} from "react";
import {api,ApiError,downloadExcel} from "@/lib/api";
import type {Question,Section,Subject} from "./StaffDashboard";
import ConfigurableTable from "./ConfigurableTable";

type Preview={sections:Section[];question_count:number;translated_count:number;single_count:number;multiple_count:number};
const EXCEL="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const LIMIT=5*1024*1024;
const errorMessages=(e:unknown)=>e instanceof ApiError&&e.details.length?e.details:
  [e instanceof Error?e.message:"Unable to process the workbook."];

export function WorkbookExport({examId,disabled}:{examId:number;disabled:boolean}){
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  async function save(){
    if(busy)return;
    setBusy(true);setError("");
    try{await downloadExcel(`/staff/exams/${examId}/workbook`,`Exam_${examId}_Questions.xlsx`);}
    catch(e){setError(errorMessages(e).join("; "));}
    finally{setBusy(false);}
  }
  return <div><button type="button" className="secondary" disabled={disabled||busy} onClick={()=>void save()}>{busy?"Downloading…":"Download saved questions (.xlsx)"}</button>
    {error&&<p className="message" role="alert">{error}</p>}</div>;
}

export default function ExamWorkbook({subjects,disabled,currentCount,canAppend,onAppend}:{subjects:Subject[];disabled:boolean;currentCount:number;canAppend:(sections:Section[])=>string;onAppend:(sections:Section[])=>void}){
  const [file,setFile]=useState<File|null>(null);
  const [positive,setPositive]=useState("1");
  const [negative,setNegative]=useState("0.25");
  const [busy,setBusy]=useState<"preview"|"download"|null>(null);
  const [errors,setErrors]=useState<string[]>([]);
  const [preview,setPreview]=useState<Preview|null>(null);
  const [page,setPage]=useState(0);
  const [fileKey,setFileKey]=useState(0);
  const [lang,setLang]=useState<"en"|"gu">("en");
  const available=500-currentCount;
  const blocked=disabled||!!busy;
  const rows=preview?.sections.flatMap(s=>s.questions.map(q=>({subject:subjects.find(x=>x.id===s.subject_id)?.name||"Unknown subject",q}))).map((r,i)=>({...r,id:i+1,number:i+1}))||[];
  const pageSize=10;
  const appendError=preview?canAppend(preview.sections):"";
  function resetPreview(){setPreview(null);setErrors([]);setPage(0);}
  function choose(next:File|null){setFile(next);resetPreview();}
  async function sample(){
    if(blocked)return;
    setBusy("download");setErrors([]);
    try{await downloadExcel("/staff/exam-workbook/template","Exam_Template.xlsx");}
    catch(e){setErrors(errorMessages(e));}
    finally{setBusy(null);}
  }
  async function inspect(){
    if(blocked||!file)return;
    resetPreview();
    if(!file.name.toLowerCase().endsWith(".xlsx")){setErrors(["Choose an .xlsx file (not .xls, .csv or .xlsm)."]);return;}
    if(!file.size||file.size>LIMIT){setErrors(["Choose a nonempty workbook no larger than 5 MiB."]);return;}
    const valid=(value:string,min:number)=>/^\d+(\.\d{1,2})?$/.test(value.trim())&&Number(value)>=min&&Number(value)<=100000;
    if(!valid(positive,0.01)||!valid(negative,0)){
      setErrors(["Enter positive default marks and a nonnegative default deduction, with up to two decimal places."]);return;
    }
    setBusy("preview");
    try{
      const params=new URLSearchParams({default_positive:positive.trim(),default_negative:negative.trim()});
      const result=await api<Preview>(`/staff/exam-workbook/preview?${params}`,{method:"POST",body:file,headers:{"Content-Type":EXCEL}});
      setPreview(result);setLang("en");
    }catch(e){setErrors(errorMessages(e));}
    finally{setBusy(null);}
  }
  function apply(){
    if(!preview||blocked)return;
    const error=canAppend(preview.sections);
    if(error){setErrors([error]);return;}
    onAppend(preview.sections);setPreview(null);setFile(null);setFileKey(k=>k+1);setErrors([]);
  }
  function choices(q:Question){
    return <div className="workbook-preview-options">{q.options.map((o,i)=><div key={i}><strong>{String.fromCharCode(65+i)}.</strong> {lang==="gu"?(o.label_gu||o.label):o.label}{o.is_correct&&<span className="workbook-correct"> (correct)</span>}</div>)}</div>;
  }
  return <section className="section-card exam-workbook">
    <div className="staff-heading"><div><h2>Import questions from Excel</h2><p className="sub">Upload a bilingual workbook to append questions by subject, then review them before saving.</p></div>
      <button type="button" className="secondary" disabled={blocked} onClick={()=>void sample()}>{busy==="download"?"Downloading…":"↓ Download sample format (.xlsx)"}</button></div>
    <details className="workbook-guide"><summary>Excel format and instructions</summary><ul><li>Keep the two worksheets named English and Gujarati. Match rows using the same unique positive question number (#), not row position.</li>
      <li>Use existing subject names on English. Enter correct option letters such as B or A,C in Correct Answers.</li><li>Option A and B are needed; leave unused trailing options blank. Use English Question Type: single or multiple (optional). Marks and explanations are optional.</li>
      <li>For Gujarati, enter a translated question and every used option in matching order, or leave translation fields blank for English-only questions. Keep matching IDs, or leave the entire Gujarati sheet header-only for English-only import.</li>
      <li>Replace the example rows with your own questions. Use plain text or numbers, not formulas. Up to 500 questions and 5 MiB per workbook.</li></ul></details>
    <div className="staff-fields"><div><label htmlFor="workbook-positive">Default correct marks</label><input id="workbook-positive" type="number" min="0.01" max="100000" step="0.01" value={positive} disabled={blocked} onChange={e=>{setPositive(e.target.value);resetPreview();}}/></div>
      <div><label htmlFor="workbook-negative">Default wrong-answer deduction</label><input id="workbook-negative" type="number" min="0" max="100000" step="0.01" value={negative} disabled={blocked} onChange={e=>{setNegative(e.target.value);resetPreview();}}/></div></div>
    <p className="sub">Defaults are used only when the workbook leaves marks blank.</p>
    <div className="workbook-upload"><div><label htmlFor="exam-workbook-file">Excel workbook (.xlsx)</label><input key={fileKey} id="exam-workbook-file" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" disabled={blocked} onChange={e=>choose(e.target.files?.[0]??null)}/></div>
      <button type="button" className="primary" disabled={blocked||!file||available<=0} onClick={()=>void inspect()}>{busy==="preview"?"Validating…":"Validate & preview"}</button></div>
    <p className="sub">{available} question slots remaining. Uploading does not save or publish the exam.</p>
    {!!errors.length&&<div role="alert" className="workbook-errors"><strong>Workbook could not be processed</strong><ul>{errors.map((e,i)=><li key={i}>{e}</li>)}</ul></div>}
    {preview&&<div className="workbook-preview">
      <div className="staff-heading"><div><h3>Import preview</h3><p role="status" className="sub">{preview.question_count} questions validated across {preview.sections.length} subjects · {preview.translated_count} translated · {preview.single_count} single-select · {preview.multiple_count} multi-select</p></div>
        <div className="staff-actions"><button type="button" className="secondary" disabled={blocked} onClick={resetPreview}>Cancel preview</button><button type="button" className="primary" disabled={blocked||!!appendError} onClick={apply}>Add {preview.question_count} questions to draft</button></div></div>
      {preview.translated_count<preview.question_count&&<p className="staff-callout">Some questions have no Gujarati translation. Gujarati exam availability follows the existing complete-translation rules.</p>}
      {appendError&&<p role="alert" className="message">{appendError}</p>}
      <div className="staff-actions"><label htmlFor="workbook-preview-language">Preview language</label><select id="workbook-preview-language" value={lang} onChange={e=>setLang(e.target.value as "en"|"gu")}><option value="en">English</option><option value="gu">Gujarati</option></select></div>
      <ConfigurableTable listId="exam-workbook-preview" label="Import preview" className="staff-table workbook-preview-table" rows={rows.slice(page*pageSize,(page+1)*pageSize)} columns={[
        {id:"number",label:"#",render:r=>r.number},
        {id:"subject",label:"Subject",render:r=>r.subject},
        {id:"question",label:"Question",render:r=><>{lang==="gu"?(r.q.prompt_gu||r.q.prompt):r.q.prompt}{lang==="gu"&&!r.q.prompt_gu&&<small className="sub"> (English only)</small>}</>},
        {id:"options",label:"Options & answer",render:r=>choices(r.q)},
        {id:"type",label:"Type",render:r=>r.q.kind==="single"?"Single":"Multiple"},
        {id:"marks",label:"Marks / deduction",render:r=>`${r.q.positive_marks} / ${r.q.negative_marks}`},
        {id:"explanation",label:"Explanation",defaultHidden:true,render:r=>(lang==="gu"?r.q.explanation_gu||r.q.explanation:r.q.explanation)||"—"}
      ]}/>
      <div className="staff-actions"><button type="button" className="secondary" disabled={page===0} onClick={()=>setPage(p=>p-1)}>Previous</button><span>Page {page+1} of {Math.ceil(rows.length/pageSize)}</span><button type="button" className="secondary" disabled={(page+1)*pageSize>=rows.length} onClick={()=>setPage(p=>p+1)}>Next</button></div>
    </div>}
  </section>;
}
