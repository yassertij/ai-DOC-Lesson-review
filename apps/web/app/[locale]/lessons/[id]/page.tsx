"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../../../lib/api";
import { aiError, messages } from "../../../../lib/i18n";

type Content = {
  objectives: string[]; prerequisites: string[]; definition: string; explanation: string;
  key_concepts: { term: string; definition: string }[]; examples: { title: string; content: string }[];
  method: string[]; formulas: { expression: string; meaning: string }[]; common_mistakes: string[];
  summary: string; questions: { question: string; answer: string }[];
};
type Variant = { id: string; level: string | null; parent_lesson_id: string | null };
type L = { id: string; title: string; level: string | null; course_id: string; content: Content | null; variants: Variant[];
  sources: { document_id: string; page: number; section: string | null; quote: string }[] };
const LEVELS = ["very_simple", "intermediate", "university", "advanced"] as const;

export default function LessonPage() {
  const { locale, id } = useParams<{ locale: string; id: string }>();
  const router = useRouter();
  const m = messages(locale);
  const t = m.learn;
  const lv = t.levels as Record<string, string>;
  const [l, setL] = useState<L | null>(null);
  const [level, setLevel] = useState("very_simple");
  const [extra, setExtra] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(() => api<L>(`/lessons/${id}`).then(setL).catch(() => setL(null)), [id]);
  useEffect(() => { load(); }, [load]);

  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setErr(null);
    try { await fn(); } catch (e) { setErr(aiError(locale, e instanceof ApiError ? e.message : "")); }
    setBusy(false);
  }

  const c = l?.content;
  const list = (title: string, items: string[]) => items.length > 0 && (
    <section><h2 className="h3">{title}</h2><ul>{items.map((x, i) => <li key={i}>{x}</li>)}</ul></section>);

  return (
    <main className="wide">
      <h1 dir="auto">{l?.title ?? "…"}</h1>
      {l && l.variants.length > 1 && (
        <nav className="row" aria-label={t.versions}>
          {l.variants.map((v, i) => (
            <Link key={v.id} href={`/${locale}/lessons/${v.id}`} aria-current={v.id === l.id ? "page" : undefined}
              className={v.id === l.id ? "chip ok" : "chip"}>
              {i === 0 ? t.original : `${t.variant} ${i}`}{v.level ? ` · ${lv[v.level]}` : ""}
            </Link>
          ))}
        </nav>
      )}
      <section className="card">
        <div className="row">
          <label>{t.level}{" "}
            <select value={level} onChange={(e) => setLevel(e.target.value)}>
              {LEVELS.map((x) => <option key={x} value={x}>{lv[x]}</option>)}
            </select>
          </label>
          <span style={{ display: "flex", gap: 8 }}>
            <button className="ghost" disabled={busy} onClick={() => act(async () => {
              setExtra((await api<{ text: string }>(`/lessons/${id}/explain`, { level })).text);
            })}>{t.explain}</button>
            <button className="ghost" disabled={busy} onClick={() => act(async () => {
              const v = await api<{ id: string }>(`/lessons/${id}/reformulate`, { level });
              router.push(`/${locale}/lessons/${v.id}`);
            })}>{t.reformulate}</button>
            <button disabled={busy} onClick={() => act(async () => {
              router.push(`/${locale}/assessments/${(await api<{ id: string }>(`/lessons/${id}/quiz`, {})).id}`);
            })}>{m.ex.quiz}</button>
            {(["training", "exam"] as const).map((mode) => (
              <button key={mode} className="ghost" disabled={busy} onClick={() => act(async () => {
                const body = { mode, lesson_id: id, ...(mode === "exam" ? { duration_seconds: 900 } : {}) };
                const a = await api<{ id: string }>("/assessments", body).catch(async (e) => {
                  if (!(e instanceof ApiError && e.message === "NO_EXERCISES")) throw e;
                  await api("/exercises/generate", { lesson_id: id });
                  return api<{ id: string }>("/assessments", body);
                });
                router.push(`/${locale}/assessments/${a.id}`);
              })}>{m.ex[mode]}</button>))}
          </span>
        </div>
        {busy && <p className="hint" aria-live="polite">{m.chat.working}</p>}
        {err && <p role="alert" className="msg err">{err}</p>}
        {extra && <p dir="auto" style={{ whiteSpace: "pre-wrap" }}>{extra}</p>}
      </section>

      {c && (
        <article className="card lesson" dir="auto" style={{ marginTop: 16 }}>
          {list(t.objectives, c.objectives)}
          {list(t.prerequisites, c.prerequisites)}
          <section><h2 className="h3">{t.definition}</h2><p>{c.definition}</p></section>
          <section><h2 className="h3">{t.explanation}</h2><p style={{ whiteSpace: "pre-wrap" }}>{c.explanation}</p></section>
          {c.key_concepts.length > 0 && <section><h2 className="h3">{t.concepts}</h2>
            <dl>{c.key_concepts.map((k, i) => <div key={i}><dt><b>{k.term}</b></dt><dd>{k.definition}</dd></div>)}</dl></section>}
          {c.examples.length > 0 && <section><h2 className="h3">{t.examples}</h2>
            {c.examples.map((e, i) => <div key={i}><b>{e.title}</b><p style={{ whiteSpace: "pre-wrap" }}>{e.content}</p></div>)}</section>}
          {c.method.length > 0 && <section><h2 className="h3">{t.method}</h2><ol>{c.method.map((x, i) => <li key={i}>{x}</li>)}</ol></section>}
          {c.formulas.length > 0 && <section><h2 className="h3">{t.formulas}</h2>
            {c.formulas.map((f, i) => <p key={i}><code dir="ltr">{f.expression}</code> — {f.meaning}</p>)}</section>}
          {list(t.mistakes, c.common_mistakes)}
          <section><h2 className="h3">{t.summary}</h2><p>{c.summary}</p></section>
          <section><h2 className="h3">{t.questions}</h2>
            {c.questions.map((q, i) => <details key={i}><summary>{q.question}</summary><p>{q.answer}</p></details>)}</section>
        </article>
      )}
      {l && l.sources.length > 0 && (
        <section className="card" style={{ marginTop: 16 }}>
          <h2 className="h3">{t.sources}</h2>
          <ul className="hint">
            {l.sources.map((s, i) => (
              <li key={i}><Link href={`/${locale}/documents/${s.document_id}#p${s.page}`}>{m.docs.page} {s.page}{s.section ? ` · ${s.section}` : ""}</Link></li>
            ))}
          </ul>
          <p className="hint">{m.chat.aiNote}</p>
        </section>
      )}
      {l && <div className="links"><Link href={`/${locale}/courses/${l.course_id}`}>{t.backCourse}</Link></div>}
    </main>
  );
}
