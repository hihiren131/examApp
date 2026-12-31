const API = "/api";
export const SESSION_EXPIRED_EVENT = "examapp:session-expired";
let authEpoch = 0;
export function advanceAuthEpoch(){authEpoch++;}

export class ApiError extends Error {
  constructor(message:string, public readonly details:string[]=[]){super(message);this.name="ApiError";}
}

async function authenticatedFetch(path:string, options:RequestInit={}):Promise<Response>{
  const epoch=authEpoch;
  const response=await fetch(`${API}${path}`,{
    ...options,
    credentials:"include",
    cache:"no-store",
    headers:{"Content-Type":"application/json", ...options.headers},
  });
  if(!response.ok){
    if(response.status===401 && epoch===authEpoch && typeof window!=="undefined" &&
      (/^\/(admin|staff|student)\//.test(path)||path==="/auth/session"||path==="/auth/activity")){
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    }
    const data=await response.json().catch(()=>({}));
    const detail=data.detail;
    const details=Array.isArray(detail)?detail.map(d=>typeof d?.msg==="string"?d.msg:"Invalid request."):[];
    throw new ApiError(typeof detail==="string"?detail:details.length?details.join("; "):
      "Something went wrong. Please try again.", details);
  }
  return response;
}

export async function api<T>(path:string, options:RequestInit={}):Promise<T>{
  const response=await authenticatedFetch(path,options);
  const data=await response.json().catch(()=>({}));
  return data as T;
}

export async function downloadExcel(path:string, filename:string){
  const response=await authenticatedFetch(path);
  if(!response.headers.get("content-type")?.startsWith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")){
    throw new Error("The server did not return an Excel workbook.");
  }
  const url=URL.createObjectURL(await response.blob());
  const link=document.createElement("a");
  link.href=url;link.download=filename;
  document.body.appendChild(link);
  link.click();link.remove();
  // Let the browser consume the object URL before releasing it.
  window.setTimeout(()=>URL.revokeObjectURL(url),1000);
}
