"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ApiError, getToken } from "@/lib/api";
import { getOrg } from "@/lib/sales";
import { productionRights } from "@/lib/productionLogic";
import type { OrgInfo } from "@/types";
import { LoginForm } from "../sales/Root";
import { ScanBox } from "./Scan";

/** /q/[token] – QR-tarran skannaussivu (mobiili). Vaatii kirjautumisen; kirjauksen tekee POST /api/production/scan. */
export default function ScanPage() {
  const params = useParams<{ token: string }>();
  const token = Array.isArray(params.token) ? params.token[0] : params.token;
  const [state, setState] = useState<"loading" | "login" | "ready" | "denied" | "error">("loading");
  const [org, setOrg] = useState<OrgInfo | null>(null);
  const [msg, setMsg] = useState("");
  const check = () => {
    if (!getToken()) { setState("login"); return; }
    getOrg().then((o) => { setOrg(o); setState(productionRights(o.kind, o.role).field ? "ready" : "denied"); })
      .catch((e) => { if (e instanceof ApiError && e.status === 401) setState("login"); else { setMsg(e instanceof Error ? e.message : "Virhe"); setState("error"); } });
  };
  // eslint-disable-next-line react-hooks/set-state-in-effect -- kirjautumistila tarkistetaan kerran
  useEffect(() => { check(); }, []);
  if (state === "login") return <LoginForm onDone={() => { setState("loading"); check(); }} />;
  return (
    <main className="min-h-dvh bg-slate-100 p-3 flex justify-center" data-testid="scan-page">
      <div className="bg-white border rounded p-4 w-full max-w-md space-y-3 h-fit">
        <h1 className="text-lg font-semibold">Hirren skannaus</h1>
        <p className="text-xs text-slate-500 font-mono break-all" data-testid="scan-token">{token}</p>
        {state === "loading" && <p className="text-slate-500">Ladataan…</p>}
        {state === "error" && <p role="alert" className="text-red-800">{msg}</p>}
        {state === "denied" && <p role="alert" data-testid="scan-denied" className="text-red-800 bg-red-50 border border-red-300 rounded px-2 py-1 text-sm">Skannaus on sallittu vain valmistajan tuotantokäyttäjille, omistajalle ja suunnittelijalle.</p>}
        {state === "ready" && org && (<>
          <p className="text-xs text-slate-600">{org.name}. Valitse vaihe, jonka hirsi on suorittanut, ja kirjaa.</p>
          <ScanBox code={token} big />
        </>)}
        <p className="text-xs"><Link className="underline" href="/">Etusivulle</Link></p>
      </div>
    </main>
  );
}
