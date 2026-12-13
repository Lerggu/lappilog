"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ApiError, setToken } from "@/lib/api";
import { acceptInvite, previewInvite } from "@/lib/sales";
import { fmtDateTime, invitePasswordError, MIN_PASSWORD } from "@/lib/salesLogic";
import type { InvitePreview } from "@/types";
import { ErrorLine, errMsg, inp } from "./common";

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
      .then((r) => { setToken(r.token); router.push("/"); })
      .catch((e) => { setErr(errMsg(e)); if (e instanceof ApiError && ["INVITATION_USED", "INVITATION_EXPIRED", "INVITATION_REVOKED", "INVITATION_NOT_FOUND", "INVITATION_CANNOT_ACCEPT", "ACCOUNT_IN_ORGANIZATION"].includes(e.code)) setFatal(e.message); })
      .finally(() => setBusy(false));
  };
  return (
    <main className="min-h-dvh grid place-items-center bg-slate-100 p-4">
      <div className="bg-white border rounded p-5 w-full max-w-md space-y-3" data-testid="invite-page">
        <h1 className="text-lg font-semibold">AI Log Designer – kutsu</h1>
        {fatal && <div data-testid="invite-error"><ErrorLine msg={fatal} /><p className="text-xs text-slate-500 mt-2"><Link className="underline" href="/">Siirry kirjautumiseen</Link></p></div>}
        {!fatal && !pv && <p className="text-slate-500">Ladataan kutsua…</p>}
        {!fatal && pv && (
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <p className="text-sm" data-testid="invite-preview">
              {pv.invited_by_organization ?? "Valmistaja"} kutsuu sinut {pv.purpose === "reseller" ? "jälleenmyyjäksi" : pv.purpose === "production" ? "tuotantokäyttäjäksi" : "asiakasportaaliin"}
              {pv.organization_name ? ` (${pv.organization_name})` : ""}.<br />
              Sähköposti: <b>{pv.email}</b><br /><span className="text-xs text-slate-500">Kutsu voimassa {fmtDateTime(pv.expires_at)} asti.</span>
            </p>
            <label className="block text-xs">Nimi<input aria-label="Nimi" className={inp} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" /></label>
            <p className="text-xs text-slate-600 bg-slate-50 border rounded px-2 py-1" data-testid="invite-existing-hint">
              Jos tällä sähköpostiosoitteella on jo tili, anna <b>tilin nykyinen salasana</b>. Silloin uutta tiliä ei luoda, vaan kutsu liitetään tiliisi (vain jos tili ei vielä kuulu mihinkään organisaatioon). Muuten valitse uusi salasana.
            </p>
            <label className="block text-xs">Salasana (vähintään {MIN_PASSWORD} merkkiä)<input aria-label="Salasana" type="password" className={inp} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" /></label>
            <label className="block text-xs">Salasana uudelleen (uusi tili) / sama salasana (olemassa oleva tili)<input aria-label="Salasana uudelleen" type="password" className={inp} value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" /></label>
            <ErrorLine msg={err} />
            <button data-testid="invite-accept" disabled={busy} className="w-full bg-emerald-700 text-white rounded py-1.5 disabled:opacity-50">Hyväksy kutsu ja kirjaudu</button>
          </form>)}
      </div>
    </main>
  );
}
