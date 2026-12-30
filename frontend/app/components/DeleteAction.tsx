"use client";

// Use the same explicit, keyboard-accessible confirmation across staff lists.
export default function DeleteAction({name, disabled, onConfirm, assignment=false, detail}:{
  name:string;disabled:boolean;onConfirm:()=>void;assignment?:boolean;detail?:string;
}){
  const label=assignment?"Remove assignment":"Delete";
  return <button type="button" className="secondary danger" disabled={disabled}
    aria-label={label+" "+name} onClick={()=>{
      const prompt=assignment
        ? `Remove the category assignment for "${name}"? The exam itself will remain.\nશ્રેણીનું જોડાણ દૂર કરવું છે? પરીક્ષા યથાવત રહેશે.`
        : `Permanently delete "${name}"? This cannot be undone.\nકાયમ માટે કાઢી નાખવું છે? આ ક્રિયા પાછી ફેરવી શકાશે નહીં.`;
      if(window.confirm(prompt+(detail?"\n"+detail:"")))onConfirm();
    }}>{label}</button>;
}
