# Esittelysivu (etusivu /)

Julkinen markkinointisivu tuotteelle (Lappilog AI Log Designer). Staattinen Next.js-sivu, ei vaadi API:a eikä kirjautumista.

- Reitti: `apps/web/src/app/page.tsx` (etusivu: metatiedot, fontti, `site.css`); sisältö `components/site/SiteContent.tsx`.
- Sovellus (suunnittelija, kirjautuminen, portaali) on polussa `/app` (`app/app/page.tsx`), Markun päätös 2026-12-14. `/esittely` ohjaa pysyvästi (308) etusivulle; vanhat linkit `/?tab=…` ja `/?org=…` ohjataan selaimessa `/app`-polkuun.
- Komponentit: `apps/web/src/components/site/` (`SiteContent`, `Showcase` = näkymävälilehdet, `CabinIllustration` = koodilla piirretty SVG-kuvitus)
- Tekstit: sanastot `src/messages/*.json`, avaimet `site.*` (fi lähde, en tarkastamaton käännös, sv/de luonnoskäännöksiä); kielivalitsin ylä- tai alapalkissa. Kovakoodattu suomi on kielletty (`src/i18n/hardcoded.test.ts`).
- Kuvat: `apps/web/public/esittely/*.webp`, sovelluksen todellisia kuvakaappauksia ja lupapiirustusvientejä (lähde `/mnt/project-files/lappilog/screenshots/`, `exports/`), muunnettu WebP:ksi 1600 px leveyteen.
- Fontit: Geist (leipäteksti) ja Fraunces (otsikot), `next/font` → itse isännöity, CSP ei muutu.
- Metatiedot ja Open Graph -kuva; `metadataBase` = `SITE_URL` tai staging-osoite.
- Testit: `apps/web/e2e/esittely.spec.ts` (välilehdet, UKK, CTA-linkit, kuvat latautuvat, ei vaakavieritystä puhelimella, kielivalinta).

Sisältöperiaatteet:
- Hinnat ja kuvien luvut ovat esimerkkejä; sivulla ei luvata määräystenmukaisuutta eikä korvata suunnittelijaa (CLAUDE.md §14).
- VAARA Stabil mainitaan materiaalikirjastona; sivu ei esiinny valmistajan palveluna (ei yhteistyösopimusta, §18).
- Paketit (Kuluttaja, Professional, Manufacturer, White label, §15) ilman hintoja; hinnoittelu tulee liiketoimintamallityöstä.

"Pyydä esittely" = mailto Markun osoitteeseen (2026-12-14; NEXT_PUBLIC_CONTACT_EMAIL ohittaa). Avoinna: oma verkkotunnus.
