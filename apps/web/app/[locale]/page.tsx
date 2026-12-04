import fr from "../../messages/fr.json";
import en from "../../messages/en.json";
import ar from "../../messages/ar.json";
import type { Locale } from "../../lib/i18n";

const messages = { fr, en, ar };

export default async function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const t = messages[locale as Locale].home;
  return (
    <main style={{ padding: 32, fontFamily: "system-ui" }}>
      <h1>{t.title}</h1>
      <p>{t.tagline}</p>
    </main>
  );
}
