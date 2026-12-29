"use client";

import {useState} from "react";
import type {Course, ExamCard} from "./Catalogue";

const formatPrice=(paise:number)=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",minimumFractionDigits:paise%100?2:0,maximumFractionDigits:2}).format(paise/100);
export function SetPrice({course}:{course:Course}){
  if(course.access_type==="free")return <div className="set-price"><strong className="set-free">Free</strong></div>;
  if(course.price_paise==null)return <div className="set-price"><span className="set-price-pending">Pricing coming soon</span></div>;
  const price=course.sale_price_paise??course.price_paise;
  const discount=Math.floor(100*(course.price_paise-price)/course.price_paise);
  return <div className="set-price"><strong>{formatPrice(price)}</strong>{price<course.price_paise&&<><del aria-label={"Original price "+formatPrice(course.price_paise)}>{formatPrice(course.price_paise)}</del>{discount>0&&<span className="set-discount">{discount}% off</span>}</>}</div>;
}

export function SetCover({course,category}:{course:Course;category:string}){
  const [failed,setFailed]=useState<string|null>(null);
  const url=course.cover_url;
  return <div className="set-cover">
    {url&&failed!==url?<img src={url} alt="" loading="lazy" onError={()=>setFailed(url)}/>:<div className="set-cover-default">
      <div className="set-cover-copy"><span>examApp</span><strong>{category||"Exam preparation"}</strong><small>{course.title||"Your exam set"}</small></div>
      <div className="set-cover-shape" aria-hidden="true"><div/><div/><div/></div>
    </div>}
  </div>;
}

export function SetCard({course,category,exams,onOpen,enrolled=false,completed=0}:{course:Course;category:string;exams:ExamCard[];onOpen?:()=>void;enrolled?:boolean;completed?:number}){
  const member=course.exam_ids.map(id=>exams.find(e=>e.id===id)).filter((e):e is ExamCard=>!!e);
  const totalQuestions=member.reduce((sum,e)=>sum+e.question_count,0);
  const previewCount=member.filter(e=>!e.requires_access&&!e.sample_retired).length;
  return <article className="set-card">
    <SetCover course={course} category={category}/>
    <div className="set-card-content">
      <div className="set-card-meta"><span>{category||"Exam set"}</span><span className={"catalogue-access "+(course.access_type==="paid"?"is-paid":"is-free")}>{course.access_type==="paid"?"Paid":"Free"}</span></div>
      <h3>{course.title||"Your exam set"}</h3>
      {course.description&&<p className="set-description">{course.description}</p>}
      {!!course.tags?.length&&<div className="set-tags">{course.tags.map(t=><span key={t}>{t}</span>)}</div>}
      <div className="set-facts"><span><strong>{course.exam_ids.length}</strong> {course.exam_ids.length===1?"test":"tests"}</span><span><strong>{totalQuestions}</strong> questions</span>{course.access_type==="paid"&&previewCount>0&&<span>{previewCount} free {previewCount===1?"preview":"previews"}</span>}</div>
      {!!course.highlights?.length&&<ul className="set-highlights">{course.highlights.slice(0,2).map(h=><li key={h}>{h}</li>)}</ul>}
      {enrolled&&<div className="set-progress"><span>{completed} of {course.exam_ids.length} completed</span><progress max={Math.max(course.exam_ids.length,1)} value={completed} aria-label="Exam set progress"/></div>}
      <div className="set-card-bottom"><SetPrice course={course}/>{onOpen&&<button className="set-detail-button" onClick={onOpen}>{enrolled?"Continue set":"Explore set"}<span aria-hidden="true">→</span></button>}</div>
    </div>
  </article>;
}
