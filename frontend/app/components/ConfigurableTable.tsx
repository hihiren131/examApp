"use client";
import {ReactNode,useEffect,useRef,useState} from "react";
import {ColumnOption,ColumnWidths,MAX_COLUMN_WIDTH,defaultColumnWidth,defaultColumnWidths,minColumnWidth,readColumnWidths,resizeColumn} from "@/lib/columnPreferences";

export type TableColumn<T> = ColumnOption & {render:(row:T)=>ReactNode};
type Drag={id:string;pointer:number;start:number;width:number;base:ColumnWidths};

export default function ConfigurableTable<T extends {id:string|number}>({
  listId,label,rows,columns,className="",emptyMessage="No records found."
}:{
  listId:string;label:string;rows:T[];columns:TableColumn<T>[];className?:string;emptyMessage?:string;
}){
  const key=`examapp.column-widths.${listId}.v1`;
  const schema=JSON.stringify(columns.map(({id,label,defaultWidth,minWidth})=>({id,label,defaultWidth,minWidth})));
  const [widths,setWidths]=useState<ColumnWidths>(()=>defaultColumnWidths(columns));
  const [custom,setCustom]=useState(false);
  const [dragging,setDragging]=useState<string|null>(null);
  const widthRef=useRef(widths);
  const headers=useRef<Record<string,HTMLTableCellElement|null>>({});
  const drag=useRef<Drag|null>(null);
  useEffect(()=>{
    const options:ColumnOption[]=JSON.parse(schema);
    let saved:ColumnWidths|null=null;
    try{saved=readColumnWidths(options,window.localStorage.getItem(key));}catch{/* Storage is optional. */}
    const next=saved??defaultColumnWidths(options);
    widthRef.current=next;setWidths(next);setCustom(!!saved);
  },[key,schema]);

  function apply(next:ColumnWidths,persist=false){
    widthRef.current=next;setWidths(next);setCustom(true);
    if(persist)try{window.localStorage.setItem(key,JSON.stringify(next));}catch{/* Keep in-memory widths. */}
  }
  // The untouched table fills its card. Freeze actual rendered widths at the
  // first resize so dragging remains pixel-accurate even on a large display.
  function measured():ColumnWidths{
    if(custom)return widthRef.current;
    return Object.fromEntries(columns.map(c=>[c.id,Math.round(headers.current[c.id]?.getBoundingClientRect().width||defaultColumnWidth(c))]));
  }
  function finish(pointer:number){
    if(drag.current?.pointer!==pointer)return;
    drag.current=null;setDragging(null);apply(widthRef.current,true);
  }
  const total=columns.reduce((n,c)=>n+(widths[c.id]??defaultColumnWidth(c)),0);
  return <div className="table-scroll resizable-table-scroll" tabIndex={0} aria-label={`${label} table scroll area`}>
    <table aria-label={label} className={`configurable-table resizable-table ${className} ${dragging?"is-resizing":""}`}
      style={{width:total,minWidth:custom?0:"100%"}}>
      <colgroup>{columns.map(c=><col key={c.id} style={{width:widths[c.id]??defaultColumnWidth(c)}}/>)}</colgroup>
      <thead><tr>{columns.map(c=><th key={c.id} scope="col" ref={node=>{headers.current[c.id]=node;}}>
        <span className="table-column-label">{c.label}</span>
        <span className={`column-resize-handle ${dragging===c.id?"active":""}`} role="separator" aria-orientation="vertical"
          aria-label={`Resize ${c.label} column`} aria-valuemin={minColumnWidth(c)} aria-valuemax={MAX_COLUMN_WIDTH}
          aria-valuenow={widths[c.id]??defaultColumnWidth(c)} tabIndex={0}
          title="Drag to resize · Double-click to reset · Arrow keys to resize"
          onPointerDown={event=>{
            if(event.button!==0)return;
            event.preventDefault();
            // Capture after measuring to preserve the actual existing size.
            const base=measured(),width=base[c.id]??defaultColumnWidth(c);
            drag.current={id:c.id,pointer:event.pointerId,start:event.clientX,width,base};
            event.currentTarget.setPointerCapture(event.pointerId);
            setDragging(c.id);
            apply(base);
          }}
          onPointerMove={event=>{
            const active=drag.current;
            if(!active||active.pointer!==event.pointerId||active.id!==c.id)return;
            apply(resizeColumn(columns,active.base,c.id,active.width+event.clientX-active.start));
          }}
          onPointerUp={event=>finish(event.pointerId)}
          onPointerCancel={event=>finish(event.pointerId)}
          onLostPointerCapture={event=>finish(event.pointerId)}
          onDoubleClick={event=>{event.preventDefault();apply(resizeColumn(columns,measured(),c.id,defaultColumnWidth(c)),true);}}
          onKeyDown={event=>{
            if(!["ArrowLeft","ArrowRight","Home"].includes(event.key))return;
            event.preventDefault();
            const base=measured();
            const step=event.shiftKey?40:12;
            const target=event.key==="Home"?defaultColumnWidth(c):(base[c.id]??defaultColumnWidth(c))+(event.key==="ArrowRight"?step:-step);
            apply(resizeColumn(columns,base,c.id,target),true);
          }}/>
      </th>)}</tr></thead>
      <tbody>{rows.map(row=><tr key={row.id}>{columns.map(c=><td key={c.id}>{c.render(row)}</td>)}</tr>)}</tbody>
    </table>
    {!rows.length&&<p className="sub">{emptyMessage}</p>}
  </div>;
}
