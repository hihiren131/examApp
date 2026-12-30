"use client";
import {FormEvent,useEffect,useState} from "react";
import {api} from "@/lib/api";

type Finance={
  orders:{id:string;status:string;provider:string;course_id:number;amount_paise:number}[];
  refunds:{id:string;order_id:string;provider:string;status:string;amount_paise:number}[];
  disputes:{id:string;order_id:string;status:string;amount_paise:number}[];
  settlements:{id:string;provider:string;reference:string;net_paise:number;status:string}[];
  alerts:{id:string;severity:string;message:string;status:string}[];
};
type Support={id:string;payment_order_id:string;status:string;description:string};
type Outbox={id:string;topic:string;status:string;created_at:string};
type Journal={id:string;order_id:string;source_type:string;description:string;
  debit_paise:number;credit_paise:number;balanced:boolean;
  postings:{account:string;side:string;amount_paise:number}[]};
type Panel="overview"|"ledger"|"refunds"|"disputes"|"settlements"|"support"|"alerts"|"outbox";
const fmt=(amount:number)=>"₹"+(amount/100).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});

export default function FinanceAdmin(){
  const [data,setData]=useState<Finance|null>(null);
  const [support,setSupport]=useState<Support[]>([]);
  const [events,setEvents]=useState<Outbox[]>([]);
  const [journals,setJournals]=useState<Journal[]>([]);
  const [panel,setPanel]=useState<Panel>("overview");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [orderId,setOrderId]=useState("");
  const [amount,setAmount]=useState("");
  const [reference,setReference]=useState("");
  const [providerRefundId,setProviderRefundId]=useState("");
  const [reason,setReason]=useState("");
  const [settlementFee,setSettlementFee]=useState("0");
  const [settlementTax,setSettlementTax]=useState("0");
  const [settlementNet,setSettlementNet]=useState("");
  const [settlementId,setSettlementId]=useState("");
  async function refresh(){
    try{
      const [fin,cases,outbox,ledger]=await Promise.all([
        api<Finance>("/admin/payments/finance"),
        api<Support[]>("/admin/payments/support"),
        api<Outbox[]>("/admin/payments/outbox"),
        api<Journal[]>("/admin/payments/journals"),
      ]);
      setData(fin);setSupport(cases);setEvents(outbox);setJournals(ledger);setError("");
    }catch(e){setError(e instanceof Error?e.message:"Unable to load financial controls.");}
  }
  useEffect(()=>{void refresh();},[]);
  async function run(action:()=>Promise<unknown>,success:string){
    if(busy)return;setBusy(true);setError("");setNotice("");
    try{await action();setNotice(success);await refresh();}
    catch(e){setError(e instanceof Error?e.message:"Unable to complete this operation.");}
    finally{setBusy(false);}
  }
  function onRefund(e:FormEvent){
    e.preventDefault();
    const order=data?.orders.find(o=>o.id===orderId);
    if(!order){setError("Choose a confirmed order.");return;}
    const amountPaise=Math.round(Number(amount)*100);
    void run(()=>api("/admin/payments/orders/"+orderId+"/refunds",{
      method:"POST",body:JSON.stringify({amount_paise:amountPaise,
        reference,provider_refund_id:providerRefundId||null,reason})
    }),"Refund reference recorded. Provider verification is required before marking it successful.");
  }
  function onDispute(e:FormEvent){
    e.preventDefault();
    void run(()=>api("/admin/payments/orders/"+orderId+"/disputes",{
      method:"POST",body:JSON.stringify({provider_dispute_id:reference,
        amount_paise:Math.round(Number(amount)*100),note:reason})
    }),"Dispute logged for investigation. It has not been provider-verified.");
  }
  function onSettlement(e:FormEvent){
    e.preventDefault();
    const order=data?.orders.find(o=>o.id===orderId);
    if(!order){setError("Select a matching payment order.");return;}
    void run(()=>api("/admin/payments/settlements",{
      method:"POST",body:JSON.stringify({
        provider:order.provider,payment_order_id:order.id,
        external_reference:reference,entry_type:"payment",
        gross_paise:Math.round(Number(amount)*100),
        fee_paise:Math.round(Number(settlementFee)*100),
        tax_paise:Math.round(Number(settlementTax)*100),
        net_paise:Math.round(Number(settlementNet)*100),
        settlement_reference:settlementId||null,
      })
    }),"Settlement evidence recorded as unverified; no bank settlement was assumed.");
  }
  const paid=data?.orders.filter(o=>o.status==="paid")||[];
  const sales=paid.reduce((a,o)=>a+o.amount_paise,0);
  const refunds=data?.refunds.filter(r=>r.status==="succeeded").reduce((a,r)=>a+r.amount_paise,0)||0;
  const panels:Panel[]=["overview","ledger","refunds","disputes","settlements","support","alerts","outbox"];
  return <section className="section-card payment-finance-admin">
    <div className="staff-heading"><div><h2>Financial operations</h2>
      <p className="sub">Refund verification, accounting, disputes, settlement evidence and support.</p></div>
      <button type="button" className="secondary" disabled={busy} onClick={()=>void refresh()}>Refresh</button>
    </div>
    {error&&<p className="message" role="alert">{error}</p>}
    {notice&&<p className="message success" role="status">{notice}</p>}
    <div className="admin-user-actions payment-finance-tabs" role="group" aria-label="Payment operations views">
      {panels.map(p=><button type="button" key={p}
        className={panel===p?"primary":"secondary"} onClick={()=>{setPanel(p);setNotice("");setError("");}}>
        {p[0].toUpperCase()+p.slice(1)}</button>)}
    </div>
    {!data?<p className="sub" role="status">Loading finance records…</p>:<>
      {panel==="overview"&&<div className="payment-finance-summary">
        <div><strong>{fmt(sales)}</strong><span>Verified payment value (latest 100 orders)</span></div>
        <div><strong>{fmt(refunds)}</strong><span>Provider-confirmed refunds (latest 100)</span></div>
        <div><strong>{data.orders.filter(o=>o.status==="review").length}</strong><span>Orders requiring review</span></div>
        <div><strong>{data.alerts.length}</strong><span>Open financial alerts</span></div>
        <p className="sub">These figures are operational indicators, not bank-settled revenue or a tax report. Full ledger and settlement reconciliation requires provider evidence.</p>
      </div>}
      {panel==="ledger"&&<>
        <p className="sub">Captured payments and verified refunds produce balanced debit/credit journal pairs. Provider fees and tax settlement postings are not yet independently certified.</p>
        <div className="table-scroll"><table><thead><tr><th>Order</th><th>Event</th><th>Debit</th><th>Credit</th><th>Check</th><th>Postings</th></tr></thead><tbody>
          {journals.map(j=><tr key={j.id}><td>{j.order_id.slice(0,8)}</td>
            <td>{j.source_type}</td><td>{fmt(j.debit_paise)}</td><td>{fmt(j.credit_paise)}</td>
            <td>{j.balanced?"Balanced":"Needs review"}</td>
            <td>{j.postings.map((x,i)=><div key={i}>{x.side}: {x.account} — {fmt(x.amount_paise)}</div>)}</td>
          </tr>)}
        </tbody></table></div>
      </>}
      {panel==="refunds"&&<>
        <p className="sub">Issue the refund in the payment provider's dashboard first. This form registers its reference; only provider confirmation marks it complete. No refund is executed by this form.</p>
        <form className="payment-finance-form" onSubmit={onRefund}>
          <label>Paid order<select required value={orderId} onChange={e=>setOrderId(e.target.value)}><option value="">Select paid order</option>
            {paid.map(o=><option key={o.id} value={o.id}>{o.id.slice(0,8)} · {o.provider} · {fmt(o.amount_paise)}</option>)}
          </select></label>
          <label>Refund amount (₹)<input type="number" required min="0.01" step="0.01" value={amount} onChange={e=>setAmount(e.target.value)}/></label>
          <label>Refund reference<input required minLength={8} maxLength={80} pattern="[A-Za-z0-9_-]+" value={reference} onChange={e=>setReference(e.target.value)}/></label>
          <label>Razorpay refund ID (if Razorpay)<input maxLength={128} value={providerRefundId} onChange={e=>setProviderRefundId(e.target.value)}/></label>
          <label>Reason<input required minLength={8} maxLength={300} value={reason} onChange={e=>setReason(e.target.value)}/></label>
          <button type="submit" className="primary" disabled={busy}>{busy?"Saving…":"Record external refund"}</button>
        </form>
        <div className="table-scroll"><table><thead><tr><th>Order</th><th>Amount</th><th>Provider</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>{data.refunds.map(r=><tr key={r.id}><td>{r.order_id.slice(0,8)}</td><td>{fmt(r.amount_paise)}</td>
            <td>{r.provider}</td><td>{r.status}</td><td>{["requested","pending","review"].includes(r.status)?
              <button type="button" className="secondary" disabled={busy} onClick={()=>void run(()=>
                api("/admin/payments/refunds/"+r.id+"/verify",{method:"POST"}),"Refund status checked against provider.")}>Verify refund</button>:"—"}</td>
          </tr>)}</tbody></table></div>
      </>}
      {panel==="disputes"&&<>
        <p className="sub">Record a provider-dashboard dispute for investigation. Operator reports are explicitly unverified and do not automatically revoke access.</p>
        <form className="payment-finance-form" onSubmit={onDispute}>
          <label>Paid order<select required value={orderId} onChange={e=>setOrderId(e.target.value)}><option value="">Select paid order</option>
            {paid.map(o=><option key={o.id} value={o.id}>{o.id.slice(0,8)} · {o.provider}</option>)}</select></label>
          <label>Disputed amount (₹)<input type="number" required min="0.01" step="0.01" value={amount} onChange={e=>setAmount(e.target.value)}/></label>
          <label>Provider dispute ID<input required minLength={4} maxLength={128} pattern="[A-Za-z0-9_-]+" value={reference} onChange={e=>setReference(e.target.value)}/></label>
          <label>Evidence note<input maxLength={400} value={reason} onChange={e=>setReason(e.target.value)}/></label>
          <button type="submit" className="primary" disabled={busy}>Record dispute</button>
        </form>
        <div className="table-scroll"><table><thead><tr><th>Order</th><th>Amount</th><th>Status</th></tr></thead>
          <tbody>{data.disputes.map(d=><tr key={d.id}><td>{d.order_id.slice(0,8)}</td><td>{fmt(d.amount_paise)}</td><td>{d.status}</td></tr>)}</tbody></table></div>
      </>}
      {panel==="settlements"&&<>
        <p className="sub">Track settlement report entries without claiming they are bank-settled. Figures must reconcile to verified provider/bank statements before financial close.</p>
        <form className="payment-finance-form" onSubmit={onSettlement}>
          <label>Paid order<select required value={orderId} onChange={e=>setOrderId(e.target.value)}><option value="">Select order</option>
            {paid.map(o=><option key={o.id} value={o.id}>{o.id.slice(0,8)} · {o.provider}</option>)}</select></label>
          <label>External transaction reference<input required minLength={4} maxLength={128} value={reference} onChange={e=>setReference(e.target.value)}/></label>
          <label>Gross amount (₹)<input required type="number" min="0" step="0.01" value={amount} onChange={e=>setAmount(e.target.value)}/></label>
          <label>Provider fee (₹)<input required type="number" min="0" step="0.01" value={settlementFee} onChange={e=>setSettlementFee(e.target.value)}/></label>
          <label>Tax (₹)<input required type="number" min="0" step="0.01" value={settlementTax} onChange={e=>setSettlementTax(e.target.value)}/></label>
          <label>Net amount (₹)<input required type="number" step="0.01" value={settlementNet} onChange={e=>setSettlementNet(e.target.value)}/></label>
          <label>Provider settlement reference<input maxLength={128} value={settlementId} onChange={e=>setSettlementId(e.target.value)}/></label>
          <button type="submit" className="primary" disabled={busy}>Record unverified settlement</button>
        </form>
        <div className="table-scroll"><table><thead><tr><th>Provider</th><th>Reference</th><th>Net</th><th>Review</th></tr></thead>
          <tbody>{data.settlements.map(s=><tr key={s.id}><td>{s.provider}</td><td>{s.reference}</td>
            <td>{fmt(s.net_paise)}</td><td>{s.status}</td></tr>)}</tbody></table></div>
      </>}
      {panel==="support"&&<div className="table-scroll"><table><thead><tr><th>Order</th><th>Student message</th><th>Status</th><th>Action</th></tr></thead>
        <tbody>{support.map(c=><tr key={c.id}><td>{c.payment_order_id.slice(0,8)}</td><td>{c.description}</td>
          <td>{c.status}</td><td><select aria-label={"Update case "+c.id} value={c.status} disabled={busy}
            onChange={e=>void run(()=>api("/admin/payments/support/"+c.id,{
              method:"PUT",body:JSON.stringify({status:e.target.value})}),"Support case updated.")}>
            <option value="open">Open</option><option value="investigating">Investigating</option><option value="resolved">Resolved</option>
          </select></td></tr>)}</tbody></table></div>}
      {panel==="alerts"&&<div className="table-scroll"><table><thead><tr><th>Severity</th><th>Alert</th><th>Action</th></tr></thead>
        <tbody>{data.alerts.map(a=><tr key={a.id}><td>{a.severity}</td><td>{a.message}</td>
          <td><button type="button" className="secondary" disabled={busy} onClick={()=>void run(()=>
            api("/admin/payments/alerts/"+a.id+"/acknowledge",{method:"POST"}),"Alert acknowledged.")}>Acknowledge</button></td></tr>)}</tbody></table></div>}
      {panel==="outbox"&&<><p className="sub">Durable events for future notification subscribers; this view does not mean emails or notifications have been delivered.</p>
        <div className="table-scroll"><table><thead><tr><th>Topic</th><th>Status</th><th>Created</th></tr></thead>
          <tbody>{events.map(e=><tr key={e.id}><td>{e.topic}</td><td>{e.status}</td><td>{e.created_at}</td></tr>)}</tbody></table></div></>}
    </>}
  </section>;
}
