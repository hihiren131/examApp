"use client";
import ConfigurableTable from "./ConfigurableTable";
import {examEditMode} from "@/lib/examEditing";
import AuditAdmin from "./AuditAdmin";
import { ReactNode, useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import {SecurityAdmin} from "./AuthSecurity";
import PaymentAdmin, {PaymentSettings} from "./PaymentAdmin";
import CatalogueAdmin from "./CatalogueAdmin";
import DeleteAction from "./DeleteAction";
import ExamCategoriesAdmin from "./ExamCategoriesAdmin";
import ExamSetsAdmin from "./ExamSetsAdmin";
import ExamWorkbook, {WorkbookExport} from "./ExamWorkbook";
import type {Category,Course} from "./Catalogue";
type ExamSetup = {categories:Category[];sets:Course[]};

export type Subject = {id:number;name:string;description:string};
export type Option = {label:string;label_gu?:string|null;is_correct:boolean};
export type Question = {prompt:string;prompt_gu?:string|null;explanation_gu?:string|null;kind:"single"|"multiple";positive_marks:string;negative_marks:string;explanation:string;options:Option[]};
export type Section = {subject_id:number;questions:Question[];title?:string};
type ExamTypeOption = {code:string;name:string;allows_retakes:boolean;requires_access:boolean};
type Draft = {category_id:number|null;set_id:number|null;title:string;description:string;duration_minutes:string;exam_type_code:string;sections:Section[]};
type Summary = {category_id:number|null;category_name:string|null;sets:{id:number;title:string;published:boolean}[];id:number;title:string;description:string;duration_minutes:number;exam_type_code:string;exam_type_name:string;published:boolean;revision:number;question_count:number;section_count:number;maximum_marks:number;attempt_count:number};
type Detail = Summary & {sections:{subject_id:number;title:string;questions:(Omit<Question,"positive_marks"|"negative_marks">&{positive_marks:number;negative_marks:number})[]}[]};
type Notice = {text:string;error:boolean};
const message = (e:unknown) => e instanceof Error?e.message:"Unable to complete this request.";
const request = (method:string,data?:unknown):RequestInit => ({method,...(data===undefined?{}:{body:JSON.stringify(data)})});
const blankQuestion=():Question=>({prompt:"",prompt_gu:"",explanation_gu:"",kind:"single",positive_marks:"1",negative_marks:"0.25",explanation:"",options:Array.from({length:4},()=>({label:"",label_gu:"",is_correct:false}))});
const blankExam=():Draft=>({category_id:null,set_id:null,title:"",description:"",duration_minutes:"60",exam_type_code:"free",sections:[]});
function toDraft(d:Detail):Draft{return {category_id:d.category_id??null,set_id:null,title:d.title,description:d.description,duration_minutes:String(d.duration_minutes),exam_type_code:d.exam_type_code,sections:d.sections.map(s=>({...s,questions:s.questions.map(q=>({...q,positive_marks:String(q.positive_marks),negative_marks:String(q.negative_marks)}))}))};}
function move<T>(items:T[],index:number,delta:number):T[]{const result=[...items];const j=index+delta;if(j<0||j>=items.length)return result;[result[index],result[j]]=[result[j],result[index]];return result;}
function NoticeBox({notice}:{notice:Notice|null}){return notice?<p className={`message ${notice.error?"":"success"}`} role={notice.error?"alert":"status"}>{notice.text}</p>:null;}

function SubjectDashboard({active}:{active:boolean}){
  const [subjects,setSubjects]=useState<Subject[]>([]);
  const [editing,setEditing]=useState<number|null>(null);
  const [subjectFormOpen,setSubjectFormOpen]=useState(false);
  const [name,setName]=useState("");
  const [description,setDescription]=useState("");
  const [query,setQuery]=useState("");
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState<Notice|null>(null);
  const load=useCallback(async()=>{setLoading(true);try{setSubjects(await api<Subject[]>("/staff/subjects"));}catch(e){setNotice({text:message(e),error:true});}finally{setLoading(false);}},[]);
  useEffect(()=>{if(active)void load();},[active,load]);
  function reset(){setEditing(null);setSubjectFormOpen(false);setName("");setDescription("");}
  function addSubject(){setEditing(null);setName("");setDescription("");setSubjectFormOpen(true);setNotice(null);}
  async function save(e:React.FormEvent){e.preventDefault();if(busy)return;setBusy(true);setNotice(null);
    try{const saved=await api<Subject>(editing===null?"/staff/subjects":`/staff/subjects/${editing}`,request(editing===null?"POST":"PUT",{name,description}));
      setSubjects(items=>editing===null?[...items,saved]:items.map(s=>s.id===saved.id?saved:s));setNotice({text:editing===null?"Subject added.":"Subject updated.",error:false});reset();}
    catch(e){setNotice({text:message(e),error:true});}finally{setBusy(false);}
  }
  async function remove(subject:Subject){
    if(busy||loading)return;
    setBusy(true);setNotice(null);
    try{await api(`/staff/subjects/${subject.id}`,{method:"DELETE"});setSubjects(items=>items.filter(x=>x.id!==subject.id));setNotice({text:"Subject deleted.",error:false});}
    catch(e){setNotice({text:message(e),error:true});}finally{setBusy(false);}
  }
  return <div>
    {!subjectFormOpen&&<div className="staff-heading"><div><h1>Subjects</h1><p className="sub">Manage the subject catalogue used for exam sections.</p></div><div className="staff-actions"><button className="primary" disabled={busy} onClick={addSubject}>+ Add Subject</button><button className="secondary" disabled={loading||busy} onClick={load}>Refresh</button></div></div>}
    <div className="staff-subject-layout">
      {subjectFormOpen&&<section className="section-card compact-panel short-editor"><div className="staff-heading"><h2>{editing===null?"Add subject":"Edit subject"}</h2><button type="button" className="secondary" disabled={busy} onClick={reset}>← All subjects</button></div>
        <form className="compact-form" onSubmit={save}><div><label htmlFor="subject-name">Subject name</label><input id="subject-name" value={name} onChange={e=>setName(e.target.value)} maxLength={150} required disabled={busy} placeholder="e.g. Computer Science"/></div>
        <div><label htmlFor="subject-description">Description (optional)</label><textarea id="subject-description" value={description} onChange={e=>setDescription(e.target.value)} rows={2} maxLength={1500} disabled={busy}/></div>
        <div className="staff-actions"><button className="primary" disabled={busy}>{busy?"Saving…":editing===null?"Add subject":"Update subject"}</button><button type="button" className="secondary" onClick={reset} disabled={busy}>Cancel</button></div></form><NoticeBox notice={notice}/>
      </section>}
      {!subjectFormOpen&&<section className="section-card"><NoticeBox notice={notice}/><div className="staff-heading"><h2>Subject catalogue <span className="count">{subjects.length}</span></h2><input aria-label="Search subjects" placeholder="Search subjects" value={query} onChange={e=>setQuery(e.target.value)} className="staff-search"/></div>
        {loading?<p role="status">Loading subjects…</p>:<ConfigurableTable listId="subjects" label="Subjects" rows={subjects.filter(s=>s.name.toLowerCase().includes(query.toLowerCase()))} className="staff-table" emptyMessage="No matching subjects." columns={[
          {id:"id",label:"ID",render:s=>s.id},
          {id:"name",label:"Subject",render:s=><strong>{s.name}</strong>},
          {id:"description",label:"Description",render:s=>s.description||"—"},
          {id:"actions",label:"Actions",render:s=><><div className="staff-actions"><button className="secondary" disabled={busy} onClick={()=>{setEditing(s.id);setName(s.name);setDescription(s.description);setSubjectFormOpen(true);setNotice(null);}}>Edit</button><DeleteAction name={s.name} disabled={busy||loading} onConfirm={()=>void remove(s)}/></div></>}
        ]}/>}
      </section>}
    </div>
  </div>;
}

function validateDraft(d:Draft){
  if(!d.title.trim())return "Enter an exam title.";
  if(!d.category_id)return "Choose an exam category.";
  if(!Number.isInteger(Number(d.duration_minutes))||Number(d.duration_minutes)<1||Number(d.duration_minutes)>1440)return "Duration must be between 1 and 1440 minutes.";
  for(const [i,s] of d.sections.entries()){
    if(!s.subject_id)return `Choose a subject for section ${i+1}.`;
    for(const [j,q] of s.questions.entries()){
      const where=`Section ${i+1}, question ${j+1}`;
      if(!q.prompt.trim())return `${where}: enter the question.`;
      if(q.prompt_gu?.trim()||q.explanation_gu?.trim()||q.options.some(o=>o.label_gu?.trim())){
        if(!q.prompt_gu?.trim()||q.options.some(o=>!o.label_gu?.trim()))return `${where}: Gujarati requires a translated question and all options.`;
        if(new Set(q.options.map(o=>o.label_gu!.trim())).size!==q.options.length)return `${where}: Gujarati options must be distinct.`;
      }
      if(!q.positive_marks.trim()||!Number.isFinite(Number(q.positive_marks))||Number(q.positive_marks)<=0)return `${where}: positive marks must be greater than zero.`;
      if(!q.negative_marks.trim()||!Number.isFinite(Number(q.negative_marks))||Number(q.negative_marks)<0)return `${where}: negative marks must be zero or positive.`;
      if(q.options.some(o=>!o.label.trim()))return `${where}: fill in every answer option or remove unused options.`;
      if(new Set(q.options.map(o=>o.label.trim().toLowerCase())).size!==q.options.length)return `${where}: options must be distinct.`;
      const correct=q.options.filter(o=>o.is_correct).length;
      if(!correct||(q.kind==="single"&&correct!==1))return `${where}: select the correct answer(s).`;
    }
  }
  return "";
}
function payload(d:Draft){return {category_id:d.category_id,set_id:d.set_id,title:d.title,description:d.description,duration_minutes:Number(d.duration_minutes),exam_type_code:d.exam_type_code,sections:d.sections.map(s=>({subject_id:s.subject_id,questions:s.questions.map(q=>({...q,positive_marks:q.positive_marks,negative_marks:q.negative_marks}))}))};}
function ExamEditor({initial,subjects,types,setup,back}:{initial:Detail|null;subjects:Subject[];types:ExamTypeOption[];setup:ExamSetup;back:()=>void}){
  const [record,setRecord]=useState<Detail|null>(initial);
  const [draft,setDraft]=useState<Draft>(initial?toDraft(initial):blankExam());
  const [sectionIndex,setSectionIndex]=useState(0);
  const [questionIndex,setQuestionIndex]=useState(0);
  const [subjectChoice,setSubjectChoice]=useState("");
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState<Notice|null>(null);
  const [dirty,setDirty]=useState(false);
  const [excelImported,setExcelImported]=useState(false);
  const [view,setView]=useState<"details"|"questions"|"excel">("details");
  const editMode=record?examEditMode(record):"edit";
  const locked=editMode!=="edit";
  const disabled=busy||locked;
  const section=draft.sections[sectionIndex];
  const question=section?.questions[questionIndex];
  const count=draft.sections.reduce((n,s)=>n+s.questions.length,0);
  const maximum=draft.sections.reduce((n,s)=>n+s.questions.reduce((x,q)=>x+(Number(q.positive_marks)||0),0),0);
  const available=subjects.filter(s=>!draft.sections.some(d=>d.subject_id===s.id));
  const getName=(s:Section)=>locked&&s.title?s.title:subjects.find(x=>x.id===s.subject_id)?.name||s.title||"Subject";
  const update=(changes:Partial<Draft>)=>{setDraft(prev=>({...prev,...changes}));setDirty(true);};
  function updateSection(changes:Partial<Section>){setDraft(prev=>({...prev,sections:prev.sections.map((s,i)=>i===sectionIndex?{...s,...changes}:s)}));setDirty(true);}
  function updateQuestion(changes:Partial<Question>){if(!section)return;updateSection({questions:section.questions.map((q,i)=>i===questionIndex?{...q,...changes}:q)});}
  function addSection(){const id=Number(subjectChoice);if(!available.some(s=>s.id===id))return;update({sections:[...draft.sections,{subject_id:id,questions:[]}]});setSectionIndex(draft.sections.length);setQuestionIndex(0);setSubjectChoice("");}
  function addQuestion(){if(!section||count>=500)return;updateSection({questions:[...section.questions,blankQuestion()]});setQuestionIndex(section.questions.length);}
  function removeSection(){if(!section||!window.confirm("Remove this section and its questions from the draft?"))return;update({sections:draft.sections.filter((_,i)=>i!==sectionIndex)});setSectionIndex(Math.max(0,sectionIndex-1));setQuestionIndex(0);}
  function removeQuestion(){if(!section||!window.confirm("Remove this question from the draft?"))return;updateSection({questions:section.questions.filter((_,i)=>i!==questionIndex)});setQuestionIndex(Math.max(0,questionIndex-1));}
  function setOption(i:number,changes:Partial<Option>){if(!question)return;updateQuestion({options:question.options.map((o,j)=>j===i?{...o,...changes}:o)});}
  function toggleCorrect(i:number){if(!question)return;updateQuestion({options:question.options.map((o,j)=>({...o,is_correct:question.kind==="single"?j===i:j===i?!o.is_correct:o.is_correct}))});}
  function changeType(kind:Question["kind"]){if(!question)return;const first=question.options.findIndex(o=>o.is_correct);updateQuestion({kind,options:question.options.map((o,i)=>({...o,is_correct:kind==="single"?i===first:o.is_correct}))});}
  function canAppend(sections:Section[]){
    const total=count+sections.reduce((n,s)=>n+s.questions.length,0);
    if(total>500)return "Import would exceed 500 questions. Remove questions or upload a smaller file.";
    const ids=new Set([...draft.sections,...sections].map(s=>s.subject_id));
    if(ids.size>100)return "Import would exceed 100 subject sections.";
    if(sections.some(s=>!subjects.some(x=>x.id===s.subject_id)))return "A subject is no longer available. Reload the exam before importing.";
    return "";
  }
  function appendWorkbook(sections:Section[]){
    if(disabled||canAppend(sections))return;
    const merged=draft.sections.map(s=>({...s,questions:[...s.questions]}));
    const first=sections[0];
    if(!first)return;
    const firstExisting=merged.findIndex(s=>s.subject_id===first.subject_id);
    const firstIndex=firstExisting<0?merged.length:firstExisting;
    const firstQuestion=firstExisting<0?0:merged[firstExisting].questions.length;
    for(const s of sections){
      const existing=merged.find(x=>x.subject_id===s.subject_id);
      if(existing)existing.questions.push(...s.questions);
      else merged.push({...s,questions:[...s.questions]});
    }
    update({sections:merged});setExcelImported(true);setSectionIndex(firstIndex);setQuestionIndex(firstQuestion);setView("questions");
    setNotice({text:`${sections.reduce((n,s)=>n+s.questions.length,0)} questions added from Excel. Review and save the draft when ready.`,error:false});
  }
  function receive(d:Detail){setRecord(d);setDraft(toDraft(d));setDirty(false);setExcelImported(false);}
  async function saveDraft():Promise<Detail>{
    const error=validateDraft(draft);if(error)throw new Error(error);
    const result=await api<Detail>(record?`/staff/exams/${record.id}`:"/staff/exams",request(record?"PUT":"POST",record?{...payload(draft),revision:record.revision,excel_imported:excelImported}:{...payload(draft),excel_imported:excelImported}));
    receive(result);return result;
  }
  async function save(publish=false){if(busy||locked)return;setNotice(null);
    const validation=validateDraft(draft);if(validation){const match=/^Section (\d+), question (\d+)/.exec(validation);setView(match||validation.startsWith("Choose a subject")?"questions":"details");if(match){setSectionIndex(Number(match[1])-1);setQuestionIndex(Number(match[2])-1);}setNotice({text:validation,error:true});return;}
    if(publish&&(!draft.sections.length||draft.sections.some(s=>!s.questions.length))){setView("questions");setNotice({text:"Add at least one question to every section before publishing.",error:true});return;}
    if(publish&&!window.confirm("Publish this exam? Students will be able to start an attempt immediately."))return;
    setBusy(true);
    try{const saved=await saveDraft();if(publish){const result=await api<Detail>(`/staff/exams/${saved.id}/publish`,request("POST",{revision:saved.revision}));receive(result);}
      setNotice({text:publish?"Exam published successfully.":"Draft saved.",error:false});}
    catch(e){setNotice({text:message(e),error:true});}finally{setBusy(false);}
  }
  async function returnToDraft(){if(!record||editMode!=="return-to-draft"||busy||!window.confirm("Return this exam to draft so you can edit it? It will be hidden from students until you publish it again."))return;setBusy(true);setNotice(null);try{receive(await api<Detail>(`/staff/exams/${record.id}/return-to-draft`,request("POST",{revision:record.revision})));setNotice({text:"Exam is now editable. Save your changes or publish again when ready.",error:false});}catch(e){setNotice({text:message(e),error:true});}finally{setBusy(false);}}
  async function duplicate(){if(!record||busy||(dirty&&!window.confirm("Duplicate the last saved version? Unsaved edits will be discarded.")))return;setBusy(true);setNotice(null);try{receive(await api<Detail>(`/staff/exams/${record.id}/duplicate`,request("POST")));setSectionIndex(0);setQuestionIndex(0);setNotice({text:"A new draft copy was created.",error:false});}catch(e){setNotice({text:message(e),error:true});}finally{setBusy(false);}}
  return <div className="staff-editor compact-editor">
    <div className="editor-header"><button className="exam-link" disabled={busy} onClick={()=>{if(!dirty||window.confirm("Discard unsaved exam changes?"))back();}}>← All exams</button>
    <div className="staff-heading"><div><h1>{record?(editMode==="duplicate"?"Exam details":"Edit exam"):"Create exam"}</h1><p className="sub">{record?.published?"Published · visible to students":dirty?"Unsaved changes":"Draft · not visible to students"}</p></div><div className="staff-actions">
      {locked?<>{editMode==="return-to-draft"&&<button className="primary" disabled={busy} onClick={returnToDraft}>Edit exam (return to draft)</button>}<button className={editMode==="return-to-draft"?"secondary":"primary"} disabled={busy} onClick={duplicate}>Duplicate exam</button></>:<><button className="secondary" disabled={busy} onClick={()=>void save()}>Save draft</button><button className="primary" disabled={busy} onClick={()=>void save(true)}>{busy?"Working…":"Publish exam"}</button></>}
    </div></div>
    <nav className="editor-tabs" aria-label="Exam editor"><button type="button" aria-pressed={view==="details"} onClick={()=>setView("details")}>Details</button><button type="button" aria-pressed={view==="questions"} onClick={()=>setView("questions")}>Questions <span>{count}</span></button>{(!locked||!!record?.question_count)&&<button type="button" aria-pressed={view==="excel"} onClick={()=>setView("excel")}>{locked?"Export Excel":"Import / export Excel"}</button>}<span className="editor-summary">{draft.sections.length} sections · {count} questions · {Number(maximum.toFixed(2))} marks</span></nav>
    <NoticeBox notice={notice}/></div>
    {editMode==="return-to-draft"&&<p className="staff-callout">Choose Edit exam (return to draft) to unlock the fields. The exam will be hidden from students until you publish it again.</p>}
    {record?.published&&!record.attempt_count&&editMode==="duplicate"&&<p className="staff-callout">This exam belongs to a published exam set. Duplicate it to make an editable version without changing students’ existing access.</p>}
    {!!record?.attempt_count&&<p className="staff-callout">This exam has student attempts. Its content and answer key are locked to preserve historical results. Duplicate it to make a new version.</p>}
    <section className="section-card compact-panel staff-metadata compact-form" hidden={view!=="details"}>
      <div className="compact-fields exam-details-fields">
        <div><label htmlFor="exam-title">Exam title</label><input id="exam-title" value={draft.title} onChange={e=>update({title:e.target.value})} maxLength={200} placeholder="e.g. Gujarat Civil Services Mock 01" disabled={disabled}/></div>
        <div><label htmlFor="exam-duration">Duration (minutes)</label><input id="exam-duration" type="number" min="1" max="1440" step="1" value={draft.duration_minutes} onChange={e=>update({duration_minutes:e.target.value})} disabled={disabled}/></div>
      <div><label htmlFor="exam-category">Exam category</label><select id="exam-category" value={draft.category_id??""} onChange={e=>update({category_id:Number(e.target.value)||null,set_id:null})} disabled={disabled}><option value="">Select category</option>{setup.categories.filter(c=>c.active||c.id===draft.category_id).map(c=><option key={c.id} value={c.id} disabled={!c.active}>{c.name}{!c.active?" (Archived)":""}</option>)}</select></div>
      <div><label htmlFor="exam-type">Access type</label><select id="exam-type" value={draft.exam_type_code} onChange={e=>update({exam_type_code:e.target.value,set_id:null})} disabled={disabled}>{types.map(t=><option key={t.code} value={t.code}>{t.name}{t.allows_retakes?" · Retakes allowed":""}</option>)}</select>
      {types.find(t=>t.code===draft.exam_type_code)?.requires_access&&<p className="field-hint">Paid access requires a purchase or access grant.</p>}</div>
      {!record?<div><label htmlFor="exam-set">Exam set (optional)</label><select id="exam-set" value={draft.set_id??""} disabled={disabled||!draft.category_id} onChange={e=>update({set_id:Number(e.target.value)||null})}><option value="">No set — individual exam</option>{setup.sets.filter(c=>c.category_id===draft.category_id&&c.exam_ids.length<100&&(c.access_type==="paid"||!types.find(t=>t.code===draft.exam_type_code)?.requires_access)).map(c=><option key={c.id} value={c.id}>{c.title} · {c.access_type} · {c.exam_ids.length} exams</option>)}</select><p className="field-hint">Choose a draft set now or add the exam later.</p></div>:<p className="field-hint">Exam sets: {record.sets?.map(c=>c.title).join(", ")||"None"}. Manage membership in Exam sets.</p>}
      <div className="field-full"><label htmlFor="exam-description">Description (optional)</label><textarea id="exam-description" value={draft.description} onChange={e=>update({description:e.target.value})} rows={2} maxLength={3000} disabled={disabled}/></div></div>
      <div className="editor-next staff-actions"><button type="button" className="secondary" onClick={()=>setView("questions")}>{locked?"View questions":"Add questions manually"} →</button>{!locked&&<button type="button" className="secondary" onClick={()=>setView("excel")}>Import Excel &amp; download sample →</button>}</div>
    </section>
    <div className="compact-form excel-editor" hidden={view!=="excel"}>
    {record&&record.question_count>0&&<section className="section-card staff-heading"><div><h2>Export questions</h2><p className="sub">Export the last saved version with its answer key and translations.</p></div><WorkbookExport examId={record.id} disabled={busy}/></section>}
    {!locked&&<ExamWorkbook subjects={subjects} disabled={disabled} currentCount={count} canAppend={canAppend} onAppend={appendWorkbook}/>}
    </div>
    <div className="staff-builder compact-form" hidden={view!=="questions"}>
      <aside className="section-card staff-sidebar"><h2>Sections by subject</h2>
        {draft.sections.map((s,i)=><button key={s.subject_id} className={`staff-nav-item ${i===sectionIndex?"active":""}`} onClick={()=>{setSectionIndex(i);setQuestionIndex(0);}}><span>{getName(s)}</span><small>{s.questions.length} {s.questions.length===1?"question":"questions"}</small></button>)}
        {!locked&&<div className="staff-add-section"><label htmlFor="add-subject">Add a subject section</label><select id="add-subject" value={subjectChoice} onChange={e=>setSubjectChoice(e.target.value)} disabled={busy||!available.length}><option value="">Select subject</option>{available.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select><button className="secondary" onClick={addSection} disabled={busy||!subjectChoice}>+ Add section</button></div>}
        {draft.sections.length===0&&<p className="sub">Add a subject to begin adding questions.</p>}
      </aside>
      <section className="section-card staff-question-panel">
      {section?<><div className="staff-heading"><div><h2>{getName(section)}</h2><p className="sub">{section.questions.length} {section.questions.length===1?"question":"questions"} in this section</p></div>{!locked&&<div className="staff-actions"><button className="secondary" disabled={busy||sectionIndex===0} aria-label="Move section up" onClick={()=>{update({sections:move(draft.sections,sectionIndex,-1)});setSectionIndex(sectionIndex-1);}}>↑</button><button className="secondary" disabled={busy||sectionIndex>=draft.sections.length-1} aria-label="Move section down" onClick={()=>{update({sections:move(draft.sections,sectionIndex,1)});setSectionIndex(sectionIndex+1);}}>↓</button><button className="secondary danger" disabled={busy} onClick={removeSection}>Remove section</button></div>}</div>
        {!locked&&<div><label htmlFor="change-subject">Section subject</label><select id="change-subject" value={section.subject_id} disabled={busy} onChange={e=>updateSection({subject_id:Number(e.target.value),title:undefined})}>{subjects.filter(s=>s.id===section.subject_id||available.some(a=>a.id===s.id)).map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></div>}
        <div className="staff-question-nav">{section.questions.map((q,i)=><button className={i===questionIndex?"active":""} key={i} aria-label={`Question ${i+1}`} title={q.prompt.slice(0,100)} onClick={()=>setQuestionIndex(i)}>{i+1}</button>)}{!locked&&<button className="add-q" onClick={addQuestion} disabled={busy||count>=500}>+ Add question</button>}</div>
        {!question?<p className="sub">No questions yet. Add a question to this section.</p>:<div className="staff-question-editor">
          <div className="staff-heading"><h3>Question {questionIndex+1}</h3>{!locked&&<div className="staff-actions"><button className="secondary" disabled={busy||questionIndex===0} aria-label="Move question up" onClick={()=>{updateSection({questions:move(section.questions,questionIndex,-1)});setQuestionIndex(questionIndex-1);}}>↑</button><button className="secondary" disabled={busy||questionIndex===section.questions.length-1} aria-label="Move question down" onClick={()=>{updateSection({questions:move(section.questions,questionIndex,1)});setQuestionIndex(questionIndex+1);}}>↓</button><button className="secondary danger" disabled={busy} onClick={removeQuestion}>Remove question</button></div>}</div>
          <div className="compact-fields"><div><label htmlFor="question-prompt">Question text</label><textarea id="question-prompt" rows={3} value={question.prompt} onChange={e=>updateQuestion({prompt:e.target.value})} maxLength={10000} disabled={disabled}/></div>
          <div><label htmlFor="question-prompt-gu">Question text (Gujarati / ગુજરાતી, optional)</label><textarea id="question-prompt-gu" rows={3} value={question.prompt_gu??""} onChange={e=>updateQuestion({prompt_gu:e.target.value})} maxLength={10000} disabled={disabled}/></div></div>
          <div className="staff-fields three"><div><label htmlFor="question-type">Answer type</label><select id="question-type" value={question.kind} onChange={e=>changeType(e.target.value as Question["kind"])} disabled={disabled}><option value="single">Single-select MCQ</option><option value="multiple">Multi-select MCQ</option></select></div><div><label htmlFor="positive-marks">Correct marks</label><input id="positive-marks" type="number" min="0.01" step="0.01" value={question.positive_marks} onChange={e=>updateQuestion({positive_marks:e.target.value})} disabled={disabled}/></div><div><label htmlFor="negative-marks">Wrong answer deduction</label><input id="negative-marks" type="number" min="0" step="0.01" value={question.negative_marks} onChange={e=>updateQuestion({negative_marks:e.target.value})} disabled={disabled}/></div></div>
          <div className="staff-heading"><div><h3>Answer options</h3><p className="sub">{question.kind==="single"?"Select exactly one correct answer.":"Select every correct answer."}</p></div>{!locked&&<button className="secondary" disabled={busy||question.options.length>=20} onClick={()=>updateQuestion({options:[...question.options,{label:"",label_gu:"",is_correct:false}]})}>+ Add option</button>}</div>
          <div className="staff-option-list">{question.options.map((o,i)=><div className={`staff-option ${o.is_correct?"correct":""}`} key={i}><input type={question.kind==="single"?"radio":"checkbox"} name="correct-option" checked={o.is_correct} onChange={()=>toggleCorrect(i)} aria-label={`Option ${i+1} is correct`} disabled={disabled}/><span>{String.fromCharCode(65+i)}</span><input aria-label={`Option ${i+1} text`} value={o.label} placeholder={`Option ${i+1}`} maxLength={2000} onChange={e=>setOption(i,{label:e.target.value})} disabled={disabled}/><input aria-label={`Option ${i+1} Gujarati translation`} value={o.label_gu??""} placeholder={`ગુજરાતી વિકલ્પ ${i+1}`} maxLength={2000} onChange={e=>setOption(i,{label_gu:e.target.value})} disabled={disabled}/>{!locked&&<button className="secondary" aria-label={`Remove option ${i+1}`} disabled={busy||question.options.length<=2} onClick={()=>updateQuestion({options:question.options.filter((_,j)=>j!==i)})}>×</button>}</div>)}</div>
          <div className="compact-fields"><div><label htmlFor="explanation">Solution / explanation (optional)</label><textarea id="explanation" value={question.explanation} rows={3} maxLength={10000} onChange={e=>updateQuestion({explanation:e.target.value})} disabled={disabled}/></div>
          <div><label htmlFor="explanation-gu">Solution / explanation (Gujarati, optional)</label><textarea id="explanation-gu" value={question.explanation_gu??""} rows={3} maxLength={10000} onChange={e=>updateQuestion({explanation_gu:e.target.value})} disabled={disabled}/></div></div>
          <div className="staff-actions"><button className="secondary" disabled={questionIndex===0} onClick={()=>setQuestionIndex(i=>i-1)}>Previous question</button><button className="secondary" disabled={questionIndex>=section.questions.length-1} onClick={()=>setQuestionIndex(i=>i+1)}>Next question</button>{!locked&&<button className="primary" disabled={busy||count>=500} onClick={addQuestion}>Add another question</button>}</div>
        </div>}
      </>:<p className="sub">Select or add a subject section to build the exam.</p>}
      </section>
    </div>
  </div>;
}

function ExamDashboard({active}:{active:boolean}){
  const [exams,setExams]=useState<Summary[]>([]);
  const [subjects,setSubjects]=useState<Subject[]>([]);
  const [types,setTypes]=useState<ExamTypeOption[]>([]);
  const [setup,setSetup]=useState<ExamSetup>({categories:[],sets:[]});
  const [categoryFilter,setCategoryFilter]=useState("");
  const [loading,setLoading]=useState(true);
  const [opening,setOpening]=useState(false);
  const [notice,setNotice]=useState<Notice|null>(null);
  const [editor,setEditor]=useState<{initial:Detail|null}|null>(null);
  const [query,setQuery]=useState("");
  const [status,setStatus]=useState("all");
  const load=useCallback(async()=>{setLoading(true);setNotice(null);try{const [e,s,t,a]=await Promise.all([api<Summary[]>("/staff/exams"),api<Subject[]>("/staff/subjects"),api<ExamTypeOption[]>("/staff/exam-types"),api<ExamSetup>("/staff/exam-setup")]);setExams(e);setSubjects(s);setTypes(t);setSetup(a);}catch(e){setNotice({text:message(e),error:true});}finally{setLoading(false);}},[]);
  useEffect(()=>{
    if(active)void load();
  },[active,load]);
  async function open(id:number){setOpening(true);setNotice(null);try{setEditor({initial:await api<Detail>(`/staff/exams/${id}`)});}catch(e){setNotice({text:message(e),error:true});}finally{setOpening(false);}}
  async function remove(exam:Summary){
    if(opening||loading)return;
    setOpening(true);setNotice(null);
    try{await api(`/staff/exams/${exam.id}?revision=${exam.revision}`,{method:"DELETE"});setExams(items=>items.filter(x=>x.id!==exam.id));setNotice({text:"Exam deleted.",error:false});}
    catch(e){setNotice({text:message(e),error:true});}finally{setOpening(false);}
  }
  if(editor)return <ExamEditor initial={editor.initial} subjects={subjects} types={types} setup={setup} back={()=>{setEditor(null);void load();}}/>;
  const shown=exams.filter(e=>(!categoryFilter||String(e.category_id)===categoryFilter)&&e.title.toLowerCase().includes(query.toLowerCase())&&(status==="all"||(status==="published"&&e.published)||(status==="draft"&&!e.published)));
  return <div><div className="staff-heading"><div><h1>Exams</h1><p className="sub">Create, edit and publish subject-based examinations.</p></div><button className="primary" disabled={loading||opening} onClick={()=>setEditor({initial:null})}>+ Create exam</button></div>
    <NoticeBox notice={notice}/><div className="staff-totals"><div><strong>{exams.length}</strong><span>Total exams</span></div><div><strong>{exams.filter(e=>!e.published).length}</strong><span>Drafts</span></div><div><strong>{exams.filter(e=>e.published).length}</strong><span>Published</span></div></div>
    <section className="section-card"><div className="staff-heading"><h2>Exam catalogue</h2><div className="staff-actions"><input aria-label="Search exams" className="staff-search" placeholder="Search exams" value={query} onChange={e=>setQuery(e.target.value)}/><select aria-label="Exam category" className="staff-search" value={categoryFilter} onChange={e=>setCategoryFilter(e.target.value)}><option value="">All categories</option>{setup.categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select><select aria-label="Exam status" className="staff-search" value={status} onChange={e=>setStatus(e.target.value)}><option value="all">All statuses</option><option value="draft">Draft</option><option value="published">Published</option></select><button className="secondary" disabled={loading||opening} onClick={load}>Refresh</button></div></div>
      {loading?<p role="status">Loading exams…</p>:<ConfigurableTable listId="exams" label="Exams" rows={shown} className="staff-table exam-catalogue" emptyMessage="No matching exams. Create a draft to get started." columns={[
          {id:"title",label:"Exam",defaultWidth:190,render:e=><strong>{e.title}</strong>},
          {id:"actions",label:"Actions",defaultWidth:180,render:e=><div className="staff-actions"><button type="button" className="secondary" disabled={opening||loading} onClick={()=>void open(e.id)} aria-label={(examEditMode(e)==="duplicate"?"View or duplicate exam ":"Edit exam ")+e.title}>{examEditMode(e)==="duplicate"?"View / duplicate":"Edit"}</button><DeleteAction name={e.title} disabled={opening||loading} onConfirm={()=>void remove(e)} detail="The exam’s questions will also be deleted. / પરીક્ષાના પ્રશ્નો પણ કાઢી નાખવામાં આવશે."/></div>},
          {id:"status",label:"Status",render:e=><span className={`exam-pill ${e.published?"submitted":"in_progress"}`}>{e.published?"Published":"Draft"}</span>},
          {id:"category",label:"Category",render:e=>e.category_name??"Uncategorized"},
          {id:"id",label:"ID",render:e=>e.id},
          {id:"description",label:"Description",render:e=>e.description||"—"},
          {id:"sections",label:"Sections",render:e=>e.section_count},
          {id:"sets",label:"Exam sets",render:e=>e.sets?.map(c=>c.title).join(", ")||"—"},
          {id:"access",label:"Access",render:e=>e.exam_type_name},
          {id:"duration",label:"Duration",render:e=><>{e.duration_minutes} min</>},
          {id:"questions",label:"Questions",render:e=><>{e.question_count}</>},
          {id:"marks",label:"Marks",render:e=><>{e.maximum_marks}</>},
          {id:"attempts",label:"Attempts",render:e=><>{e.attempt_count}</>},
        ]}/>}
    </section></div>;
}

type StaffTab = "users"|"subjects"|"exams"|"catalogue"|"sets"|"categories"|"settings"|"payments"|"audit";

export default function StaffDashboard({role,users}:{role:"admin"|"teacher";users?:ReactNode}){
  const [tab,setTab]=useState<StaffTab>(role==="admin"?"users":"exams");
  // Keep visited panels mounted so switching tabs doesn't discard unsaved editor state.
  const [visited,setVisited]=useState<string[]>([tab]);
  function change(next:StaffTab){setTab(next);setVisited(v=>v.includes(next)?v:[...v,next]);}
  return <><nav className="staff-tabs" aria-label="Staff navigation">{role==="admin"&&<button className={tab==="users"?"active":""} onClick={()=>change("users")}>Users</button>}<button className={tab==="subjects"?"active":""} onClick={()=>change("subjects")}>Subjects</button><button className={tab==="exams"?"active":""} onClick={()=>change("exams")}>Exams</button><button className={tab==="categories"?"active":""} onClick={()=>change("categories")}>Exam categories</button><button className={tab==="sets"?"active":""} onClick={()=>change("sets")}>Exam sets</button><button className={tab==="catalogue"?"active":""} onClick={()=>change("catalogue")}>Catalogue</button>{role==="admin"&&<><button className={tab==="settings"?"active":""} onClick={()=>change("settings")}>Settings</button><button className={tab==="payments"?"active":""} onClick={()=>change("payments")}>Payments</button><button className={tab==="audit"?"active":""} onClick={()=>change("audit")}>Audit</button></>}</nav>
    {role==="admin"&&visited.includes("users")&&<div hidden={tab!=="users"}>{users}</div>}
    {role==="admin"&&visited.includes("settings")&&<div hidden={tab!=="settings"}><div className="staff-heading"><h1>Settings</h1></div><SecurityAdmin/><PaymentSettings/></div>}
    {role==="admin"&&visited.includes("payments")&&<div hidden={tab!=="payments"}><PaymentAdmin/></div>}
    {role==="admin"&&visited.includes("audit")&&<div hidden={tab!=="audit"}><AuditAdmin active={tab==="audit"}/></div>}
    {visited.includes("catalogue")&&<div hidden={tab!=="catalogue"}><CatalogueAdmin active={tab==="catalogue"}/></div>}
    {visited.includes("categories")&&<div hidden={tab!=="categories"}><ExamCategoriesAdmin active={tab==="categories"} role={role}/></div>}
    {visited.includes("sets")&&<div hidden={tab!=="sets"}><ExamSetsAdmin active={tab==="sets"}/></div>}
    {visited.includes("subjects")&&<div hidden={tab!=="subjects"}><SubjectDashboard active={tab==="subjects"}/></div>}
    {visited.includes("exams")&&<div hidden={tab!=="exams"}><ExamDashboard active={tab==="exams"}/></div>}
  </>;
}
