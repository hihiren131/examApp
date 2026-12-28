"use client";
import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { CatalogueData, Category, Course } from "./Catalogue";

type Draft = Pick<Course,"title"|"description"|"category_id"|"access_type"|"revision"|"exam_ids">;
const emptyCourse = ():Draft=>({title:"",description:"",category_id:0,access_type:"free",revision:0,exam_ids:[]});

export default function CatalogueAdmin({active}:{active:boolean}){
  const [data,setData]=useState<CatalogueData|null>(null);
  const [mode,setMode]=useState<"categories"|"assign"|"courses">("categories");
  const [categoryEdit,setCategoryEdit]=useState<Category|null>(null);
  const [name,setName]=useState("");
  const [description,setDescription]=useState("");
  const [examId,setExamId]=useState<number|null>(null);
  const [categoryId,setCategoryId]=useState<number|null>(null);
  const [courseId,setCourseId]=useState<number|null>(null);
  const [draft,setDraft]=useState<Draft>(emptyCourse);
  const [search,setSearch]=useState("");
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState<{text:string;error:boolean}|null>(null);
  async function load(){try{setData(await api<CatalogueData>("/admin/catalogue"));}catch(e){setNotice({text:e instanceof Error?e.message:"Could not load catalogue.",error:true});}}
  useEffect(()=>{if(active)void load();},[active]);
  async function run(fn:()=>Promise<unknown>,success:string,after?:()=>void){setBusy(true);setNotice(null);try{await fn();after?.();setNotice({text:success,error:false});await load();}catch(e){setNotice({text:e instanceof Error?e.message:"Unable to save.",error:true});}finally{setBusy(false);}}
  function editCategory(c:Category|null){setCategoryEdit(c);setName(c?.name??"");setDescription(c?.description??"");setNotice(null);}
  function editCourse(c:Course|null){setCourseId(c?.id??null);setDraft(c?{title:c.title,description:c.description,category_id:c.category_id,access_type:c.access_type,revision:c.revision,exam_ids:[...c.exam_ids]}:emptyCourse());setSearch("");setNotice(null);}
  function saveCategory(e:FormEvent){e.preventDefault();void run(()=>api("/admin/catalogue/categories"+(categoryEdit?"/"+categoryEdit.id:""),{method:categoryEdit?"PUT":"POST",body:JSON.stringify({name,description})}),"Category saved.",()=>editCategory(null));}
  function saveAssignment(e:FormEvent){e.preventDefault();if(examId===null)return;void run(()=>api("/admin/catalogue/exams/"+examId,{method:"PUT",body:JSON.stringify({category_id:categoryId})}),"Exam category saved.");}
  function saveCourse(published:boolean){
    if(!draft.title.trim()||!draft.category_id){setNotice({text:"Enter a title and select a category.",error:true});return;}
    void run(()=>api("/admin/catalogue/courses"+(courseId?"/"+courseId:""),{method:courseId?"PUT":"POST",body:JSON.stringify({...draft,published})}),published?"Course published.":"Draft saved.",()=>editCourse(null));
  }
  const locked=!!data?.courses.find(c=>c.id===courseId)?.published;
  const showExam=(id:number)=>data?.exams.find(e=>e.id===id);
  return <div><div className="staff-heading"><div><h1>Catalogue management</h1><p className="sub">Organize public exams and build test series. Paid access stays locked until purchasing is implemented.</p></div><button className="secondary" onClick={load} disabled={busy}>Refresh</button></div>
    <nav className="staff-tabs" aria-label="Catalogue management">{[["categories","Categories"],["assign","Exam categories"],["courses","Test series"]].map(([id,label])=><button key={id} disabled={busy} className={mode===id?"active":""} onClick={()=>{setMode(id as typeof mode);setNotice(null);}}>{label}</button>)}</nav>
    {notice&&<p className={notice.error?"message":"message success"} role={notice.error?"alert":"status"}>{notice.text}</p>}
    {!data?<p role="status">Loading catalogue…</p>:mode==="categories"?<div className="admin-grid"><section className="section-card"><h2>{categoryEdit?"Edit category":"New category"}</h2><form onSubmit={saveCategory}><label htmlFor="cat-name">Category name</label><input id="cat-name" value={name} onChange={e=>setName(e.target.value)} required maxLength={100} disabled={busy}/><label htmlFor="cat-desc">Description</label><textarea id="cat-desc" value={description} onChange={e=>setDescription(e.target.value)} maxLength={1000} disabled={busy}/><button className="primary" disabled={busy}>Save category</button>{categoryEdit&&<button type="button" className="secondary" onClick={()=>editCategory(null)}>Cancel</button>}</form></section><section className="section-card"><h2>Categories</h2>{data.categories.map(c=><div className="catalogue-admin-row" key={c.id}><div><strong>{c.name}</strong><small>{c.description}</small></div><button className="secondary" onClick={()=>editCategory(c)} disabled={busy}>Edit</button></div>)}</section></div>:
    mode==="assign"?<section className="section-card"><h2>Categorize an existing exam</h2><form onSubmit={saveAssignment}><label htmlFor="cat-exam">Exam</label><select id="cat-exam" required value={examId??""} onChange={e=>{const id=Number(e.target.value)||null;setExamId(id);setCategoryId(data.exams.find(x=>x.id===id)?.category_id??null);}} disabled={busy}><option value="">Select exam</option>{data.exams.map(e=><option key={e.id} value={e.id}>{e.title} ({e.published?"Published":"Draft"})</option>)}</select><label htmlFor="assign-category">Category</label><select id="assign-category" value={categoryId??""} onChange={e=>setCategoryId(Number(e.target.value)||null)} disabled={busy||examId===null}><option value="">Uncategorized</option>{data.categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select><button className="primary" disabled={busy||examId===null}>Save assignment</button></form><div className="table-scroll"><table><thead><tr><th>Exam</th><th>Category</th></tr></thead><tbody>{data.exams.map(e=><tr key={e.id}><td>{e.title}</td><td>{data.categories.find(c=>c.id===e.category_id)?.name??"Uncategorized"}</td></tr>)}</tbody></table></div></section>:
    <div className="catalogue-admin-courses"><section className="section-card"><div className="staff-heading"><h2>Test series</h2><button className="secondary" disabled={busy} onClick={()=>editCourse(null)}>+ New</button></div>{data.courses.length===0&&<p className="sub">No test series yet.</p>}{data.courses.map(c=><div className="catalogue-admin-row" key={c.id}><div><strong>{c.title}</strong><small>{c.published?"Published":"Draft"} · {c.access_type} · {c.exam_ids.length} exams</small></div><button className="secondary" disabled={busy} onClick={()=>editCourse(c)}>{c.published?"View":"Edit"}</button></div>)}</section>
    <section className="section-card"><h2>{locked?"Published test series":courseId?"Edit test series":"Create test series"}</h2>{locked&&<p className="sub">Published series are locked to preserve student access. Create a new series to change its contents.</p>}
    <form onSubmit={e=>{e.preventDefault();saveCourse(false);}}>
      <label htmlFor="course-title">Title</label><input id="course-title" required maxLength={200} value={draft.title} disabled={busy||locked} onChange={e=>setDraft({...draft,title:e.target.value})}/>
      <label htmlFor="course-description">Description</label><textarea id="course-description" maxLength={3000} disabled={busy||locked} value={draft.description} onChange={e=>setDraft({...draft,description:e.target.value})}/>
      <div className="catalogue-admin-fields"><div><label htmlFor="course-category">Category</label><select id="course-category" required value={draft.category_id||""} disabled={busy||locked} onChange={e=>setDraft({...draft,category_id:Number(e.target.value)})}><option value="">Select category</option>{data.categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></div><div><label htmlFor="course-access">Access type</label><select id="course-access" disabled={busy||locked} value={draft.access_type} onChange={e=>setDraft({...draft,access_type:e.target.value as Draft["access_type"]})}><option value="free">Free</option><option value="paid">Paid — access pending</option></select></div></div>
      <h3>Included exams ({draft.exam_ids.length})</h3>
      {draft.exam_ids.length>0&&<div className="catalogue-ordered">{draft.exam_ids.map((id,i)=><div key={id} className="catalogue-admin-row"><div>{i+1}. {showExam(id)?.title??"Unavailable exam"}</div>{!locked&&<div className="staff-actions"><button type="button" className="secondary" aria-label={"Move exam "+(i+1)+" up"} disabled={busy||i===0} onClick={()=>{const ids=[...draft.exam_ids];[ids[i-1],ids[i]]=[ids[i],ids[i-1]];setDraft({...draft,exam_ids:ids});}}>↑</button><button type="button" className="secondary" aria-label={"Remove exam "+(i+1)} disabled={busy} onClick={()=>setDraft({...draft,exam_ids:draft.exam_ids.filter(x=>x!==id)})}>Remove</button></div>}</div>)}</div>}
      {!locked&&<><label htmlFor="course-search">Find exams to add</label><input id="course-search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search published exams" disabled={busy}/><div className="catalogue-available">{data.exams.filter(e=>!draft.exam_ids.includes(e.id)&&e.title.toLowerCase().includes(search.toLowerCase())&&e.published).map(e=><div className="catalogue-admin-row" key={e.id}><div><strong>{e.title}</strong><small>{e.requires_access?"Paid":"Free"}</small></div><button type="button" className="secondary" disabled={busy||draft.exam_ids.length>=100||(draft.access_type==="free"&&e.requires_access)} onClick={()=>setDraft({...draft,exam_ids:[...draft.exam_ids,e.id]})}>Add</button></div>)}</div><div className="staff-actions"><button type="submit" className="secondary" disabled={busy}>Save draft</button><button type="button" className="primary" disabled={busy||!draft.exam_ids.length} onClick={()=>saveCourse(true)}>Publish test series</button></div></>}
    </form></section></div>}
  </div>;
}
