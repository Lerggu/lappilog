import type { Metadata } from "next";
import { Fraunces } from "next/font/google";
import { translate } from "@/i18n";
import SiteContent from "@/components/site/SiteContent";
import "./site.css";

/**
 * Etusivu = julkinen esittelysivu (markkinointi), docs/ESITTELYSIVU.md. Sovellus on polussa /app. Metatiedot suomeksi (lähdekieli); sisältö SiteContentissa
 * seuraa käyttäjän kielivalintaa.
 */
const fraunces = Fraunces({ subsets: ["latin"], variable: "--font-fraunces", display: "swap" });
const tr = (key: string) => translate("fi", key);

export const metadata: Metadata = {
  metadataBase: new URL(process.env.SITE_URL ?? "https://lappilog-web.blackbush-e0f74109.swedencentral.azurecontainerapps.io"),
  title: tr("site.meta_title"),
  description: tr("site.meta_description"),
  openGraph: {
    title: tr("site.meta_title"),
    description: tr("site.og_description"),
    images: [{ url: "/esittely/hero-desktop.webp", width: 1600, height: 950 }],
    locale: "fi_FI",
    type: "website",
  },
};

export default function Esittely() {
  return (
    <div className={`${fraunces.variable} contents`}>
      <SiteContent />
    </div>
  );
}
