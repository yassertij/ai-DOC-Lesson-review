"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, upload, type Doc } from "../../../lib/api";
import { messages } from "../../../lib/i18n";

const BUSY = ["uploaded", "scanning", "extracting", "ocr", "structuring", "chunking", "embedding", "indexing"];

export default function Documents() {
  const { locale } = useParams<{ locale: string }>();
  const router = useRouter();
  const m = messages(locale);
  const t = m.docs;
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const fmt = new Intl.DateTimeFormat(locale, { dateStyle: "medium" });
  const size = new Intl.NumberFormat(locale, { style: "unit", unit: "kilobyte", maximumFractionDigits: 0 });

  const load = useCallback(async () => {
    try {
      setDocs((await api<{ items: Doc[] }>("/documents")).items);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace(`/${locale}/login`);
    }
  }, [locale, router]);

  useEffect(() => { load(); }, [load]);
  // Poll while something is still processing.
  useEffect(() => {
    if (!docs?.some((d) => BUSY.includes(d.status))) return;
    const id = setInterval(load, 2000);
    return () => clearInterval(id);
  }, [docs, load]);

  async function send(files: FileList | null) {
    if (!files?.length) return;
    setSending(true);
    setErr(null);
    for (const f of Array.from(files)) {
      try {
        await upload("/documents", f);
      } catch (e) {
        const code = e instanceof ApiError ? e.message : "";
        setErr(`${f.name}: ${(t.errors as Record<string, string>)[code] ?? code ?? t.errors.default}`);
      }
    }
    setSending(false);
    if (input.current) input.current.value = "";
    load();
  }

  async function remove(d: Doc) {
    if (!window.confirm(t.confirmDelete.replace("{name}", d.filename))) return;
    await api(`/documents/${d.id}`, undefined, "DELETE");
    load();
  }

  async function download(d: Doc) {
    const { url } = await api<{ url: string }>(`/documents/${d.id}/download`);
    window.location.href = url;
  }

  return (
    <main className="wide">
      <h1>{t.title}</h1>
      <div
        className="drop card"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); send(e.dataTransfer.files); }}
      >
        <label htmlFor="file">{t.drop}</label>
        <input id="file" ref={input} type="file" multiple accept=".pdf,.docx" disabled={sending}
          onChange={(e) => send(e.target.files)} />
        <p className="hint">{t.limits}</p>
        {err && <p role="alert" className="msg err">{err}</p>}
      </div>
      <section className="card" style={{ marginTop: 16 }} aria-busy={docs === null}>
        {docs?.length === 0 && <p className="hint">{t.empty}</p>}
        {docs?.map((d) => (
          <div className="row" key={d.id}>
            <div style={{ minWidth: 0 }}>
              <Link href={`/${locale}/documents/${d.id}`}><b>{d.filename}</b></Link>
              <div className="hint">
                {d.file_type.toUpperCase()} · {size.format(d.file_size / 1024)} · {fmt.format(new Date(d.created_at))}
                {d.page_count ? ` · ${d.page_count} p.` : ""}
              </div>
            </div>
            <span className={`chip ${d.status === "failed" ? "bad" : BUSY.includes(d.status) ? "run" : "ok"}`}>
              {d.status === "failed" ? (t.errors as Record<string, string>)[d.error_code ?? ""] ?? d.error_code : (t.status as Record<string, string>)[d.status] ?? d.status}
            </span>
            <span style={{ display: "flex", gap: 8 }}>
              <button className="ghost" onClick={() => download(d)}>{t.download}</button>
              <button className="ghost" onClick={() => remove(d)}>{t.delete}</button>
            </span>
          </div>
        ))}
      </section>
      <div className="links"><Link href={`/${locale}/dashboard`}>{m.dash.back}</Link></div>
    </main>
  );
}
