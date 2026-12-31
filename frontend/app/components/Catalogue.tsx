"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import StudentExams from "./StudentExams";
import StudentPaymentHistory from "./StudentPaymentHistory";
import PaymentCheckout from "./PaymentCheckout";
import {SetCard,SetCover,SetPrice} from "./ExamSetCard";

export type Category = {id:number;name:string;description:string;active:boolean};
export type PreviousPaper = {id:number;category_id:number;title:string;year:number;source_name:string;source_url:string;published:boolean};
export type ExamCard = {id:number;title:string;description:string;duration_minutes:number;question_count:number;requires_access:boolean;published:boolean;category_id:number|null;is_sample:boolean;sample_retired:boolean;access_granted?:boolean};
export type Course = {id:number;title:string;description:string;category_id:number;access_type:"free"|"paid";published:boolean;revision:number;exam_ids:number[];price_paise:number|null;sale_price_paise:number|null;tags:string[];highlights:string[];cover_url:string|null};
export type CatalogueTarget = {examId?:number;courseId?:number};
export type CatalogueData = {categories:Category[];exams:ExamCard[];courses:Course[];papers:PreviousPaper[];enrolled_ids?:number[];completed_exam_ids?:number[];in_progress_exam_ids?:number[]};

function errorText(e:unknown){return e instanceof Error?e.message:"Something went wrong. Please retry."}
function useCatalogue(student=false){
  const [data,setData]=useState<CatalogueData|null>(null);
  const [error,setError]=useState("");
  const [paymentEnabled,setPaymentEnabled]=useState(false);
  useEffect(()=>{
    void api<{is_payment_enabled:boolean}>("/payments/settings")
      .then(p=>setPaymentEnabled(p.is_payment_enabled)).catch(()=>setPaymentEnabled(false));
  },[]);
  async function load(){setError("");try{setData(await api<CatalogueData>(student?"/student/catalogue":"/catalogue"));}catch(e){setError(errorText(e));}}
  useEffect(()=>{void load();},[student]);
  return {data,error,load,paymentEnabled};
}

function Access({paid}:{paid:boolean}){return <span className={"catalogue-access "+(paid?"is-paid":"is-free")}>{paid?"Paid":"Free"}</span>}

function ExamTile({exam,onOpen,completed=false,active=false,unlocked=false}:{exam:ExamCard;onOpen:()=>void;completed?:boolean;active?:boolean;unlocked?:boolean}){
  return <article className="catalogue-tile">
    <div className="catalogue-tile-meta"><Access paid={exam.requires_access}/>{active?<span>In progress</span>:completed?<span>Completed</span>:null}</div>
    <h3>{exam.title}</h3>{exam.description&&<p>{exam.description}</p>}
    <div className="catalogue-facts"><span>{exam.question_count} questions</span><span>{exam.duration_minutes} min</span></div>
    <button className="catalogue-outline" onClick={onOpen} disabled={((exam.requires_access&&!unlocked)||exam.sample_retired)&&!active&&!completed}>{active?"Resume exam":completed?"View exam & results":exam.sample_retired?"Previous sample (retired)":exam.requires_access&&!unlocked?"Purchase a set to unlock":exam.is_sample?"Try sample test":"View exam"}</button>
  </article>;
}

function CourseTile({course,data,onOpen}:{course:Course;data:CatalogueData;onOpen:()=>void}){
  const enrolled=data.enrolled_ids?.includes(course.id);
  const completed=course.exam_ids.filter(id=>data.completed_exam_ids?.includes(id)).length;
  return <SetCard course={course} category={data.categories.find(c=>c.id===course.category_id)?.name??""} exams={data.exams} enrolled={enrolled} completed={completed} onOpen={onOpen}/>;
}

function Browse({data,onExam,onCourse}:{data:CatalogueData;onExam:(id:number)=>void;onCourse:(id:number)=>void}){
  const [category,setCategory]=useState<number|null>(null);
  const [query,setQuery]=useState("");
  const [access,setAccess]=useState("all");
  const [view,setView]=useState<"tests"|"papers">("tests");
  const activeIds=new Set(data.categories.map(c=>c.id));
  const text=query.trim().toLowerCase();
  const matches=(o:{title:string;description:string})=>!text||(o.title+" "+o.description).toLowerCase().includes(text);
  const exams=data.exams.filter(e=>!e.sample_retired&&(e.category_id===null||activeIds.has(e.category_id))&&(category===null||e.category_id===category)&&matches(e)&&(access==="all"||e.requires_access===(access==="paid")));
  const courses=data.courses.filter(c=>c.published&&activeIds.has(c.category_id)&&(category===null||c.category_id===category)&&(matches(c)||c.tags?.some(t=>t.toLowerCase().includes(text))||c.highlights?.some(t=>t.toLowerCase().includes(text)))&&(access==="all"||c.access_type===access));
  const papers=(data.papers??[]).filter(p=>(category===null||p.category_id===category)&&(!text||(p.title+" "+p.year+" "+p.source_name).toLowerCase().includes(text)));
  return <section className="catalogue-browse" id="browse">
    <aside className="catalogue-filters"><h2>Exam categories</h2>
      <button className={category===null?"selected":""} onClick={()=>setCategory(null)}>All categories</button>
      {data.categories.map(c=><button key={c.id} className={category===c.id?"selected":""} onClick={()=>setCategory(c.id)}>{c.name}</button>)}
    </aside>
    <div className="catalogue-results">
      <div className="catalogue-browse-heading"><div><h2>{category?data.categories.find(c=>c.id===category)?.name:"Explore preparation"}</h2><p>{category?data.categories.find(c=>c.id===category)?.description:"Prepare for Gujarat government recruitment exams."}</p></div></div>
      <nav className="catalogue-student-nav" aria-label="Offering type"><button aria-pressed={view==="tests"} className={view==="tests"?"active":""} onClick={()=>{setView("tests");setQuery("");}}>Practice tests &amp; sets</button><button aria-pressed={view==="papers"} className={view==="papers"?"active":""} onClick={()=>{setView("papers");setQuery("");}}>Previous papers</button></nav>
      <div className="catalogue-search"><input aria-label="Search catalogue" placeholder={view==="papers"?"Search papers by year or exam":"Search tests and sets"} value={query} onChange={e=>setQuery(e.target.value)}/>{view==="tests"&&<select aria-label="Access type" value={access} onChange={e=>setAccess(e.target.value)}><option value="all">All access</option><option value="free">Free</option><option value="paid">Paid</option></select>}</div>
      {view==="papers"?<section><h3 className="catalogue-section-title">Previous papers</h3><p className="sub">Original exam paper reference links. Opens the external source; papers are not timed mock tests.</p>{papers.length===0?<div className="catalogue-empty">No previous papers match your selection.</div>:data.categories.filter(c=>papers.some(p=>p.category_id===c.id)).map(c=><section key={c.id}><h3 className="catalogue-section-title">{c.name}</h3><div className="catalogue-grid">{papers.filter(p=>p.category_id===c.id).map(p=><article key={p.id} className="catalogue-tile"><div className="catalogue-tile-meta"><span>{p.year}</span><span>Previous paper</span></div><h3>{p.title}</h3><p>{p.source_name}</p><a className="catalogue-outline" href={p.source_url} target="_blank" rel="noopener noreferrer">Open paper source ↗</a></article>)}</div></section>)}</section>:<>
      {courses.length>0&&<><h3 className="catalogue-section-title">Exam sets</h3><div className="catalogue-grid set-grid">{courses.map(c=><CourseTile key={c.id} data={data} course={c} onOpen={()=>onCourse(c.id)}/>)}</div></>}
      {exams.length>0&&<><h3 className="catalogue-section-title">Individual exams</h3><div className="catalogue-grid">{exams.map(e=><ExamTile key={e.id} exam={e} active={data.in_progress_exam_ids?.includes(e.id)} completed={data.completed_exam_ids?.includes(e.id)} onOpen={()=>onExam(e.id)}/>)}</div></>}
      {exams.length===0&&courses.length===0&&<div className="catalogue-empty"><h3>No matching offerings</h3><p>Try a different category or search. New tests appear here when published.</p></div>}</>}
    </div>
  </section>;
}

function CourseDetail({course,data,onBack,onExam,onEnroll,busy,student,error,paymentEnabled,onPaymentSuccess}:{course:Course;data:CatalogueData;onBack:()=>void;onExam:(id:number)=>void;onEnroll:()=>void;busy?:boolean;student?:boolean;error?:string;paymentEnabled?:boolean;onPaymentSuccess?:()=>Promise<void>}){
  const enrolled=data.enrolled_ids?.includes(course.id);
  const exams=course.exam_ids.map(id=>data.exams.find(e=>e.id===id)).filter((e):e is ExamCard=>!!e);
  return <section className="catalogue-detail">
    <button className="catalogue-text" onClick={onBack}>← Back to catalogue</button>
    <div className="catalogue-detail-intro set-detail-intro"><div><SetCover course={course} category={data.categories.find(c=>c.id===course.category_id)?.name??""}/></div><div><Access paid={course.access_type==="paid"}/><h2>{course.title}</h2><p>{course.description}</p><p>{exams.length} {exams.length===1?"exam":"exams"} · {exams.reduce((sum,e)=>sum+e.question_count,0)} questions · {data.categories.find(c=>c.id===course.category_id)?.name}</p>
      {!!course.tags?.length&&<div className="set-tags">{course.tags.map(t=><span key={t}>{t}</span>)}</div>}
      <SetPrice course={course}/>
      {!!course.highlights?.length&&<ul className="set-highlights">{course.highlights.map(h=><li key={h}>{h}</li>)}</ul>}
      {enrolled?<span className="catalogue-access is-free">Enrolled — access unlocked</span>:
        course.access_type==="paid"?
          (paymentEnabled&&course.price_paise!=null?
            (student&&onPaymentSuccess?<PaymentCheckout courseId={course.id} onSuccess={onPaymentSuccess}/>:<button className="catalogue-solid" onClick={onEnroll}>Sign in to purchase</button>):
            <p className="catalogue-note">Online payments are currently unavailable. Free individual exams remain available.</p>):
          <button className="catalogue-solid" disabled={busy} onClick={onEnroll}>{student?(busy?"Enrolling…":"Enroll for free"):"Sign in to enroll"}</button>}
      {error&&<p className="message" role="alert">{error}</p>}
    </div></div>
    <h3 className="catalogue-section-title">Included exams</h3>
    <div className="catalogue-grid">{exams.map(e=><ExamTile key={e.id} exam={e} completed={data.completed_exam_ids?.includes(e.id)} active={data.in_progress_exam_ids?.includes(e.id)} onOpen={()=>onExam(e.id)} unlocked={!!(e.access_granted||enrolled&&course.access_type==="paid")}/>)}</div>
  </section>;
}

export function PublicCatalogue({onLogin,onSignup}:{onLogin:(target?:CatalogueTarget)=>void;onSignup:()=>void}){
  const {data,error,load,paymentEnabled}=useCatalogue();
  const [courseId,setCourseId]=useState<number|null>(null);
  const course=data?.courses.find(c=>c.published&&c.id===courseId);
  return <main className="catalogue-public">
    <header className="catalogue-header"><a className="catalogue-brand" href="/" aria-label="Exam App home"><span className="catalogue-mark">e.</span>exam<span>App</span></a><nav aria-label="Public navigation"><a href="#browse" onClick={()=>setCourseId(null)}>Explore tests</a><button className="catalogue-text" onClick={()=>onLogin()}>Sign in</button><button className="catalogue-solid" onClick={onSignup}>Create account</button></nav></header>
    <div className="catalogue-container">
      {!course&&<section className="catalogue-hero"><div><p className="catalogue-kicker">Gujarat government exam preparation</p><h1>Build confidence.<br/>One test at a time.</h1><p>Explore practice tests, exam sets and previous papers for Gujarat government recruitment.</p><a className="catalogue-solid" href="#browse">Find a practice test</a></div><div className="catalogue-hero-aside"><div><strong>{data?data.exams.filter(e=>!e.sample_retired).length:"—"}</strong><span>Published exams</span></div><div><strong>{data?data.courses.length:"—"}</strong><span>Exam sets</span></div></div></section>}
      {error?<div className="catalogue-empty" role="alert">{error} <button className="catalogue-outline" onClick={load}>Retry</button></div>:!data?<p role="status">Loading catalogue…</p>:course?<CourseDetail course={course} data={data} onBack={()=>setCourseId(null)} onExam={id=>onLogin({examId:id})} onEnroll={()=>onLogin({courseId:course.id})} paymentEnabled={paymentEnabled}/>:<Browse data={data} onExam={id=>onLogin({examId:id})} onCourse={setCourseId}/>}
      <footer className="catalogue-footer"><span>examApp · Exam preparation</span><button className="catalogue-text" onClick={onSignup}>Join as a student</button></footer>
    </div>
  </main>;
}

export function StudentPortal({name,target}:{name:string;target?:CatalogueTarget|null}){
  const {data,error,load,paymentEnabled}=useCatalogue(true);
  const [tab,setTab]=useState<"browse"|"courses"|"exams"|"payments">(target?.examId?"exams":"browse");
  const [courseId,setCourseId]=useState<number|null>(target?.courseId??null);
  const [examId,setExamId]=useState<number|null>(target?.examId??null);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  const course=data?.courses.find(c=>c.published&&c.id===courseId);
  function change(t:typeof tab){setTab(t);setCourseId(null);setExamId(null);setNotice("");void load();}
  function openExam(id:number){setExamId(id);setTab("exams");}
  async function enroll(){if(!course||busy)return;setBusy(true);setNotice("");try{await api("/student/catalogue/courses/"+course.id+"/enroll",{method:"POST"});await load();}catch(e){setNotice(errorText(e));}finally{setBusy(false);}}
  return <div className="student-catalogue">
    <nav className="catalogue-student-nav" aria-label="Student navigation">{[["browse","Browse"],["courses","My exam sets"],["exams","My exams"],["payments","My payments"]].map(([id,label])=><button key={id} aria-current={tab===id?"page":undefined} className={tab===id?"active":""} onClick={()=>change(id as typeof tab)}>{label}</button>)}</nav>
    {tab==="payments"?<StudentPaymentHistory/>:tab==="exams"?<><div className="catalogue-exam-filter">{examId!==null&&<button className="catalogue-text" onClick={()=>setExamId(null)}>← Show all exams</button>}</div><StudentExams key={examId??"all"} filterExamId={examId}/></>:error?<p className="message" role="alert">{error} <button className="catalogue-text" onClick={load}>Retry</button></p>:!data?<p role="status">Loading your workspace…</p>:course?<CourseDetail course={course} data={data} onBack={()=>{setCourseId(null);setNotice("");}} onExam={openExam} onEnroll={enroll} busy={busy} student error={notice} paymentEnabled={paymentEnabled} onPaymentSuccess={load}/>:<>
      <section className="student-welcome"><div><h1>Welcome, {name}</h1><p>Pick up your preparation or discover a new test.</p></div><div className="student-metrics"><div><strong>{data.enrolled_ids?.length??0}</strong><span>Courses enrolled</span></div><div><strong>{data.completed_exam_ids?.length??0}</strong><span>Exams completed</span></div><div><strong>{data.in_progress_exam_ids?.length??0}</strong><span>In progress</span></div></div></section>
      {tab==="browse"?<Browse data={data} onExam={openExam} onCourse={setCourseId}/>:<section><h2>My exam sets</h2>{data.courses.filter(c=>c.published&&data.enrolled_ids?.includes(c.id)).length?<div className="catalogue-grid set-grid">{data.courses.filter(c=>c.published&&data.enrolled_ids?.includes(c.id)).map(c=><CourseTile key={c.id} course={c} data={data} onOpen={setCourseId.bind(null,c.id)}/>)}</div>:<div className="catalogue-empty"><h3>No enrolled courses yet</h3><p>Explore free exam sets to get started.</p><button className="catalogue-solid" onClick={()=>change("browse")}>Browse exam sets</button></div>}</section>}
    </>}
  </div>;
}
