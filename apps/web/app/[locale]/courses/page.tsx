"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type Doc } from "../../../lib/api";
import { aiError, messages } from "../../../lib/i18n";

type Course = { id: string; title: string; status: string; error_code: string | null; level: string; created_at: string };
const LEVELS = ["very_simple", "intermediate", "university", "advanced"] as const;

export default function Courses() {
  const { locale } = useParams<{ locale: string }>();
  const router = useRouter();
  const m = messages(locale);
  const t = m.learn;
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [level, setLevel] = useState<string>("intermediate");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [c, d] = await Promise.all([api<Course[]>("/courses"), api<{ items: Doc[] }>("/documents?limit=100")]);
      setCourses(c);
      setDocs(d.items.filter((x) => x.status === "indexed"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace(`/${locale}/login`);
    }
  }, [locale, router]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!courses?.some((c) => c.status === "queued" || c.status === "generating")) return;
    const id = setInterval(load, 3000);
    return () => clearInterval(id);
  }, [courses, load]);

  async function generate() {
    setBusy(true);
    setErr(null);
    try {
      await api("/courses/generate", { document_ids: picked, level });
      setPicked([]);
    } catch (e) {
      setErr(aiError(locale, e instanceof ApiError ? e.message : ""));
    }
    setBusy(false);
    load();
  }

  return (
    <main className="wide">
      <h1>{t.title}</h1>
      <section className="card">
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.new}</h2>
        {docs.length === 0 && <p className="hint">{m.chat.noDocs}</p>}
        {docs.map((d) => (
          <label key={d.id} style={{ display: "block" }}>
            <input type="checkbox" checked={picked.includes(d.id)}
              onChange={(e) => setPicked((p) => (e.target.checked ? [...p, d.id] : p.filter((x) => x !== d.id)))} />{" "}
            {d.filename}
          </label>
        ))}
        <div className="row">
          <label>{t.level}{" "}
            <select value={level} onChange={(e) => setLevel(e.target.value)}>
              {LEVELS.map((l) => <option key={l} value={l}>{(t.levels as Record<string, string>)[l]}</option>)}
            </select>
          </label>
          <button onClick={generate} disabled={busy || picked.length === 0}>{t.generate}</button>
        </div>
        <p className="hint">{t.costNote}</p>
        {err && <p role="alert" className="msg err">{err}</p>}
      </section>
      <section className="card" style={{ marginTop: 16 }} aria-busy={courses === null}>
        {courses?.length === 0 && <p className="hint">{t.empty}</p>}
        {courses?.map((c) => (
          <div className="row" key={c.id}>
            <Link href={`/${locale}/courses/${c.id}`}><b dir="auto">{c.title}</b></Link>
            <span className={`chip ${c.status === "failed" ? "bad" : c.status === "ready" ? "ok" : "run"}`}>
              {(t.status as Record<string, string>)[c.status] ?? c.status}
              {c.error_code ? ` · ${aiError(locale, c.error_code)}` : ""}
            </span>
          </div>
        ))}
      </section>
      <div className="links"><Link href={`/${locale}/dashboard`}>{m.dash.back}</Link></div>
    </main>
  );
}
