"use client";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { errorText, messages } from "../../../lib/i18n";

function Verify() {
  const { locale } = useParams<{ locale: string }>();
  const token = useSearchParams().get("token") ?? "";
  const m = messages(locale);
  const [state, setState] = useState<{ ok: boolean; text: string } | null>(null);
  const sent = useRef(false); // tokens are single-use: never post twice (React strict mode)

  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    api("/auth/verify-email", { token })
      .then(() => setState({ ok: true, text: m.auth.verified }))
      .catch((e) => setState({ ok: false, text: errorText(m, e instanceof ApiError ? e.status : 0) }));
  }, [token, m]);

  return (
    <main>
      <h1>DOCUAI</h1>
      {state && <p role="status" className={`msg ${state.ok ? "ok" : "err"}`}>{state.text}</p>}
      <div className="links"><Link href={`/${locale}/login`}>{m.auth.login}</Link></div>
    </main>
  );
}

export default function Page() {
  return <Suspense><Verify /></Suspense>;
}
