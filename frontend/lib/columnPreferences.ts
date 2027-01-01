/** Presentation-only widths. Old arrays of visible column IDs are ignored. */
export type ColumnOption = {id:string;label:string;defaultWidth?:number;minWidth?:number};
export type ColumnWidths = Record<string,number>;
export const MAX_COLUMN_WIDTH=900;
const smallIds=new Set(["id","number","year","questions","sections","exams","marks","attempts","duration","count"]);
export function minColumnWidth(column:ColumnOption):number{
  return Math.min(MAX_COLUMN_WIDTH,Math.max(64,column.minWidth??(column.id==="actions"?128:64)));
}
export function clampColumnWidth(column:ColumnOption,width:number):number{
  return Math.round(Math.min(MAX_COLUMN_WIDTH,Math.max(minColumnWidth(column),width)));
}
export function defaultColumnWidth(column:ColumnOption):number{
  const id=column.id.toLowerCase();
  const fallback=id==="actions"?230:
    id==="id"?76:smallIds.has(id)?96:
    /(^|-)id$/.test(id)?124:
    /description|explanation|question|details|memo|message|reason/.test(id)?280:
    /date|created|updated|timestamp|time/.test(id)?180:
    /email|title|name|subject|category|exam|set|actor|provider-reference|reference/.test(id)?225:
    /price|amount|status|role|type|access|currency/.test(id)?132:176;
  return clampColumnWidth(column,column.defaultWidth??Math.max(fallback,column.label.length*7+28));
}
export function defaultColumnWidths(columns:ColumnOption[]):ColumnWidths{
  return Object.fromEntries(columns.map(c=>[c.id,defaultColumnWidth(c)]));
}
export function readColumnWidths(columns:ColumnOption[],stored:string|null):ColumnWidths|null{
  try{
    const value:unknown=stored===null?null:JSON.parse(stored);
    if(value&&typeof value==="object"&&!Array.isArray(value)){
      const preferences=value as Record<string,unknown>;
      const valid=columns.filter(c=>typeof preferences[c.id]==="number"&&Number.isFinite(preferences[c.id]));
      if(valid.length){
        return {...defaultColumnWidths(columns),...Object.fromEntries(valid.map(c=>[c.id,clampColumnWidth(c,preferences[c.id] as number)]))};
      }
    }
  }catch{/* Malformed or unavailable storage: use normal defaults. */}
  return null;
}
export function resizeColumn(columns:ColumnOption[],widths:ColumnWidths,id:string,width:number):ColumnWidths{
  const column=columns.find(c=>c.id===id);
  if(!column||!Number.isFinite(width))return widths;
  return {...widths,[id]:clampColumnWidth(column,width)};
}
