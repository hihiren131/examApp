"use client";
import {FormEvent,useEffect,useState} from "react";
import {api} from "@/lib/api";
import ConfigurableTable from "./ConfigurableTable";

type Entry={
  id:number;action:string;entity_type:string;entity_id:string;description:string;
  actor_id:number;actor_label:string;actor_role:string;created_at:string;
};
type Page={entries:Entry[];next_before_id:number|null};
const entities:Record<string,string>={
  user:"User",subject:"Subject",exam:"Exam",exam_category:"Exam category",exam_set:"Exam set",
  previous_paper:"Previous paper",exam_assignment:"Exam assignment",security_settings:"Security settings",
  payment_settings:"Payment settings",payment_order:"Payment order",payment_refund:"Refund",
  payment_dispute:"Dispute",payment_settlement:"Settlement",payment_support:"Payment support",payment_alert:"Financial alert"
};
const title=(s:string)=>s.charAt(0).toUpperCase()+s.slice(1);
const date=(s:string)=>new Date(s).toLocaleString("en-IN",{dateStyle:"medium",timeStyle:"medium"});

export default function AuditAdmin({active}:{active:boolean}){
  const [page,setPage]=useState<Page|null>(null);
  const [error,setError]=useState("");
  const [loading,setLoading]=useState(false);
  const [search,setSearch]=useState("");
  const [action,setAction]=useState("");
  const [entity,setEntity]=useState("");
  const [filters,setFilters]=useState({q:"",action:"",entity_type:""});
  const [cursors,setCursors]=useState<(number|null)[]>([null]);
  const [refresh,setRefresh]=useState(0);
  useEffect(()=>{
    if(!active)return;
    const controller=new AbortController();
    let cancelled=false;
    const params=new URLSearchParams({limit:"50"});
    for(const [key,value] of Object.entries(filters))if(value)params.set(key,value);
    const before=cursors[cursors.length-1];
    if(before!==null)params.set("before_id",String(before));
    setLoading(true);setError("");
    api<Page>("/admin/audit?"+params,{signal:controller.signal})
      .then(result=>{if(!cancelled)setPage(result);})
      .catch(e=>{if(!cancelled)setError(e instanceof Error?e.message:"Unable to load audit entries.");})
      .finally(()=>{if(!cancelled)setLoading(false);});
    return ()=>{cancelled=true;controller.abort();};
  },[active,filters,cursors,refresh]);
  function reset(e?:FormEvent){
    e?.preventDefault();
    setFilters({q:search.trim(),action,entity_type:entity});setCursors([null]);
  }
  return <section>
    <div className="staff-heading"><div><h1>Audit trail</h1><p className="sub">Read-only history of recorded changes. Newest activity first; dates are displayed in your local time zone.</p></div>
      <button type="button" className="secondary" disabled={loading} onClick={()=>{setCursors([null]);setRefresh(n=>n+1);}}>Refresh</button>
    </div>
    <section className="section-card">
      <form className="audit-filters" onSubmit={reset}>
        <label>Search<input maxLength={200} value={search} onChange={e=>setSearch(e.target.value)} placeholder="Description, user or record ID"/></label>
        <label>Action<select value={action} onChange={e=>setAction(e.target.value)}>
          <option value="">All actions</option>{["create","edit","delete","publish","unpublish"].map(a=><option key={a} value={a}>{title(a)}</option>)}
        </select></label>
        <label>Record type<select value={entity} onChange={e=>setEntity(e.target.value)}>
          <option value="">All record types</option>{Object.entries(entities).map(([id,label])=><option key={id} value={id}>{label}</option>)}
        </select></label>
        <button type="submit" className="primary" disabled={loading}>Apply filters</button>
      </form>
      {error&&<p className="message" role="alert">{error}</p>}
      {loading?<p role="status">Loading audit entries…</p>:!error&&page&&<>
        <ConfigurableTable listId="audit-trail" label="Audit trail" rows={page.entries} emptyMessage="No matching audit entries." className="staff-table audit-table" columns={[
          {id:"id",label:"ID",render:r=>r.id},
          {id:"description",label:"Description",render:r=>r.description},
          {id:"actor",label:"User",render:r=><><strong>{r.actor_label}</strong><small>{title(r.actor_role)} · #{r.actor_id}</small></>},
          {id:"date",label:"Date & time",render:r=>date(r.created_at)},
          {id:"action",label:"Action",render:r=>title(r.action)},
          {id:"entity",label:"Record type",defaultHidden:true,render:r=>entities[r.entity_type]??r.entity_type},
          {id:"entity-id",label:"Record ID",defaultHidden:true,render:r=>r.entity_id}
        ]}/>
        <div className="staff-heading audit-pagination"><p className="sub">Page {cursors.length} · {page.entries.length} entries</p><div className="staff-actions">
          <button type="button" className="secondary" disabled={cursors.length===1} onClick={()=>setCursors(c=>c.slice(0,-1))}>← Previous</button>
          <button type="button" className="secondary" disabled={page.next_before_id===null} onClick={()=>setCursors(c=>[...c,page.next_before_id])}>Next →</button>
        </div></div>
      </>}
    </section>
  </section>;
}
