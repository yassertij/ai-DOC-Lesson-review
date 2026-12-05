"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api } from "../../../lib/api";
import { messages } from "../../../lib/i18n";

type Overview = { courses: { course_id: string; title: string; mastery: number }[]; due_flashcards: number;
  open_mistakes: number; attempts: number; reviews: number };
type Weak = { lesson_id: string; title: string; mastery: number; attempts: number };
type Mistake = { id: string; statement: string; answer: unknown; expected: unknown; category: string;
  explanation: string | null; status: string; lesson_id: string | null };

const pct = (x: number) => `${Math.round(x * 100)} %`;
const show = (v: unknown) => (Array.isArray(v) ? v.join(", ") : v === null || v === undefined ? "—" : String(v));

export default function Progress() {
  const { locale } = useParams<{ locale: string }>();
  const t = messages(locale).rev;
  const [o, setO] = useState<Overview | null>(null);
  const [weak, setWeak] = useState<Weak[]>([]);
  const [mistakes, setMistakes] = useState<Mistake[]>([]);
  const [filter, setFilter] = useState("open");

  const load = useCallback(async () => {
    const [a, b, c] = await Promise.all([api<Overview>("/progress/overview"), api<Weak[]>("/progress/weak-topics"),
      api<Mistake[]>(`/mistakes${filter ? `?status=${filter}` : ""}`)]);
    setO(a); setWeak(b); setMistakes(c);
  }, [filter]);
  useEffect(() => { load().catch(() => {}); }, [load]);

  return (
    <main className="wide">
      <h1>{t.progress}</h1>
      {o && (
        <section className="card">
          <p>{t.stats.replace("{a}", String(o.attempts)).replace("{r}", String(o.reviews))
            .replace("{d}", String(o.due_flashcards)).replace("{m}", String(o.open_mistakes))}</p>
          {o.courses.map((c) => (
            <div key={c.course_id} style={{ marginTop: 8 }}>
              <span dir="auto">{c.title}</span>
              <div role="progressbar" aria-label={c.title} aria-valuenow={Math.round(c.mastery * 100)} aria-valuemin={0} aria-valuemax={100}
                style={{ height: 8, background: "var(--line, #e5e7eb)", borderRadius: 4 }}>
                <div style={{ width: pct(c.mastery), height: 8, background: "var(--accent, #2563eb)", borderRadius: 4 }} />
              </div>
              <span className="hint">{pct(c.mastery)}</span>
            </div>))}
        </section>)}

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.weak}</h2>
        {!weak.length && <p className="hint">{t.noWeak}</p>}
        <ul>{weak.map((w) => (
          <li key={w.lesson_id}><Link href={`/${locale}/lessons/${w.lesson_id}`} dir="auto">{w.title}</Link>{" "}
            <span className="hint">{pct(w.mastery)} · {w.attempts}</span></li>))}</ul>
      </section>

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.mistakes}</h2>
        <label>{t.filter}
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            {["open", "reviewed", "resolved", ""].map((s) => <option key={s} value={s}>{(t.mstatus as Record<string, string>)[s || "all"]}</option>)}
          </select></label>
        {!mistakes.length && <p className="hint">{t.noMistakes}</p>}
        {mistakes.map((x) => (
          <div key={x.id} className="card" style={{ marginTop: 8 }} dir="auto">
            <p><b>{x.statement}</b></p>
            <p className="hint">{(t.cat as Record<string, string>)[x.category]}</p>
            <p>{t.yours}: {show(x.answer)} · {t.expected}: {show(x.expected)}</p>
            {x.explanation && <p style={{ whiteSpace: "pre-wrap" }}>{x.explanation}</p>}
            <div className="links">
              {x.lesson_id && <Link href={`/${locale}/lessons/${x.lesson_id}`}>{t.toLesson}</Link>}
              {x.status !== "reviewed" && x.status !== "resolved" && (
                <button className="ghost" onClick={async () => {
                  await api(`/mistakes/${x.id}`, { status: "reviewed" }, "PATCH"); await load();
                }}>{t.markReviewed}</button>)}
            </div>
          </div>))}
      </section>
    </main>
  );
}
