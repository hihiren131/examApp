"use client";
import {useEffect,useState} from "react";
import {api} from "@/lib/api";

type ProviderConfig={code:string;name:string;configured:boolean};
type Settings={is_payment_enabled:boolean;provider:string;providers:ProviderConfig[]};
export default function PaymentAdmin(){
  const [settings,setSettings]=useState<Settings|null>(null);
  const [enabled,setEnabled]=useState(false);
  const [provider,setProvider]=useState("razorpay");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  useEffect(()=>{void api<Settings>("/admin/payments/settings").then(s=>{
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
  </section>;
}
