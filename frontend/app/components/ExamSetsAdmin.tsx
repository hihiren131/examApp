"use client";

import {useEffect, useState} from "react";
import {api} from "@/lib/api";
import type {Category, Course, ExamCard} from "./Catalogue";

type SetData = {categories:Category[];exams:ExamCard[];courses:Course[]};
type Draft = Pick<Course,"title"|"description"|"category_id"|"access_type"|"revision"|"exam_ids">;
const blank = ():Draft=>({title:"",description:"",category_id:0,access_type:"free",revision:0,exam_ids:[]});

export default function ExamSetsAdmin({active}:{active:boolean}){
  const [data,setData]=useState<SetData|null>(null);
  const [id,setId]=useState<number|null>(null);
  const [draft,setDraft]=useState<Draft>(blank);
  const [search,setSearch]=useState("");
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState<{text:string;error:boolean}|null>(null);
  async function load(){try{setData(await api<SetData>("/staff/exam-sets"));}catch(e){setNotice({text:e instanceof Error?e.message:"Unable to load exam sets.",error:true});}}
  useEffect(()=>{if(active)void load();},[active]);
  function edit(c:Course|null){setId(c?.id??null);setDraft(c?{title:c.title,description:c.description,category_id:c.category_id,access_type:c.access_type,revision:c.revision,exam_ids:[...c.exam_ids]}:blank());setSearch("");setNotice(null);}
  const locked=!!data?.courses.find(c=>c.id===id)?.published;
  const exam=(eid:number)=>data?.exams.find(e=>e.id===eid);
  function compatible(e:ExamCard|undefined,category=draft.category_id,access=draft.access_type){return !!e&&e.category_id===category&&!e.sample_retired&&(access==="paid"||!e.requires_access);}
  function changeCriteria(category_id:number,access_type:Draft["access_type"]){
    const ids=draft.exam_ids.filter(eid=>compatible(exam(eid),category_id,access_type));
    if(ids.length!==draft.exam_ids.length&&!window.confirm("Remove exams that do not match the new category or access type?"))return;
    setDraft({...draft,category_id,access_type,exam_ids:ids});
  }
  function move(i:number,delta:number){const ids=[...draft.exam_ids];[ids[i],ids[i+delta]]=[ids[i+delta],ids[i]];setDraft({...draft,exam_ids:ids});}
  async function save(published:boolean){
    if(!draft.title.trim()||!draft.category_id){setNotice({text:"Enter a set title and select an exam category.",error:true});return;}
    if(draft.exam_ids.some(eid=>!compatible(exam(eid)))){setNotice({text:"Remove incompatible exams before saving.",error:true});return;}
    if(published&&(!draft.exam_ids.length||draft.exam_ids.some(eid=>!exam(eid)?.published))){setNotice({text:"Publish every included exam before publishing the set.",error:true});return;}
    if(published&&!window.confirm("Publish this exam set? Its membership will be locked to preserve student access."))return;
    setBusy(true);setNotice(null);
    try{await api("/staff/exam-sets"+(id?"/"+id:""),{method:id?"PUT":"POST",body:JSON.stringify({...draft,published})});edit(null);setNotice({text:published?"Exam set published.":"Exam set draft saved.",error:false});await load();}
    catch(e){setNotice({text:e instanceof Error?e.message:"Unable to save exam set.",error:true});}finally{setBusy(false);}
  }
  return <div><div className="staff-heading"><div><h1>Exam sets</h1><p className="sub">Group exams by category into free or paid sets. Add up to 100 exams per set.</p></div><button className="secondary" disabled={busy} onClick={load}>Refresh</button></div>
    {notice&&<p className={notice.error?"message":"message success"} role={notice.error?"alert":"status"}>{notice.text}</p>}
    {!data?<p role="status">Loading exam sets…</p>:<div className="catalogue-admin-courses">
      <section className="section-card"><div className="staff-heading"><h2>All exam sets</h2><button className="secondary" disabled={busy} onClick={()=>edit(null)}>+ New set</button></div>
        {!data.courses.length&&<p className="sub">No exam sets yet. Create your first set.</p>}
        {data.courses.map(c=><div className="catalogue-admin-row" key={c.id}><div><strong>{c.title}</strong><small>{data.categories.find(x=>x.id===c.category_id)?.name} · {c.access_type==="free"?"Free":"Paid"} · {c.exam_ids.length} exams · {c.published?"Published":"Draft"}</small></div><button className="secondary" disabled={busy} onClick={()=>edit(c)}>{c.published?"View":"Edit"}</button></div>)}
      </section>
      <section className="section-card"><h2>{locked?"Published exam set":id?"Edit exam set":"Create exam set"}</h2>
        {locked&&<p className="sub">Published sets are locked to preserve student access. Create a new set to change its contents.</p>}
        <form onSubmit={e=>{e.preventDefault();void save(false);}}>
          <label htmlFor="set-title">Set name</label><input id="set-title" required maxLength={200} placeholder="e.g. GPSC Set 1" value={draft.title} disabled={busy||locked} onChange={e=>setDraft({...draft,title:e.target.value})}/>
          <div className="catalogue-admin-fields">
            <div><label htmlFor="set-category">Exam category</label><select id="set-category" required value={draft.category_id||""} disabled={busy||locked} onChange={e=>changeCriteria(Number(e.target.value),draft.access_type)}><option value="">Select category</option>{data.categories.filter(c=>c.active||c.id===draft.category_id).map(c=><option key={c.id} value={c.id} disabled={!c.active}>{c.name}{!c.active?" (Archived)":""}</option>)}</select></div>
            <div><label htmlFor="set-access">Access type</label><select id="set-access" disabled={busy||locked} value={draft.access_type} onChange={e=>changeCriteria(draft.category_id,e.target.value as Draft["access_type"])}><option value="free">Free</option><option value="paid">Paid</option></select></div>
          </div><p className="sub">{draft.access_type==="free"?"Free sets can contain only free exams.":"Paid sets can include free previews and paid exams. Purchasing is not enabled yet."}</p>
          <label htmlFor="set-desc">Description (optional)</label><textarea id="set-desc" maxLength={3000} disabled={busy||locked} value={draft.description} onChange={e=>setDraft({...draft,description:e.target.value})}/>
          <h3>Included exams ({draft.exam_ids.length}/100)</h3>
          {draft.exam_ids.map((eid,i)=><div className="catalogue-admin-row" key={eid}><div><strong>{i+1}. {exam(eid)?.title??"Unavailable exam"}</strong><small>{exam(eid)?.requires_access?"Paid":"Free"} · {exam(eid)?.published?"Published":"Draft"}</small></div>{!locked&&<div className="staff-actions"><button type="button" className="secondary" aria-label={"Move exam "+(i+1)+" up"} disabled={busy||i===0} onClick={()=>move(i,-1)}>↑</button><button type="button" className="secondary" aria-label={"Move exam "+(i+1)+" down"} disabled={busy||i===draft.exam_ids.length-1} onClick={()=>move(i,1)}>↓</button><button type="button" className="secondary" disabled={busy} onClick={()=>setDraft({...draft,exam_ids:draft.exam_ids.filter(x=>x!==eid)})}>Remove</button></div>}</div>)}
          {!locked&&<><label htmlFor="set-search">Find exams to add</label><input id="set-search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search exams in selected category" disabled={busy||!draft.category_id}/>
            <div className="catalogue-available">{data.exams.filter(e=>compatible(e)&&!draft.exam_ids.includes(e.id)&&e.title.toLowerCase().includes(search.toLowerCase())).map(e=><div className="catalogue-admin-row" key={e.id}><div><strong>{e.title}</strong><small>{e.requires_access?"Paid":"Free"} · {e.published?"Published":"Draft"}</small></div><button type="button" className="secondary" disabled={busy||draft.exam_ids.length>=100} onClick={()=>setDraft({...draft,exam_ids:[...draft.exam_ids,e.id]})}>Add</button></div>)}</div>
            <div className="staff-actions"><button type="submit" className="secondary" disabled={busy}>Save draft</button><button type="button" className="primary" disabled={busy||!draft.exam_ids.length||draft.exam_ids.some(eid=>!exam(eid)?.published)} onClick={()=>void save(true)}>Publish set</button></div>
          </>}
        </form>
      </section>
    </div>}
  </div>;
}
