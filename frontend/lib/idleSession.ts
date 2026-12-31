"use client";
import {useEffect, useRef} from "react";
import {api, SESSION_EXPIRED_EVENT} from "./api";

type Status={remaining_seconds:number;idle_timeout_seconds:number};
const HEARTBEAT_MS=10_000;
const MAX_DELAY_MS=15_000;

/**
 * Only genuine input refreshes the server session. Read-only polling, the exam
 * timer and a focus/visibility check do not extend it. The server is authoritative
 * (including across tabs, reloads and suspended browsers).
 */
export function useIdleSession(active:boolean,onExpire:()=>void){
  const expireRef=useRef(onExpire);
  expireRef.current=onExpire;
  useEffect(()=>{
    if(!active)return;
    let disposed=false,inFlight=false;
    let deadline=Date.now()+300_000;
    let lastInput=0,sentInput=0,lastSend=0;
    let expiryTimer:ReturnType<typeof setTimeout>|undefined;
    let activityTimer:ReturnType<typeof setTimeout>|undefined;
    const controller=new AbortController();

    function expire(){
      if(disposed)return;
      disposed=true;
      clearTimeout(expiryTimer);clearTimeout(activityTimer);
      controller.abort();
      expireRef.current();
    }
    function scheduleExpiry(delay:number){
      clearTimeout(expiryTimer);
      if(!disposed)expiryTimer=setTimeout(()=>void check(),Math.max(100,delay));
    }
    function apply(status:Status){
      if(disposed)return;
      if(status.remaining_seconds<=0){expire();return;}
      deadline=Date.now()+status.remaining_seconds*1000;
      scheduleExpiry(status.remaining_seconds*1000);
    }
    function scheduleActivity(){
      clearTimeout(activityTimer);
      if(disposed||lastInput<=sentInput)return;
      activityTimer=setTimeout(()=>void send(),Math.max(0,lastSend+HEARTBEAT_MS-Date.now()));
    }
    async function check(){
      if(disposed)return;
      if(inFlight){scheduleExpiry(250);return;}
      inFlight=true;
      try{
        apply(await api<Status>("/auth/session",{signal:controller.signal}));
      }catch{
        // On expiry, fail closed if the server is unreachable. Before then retry.
        if(!disposed){
          if(Date.now()>=deadline)expire();
          else scheduleExpiry(Math.min(2000,deadline-Date.now()));
        }
      }finally{inFlight=false;scheduleActivity();}
    }
    async function send(){
      if(disposed||lastInput<=sentInput)return;
      if(inFlight){activityTimer=setTimeout(()=>void send(),250);return;}
      const now=Date.now(),input=lastInput;
      if(now-input>MAX_DELAY_MS){sentInput=input;return;}
      const elapsed_seconds=Math.max(0,Math.min(15,Math.floor((now-input)/1000)));
      sentInput=input;lastSend=now;inFlight=true;
      try{
        apply(await api<Status>("/auth/activity",{
          method:"POST",body:JSON.stringify({elapsed_seconds}),signal:controller.signal
        }));
      }catch{
        if(!disposed&&Date.now()>=deadline)void checkAfterFailure();
      }finally{inFlight=false;scheduleActivity();}
    }
    function checkAfterFailure(){scheduleExpiry(100);}
    function input(event:Event){
      if(disposed||!event.isTrusted||document.hidden)return;
      lastInput=Date.now();
      scheduleActivity();
    }
    function focus(){if(!document.hidden&&!disposed)void check();}
    const events=["pointerdown","pointermove","keydown","wheel","touchstart"] as const;
    for(const event of events)window.addEventListener(event,input,{passive:true});
    window.addEventListener("focus",focus);
    document.addEventListener("visibilitychange",focus);
    window.addEventListener(SESSION_EXPIRED_EVENT,expire);
    void check();
    return ()=>{
      disposed=true;
      controller.abort();
      clearTimeout(expiryTimer);clearTimeout(activityTimer);
      for(const event of events)window.removeEventListener(event,input);
      window.removeEventListener("focus",focus);
      document.removeEventListener("visibilitychange",focus);
      window.removeEventListener(SESSION_EXPIRED_EVENT,expire);
    };
  },[active]);
}
