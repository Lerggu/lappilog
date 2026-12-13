import { Suspense } from "react";
import InvitePage from "@/components/sales/InvitePage";

export default function Page() {
  return (
    <Suspense fallback={<main className="min-h-dvh grid place-items-center text-slate-500">Ladataan kutsua…</main>}>
      <InvitePage />
    </Suspense>
  );
}
