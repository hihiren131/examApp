"use client";
import ConfigurableTable from "./ConfigurableTable";

import {FormEvent, useEffect, useState} from "react";
import {api} from "@/lib/api";
import DeleteAction from "./DeleteAction";
import type {Category} from "./Catalogue";

const blank = () => ({name:"", description:"", active:true});
const errorText = (e:unknown) => e instanceof Error ? e.message : "Unable to complete this request.";

export default function ExamCategoriesAdmin({active,role}:{active:boolean;role:"admin"|"teacher"}){
  const [categories,setCategories]=useState<Category[]>([]);
  const [editing,setEditing]=useState<Category|null>(null);
  const [formOpen,setFormOpen]=useState(false);
  const [draft,setDraft]=useState(blank);
  const [query,setQuery]=useState("");
  const [status,setStatus]=useState("all");
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState<{text:string;error:boolean}|null>(null);

  async function load(){
    setLoading(true);
    try{setCategories(await api<Category[]>("/staff/exam-categories"));}
    catch(e){setNotice({text:errorText(e),error:true});}
    finally{setLoading(false);}
  }
  useEffect(()=>{if(active)void load();},[active]);

  function edit(c:Category|null){
    setFormOpen(true);
    setEditing(c);
    setDraft(c?{name:c.name,description:c.description,active:c.active}:blank());
    setNotice(null);
  }
  function closeForm(){if(busy)return;setFormOpen(false);setEditing(null);setDraft(blank());setNotice(null);}
  async function save(e:FormEvent){
    e.preventDefault();
    if(busy)return;
    const name=draft.name.trim();
    if(!name){setNotice({text:"Enter an exam category name.",error:true});return;}
    if(editing?.active&&!draft.active&&!window.confirm("Archive this category? Its offerings will be hidden from the public catalogue. Existing records will be retained."))return;
    setBusy(true);setNotice(null);
    try{
      const saved=await api<Category>("/staff/exam-categories"+(editing?"/"+editing.id:""),{
        method:editing?"PUT":"POST",body:JSON.stringify({...draft,name,description:draft.description.trim()})
      });
      setCategories(items=>[...items.filter(c=>c.id!==saved.id),saved].sort((a,b)=>a.name.localeCompare(b.name)));
      setFormOpen(false);setEditing(null);setDraft(blank());
      setNotice({text:editing?"Exam category updated.":"Exam category created.",error:false});
      await load();
    }catch(e){setNotice({text:errorText(e),error:true});}
    finally{setBusy(false);}
  }

  async function remove(c:Category){
    if(busy||loading)return;
    setBusy(true);setNotice(null);
    try{await api(`/staff/exam-categories/${c.id}`,{method:"DELETE"});setCategories(items=>items.filter(x=>x.id!==c.id));setNotice({text:"Exam category deleted.",error:false});}
    catch(e){setNotice({text:errorText(e),error:true});}finally{setBusy(false);}
  }

  const search=query.trim().toLowerCase();
  const shown=categories.filter(c=>(status==="all"||c.active===(status==="active"))&&(c.name+" "+c.description).toLowerCase().includes(search));

  return <div>
    {!formOpen&&<div className="staff-heading"><div><h1>Exam categories</h1><p className="sub">Manage the categories used by individual exams and exam sets.</p></div><div className="staff-actions"><button className="primary" disabled={busy} onClick={()=>edit(null)}>+ Create Category</button><button className="secondary" disabled={busy||loading} onClick={load}>Refresh</button></div></div>}
    <div className="staff-subject-layout">
      {formOpen&&<section className="section-card compact-panel short-editor">
        <div className="staff-heading"><h2>{editing?"Edit category":"Create category"}</h2><button type="button" className="secondary" disabled={busy} onClick={closeForm}>← All categories</button></div>
        <form className="compact-form" onSubmit={save}>
          <div>
          <label htmlFor="category-name">Category name</label>
          <input id="category-name" required maxLength={100} placeholder="e.g. Gujarat High Court" value={draft.name} disabled={busy} onChange={e=>setDraft({...draft,name:e.target.value})}/>
          </div><div><label htmlFor="category-description">Description (optional)</label>
          <textarea id="category-description" rows={2} maxLength={1000} value={draft.description} disabled={busy} onChange={e=>setDraft({...draft,description:e.target.value})}/>
          </div>{role==="admin"?<label className="catalogue-category-toggle"><input type="checkbox" checked={draft.active} disabled={busy} onChange={e=>setDraft({...draft,active:e.target.checked})}/>Visible in catalogue</label>:editing&&<p className="sub">Status: {editing.active?"Active":"Archived"}. Only administrators can change visibility.</p>}
          <div className="staff-actions">
            <button className="primary" disabled={busy}>{busy?"Saving…":editing?"Update category":"Create category"}</button>
            <button type="button" className="secondary" disabled={busy} onClick={closeForm}>Cancel</button>
          </div>
        </form>
        {notice&&<p className={notice.error?"message":"message success"} role={notice.error?"alert":"status"}>{notice.text}</p>}
      </section>}
      {!formOpen&&<section className="section-card">
        <div className="staff-heading"><h2>Category catalogue <span className="count">{categories.filter(c=>c.active).length} active</span></h2></div>
        <div className="staff-actions">
          <input className="staff-search" aria-label="Search categories" placeholder="Search categories" value={query} onChange={e=>setQuery(e.target.value)}/>
          <select className="staff-search" aria-label="Filter category status" value={status} onChange={e=>setStatus(e.target.value)}><option value="all">All statuses</option><option value="active">Active</option><option value="archived">Archived</option></select>
        </div>
        {notice&&<p className={notice.error?"message":"message success"} role={notice.error?"alert":"status"}>{notice.text}</p>}
        {loading?<p role="status">Loading categories…</p>:<ConfigurableTable listId="exam-categories" label="Exam categories" rows={shown} className="staff-table" emptyMessage="No matching categories." columns={[
          {id:"id",label:"ID",render:c=>c.id},
          {id:"name",label:"Category",render:c=><strong>{c.name}</strong>},
          {id:"description",label:"Description",render:c=>c.description||"—"},
          {id:"status",label:"Status",render:c=><><span className={`exam-pill ${c.active?"submitted":"in_progress"}`}>{c.active?"Active":"Archived"}</span></>},
          {id:"actions",label:"Action",render:c=><><div className="staff-actions"><button className="secondary" disabled={busy} onClick={()=>edit(c)} aria-label={"Edit "+c.name}>Edit</button><DeleteAction name={c.name} disabled={busy||loading} onConfirm={()=>void remove(c)}/></div></>}
        ]}/>}
      </section>}
    </div>
  </div>;
}
