"use client";
import {useEffect,useState} from "react";
import {api} from "@/lib/api";
import FinanceAdmin from "./FinanceAdmin";

type ProviderConfig={code:string;name:string;configured:boolean};
type Settings={is_payment_enabled:boolean;provider:string;providers:ProviderConfig[]};
type Order={id:string;course_id:number;student_email:string;provider:string;
  status:string;amount_paise:number;attempt_count:number;created_at:string|null};
export default function PaymentAdmin(){
  const [settings,setSettings]=useState<Settings|null>(null);
  const [enabled,setEnabled]=useState(false);
  const [provider,setProvider]=useState("razorpay");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [orders,setOrders]=useState<Order[]>([]);
  const [orderError,setOrderError]=useState("");
  const [checkingId,setCheckingId]=useState<string|null>(null);
  async function loadOrders(){
    try{setOrders(await api<Order[]>("/admin/payments/orders"));setOrderError("");}
    catch(e){setOrderError(e instanceof Error?e.message:"Unable to load payment orders.");}
  }
  async function recheck(id:string){
    if(checkingId)return;
    setCheckingId(id);setOrderError("");
    try{
      await api("/admin/payments/orders/"+id+"/reconcile",{method:"POST"});
      await loadOrders();
    }catch(e){setOrderError(e instanceof Error?e.message:"Provider could not confirm this order.");}
    finally{setCheckingId(null);}
  }
  useEffect(()=>{void loadOrders();void api<Settings>("/admin/payments/settings").then(s=>{
    setSettings(s);setEnabled(s.is_payment_enabled);setProvider(s.provider);
  }).catch(e=>setError(e instanceof Error?e.message:"Could not load payment settings."));},[]);
  async function save(){
    if(busy)return;
    setBusy(true);setError("");setNotice("");
    try{
      const updated=await api<Settings>("/admin/payments/settings",{
        method:"PUT",body:JSON.stringify({is_payment_enabled:enabled,provider})
      });
      setSettings(updated);setEnabled(updated.is_payment_enabled);setProvider(updated.provider);
      setNotice("Payment settings saved. New purchases use the selected provider.");
    }catch(e){setError(e instanceof Error?e.message:"Could not save payment settings.");}
    finally{setBusy(false);}
  }
  return <section className="section-card payment-admin">
    <div className="staff-heading"><div><h2>Payment settings</h2><p className="sub">Enable checkout only after configuring a supported provider. Existing purchases retain their provider.</p></div></div>
    {!settings?<p role="status">{error||"Loading payment settings…"}</p>:<>
      <label className="catalogue-category-toggle"><input type="checkbox" checked={enabled} onChange={e=>setEnabled(e.target.checked)} disabled={busy}/> is_payment_enabled — Allow students to pay for exam sets</label>
      <label htmlFor="payment-provider">Payment provider</label>
      <select id="payment-provider" value={provider} disabled={busy} onChange={e=>setProvider(e.target.value)}>
        {settings.providers.map(p=><option key={p.code} value={p.code}>{p.name} ({p.configured?"Configured":"Credentials missing"})</option>)}
      </select>
      <p className="sub">Configure keys and webhook secrets privately in Railway. This screen never accepts or displays payment credentials. Switching providers does not need an application code change.</p>
      <div className="staff-actions"><button className="primary" type="button" onClick={()=>void save()} disabled={busy}>{busy?"Saving…":"Save payment settings"}</button></div>
      {error&&<p className="message" role="alert">{error}</p>}
      {notice&&<p className="message success" role="status">{notice}</p>}
    </>}
    <section className="payment-recovery-section">
      <div className="staff-heading">
        <div><h3>Payment recovery</h3><p className="sub">Latest 50 orders. Pending and review orders are rechecked with their original provider; no new charge is created.</p></div>
        <button type="button" className="secondary" onClick={()=>void loadOrders()} disabled={!!checkingId}>Refresh orders</button>
      </div>
      {orderError&&<p role="alert" className="message">{orderError}</p>}
      <div className="table-scroll"><table><thead><tr>
        <th>Order</th><th>Student</th><th>Amount</th><th>Provider</th><th>Status</th><th>Action</th>
      </tr></thead><tbody>
        {orders.map(o=><tr key={o.id}>
          <td><code title={o.id}>{o.id.slice(0,8)}…</code></td>
          <td>{o.student_email}</td><td>₹{(o.amount_paise/100).toFixed(2)}</td>
          <td>{o.provider}</td><td><strong>{o.status}</strong>{o.status==="review"&&<span className="sub"> · Needs review</span>}</td>
          <td>{["initiated","pending","review"].includes(o.status)?
            <button type="button" className="secondary" disabled={!!checkingId}
              onClick={()=>void recheck(o.id)}>{checkingId===o.id?"Checking…":"Recheck provider"}</button>:"—"}</td>
        </tr>)}
      </tbody></table>
      {!orders.length&&<p className="sub">No payment orders yet.</p>}</div>
    </section>
    <FinanceAdmin/>
  </section>;
}
