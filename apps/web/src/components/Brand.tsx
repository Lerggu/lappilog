"use client";
import { useEffect, useSyncExternalStore, type ReactNode } from "react";
import { brandCssVars } from "@/lib/brand";
import { absoluteUrl, fetchBrand } from "@/lib/phase5";
import type { Brand } from "@/types/phase5";

let current: Brand | null = null;
const subs = new Set<() => void>();
export const getBrand = () => current;
const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; };
export const useBrand = () => useSyncExternalStore(subscribe, getBrand, () => null);

/** Asettaa brändin (null = oletus) ja kirjoittaa CSS-muuttujat <html>-elementille. Värit kulkevat brandCssVars-validoinnin läpi. */
export function applyBrand(b: Brand | null) {
  current = b;
  if (typeof document !== "undefined") {
    const root = document.documentElement;
    if (b) {
      for (const [k, v] of Object.entries(brandCssVars(b))) root.style.setProperty(k, v);
      root.setAttribute("data-brand", b.slug ?? "custom");
    } else {
      for (const k of Object.keys(brandCssVars(null))) root.style.removeProperty(k);
      root.removeAttribute("data-brand");
    }
  }
  subs.forEach((f) => f());
}

/** Lataa brändin domainin (hostname) tai ?org=<slug>-parametrin perusteella; `slug` annettuna (embed) ohittaa muut. */
export function BrandLoader({ slug, children }: { slug?: string; children?: ReactNode }) {
  useEffect(() => {
    if (window.location.pathname.startsWith("/embed/") && !slug) return; // upotus lataa oman brändinsä slugilla
    let alive = true;
    const q = new URLSearchParams(window.location.search).get("org") ?? undefined;
    const host = window.location.hostname;
    const by = slug ? { slug } : q ? { slug: q } : { domain: host };
    fetchBrand(by).then((b) => { if (alive && b) applyBrand(b); }).catch(() => { /* ei brändiä: oletusulkoasu */ });
    return () => { alive = false; };
  }, [slug]);
  return <>{children}</>;
}

export function BrandLogo({ className = "h-6" }: { className?: string }) {
  const b = useBrand();
  const src = absoluteUrl(b?.logo_url);
  // eslint-disable-next-line @next/next/no-img-element -- ulkoinen/data-URL-logo; next/image ei sovellu
  return src ? <img src={src} alt={b?.name ?? ""} className={`${className} w-auto object-contain`} data-testid="brand-logo" /> : null;
}
