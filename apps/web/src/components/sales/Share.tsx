"use client";
import { useEffect, useState } from "react";
import { useStore } from "@/lib/store";
import { createShare, listInvitations, listShares, revokeShare } from "@/lib/sales";
import { fmtDateTime } from "@/lib/salesLogic";
import type { Invitation, Share } from "@/types";
import Comments from "./Comments";
import { ErrorLine, UnverifiedMark, Field, btn, btnPrimary, errMsg, inp } from "./common";

/** Projektin jako asiakkaalle ja kommentit (henkilökunta). Vaihtoehdot: kutsun hyväksyneet asiakasorganisaatiot. */
export default function ShareTab() {
  const { projectId, role, mock } = useStore();
  const [shares, setShares] = useState<Share[]>([]);
  const [orgs, setOrgs] = useState<Invitation[]>([]);
  const [sel, setSel] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const canShare = role === "owner" || role === "designer";
  const reload = (pid: string) => listShares(pid).then(setShares).catch((e) => setErr(errMsg(e)));
  useEffect(() => {
    if (!projectId || mock) return;
    void reload(projectId);
    listInvitations("accepted", 0).then((r) => setOrgs(r.items.filter((i) => i.created_org_id && i.purpose === "customer"))).catch(() => {});
  }, [projectId, mock]);
  if (!projectId || mock) return <div className="p-4 text-sm text-slate-500">Jako vaatii palvelimen ja avoimen projektin.</div>;
  const shared = new Set(shares.map((s) => s.customer_org_id));
  const options = orgs.filter((o) => !shared.has(o.created_org_id!));
  return (
    <div className="h-full overflow-auto p-3 space-y-4 bg-white" data-testid="share-view">
      <section className="space-y-2 max-w-xl">
        <h2 className="font-semibold">Jaa projekti asiakkaalle</h2>
        <p className="text-xs text-slate-600">Asiakas näkee jaetusta projektista mallin (vain luku), sille osoitetut lähetetyt tarjoukset asiakasversiona ja oman kommenttiketjunsa. Usean jaon projektilla tarjous ja kommentti osoitetaan valitulle asiakkaalle. Sisäisiä kustannuksia ei näytetä.</p>
        <ErrorLine msg={err} />
        <ul className="space-y-1" data-testid="share-list">{shares.map((s) => (
          <li key={s.id} className="flex items-center gap-2 text-sm border rounded px-2 py-1" data-testid="share-row"><b>{s.customer_organization ?? s.customer_org_id}</b>{s.customer_email_unverified_notice && <UnverifiedMark text={s.customer_email_unverified_notice} />}<span className="text-xs text-slate-500">jaettu {fmtDateTime(s.created_at)}</span>
            {canShare && <button className={`${btn} ml-auto`} data-testid="share-revoke" onClick={() => revokeShare(projectId, s.id).then(() => reload(projectId)).catch((e) => setErr(errMsg(e)))}>Peruuta jako</button>}</li>))}
          {!shares.length && <li className="text-xs text-slate-500">Projektia ei ole jaettu kenellekään.</li>}</ul>
        {canShare && (
          <div className="flex gap-2 items-end">
            <Field label="Asiakas (kutsun hyväksynyt)"><select aria-label="Asiakasorganisaatio" data-testid="share-select" className={inp} value={sel} onChange={(e) => setSel(e.target.value)}>
              <option value="">(valitse)</option>{options.map((o) => <option key={o.id} value={o.created_org_id!}>{o.organization_name ?? o.name ?? o.email}{o.email_unverified_notice ? ` – ${o.email_unverified_notice}` : ""}</option>)}</select></Field>
            <button data-testid="share-add" disabled={!sel} className={btnPrimary} onClick={() => createShare(projectId, sel).then(() => { setSel(""); return reload(projectId); }).catch((e) => setErr(errMsg(e)))}>Jaa</button>
          </div>)}
      </section>
      <div className="max-w-xl"><Comments projectId={projectId} portal={false} canPost={role !== "viewer"} threads={shares} /></div>
    </div>
  );
}
