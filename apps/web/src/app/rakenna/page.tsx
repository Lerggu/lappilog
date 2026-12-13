import { Suspense } from "react";
import ConfiguratorApp from "@/components/configurator/ConfiguratorApp";

export default function Page() {
  return (
    <Suspense fallback={<main className="min-h-dvh grid place-items-center text-slate-500">…</main>}>
      <ConfiguratorApp />
    </Suspense>
  );
}
