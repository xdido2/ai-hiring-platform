/**
 * One fetch wrapper for both audiences. Every failure becomes an `ApiError`
 * with a stable `code`, whichever of the two error shapes the API used:
 *  - `{"error": {"code", "message"}}` from AppError (main.py);
 *  - `{"detail": [...]}` from FastAPI's own request validation (422).
 * Server messages are kept verbatim: some are written for the user
 * ("weights sum to 0.9, they must sum to 1").
 */

export type Audience = "staff" | "candidate" | "none";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly retryAfter: number | null;
  readonly fields: Record<string, string>;

  constructor(status: number, code: string, message: string, retryAfter: number | null, fields: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.retryAfter = retryAfter;
    this.fields = fields;
  }

  get isNetwork() {
    return this.status === 0;
  }
}

type TokenSource = () => string | null;

const tokens: Record<Exclude<Audience, "none">, TokenSource> = {
  staff: () => null,
  candidate: () => null,
};

let onUnauthorized: (audience: Audience) => void = () => {};

export function configureApi(opts: {
  staffToken: TokenSource;
  candidateToken: TokenSource;
  onUnauthorized: (audience: Audience) => void;
}) {
  tokens.staff = opts.staffToken;
  tokens.candidate = opts.candidateToken;
  onUnauthorized = opts.onUnauthorized;
}

interface ValidationItem {
  loc?: (string | number)[];
  msg?: string;
}

async function toError(res: Response): Promise<ApiError> {
  const retry = res.headers.get("retry-after");
  const retryAfter = retry && /^\d+$/.test(retry) ? Number(retry) : null;
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    /* not JSON: nginx error page, proxy failure */
  }
  if (body && typeof body === "object") {
    const b = body as { error?: { code?: string; message?: string }; detail?: unknown };
    if (b.error && typeof b.error === "object") {
      return new ApiError(res.status, b.error.code ?? "error", b.error.message ?? res.statusText, retryAfter);
    }
    if (Array.isArray(b.detail)) {
      const fields: Record<string, string> = {};
      for (const item of b.detail as ValidationItem[]) {
        const key = (item.loc ?? []).filter((p) => p !== "body").join(".") || "form";
        if (item.msg && !fields[key]) fields[key] = item.msg;
      }
      const first = Object.entries(fields)[0];
      return new ApiError(res.status, "validation", first ? `${first[0]}: ${first[1]}` : "invalid request", retryAfter, fields);
    }
    if (typeof b.detail === "string") return new ApiError(res.status, "error", b.detail, retryAfter);
  }
  const code = res.status === 413 ? "payload_too_large" : res.status === 429 ? "rate_limited" : "http_error";
  return new ApiError(res.status, code, res.statusText || `HTTP ${res.status}`, retryAfter);
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  form?: FormData;
  query?: Record<string, string | number | boolean | string[] | null | undefined>;
  audience?: Audience;
  signal?: AbortSignal;
  token?: string;
}

function buildUrl(path: string, query: RequestOptions["query"]) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v === null || v === undefined || v === "") continue;
    if (Array.isArray(v)) v.forEach((item) => params.append(k, item));
    else params.set(k, String(v));
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

async function send(path: string, opts: RequestOptions): Promise<Response> {
  const audience = opts.audience ?? "staff";
  const headers = new Headers();
  const token = opts.token ?? (audience === "none" ? null : tokens[audience]());
  if (token) headers.set("authorization", `Bearer ${token}`);

  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers.set("content-type", "application/json");
    body = JSON.stringify(opts.body);
  }

  let res: Response;
  try {
    res = await fetch(buildUrl(path, opts.query), {
      method: opts.method ?? (body ? "POST" : "GET"),
      headers,
      body,
      signal: opts.signal,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, "network", "network unreachable", null);
  }

  if (!res.ok) {
    const error = await toError(res);
    if (res.status === 401 && audience !== "none") onUnauthorized(audience);
    throw error;
  }
  return res;
}

export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await send(path, opts);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export const api = {
  get: <T>(path: string, opts?: Omit<RequestOptions, "method" | "body">) => request<T>(path, { ...opts, method: "GET" }),
  post: <T>(path: string, body?: unknown, opts?: Omit<RequestOptions, "method" | "body">) =>
    request<T>(path, { ...opts, method: "POST", body }),
  put: <T>(path: string, body?: unknown, opts?: Omit<RequestOptions, "method" | "body">) =>
    request<T>(path, { ...opts, method: "PUT", body }),
  patch: <T>(path: string, body?: unknown, opts?: Omit<RequestOptions, "method" | "body">) =>
    request<T>(path, { ...opts, method: "PATCH", body }),
  upload: <T>(path: string, form: FormData, opts?: Omit<RequestOptions, "method" | "form">) =>
    request<T>(path, { ...opts, method: "POST", form }),
  /** Binary responses (audio): same auth and error handling, a Blob back. */
  blob: async (path: string, opts?: Omit<RequestOptions, "method" | "body">) => (await send(path, { ...opts, method: "GET" })).blob(),
};
