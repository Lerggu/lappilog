import { Suspense } from "react";
import ScanPage from "@/components/production/ScanPage";

export default function Page() {
  return (
    <Suspense fallback={<main className="min-h-dvh grid place-items-center text-slate-500">Ladataan…</main>}>
      <ScanPage />
    </Suspense>
  );
}
