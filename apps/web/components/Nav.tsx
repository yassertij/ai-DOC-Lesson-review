import Link from "next/link";
import { messages, type Locale } from "../lib/i18n";

/** Main navigation (spec §10.2) and footer. Server component: no JS needed. */
export function Nav({ locale }: { locale: Locale }) {
  const m = messages(locale);
  const d = m.dash;
  const links: [string, string][] = [
    ["dashboard", m.nav.dashboard], ["documents", d.documents], ["chat", d.chat], ["courses", d.courses],
    ["flashcards", d.cards], ["planner", d.planner], ["progress", d.progress], ["settings", m.nav.settings],
  ];
  return (
    <header className="topnav">
      <a className="skip" href="#content">{m.nav.skip}</a>
      <Link href={`/${locale}`} className="brand">DOCUAI</Link>
      <nav aria-label={m.nav.label}>
        <ul>{links.map(([p, label]) => <li key={p}><Link href={`/${locale}/${p}`}>{label}</Link></li>)}</ul>
      </nav>
    </header>
  );
}

export function Footer({ locale }: { locale: Locale }) {
  const m = messages(locale).nav;
  return (
    <footer className="foot">
      <Link href={`/${locale}/privacy`}>{m.privacy}</Link>
      <Link href={`/${locale}/legal`}>{m.legal}</Link>
      <span lang="fr"><Link href="/fr">FR</Link></span> <span lang="ar"><Link href="/ar">AR</Link></span> <span lang="en"><Link href="/en">EN</Link></span>
    </footer>
  );
}
