// Thin typed client for the ClipForge REST API. Authentication is an httpOnly
// session cookie set by the server; no secrets are ever stored in the browser.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(method: string, path: string, body?: unknown, isForm = false): Promise<T> {
  const headers: Record<string, string> = { "X-Requested-With": "ClipForge" };
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  const res = await fetch(path, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.errors ?? j.detail ?? j);
    } catch {
      /* non-JSON error */
    }
    if (res.status === 401 && path !== "/api/auth/login") window.dispatchEvent(new Event("clipforge:unauthorized"));
    throw new ApiError(res.status, msg);
  }
  const ct = res.headers.get("content-type") ?? "";
  if (ct.includes("application/json")) return (await res.json()) as T;
  return (await res.blob()) as unknown as T;
}

export const api = {
  get: <T>(p: string) => request<T>("GET", p),
  post: <T>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  put: <T>(p: string, b?: unknown) => request<T>("PUT", p, b ?? {}),
  patch: <T>(p: string, b?: unknown) => request<T>("PATCH", p, b ?? {}),
  del: <T>(p: string) => request<T>("DELETE", p),
  form: <T>(p: string, f: FormData) => request<T>("POST", p, f, true),
  blob: (p: string, b: unknown) => request<Blob>("POST", p, b),
};

// ------------------------------------------------------------------ types
export type Status =
  | "queued" | "processing" | "completed" | "needs_review" | "failed" | "approved" | "exported" | "rejected";

export interface Region { x: number; y: number; w: number; h: number; label: string; method?: string; score?: number }

export interface QcCheck { id: string; label: string; status: "pass" | "warn" | "fail"; detail: string; heuristic: boolean }

export interface Asset {
  id: number; kind: string; name: string; original_filename: string; project_id: number | null;
  collection_id: number | null; parent_id: number | null; mime: string; format: string; width: number;
  height: number; native_width: number | null; native_height: number | null; upscaled: boolean;
  upscale_method: string; dpi: number | null; size_bytes: number; has_alpha: boolean; transparent_ratio: number;
  sha256: string; sequence: number; status: Status; watermarked: boolean; regions: Region[];
  qc: { checks?: QcCheck[]; result?: string; decision?: string; note?: string };
  meta: Record<string, any>; file_url: string; thumb_url: string | null; created_at: string;
}

export interface StageState { status: Status; updated_at: string | null; note: string }

export interface Collection {
  id: number; project_id: number; name: string; slug: string; description: string; theme: string; season: string;
  palette: string[]; target_count: number; position: number; status: Status; workflow: Record<string, StageState>;
  settings: Record<string, any>; counts: Record<string, number>; created_at: string;
}

export interface Project {
  id: number; name: string; slug: string; description: string; status: string; palette: string[];
  collections: Collection[]; created_at: string;
}

export interface Job {
  id: number; type: string; status: Status; params: Record<string, any>; result: Record<string, any>;
  error: string; progress: number; attempts: number; collection_id: number | null; created_by: string;
  created_at: string; started_at: string | null; finished_at: string | null;
}

export interface Listing {
  id: number; collection_id: number; collection: string; marketplace: string; status: string; source: string;
  fields: Record<string, any>; issues?: string[]; created_at: string; updated_at: string;
}

export interface Meta {
  statuses: string[]; workflow_stages: { key: string; label: string }[]; seasons: string[];
  separation_methods: string[]; background_methods: string[]; ai_background_available: boolean; rembg_model: string;
  enhance_presets: string[]; upscale_provider: string; pattern_layouts: string[]; pattern_sizes: string[];
  paper_styles: string[]; paper_textures: string[]; marketplaces: Record<string, string>;
  scopes: Record<string, string>; agent_roles: Record<string, string[]>;
  limits: { max_upload_mb: number; max_files_per_upload: number; max_output_pixels: number };
}

export interface Me { kind: string; id: number; email?: string; name?: string; role?: string; scopes: string[] }

export const TERMINAL: Status[] = ["completed", "failed", "needs_review", "approved", "exported"];

export function fmtBytes(n: number): string {
  if (!n) return "0 B";
  const u = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.min(u.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
  return `${(n / 1024 ** i).toFixed(i ? 1 : 0)} ${u[i]}`;
}

export function fmtDate(s: string | null | undefined): string {
  if (!s) return "—";
  const d = new Date(s.endsWith("Z") || s.includes("+") ? s : s + "Z");
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export async function pollJob(id: number, onUpdate?: (j: Job) => void, intervalMs = 900): Promise<Job> {
  for (;;) {
    const j = await api.get<Job>(`/api/jobs/${id}`);
    onUpdate?.(j);
    if (TERMINAL.includes(j.status)) return j;
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
