import Link from "next/link";
import { locales, messages } from "../../lib/i18n";

export default async function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const t = messages(locale).home;
  return (
    <main>
      <h1>{t.title}</h1>
      <p>{t.tagline}</p>
      <div className="links">
        <Link className="btn" href={`/${locale}/login`}>{t.login}</Link>
        <Link href={`/${locale}/register`}>{t.register}</Link>
      </div>
      <nav className="langs" aria-label="Language">
        {locales.map((l) => <Link key={l} href={`/${l}`} lang={l}>{l.toUpperCase()}</Link>)}
      </nav>
    </main>
  );
}
