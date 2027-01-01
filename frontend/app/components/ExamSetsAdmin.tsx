"use client";
import ConfigurableTable from "./ConfigurableTable";

import {useEffect, useState} from "react";
import {api} from "@/lib/api";
import DeleteAction from "./DeleteAction";
import type {Category, Course, ExamCard} from "./Catalogue";
import {SetCard} from "./ExamSetCard";
import {categoryExams,compatibleExam,toggleExam,MAX_SET_EXAMS} from "@/lib/examSetSelection";

type SetData = {categories:Category[];exams:ExamCard[];courses:Course[]};
type Draft = Pick<Course,"title"|"description"|"category_id"|"access_type"|"revision"|"exam_ids"|"cover_url"> & {
  price:string; sale:string; tagsText:string; highlightsText:string; coverData:string|null; coverMime:string|null; removeCover:boolean;
};
const blank = ():Draft=>({title:"",description:"",category_id:0,access_type:"free",revision:0,exam_ids:[],cover_url:null,price:"",sale:"",tagsText:"",highlightsText:"",coverData:null,coverMime:null,removeCover:false});
const rupees=(paise:number|null|undefined)=>paise==null?"":String(paise/100);
const paise=(input:string)=>input.trim()===""?null:/^\d+(\.\d{1,2})?$/.test(input.trim())?Math.round(Number(input)*100):NaN;
const items=(s:string,separator:string)=>s.split(separator).map(v=>v.trim()).filter(Boolean);

export default function ExamSetsAdmin({active}:{active:boolean}){
  const [data,setData]=useState<SetData|null>(null);
  const [id,setId]=useState<number|null>(null);
  const [editorOpen,setEditorOpen]=useState(false);
  const [draft,setDraft]=useState<Draft>(blank);
  const [search,setSearch]=useState("");
  const [view,setView]=useState<"details"|"promotion">("details");
  const [busy,setBusy]=useState(false);
  const [reading,setReading]=useState(false);
  const [notice,setNotice]=useState<{text:string;error:boolean}|null>(null);
  async function load(){try{setData(await api<SetData>("/staff/exam-sets"));}catch(e){setNotice({text:e instanceof Error?e.message:"Unable to load exam sets.",error:true});}}
  useEffect(()=>{if(active)void load();},[active]);
  function edit(c:Course|null){
    setEditorOpen(true);setView(c?.published?"promotion":"details");
    setId(c?.id??null);setDraft(c?{...blank(),title:c.title,description:c.description,category_id:c.category_id,access_type:c.access_type,revision:c.revision,exam_ids:[...c.exam_ids],cover_url:c.cover_url??null,price:rupees(c.price_paise),sale:rupees(c.sale_price_paise),tagsText:(c.tags??[]).join(", "),highlightsText:(c.highlights??[]).join("\n")}:blank());setSearch("");setNotice(null);
  }
  function closeEditor(){if(busy||reading)return;setEditorOpen(false);setId(null);setDraft(blank());setSearch("");}
  const locked=!!data?.courses.find(c=>c.id===id)?.published;
  const disabled=busy||reading;
  const exam=(eid:number)=>data?.exams.find(e=>e.id===eid);
  const category=data?.categories.find(c=>c.id===draft.category_id)?.name??"";
  const preview:Course={id:id??0,title:draft.title,description:draft.description,category_id:draft.category_id,access_type:draft.access_type,published:locked,revision:draft.revision,exam_ids:draft.exam_ids,
    price_paise:draft.access_type==="paid"&&Number.isFinite(paise(draft.price))&&Number(paise(draft.price))>0?paise(draft.price):null,
    sale_price_paise:draft.access_type==="paid"&&Number.isFinite(paise(draft.sale))&&Number(paise(draft.sale))>0&&Number(paise(draft.sale))<Number(paise(draft.price))?paise(draft.sale):null,
    tags:items(draft.tagsText,",").slice(0,4),highlights:items(draft.highlightsText,"\n").slice(0,5),cover_url:draft.removeCover?null:draft.coverData?"data:"+draft.coverMime+";base64,"+draft.coverData:draft.cover_url};
  function compatible(e:ExamCard|undefined,category=draft.category_id,access=draft.access_type){return compatibleExam(e,category,access);}
  function changeCriteria(category_id:number,access_type:Draft["access_type"]){
    const ids=draft.exam_ids.filter(eid=>compatible(exam(eid),category_id,access_type));
    if(ids.length!==draft.exam_ids.length&&!window.confirm("Remove exams that do not match the new category or access type?"))return;
    setSearch("");setDraft({...draft,category_id,access_type,exam_ids:ids,...(access_type==="free"?{price:"",sale:""}:{})});
  }
  function move(i:number,delta:number){const ids=[...draft.exam_ids];[ids[i],ids[i+delta]]=[ids[i+delta],ids[i]];setDraft({...draft,exam_ids:ids});}
  async function chooseCover(file:File|undefined){
    if(!file)return;
    if(!["image/jpeg","image/png","image/webp"].includes(file.type)||file.size>2*1024*1024){setNotice({text:"Choose a JPG, PNG or WebP image up to 2 MB.",error:true});return;}
    setReading(true);setNotice(null);
    try{
      const encoded=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(",")[1]);reader.onerror=reject;reader.readAsDataURL(file);});
      setDraft(d=>({...d,coverData:encoded,coverMime:file.type,removeCover:false,cover_url:null}));
    }catch{setNotice({text:"Unable to read the image.",error:true});}finally{setReading(false);}
  }
  function closeEditorAfterSave(){setEditorOpen(false);setId(null);setDraft(blank());setSearch("");}
  async function save(published:boolean){
    if(disabled)return;
    const fail=(text:string,tab?:"details"|"promotion")=>{if(tab)setView(tab);setNotice({text,error:true});};
    if(!draft.title.trim()||!draft.category_id){fail("Enter a set title and select an exam category.","details");return;}
    const price=draft.access_type==="paid"?paise(draft.price):null;
    const sale=draft.access_type==="paid"?paise(draft.sale):null;
    if(price!==null&&(!Number.isInteger(price)||price<=0||price>10000000)){fail("Enter a valid original price from ₹0.01 to ₹100,000 (up to two decimal places).","promotion");return;}
    if(sale!==null&&(!Number.isInteger(sale)||sale<=0||price===null||sale>=price)){fail("Discounted price must be greater than zero and lower than the original price.","promotion");return;}
    const tags=items(draft.tagsText,",");const highlights=items(draft.highlightsText,"\n");
    if(tags.length>4||tags.some(t=>t.length>24)||new Set(tags.map(t=>t.toLowerCase())).size!==tags.length){fail("Enter up to four unique tags, maximum 24 characters each.","promotion");return;}
    if(highlights.length>5||highlights.some(h=>h.length>80)||new Set(highlights.map(h=>h.toLowerCase())).size!==highlights.length){fail("Enter up to five unique highlights, maximum 80 characters each.","promotion");return;}
    if(!locked&&draft.exam_ids.some(eid=>!compatible(exam(eid)))){fail("Remove incompatible exams before saving.","details");return;}
    if(!locked&&published&&(!draft.exam_ids.length||draft.exam_ids.some(eid=>!exam(eid)?.published))){fail("Publish every included exam before publishing the set.","details");return;}
    if(!locked&&published&&!window.confirm("Publish this exam set? Its membership will be locked to preserve student access."))return;
    const presentation={description:draft.description,price_paise:price,sale_price_paise:sale,tags,highlights,cover_base64:draft.coverData,remove_cover:draft.removeCover,revision:draft.revision};
    setBusy(true);setNotice(null);
    try{
      await api("/staff/exam-sets"+(id?"/"+id:"")+(locked?"/presentation":""),{method:id?"PUT":"POST",body:JSON.stringify(locked?presentation:{...presentation,title:draft.title,category_id:draft.category_id,access_type:draft.access_type,exam_ids:draft.exam_ids,published})});
      closeEditorAfterSave();setNotice({text:locked?"Exam set presentation updated.":published?"Exam set published.":"Exam set draft saved.",error:false});await load();
    }catch(e){fail(e instanceof Error?e.message:"Unable to save exam set.");}finally{setBusy(false);}
  }
  async function remove(c:Course){
    if(disabled)return;
    setBusy(true);setNotice(null);
    try{await api(`/staff/exam-sets/${c.id}?revision=${c.revision}`,{method:"DELETE"});setData(d=>d?{...d,courses:d.courses.filter(x=>x.id!==c.id)}:d);setNotice({text:"Exam set deleted. Its individual exams were retained.",error:false});}
    catch(e){setNotice({text:e instanceof Error?e.message:"Unable to delete exam set.",error:true});}finally{setBusy(false);}
  }
  const available=categoryExams(data?.exams??[],draft.category_id,search);
  return <div>{!editorOpen&&<div className="staff-heading"><div><h1>Exam sets</h1><p className="sub">Create free or paid sets, organize included exams and customize the catalogue card.</p></div><div className="staff-actions"><button className="primary" disabled={disabled||!data} onClick={()=>edit(null)}>+ Create Exam Set</button><button className="secondary" disabled={disabled} onClick={load}>Refresh</button></div></div>}
    {!editorOpen&&notice&&<p className={notice.error?"message":"message success"} role={notice.error?"alert":"status"}>{notice.text}</p>}
    {!data?<p role="status">Loading exam sets…</p>:<div className="catalogue-admin-courses set-admin-list-first">
      {!editorOpen?<div className="set-admin-sidebar">
        <section className="section-card"><div className="staff-heading"><h2>All exam sets</h2></div>
          <ConfigurableTable listId="exam-sets" label="Exam sets" rows={data.courses} className="staff-table" emptyMessage="No exam sets yet. Create your first set." columns={[
          {id:"id",label:"ID",render:c=>c.id},
          {id:"title",label:"Exam set",render:c=><strong>{c.title}</strong>},
          {id:"description",label:"Description",render:c=>c.description||"—"},
          {id:"category",label:"Category",render:c=>data.categories.find(x=>x.id===c.category_id)?.name??"—"},
          {id:"access",label:"Access",render:c=>c.access_type==="free"?"Free":"Paid"},
          {id:"exams",label:"Exams",render:c=>c.exam_ids.length},
          {id:"price",label:"Price (₹)",render:c=>c.price_paise==null?"—":(c.price_paise/100).toFixed(2)},
          {id:"sale-price",label:"Sale price (₹)",render:c=>c.sale_price_paise==null?"—":(c.sale_price_paise/100).toFixed(2)},
          {id:"tags",label:"Tags",render:c=>c.tags?.join(", ")||"—"},
          {id:"status",label:"Status",render:c=>c.published?"Published":"Draft"},
          {id:"actions",label:"Actions",render:c=><div className="staff-actions"><button className="secondary" disabled={disabled} onClick={()=>edit(c)}>Edit</button><DeleteAction name={c.title} disabled={disabled} onConfirm={()=>void remove(c)} detail="Individual exams will remain. / વ્યક્તિગત પરીક્ષાઓ યથાવત રહેશે."/></div>}
        ]}/>
        </section>
      </div>:<div className="set-admin-editor-page compact-editor">
        <div className="editor-header"><button type="button" className="exam-link" disabled={disabled} onClick={closeEditor}>← All exam sets</button>
          <div className="staff-heading"><div><h1>{locked?"Edit published set":id?"Edit exam set":"Create exam set"}</h1><p className="sub">{locked?"Published · membership locked":"Draft · visible to students only after publishing"}</p></div>
            <div className="staff-actions">
              <button type="submit" form="exam-set-editor" className={locked?"primary":"secondary"} disabled={disabled}>{locked?"Save presentation":"Save draft"}</button>
              {!locked&&<button type="button" className="primary" disabled={disabled} onClick={()=>void save(true)}>Publish set</button>}
            </div>
          </div>
          <nav className="editor-tabs" aria-label="Exam set editor"><button type="button" aria-pressed={view==="details"} onClick={()=>setView("details")}>Details &amp; exams <span>{draft.exam_ids.length}</span></button><button type="button" aria-pressed={view==="promotion"} onClick={()=>setView("promotion")}>Promotion &amp; pricing</button></nav>
          {notice&&<p className={notice.error?"message":"message success"} role={notice.error?"alert":"status"}>{notice.text}</p>}
        </div>
        <form id="exam-set-editor" className="compact-form" noValidate onSubmit={e=>{e.preventDefault();void save(false);}}>
          <section className="section-card compact-panel" hidden={view!=="details"}>
            <div className="compact-fields set-details-fields">
              <div><label htmlFor="set-title">Set name</label><input id="set-title" required maxLength={200} placeholder="e.g. GPSC Set 1" value={draft.title} disabled={disabled||locked} onChange={e=>setDraft({...draft,title:e.target.value})}/></div>
              <div><label htmlFor="set-category">Exam category</label><select id="set-category" required value={draft.category_id||""} disabled={disabled||locked} onChange={e=>changeCriteria(Number(e.target.value),draft.access_type)}><option value="">Select category</option>{data.categories.filter(c=>c.active||c.id===draft.category_id).map(c=><option key={c.id} value={c.id} disabled={!c.active}>{c.name}{!c.active?" (Archived)":""}</option>)}</select></div>
              <div><label htmlFor="set-access">Access type</label><select id="set-access" disabled={disabled||locked} value={draft.access_type} onChange={e=>changeCriteria(draft.category_id,e.target.value as Draft["access_type"])}><option value="free">Free</option><option value="paid">Paid</option></select></div>
            </div>
            <div className={locked?"set-selection locked":"set-selection"}>
              {!locked&&<fieldset className="exam-picker"><legend>Available exams</legend>
                <div className="exam-picker-search"><label className="sr-only" htmlFor="set-search">Search exams in selected category</label><input id="set-search" type="search" value={search} onKeyDown={e=>{if(e.key==="Enter")e.preventDefault();}} onChange={e=>setSearch(e.target.value)} placeholder="Search by exam name or ID" disabled={disabled||!draft.category_id}/></div>
                <div className="exam-picker-list" role="group" aria-label="Available exams">
                  {!draft.category_id?<p className="picker-empty">Select an exam category to see its exams.</p>:available.length===0?<p className="picker-empty">{search.trim()?"No exams match your search.":"No exams available in this category."}</p>:available.map(e=>{
                    const selected=draft.exam_ids.includes(e.id),eligible=compatible(e);
                    return <label className={"exam-picker-option"+(selected?" selected":"")+(!eligible?" unavailable":"")} key={e.id}>
                      <input type="checkbox" checked={selected} disabled={disabled||(!selected&&(!eligible||draft.exam_ids.length>=MAX_SET_EXAMS))} onChange={()=>setDraft(d=>({...d,exam_ids:toggleExam(d.exam_ids,e,d.category_id,d.access_type)}))}/>
                      <span><strong>{e.title}</strong><small>#{e.id} · {e.requires_access?"Paid":"Free"} · {e.published?"Published":"Draft"}{!eligible?" · Requires a paid set":""}</small></span>
                    </label>;
                  })}
                </div>
                <p className="field-hint">{draft.access_type==="free"?"Free sets can include only free exams. ":""}Select any number of eligible exams, up to {MAX_SET_EXAMS}.</p>
              </fieldset>}
              <fieldset className="exam-picker selected-exams"><legend>Included exams ({draft.exam_ids.length}/{MAX_SET_EXAMS})</legend>
                <div className="exam-picker-list" role="group" aria-label="Included exams">
                  {!draft.exam_ids.length?<p className="picker-empty">{locked?"No exams included.":"Choose exams from the available list. They will appear here in selection order."}</p>:draft.exam_ids.map((eid,i)=><div className="selected-exam-row" key={eid}><span><strong>{i+1}. {exam(eid)?.title??"Unavailable exam"}</strong><small>{exam(eid)?.requires_access?"Paid":"Free"} · {exam(eid)?.published?"Published":"Draft"}</small></span>{!locked&&<div className="staff-actions"><button type="button" className="secondary" aria-label={"Move exam "+(i+1)+" up"} disabled={disabled||i===0} onClick={()=>move(i,-1)}>↑</button><button type="button" className="secondary" aria-label={"Move exam "+(i+1)+" down"} disabled={disabled||i===draft.exam_ids.length-1} onClick={()=>move(i,1)}>↓</button><button type="button" className="secondary" aria-label={"Remove "+(exam(eid)?.title??"exam")} disabled={disabled} onClick={()=>setDraft(d=>({...d,exam_ids:d.exam_ids.filter(x=>x!==eid)}))}>×</button></div>}</div>)}
                </div>
                <p className="field-hint">{locked?"Published membership cannot be modified.":"Save without exams as a draft. Publish requires at least one exam and all included exams must be published."}</p>
              </fieldset>
            </div>
          </section>
          <div className="set-promotion-layout" hidden={view!=="promotion"}>
            <section className="section-card compact-panel">
              <div className="compact-fields">
              <div className="field-full"><label htmlFor="set-desc">Description (optional)</label><textarea id="set-desc" rows={2} maxLength={3000} disabled={disabled} value={draft.description} onChange={e=>setDraft({...draft,description:e.target.value})}/></div>
                <div className="field-full"><label htmlFor="set-cover">Cover image (optional)</label><input id="set-cover" type="file" accept="image/jpeg,image/png,image/webp" disabled={disabled} onChange={e=>{void chooseCover(e.target.files?.[0]);e.target.value="";}}/><p className="field-hint">JPG, PNG or WebP · up to 2 MB · 16:9 recommended.</p>
                {(draft.coverData||draft.cover_url)&&!draft.removeCover&&<button type="button" className="secondary" disabled={disabled} onClick={()=>setDraft({...draft,coverData:null,removeCover:true})}>Remove cover</button>}</div>
                <div className="field-full"><label htmlFor="set-tags">Tags (optional)</label><input id="set-tags" value={draft.tagsText} disabled={disabled} maxLength={104} placeholder="New, Topic-wise, PYQ" onChange={e=>setDraft({...draft,tagsText:e.target.value})}/><p className="field-hint">Up to four, separated by commas.</p></div>
                <div className="field-full"><label htmlFor="set-highlights">Highlights (optional)</label><textarea id="set-highlights" rows={3} maxLength={405} disabled={disabled} value={draft.highlightsText} placeholder={"Detailed solutions\nBilingual questions"} onChange={e=>setDraft({...draft,highlightsText:e.target.value})}/><p className="field-hint">Up to five, one per line.</p></div>
                {draft.access_type==="paid"?<><div><label htmlFor="set-price">Original price (₹)</label><input id="set-price" type="text" inputMode="decimal" placeholder="499" value={draft.price} disabled={disabled} onChange={e=>setDraft({...draft,price:e.target.value})}/></div><div><label htmlFor="set-sale">Discounted price (₹, optional)</label><input id="set-sale" type="text" inputMode="decimal" placeholder="299" value={draft.sale} disabled={disabled} onChange={e=>setDraft({...draft,sale:e.target.value})}/></div><p className="field-full field-hint">Leave both empty to show pricing coming soon. Discount is calculated automatically.</p></>:<p className="field-full field-hint">Free set — no pricing or discount.</p>}
              </div>
            </section>
            <section className="section-card set-preview"><h2>Catalogue preview</h2><SetCard course={preview} category={category} exams={data.exams}/></section>
          </div>
        </form>
      </div>}
    </div>}
  </div>;
}
