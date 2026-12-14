import { cornerGlyph } from "@/lib/corners";
import type { CornerType } from "@/types";

/** Nurkkatyypin kaaviokuva; käytössä suunnittelunäkymässä (RightPanel) ja konfiguraattorissa. */
export function CornerIcon({ id }: { id: CornerType }) {
  const g = cornerGlyph(id);
  return (
    <svg viewBox="-2 -2 44 44" width={36} height={36} aria-hidden="true" className="shrink-0">
      {g.fills.map((f, i) => (
        <polygon key={i} points={f.points} fill={f.tone === "a" ? "#d6a868" : "#b98546"} stroke="#5b3d16" strokeWidth={0.8} />
      ))}
      {g.lines.map((l, i) => (
        <path key={`l${i}`} d={l.d} fill="none" stroke="#5b3d16" strokeWidth={0.9} strokeDasharray={l.dashed ? "2 1.5" : undefined} />
      ))}
    </svg>
  );
}
