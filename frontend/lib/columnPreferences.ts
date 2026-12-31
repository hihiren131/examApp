export type ColumnOption = {id:string;defaultHidden?:boolean};

export function defaultColumns(columns:ColumnOption[]):string[]{
  const visible=columns.filter(c=>!c.defaultHidden).map(c=>c.id);
  return visible.length?visible:columns.slice(0,1).map(c=>c.id);
}

export function readColumns(columns:ColumnOption[],stored:string|null):string[]{
  try{
    const value:unknown=stored===null?null:JSON.parse(stored);
    if(Array.isArray(value)){
      const visible=columns.filter(c=>value.includes(c.id)).map(c=>c.id);
      if(visible.length)return visible;
    }
  }catch{/* Use defaults for malformed or obsolete preferences. */}
  return defaultColumns(columns);
}

export function toggleColumn(columns:ColumnOption[],visible:string[],id:string):string[]{
  if(!columns.some(c=>c.id===id)||(visible.length===1&&visible.includes(id)))return visible;
  return columns.filter(c=>c.id===id?!visible.includes(id):visible.includes(c.id)).map(c=>c.id);
}
