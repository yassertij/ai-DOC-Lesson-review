"use client";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { aiError, messages } from "../../../lib/i18n";

type Sess = { id: string; lesson_id: string | null; scheduled_at: string; duration_minutes: number;
  activity_type: string; status: string; manually_edited: boolean };
type Plan = { id: string; course_id: string; exam_date: string; daily_minutes: number; status: string;
  deficit_minutes: number; daily_minutes_needed: number | null; uncovered_lessons: string[]; sessions: Sess[] };
type Course = { id: string; title: string };
type Note = { id: string; content: string; scheduled_at: string };

export default function Planner() {
  const { locale } = useParams<{ locale: string }>();
  const m = messages(locale);
  const t = m.rev;
  const [courses, setCourses] = useState<Course[]>([]);
  const [plans, setPlans] = useState<{ id: string; course_id: string; exam_date: string }[]>([]);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [titles, setTitles] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState<Note[]>([]);
  const [form, setForm] = useState({ course_id: "", exam_date: "", daily_minutes: 60, weekdays: [0, 1, 2, 3, 4, 5, 6] });
  const [err, setErr] = useState<string | null>(null);

  const open = useCallback(async (id: string) => {
    const p = await api<Plan>(`/study-plans/${id}`);
    setPlan(p);
    const pc = await api<{ lessons: { lesson_id: string; title: string }[] }>(`/progress/courses/${p.course_id}`);
    setTitles(Object.fromEntries(pc.lessons.map((l) => [l.lesson_id, l.title])));
  }, []);
  useEffect(() => {
    api<Course[]>("/courses").then((c) => { setCourses(c); setForm((f) => ({ ...f, course_id: f.course_id || c[0]?.id || "" })); }).catch(() => {});
    api<typeof plans>("/study-plans").then((p) => { setPlans(p); if (p[0]) open(p[0].id); }).catch(() => {});
    api<Note[]>("/notifications").then(setNotes).catch(() => {});
  }, [open]);

  async function call(fn: () => Promise<void>) {
    setErr(null);
    try { await fn(); } catch (e) { setErr(aiError(locale, e instanceof ApiError ? e.message : "")); }
  }
  const fmtDay = (iso: string) => new Date(iso).toLocaleDateString(locale, { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
  const days: Record<string, Sess[]> = {};
  plan?.sessions.forEach((s) => { (days[s.scheduled_at.slice(0, 10)] ??= []).push(s); });
  const wd = t.weekdays as string[];

  return (
    <main className="wide">
      <h1>{t.planner}</h1>
      {notes.map((n) => (
        <p key={n.id} className="msg" role="status">
          {t.reminder.replace("{min}", n.content)}{" "}
          <button className="ghost" onClick={() => call(async () => {
            await api(`/notifications/${n.id}/read`, {}); setNotes((x) => x.filter((y) => y.id !== n.id));
          })}>{t.dismiss}</button>
        </p>))}
      {err && <p role="alert" className="msg err">{err}</p>}

      <section className="card">
        <h2 style={{ fontSize: 18, margin: 0 }}>{t.newPlan}</h2>
        <label>{m.learn.title}
          <select value={form.course_id} onChange={(e) => setForm({ ...form, course_id: e.target.value })}>
            {courses.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select></label>
        <label>{t.examDate}<input type="date" value={form.exam_date} onChange={(e) => setForm({ ...form, exam_date: e.target.value })} /></label>
        <label>{t.daily}<input type="number" min={10} max={720} value={form.daily_minutes}
          onChange={(e) => setForm({ ...form, daily_minutes: Number(e.target.value) })} /></label>
        <fieldset style={{ border: 0, padding: 0 }}><legend>{t.days}</legend>
          {wd.map((d, i) => (
            <label key={i} style={{ display: "inline-block", marginInlineEnd: 10 }}>
              <input type="checkbox" checked={form.weekdays.includes(i)} onChange={(e) => setForm({ ...form,
                weekdays: e.target.checked ? [...form.weekdays, i] : form.weekdays.filter((x) => x !== i) })} /> {d}
            </label>))}
        </fieldset>
        <button disabled={!form.course_id || !form.exam_date || !form.weekdays.length} onClick={() => call(async () => {
          const p = await api<Plan>("/study-plans", form);
          setPlans((x) => [{ id: p.id, course_id: p.course_id, exam_date: p.exam_date }, ...x]);
          await open(p.id);
        })}>{t.generate}</button>
      </section>

      {plans.length > 1 && (
        <p className="links">{plans.map((p) => (
          <button key={p.id} className="ghost" onClick={() => call(() => open(p.id))}>
            {courses.find((c) => c.id === p.course_id)?.title} · {p.exam_date}</button>))}</p>)}

      {plan && (
        <section className="card" style={{ marginTop: 16 }}>
          <h2 style={{ fontSize: 18, margin: 0 }}>{t.examDate}: {plan.exam_date} · {plan.daily_minutes} min</h2>
          {plan.status === "insufficient_time" && (
            <div className="msg warn" role="alert">
              <p>{t.deficit.replace("{min}", String(plan.deficit_minutes))}</p>
              <p>{t.optionMore.replace("{min}", String(plan.daily_minutes_needed))}</p>
              <p>{t.optionScope.replace("{n}", String(plan.uncovered_lessons.length))}</p>
              <button onClick={() => call(async () => {
                setPlan(await api<Plan>(`/study-plans/${plan.id}`, { daily_minutes: Math.min(720, plan.daily_minutes_needed ?? 720) }, "PATCH"));
              })}>{t.applyMore}</button>
            </div>)}
          <button className="ghost" onClick={() => call(async () => setPlan(await api<Plan>(`/study-plans/${plan.id}`, {}, "PATCH")))}>{t.regenerate}</button>
          {Object.entries(days).map(([d, ss]) => (
            <div key={d} style={{ marginTop: 12 }}>
              <h3 style={{ fontSize: 16, margin: "8px 0" }}>{fmtDay(d)} · {ss.reduce((a, s) => a + s.duration_minutes, 0)} min</h3>
              <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
                {ss.map((s) => (
                  <li key={s.id} style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", padding: "4px 0" }}>
                    <span className={`chip ${s.status === "done" ? "ok" : s.status === "missed" ? "err" : ""}`}>{(t.status as Record<string, string>)[s.status]}</span>
                    <span dir="auto">{(t.activity as Record<string, string>)[s.activity_type]}{s.lesson_id ? ` — ${titles[s.lesson_id] ?? ""}` : ""}</span>
                    <span className="hint">{s.duration_minutes} min{s.manually_edited ? ` · ${t.edited}` : ""}</span>
                    {s.status === "planned" && (["done", "skipped"] as const).map((st) => (
                      <button key={st} className="ghost" onClick={() => call(async () => {
                        const u = await api<Sess>(`/study-sessions/${s.id}`, { status: st }, "PATCH");
                        setPlan((p) => p && { ...p, sessions: p.sessions.map((x) => (x.id === u.id ? u : x)) });
                      })}>{(t.mark as Record<string, string>)[st]}</button>))}
                  </li>))}
              </ul>
            </div>))}
        </section>)}
    </main>
  );
}
