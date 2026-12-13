"use client";
import { useEffect, useState } from "react";
import { createCustomer, createInvitation, listCustomers, listInvitations, listProjectsAll, revokeInvitation } from "@/lib/sales";
import { INVITE_STATUS_FI, NO_EMAIL_NOTICE, fmtDateTime, type Surface } from "@/lib/salesLogic";
import type { Customer, Invitation, OrgInfo } from "@/types";
import { Badge, UnverifiedMark, ErrorLine, Field, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "./common";
import { t } from "@/i18n";

function InviteForm({ org, surface, onCreated }: { org: OrgInfo; surface: Surface; onCreated: () => void }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [kind, setKind] = useState<"individual" | "organization">("individual");
  const [orgName, setOrgName] = useState("");
  const [purpose, setPurpose] = useState<"customer" | "reseller" | "production">("customer");
  const [commission, setCommission] = useState("");
  const [days, setDays] = useState("7");
  const [projectId, setProjectId] = useState("");
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [created, setCreated] = useState<Invitation | null>(null);
  const [copied, setCopied] = useState(false);
  const canReseller = org.kind === "manufacturer" && org.role === "owner";
  useEffect(() => { listProjectsAll().then((p) => setProjects(p.map((x) => ({ id: x.id, name: x.name })))).catch(() => {}); }, []);
  const submit = () => {
    setErr(null); setCreated(null); setCopied(false);
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())) return setErr(t("cust.anna_kelvollinen_sahkopostiosoite"));
    const d = Number(days);
    if (!Number.isInteger(d) || d < 1 || d > 30) return setErr(t("cust.voimassaolon_on_oltava_1_30"));
    const body: Parameters<typeof createInvitation>[0] = { email: email.trim(), purpose, kind: purpose === "customer" ? kind : purpose === "reseller" ? "organization" : "individual", expires_days: d };
    if (name.trim()) body.name = name.trim();
    if ((kind === "organization" || purpose === "reseller") && orgName.trim()) body.organization_name = orgName.trim();
    if (purpose === "reseller") {
      const c = Number(commission.replace(",", "."));
      if (commission === "" || !Number.isFinite(c) || c < 0 || c > 100) return setErr(t("cust.pct_range"));
      body.commission_pct = c;
      if (!orgName.trim()) return setErr(t("cust.jalleenmyyjalle_tarvitaan_organisaation_nimi"));
    } else if (projectId) body.project_id = projectId;
    createInvitation(body).then((inv) => { setCreated(inv); setEmail(""); setName(""); onCreated(); }).catch((e) => setErr(errMsg(e)));
  };
  return (
    <div className="border rounded p-3 space-y-2 bg-slate-50" data-testid="invite-form">
      <h3 className="font-medium text-sm">{t("cust.kutsu")} {purpose === "reseller" ? t("common.jalleenmyyja") : purpose === "production" ? t("cust.tuotantokayttaja") : t("cust.customer_lc")}</h3>
      <p className="text-xs text-slate-600">{NO_EMAIL_NOTICE()}</p>
      <div className="grid grid-cols-2 gap-2">
        {canReseller && surface === "staff" && <Field label={t("cust.kutsun_tarkoitus")}><select aria-label={t("cust.kutsun_tarkoitus")} className={inp} value={purpose} onChange={(e) => setPurpose(e.target.value as "customer" | "reseller" | "production")}>
          <option value="customer">{t("role.customer")}</option><option value="reseller">{t("kind.reseller")}</option><option value="production">{t("cust.tuotantokayttaja_skannaus_tarkastus_vastaanotto")}</option></select></Field>}
        <Field label={t("login.email")}><input aria-label={t("cust.kutsuttavan_sahkoposti")} className={inp} value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label={t("embed.name")}><input aria-label={t("cust.kutsuttavan_nimi")} className={inp} value={name} onChange={(e) => setName(e.target.value)} /></Field>
        {purpose === "production" && <p className="col-span-2 text-xs text-slate-600">{t("cust.tuotantokayttaja_liittyy_omaan_organisaatioosi_kutsuun")}</p>}
        {purpose === "customer" && <Field label={t("cust.asiakastyyppi")}><select aria-label={t("cust.asiakastyyppi")} className={inp} value={kind} onChange={(e) => setKind(e.target.value as "individual" | "organization")}>
          <option value="individual">{t("cust.yksityishenkilo")}</option><option value="organization">{t("cust.organisaatio")}</option></select></Field>}
        {(kind === "organization" || purpose === "reseller") && <Field label={t("cust.organisaation_nimi")}><input aria-label={t("cust.organisaation_nimi")} className={inp} value={orgName} onChange={(e) => setOrgName(e.target.value)} /></Field>}
        {purpose === "reseller" && <Field label={t("cust.provisio")}><input aria-label={t("cust.provisioprosentti")} className={inp} value={commission} onChange={(e) => setCommission(e.target.value)} /></Field>}
        {purpose === "customer" && <Field label={t("cust.jaettava_projekti_valinnainen")}><select aria-label={t("cust.jaettava_projekti")} className={inp} value={projectId} onChange={(e) => setProjectId(e.target.value)}>
          <option value="">{t("cust.ei_jakoa")}</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>}
        <Field label={t("cust.voimassa_paivaa_1_30")}><input aria-label={t("common.voimassaolo_paivina")} className={inp} value={days} onChange={(e) => setDays(e.target.value)} /></Field>
      </div>
      <ErrorLine msg={err} />
      <button data-testid="invite-create" className={btnPrimary} onClick={submit}>{t("cust.luo_kutsu")}</button>
      {created?.link && (
        <div className="border-2 border-amber-500 bg-amber-50 rounded p-2 space-y-1" data-testid="invite-link-box">
          <b className="text-sm">{t("cust.kutsulinkki_naytetaan_vain_kerran")}</b>
          <input readOnly aria-label={t("cust.kutsulinkki")} data-testid="invite-link" className={`${inp} font-mono text-xs`} value={created.link} onFocus={(e) => e.currentTarget.select()} />
          <div className="flex items-center gap-2">
            <button className={btn} data-testid="invite-copy" onClick={() => { void navigator.clipboard?.writeText(created.link!).then(() => setCopied(true)).catch(() => setCopied(false)); }}>{t("cust.kopioi_linkki")}</button>
            {copied && <span className="text-xs text-emerald-800">{t("cust.kopioitu")}</span>}
            <span className="text-xs text-slate-700">{t("cust.link_note", { date: fmtDateTime(created.expires_at) })}</span>
          </div>
        </div>
      )}
    </div>
  );
}

export default function Customers({ org, surface }: { org: OrgInfo; surface: Surface; onOpenProject?: (id: string) => Promise<void> }) {
  const [filter, setFilter] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [custs, setCusts] = useState<Customer[]>([]);
  const [cname, setCname] = useState("");
  const inv = usePaged<Invitation>((o) => listInvitations(filter || undefined, o), [filter]);
  const canInvite = org.role === "owner" || org.role === "designer";
  const reloadCusts = () => listCustomers().then(setCusts).catch((e) => setErr(errMsg(e)));
  useEffect(() => { void reloadCusts(); }, []);
  return (
    <div className="p-4 grid grid-cols-1 xl:grid-cols-2 gap-4" data-testid="customers-view">
      <div className="space-y-3">
        <h2 className="font-semibold text-lg">{t("cust.kutsut")}</h2>
        {canInvite ? <InviteForm org={org} surface={surface} onCreated={() => void inv.reload()} /> : <p className="text-sm text-slate-500">{t("cust.kutsujen_luonti_vaatii_omistajan_tai")}</p>}
        <div className="flex gap-1 items-center" role="group" aria-label={t("cust.kutsujen_suodatin")}>
          {[["", t("flt.all")], ["pending", t("flt.pending")], ["accepted", t("cust.hyvaksytyt")], ["expired", t("flt.expired")], ["revoked", t("flt.cancelled")]].map(([k, l]) => (
            <button key={k} data-testid={`inv-filter-${k || "all"}`} aria-pressed={filter === k} onClick={() => setFilter(k)} className={`text-xs rounded px-2 py-0.5 border ${filter === k ? "bg-slate-800 text-white" : ""}`}>{l}</button>))}
        </div>
        <ErrorLine msg={err ?? inv.error} />
        <table className="w-full text-sm border-collapse" data-testid="invite-table">
          <thead><tr className="text-left text-xs text-slate-500 border-b"><th>{t("login.email")}</th><th>{t("right.species")}</th><th>{t("common.tila")}</th><th>{t("common.voimassa")}</th><th /></tr></thead>
          <tbody>{inv.items.map((i) => (
            <tr key={i.id} className="border-b" data-testid="invite-row" data-status={i.status}>
              <td className="pr-2">{i.email}{i.email_unverified_notice && <UnverifiedMark text={i.email_unverified_notice} />}<div className="text-xs text-slate-500">{i.name ?? ""}{i.organization_name ? ` · ${i.organization_name}` : ""}</div></td>
              <td className="pr-2 text-xs">{i.purpose === "reseller" ? t("cust.jalleenmyyja", { n1: Number(i.commission_pct ?? 0) }) : i.purpose === "production" ? t("nav.production.production") : t("role.customer")}</td>
              <td className="pr-2"><Badge status={i.status} label={INVITE_STATUS_FI[i.status]} testId="invite-status" /></td>
              <td className="pr-2 text-xs whitespace-nowrap">{fmtDateTime(i.expires_at)}</td>
              <td>{canInvite && i.status === "pending" && <button className={`${btn} text-red-700 border-red-400`} data-testid="invite-revoke" onClick={() => revokeInvitation(i.id).then(() => inv.reload()).catch((e) => setErr(errMsg(e)))}>{t("common.cancel")}</button>}</td>
            </tr>))}
            {!inv.items.length && !inv.loading && <tr><td colSpan={5} className="text-slate-500 py-2">{t("cust.ei_kutsuja")}</td></tr>}
          </tbody>
        </table>
        <Pager p={inv} />
      </div>
      <div className="space-y-3">
        <h2 className="font-semibold text-lg">{t("nav.reseller.customers")}</h2>
        <p className="text-xs text-slate-600">{t("cust.asiakasrekisteri_on_organisaatiosi_sisainen_portaalitilin")}</p>
        {canInvite && (
          <div className="flex gap-2"><input aria-label={t("cust.uuden_asiakkaan_nimi")} className={inp} value={cname} onChange={(e) => setCname(e.target.value)} placeholder={t("common.asiakkaan_nimi")} />
            <button className={btnPrimary} data-testid="customer-add" onClick={() => { if (cname.trim()) createCustomer(cname.trim()).then(() => { setCname(""); void reloadCusts(); }).catch((e) => setErr(errMsg(e))); }}>{t("cust.lisaa")}</button></div>)}
        <ul className="text-sm space-y-0.5" data-testid="customer-list">{custs.map((c) => <li key={c.id} className="border-b py-0.5">{c.name}{c.email ? <span className="text-xs text-slate-500"> · {c.email}</span> : null}</li>)}
          {!custs.length && <li className="text-slate-500">{t("cust.ei_asiakkaita")}</li>}</ul>
      </div>
    </div>
  );
}
