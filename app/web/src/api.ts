// Small fetch wrapper. Every error from the server comes back as {error: "..."} in plain words.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function handle<T>(r: Response): Promise<T> {
  if (r.ok) {
    const ct = r.headers.get("content-type") || "";
    return (ct.includes("application/json") ? r.json() : (r as unknown)) as Promise<T>;
  }
  let msg = `Something went wrong (${r.status}).`;
  try {
    const j = await r.json();
    if (j && j.error) msg = typeof j.error === "string" ? j.error : JSON.stringify(j.error);
    else if (j && j.detail) msg = typeof j.detail === "string" ? j.detail : "Please check the form.";
  } catch {
    /* not JSON */
  }
  if (r.status === 401 && onUnauthorized) onUnauthorized();
  throw new ApiError(r.status, msg);
}

let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(f: () => void) {
  onUnauthorized = f;
}

function qs(params?: Record<string, unknown>) {
  if (!params) return "";
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

export const api = {
  get: <T = any>(url: string, params?: Record<string, unknown>) =>
    fetch(url + qs(params), { credentials: "same-origin" }).then((r) => handle<T>(r)),
  post: <T = any>(url: string, body?: unknown, params?: Record<string, unknown>) =>
    fetch(url + qs(params), {
      method: "POST",
      credentials: "same-origin",
      headers: body instanceof FormData ? undefined : { "Content-Type": "application/json" },
      body: body instanceof FormData ? body : body === undefined ? undefined : JSON.stringify(body),
    }).then((r) => handle<T>(r)),
  put: <T = any>(url: string, body?: unknown) =>
    fetch(url, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body ?? {}),
    }).then((r) => handle<T>(r)),
  del: <T = any>(url: string, params?: Record<string, unknown>) =>
    fetch(url + qs(params), { method: "DELETE", credentials: "same-origin" }).then((r) => handle<T>(r)),
  /** Download a file (Excel, zip) through the browser. */
  download: async (url: string, params?: Record<string, unknown>, body?: unknown) => {
    const r = await fetch(url + qs(params), {
      method: body ? "POST" : "GET",
      credentials: "same-origin",
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!r.ok) await handle(r);
    const cd = r.headers.get("content-disposition") || "";
    const name = /filename="([^"]+)"/.exec(cd)?.[1] || "download";
    const blob = await r.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      URL.revokeObjectURL(a.href);
      a.remove();
    }, 1000);
  },
};

export function uuid(): string {
  const c: Crypto = window.crypto;
  if (typeof (c as any).randomUUID === "function") return (c as any).randomUUID();
  const b = c.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x: number) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

export function mins(ms: number | null | undefined): string {
  const m = (ms || 0) / 60000;
  if (m < 1 && m > 0) return `${Math.round((ms || 0) / 1000)} s`;
  if (m < 60) return `${Math.round(m)} min`;
  return `${Math.floor(m / 60)} h ${Math.round(m % 60)} min`;
}

export function when(ts: string | null | undefined): string {
  if (!ts) return "—";
  const d = new Date(ts);
  if (isNaN(d.getTime())) return ts;
  const today = new Date();
  const same = d.toDateString() === today.toDateString();
  const t = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return same ? `Today ${t}` : `${d.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" })} ${t}`;
}
