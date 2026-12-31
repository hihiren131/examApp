const API = "/api";
export const SESSION_EXPIRED_EVENT = "examapp:session-expired";
let authEpoch = 0;
export function advanceAuthEpoch(){authEpoch++;}


export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const epoch = authEpoch;
  const response = await fetch(`${API}${path}`, {
    ...options,
    credentials: "include",
    cache: "no-store",
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if(response.status===401 && epoch===authEpoch && typeof window!=="undefined" &&
      (/^\/(admin|staff|student)\//.test(path)||path==="/auth/session"||path==="/auth/activity")){
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    }
    const detail = data.detail;
    throw new Error(typeof detail === "string" ? detail :
      Array.isArray(detail) ? detail.map(d => d.msg).join("; ") :
      "Something went wrong. Please try again.");
  }
  return data as T;
}
