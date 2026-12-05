import { notFound } from "next/navigation";
import { dir, isLocale, locales } from "../../lib/i18n";
import { Footer, Nav } from "../../components/Nav";
import "../globals.css";

export const generateStaticParams = () => locales.map((locale) => ({ locale }));

export default async function LocaleLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  return (
    <html lang={locale} dir={dir(locale)}>
      <body>
        <Nav locale={locale} />
        <div id="content" tabIndex={-1}>{children}</div>
        <Footer locale={locale} />
      </body>
    </html>
  );
}
