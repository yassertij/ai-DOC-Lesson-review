"use client";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, upload } from "../../../lib/api";
import { aiError, messages } from "../../../lib/i18n";

type Card = { id: string; question: string; answer: string; explanation: string | null; due_at: string };

export default function Flashcards() {
  const { locale } = useParams<{ locale: string }>();
  const m = messages(locale);
  const t = m.rev;
  const [due, setDue] = useState<Card[] | null>(null);
  const [shown, setShown] = useState(false);
  const [q, setQ] = useState("");
  const [a, setA] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(() => api<Card[]>("/flashcards/due").then(setDue).catch(() => setDue([])), []);
  useEffect(() => { load(); }, [load]);

  async function call(fn: () => Promise<void>) {
    setErr(null);
    setMsg(null);
    try { await fn(); } catch (e) { setErr(aiError(locale, e instanceof ApiError ? e.message : "")); }
  }
  const card = due?.[0];

  return (
    <main className="wide">
      <h1>{t.cards}</h1>
      {err && <p role="alert" className="msg err">{err}</p>}
      {msg && <p role="status" className="msg">{msg}</p>}
      <section className="card">
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.due} ({due?.length ?? 0})</h2>
        {due && !card && <p className="hint">{t.noneDue}</p>}
        {card && (
          <div dir="auto">
            <p><b>{card.question}</b></p>
            {!shown ? <button onClick={() => setShown(true)}>{t.show}</button> : (
              <>
                <p>{card.answer}</p>
                {card.explanation && <p className="hint">{card.explanation}</p>}
                <div className="links" role="group" aria-label={t.rate}>
                  {([1, 2, 3, 4] as const).map((r) => (
                    <button key={r} className={r === 3 ? "" : "ghost"} onClick={() => call(async () => {
                      await api(`/flashcards/${card.id}/review`, { rating: r });
                      setShown(false);
                      setDue((d) => d && d.slice(1));
                    })}>{t.ratings[r - 1]}</button>))}
                </div>
              </>)}
          </div>)}
      </section>

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.add}</h2>
        <label>{t.front}<textarea rows={2} dir="auto" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        <label>{t.back}<textarea rows={2} dir="auto" value={a} onChange={(e) => setA(e.target.value)} /></label>
        <button disabled={!q.trim() || !a.trim()} onClick={() => call(async () => {
          await api("/flashcards", { question: q, answer: a });
          setQ(""); setA(""); await load();
        })}>{t.add}</button>
      </section>

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ fontSize: 18, margin: 0 }}>Anki</h2>
        <p className="hint">{t.ankiHint}</p>
        <div className="links">
          <a className="btn ghost" href="/api/v1/flashcards/export" download>{t.export}</a>
          <label className="btn ghost">{t.import}
            <input type="file" accept=".txt,.tsv,.csv,text/plain" className="sr-only" onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f) call(async () => {
                const r = (await upload("/flashcards/import", f)) as unknown as { imported: number };
                setMsg(`${t.imported}: ${r.imported}`); await load();
              });
            }} /></label>
        </div>
      </section>
    </main>
  );
}
