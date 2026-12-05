import { LegalPage } from "../../../components/LegalPage";

export default function Page({ params }: { params: Promise<{ locale: string }> }) {
  return <LegalPage params={params} kind="privacy" />;
}
