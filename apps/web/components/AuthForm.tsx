"use client";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { api, ApiError } from "../lib/api";
import { errorText, messages } from "../lib/i18n";

type Kind = "login" | "register" | "forgot" | "reset";

export default function AuthForm({ kind }: { kind: Kind }) {
  const { locale } = useParams<{ locale: string }>();
  const token = useSearchParams().get("token") ?? "";
  const router = useRouter();
  const t = messages(locale).auth;
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    setBusy(true);
    setMsg(null);
    try {
      if (kind === "login") {
        await api("/auth/login", { email: f.email, password: f.password });
        router.push(`/${locale}/dashboard`);
        return;
      }
      if (kind === "register") await api("/auth/register", { ...f, preferred_language: locale });
      if (kind === "forgot") await api("/auth/forgot-password", { email: f.email });
      if (kind === "reset") await api("/auth/reset-password", { token, password: f.password });
      setMsg({ ok: true, text: kind === "reset" ? t.resetDone : t.checkEmail });
    } catch (err) {
      setMsg({ ok: false, text: errorText(messages(locale), err instanceof ApiError ? err.status : 0) });
    } finally {
      setBusy(false);
    }
  }

  const title = { login: t.login, register: t.register, forgot: t.forgot, reset: t.newPassword }[kind];
  const needsPw = kind !== "forgot";
  const newPw = kind === "register" || kind === "reset";
  return (
    <main>
      <h1>{title}</h1>
      <form className="card" onSubmit={submit} noValidate={false}>
        {kind === "register" && (<><label htmlFor="full_name">{t.name}</label><input id="full_name" name="full_name" autoComplete="name" /></>)}
        {kind !== "reset" && (<><label htmlFor="email">{t.email}</label><input id="email" name="email" type="email" required autoComplete="email" dir="ltr" /></>)}
        {needsPw && (<>
          <label htmlFor="password">{kind === "reset" ? t.newPassword : t.password}</label>
          <input id="password" name="password" type="password" required minLength={newPw ? 12 : undefined}
            autoComplete={newPw ? "new-password" : "current-password"} aria-describedby={newPw ? "pw-hint" : undefined} />
          {newPw && <p id="pw-hint" className="hint">{t.passwordHint}</p>}
        </>)}
        {kind === "register" && <p className="hint">{messages(locale).acct.consent} <Link href={`/${locale}/privacy`}>{messages(locale).acct.consentLink}</Link>.</p>}
        <button type="submit" disabled={busy}>{kind === "forgot" ? t.sendLink : kind === "reset" ? t.save : title}</button>
        {msg && <p role="status" className={`msg ${msg.ok ? "ok" : "err"}`}>{msg.text}</p>}
      </form>
      <div className="links">
        {kind !== "login" && <Link href={`/${locale}/login`}>{t.login}</Link>}
        {kind !== "register" && <Link href={`/${locale}/register`}>{t.register}</Link>}
        {kind === "login" && <Link href={`/${locale}/forgot-password`}>{t.forgot}</Link>}
      </div>
    </main>
  );
}
