"use client";
import { useState } from "react";
import { addComment, listComments } from "@/lib/sales";
import { fmtDateTime } from "@/lib/salesLogic";
import type { Comment, Share } from "@/types";
import { ErrorLine, Pager, btnPrimary, errMsg, inp, usePaged } from "./common";
import { t as tr } from "@/i18n";

/** Projektin kommentit (henkilökunta: /api/projects/{id}/comments, portaali: /api/portal/projects/{id}/comments). */
export default function Comments({ projectId, portal, canPost = true, threads = [] }: { projectId: string; portal: boolean; canPost?: boolean; threads?: Share[] }) {
  // Henkilökunta: ketju = asiakasorganisaatio. Tyhjä valinta = kaikki ketjut (luku); kirjoitus vaatii ketjun, kun jakoja on usea.
  const [thread, setThread] = useState("");
  const p = usePaged<Comment>((o) => listComments(projectId, portal, o, thread || undefined), [projectId, portal, thread]);
  const [text, setText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const post = () => {
    const b = text.trim();
    if (!b) return setErr(tr("comments.write_first"));
    if (b.length > 2000) return setErr(tr("comments.kommentti_saa_olla_enintaan_2000"));
    if (!portal && threads.length > 1 && !thread) return setErr(tr("comments.projekti_on_jaettu_usealle_asiakkaalle"));
    setErr(null);
    addComment(projectId, portal, b, thread || undefined).then(() => { setText(""); void p.reload(); }).catch((e) => setErr(errMsg(e)));
  };
  return (
    <section className="space-y-2" data-testid="comments">
      <h3 className="font-medium text-sm">{tr("comments.kommentit")}</h3>
      <p className="text-xs text-slate-500">{portal ? tr("comments.ketju_on_yksityinen_sinun_organisaatiosi") : tr("comments.ketju_projekti_asiakasorganisaatio_asiakas_nakee")}</p>
      {!portal && threads.length > 0 && (
        <label className="text-xs block">{tr("comments.ketju_asiakasorganisaatio")}
          <select aria-label={tr("comments.kommenttiketju")} data-testid="comment-thread" className={inp} value={thread} onChange={(e) => setThread(e.target.value)}>
            <option value="">{threads.length > 1 ? tr("comments.kaikki_ketjut_valitse_kirjoittaaksesi") : tr("comments.kaikki_ketjut")}</option>
            {threads.map((s) => <option key={s.id} value={s.customer_org_id}>{s.customer_organization ?? s.customer_org_id}</option>)}
          </select></label>)}
      <ul className="space-y-1" data-testid="comment-list">
        {p.items.map((c) => (
          <li key={c.id} className="border rounded px-2 py-1 text-sm" data-testid="comment" data-author-kind={c.author_kind}>
            <div className="text-xs text-slate-500">{c.author_name} · {c.author_organization ?? "–"} · {c.author_kind === "staff" ? tr("comments.valmistaja_myyja") : tr("comments.customer_lc")}{!portal && c.customer_org_id ? ` · ${tr("comments.thread_name", { name: threads.find((x) => x.customer_org_id === c.customer_org_id)?.customer_organization ?? "" })}` : ""} · {fmtDateTime(c.created_at)}</div>
            <div className="whitespace-pre-line">{c.body}</div>
          </li>
        ))}
        {!p.items.length && !p.loading && <li className="text-xs text-slate-500">{tr("comments.ei_kommentteja")}</li>}
      </ul>
      <Pager p={p} />
      <ErrorLine msg={err ?? p.error} />
      {canPost && (
        <div className="flex gap-2 items-start">
          <textarea aria-label={tr("comments.uusi_kommentti")} className={inp} rows={2} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
          <button data-testid="comment-send" className={btnPrimary} onClick={post}>{tr("common.send")}</button>
        </div>
      )}
    </section>
  );
}
