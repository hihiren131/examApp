"use client";
import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { CatalogueData, Category, PreviousPaper } from "./Catalogue";


export default function CatalogueAdmin({active}:{active:boolean}){
  const [data,setData]=useState<CatalogueData|null>(null);
  const [mode,setMode]=useState<"categories"|"assign"|"papers">("categories");
  const [categoryEdit,setCategoryEdit]=useState<Category|null>(null);
  const [name,setName]=useState("");
  const [categoryActive,setCategoryActive]=useState(true);
  const [paperEdit,setPaperEdit]=useState<number|null>(null);
  const emptyPaper=()=>({category_id:0,title:"",year:new Date().getFullYear(),source_name:"",source_url:"",published:true});
  const [paper,setPaper]=useState(emptyPaper);
  const [description,setDescription]=useState("");
  const [examId,setExamId]=useState<number|null>(null);
  const [categoryId,setCategoryId]=useState<number|null>(null);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState<{text:string;error:boolean}|null>(null);
  async function load(){try{setData(await api<CatalogueData>("/admin/catalogue"));}catch(e){setNotice({text:e instanceof Error?e.message:"Could not load catalogue.",error:true});}}
  useEffect(()=>{if(active)void load();},[active]);
  async function run(fn:()=>Promise<unknown>,success:string,after?:()=>void){setBusy(true);setNotice(null);try{await fn();after?.();setNotice({text:success,error:false});await load();}catch(e){setNotice({text:e instanceof Error?e.message:"Unable to save.",error:true});}finally{setBusy(false);}}
  function editCategory(c:Category|null){setCategoryEdit(c);setName(c?.name??"");setCategoryActive(c?.active??true);setDescription(c?.description??"");setNotice(null);}
  function saveCategory(e:FormEvent){e.preventDefault();void run(()=>api("/admin/catalogue/categories"+(categoryEdit?"/"+categoryEdit.id:""),{method:categoryEdit?"PUT":"POST",body:JSON.stringify({name,description,active:categoryActive})}),"Category saved.",()=>editCategory(null));}
  function editPaper(p:PreviousPaper|null){setPaperEdit(p?.id??null);setPaper(p?{category_id:p.category_id,title:p.title,year:p.year,source_name:p.source_name,source_url:p.source_url,published:p.published}:emptyPaper());setNotice(null);}
  function savePaper(e:FormEvent){e.preventDefault();void run(()=>api("/admin/catalogue/papers"+(paperEdit?"/"+paperEdit:""),{method:paperEdit?"PUT":"POST",body:JSON.stringify(paper)}),"Previous paper saved.",()=>editPaper(null));}
  function saveAssignment(e:FormEvent){e.preventDefault();if(examId===null)return;void run(()=>api("/admin/catalogue/exams/"+examId,{method:"PUT",body:JSON.stringify({category_id:categoryId})}),"Exam category saved.");}
  return <div><div className="staff-heading"><div><h1>Catalogue management</h1><p className="sub">Manage exam categories and previous papers.</p></div><button className="secondary" onClick={load} disabled={busy}>Refresh</button></div>
    <nav className="staff-tabs" aria-label="Catalogue management">{[["categories","Categories"],["assign","Exam categories"],["papers","Previous papers"]].map(([id,label])=><button key={id} disabled={busy} className={mode===id?"active":""} onClick={()=>{setMode(id as typeof mode);setNotice(null);}}>{label}</button>)}</nav>
    {notice&&<p className={notice.error?"message":"message success"} role={notice.error?"alert":"status"}>{notice.text}</p>}
    {!data?<p role="status">Loading catalogue…</p>:mode==="categories"?<div className="admin-grid"><section className="section-card"><h2>{categoryEdit?"Edit category":"New category"}</h2><form onSubmit={saveCategory}><label htmlFor="cat-name">Category name</label><input id="cat-name" value={name} onChange={e=>setName(e.target.value)} required maxLength={100} disabled={busy}/><label htmlFor="cat-desc">Description</label><textarea id="cat-desc" value={description} onChange={e=>setDescription(e.target.value)} maxLength={1000} disabled={busy}/><label className="catalogue-category-toggle"><input type="checkbox" checked={categoryActive} onChange={e=>setCategoryActive(e.target.checked)} disabled={busy}/> Visible in catalogue</label><button className="primary" disabled={busy}>Save category</button>{categoryEdit&&<button type="button" className="secondary" onClick={()=>editCategory(null)}>Cancel</button>}</form></section><section className="section-card"><h2>Categories</h2>{data.categories.map(c=><div className="catalogue-admin-row" key={c.id}><div><strong>{c.name}{!c.active?" (Archived)":""}</strong><small>{c.description}</small></div><button className="secondary" onClick={()=>editCategory(c)} disabled={busy}>Edit</button></div>)}</section></div>:
    mode==="papers"?<div className="admin-grid"><section className="section-card"><h2>{paperEdit?"Edit previous paper":"Add previous paper"}</h2><form onSubmit={savePaper}>
      <label htmlFor="paper-category">Exam category</label><select id="paper-category" required value={paper.category_id||""} onChange={e=>setPaper({...paper,category_id:Number(e.target.value)})}><option value="">Select category</option>{data.categories.filter(c=>c.active||c.id===paper.category_id).map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select>
      <label htmlFor="paper-title">Paper title</label><input id="paper-title" required maxLength={200} value={paper.title} onChange={e=>setPaper({...paper,title:e.target.value})}/>
      <label htmlFor="paper-year">Exam year</label><input id="paper-year" type="number" min={1900} max={2100} required value={paper.year} onChange={e=>setPaper({...paper,year:Number(e.target.value)})}/>
      <label htmlFor="paper-source">Source name</label><input id="paper-source" required maxLength={150} value={paper.source_name} onChange={e=>setPaper({...paper,source_name:e.target.value})}/>
      <label htmlFor="paper-url">HTTPS paper or source page URL</label><input id="paper-url" type="url" required maxLength={2048} value={paper.source_url} onChange={e=>setPaper({...paper,source_url:e.target.value})}/>
      <label className="catalogue-category-toggle"><input type="checkbox" checked={paper.published} onChange={e=>setPaper({...paper,published:e.target.checked})}/> Published</label><button className="primary" disabled={busy}>Save previous paper</button>{paperEdit&&<button type="button" className="secondary" onClick={()=>editPaper(null)}>Cancel</button>}
    </form></section><section className="section-card"><h2>Previous papers</h2>{(data.papers??[]).map(p=><div key={p.id} className="catalogue-admin-row"><div><strong>{p.title} ({p.year})</strong><small>{data.categories.find(c=>c.id===p.category_id)?.name} · {p.published?"Published":"Hidden"} · {p.source_name}</small></div><button className="secondary" disabled={busy} onClick={()=>editPaper(p)}>Edit</button></div>)}</section></div>:
    <section className="section-card"><h2>Categorize an existing exam</h2><form onSubmit={saveAssignment}><label htmlFor="cat-exam">Exam</label><select id="cat-exam" required value={examId??""} onChange={e=>{const id=Number(e.target.value)||null;setExamId(id);setCategoryId(data.exams.find(x=>x.id===id)?.category_id??null);}} disabled={busy}><option value="">Select exam</option>{data.exams.map(e=><option key={e.id} value={e.id}>{e.title} ({e.published?"Published":"Draft"})</option>)}</select><label htmlFor="assign-category">Category</label><select id="assign-category" value={categoryId??""} onChange={e=>setCategoryId(Number(e.target.value)||null)} disabled={busy||examId===null}><option value="">Uncategorized</option>{data.categories.filter(c=>c.active||c.id===categoryId).map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select><button className="primary" disabled={busy||examId===null}>Save assignment</button></form><div className="table-scroll"><table><thead><tr><th>Exam</th><th>Category</th></tr></thead><tbody>{data.exams.map(e=><tr key={e.id}><td>{e.title}</td><td>{data.categories.find(c=>c.id===e.category_id)?.name??"Uncategorized"}</td></tr>)}</tbody></table></div></section>}
  </div>;
}
