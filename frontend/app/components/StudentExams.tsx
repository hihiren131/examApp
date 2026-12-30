"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

type Language = "en" | "gu";
type Status = "available" | "in_progress" | "submitted" | "expired";
type Outcome = "correct" | "incorrect" | "unattempted";
type Question = {
  id: number; prompt: string; kind: "single" | "multiple";
  positive_marks: number; negative_marks: number;
  options: { id: number; label: string }[];
  selected_option_ids: number[]; visited: boolean; marked_for_review: boolean;
  correct_option_ids?: number[]; awarded_marks?: number; outcome?: Outcome; explanation?: string;
};
type Section = { id: number; title: string; questions: Question[] };
type Exam = {
  id: number; title: string; description: string; duration_minutes: number; question_count: number;
  maximum_marks: number; sections: { id: number; title: string; question_count: number }[];
  status: Status; attempt_id: number | null; available_languages: Language[]; language: Language | null;
  is_sample: boolean; sample_retired: boolean;
  exam_type: string; exam_type_name: string; allows_retakes: boolean; requires_access: boolean; access_granted: boolean; attempt_count: number;
};
type Attempt = {
  id: number; exam_id: number; title: string; language: Language; attempt_number: number; exam_type: string; allows_retakes: boolean; status: Exclude<Status, "available">;
  started_at: string; deadline_at: string; server_now: string; submitted_at: string | null;
  current_question_id: number; maximum_marks: number; sections: Section[];
  score?: number; correct?: number; incorrect?: number; unattempted?: number;
  accuracy?: number; rank?: number; participants?: number; percentile?: number;
};
type AttemptSummary = {id:number;attempt_number:number;status:Exclude<Status,"available">;score:number|null;started_at:string;submitted_at:string|null;language:Language};
type PaletteStatus = "unseen" | "skipped" | "answered" | "review" | "answered-review";
const paletteLabels: Record<PaletteStatus, string> = {
  unseen: "Not Visited", skipped: "Not Answered", answered: "Answered",
  review: "Marked for Review", "answered-review": "Attempted and Marked for Review",
};
const paletteOrder: PaletteStatus[] = ["answered", "skipped", "unseen", "review", "answered-review"];
function questionStatus(q: Question): PaletteStatus {
  if (q.marked_for_review) return q.selected_option_ids.length ? "answered-review" : "review";
  if (q.selected_option_ids.length) return "answered";
  return q.visited ? "skipped" : "unseen";
}
function number(value: number | undefined) { return value === undefined ? "—" : Number(value.toFixed(2)).toString(); }
function clock(seconds: number) {
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map(n => String(n).padStart(2, "0")).join(":");
}
function errorText(error: unknown) { return error instanceof Error ? error.message : "Unable to connect. Please retry."; }

function Legend({ questions }: {questions?: Question[]}) {
  return <div className="exam-legend" aria-label="Question status legend">{paletteOrder.map(status =>
    <div key={status} className={`legend-item ${status === "answered-review" ? "legend-wide" : ""}`}>
      <span className={`palette-key ${status}`} aria-hidden="true">
        {questions ? questions.filter(q => questionStatus(q) === status).length : "1"}
        {status === "answered-review" && <sup className="review-dot">✓</sup>}
      </span>
      <span>{paletteLabels[status]}{status === "answered-review" && " (Will be considered for evaluation)"}</span>
    </div>)}</div>;
}
function Rules({ exam, step }: {exam: Pick<Exam, "duration_minutes" | "question_count" | "maximum_marks">; step: number}) {
  return step === 1 ? <>
    <h2>How your exam works</h2>
    <div className="exam-facts"><div><strong>{exam.duration_minutes} min</strong><span>Time limit</span></div><div><strong>{exam.question_count}</strong><span>Questions</span></div><div><strong>{number(exam.maximum_marks)}</strong><span>Total marks</span></div></div>
    <ul className="rule-list"><li>Your timer begins when you confirm Start exam. It continues even if you close or reload the page.</li>
      <li>Answers are saved when you select them. You can change or clear a choice before the deadline.</li>
      <li>At zero, your exam is automatically finalized using answers the server received before time ran out.</li>
      <li>Use the question grid and section tabs to move around. You can flag questions for review without losing saved answers.</li></ul>
    <h3>Question status</h3><Legend/>
  </> : <>
    <h2>Scoring and submission</h2>
    <ul className="rule-list"><li>Single-choice questions allow one answer. Multi-select questions allow several answers.</li>
      <li>Each question shows its points and deduction. A correct answer earns all its points; a wrong or partially correct multi-select answer loses the displayed deduction.</li>
      <li>Unanswered questions earn zero. Answered questions marked for review are graded normally.</li>
      <li>Once an attempt is submitted, you cannot change its answers. Free exams may be retaken.</li>
      <li>Use a reliable connection. If a save fails, retry before the timer expires.</li></ul>
  </>;
}

function Result({ attempt, back, retake }: { attempt: Attempt; back: () => void; retake?: () => void }) {
  const all = attempt.sections.flatMap(s => s.questions);
  const [tab, setTab] = useState("Overview");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const tabs = ["Overview", "All", "Correct", "Incorrect", "Unattempted", "Marked for review"];
  const filtered = all.filter(q => tab === "All" || tab === "Overview" || (tab === "Marked for review" ? q.marked_for_review : q.outcome === tab.toLowerCase()));
  const selected = filtered.find(q => q.id === selectedId) || filtered[0];
  const total = all.length || 1;
  const changeTab = (value: string) => {setTab(value); setSelectedId(null);};
  const stats: [string, string, string][] = [
    ["Score", `${number(attempt.score)} / ${number(attempt.maximum_marks)}`, "score"],
    ["Accuracy", `${number(attempt.accuracy)}%`, "score"],
    ["Correct", String(attempt.correct ?? 0), "answered"],
    ["Incorrect", String(attempt.incorrect ?? 0), "skipped"],
    ["Unattempted", String(attempt.unattempted ?? 0), "unseen"],
    ["Rank", `${attempt.rank ?? "—"} / ${attempt.participants ?? "—"}`, "review"],
    ["Percentile", `${number(attempt.percentile)}%`, "review"],
  ];
  return <div className="exam-result">
    <button className="exam-link" onClick={back}>← My exams</button>
    <div className="exam-heading"><div><h1>Exam results</h1><p className="sub">{attempt.title} · Attempt #{attempt.attempt_number}</p></div>{retake&&<button className="primary" onClick={retake}>Retake free exam</button>}
    <span className="exam-pill">{attempt.status === "expired" ? "Auto-submitted" : "Submitted"}</span></div>
    <nav className="exam-tabs" aria-label="Result filters">{tabs.map(t => <button key={t} className={tab === t ? "active" : ""} aria-pressed={tab === t} onClick={() => changeTab(t)}>{t}</button>)}</nav>
    {tab === "Overview" ? <>
      <div className="result-stats">{stats.map(([label,value,style]) => <div className={`result-stat ${style}`} key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
      <section className="exam-surface"><div className="exam-heading"><h2>Performance breakdown</h2><button className="secondary" onClick={() => changeTab("All")}>Review solutions</button></div>
        <div className="result-bar" aria-label="Performance distribution">{(["correct","incorrect","unattempted"] as const).map(k => <span key={k} className={k} style={{width:`${100*(attempt[k] ?? 0)/total}%`}}/>)}</div>
        <div className="result-legend">{(["correct","incorrect","unattempted"] as const).map(k => <span key={k}><i className={k}/>{k} · {attempt[k] ?? 0}</span>)}</div>
        <p className="exam-muted">Rank and percentile compare submitted attempts for this exam. Percentile is the percentage scoring strictly below you.</p>
      </section>
      <section className="exam-surface"><h2>Section summary</h2><div className="table-scroll"><table><thead><tr><th>Section</th><th>Correct</th><th>Incorrect</th><th>Unattempted</th><th>Score</th></tr></thead><tbody>
      {attempt.sections.map(s => <tr key={s.id}><td>{s.title}</td><td>{s.questions.filter(q=>q.outcome==="correct").length}</td><td>{s.questions.filter(q=>q.outcome==="incorrect").length}</td><td>{s.questions.filter(q=>q.outcome==="unattempted").length}</td><td>{number(s.questions.reduce((n,q)=>n+(q.awarded_marks??0),0))} / {number(s.questions.reduce((n,q)=>n+q.positive_marks,0))}</td></tr>)}</tbody></table></div></section>
    </> : !selected ? <section className="exam-surface"><p>No questions match this filter.</p></section> : <div className="solution-layout">
      <aside className="exam-surface solution-list"><h2>{filtered.length} question{filtered.length===1?"":"s"}</h2>{filtered.map(q => <button key={q.id} onClick={()=>setSelectedId(q.id)} className={q.id===selected.id?"active":""}><span>Q{all.findIndex(x=>x.id===q.id)+1}. {q.prompt}</span><small className={q.outcome}>{q.outcome}{q.marked_for_review?" · Flagged":""}</small></button>)}</aside>
      <section className="exam-surface solution-detail"><div className="exam-heading"><span className={`outcome ${selected.outcome}`}>{selected.outcome} · {number(selected.awarded_marks)} marks</span>{selected.marked_for_review&&<span className="exam-pill">Marked for review</span>}</div>
        <h2>Question {all.findIndex(q=>q.id===selected.id)+1}</h2><p className="question-prompt">{selected.prompt}</p>
        <div className="answer-list">{selected.options.map((o,i)=>{const correct=selected.correct_option_ids?.includes(o.id);const yours=selected.selected_option_ids.includes(o.id);return <div key={o.id} className={`solution-option ${correct?"correct":yours?"incorrect":""}`}><span className="option-letter">{String.fromCharCode(65+i)}</span><span>{o.label}</span>{(correct||yours)&&<strong>{correct&&yours?"Correct · Your answer":correct?"Correct answer":"Your answer"}</strong>}</div>;})}</div>
        <details className="solution-explanation"><summary>Explanation</summary><p>{selected.explanation || "No explanation provided."}</p></details>
        <div className="exam-actions"><button className="secondary" disabled={filtered.indexOf(selected)===0} onClick={()=>setSelectedId(filtered[filtered.indexOf(selected)-1].id)}>Previous</button><button className="primary" disabled={filtered.indexOf(selected)===filtered.length-1} onClick={()=>setSelectedId(filtered[filtered.indexOf(selected)+1].id)}>Next question</button></div>
      </section></div>}
  </div>;
}

export default function StudentExams({filterExamId=null}:{filterExamId?:number|null}) {
  const [exams,setExams]=useState<Exam[]>([]);
  const [loading,setLoading]=useState(true);
  const [chosen,setChosen]=useState<Exam|null>(null);
  const [step,setStep]=useState(1);
  const [agreed,setAgreed]=useState(false);
  const [language,setLanguage]=useState<Language>("en");
  const [attempt,setAttempt]=useState<Attempt|null>(null);
  const [busy,setBusy]=useState(false);
  const lock=useRef(false);
  const [message,setMessage]=useState("");
  const [remaining,setRemaining]=useState(0);
  const deadline=useRef(0);
  const [confirm,setConfirm]=useState(false);
  const [showRules,setShowRules]=useState(false);
  const [showPalette,setShowPalette]=useState(true);
  const [fontSize,setFontSize]=useState(15);
  const [history,setHistory]=useState<{examId:number;items:AttemptSummary[]}|null>(null);

  const receive=useCallback((value:Attempt)=>{
    // Estimate remaining time from server timestamps using a monotonic clock,
    // independent of changes to the system's wall clock.
    deadline.current=performance.now()+Math.max(0,Date.parse(value.deadline_at)-Date.parse(value.server_now));
    setRemaining(Math.max(0,Math.ceil((deadline.current-performance.now())/1000)));
    setAttempt(value);
    if(value.status!=="in_progress"){setConfirm(false);setShowRules(false);}
  },[]);
  const loadExams=useCallback(async()=>{
    setLoading(true);setMessage("");
    try{setExams(await api<Exam[]>("/student/exams"));}catch(e){setMessage(errorText(e));}finally{setLoading(false);}
  },[]);
  useEffect(()=>{void loadExams();},[loadExams]);

  async function action(fn:()=>Promise<Attempt>){
    if(lock.current)return;
    lock.current=true;setBusy(true);setMessage("");
    try {receive(await fn());}catch(e){setMessage(errorText(e));}finally{lock.current=false;setBusy(false);}
  }
  const activeId=attempt?.status==="in_progress"?attempt.id:null;
  useEffect(()=>{
    if(activeId===null)return;
    let stopped=false;
    const tick=()=>{setRemaining(Math.max(0,Math.ceil((deadline.current-performance.now())/1000)));};
    const sync=async()=>{
      if(lock.current||stopped)return;
      lock.current=true;setBusy(true);
      try{const state=await api<Attempt>(`/student/attempts/${activeId}`);if(!stopped)receive(state);}
      catch(e){if(!stopped&&performance.now()>=deadline.current)setMessage("Time is up. Reconnecting to retrieve your submitted result…");}
      finally{lock.current=false;setBusy(false);}
    };
    const interval=window.setInterval(()=>{tick();if(performance.now()>=deadline.current)void sync();},500);
    const heartbeat=window.setInterval(()=>void sync(),15000);
    const visible=()=>{if(document.visibilityState==="visible"){tick();void sync();}};
    document.addEventListener("visibilitychange",visible);
    tick();
    return()=>{stopped=true;clearInterval(interval);clearInterval(heartbeat);document.removeEventListener("visibilitychange",visible);};
  },[activeId,receive]);

  function prepareRetake(exam:Exam){
    setChosen(exam);setAttempt(null);setStep(1);setAgreed(false);setLanguage("en");setMessage("");
  }
  async function toggleHistory(exam:Exam){
    if(history?.examId===exam.id){setHistory(null);return;}
    try{setHistory({examId:exam.id,items:await api<AttemptSummary[]>(`/student/exams/${exam.id}/attempts`)});}catch(e){setMessage(errorText(e));}
  }
  async function openExam(exam:Exam){
    setMessage("");setChosen(exam);setStep(1);setAgreed(false);setLanguage("en");
    if(exam.attempt_id!==null)await action(()=>api<Attempt>(`/student/attempts/${exam.attempt_id}`));
  }
  function back(){setChosen(null);setAttempt(null);setConfirm(false);setShowRules(false);void loadExams();}
  function start(){if(chosen&&agreed)void action(()=>api<Attempt>(`/student/exams/${chosen.id}/start`,{method:"POST",body:JSON.stringify({agreed:true,language})}));}
  function update(question_id:number, extra:{selected_option_ids?:number[];marked_for_review?:boolean}={}){
    if(!attempt||remaining===0||busy)return Promise.resolve();
    return action(()=>api<Attempt>(`/student/attempts/${attempt.id}/response`,{method:"POST",body:JSON.stringify({question_id,...extra})}));
  }
  function submit(){if(attempt)void action(()=>api<Attempt>(`/student/attempts/${attempt.id}/submit`,{method:"POST"}));}

  if(attempt&&attempt.status!=="in_progress")return <Result attempt={attempt} back={back} retake={attempt.allows_retakes&&chosen?.allows_retakes?()=>prepareRetake(chosen):undefined}/>;
  if(attempt){
    const all=attempt.sections.flatMap(s=>s.questions);
    const q=all.find(x=>x.id===attempt.current_question_id)||all[0];
    const section=attempt.sections.find(s=>s.questions.some(x=>x.id===q.id))!;
    const index=all.indexOf(q);
    const disabled=busy||remaining===0;
    const count=all.filter(x=>x.selected_option_ids.length).length;
    const next=all[index+1];
    async function navigateMark(){
      if(!attempt||disabled)return;
      await action(async()=>{
        const state=await api<Attempt>(`/student/attempts/${attempt.id}/response`,{method:"POST",body:JSON.stringify({question_id:q.id,marked_for_review:true})});
        if(state.status!=="in_progress"||!next)return state;
        receive(state);
        return api<Attempt>(`/student/attempts/${attempt.id}/response`,{method:"POST",body:JSON.stringify({question_id:next.id})});
      });
    }
    return <div className="exam-workspace">
      <div className="exam-top"><div><h1>{attempt.title}</h1><span className="exam-muted">{count} / {all.length} answered · {attempt.language==="gu"?"ગુજરાતી":"English"}</span></div><div className="exam-timer-group"><button className="secondary" onClick={()=>setShowRules(v=>!v)}>{showRules?"Hide instructions":"View Instructions"}</button><div className={`exam-timer ${remaining<=60?"urgent":""}`}><small>Time Left:</small><strong>{clock(remaining)}</strong></div></div></div>
      <div className="exam-progress" role="progressbar" aria-valuenow={count} aria-valuemin={0} aria-valuemax={all.length} aria-label="Questions answered"><span style={{width:`${100*count/all.length}%`}}/></div>
      {showRules&&<div className="exam-surface"><Rules exam={{duration_minutes:Math.round((Date.parse(attempt.deadline_at)-Date.parse(attempt.started_at))/60000),question_count:all.length,maximum_marks:attempt.maximum_marks}} step={1}/></div>}
      <nav className="exam-tabs" aria-label="Exam sections">{attempt.sections.map(s=><button key={s.id} disabled={disabled||!s.questions.length} className={s.id===section.id?"active":""} aria-pressed={s.id===section.id} onClick={()=>void update(s.questions[0].id)}>{s.title}</button>)}</nav>
      {message&&<p className="message" role="alert">{message}</p>}
      {remaining===0&&<p className="exam-expired" role="status">Time is up. Retrieving your submission… <button className="exam-link" disabled={busy} onClick={()=>void action(()=>api<Attempt>(`/student/attempts/${attempt.id}`))}>Refresh result</button></p>}
      <div className={`exam-layout ${showPalette?"":"palette-hidden"}`}>
        <section className="exam-surface question-card">
          <div className="question-meta"><span className="exam-pill">Question Type: {q.kind==="single"?"MCQ":"Multiple answers"}</span><span className="marks-positive">Marks for correct answer: {number(q.positive_marks)}</span><span className="marks-negative">Negative: {number(q.negative_marks)}</span><div className="font-controls"><button aria-label="Decrease text size" disabled={fontSize<=12} onClick={()=>setFontSize(s=>s-1)}>A−</button><button aria-label="Increase text size" disabled={fontSize>=25} onClick={()=>setFontSize(s=>s+1)}>A+</button></div></div>
          <p className="exam-muted">Question No. : {index+1}</p>
          <h2 className="question-prompt" style={{fontSize}}>{q.prompt}</h2>
          {q.kind==="multiple"&&<p className="exam-muted">Choose all correct options.</p>}
          <div className="answer-list" style={{fontSize}}>{q.options.map(o=>{
            const checked=q.selected_option_ids.includes(o.id);
            return <label key={o.id} className={`exam-option ${checked?"selected":""}`}>
              <input type={q.kind==="single"?"radio":"checkbox"} name={`question-${q.id}`} checked={checked} disabled={disabled} onChange={()=>{
                const ids=q.kind==="single"?[o.id]:checked?q.selected_option_ids.filter(x=>x!==o.id):[...q.selected_option_ids,o.id];
                void update(q.id,{selected_option_ids:ids});
              }}/><span>{o.label}</span>
            </label>;
          })}</div>
          <div className="exam-save-status" role="status">{busy?"Saving…":remaining===0?"Time limit reached":q.selected_option_ids.length?"Answer saved":"No answer saved"}{q.marked_for_review?" · Marked for review":""}</div>
          <div className="exam-actions"><button className="secondary" disabled={disabled} onClick={()=>void navigateMark()}>Mark for Review &amp; Next</button><button className="secondary" disabled={disabled||(!q.selected_option_ids.length)} onClick={()=>void update(q.id,{selected_option_ids:[]})}>Clear Response</button>{q.marked_for_review&&<button className="exam-link" disabled={disabled} onClick={()=>void update(q.id,{marked_for_review:false})}>Remove flag</button>}<span className="exam-spacer"/><button className="secondary" disabled={disabled||index===0} onClick={()=>void update(all[index-1].id)}>Previous Question</button><button className="primary" disabled={disabled||!next} onClick={()=>next&&void update(next.id)}>Save &amp; Next</button></div>
        </section>
        {showPalette&&<aside className="exam-surface exam-palette" aria-label="Question navigator">
        <button className="palette-toggle" aria-label="Hide question navigator" onClick={()=>setShowPalette(false)}>›</button>
        <Legend questions={all}/>
        <h3 className="palette-section-title">All questions</h3>
        <div className="question-grid" aria-label="All exam questions">
          {all.map((x,i)=>{
            const status=questionStatus(x);
            const questionNumber=i+1;
            return <button key={x.id}
              type="button"
              className={`palette-key ${status} ${x.id===q.id?"current":""}`}
              disabled={disabled}
              aria-label={`Question ${questionNumber}: ${paletteLabels[status]}`}
              aria-current={x.id===q.id?"step":undefined}
              onClick={()=>void update(x.id)}>
              {questionNumber}
              {status==="answered-review"&&<sup className="review-dot" aria-hidden="true">✓</sup>}
            </button>;
          })}
        </div>
        <button className="primary submit-exam" disabled={disabled} onClick={()=>setConfirm(true)}>Submit Test</button>
        
      </aside>}
      </div>
      {!showPalette&&<div className="exam-actions"><button className="secondary" onClick={()=>setShowPalette(true)}>Show question navigator</button><button className="primary" disabled={disabled} onClick={()=>setConfirm(true)}>Submit exam</button></div>}
      {confirm&&<div className="exam-modal-backdrop"><section className="exam-modal" role="dialog" aria-modal="true" aria-labelledby="submit-heading"><h2 id="submit-heading">Submit your exam?</h2><p>You answered {count} of {all.length} questions. {all.length-count} remain unanswered. Submission is final.</p><div className="exam-actions"><button className="secondary" onClick={()=>setConfirm(false)} disabled={busy}>Keep working</button><button className="primary" disabled={busy||remaining===0} onClick={submit}>{busy?"Submitting…":"Submit now"}</button></div>{message&&<p className="message" role="alert">{message}</p>}</section></div>}
    </div>;
  }

  if(chosen&&(chosen.status==="available"||chosen.allows_retakes&&attempt===null))return <div><button className="exam-link" onClick={back} disabled={busy}>← My exams</button><div className="exam-heading"><div><h1>{chosen.title}</h1><p className="sub">{chosen.exam_type_name} · {chosen.attempt_count?"Retake · ":""}Instructions · Step {step} of 2</p></div></div>
    <section className="exam-surface"><Rules exam={chosen} step={step}/>{step===2&&<div className="exam-language-choice"><label htmlFor="exam-language"><strong>Question language / પ્રશ્નોની ભાષા</strong></label><select id="exam-language" value={language} disabled={busy} onChange={e=>setLanguage(e.target.value as Language)}><option value="en">English</option>{chosen.available_languages.includes("gu")&&<option value="gu">ગુજરાતી (Gujarati)</option>}</select><p className="exam-muted">Your choice applies to questions and answers for this attempt and cannot be changed after starting.</p>{!chosen.available_languages.includes("gu")&&<p className="exam-muted">Gujarati questions are not yet available for this exam.</p>}</div>}{step===2&&<label className="exam-agree"><input type="checkbox" checked={agreed} onChange={e=>setAgreed(e.target.checked)}/>I have read the instructions and understand the time limit and marking rules.</label>}
    {message&&<p className="message" role="alert">{message}</p>}
    <div className="exam-actions"><button className="secondary" disabled={busy} onClick={()=>step===1?back():setStep(1)}>Back</button><span className="exam-spacer"/>{step===1?<button className="primary" onClick={()=>setStep(2)}>Continue</button>:<button className="primary" disabled={!agreed||busy} onClick={start}>{busy?"Starting…":"Start exam"}</button>}</div></section></div>;
  return <div><div className="exam-heading"><div><h1>My exams</h1><p className="sub">Free exams can be retaken. Paid exams unlock after a verified exam-set purchase.</p></div><button className="secondary" disabled={loading||busy} onClick={loadExams}>Refresh</button></div>
    {message&&<p className="message" role="alert">{message}</p>}
    {loading?<p role="status">Loading exams…</p>:exams.filter(e=>filterExamId===null||e.id===filterExamId).length===0?<section className="exam-surface"><p>No published exams are available yet.</p></section>:<div className="exam-cards">{exams.filter(e=>filterExamId===null||e.id===filterExamId).map(exam=><article className="exam-surface exam-list-card" key={exam.id}>
      <div className="exam-card-status"><span className={`exam-pill ${exam.status}`}>{exam.status==="available"?"Available":exam.status==="in_progress"?"In progress":"Completed"}</span><span className={`exam-type-tag ${exam.requires_access?"paid":"free"}`}>{exam.exam_type_name}</span></div>
      <h2>{exam.title}</h2><p className="sub">{exam.sample_retired?"Previous attempts are available for review. Start the current sample test for a new attempt.":exam.description}</p>
      <div className="exam-facts"><div><strong>{exam.duration_minutes} min</strong><span>Duration</span></div><div><strong>{exam.question_count}</strong><span>Questions</span></div><div><strong>{number(exam.maximum_marks)}</strong><span>Marks</span></div></div>
      <p className="exam-muted">{exam.sections.map(s=>s.title).join(" · ")}{exam.attempt_count>0?` · ${exam.attempt_count} attempt(s)`:""}</p>
      <div className="exam-card-actions">
        {exam.requires_access&&!exam.access_granted?<button className="secondary" disabled>Purchase an exam set to unlock</button>:exam.status==="available"?<button className="primary" disabled={busy} onClick={()=>void openExam(exam)}>{exam.is_sample?"Try sample test":"View instructions"}</button>:exam.status==="in_progress"?<button className="primary" disabled={busy} onClick={()=>void openExam(exam)}>Resume exam</button>:<>
          <button className="secondary" disabled={busy} onClick={()=>void openExam(exam)}>Last result</button>
          {exam.allows_retakes&&<button className="primary" disabled={busy} onClick={()=>prepareRetake(exam)}>Retake free exam</button>}
        </>}
        {exam.attempt_count>0&&<button className="exam-link" disabled={busy} onClick={()=>void toggleHistory(exam)}>{history?.examId===exam.id?"Hide history":"Attempt history"}</button>}
      </div>
      {history?.examId===exam.id&&<div className="exam-history"><h3>Previous attempts</h3>{history.items.map(item=><div key={item.id} className="exam-history-row"><span>#{item.attempt_number} · {item.status} · {item.language==="gu"?"ગુજરાતી":"English"} {item.score!==null?`· ${number(item.score)} marks`:""}</span><button className="secondary" disabled={busy} onClick={()=>void action(()=>api<Attempt>(`/student/attempts/${item.id}`))}>{item.status==="in_progress"?"Resume":"View result"}</button></div>)}</div>}
    </article>)}</div>}</div>;
}
