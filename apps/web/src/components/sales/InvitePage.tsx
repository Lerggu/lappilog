"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ApiError, setToken } from "@/lib/api";
import { acceptInvite, previewInvite } from "@/lib/sales";
import { fmtDateTime, invitePasswordError, MIN_PASSWORD } from "@/lib/salesLogic";
import type { InvitePreview } from "@/types";
import { ErrorLine, errMsg, inp } from "./common";
import { t } from "@/i18n";

export default function InvitePage() {
  const params = useParams<{ token: string }>();
  const router = useRouter();
  const token = Array.isArray(params.token) ? params.token[0] : params.token;
  const [pv, setPv] = useState<InvitePreview | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    previewInvite(token).then((p) => { setPv(p); setName(p.name ?? ""); }).catch((e) => setFatal(errMsg(e)));
  }, [token]);
  const submit = () => {
    const pe = invitePasswordError(pw, pw2);
    if (pe) return setErr(pe);
    setErr(null); setBusy(true);
    acceptInvite(token, pw, name.trim() || undefined)
      .then((r) => { setToken(r.token); router.push("/app"); })
      .catch((e) => { setErr(errMsg(e)); if (e instanceof ApiError && ["INVITATION_USED", "INVITATION_EXPIRED", "INVITATION_REVOKED", "INVITATION_NOT_FOUND", "INVITATION_CANNOT_ACCEPT", "ACCOUNT_IN_ORGANIZATION"].includes(e.code)) setFatal(e.message); })
      .finally(() => setBusy(false));
  };
  return (
    <main className="min-h-dvh grid place-items-center bg-slate-100 p-4">
      <div className="bg-white border rounded p-5 w-full max-w-md space-y-3" data-testid="invite-page">
        <h1 className="text-lg font-semibold">{t("invitepage.ai_log_designer_kutsu")}</h1>
        {fatal && <div data-testid="invite-error"><ErrorLine msg={fatal} /><p className="text-xs text-slate-500 mt-2"><Link className="underline" href="/app">{t("invitepage.siirry_kirjautumiseen")}</Link></p></div>}
        {!fatal && !pv && <p className="text-slate-500">{t("common.ladataan_kutsua")}</p>}
        {!fatal && pv && (
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <p className="text-sm" data-testid="invite-preview">
              {t("invitepage.invites_you", { org: pv.invited_by_organization ?? t("kind.manufacturer"), purpose: pv.purpose === "reseller" ? t("invitepage.jalleenmyyjaksi") : pv.purpose === "production" ? t("invitepage.tuotantokayttajaksi") : t("invitepage.customer_portal") })}
              {pv.organization_name ? ` (${pv.organization_name})` : ""}.<br />
              {t("invitepage.sahkoposti")} <b>{pv.email}</b><br /><span className="text-xs text-slate-500">{t("invitepage.valid_until", { date: fmtDateTime(pv.expires_at) })}</span>
            </p>
            <label className="block text-xs">{t("embed.name")}<input aria-label={t("embed.name")} className={inp} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" /></label>
            <p className="text-xs text-slate-600 bg-slate-50 border rounded px-2 py-1" data-testid="invite-existing-hint">
              {t("invitepage.jos_talla_sahkopostiosoitteella_on_jo")} <b>{t("invitepage.tilin_nykyinen_salasana")}</b>{t("invitepage.silloin_uutta_tilia_ei_luoda")}
            </p>
            <label className="block text-xs">{t("invitepage.pw_min_label", { n: MIN_PASSWORD })}<input aria-label={t("login.password")} type="password" className={inp} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" /></label>
            <label className="block text-xs">{t("invitepage.salasana_uudelleen_uusi_tili_sama")}<input aria-label={t("invitepage.salasana_uudelleen")} type="password" className={inp} value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" /></label>
            <ErrorLine msg={err} />
            <button data-testid="invite-accept" disabled={busy} className="w-full bg-emerald-700 text-white rounded py-1.5 disabled:opacity-50">{t("invitepage.hyvaksy_kutsu_ja_kirjaudu")}</button>
          </form>)}
      </div>
    </main>
  );
}
