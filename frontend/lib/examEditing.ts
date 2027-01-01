// UI guidance only: the API rechecks current publication, revision and attempt state.
type ExamState={published:boolean;attempt_count:number;sets?:{published:boolean}[]};
export function examEditMode(exam:ExamState):"edit"|"return-to-draft"|"duplicate"{
  if(exam.attempt_count>0)return "duplicate";
  if(!exam.published)return "edit";
  return exam.sets?.some(set=>set.published)?"duplicate":"return-to-draft";
}
