This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.

## E2E-savutesti
`npm run e2e` (vaihe 3: e2e/components.spec.ts; API-osoite NEXT_PUBLIC_API_URL käännösaikana) (Playwright, järjestelmän Chrome; `E2E_CHROME_PATH`, `E2E_WEB_URL` ylikirjoittavat). Odottaa, että API (:8000, `APP_ENV=dev`, seed) ja web (:3000) ovat käynnissä. `SHOT_DIR=<hakemisto/>` tallentaa kuvakaappaukset.

## Vaihe 5: kielet, white label, upotus, markkinapaikka (käyttöliittymä)

**i18n (src/i18n, src/messages).** Kevyt oma kerros, ei riippuvuuksia. Valinta: next-intl vaatisi kielen URL-segmentin tai palvelinpuolen pyyntökontekstin, mutta sovellus on asiakaspuolen SPA (`cacheComponents`, kieli on käyttäjäasetus eikä URL), ja virhe-/issue-/syykooditekstit luetaan myös ei-React-koodista (`t()`). Sanastot `src/messages/{fi,en,sv,de}.json`: `{ _meta: { locale, status }, messages: { "avain": "teksti" } }`, litteä pistenotaatio, `{param}`-interpolaatio. Suomi on lähdekieli; `en` on täydellinen (`status: complete`), `sv` ja `de` ovat luonnoskäännöksiä (`status: draft_translation`, näkyy Asetukset-näkymässä ja kielivalitsimessa). Fallback: valittu kieli → en → fi → avain. Kieli: `?lang=` → tallennettu valinta (localStorage `lappilog.locale`) → selaimen kieli → fi. Kielen vaihto muodostaa komponenttipuun uudelleen (`LocaleProvider` key=kieli), joten myös hookittomat sanastot (`tmap`, `ISSUE_INFO`, `RELEASE_REASON_FI`, `STATUS_FI`...) päivittyvät; Root säilyttää näkymän ja organisaation moduulitasolla. Uusi teksti: lisää avain kaikkiin neljään tiedostoon (testi `src/i18n/i18n.test.ts` vaatii fi/en-kattavuuden, samat `{parametrit}` ja että jokainen lähdekoodin `t("avain")` löytyy sanastosta).
Numerot, päivämäärät ja valuutat: `fmtNumber/fmtMoney/fmtMoneyMinor/fmtDateIso` (Intl, tunniste kieli + organisaation maa, esim. `en-FI`). Mitat pysyvät millimetreinä. Raha lasketaan ja tallennetaan EUR:na; näyttövaluutta on vain esitystapa. Kaikki API-kutsut lähettävät `Accept-Language: <kieli>, en;q=0.5, fi;q=0.3`.

**White label.** `GET /api/branding?domain=|slug=` (julkinen) → `BrandLoader` asettaa CSS-muuttujat (`--brand-primary`, `--brand-secondary`...) `<html>`-elementille ja `data-brand`-attribuutin; `globals.css` ylikirjoittaa `emerald-700`-värin brändin pääväriksi ja `.brand-nav` käyttää toissijaista väriä. Värit kulkevat aina `lib/brand.ts`-validoinnin (hex `#rgb`/`#rrggbb`) läpi; logon osoite validoidaan (`safeLogoUrl`). Valmistajan owner muokkaa asetuksia Asetukset-näkymässä (brändi, upotus, hakemistoprofiili, maa/kieli/näyttövaluutta).

**Upotus ja frame-ancestors.** Reitti `/embed/[slug]` (kevennetty UI: oikea deterministinen malli anonyymissä upotussessiossa `X-Embed-Session`, ei hintoja, tarjouspyyntö liidinä). Turvaotsakkeet: `next.config.ts` asettaa kaikille muille reiteille `frame-ancestors 'none'` + `X-Frame-Options: DENY`; `/embed/*`:lle staattinen oletus on `frame-ancestors 'none'` ilman X-Frame-Options-otsaketta. Organisaatiokohtainen allowlist asetetaan `src/proxy.ts`:ssä (Next 16 `proxy`, ent. middleware) pyyntöhetkellä: se hakee `GET /api/public/orgs/{slug}/embed` (`enabled`, `allowed_origins`), validoi originit (`frameAncestors`: https tai http-localhost, ei polkua/jokereita) ja korvaa CSP:n `frame-ancestors`-direktiivin. Fail closed: tuntematon slug, pois käytöstä, API-virhe tai aikakatkaisu → `'none'`. Välimuisti 60 s (virhe 5 s). Staattinen config ei kelpaa allowlistille, koska se on organisaatiokohtainen ja muuttuu ajonaikana. Huom: iframen API-kutsut tulevat sovelluksen omasta originista (Origin-otsake), joten Asetukset lisää sovelluksen oman originin sallittuihin osoitteisiin automaattisesti (API tarkistaa Originin sessiota luotaessa).

**E2E vaihe 5.** `e2e/phase5.spec.ts`: ympäristö kuten muut (API + web); lisäksi `E2E_PARENT_OK` (oletus http://localhost:3999) ja `E2E_PARENT_BAD` (3998) ovat testin käynnistämiä upottavia sivustoja; testi ottaa upotuksen käyttöön demo-organisaatiolle (slug `demo-hirsi`).
