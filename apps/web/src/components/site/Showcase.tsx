"use client";
import Image, { type StaticImageData } from "next/image";
import { useState } from "react";
import { useT } from "@/i18n/react";
import konfiguraattori from "../../../public/esittely/konfiguraattori.webp";
import sauna from "../../../public/esittely/sauna.webp";
import rakenteet from "../../../public/esittely/rakenteet.webp";
import pohja from "../../../public/esittely/pohja.webp";
import julkisivut from "../../../public/esittely/julkisivut.webp";
import tontti from "../../../public/esittely/tontti.webp";
import katkaisu from "../../../public/esittely/katkaisu.webp";
import portaali from "../../../public/esittely/portaali.webp";
import tuotanto from "../../../public/esittely/tuotanto.webp";
import whitelabel from "../../../public/esittely/whitelabel.webp";

const SHOTS: { key: string; img: StaticImageData }[] = [
  { key: "konfiguraattori", img: konfiguraattori },
  { key: "sauna", img: sauna },
  { key: "rakenteet", img: rakenteet },
  { key: "pohja", img: pohja },
  { key: "julkisivut", img: julkisivut },
  { key: "tontti", img: tontti },
  { key: "katkaisu", img: katkaisu },
  { key: "portaali", img: portaali },
  { key: "tuotanto", img: tuotanto },
  { key: "whitelabel", img: whitelabel },
];

export default function Showcase() {
  const tt = useT();
  const [active, setActive] = useState(0);
  const s = SHOTS[active];
  return (
    <div>
      <div role="tablist" aria-label={tt("site.show_tablist")} className="flex gap-2 overflow-x-auto pb-2 -mx-1 px-1 [scrollbar-width:thin]">
        {SHOTS.map((x, i) => (
          <button key={x.key} role="tab" aria-selected={i === active} aria-controls="showcase-panel" id={`tab-${x.key}`}
            onClick={() => setActive(i)}
            className={`shrink-0 rounded-full px-4 py-2 text-sm font-medium transition-colors ${i === active ? "bg-[#14342a] text-white" : "bg-white text-[#14342a] ring-1 ring-[#14342a]/15 hover:ring-[#14342a]/40"}`}>
            {tt(`site.shot_${x.key}_tab`)}
          </button>
        ))}
      </div>
      <div id="showcase-panel" role="tabpanel" aria-labelledby={`tab-${s.key}`} className="mt-6 grid gap-8 lg:grid-cols-[1fr_2fr] items-center">
        <div>
          <h3 className="font-display text-2xl sm:text-3xl text-[#14342a] leading-tight">{tt(`site.shot_${s.key}_title`)}</h3>
          <p className="mt-4 text-[#3d4a45] leading-relaxed">{tt(`site.shot_${s.key}_text`)}</p>
          <div className="mt-6 flex items-center gap-2 text-sm text-[#3d4a45]">
            <button onClick={() => setActive((active + SHOTS.length - 1) % SHOTS.length)} aria-label={tt("site.show_prev")}
              className="h-9 w-9 rounded-full ring-1 ring-[#14342a]/20 hover:bg-white">←</button>
            <button onClick={() => setActive((active + 1) % SHOTS.length)} aria-label={tt("site.show_next")}
              className="h-9 w-9 rounded-full ring-1 ring-[#14342a]/20 hover:bg-white">→</button>
            <span className="ml-2 tabular-nums">{active + 1} / {SHOTS.length}</span>
          </div>
        </div>
        <BrowserFrame>
          <Image key={s.key} src={s.img} alt={tt(`site.shot_${s.key}_alt`)} sizes="(min-width: 1024px) 60vw, 100vw" className="w-full h-auto animate-[fadein_.35s_ease]" placeholder="blur" />
        </BrowserFrame>
      </div>
    </div>
  );
}

export function BrowserFrame({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={`rounded-xl overflow-hidden bg-white shadow-[0_30px_80px_-20px_rgba(10,30,24,.45)] ring-1 ring-black/10 ${className}`}>
      <div className="flex items-center gap-1.5 px-3 h-7 bg-[#eceae4] border-b border-black/5">
        <span className="h-2.5 w-2.5 rounded-full bg-[#e0645c]" />
        <span className="h-2.5 w-2.5 rounded-full bg-[#e2b448]" />
        <span className="h-2.5 w-2.5 rounded-full bg-[#5fb35a]" />
      </div>
      {children}
    </div>
  );
}
