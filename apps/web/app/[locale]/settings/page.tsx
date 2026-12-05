"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, type Me } from "../../../lib/api";
import { messages } from "../../../lib/i18n";

type Exp = { id: string; status: string; file_size: number; expires_at: string; created_at: string };

export default function Settings() {
  const { locale } = useParams<{ locale: string }>();
  const router = useRouter();
  const m = messages(locale);
  const t = m.acct;
  const [me, setMe] = useState<Me | null>(null);
  const [exps, setExps] = useState<Exp[]>([]);
  const [pw, setPw] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api<Me>("/auth/me").then(setMe).catch(() => router.replace(`/${locale}/login`));
    api<Exp[]>("/account/exports").then(setExps).catch(() => {});
  }, [locale, router]);

  async function call(fn: () => Promise<void>) {
    setErr(null); setMsg(null);
    try { await fn(); } catch (e) {
      const c = e instanceof ApiError ? e.message : "";
      setErr((t.errors as Record<string, string>)[c] ?? m.auth.errors.default);
    }
  }
  if (!me) return null;

  return (
    <main className="wide">
      <h1>{m.nav.settings}</h1>
      {err && <p role="alert" className="msg err">{err}</p>}
      {msg && <p role="status" className="msg">{msg}</p>}

      <section className="card">
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.profile}</h2>
        <form onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          call(async () => {
            const lang = String(f.get("preferred_language"));
            await api("/account", { full_name: String(f.get("full_name")) || null, preferred_language: lang,
              timezone: String(f.get("timezone")) }, "PATCH");
            setMsg(t.saved);
            if (lang !== locale) router.push(`/${lang}/settings`);
          });
        }}>
          <label htmlFor="full_name">{m.auth.name}</label>
          <input id="full_name" name="full_name" defaultValue={me.full_name ?? ""} autoComplete="name" />
          <label htmlFor="lang">{t.language}</label>
          <select id="lang" name="preferred_language" defaultValue={me.preferred_language}>
            <option value="fr">Français</option><option value="ar">العربية</option><option value="en">English</option>
          </select>
          <label htmlFor="tz">{t.timezone}</label>
          <input id="tz" name="timezone" dir="ltr" defaultValue={me.timezone} />
          <button type="submit">{m.auth.save}</button>
        </form>
        <p><Link href={`/${locale}/settings/ai`}>{m.dash.ai}</Link></p>
      </section>

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.export}</h2>
        <p className="hint">{t.exportHint}</p>
        <button onClick={() => call(async () => {
          const e = await api<Exp>("/account/exports", {});
          setExps((x) => [e, ...x]);
        })}>{t.exportNow}</button>
        <ul>{exps.map((e) => (
          <li key={e.id}>{new Date(e.created_at).toLocaleString(locale)} · {Math.ceil(e.file_size / 1024)} KB ·{" "}
            {e.status === "ready" && new Date(e.expires_at) > new Date()
              ? <a href={`/api/v1/account/exports/${e.id}`} download>{t.download}</a> : <span className="hint">{t.expired}</span>}
          </li>))}</ul>
      </section>

      <section className="card" style={{ marginTop: 16, borderColor: "var(--bad)" }}>
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.delete}</h2>
        <p>{t.deleteHint}</p>
        <form onSubmit={(e) => {
          e.preventDefault();
          if (!window.confirm(t.deleteConfirm)) return;
          call(async () => {
            await api("/account", { password: pw }, "DELETE");
            router.replace(`/${locale}?deleted=1`);
          });
        }}>
          <label htmlFor="pw">{m.auth.password}</label>
          <input id="pw" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} required />
          <button type="submit" style={{ background: "var(--bad)" }}>{t.deleteNow}</button>
        </form>
      </section>
    </main>
  );
}
