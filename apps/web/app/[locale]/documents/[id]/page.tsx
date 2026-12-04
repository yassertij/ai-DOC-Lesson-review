"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Doc } from "../../../../lib/api";
import { messages } from "../../../../lib/i18n";

type Page = { page_number: number; text: string };

export default function Preview() {
  const { locale, id } = useParams<{ locale: string; id: string }>();
  const t = messages(locale).docs;
  const [doc, setDoc] = useState<Doc | null>(null);
  const [pages, setPages] = useState<Page[]>([]);

  useEffect(() => {
    api<Doc>(`/documents/${id}`).then(setDoc).catch(() => setDoc(null));
    api<Page[]>(`/documents/${id}/pages`).then(setPages).catch(() => setPages([]));
  }, [id]);

  return (
    <main className="wide">
      <h1>{doc?.filename ?? "…"}</h1>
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
