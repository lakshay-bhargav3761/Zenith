export class ApiError extends Error {
  status: number;
  data: unknown;
  constructor(status: number, message: string, data?: unknown) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

const BASE = "/api/v1";

/** fetch, with a readable reason when the server cannot be reached at all. */
async function reach(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, init);
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new Error("Zenith could not be reached. Check your connection and try again.");
  }
}

type Options = Omit<RequestInit, "body"> & { body?: unknown; raw?: boolean };

export async function api<T = unknown>(path: string, opts: Options = {}): Promise<T> {
  const { body, raw, headers, ...rest } = opts;
  const isForm = body instanceof FormData || body instanceof Blob || body instanceof ArrayBuffer;
  const res = await reach(path.startsWith("http") || path.startsWith("/api") ? path : BASE + path, {
    credentials: "include",
    ...rest,
    headers: {
      "X-Zenith-Client": "web",
      ...(body !== undefined && !isForm ? { "Content-Type": "application/json" } : {}),
      ...headers,
    },
    body: body === undefined ? undefined : isForm ? (body as BodyInit) : JSON.stringify(body),
  });
  if (!res.ok) {
    let data: any = null;
    try {
      data = await res.json();
    } catch {
      /* not JSON */
    }
    const msg = typeof data?.detail === "string" ? data.detail : Array.isArray(data?.detail) && data.detail[0]?.msg ? String(data.detail[0].msg).replace(/^Value error, /, "") : res.status === 429 ? "Too many requests. Please slow down." : `Request failed (${res.status})`;
    throw new ApiError(res.status, msg, data);
  }
  if (raw) return res as unknown as T;
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("content-type") ?? "";
  return (ct.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export const get = <T,>(p: string) => api<T>(p);
export const post = <T,>(p: string, body?: unknown) => api<T>(p, { method: "POST", body: body ?? {} });
export const put = <T,>(p: string, body?: unknown) => api<T>(p, { method: "PUT", body: body ?? {} });
export const patch = <T,>(p: string, body?: unknown) => api<T>(p, { method: "PATCH", body: body ?? {} });
export const del = <T,>(p: string, body?: unknown) => api<T>(p, { method: "DELETE", body });

export function qs(params: Record<string, unknown>): string {
  const s = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  });
  const str = s.toString();
  return str ? `?${str}` : "";
}

/** Download a server-generated file (export, data archive) through an authenticated request. */
export async function download(path: string, fallbackName: string) {
  const res = await api<Response>(path, { raw: true });
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(cd)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
