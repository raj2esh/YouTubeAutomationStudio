import type { ApiErrorBody } from "@/types/api";

export class ApiError extends Error {
  body: ApiErrorBody; status: number;
  constructor(status: number, body: ApiErrorBody) { super(body.message); this.status = status; this.body = body; }
  get fieldErrors(): Record<string, string> { return Object.fromEntries((this.body.details?.fields ?? []).map((f) => [f.field, f.message])); }
}

let token: string | null = null;
let tokenPromise: Promise<string> | null = null;
async function getToken(): Promise<string> {
  if (token) return token;
  tokenPromise ??= fetch("/api/v1/session").then((r) => r.json()).then((j) => (token = j.token as string)).finally(() => (tokenPromise = null));
  return tokenPromise;
}
export function resetToken() { token = null; }

async function request<T>(method: string, path: string, body?: unknown, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  if (method !== "GET") headers["X-Studio-Token"] = await getToken();
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let res: Response;
  try { res = await fetch(`/api/v1${path}`, { ...init, method, headers, body: payload }); }
  catch { throw new ApiError(0, { message: "Cannot reach the local server. Is the backend running?", category: "network", code: "offline", timestamp: new Date().toISOString(), retryable: true, suggested_action: "Start it with scripts/start.sh." }); }
  if (res.status === 403 && method !== "GET") { resetToken(); }
  if (!res.ok) {
    let err: ApiErrorBody;
    try { err = (await res.json()).error; } catch { err = { message: `Request failed (${res.status}).`, category: "internal", code: "http_error", timestamp: new Date().toISOString(), retryable: false, suggested_action: null }; }
    throw new ApiError(res.status, err);
  }
  return (await res.json()) as T;
}

export const api = {
  get: <T,>(p: string) => request<T>("GET", p),
  post: <T,>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  put: <T,>(p: string, b?: unknown) => request<T>("PUT", p, b ?? {}),
  del: <T,>(p: string) => request<T>("DELETE", p),
  upload: <T,>(p: string, form: FormData) => request<T>("POST", p, form),
};

export const mediaUrl = {
  thumb: (id: string, bust?: string | number) => `/api/v1/videos/${id}/thumbnail${bust ? `?v=${bust}` : ""}`,
  video: (id: string) => `/api/v1/videos/${id}/file`,
};

/** Upload with real progress events (fetch cannot report upload progress). */
export function uploadWithProgress<T>(path: string, form: FormData, onProgress: (loaded: number, total: number) => void): Promise<T> {
  return getToken().then((tok) => new Promise<T>((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", `/api/v1${path}`); x.setRequestHeader("X-Studio-Token", tok);
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded, e.total);
    x.onload = () => { try { const j = JSON.parse(x.responseText); x.status < 300 ? resolve(j as T) : reject(new ApiError(x.status, j.error)); } catch { reject(new ApiError(x.status, { message: "Unexpected server response.", category: "internal", code: "bad_response", timestamp: new Date().toISOString(), retryable: false, suggested_action: null })); } };
    x.onerror = () => reject(new ApiError(0, { message: "Cannot reach the local server.", category: "network", code: "offline", timestamp: new Date().toISOString(), retryable: true, suggested_action: "Check that the backend is running." }));
    x.send(form);
  }));
}
