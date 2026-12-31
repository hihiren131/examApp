"use client";
import {ReactNode,useEffect,useId,useState} from "react";
import {ColumnOption,defaultColumns,readColumns,toggleColumn} from "@/lib/columnPreferences";

export type TableColumn<T> = ColumnOption & {label:string;render:(row:T)=>ReactNode};

export default function ConfigurableTable<T extends {id:string|number}>({
  listId,label,rows,columns,className="",emptyMessage="No records found.",storageKey
}:{
  listId:string;label:string;rows:T[];columns:TableColumn<T>[];className?:string;emptyMessage?:string;storageKey?:string;
}){
  const key=storageKey??`examapp.columns.${listId}.v1`;
  const schema=JSON.stringify(columns.map(({id,defaultHidden})=>({id,defaultHidden})));
  const [visible,setVisible]=useState(()=>defaultColumns(columns));
  const [open,setOpen]=useState(false);
  const pickerId=useId();
  useEffect(()=>{
    const options:ColumnOption[]=JSON.parse(schema);
    try{setVisible(readColumns(options,window.localStorage.getItem(key)));}
    catch{setVisible(defaultColumns(options));}
  },[key,schema]);
  function save(next:string[]){
    setVisible(next);
    try{window.localStorage.setItem(key,JSON.stringify(next));}catch{/* Preferences still work for this session. */}
  }
  const selected=columns.filter(c=>visible.includes(c.id));
  return <>
    <div className="configurable-table-toolbar">
      <button type="button" className="secondary" onClick={()=>setOpen(v=>!v)} aria-label={`Columns — ${label}`} aria-expanded={open} aria-controls={pickerId}>Columns</button>
    </div>
    {open&&<fieldset id={pickerId} className="admin-column-picker">
      <legend>Choose visible columns</legend>
      {columns.map(c=><label key={c.id} className="admin-column-option">
        <input type="checkbox" checked={visible.includes(c.id)} disabled={selected.length===1&&visible.includes(c.id)} onChange={()=>save(toggleColumn(columns,visible,c.id))}/>
        <span>{c.label}</span>
      </label>)}
      <button type="button" className="secondary" onClick={()=>save(defaultColumns(columns))}>Restore defaults</button>
    </fieldset>}
    <div className="table-scroll">
      <table aria-label={label} className={`configurable-table ${className}`}><thead><tr>{selected.map(c=><th key={c.id} scope="col">{c.label}</th>)}</tr></thead>
        <tbody>{rows.map(row=><tr key={row.id}>{selected.map(c=><td key={c.id}>{c.render(row)}</td>)}</tr>)}</tbody>
      </table>
      {!rows.length&&<p className="sub">{emptyMessage}</p>}
    </div>
  </>;
}
