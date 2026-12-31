"use client";
import ConfigurableTable from "./ConfigurableTable";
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
        <ConfigurableTable listId="finance-ledger" label="Payment ledger" rows={journals} columns={[
          {id:"order",label:"Order",render:j=><>{j.order_id.slice(0,8)}</>},
          {id:"event",label:"Event",render:j=><>{j.source_type}</>},
          {id:"debit",label:"Debit",render:j=><>{fmt(j.debit_paise)}</>},
          {id:"credit",label:"Credit",render:j=><>{fmt(j.credit_paise)}</>},
          {id:"check",label:"Check",render:j=><>{j.balanced?"Balanced":"Needs review"}</>},
          {id:"postings",label:"Postings",render:j=><>{j.postings.map((x,i)=><div key={i}>{x.side}: {x.account} — {fmt(x.amount_paise)}</div>)}</>}
        ]}/>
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
        <ConfigurableTable listId="finance-refunds" label="Refunds" rows={data.refunds} columns={[
          {id:"order",label:"Order",render:r=><>{r.order_id.slice(0,8)}</>},
          {id:"amount",label:"Amount",render:r=><>{fmt(r.amount_paise)}</>},
          {id:"provider",label:"Provider",render:r=><>{r.provider}</>},
          {id:"status",label:"Status",render:r=><>{r.status}</>},
          {id:"actions",label:"Action",render:r=><>{["requested","pending","review"].includes(r.status)?
              <button type="button" className="secondary" disabled={busy} onClick={()=>void run(()=>
                api("/admin/payments/refunds/"+r.id+"/verify",{method:"POST"}),"Refund status checked against provider.")}>Verify refund</button>:"—"}</>}
        ]}/>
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
        <ConfigurableTable listId="finance-disputes" label="Disputes" rows={data.disputes} columns={[
          {id:"order",label:"Order",render:d=><>{d.order_id.slice(0,8)}</>},
          {id:"amount",label:"Amount",render:d=><>{fmt(d.amount_paise)}</>},
          {id:"status",label:"Status",render:d=><>{d.status}</>}
        ]}/>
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
        <ConfigurableTable listId="finance-settlements" label="Settlements" rows={data.settlements} columns={[
          {id:"provider",label:"Provider",render:s=><>{s.provider}</>},
          {id:"reference",label:"Reference",render:s=><>{s.reference}</>},
          {id:"net",label:"Net",render:s=><>{fmt(s.net_paise)}</>},
          {id:"review",label:"Review",render:s=><>{s.status}</>}
        ]}/>
      </>}
      {panel==="support"&&<ConfigurableTable listId="finance-support" label="Payment support" rows={support} columns={[
          {id:"order",label:"Order",render:c=><>{c.payment_order_id.slice(0,8)}</>},
          {id:"message",label:"Student message",render:c=><>{c.description}</>},
          {id:"status",label:"Status",render:c=><>{c.status}</>},
          {id:"actions",label:"Action",render:c=><><select aria-label={"Update case "+c.id} value={c.status} disabled={busy}
            onChange={e=>void run(()=>api("/admin/payments/support/"+c.id,{
              method:"PUT",body:JSON.stringify({status:e.target.value})}),"Support case updated.")}>
            <option value="open">Open</option><option value="investigating">Investigating</option><option value="resolved">Resolved</option>
          </select></>}
        ]}/>}
      {panel==="alerts"&&<ConfigurableTable listId="finance-alerts" label="Financial alerts" rows={data.alerts} columns={[
          {id:"severity",label:"Severity",render:a=><>{a.severity}</>},
          {id:"alert",label:"Alert",render:a=><>{a.message}</>},
          {id:"actions",label:"Action",render:a=><><button type="button" className="secondary" disabled={busy} onClick={()=>void run(()=>
            api("/admin/payments/alerts/"+a.id+"/acknowledge",{method:"POST"}),"Alert acknowledged.")}>Acknowledge</button></>}
        ]}/>}
      {panel==="outbox"&&<><p className="sub">Durable events for future notification subscribers; this view does not mean emails or notifications have been delivered.</p>
        <ConfigurableTable listId="finance-outbox" label="Payment outbox" rows={events} columns={[
          {id:"topic",label:"Topic",render:e=><>{e.topic}</>},
          {id:"status",label:"Status",render:e=><>{e.status}</>},
          {id:"created",label:"Created",render:e=><>{e.created_at}</>}
        ]}/></>}
    </>}
  </section>;
}
