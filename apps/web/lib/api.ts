export type Me = {
  id: string;
  email: string;
  full_name: string | null;
  role: "user" | "admin";
  preferred_language: string;
  timezone: string;
  email_verified: boolean;
};

export type Doc = {
  id: string;
  filename: string;
  file_type: "pdf" | "docx";
  file_size: number;
  status: string;
  error_code: string | null;
  language: string | null;
  page_count: number | null;
  folder_id: string | null;
  created_at: string;
};

export async function upload(path: string, file: File): Promise<Doc> {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch(`/api/v1${path}`, { method: "POST", body: fd, credentials: "same-origin" });
  if (!r.ok) {
    const p = await r.json().catch(() => ({}));
    throw new ApiError(r.status, p.title ?? r.statusText);
  }
  return r.json();
}

export class ApiError extends Error {
  constructor(public status: number, title: string) {
    super(title);
  }
}

export async function api<T = unknown>(path: string, body?: unknown, method?: string): Promise<T> {
  const r = await fetch(`/api/v1${path}`, {
    method: method ?? (body === undefined ? "GET" : "POST"),
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "same-origin",
  });
  if (!r.ok) {
    const p = await r.json().catch(() => ({}));
    throw new ApiError(r.status, p.title ?? r.statusText);
  }
  return (r.status === 204 ? undefined : await r.json()) as T;
}
