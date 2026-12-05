import { notFound } from "next/navigation";
import { isLocale } from "../lib/i18n";
import { LEGAL, parts } from "../lib/legal";

export async function LegalPage({ params, kind }: { params: Promise<{ locale: string }>; kind: "privacy" | "legal" }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const d = LEGAL[locale][kind];
  const text = (s: string) => parts(s).map((p, i) => (p.startsWith("[") ? <mark key={i} className="placeholder">{p}</mark> : p));
  return (
    <main className="wide legal">
      <h1>{d.title}</h1>
      <p className="hint">{text(d.updated)}</p>
      {d.sections.map(([h, ps]) => (
        <section key={h}><h2>{h}</h2>{ps.map((p, i) => <p key={i}>{text(p)}</p>)}</section>))}
    </main>
  );
}
