"use client";
import ConfigurableTable from "./ConfigurableTable";
import {FormEvent,useEffect,useState} from "react";
import {api} from "@/lib/api";
type Purchase={
  id:string;course_id:number;provider:string;status:string;amount_paise:number;
  created_at:string|null;refunds:{id:string;amount_paise:number;status:string}[];
  support_cases:{id:string;status:string}[];
};
const money=(x:number)=>"₹"+(x/100).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
export default function StudentPaymentHistory(){
  const [orders,setOrders]=useState<Purchase[]>([]);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [reportOrder,setReportOrder]=useState<string|null>(null);
  const [description,setDescription]=useState("");
  const [busy,setBusy]=useState(false);
  async function load(){
    setLoading(true);
    try{setOrders(await api<Purchase[]>("/student/finance/history"));setError("");}
    catch(e){setError(e instanceof Error?e.message:"Unable to load your payment history.");}
    finally{setLoading(false);}
  }
  useEffect(()=>{void load();},[]);
  async function report(e:FormEvent){
    e.preventDefault();
    if(!reportOrder||busy)return;setBusy(true);setNotice("");
    try{
      await api("/student/payments/"+reportOrder+"/support",{
        method:"POST",body:JSON.stringify({description})
      });
      setReportOrder(null);setDescription("");setNotice("Your support request was recorded.");
      await load();
    }catch(e){setError(e instanceof Error?e.message:"Unable to report your payment issue.");}
    finally{setBusy(false);}
  }
  return <section className="section-card student-payments">
    <div className="staff-heading"><div><h2>My payments</h2>
      <p className="sub">Track exam-set purchases, refunds and payment support requests. A pending order does not mean you should pay again.</p></div>
      <button type="button" className="secondary" onClick={()=>void load()} disabled={loading}>Refresh</button></div>
    {error&&<p role="alert" className="message">{error}</p>}
    {notice&&<p role="status" className="message success">{notice}</p>}
    {loading?<p role="status">Loading your payments…</p>:
      <ConfigurableTable listId="student-payment-history" label="My payments" rows={orders} emptyMessage="No paid exam-set checkout attempts yet." columns={[
          {id:"order",label:"Order",render:order=><><code title={order.id}>{order.id.slice(0,8)}…</code></>},
          {id:"exam-set",label:"Exam set",render:order=><>#{order.course_id}</>},
          {id:"amount",label:"Amount",render:order=><>{money(order.amount_paise)}</>},
          {id:"status",label:"Payment status",render:order=><>{order.status}</>},
          {id:"refunds",label:"Refunds",render:order=><>{order.refunds.length?order.refunds.map(r=><div key={r.id}>{money(r.amount_paise)} — {r.status}</div>):"—"}</>},
          {id:"support",label:"Support",render:order=><><div>{order.support_cases.map(c=><div key={c.id}>{c.status}</div>)}</div>
            <button type="button" className="secondary" onClick={()=>{setReportOrder(order.id);setDescription("");setNotice("");}}>
              Report issue
            </button>
          </>}
        ]}/>}
    {reportOrder&&<form className="payment-support-form" onSubmit={report}>
      <h3>Report an issue with order {reportOrder.slice(0,8)}</h3>
      <label htmlFor="payment-history-issue">Describe the problem</label>
      <textarea id="payment-history-issue" minLength={12} maxLength={500} required
        value={description} onChange={e=>setDescription(e.target.value)}
        placeholder="For example, my card was charged but exam access is unavailable."/>
      <div className="admin-user-actions">
        <button type="submit" className="primary" disabled={busy}>{busy?"Submitting…":"Submit issue"}</button>
        <button type="button" className="secondary" onClick={()=>setReportOrder(null)} disabled={busy}>Cancel</button>
      </div>
    </form>}
  </section>;
}
