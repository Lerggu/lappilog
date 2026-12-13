import { Suspense } from "react";
import EmbedApp from "@/components/embed/EmbedApp";

export default function Page() {
  return (
    <Suspense fallback={<main className="min-h-dvh grid place-items-center text-slate-500">…</main>}>
      <EmbedApp />
    </Suspense>
  );
}
