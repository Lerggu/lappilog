import { Suspense } from "react";
import InvitePage from "@/components/sales/InvitePage";
import { t } from "@/i18n";

export default function Page() {
  return (
    <Suspense fallback={<main className="min-h-dvh grid place-items-center text-slate-500">{t("common.ladataan_kutsua")}</main>}>
      <InvitePage />
    </Suspense>
  );
}
