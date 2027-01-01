export type SelectableExam = {id:number;title:string;description?:string;category_id:number|null;requires_access:boolean;sample_retired?:boolean};
export const MAX_SET_EXAMS=100;
export function compatibleExam(exam:SelectableExam|undefined,category:number,access:"free"|"paid"){
  return !!exam&&!!category&&exam.category_id===category&&!exam.sample_retired&&(access==="paid"||!exam.requires_access);
}
export function categoryExams<T extends SelectableExam>(exams:T[],category:number,query:string):T[]{
  const needle=query.trim().toLocaleLowerCase();
  return category?exams.filter(e=>e.category_id===category&&!e.sample_retired&&(!needle||[e.title,e.description??"",String(e.id)].some(value=>value.toLocaleLowerCase().includes(needle)))):[];
}
export function toggleExam(ids:number[],exam:SelectableExam,category:number,access:"free"|"paid"){
  if(ids.includes(exam.id))return ids.filter(id=>id!==exam.id);
  return ids.length<MAX_SET_EXAMS&&compatibleExam(exam,category,access)?[...ids,exam.id]:ids;
}
