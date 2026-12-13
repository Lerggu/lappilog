import { Suspense } from "react";
import ScanPage from "@/components/production/ScanPage";
import { t } from "@/i18n";

export default function Page() {
  return (
    <Suspense fallback={<main className="min-h-dvh grid place-items-center text-slate-500">{t("common.loading")}</main>}>
      <ScanPage />
    </Suspense>
  );
}
