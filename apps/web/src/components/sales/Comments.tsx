"use client";
import { useState } from "react";
import { addComment, listComments } from "@/lib/sales";
import { fmtDateTime } from "@/lib/salesLogic";
import type { Comment } from "@/types";
import { ErrorLine, Pager, btnPrimary, errMsg, inp, usePaged } from "./common";

/** Projektin kommentit (henkilökunta: /api/projects/{id}/comments, portaali: /api/portal/projects/{id}/comments). */
export default function Comments({ projectId, portal, canPost = true }: { projectId: string; portal: boolean; canPost?: boolean }) {
  const p = usePaged<Comment>((o) => listComments(projectId, portal, o), [projectId, portal]);
  const [text, setText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const post = () => {
    const b = text.trim();
    if (!b) return setErr("Kirjoita kommentti ensin.");
    if (b.length > 2000) return setErr("Kommentti saa olla enintään 2000 merkkiä.");
    setErr(null);
    addComment(projectId, portal, b).then(() => { setText(""); void p.reload(); }).catch((e) => setErr(errMsg(e)));
  };
  return (
    <section className="space-y-2" data-testid="comments">
      <h3 className="font-medium text-sm">Kommentit</h3>
      <p className="text-xs text-slate-500">Kaikki kommentit näkyvät sekä valmistajalle että asiakkaalle.</p>
      <ul className="space-y-1" data-testid="comment-list">
        {p.items.map((c) => (
          <li key={c.id} className="border rounded px-2 py-1 text-sm" data-testid="comment" data-author-kind={c.author_kind}>
            <div className="text-xs text-slate-500">{c.author_name} · {c.author_organization ?? "–"} · {c.author_kind === "staff" ? "valmistaja/myyjä" : "asiakas"} · {fmtDateTime(c.created_at)}</div>
            <div className="whitespace-pre-line">{c.body}</div>
          </li>
        ))}
        {!p.items.length && !p.loading && <li className="text-xs text-slate-500">Ei kommentteja.</li>}
      </ul>
      <Pager p={p} />
      <ErrorLine msg={err ?? p.error} />
      {canPost && (
        <div className="flex gap-2 items-start">
          <textarea aria-label="Uusi kommentti" className={inp} rows={2} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
          <button data-testid="comment-send" className={btnPrimary} onClick={post}>Lähetä</button>
        </div>
      )}
    </section>
  );
}
