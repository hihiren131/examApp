"use client";
import {useEffect,useState} from "react";
import {api} from "@/lib/api";

type CheckoutResponse={
  payment_id:string;provider:string;amount_paise:number;currency:string;
  checkout:{checkout:string;key_id?:string;order_id?:string;payment_session_id?:string;mode?:string};
};
type PaymentState="initiated"|"pending"|"review"|"paid"|"failed"|"expired";
type Status={status:PaymentState;course_id:number};
type RazorpayInstance={open:()=>void};
type RazorpayConstructor=new (options:Record<string,unknown>)=>RazorpayInstance;
type CashfreeInstance={checkout:(options:{paymentSessionId:string;redirectTarget:string})=>Promise<unknown>};
type CashfreeFactory=(options:{mode:string})=>CashfreeInstance;
declare global { interface Window { Razorpay?:RazorpayConstructor; Cashfree?:CashfreeFactory } }

function script(src:string):Promise<void>{
  return new Promise((resolve,reject)=>{
    const existing=document.querySelector<HTMLScriptElement>('script[src="'+src+'"]');
    if(existing?.dataset.loaded==="true"){resolve();return;}
    const tag=existing||document.createElement("script");
    const ready=()=>{tag.dataset.loaded="true";resolve();};
    const failed=()=>reject(new Error("Unable to load secure payment checkout."));
    tag.addEventListener("load",ready,{once:true});
    tag.addEventListener("error",failed,{once:true});
    if(!existing){tag.src=src;tag.async=true;document.head.appendChild(tag);}
  });
}

function storedRequestKey(courseId:number){
  const key="examapp.payment.request."+courseId;
  try {
    let value=window.sessionStorage.getItem(key);
    if(!value){value=crypto.randomUUID();window.sessionStorage.setItem(key,value);}
    return value;
  } catch { return crypto.randomUUID(); }
}
function clearRequestKey(courseId:number){
  try {window.sessionStorage.removeItem("examapp.payment.request."+courseId);} catch {}
}

export default function PaymentCheckout({courseId,onSuccess}:{courseId:number;onSuccess:()=>Promise<void>}){
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState("");
  const [pending,setPending]=useState<string|null>(null);
  const [paymentState,setPaymentState]=useState<PaymentState|null>(null);
  const [loadingPending,setLoadingPending]=useState(true);
  const [lookupFailed,setLookupFailed]=useState(false);
  const [supportOpen,setSupportOpen]=useState(false);
  const [supportText,setSupportText]=useState("");
  const [supportBusy,setSupportBusy]=useState(false);
  const [supportNotice,setSupportNotice]=useState("");
  async function reportIssue(event:React.FormEvent){
    event.preventDefault();
    if(!pending||supportBusy)return;
    setSupportBusy(true);setSupportNotice("");
    try{
      await api("/student/payments/"+pending+"/support",{
        method:"POST",body:JSON.stringify({description:supportText})
      });
      setSupportOpen(false);setSupportText("");
      setSupportNotice("Your payment support request was recorded. Please do not pay again while this order is being checked.");
    }catch(e){setSupportNotice(e instanceof Error?e.message:"Could not submit payment issue.");}
    finally{setSupportBusy(false);}
  }
  useEffect(()=>{
    let active=true;
    setLoadingPending(true);setLookupFailed(false);setPending(null);setPaymentState(null);
    void api<{payment_id:string|null;status:PaymentState|null}>("/student/payments/courses/"+courseId+"/latest")
      .then(result=>{if(active){
        setPending(result.payment_id);setPaymentState(result.status);
        if(result.payment_id)setMessage("An earlier payment is being verified. Do not pay again.");
      }})
      .catch(()=>{if(active){setLookupFailed(true);setMessage("Could not check your previous payment. Refresh before purchasing.");}})
      .finally(()=>{if(active)setLoadingPending(false);});
    return ()=>{active=false;};
  },[courseId]);

  async function confirm(orderId:string,body:Record<string,string>={}){
    const result=await api<Status>("/student/payments/"+orderId+"/confirm",{
      method:"POST",body:JSON.stringify(body)
    });
    setPaymentState(result.status);
    if(result.status==="paid"){
      clearRequestKey(courseId);
      setPending(null);
      setMessage("Payment verified. Your exam set is unlocked.");
      await onSuccess();
    }else if(result.status==="expired"||result.status==="failed"){
      clearRequestKey(courseId);
      setPending(null);
      setMessage("The provider confirmed this order has ended. You can start a new checkout.");
    }else{
      setPending(orderId);
      setMessage("Your payment is being verified. You can check again; please do not pay twice.");
    }
  }

  async function pay(){
    if(busy||loadingPending||lookupFailed||pending)return;setBusy(true);setMessage("");
    try{
      // Load the gateway SDK before creating a chargeable order. If the script
      // is blocked, no pending order should be left behind.
      const settings=await api<{is_payment_enabled:boolean;provider:string|null}>("/payments/settings");
      if(!settings.is_payment_enabled)throw new Error("Payments are currently disabled.");
      if(settings.provider==="razorpay")await script("https://checkout.razorpay.com/v1/checkout.js");
      else if(settings.provider==="cashfree")await script("https://sdk.cashfree.com/js/v3/cashfree.js");
      else throw new Error("Payment provider is not configured.");
      const result=await api<CheckoutResponse>("/student/payments/courses/"+courseId+"/checkout",{
        method:"POST",headers:{"Idempotency-Key":storedRequestKey(courseId)}
      });
      setPending(result.payment_id);
      if(result.provider==="razorpay"){
        await script("https://checkout.razorpay.com/v1/checkout.js");
        if(!window.Razorpay||!result.checkout.key_id||!result.checkout.order_id)throw new Error("Razorpay checkout is unavailable.");
        const handler=async (payload:Record<string,string>)=>{
          setBusy(true);
          try{
            await confirm(result.payment_id,{payment_id:payload.razorpay_payment_id,signature:payload.razorpay_signature});
          }catch(e){setMessage(e instanceof Error?e.message:"Unable to confirm payment. Check payment status.");}
          finally{setBusy(false);}
        };
        new window.Razorpay({
          key:result.checkout.key_id,amount:result.amount_paise,currency:"INR",
          order_id:result.checkout.order_id,name:"examApp",description:"Exam set access",
          handler,modal:{ondismiss:()=>setMessage("Checkout closed. If money was debited, check payment status.")},
        }).open();
      }else if(result.provider==="cashfree"){
        await script("https://sdk.cashfree.com/js/v3/cashfree.js");
        if(!window.Cashfree||!result.checkout.payment_session_id)throw new Error("Cashfree checkout is unavailable.");
        await window.Cashfree({mode:result.checkout.mode||"sandbox"}).checkout({
          paymentSessionId:result.checkout.payment_session_id,redirectTarget:"_modal"
        });
        await confirm(result.payment_id);
      }else{throw new Error("Unsupported payment provider.");}
    }catch(e){
      setMessage(e instanceof Error?e.message:"Unable to start checkout.");
      // A lost provider response could still have created an order. Never
      // offer another charge before asking our own server about it.
      try{
        const result=await api<{payment_id:string|null;status:PaymentState|null}>("/student/payments/courses/"+courseId+"/latest");
        setPending(result.payment_id);setPaymentState(result.status);
      }catch{setLookupFailed(true);}
    }
    finally{setBusy(false);}
  }

  async function check(){
    if(!pending||busy)return;setBusy(true);setMessage("");
    try{
      if(paymentState==="initiated"){
        const state=await api<Status>("/student/payments/"+pending+"/confirm",{method:"POST",body:"{}"});
        setPaymentState(state.status);
        if(state.status==="paid"){clearRequestKey(courseId);setPending(null);await onSuccess();}
        else if(state.status==="failed"||state.status==="expired"){clearRequestKey(courseId);setPending(null);}
        else setMessage("Provider confirmation is still pending; the server will retry automatically.");
      }else await confirm(pending);
    }
    catch(e){setMessage(e instanceof Error?e.message:"Unable to verify payment right now.");}
    finally{setBusy(false);}
  }

  return <div className="payment-checkout">
    <button className="catalogue-solid" type="button" disabled={busy||loadingPending||lookupFailed||!!pending} onClick={()=>void pay()}>
      {loadingPending?"Checking payment history…":busy?"Processing…":pending?"Payment awaiting verification":"Pay securely & unlock"}
    </button>
    {pending&&<button className="secondary" type="button" disabled={busy} onClick={()=>void check()}>Check payment status</button>}
    {pending&&<button className="secondary" type="button" onClick={()=>setSupportOpen(v=>!v)}>
      {supportOpen?"Close issue form":"Report a payment issue"}
    </button>}
    {pending&&supportOpen&&<form className="payment-support-form" onSubmit={reportIssue}>
      <label htmlFor="payment-support-description">Describe the payment issue</label>
      <textarea id="payment-support-description" required minLength={12} maxLength={500}
        value={supportText} onChange={e=>setSupportText(e.target.value)}
        placeholder="For example, money was debited but exam access is still locked."/>
      <button className="primary" type="submit" disabled={supportBusy}>
        {supportBusy?"Submitting…":"Submit support request"}
      </button>
    </form>}
    {supportNotice&&<p className="catalogue-note" role="status">{supportNotice}</p>}
    {message&&<p className="catalogue-note" role="status">{message}</p>}
    <p className="sub">Access is granted only after the payment provider confirms successful payment. Never pay twice for a pending order.</p>
  </div>;
}
