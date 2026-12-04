"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../../../lib/api";
import { messages } from "../../../../lib/i18n";

type Prov = { id: string; provider: string; key_hint: string | null; default_model: string | null; is_active: boolean; consented: boolean };
type Avail = { name: string; needs_key: boolean };
type Route = { task_type: string; provider_id: string | null; model: string | null };
type Usage = { pricing_version: string; items: { provider: string; model: string; task_type: string; calls: number; input_tokens: number; output_tokens: number; errors: number; estimated_cost: number | null }[] };

export default function AISettings() {
  const { locale } = useParams<{ locale: string }>();
  const router = useRouter();
  const m = messages(locale);
  const t = m.ai;
  const errs = t.errors as Record<string, string>;
  const [avail, setAvail] = useState<Avail[]>([]);
  const [provs, setProvs] = useState<Prov[] | null>(null);
  const [routes, setRoutes] = useState<Route[]>([]);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [name, setName] = useState("openai");
  const [key, setKey] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const money = new Intl.NumberFormat(locale, { style: "currency", currency: "USD", maximumFractionDigits: 4 });

  const load = useCallback(async () => {
    try {
      const [p, r, u] = await Promise.all([
        api<{ available: Avail[]; configured: Prov[] }>("/ai/providers"),
        api<Route[]>("/ai/routes"),
        api<Usage>("/ai/usage"),
      ]);
      setAvail(p.available);
      setProvs(p.configured);
      setRoutes(r);
      setUsage(u);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace(`/${locale}/login`);
    }
  }, [locale, router]);
  useEffect(() => { load(); }, [load]);

  async function run(fn: () => Promise<unknown>, okText?: string) {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      if (okText) setMsg({ ok: true, text: okText });
    } catch (e) {
      const code = e instanceof ApiError ? e.message : "";
      setMsg({ ok: false, text: errs[code] ?? errs.default });
    }
    setBusy(false);
    load();
  }

  const needsKey = avail.find((a) => a.name === name)?.needs_key ?? true;
  const free = avail.filter((a) => !provs?.some((p) => p.provider === a.name));

  return (
    <main className="wide">
      <h1>{t.title}</h1>
      <p className="hint">{t.byok}</p>
      {msg && <p role="status" className={`msg ${msg.ok ? "" : "err"}`}>{msg.text}</p>}

      <section className="card" aria-busy={provs === null}>
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.providers}</h2>
        {provs?.length === 0 && <p className="hint">{t.none}</p>}
        {provs?.map((p) => (
          <div className="row" key={p.id}>
            <div>
              <b>{p.provider}</b> <span className="hint">{p.key_hint ?? ""}</span>
              <div>
                <label className="hint">
                  <input type="checkbox" checked={p.consented}
                    onChange={(e) => {
                      if (e.target.checked && !window.confirm(t.consentConfirm.replace("{name}", p.provider))) return;
                      run(() => api(`/ai/providers/${p.id}`, { consent: e.target.checked }, "PATCH"));
                    }} /> {t.consent}
                </label>
              </div>
            </div>
            <span style={{ display: "flex", gap: 8 }}>
              <button className="ghost" disabled={busy} onClick={() => run(async () => {
                const r = await api<{ ok: boolean; error: string | null }>(`/ai/providers/${p.id}/test`, {});
                if (!r.ok) throw new ApiError(422, r.error ?? "");
              }, t.testOk)}>{t.test}</button>
              <button className="ghost" disabled={busy} onClick={() => {
                if (window.confirm(t.confirmDelete.replace("{name}", p.provider)))
                  run(() => api(`/ai/providers/${p.id}`, undefined, "DELETE"));
              }}>{t.delete}</button>
            </span>
          </div>
        ))}
        {free.length > 0 && (
          <form className="row" onSubmit={(e) => {
            e.preventDefault();
            run(() => api("/ai/providers", { provider: name, api_key: needsKey ? key : null }), t.added).then(() => setKey(""));
          }}>
            <label>{t.provider}{" "}
              <select value={name} onChange={(e) => setName(e.target.value)}>
                {free.map((a) => <option key={a.name} value={a.name}>{a.name}</option>)}
              </select>
            </label>
            {needsKey && (
              <label>{t.key}{" "}
                <input type="password" autoComplete="off" required minLength={8} value={key}
                  onChange={(e) => setKey(e.target.value)} dir="ltr" />
              </label>
            )}
            <button disabled={busy}>{t.add}</button>
          </form>
        )}
      </section>

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.routes}</h2>
        <p className="hint">{t.noFallback}</p>
        {routes.map((r) => (
          <form className="row" key={r.task_type} onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const body = { provider_id: f.get("p"), model: f.get("m") };
            run(async () => {
              try {
                await api(`/ai/routes/${r.task_type}`, body, "PUT");
              } catch (err) {
                // A new embedding model re-sends every document: ask first (spec §6.2).
                if (!(err instanceof ApiError && err.message === "REINDEX_REQUIRED")) throw err;
                if (window.confirm(t.reindexConfirm)) await api(`/ai/routes/${r.task_type}`, { ...body, confirm_reindex: true }, "PUT");
              }
            }, t.saved);
          }}>
            <span>{(t.tasks as Record<string, string>)[r.task_type] ?? r.task_type}</span>
            <select name="p" defaultValue={r.provider_id ?? ""} required aria-label={t.provider}>
              <option value="" disabled>—</option>
              {provs?.map((p) => <option key={p.id} value={p.id}>{p.provider}</option>)}
            </select>
            <input name="m" defaultValue={r.model ?? ""} required placeholder={t.model} aria-label={t.model} dir="ltr" />
            <button className="ghost" disabled={busy || !provs?.length}>{t.save}</button>
          </form>
        ))}
      </section>

      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.usage}</h2>
        <p className="hint">{t.indicative} ({usage?.pricing_version})</p>
        {usage?.items.length === 0 && <p className="hint">{t.noUsage}</p>}
        {usage?.items.map((u) => (
          <div className="row" key={`${u.provider}/${u.model}/${u.task_type}`}>
            <span>{u.provider} · {u.model} · {(t.tasks as Record<string, string>)[u.task_type] ?? u.task_type}</span>
            <span className="hint">{u.calls} · {u.input_tokens + u.output_tokens} tokens{u.errors ? ` · ${u.errors} ✕` : ""}</span>
            <b>{u.estimated_cost === null ? t.unknownCost : money.format(u.estimated_cost)}</b>
          </div>
        ))}
      </section>
      <div className="links"><Link href={`/${locale}/dashboard`}>{m.dash.back}</Link></div>
    </main>
  );
}
