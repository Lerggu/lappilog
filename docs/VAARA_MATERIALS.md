# VAARA Stabil -materiaalit

Kirjaston versio 0.2, 2026-12-12. Data: `manufacturers/vaara/`. Kaikki alla oleva on luettu lähteistä (ks. manufacturers/vaara/documents/README.md); mikään ei ole muistista.

## Profiilit ja aihiot
| Profiili | Aihio | Nimellismitta | Aihio | Tehollinen nousukorkeus | Status |
|---|---|---|---|---|---|
| 110 × 210 | 116 × 237 | katalogi 2023 | katalogi 2023 | 200 mm (simulated) | preliminary |
| 110 × 260 | 116 × 288 | katalogi | katalogi | 250 (simulated) | preliminary |
| 134 × 210 | 141 × 237 (238?) | katalogi | katalogi/Puuinfo ristiriita | 200 (simulated) | preliminary |
| 134 × 260 | 141 × 288 | katalogi + vaaranpalkki.fi | katalogi, Puuinfo | 250 (simulated) | preliminary (mitat verified verkkosivulla) |
| 202 × 260 | 210 × 288 | katalogi + vaaranpalkki.fi | katalogi, Puuinfo | 250 (simulated) | sama |
| 240 × 260 | 248 × 288 | katalogi | katalogi, Puuinfo | 250 (simulated) | preliminary |
| 270 × 260 | 278 × 288 | katalogi + vaaranpalkki.fi | katalogi, Puuinfo | 250 (simulated) | sama |

Vakiopituus 12 200 mm: Puuinfo (preliminary). Puulaji: mänty tai kuusi (pintapuu), katalogi + Puuinfo.
Rakenne: liimapuupalkki, jossa osa lamelleista pystyssä (vaaranpalkki.fi). Painuma: Puuinfo sanoo, ettei sitä tarvitse huomioida tavanomaisilla painumisvaroilla; numeroarvoa ei ole.

## Sertifikaatit
ETA 22/0397 (versio 2, 27.11.2022, haltija Vaaran Palkki Oy, Eurofins, EAD 130022-00-0304, AVCP 1; kattaa Vaara Classic ja Vaara Stabil) – vain metatiedot luettu. CE, EN 14081-1, PEFC (verkkosivu). DoP: ei löytynyt.

## 237 vs 238 mm (141 mm aihio)
- Katalogi 2023 (s.6): 141 × 237. 238 ei esiinny missään.
- Puuinfo-listaus (4.2.2025): "141x238x12 200 mm" (muut aihiot 288, 141x288 jne.). Puuinfon taulukoissa ei sarakeotsikoita.
- vaaranpalkki.fi: aihiomittoja ei listata. ETA-sivu: mittoja ei.
- Päätelmä: ristiriita on todellinen ja avoin. Kirjastossa 237 (valmistajan katalogi), 238 kirjattu huomautukseksi. Vaaran vahvistus tarvitaan ennen tuotantoa (OQ-V-001).

## Puuttuu (null)
Tuotetunnukset, tehollinen nousukorkeus (kaikki simulated), tiheys, kosteus (Stabil-hirrelle), lujuusluokka, lämmönjohtavuus, painuman numeroarvo, pontti ja poikkileikkaus, toleranssit, maksimipituus, työstösäännöt, liitokset, hinnat, minimitilaus, toimitusajat, DoP, ETA-asiakirjan sisältö, DXF/STEP, API.
Huom: katalogin 8 % kosteus (s.13) ja C24–C35 (s.15) koskevat muita tuotteita, ei Stabil-hirttä.

## Vaihe 2 (kirjasto 0.3, 2026-12-12)
- Poikkileikkaus: `profiles.json` sisältää nyt `cross_section`-kentät (pontti, ura, tiivisteurat, viiste, lamelli) - kaikki null / status missing; vain lamellirakenne kuvattu laadullisesti (vaaranpalkki.fi). Julkisista lähteistä ei löytynyt pontin muotoa.
- Luonnosoletukset: `profile_sketch_defaults.json` (simulated, vain visualisointiin).
- Nurkkatyypit: Vaara ei nimeä niitä; jatkojalostaja salvoo nurkat (vaaranpalkki.fi). `joints.json` vaara_supported = null.
- DXF/STEP: ei löytynyt; ks. `manufacturers/vaara/geometry/README.md`.
- Esimerkkihinnat katolle ja terassille: `pricing.json` items.*_example (ei Vaaran hintoja).
- Yksityiskohdat ja uudet avoimet kysymykset: `docs/VAARA_PHASE2_FINDINGS.md`.

## Lähteiden saatavuus
vaara.fi/vaaran-palkki/ ei latautunut. Tekniset tiedot ovat vaaranpalkki.fi:ssä lomakkeen takana (ei luettu). ETA-PDF:ää ei löytynyt julkisesta hausta.
