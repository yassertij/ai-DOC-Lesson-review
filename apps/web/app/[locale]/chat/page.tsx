"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type Doc } from "../../../lib/api";
import { aiError, messages } from "../../../lib/i18n";

type Source = { n: number; document_id: string; filename: string; page: number; quote: string };
type Msg = { role: "user" | "assistant"; content: string; no_source?: boolean; limits?: string | null; unsupported?: boolean; sources: Source[] };
type Conv = { id: string; title: string };

export default function Chat() {
  const { locale } = useParams<{ locale: string }>();
  const router = useRouter();
  const m = messages(locale);
  const t = m.chat;
  const [docs, setDocs] = useState<Doc[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [convs, setConvs] = useState<Conv[]>([]);
  const [conv, setConv] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [d, c] = await Promise.all([api<{ items: Doc[] }>("/documents?limit=100"), api<Conv[]>("/conversations")]);
      setDocs(d.items.filter((x) => x.status === "indexed"));
      setConvs(c);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace(`/${locale}/login`);
    }
  }, [locale, router]);
  useEffect(() => { load(); }, [load]);

  async function open(id: string) {
    const c = await api<{ messages: Msg[] }>(`/conversations/${id}`);
    setConv(id);
    setMsgs(c.messages);
  }

  async function send(mode: "ask" | "compare") {
    const question = q.trim() || (mode === "compare" ? t.compareDefault : "");
    if (!question) return;
    setBusy(true);
    setErr(null);
    setMsgs((x) => [...x, { role: "user", content: question, sources: [] }]);
    setQ("");
    try {
      const r = await api<{ conversation_id: string; answer: string; no_source: boolean; limits: string | null; unsupported: boolean; sources: Source[] }>(
        "/chat", { question, document_ids: picked.length ? picked : null, conversation_id: conv, mode });
      setConv(r.conversation_id);
      setMsgs((x) => [...x, { role: "assistant", content: r.answer, no_source: r.no_source, limits: r.limits, unsupported: r.unsupported, sources: r.sources }]);
      if (!conv) load();
    } catch (e) {
      setErr(aiError(locale, e instanceof ApiError ? e.message : ""));
    }
    setBusy(false);
  }

  return (
    <main className="wide">
      <h1>{t.title}</h1>
      <div style={{ display: "grid", gap: 16, gridTemplateColumns: "minmax(0,1fr)" }}>
        <section className="card">
          <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="hint">{t.scope}</legend>
            {docs.length === 0 && <p className="hint">{t.noDocs}</p>}
            {docs.map((d) => (
              <label key={d.id} style={{ display: "block" }}>
                <input type="checkbox" checked={picked.includes(d.id)}
                  onChange={(e) => setPicked((p) => e.target.checked ? [...p, d.id] : p.filter((x) => x !== d.id))} />{" "}
                {d.filename}
              </label>
            ))}
          </fieldset>
          {convs.length > 0 && (
            <div className="row">
              <select value={conv ?? ""} aria-label={t.history}
                onChange={(e) => { if (e.target.value) open(e.target.value); else { setConv(null); setMsgs([]); } }}>
                <option value="">{t.newChat}</option>
                {convs.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
              </select>
              {conv && (
                <button className="ghost" onClick={async () => {
                  await api(`/conversations/${conv}`, undefined, "DELETE");
                  setConv(null); setMsgs([]); load();
                }}>{m.docs.delete}</button>
              )}
            </div>
          )}
        </section>

        <section className="card" aria-live="polite">
          {msgs.map((x, i) => (
            <div key={i} className={x.role === "user" ? "hint" : ""} style={{ marginBottom: 12 }}>
              {x.role === "user" ? <b dir="auto">{x.content}</b> : x.no_source ? (
                <p className="msg warn">{t.noSource}</p>
              ) : (
                <div dir="auto">
                  <p style={{ whiteSpace: "pre-wrap" }}>{x.content}</p>
                  {x.unsupported && <p className="msg warn">{t.unsupported}</p>}
                  {x.sources.length > 0 && (
                    <ol className="hint" style={{ paddingInlineStart: 20 }}>
                      {x.sources.map((s) => (
                        <li key={s.n} value={s.n}>
                          <Link href={`/${locale}/documents/${s.document_id}#p${s.page}`}>{s.filename} · {m.docs.page} {s.page}</Link>
                          <blockquote style={{ margin: "4px 0" }}>{s.quote.slice(0, 200)}…</blockquote>
                        </li>
                      ))}
                    </ol>
                  )}
                  {x.limits && <p className="hint">{t.limits} {x.limits}</p>}
                </div>
              )}
            </div>
          ))}
          {err && <p role="alert" className="msg err">{err}</p>}
          <form onSubmit={(e) => { e.preventDefault(); send("ask"); }}>
            <label htmlFor="q" className="hint">{t.question}</label>
            <textarea id="q" value={q} onChange={(e) => setQ(e.target.value)} rows={3} dir="auto" style={{ width: "100%" }} />
            <div className="links">
              <button disabled={busy || !q.trim()} aria-busy={busy}>{busy ? t.working : t.send}</button>
              <button type="button" className="ghost" disabled={busy || picked.length < 2} onClick={() => send("compare")}>{t.compare}</button>
            </div>
          </form>
          <p className="hint">{t.aiNote}</p>
        </section>
      </div>
      <div className="links"><Link href={`/${locale}/dashboard`}>{m.dash.back}</Link></div>
    </main>
  );
}
