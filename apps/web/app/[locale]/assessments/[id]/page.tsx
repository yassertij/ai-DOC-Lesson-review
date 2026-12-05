"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../../../lib/api";
import { aiError, messages } from "../../../../lib/i18n";

type Feedback = { correct: boolean; score: number; expected: unknown; correction: string | null; comment: string | null };
type Item = { id: string; type: string; statement: string; difficulty: number; skill: string | null; options?: string[];
  text?: string; blanks?: number; unit?: string | null; hint_count: number; answered: boolean; feedback?: Feedback;
  sources: { document_id: string; page: number }[] };
type State = { id: string; mode: string; status: string; remaining_seconds: number | null; items: Item[] };
type Report = { score: number; total: number; percent: number; breakdown: Record<string, Record<string, { earned: number; total: number }>>;
  items: (Item & { answer: unknown; score: number; feedback: Feedback })[] };

function Answer({ item, value, onChange }: { item: Item; value: unknown; onChange: (v: unknown) => void }) {
  const m = messages(useParams<{ locale: string }>().locale).ex;
  if (item.type === "mcq") return (
    <fieldset style={{ border: 0, padding: 0 }}>
      <legend className="sr-only">{item.statement}</legend>
      {item.options!.map((o, i) => (
        <label key={i} style={{ display: "block" }}>
          <input type="radio" name={item.id} checked={value === i} onChange={() => onChange(i)} /> {o}
        </label>))}
    </fieldset>);
  if (item.type === "true_false") return (
    <span style={{ display: "flex", gap: 12 }}>
      {[true, false].map((b) => (
        <label key={String(b)}><input type="radio" name={item.id} checked={value === b} onChange={() => onChange(b)} /> {b ? m.true : m.false}</label>))}
    </span>);
  if (item.type === "completion") {
    const v = (value as string[] | undefined) ?? Array(item.blanks).fill("");
    return (<div><p dir="auto">{item.text}</p>{v.map((x, i) => (
      <input key={i} aria-label={`${m.blank} ${i + 1}`} value={x} dir="auto" style={{ marginInlineEnd: 8 }}
        onChange={(e) => onChange(v.map((y, j) => (j === i ? e.target.value : y)))} />))}</div>);
  }
  if (item.type === "calculation") return (
    <label>{m.result} <input inputMode="decimal" dir="ltr" value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value)} /> {item.unit}</label>);
  return <textarea aria-label={m.yourAnswer} rows={4} dir="auto" style={{ width: "100%" }} value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value)} />;
}

function Fb({ f }: { f: Feedback }) {
  const m = messages(useParams<{ locale: string }>().locale).ex;
  return (
    <div className={`msg ${f.correct ? "" : "warn"}`} dir="auto">
      <b>{f.correct ? m.correct : `${m.score} ${Math.round(f.score * 100)} %`}</b>
      {f.comment && f.comment !== "NOT_ANSWERED" && f.comment !== "UNREADABLE_NUMBER" && <p>{f.comment}</p>}
      {f.comment === "NOT_ANSWERED" && <p>{m.notAnswered}</p>}
      {f.comment === "UNREADABLE_NUMBER" && <p>{m.unreadable}</p>}
      <p className="hint">{m.expected}: {Array.isArray(f.expected) ? f.expected.join(", ") : String(f.expected)}</p>
      {f.correction && <p style={{ whiteSpace: "pre-wrap" }}>{f.correction}</p>}
    </div>);
}

export default function AssessmentPage() {
  const { locale, id } = useParams<{ locale: string; id: string }>();
  const m = messages(locale);
  const t = m.ex;
  const [s, setS] = useState<State | null>(null);
  const [vals, setVals] = useState<Record<string, unknown>>({});
  const [hints, setHints] = useState<Record<string, string[]>>({});
  const [rep, setRep] = useState<Report | null>(null);
  const [left, setLeft] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    const st = await api<State>(`/assessments/${id}`);
    setS(st);
    setLeft(st.remaining_seconds);
    if (st.status === "completed") setRep(await api<Report>(`/assessments/${id}/report`));
  }, [id]);
  useEffect(() => { load().catch(() => setS(null)); }, [load]);
  // Display only: the server holds the real deadline and refuses late answers.
  useEffect(() => {
    if (left === null || s?.status !== "in_progress") return;
    if (left <= 0) { load(); return; }
    const h = setTimeout(() => setLeft(left - 1), 1000);
    return () => clearTimeout(h);
  }, [left, s?.status, load]);

  async function call(fn: () => Promise<void>) {
    setErr(null);
    try { await fn(); } catch (e) {
      const code = e instanceof ApiError ? e.message : "";
      setErr(code === "ASSESSMENT_CLOSED" ? t.closed : aiError(locale, code));
      load();
    }
  }
  const send = (it: Item) => call(async () => {
    const r = await api<{ feedback?: Feedback }>(`/assessments/${id}/answer`, { exercise_id: it.id, answer: vals[it.id] ?? null });
    setS((x) => x && { ...x, items: x.items.map((y) => (y.id === it.id ? { ...y, answered: true, feedback: r.feedback ?? y.feedback } : y)) });
  });

  if (!s) return null;
  const mm = left !== null ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` : null;
  return (
    <main className="wide">
      <h1>{(t.modes as Record<string, string>)[s.mode]}</h1>
      {mm && s.status === "in_progress" && <p className="chip run" role="timer" aria-live="off">{t.timeLeft} {mm}</p>}
      {s.status === "created" && (
        <section className="card"><p>{(t.intro as Record<string, string>)[s.mode]}</p>
          <button onClick={() => call(async () => { await api(`/assessments/${id}/start`, {}); await load(); })}>{t.start}</button></section>)}
      {err && <p role="alert" className="msg err">{err}</p>}

      {s.status === "in_progress" && s.items.map((it, n) => (
        <section className="card" key={it.id} style={{ marginTop: 16 }}>
          <p className="hint">{n + 1}/{s.items.length} · {t.level} {it.difficulty}{it.skill ? ` · ${it.skill}` : ""}</p>
          <p dir="auto"><b>{it.statement}</b></p>
          <Answer item={it} value={vals[it.id]} onChange={(v) => setVals((x) => ({ ...x, [it.id]: v }))} />
          <div className="links">
            <button onClick={() => send(it)}>{it.answered && s.mode !== "learning" ? t.update : t.validate}</button>
            {s.mode === "learning" && it.hint_count > 0 && (hints[it.id]?.length ?? 0) < it.hint_count && (
              <button className="ghost" onClick={() => call(async () => {
                const r = await api<{ hints: string[] }>(`/exercises/${it.id}/hints?n=${(hints[it.id]?.length ?? 0) + 1}`);
                setHints((h) => ({ ...h, [it.id]: r.hints }));
              })}>{t.hint}</button>)}
            <button className="ghost" onClick={() => call(async () => {
              if (window.confirm(t.reportConfirm)) await api(`/exercises/${it.id}/report`, { reason: "user" });
            })}>{t.report}</button>
          </div>
          {hints[it.id]?.map((h, i) => <p key={i} className="hint">💡 {h}</p>)}
          {it.answered && s.mode !== "learning" && <p className="hint">{t.saved}</p>}
          {it.feedback && <Fb f={it.feedback} />}
        </section>))}
      {s.status === "in_progress" && (
        <p className="links"><button onClick={() => call(async () => {
          if (s.mode === "learning" || window.confirm(t.submitConfirm)) { setRep(await api<Report>(`/assessments/${id}/submit`, {})); await load(); }
        })}>{t.submit}</button></p>)}

      {rep && (
        <section className="card" style={{ marginTop: 16 }}>
          <h2 style={{ fontSize: 20, margin: 0 }}>{t.result}: {rep.percent} % ({rep.score} / {rep.total})</h2>
          {Object.entries(rep.breakdown.difficulty).map(([k, v]) => (
            <p key={k} className="hint">{t.level} {k}: {v.earned} / {v.total}</p>))}
          {rep.items.map((it, n) => (
            <div key={it.id} style={{ marginTop: 12 }}>
              <p dir="auto"><b>{n + 1}. {it.statement}</b></p>
              <Fb f={it.feedback} />
              {it.sources.map((src, i) => (
                <Link key={i} className="hint" href={`/${locale}/documents/${src.document_id}#p${src.page}`}>{m.docs.page} {src.page} </Link>))}
            </div>))}
        </section>)}
      <div className="links"><Link href={`/${locale}/courses`}>{m.learn.title}</Link></div>
    </main>
  );
}
