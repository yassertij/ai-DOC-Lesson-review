"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, type Doc } from "../../../../lib/api";
import { aiError, messages } from "../../../../lib/i18n";

type Page = { page_number: number; text: string };
type Summary = { summary: string; sections: string[]; pages: [number, number] };

export default function Preview() {
  const { locale, id } = useParams<{ locale: string; id: string }>();
  const m = messages(locale);
  const t = m.docs;
  const [doc, setDoc] = useState<Doc | null>(null);
  const [pages, setPages] = useState<Page[]>([]);
  const [sum, setSum] = useState<Summary | null>(null);
  const [section, setSection] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api<Doc>(`/documents/${id}`).then(setDoc).catch(() => setDoc(null));
    api<Page[]>(`/documents/${id}/pages`).then(setPages).catch(() => setPages([]));
  }, [id]);

  async function summarize() {
    setBusy(true);
    setErr(null);
    try {
      setSum(await api<Summary>(`/documents/${id}/summarize`, { section: section || null }));
    } catch (e) {
      setErr(aiError(locale, e instanceof ApiError ? e.message : ""));
    }
    setBusy(false);
  }

  return (
    <main className="wide">
      <h1>{doc?.filename ?? "…"}</h1>
      {doc?.status === "indexed" && (
        <section className="card">
          <div className="row">
            {sum && sum.sections.length > 0 && (
              <select value={section} onChange={(e) => setSection(e.target.value)} aria-label={m.chat.section}>
                <option value="">{m.chat.wholeDoc}</option>
                {sum.sections.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            )}
            <button onClick={summarize} disabled={busy} aria-busy={busy}>{busy ? m.chat.working : m.chat.summarize}</button>
          </div>
          {err && <p role="alert" className="msg err">{err}</p>}
          {sum && (
            <div dir="auto">
              <p style={{ whiteSpace: "pre-wrap" }}>{sum.summary}</p>
              <p className="hint">{m.chat.aiNote} · {t.page} {sum.pages[0]}–{sum.pages[1]}</p>
            </div>
          )}
        </section>
      )}
      {pages.length === 0 && <p className="hint">{t.noPages}</p>}
      {pages.map((p) => (
        // Original language kept: direction follows the text, not the interface (spec §10.6).
        <article className="card page" key={p.page_number} id={`p${p.page_number}`} dir="auto">
          <div className="hint">{t.page} {p.page_number}</div>
          <p style={{ whiteSpace: "pre-wrap" }}>{p.text}</p>
        </article>
      ))}
      <div className="links"><Link href={`/${locale}/documents`}>{t.title}</Link></div>
    </main>
  );
}
