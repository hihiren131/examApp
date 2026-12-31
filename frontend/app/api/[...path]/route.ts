// Same-origin API gateway. The backend URL exists only on the server.
import { NextRequest } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const roots = new Set(["auth", "admin", "staff", "student", "health", "ready", "catalogue", "payments"]);

function jsonError(status: number, detail: string) {
  return Response.json({ detail }, { status, headers: { "Cache-Control": "no-store" } });
}

async function proxy(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  if (!path.length || !roots.has(path[0]) || path.some(part => !/^[A-Za-z0-9_-]+$/.test(part))) {
    return jsonError(404, "API route not found.");
  }

  try {
    const backend = new URL(process.env.BACKEND_URL || "http://127.0.0.1:8000");
    if (!["http:", "https:"].includes(backend.protocol) || backend.username || backend.password ||
        backend.pathname !== "/" || backend.search || backend.hash) {
      return jsonError(503, "API service is not configured.");
    }
    const target = new URL("/" + path.map(encodeURIComponent).join("/"), backend);
    target.search = request.nextUrl.search;

    // Forward just the headers the API needs. Never trust forwarded hosts or
    // substitute the browser's Origin; FastAPI verifies it for mutations.
    const headers = new Headers();
    for (const name of ["cookie", "origin", "content-type", "accept", "x-razorpay-signature", "x-webhook-signature", "x-webhook-timestamp", "x-razorpay-event-id", "idempotency-key"]) {
      const value = request.headers.get(name);
      if (value !== null) headers.set(name, value);
    }

    // Railway's public ingress supplies X-Real-IP; never forward a client
    // supplied x-exam-client-ip or arbitrary X-Forwarded-For chain.
    const edgeIp = request.headers.get("x-real-ip");
    if (edgeIp) headers.set("x-exam-client-ip", edgeIp);

    const isSetWrite = !["GET", "HEAD"].includes(request.method) &&
      ((path[0] === "staff" && path[1] === "exam-sets") ||
       (path[0] === "admin" && path[1] === "catalogue" && path[2] === "courses"));
    const limit = 3 * 1024 * 1024;
    if (isSetWrite && Number(request.headers.get("content-length") || 0) > limit) {
      return jsonError(413, "Exam set request is too large.");
    }
    const isWorkbookUpload = request.method === "POST" && path.join("/") === "staff/exam-workbook/preview";
    const workbookLimit = 5 * 1024 * 1024;
    let body: ArrayBuffer | undefined;
    if (isWorkbookUpload) {
      if (Number(request.headers.get("content-length") || 0) > workbookLimit) {
        return jsonError(413, "Excel workbook must be 5 MiB or smaller.");
      }
      // Bound uploads even when the caller doesn't send Content-Length.
      const reader = request.body?.getReader();
      const chunks: Uint8Array[] = [];
      let size = 0;
      if (reader) {
        try {
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            size += value.byteLength;
            if (size > workbookLimit) {
              await reader.cancel();
              return jsonError(413, "Excel workbook must be 5 MiB or smaller.");
            }
            chunks.push(value);
          }
        } finally { reader.releaseLock(); }
      }
      body = new ArrayBuffer(size);
      const view = new Uint8Array(body);
      let offset = 0;
      for (const chunk of chunks) { view.set(chunk, offset); offset += chunk.byteLength; }
    } else if (!["GET", "HEAD"].includes(request.method)) {
      body = await request.arrayBuffer();
    }
    if (isSetWrite && body && body.byteLength > limit) return jsonError(413, "Exam set request is too large.");
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(60_000),
    });
    // All API routes use exact paths; never follow or relay an upstream redirect.
    if (upstream.status >= 300 && upstream.status < 400) {
      return jsonError(502, "Unexpected API redirect.");
    }
    const responseHeaders = new Headers({ "Cache-Control": "no-store" });
    const retryAfter = upstream.headers.get("retry-after");
    if (retryAfter) responseHeaders.set("Retry-After", retryAfter);
    const contentType = upstream.headers.get("content-type");
    if (contentType) responseHeaders.set("content-type", contentType);
    const disposition = upstream.headers.get("content-disposition");
    if (disposition && path[0] === "staff" &&
        (path.join("/") === "staff/exam-workbook/template" ||
         (path[1] === "exams" && path[3] === "workbook" && path.length === 4))) {
      responseHeaders.set("content-disposition", disposition);
    }
    const noSniff = upstream.headers.get("x-content-type-options");
    if (noSniff) responseHeaders.set("x-content-type-options", noSniff);
    for (const cookie of upstream.headers.getSetCookie()) responseHeaders.append("set-cookie", cookie);
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch (error) {
    // Do not expose private hostnames or secrets to the browser.
    console.error("Backend API request failed:", error instanceof Error ? error.name : "unknown error");
    return jsonError(503, "The exam service is temporarily unavailable. Please retry.");
  }
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const DELETE = proxy;
