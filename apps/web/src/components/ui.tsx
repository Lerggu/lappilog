"use client";
import { useState } from "react";

export function NumField({ label, value, onCommit, disabled, step = 1, testId }: { label: string; value: number; onCommit: (v: number) => void; disabled?: boolean; step?: number; testId?: string }) {
  const [draft, setDraft] = useState<string | null>(null);
  const v = draft ?? String(value);
  const commit = () => { const n = Number((draft ?? "").replace(",", ".")); if (draft !== null && Number.isFinite(n) && n !== value) onCommit(n); setDraft(null); };
  return (
    <label className="flex items-center justify-between gap-2 text-sm py-0.5">
      <span>{label}</span>
      <input type="number" step={step} value={v} disabled={disabled} onChange={(e) => setDraft(e.target.value)} onBlur={commit} data-testid={testId}
        onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
        className="w-24 border rounded px-1 py-0.5 text-right disabled:bg-slate-100" />
    </label>
  );
}
