"use client";
import { useState } from "react";
import { productionRights } from "@/lib/productionLogic";
import type { OrgInfo } from "@/types";
import Approvals from "./Approvals";
import Inventory from "./Inventory";
import Jobs from "./Jobs";
import Machines from "./Machines";
import { ManualScan } from "./Scan";
import { t } from "@/i18n";

type Tab = "jobs" | "machines" | "inventory" | "approvals" | "scan";

/** Tuotantonäkymä: työt, jonot/koneet, varasto, hyväksynnät, skannaus. Tuotantokäyttäjä (role production) saa lukea, skannata, tarkastaa ja vastaanottaa. */
export default function ProductionApp({ org }: { org: OrgInfo }) {
  const rights = productionRights(org.kind, org.role);
  const [tab, setTab] = useState<Tab>("jobs");
  if (!rights.read) return <div className="p-6 text-sm text-slate-600" data-testid="production-denied">{t("prodapp.tuotantonakyma_vaatii_valmistajan_omistajan_suunnittelijan")}</div>;
  const tabs: [Tab, string][] = [["jobs", t("prodapp.tyot")], ["scan", t("scan.skannaus")], ["machines", t("prodapp.koneet_ja_jonot")], ["inventory", t("common.varasto")], ...(rights.edit ? [["approvals", t("prodapp.hyvaksynnat_ja_validointi")] as [Tab, string]] : [])];
  return (
    <div data-testid="production-app" data-readonly={!rights.edit}>
      <div className="flex gap-1 border-b px-3 bg-white sticky top-0 z-10 flex-wrap" role="tablist" aria-label={t("nav.production.production")}>
        {tabs.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} data-testid={`ptab-${k}`} onClick={() => setTab(k)} className={`px-3 py-2 text-sm ${tab === k ? "border-b-2 border-emerald-700 font-medium" : "text-slate-500"}`}>{l}</button>)}
        {!rights.edit && <span className="ml-auto self-center text-xs text-slate-500">{t("prodapp.tuotantokayttaja_ei_muokkausoikeutta")}</span>}
      </div>
      {tab === "jobs" && <Jobs rights={rights} />}
      {tab === "scan" && <ManualScan />}
      {tab === "machines" && <Machines rights={rights} />}
      {tab === "inventory" && <Inventory rights={rights} />}
      {tab === "approvals" && rights.edit && <Approvals rights={rights} />}
    </div>
  );
}
