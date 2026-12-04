"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "../../../../lib/api";
import { messages } from "../../../../lib/i18n";

type LessonBrief = { id: string; title: string; status: string };
type Detail = { title: string; description: string | null; status: string; modules: { id: string; title: string; lessons: LessonBrief[] }[] };

export default function CoursePage() {
  const { locale, id } = useParams<{ locale: string; id: string }>();
  const m = messages(locale);
  const t = m.learn;
  const [c, setC] = useState<Detail | null>(null);
  useEffect(() => { api<Detail>(`/courses/${id}`).then(setC).catch(() => setC(null)); }, [id]);

  return (
    <main className="wide">
      <h1 dir="auto">{c?.title ?? "…"}</h1>
      {c?.description && <p className="hint" dir="auto">{c.description}</p>}
      {c?.modules.map((mod, i) => (
        <section className="card" key={mod.id} style={{ marginTop: 16 }}>
          <h2 style={{ fontSize: 18, margin: 0 }} dir="auto">{i + 1}. {mod.title}</h2>
          <ol>
            {mod.lessons.map((l) => (
              <li key={l.id}>
                {l.status === "ready" ? <Link href={`/${locale}/lessons/${l.id}`} dir="auto">{l.title}</Link>
                  : <span dir="auto">{l.title} <span className="chip bad">{(t.status as Record<string, string>)[l.status] ?? l.status}</span></span>}
              </li>
            ))}
          </ol>
        </section>
      ))}
      <div className="links"><Link href={`/${locale}/courses`}>{t.title}</Link></div>
    </main>
  );
}
