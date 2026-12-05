"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, type Me } from "../../../lib/api";
import { messages } from "../../../lib/i18n";

type Sess = { id: string; created_at: string; last_seen_at: string; current: boolean };

export default function Dashboard() {
  const { locale } = useParams<{ locale: string }>();
  const router = useRouter();
  const t = messages(locale).dash;
  const [me, setMe] = useState<Me | null>(null);
  const [sessions, setSessions] = useState<Sess[]>([]);
  const fmt = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" });

  const load = useCallback(async () => {
    try {
      const [m, s] = await Promise.all([api<Me>("/auth/me"), api<Sess[]>("/auth/sessions")]);
      setMe(m);
      setSessions(s);
    } catch {
      router.replace(`/${locale}/login`);
    }
  }, [locale, router]);

  useEffect(() => { load(); }, [load]);

  async function out(path: string) {
    await api(path, {});
    router.replace(`/${locale}/login`);
  }

  if (!me) return null;
  return (
    <main className="wide">
      <h1>{t.hello}{me.full_name ? `, ${me.full_name}` : ""}</h1>
      {!me.email_verified && <p className="msg warn">{t.unverified}</p>}
      <p style={{ display: "flex", gap: 8, flexWrap: "wrap" }}><Link className="btn" href={`/${locale}/documents`}>{t.documents}</Link><Link className="btn" href={`/${locale}/chat`}>{t.chat}</Link><Link className="btn" href={`/${locale}/courses`}>{t.courses}</Link><Link className="btn" href={`/${locale}/flashcards`}>{t.cards}</Link><Link className="btn" href={`/${locale}/planner`}>{t.planner}</Link><Link className="btn" href={`/${locale}/progress`}>{t.progress}</Link><Link className="btn" href={`/${locale}/settings/ai`}>{t.ai}</Link></p>
      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.sessions}</h2>
        {sessions.map((s) => (
          <div className="row" key={s.id}>
            <span>{fmt.format(new Date(s.last_seen_at))}{s.current && ` · ${t.current}`}</span>
            {!s.current && (
              <button className="ghost" onClick={async () => { await api(`/auth/sessions/${s.id}`, undefined, "DELETE"); load(); }}>
                {t.revoke}
              </button>
            )}
          </div>
        ))}
        <div className="links">
          <button className="ghost" onClick={() => out("/auth/logout-all")}>{t.logoutAll}</button>
          <button onClick={() => out("/auth/logout")}>{t.logout}</button>
        </div>
      </section>
    </main>
  );
}
