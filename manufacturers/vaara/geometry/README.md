# Vaara geometria (DXF / STEP) - lahteet ja tila

Tarkistettu 2026-12-12 (vaara-material-specialist, vaihe 2). Status: **missing** - yhtaan ladattavaa DXF/STEP-tiedostoa ei loytynyt.

| Lahde | Tulos | Status |
|---|---|---|
| https://vaaranpalkki.fi/ | Ainoa lataus "Lataa Vaara Stabil tekninen dokumentaatio" on yhteydenottolomake (nimi, yritys, maa). Ei suoria tiedosto-URL:ita, ei DXF/STEP:ia. Lomaketta ei taytetty (vaatii omistajan paatoksen, henkilo-/yritystietojen luovutus). | missing (mahdollinen lomakkeen takana) |
| https://vaara.fi/wp-content/uploads/2023/02/tuotekatalogivaara.pdf | Ei poikkileikkauspiirrosta eika CAD-linkkeja (Stabil s.5-6). | missing |
| https://puuinfo.fi/tuotteet/insinooripuutuotteet/painumaton-vaara-stabil-hirsi/ | Vain tuotekuva https://puuinfo.fi/wp-content/uploads/2025/02/aihio_manty1-1004x1024.png (ei mitoitettu piirros). | missing |
| https://www.eota.eu/etassessments/15978 | Vain metatiedot (ETA 22/0397 v2); ei ladattavaa PDF:aa. ETA-dokumentin liitteissa voi olla poikkileikkauspiirros - ei luettu. | unverified |

## Lisenssiharkinta
- Valmistajan piirrokset ovat tekijanoikeudella suojattuja. Ala lataa, kopioi tai uudelleenjulkaise niita ilman Vaaran kirjallista lupaa.
- Tiedostot tallennetaan tahan hakemistoon (dxf/, step/) vasta, kun Vaaralta on kirjallinen lupa kayttaa niita ohjelmistossa ja sen tuotteissa (OQ-V-006). Tallenna lupa documents/-hakemistoon.
- Isoja binaareja ei tallenneta tahan repoon ilman erillista paatosta (harkitse S3/Git LFS).
- Kuvan aihio_manty1.png kaytto tarkkana geometriana on kielletty (valokuva/renderi, ei mitoitettu).

## Seuraavat askeleet
1. Pyyda Vaaralta (janne.vaara@vaara.fi, asiakaspalvelu@vaara.fi) DXF/STEP-poikkileikkaukset kaikille 7 profiilille + lupa kayttoon (OQ-V-006, OQ-V-012).
2. Pyyda ETA 22/0397 koko asiakirja liitteineen (OQ-V-005).
3. Kun saatu: lisaa tiedostot, paivita profiles.json cross_section (status verified_from_source) ja tama taulukko.
