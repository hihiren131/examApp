"use client";
import ConfigurableTable from "./ConfigurableTable";
import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";
import DeleteAction from "./DeleteAction";
import type { CatalogueData, PreviousPaper } from "./Catalogue";


export default function CatalogueAdmin({active}:{active:boolean}){
  const [data,setData]=useState<CatalogueData|null>(null);
  const [mode,setMode]=useState<"assign"|"papers">("assign");
  const [paperEdit,setPaperEdit]=useState<number|null>(null);
  const [paperFormOpen,setPaperFormOpen]=useState(false);
  const emptyPaper=()=>({category_id:0,title:"",year:new Date().getFullYear(),source_name:"",source_url:"",published:true});
  const [paper,setPaper]=useState(emptyPaper);
  const [examId,setExamId]=useState<number|null>(null);
  const [categoryId,setCategoryId]=useState<number|null>(null);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState<{text:string;error:boolean}|null>(null);
  async function load(){try{setData(await api<CatalogueData>("/staff/catalogue"));}catch(e){setNotice({text:e instanceof Error?e.message:"Could not load catalogue.",error:true});}}
  useEffect(()=>{if(active)void load();},[active]);
  async function run(fn:()=>Promise<unknown>,success:string,after?:()=>void){if(busy)return;setBusy(true);setNotice(null);try{await fn();after?.();setNotice({text:success,error:false});await load();}catch(e){setNotice({text:e instanceof Error?e.message:"Unable to save.",error:true});}finally{setBusy(false);}}
  function editPaper(p:PreviousPaper|null){setPaperFormOpen(true);setPaperEdit(p?.id??null);setPaper(p?{category_id:p.category_id,title:p.title,year:p.year,source_name:p.source_name,source_url:p.source_url,published:p.published}:emptyPaper());setNotice(null);}
  function closePaper(){if(busy)return;setPaperFormOpen(false);setPaperEdit(null);setPaper(emptyPaper());}
  function savePaper(e:FormEvent){e.preventDefault();void run(()=>api("/staff/catalogue/papers"+(paperEdit?"/"+paperEdit:""),{method:paperEdit?"PUT":"POST",body:JSON.stringify(paper)}),"Previous paper saved.",()=>{setPaperFormOpen(false);setPaperEdit(null);setPaper(emptyPaper());});}
  function saveAssignment(e:FormEvent){
    e.preventDefault();if(examId===null||busy)return;
    const selected=data?.exams.find(x=>x.id===examId);
    if(categoryId===null&&selected?.category_id!=null){
      if(window.confirm(`Remove the category assignment for "${selected.title}"? The exam will remain.\nશ્રેણીનું જોડાણ દૂર કરવું છે? પરીક્ષા યથાવત રહેશે.`)){
        removeAssignment(examId,selected.category_id);
      }
      return;
    }
    void run(()=>api("/staff/catalogue/exams/"+examId,{method:"PUT",body:JSON.stringify({category_id:categoryId})}),"Exam category saved.");
  }
  function removePaper(p:PreviousPaper){
    void run(()=>api(`/staff/catalogue/papers/${p.id}`,{method:"DELETE"}),"Previous paper deleted.",()=>setData(d=>d?{...d,papers:(d.papers??[]).filter(x=>x.id!==p.id)}:d));
  }
  function removeAssignment(exam:number,category:number){
    void run(()=>api(`/staff/catalogue/exams/${exam}?category_id=${category}`,{method:"DELETE"}),"Category assignment removed. The exam was retained.",()=>{
      setData(d=>d?{...d,exams:d.exams.map(e=>e.id===exam?{...e,category_id:null}:e)}:d);
      if(examId===exam)setCategoryId(null);
    });
  }
  return <div><div className="staff-heading"><div><h1>Catalogue management</h1><p className="sub">Assign categories to existing exams and manage previous papers.</p></div><button className="secondary" onClick={load} disabled={busy}>Refresh</button></div>
    <nav className="staff-tabs" aria-label="Catalogue management">{[["assign","Exam assignments"],["papers","Previous papers"]].map(([id,label])=><button key={id} disabled={busy} className={mode===id?"active":""} onClick={()=>{setMode(id as typeof mode);setNotice(null);}}>{label}</button>)}</nav>
    {notice&&<p className={notice.error?"message":"message success"} role={notice.error?"alert":"status"}>{notice.text}</p>}
    {!data?<p role="status">Loading catalogue…</p>:
    mode==="papers"?<div className="catalogue-papers-layout">{!paperFormOpen&&<div className="staff-heading"><h2>Previous papers</h2><button className="primary" disabled={busy} onClick={()=>editPaper(null)}>+ Add Previous Paper</button></div>}{paperFormOpen&&<section className="section-card compact-panel short-editor wide"><div className="staff-heading"><h2>{paperEdit?"Edit previous paper":"Add previous paper"}</h2><button type="button" className="secondary" disabled={busy} onClick={closePaper}>← Previous papers</button></div><form className="compact-form" onSubmit={savePaper}><div className="compact-fields">
      <div><label htmlFor="paper-category">Exam category</label><select id="paper-category" required value={paper.category_id||""} onChange={e=>setPaper({...paper,category_id:Number(e.target.value)})}><option value="">Select category</option>{data.categories.filter(c=>c.active||c.id===paper.category_id).map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
      <div><label htmlFor="paper-title">Paper title</label><input id="paper-title" required maxLength={200} value={paper.title} onChange={e=>setPaper({...paper,title:e.target.value})}/></div>
      <div><label htmlFor="paper-year">Exam year</label><input id="paper-year" type="number" min={1900} max={2100} required value={paper.year} onChange={e=>setPaper({...paper,year:Number(e.target.value)})}/></div>
      <div><label htmlFor="paper-source">Source name</label><input id="paper-source" required maxLength={150} value={paper.source_name} onChange={e=>setPaper({...paper,source_name:e.target.value})}/></div>
      <div className="field-full"><label htmlFor="paper-url">HTTPS paper or source page URL</label><input id="paper-url" type="url" required maxLength={2048} value={paper.source_url} onChange={e=>setPaper({...paper,source_url:e.target.value})}/></div>
      </div><label className="catalogue-category-toggle"><input type="checkbox" checked={paper.published} onChange={e=>setPaper({...paper,published:e.target.checked})}/> Published</label><div className="staff-actions"><button className="primary" disabled={busy}>Save previous paper</button><button type="button" className="secondary" disabled={busy} onClick={closePaper}>Cancel</button></div>
    </form></section>}{!paperFormOpen&&<section className="section-card"><h2>Paper catalogue</h2><ConfigurableTable listId="previous-papers" label="Previous papers" rows={data.papers??[]} className="staff-table" emptyMessage="No previous papers yet." columns={[
          {id:"id",label:"ID",render:p=>p.id},
          {id:"title",label:"Paper",render:p=><strong>{p.title}</strong>},
          {id:"year",label:"Year",render:p=>p.year},
          {id:"category",label:"Category",render:p=>data.categories.find(c=>c.id===p.category_id)?.name??"—"},
          {id:"status",label:"Status",render:p=>p.published?"Published":"Hidden"},
          {id:"source",label:"Source",render:p=>p.source_name},
          {id:"actions",label:"Actions",render:p=><div className="staff-actions"><button className="secondary" disabled={busy} onClick={()=>editPaper(p)}>Edit</button><DeleteAction name={p.title} disabled={busy} onConfirm={()=>removePaper(p)}/></div>}
        ]}/></section>}</div>:
    <section className="section-card"><h2>Categorize an existing exam</h2><form className="compact-form assignment-form" onSubmit={saveAssignment}><div><label htmlFor="cat-exam">Exam</label><select id="cat-exam" required value={examId??""} onChange={e=>{const id=Number(e.target.value)||null;setExamId(id);setCategoryId(data.exams.find(x=>x.id===id)?.category_id??null);}} disabled={busy}><option value="">Select exam</option>{data.exams.map(e=><option key={e.id} value={e.id}>{e.title} ({e.published?"Published":"Draft"})</option>)}</select></div><div><label htmlFor="assign-category">Category</label><select id="assign-category" value={categoryId??""} onChange={e=>setCategoryId(Number(e.target.value)||null)} disabled={busy||examId===null}><option value="">Uncategorized</option>{data.categories.filter(c=>c.active||c.id===categoryId).map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></div><button className="primary" disabled={busy||examId===null}>Save assignment</button></form><ConfigurableTable listId="exam-assignments" label="Exam assignments" rows={data.exams} className="staff-table" columns={[
          {id:"id",label:"ID",render:e=>e.id},
          {id:"exam",label:"Exam",render:e=><>{e.title}</>},
          {id:"category",label:"Category",render:e=><>{data.categories.find(c=>c.id===e.category_id)?.name??"Uncategorized"}</>},
          {id:"actions",label:"Actions",render:e=><><div className="staff-actions"><button className="secondary" disabled={busy} onClick={()=>{setExamId(e.id);setCategoryId(e.category_id);}}>Edit</button>{e.category_id!==null&&<DeleteAction assignment name={e.title} disabled={busy} onConfirm={()=>removeAssignment(e.id,e.category_id!)}/>}</div></>}
        ]}/></section>}
  </div>;
}
