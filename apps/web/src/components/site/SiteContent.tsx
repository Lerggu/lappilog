"use client";
import Image from "next/image";
import Link from "next/link";
import { useEffect } from "react";
import { LanguageSwitcher, useT } from "@/i18n/react";
import CabinIllustration from "./CabinIllustration";
import Showcase, { BrowserFrame } from "./Showcase";
import heroDesktop from "../../../public/esittely/hero-desktop.webp";
import heroPhone from "../../../public/esittely/hero-phone.webp";
import lupakuva from "../../../public/esittely/lupakuva.webp";
import julkisivuKuva from "../../../public/esittely/lupakuva-julkisivut.webp";

/**
 * Julkisen esittelysivun (/esittely) sisältö. Asiakaskomponentti, jotta kielivalinta (fi/sv/en/de, src/messages: site.*)
 * vaihtaa tekstit samoin kuin muualla sovelluksessa. Kuvat ovat sovelluksen todellisia kuvakaappauksia (public/esittely/).
 */
const PINE = "#14342a";
/** "Pyydä esittely" -yhteysosoite (Markku 2026-12-14). Ympäristömuuttuja NEXT_PUBLIC_CONTACT_EMAIL ohittaa build-aikana. */
const CONTACT_EMAIL = process.env.NEXT_PUBLIC_CONTACT_EMAIL ?? "markku.lehkonen@gmail.com";
const mailto = (subject: string) => `mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent(subject)}`;

const STEPS = ["01", "02", "03", "04"];

const FEATURE_ICONS: string[] = [
  "M12 3 3 8v8l9 5 9-5V8l-9-5Zm0 0v18M3 8l9 5 9-5",
  "M3 6h18M3 10h18M3 14h18M3 18h18",
  "M17 6a7 7 0 1 0 0 12M4 10h10M4 14h10",
  "M3 7h7m4 0h7M3 12h11m4 0h3M3 17h5m4 0h9",
  "M3 19 12 5l9 14M7 13h10M12 5v14",
  "M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h7",
  "M4 20 4 6l6-2 4 2 6-2v14l-6 2-4-2-6 2ZM10 4v14M14 6v14",
  "M12 3v3m0 12v3M3 12h3m12 0h3M6 6l2 2m8 8 2 2M6 18l2-2m8-8 2-2M12 9a3 3 0 1 1 0 6 3 3 0 0 1 0-6Z",
];

const AUDIENCES = [1, 2, 3, 4];

const STATUSES = [1, 2, 3, 4, 5, 6, 7];

const PROFILES = ["110 × 210", "110 × 260", "134 × 210", "134 × 260", "202 × 260", "240 × 260", "270 × 260"];

const FAQ = [1, 2, 3, 4, 5, 6];

function Icon({ children }: { children: React.ReactNode }) {
  return (
    <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {children}
    </svg>
  );
}

function Logo({ light = false }: { light?: boolean }) {
  return (
    <span className={`flex items-center gap-2 font-display text-xl tracking-tight ${light ? "text-white" : "text-[#14342a]"}`}>
      <svg viewBox="0 0 32 32" className="h-8 w-8" aria-hidden>
        <rect width="32" height="32" rx="8" fill={light ? "#f6f1e7" : PINE} />
        <path d="M6 15 16 7l10 8" fill="none" stroke={light ? PINE : "#f6f1e7"} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
        {[17, 21, 25].map((y) => <rect key={y} x="8" y={y - 1.4} width="16" height="2.8" rx="1.4" fill="#d08a4c" />)}
      </svg>
      {"Lappilog"}
    </span>
  );
}

function Cta({ href, children, variant = "primary" }: { href: string; children: React.ReactNode; variant?: "primary" | "ghost" | "dark" }) {
  const cls = {
    primary: "bg-[#d08a4c] text-[#1b120b] hover:bg-[#e09b5c]",
    ghost: "ring-1 ring-white/30 text-white hover:bg-white/10",
    dark: "bg-[#14342a] text-white hover:bg-[#1d4638]",
  }[variant];
  return (
    <Link href={href} className={`inline-flex items-center gap-2 rounded-full px-6 py-3 text-[15px] font-semibold transition-colors ${cls}`}>
      {children}
    </Link>
  );
}

export default function SiteContent() {
  const tt = useT();
  // Vanhat sovelluslinkit (/?tab=…, /?org=…) ohjautuvat sovellukseen, joka siirtyi polkuun /app.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    if (q.has("tab") || q.has("org")) window.location.replace(`/app${window.location.search}`);
  }, []);
  return (
    <div className={`site-root bg-[#f6f1e7] text-[#1c2622] flex-1`}>
      {/* ---------------------------------------------------------- yläpalkki */}
      <header className="absolute inset-x-0 top-0 z-20">
        <nav className="mx-auto max-w-7xl px-5 sm:px-8 h-20 flex items-center justify-between" aria-label={tt("site.nav_label")}>
          <Link href="/" aria-label={tt("site.home_label")}><Logo light /></Link>
          <div className="hidden md:flex items-center gap-8 text-sm text-white/80">
            <a href="#miten" className="hover:text-white">{tt("site.nav_how")}</a>
            <a href="#ominaisuudet" className="hover:text-white">{tt("site.nav_features")}</a>
            <a href="#kenelle" className="hover:text-white">{tt("site.nav_audience")}</a>
            <a href="#luotettavuus" className="hover:text-white">{tt("site.nav_trust")}</a>
            <a href="#ukk" className="hover:text-white">{tt("site.nav_faq")}</a>
          </div>
          <div className="flex items-center gap-3">
            <Link href="/app" className="hidden sm:inline text-sm text-white/80 hover:text-white">{tt("site.login")}</Link>
            <span className="hidden sm:block"><LanguageSwitcher className="[&_select]:w-auto [&_select]:bg-white/10 [&_select]:text-white [&_select]:border-white/25 [&_option]:text-slate-900" /></span>
            <Link href="/rakenna" className="rounded-full bg-white/10 ring-1 ring-white/25 px-4 py-2 text-sm font-medium text-white hover:bg-white/20">{tt("site.try")}</Link>
          </div>
        </nav>
      </header>

      {/* ---------------------------------------------------------- hero */}
      <section className="relative overflow-hidden bg-[#0e2620] text-white">
        <div aria-hidden className="pointer-events-none absolute inset-0">
          <div className="aurora absolute -top-40 left-[-10%] h-[520px] w-[120%] bg-[radial-gradient(ellipse_at_30%_50%,rgba(94,214,160,.35),transparent_60%),radial-gradient(ellipse_at_75%_40%,rgba(120,160,255,.22),transparent_55%)] blur-2xl" />
          <div className="absolute inset-0 bg-[radial-gradient(rgba(255,255,255,.7)_1px,transparent_1px)] [background-size:90px_90px] opacity-[.12]" />
          <svg className="absolute bottom-0 left-0 w-full h-40 text-[#0a1d18]" viewBox="0 0 1440 160" preserveAspectRatio="none" aria-hidden>
            <path fill="currentColor" d="M0 160V96l60-18 50 22 70-40 60 30 80-50 90 46 70-24 90 34 80-44 70 28 90-50 80 40 70-20 90 36 80-30 70 22 90-38 60 26 40-10 50 6v100Z" />
          </svg>
        </div>
        <div className="relative mx-auto max-w-7xl px-5 sm:px-8 pt-32 pb-24 lg:pt-40 lg:pb-32 grid lg:grid-cols-[1.05fr_1fr] gap-14 items-center">
          <div>
            <p className="inline-flex items-center gap-2 rounded-full bg-white/10 ring-1 ring-white/15 px-3 py-1 text-xs tracking-wide uppercase text-[#bfe9d4]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#5ed6a0]" /> {"AI Log Designer"}
            </p>
            <h1 className="mt-6 font-display text-[2.6rem] leading-[1.05] sm:text-6xl lg:text-[4.2rem] font-medium tracking-tight">
              {tt("site.hero_title")}
            </h1>
            <p className="mt-6 max-w-xl text-lg text-white/75 leading-relaxed">
              {tt("site.hero_lead")}
            </p>
            <div className="mt-9 flex flex-wrap gap-3">
              <Cta href="/rakenna">{tt("site.hero_cta")} <span aria-hidden>→</span></Cta>
              <Cta href="#miten" variant="ghost">{tt("site.nav_how")}</Cta>
            </div>
            <dl className="mt-12 grid grid-cols-2 sm:grid-cols-4 gap-6 max-w-2xl">
              {[["24", tt("site.stat_templates")], ["1 mm", tt("site.stat_precision")], ["IFC", tt("site.stat_files")], ["4", tt("site.stat_languages")]].map(([k, v]) => (
                <div key={v}>
                  <dt className="sr-only">{v}</dt>
                  <dd className="font-display text-3xl text-white">{k}</dd>
                  <dd className="text-xs text-white/60 mt-1">{v}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div className="relative">
            <BrowserFrame className="lg:translate-x-6">
              <Image src={heroDesktop} alt={tt("site.hero_img_alt")} preload sizes="(min-width: 1024px) 50vw, 100vw" className="w-full h-auto" placeholder="blur" />
            </BrowserFrame>
            <div className="absolute -bottom-10 -left-4 sm:-left-8 w-[30%] max-w-[190px] rounded-[1.6rem] bg-[#0b0f0e] p-1.5 shadow-2xl ring-1 ring-white/10">
              <Image src={heroPhone} alt={tt("site.hero_phone_alt")} sizes="190px" className="w-full h-auto rounded-[1.2rem]" placeholder="blur" />
            </div>
          </div>
        </div>
      </section>

      {/* ---------------------------------------------------------- arvolupaus */}
      <section className="mx-auto max-w-5xl px-5 sm:px-8 py-24 text-center">
        <p className="font-display text-3xl sm:text-4xl leading-snug text-[#14342a]">
          {tt("site.value_title")} <span className="text-[#a9683a]">{tt("site.value_accent")}</span> {tt("site.value_tail")}
        </p>
        <p className="mt-6 text-[#4a5752] max-w-2xl mx-auto leading-relaxed">
          {tt("site.value_text")}
        </p>
      </section>

      {/* ---------------------------------------------------------- näin se toimii */}
      <section id="miten" className="scroll-mt-10 bg-white">
        <div className="mx-auto max-w-7xl px-5 sm:px-8 py-24">
          <div className="max-w-2xl">
            <p className="text-sm font-semibold tracking-wide uppercase text-[#a9683a]">{tt("site.how_kicker")}</p>
            <h2 className="mt-3 font-display text-4xl sm:text-5xl text-[#14342a] tracking-tight">{tt("site.how_title")}</h2>
          </div>
          <ol className="mt-14 grid gap-px bg-[#14342a]/10 rounded-2xl overflow-hidden sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((n, i) => (
              <li key={n} className="bg-white p-8">
                <span className="font-display text-5xl text-[#d08a4c]/80">{n}</span>
                <h3 className="mt-6 text-xl font-semibold text-[#14342a]">{tt(`site.step${i + 1}_t`)}</h3>
                <p className="mt-3 text-[#4a5752] leading-relaxed">{tt(`site.step${i + 1}_d`)}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* ---------------------------------------------------------- näkymät */}
      <section className="mx-auto max-w-7xl px-5 sm:px-8 py-24">
        <div className="max-w-2xl mb-10">
          <p className="text-sm font-semibold tracking-wide uppercase text-[#a9683a]">{tt("site.show_kicker")}</p>
          <h2 className="mt-3 font-display text-4xl sm:text-5xl text-[#14342a] tracking-tight">{tt("site.show_title")}</h2>
          <p className="mt-4 text-[#4a5752]">{tt("site.show_note")}</p>
        </div>
        <Showcase />
      </section>

      {/* ---------------------------------------------------------- ominaisuudet */}
      <section id="ominaisuudet" className="scroll-mt-10 bg-[#14342a] text-white">
        <div className="mx-auto max-w-7xl px-5 sm:px-8 py-24">
          <div className="max-w-2xl">
            <p className="text-sm font-semibold tracking-wide uppercase text-[#e5b07d]">{tt("site.feat_kicker")}</p>
            <h2 className="mt-3 font-display text-4xl sm:text-5xl tracking-tight">{tt("site.feat_title")}</h2>
          </div>
          <ul className="mt-14 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
            {FEATURE_ICONS.map((icon, i) => (
              <li key={i} className="rounded-2xl bg-white/[.04] ring-1 ring-white/10 p-6 hover:bg-white/[.07] transition-colors">
                <span className="inline-grid place-items-center h-11 w-11 rounded-xl bg-[#d08a4c]/15 text-[#e5b07d]"><Icon><path d={icon} /></Icon></span>
                <h3 className="mt-5 font-semibold text-lg">{tt(`site.feat${i + 1}_t`)}</h3>
                <p className="mt-2 text-sm text-white/65 leading-relaxed">{tt(`site.feat${i + 1}_d`)}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* ---------------------------------------------------------- kenelle */}
      <section id="kenelle" className="scroll-mt-10 mx-auto max-w-7xl px-5 sm:px-8 py-24">
        <div className="max-w-2xl">
          <p className="text-sm font-semibold tracking-wide uppercase text-[#a9683a]">{tt("site.aud_kicker")}</p>
          <h2 className="mt-3 font-display text-4xl sm:text-5xl text-[#14342a] tracking-tight">{tt("site.aud_title")}</h2>
        </div>
        <div className="mt-14 grid gap-6 md:grid-cols-2 lg:grid-cols-4">
          {AUDIENCES.map((a, i) => (
            <article key={a} className={`rounded-2xl p-7 flex flex-col ${i === 2 ? "bg-[#14342a] text-white" : "bg-white ring-1 ring-[#14342a]/10"}`}>
              <p className={`text-xs font-semibold uppercase tracking-wider ${i === 2 ? "text-[#e5b07d]" : "text-[#a9683a]"}`}>{tt(`site.aud${a}_s`)}</p>
              <h3 className="mt-2 font-display text-2xl">{tt(`site.aud${a}_t`)}</h3>
              <p className={`mt-3 text-sm leading-relaxed ${i === 2 ? "text-white/70" : "text-[#4a5752]"}`}>{tt(`site.aud${a}_d`)}</p>
              <ul className="mt-6 space-y-2 text-sm">
                {[1, 2, 3].map((j) => tt(`site.aud${a}_i${j}`)).map((x) => (
                  <li key={x} className="flex gap-2"><span aria-hidden className={i === 2 ? "text-[#5ed6a0]" : "text-[#2f7d5b]"}>✓</span>{x}</li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      </section>

      {/* ---------------------------------------------------------- dokumentit ja tuotanto */}
      <section className="bg-white">
        <div className="mx-auto max-w-7xl px-5 sm:px-8 py-24 grid gap-14 lg:grid-cols-2 items-center">
          <div className="grid grid-cols-2 gap-4">
            <div className="rounded-xl overflow-hidden ring-1 ring-black/10 shadow-lg col-span-2">
              <Image src={lupakuva} alt={tt("site.docs_img1_alt")} sizes="(min-width:1024px) 40vw, 100vw" className="w-full h-auto" placeholder="blur" />
            </div>
            <div className="rounded-xl overflow-hidden ring-1 ring-black/10 shadow-lg col-span-2">
              <Image src={julkisivuKuva} alt={tt("site.docs_img2_alt")} sizes="(min-width:1024px) 40vw, 100vw" className="w-full h-auto" placeholder="blur" />
            </div>
          </div>
          <div>
            <p className="text-sm font-semibold tracking-wide uppercase text-[#a9683a]">{tt("site.docs_kicker")}</p>
            <h2 className="mt-3 font-display text-4xl sm:text-5xl text-[#14342a] tracking-tight">{tt("site.docs_title")}</h2>
            <p className="mt-5 text-[#4a5752] leading-relaxed">
              {tt("site.docs_text")}
            </p>
            <ul className="mt-8 grid sm:grid-cols-2 gap-3 text-sm text-[#1c2622]">
              {[1, 2, 3, 4, 5, 6].map((j) => tt(`site.docs_i${j}`)).map((x) => (
                <li key={x} className="flex items-center gap-2 rounded-lg bg-[#f6f1e7] px-3 py-2"><span aria-hidden className="text-[#2f7d5b]">✓</span>{x}</li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* ---------------------------------------------------------- luotettavuus */}
      <section id="luotettavuus" className="scroll-mt-10 mx-auto max-w-7xl px-5 sm:px-8 py-24">
        <div className="grid gap-14 lg:grid-cols-2">
          <div>
            <p className="text-sm font-semibold tracking-wide uppercase text-[#a9683a]">{tt("site.trust_kicker")}</p>
            <h2 className="mt-3 font-display text-4xl sm:text-5xl text-[#14342a] tracking-tight">{tt("site.trust_title")}</h2>
            <p className="mt-5 text-[#4a5752] leading-relaxed">
              {tt("site.trust_p1")}
            </p>
            <p className="mt-4 text-[#4a5752] leading-relaxed">
              {tt("site.trust_p2")}
            </p>
          </div>
          <ol className="relative border-l-2 border-[#14342a]/15 pl-8 space-y-5 self-center">
            {STATUSES.map((s, i) => (
              <li key={s} className="relative">
                <span className={`absolute -left-[41px] top-0.5 grid place-items-center h-5 w-5 rounded-full text-[10px] font-bold ${i === STATUSES.length - 1 ? "bg-[#2f7d5b] text-white" : "bg-[#f6f1e7] ring-2 ring-[#14342a]/30 text-[#14342a]"}`}>{i + 1}</span>
                <span className={i === STATUSES.length - 1 ? "font-semibold text-[#2f7d5b]" : "text-[#1c2622]"}>{tt(`site.status${s}`)}</span>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* ---------------------------------------------------------- materiaali */}
      <section className="bg-[#ead9c0]/50">
        <div className="mx-auto max-w-7xl px-5 sm:px-8 py-20 grid gap-10 lg:grid-cols-[1fr_1.2fr] items-center">
          <div>
            <p className="text-sm font-semibold tracking-wide uppercase text-[#a9683a]">{tt("site.mat_kicker")}</p>
            <h2 className="mt-3 font-display text-3xl sm:text-4xl text-[#14342a] tracking-tight">{tt("site.mat_title")}</h2>
            <p className="mt-4 text-[#4a5752] leading-relaxed">
              {tt("site.mat_text")}
            </p>
          </div>
          <div>
            <div className="flex flex-wrap gap-3">
              {PROFILES.map((p) => (
                <span key={p} className="rounded-xl bg-white px-4 py-3 ring-1 ring-[#14342a]/10 font-display text-lg text-[#14342a] tabular-nums">{p}<span className="ml-1 text-xs font-sans text-[#4a5752]">mm</span></span>
              ))}
            </div>
            <p className="mt-5 text-xs text-[#4a5752] leading-relaxed">
              {tt("site.mat_note")}
            </p>
          </div>
        </div>
      </section>

      {/* ---------------------------------------------------------- UKK */}
      <section id="ukk" className="scroll-mt-10 mx-auto max-w-3xl px-5 sm:px-8 py-24">
        <h2 className="font-display text-4xl sm:text-5xl text-[#14342a] tracking-tight text-center">{tt("site.faq_title")}</h2>
        <div className="mt-12 divide-y divide-[#14342a]/10 border-y border-[#14342a]/10">
          {FAQ.map((f) => (
            <details key={f} className="group py-5">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-4 text-lg font-medium text-[#14342a]">
                {tt(`site.faq${f}_q`)}
                <span aria-hidden className="text-2xl text-[#a9683a] transition-transform group-open:rotate-45">+</span>
              </summary>
              <p className="mt-3 text-[#4a5752] leading-relaxed">{tt(`site.faq${f}_a`)}</p>
            </details>
          ))}
        </div>
      </section>

      {/* ---------------------------------------------------------- loppukehotus */}
      <section className="relative overflow-hidden bg-[#0e2620] text-white">
        <div aria-hidden className="aurora pointer-events-none absolute -top-20 left-0 h-80 w-full bg-[radial-gradient(ellipse_at_60%_50%,rgba(94,214,160,.28),transparent_60%)] blur-2xl" />
        <div className="relative mx-auto max-w-7xl px-5 sm:px-8 py-24 grid gap-10 lg:grid-cols-2 items-center">
          <div>
            <h2 className="font-display text-4xl sm:text-5xl tracking-tight">{tt("site.final_title")}</h2>
            <p className="mt-5 text-white/70 max-w-lg leading-relaxed">{tt("site.final_text")}</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Cta href="/rakenna">{tt("site.final_cta")} <span aria-hidden>→</span></Cta>
              <a href={mailto(tt("site.demo_subject"))} data-testid="site-demo-request"
                className="inline-flex items-center gap-2 rounded-full px-6 py-3 text-[15px] font-semibold transition-colors ring-1 ring-white/30 text-white hover:bg-white/10">
                {tt("site.demo_cta")}
              </a>
              <Cta href="/app" variant="ghost">{tt("site.final_pro")}</Cta>
            </div>
          </div>
          <CabinIllustration label={tt("site.cabin_alt")} className="w-full max-w-lg mx-auto drop-shadow-2xl" />
        </div>
      </section>

      <footer className="bg-[#0a1d18] text-white/60 text-sm">
        <div className="mx-auto max-w-7xl px-5 sm:px-8 py-12 flex flex-col sm:flex-row gap-6 justify-between">
          <div>
            <Logo light />
            <p className="mt-3 max-w-sm">{tt("site.footer_tagline")}</p>
            <p className="mt-3">{tt("site.footer_contact")} <a className="text-white/80 underline-offset-2 hover:underline hover:text-white" href={mailto(tt("site.demo_subject"))}>{CONTACT_EMAIL}</a></p>
            <div className="mt-4 sm:hidden"><LanguageSwitcher /></div>
          </div>
          <div className="flex gap-10">
            <ul className="space-y-2">
              <li><Link className="hover:text-white" href="/rakenna">{tt("site.footer_configurator")}</Link></li>
              <li><Link className="hover:text-white" href="/app">{tt("site.footer_designer")}</Link></li>
            </ul>
            <ul className="space-y-2">
              <li><a className="hover:text-white" href="#ominaisuudet">{tt("site.nav_features")}</a></li>
              <li><a className="hover:text-white" href="#ukk">{tt("site.nav_faq")}</a></li>
            </ul>
          </div>
        </div>
        <div className="mx-auto max-w-7xl px-5 sm:px-8 pb-10 text-xs text-white/40">
          {tt("site.footer_note")} © {2026} {"Lappilog"}
        </div>
      </footer>
    </div>
  );
}
