# Edistyminen

## 2026-12-12
- Aalto 0 valmis: repo-runko, 14 kehitysagenttia, projektimuisti, jaettu tietomalli, API-sopimus, siemenkirjasto, testirakennus.
- Aalto 1 käynnistetty: Vaara-kirjasto, geometria ja hirret, optimointi ja kustannukset, käyttöliittymä.
- Aalto 1 valmis: engine 52/52 testiä, käyttöliittymä build/lint/testit ok mock-tilassa. Kaikki hirsisäännöt ja nousukorkeudet simuloituja → tuotanto estetty, luonnostelu sallittu.
- Aalto 2 valmis: API + PostgreSQL, validoidut työkalut, AI-chat (Claude/simulaattori), PDF/CSV, Azure-infra ja CI.
- Aalto 3 valmis: käyttöliittymä kytketty API:in (e2e läpi), QA (12 bugia) ja tietoturvakatselmointi; kaikki bugit ja korkean riskin löydökset korjattu. Testit: engine 421, API 227, web 9, e2e 1.
- Seuraavaksi: Azure staging (odottaa omistajan kertaskriptiä), Vaaran tiedot, mallikirjasto.
- Nurkkatyypit: lohenpyrstönurkka (dovetail) ja citynurkka (city) lisätty ristinurkan, lyhytnurkan ja jiirinurkan rinnalle; lähteet docs/LOG_RULES.md, mitat simuloituja (OQ-V-009…011). Testit: engine 461, API 245, web 13.
- Azure staging: perusta, Key Vault ja konttikuvat luotu; tietokanta siirretty Pohjois-Eurooppaan kapasiteettipulan vuoksi.
- 2026-12-12: Staging toimii (ajo 48999325325 vihreä, savutesti /healthz OK). Web: https://lappilog-web.blackbush-e0f74109.swedencentral.azurecontainerapps.io. Ensimmäinen omistaja omistaja@lappilog.local luodaan käynnistyksessä (app/bootstrap.py), salasana Key Vaultin owner-password-salaisuudessa.

- 2026-12-12 Vaihe 2 (ammattisuunnittelu) toteutettu luonnostilassa: L/T/U-muodot, väliseinät T- ja X-liitoksin, katot (harja siivittäin, pulpetti, tasakatto) pinta-aloineen, terassit, huonealat, julkisivut mittaviivoin ja otsikkolohkoin, pysty- ja vaakaleikkaukset, tarjoukset v2 (tilakone, kate, ALV, asiakas/sisäinen PDF). Riippumaton QA (BUG-013…022) ja tietoturva (SEC-025…031) katselmoitu ja korjattu. Testit: engine 567, API 376, web 56 + e2e.
- 2026-12-13 Komponenttikirjastot (ikkunat, ovet, vuorilaudat, savupiiput, kiukaat, lauteet, Tikkurilan kuullotteet, katteet), 9 pohjamallia, vaihe 3 (myynti ja hankinta) ja vaihe 4 (teollinen valmistus) toteutettu, katselmoitu (QA BUG-023…045, SEC-035…041) ja korjattu. Testit: engine 848, API 555, web 138 + e2e.

## 2026-12-13 – Vaihe 5 valmis luonnostilassa (commitit 05f2e75, 4443823, 719f13f)
- Kielet fi/en (sv, de luonnoksina, 1 621 avainta), maaprofiilit FI/SE/NO/DE/AT/EE, ALV (FI vahvistettu), white label -brändäys, upotettava suunnittelija liideineen, markkinapaikan perusta.
- QA (docs/QA_PHASE5.md): 0 kriittistä/korkeaa, 4 keskitasoa; kaikki korjattu paitsi omistajapäätöksiä vaativat (OQ-I-006…009).
- Testit: engine 854, API 638, web vitest 187, e2e vihreä. CI ja Staging vihreät.

## 2026-12-13 – Konfiguraattori, rakenteet, tontti, mallisto ja dokumentit
- Kuluttajakonfiguraattori /rakenna jatkuvalla hinnalla, katto sivuun ja leikkausnäkymä, staging demo-kirjautumisella (D-017).
- Kantavat rakenteet (ristikot KPR, parrut, orret, pilarit, palkit), lumikuorma ja NR-säännöt, Puumestan hinnat (D-018, D-019).
- Tontti ja sijoittelu, asemapiirros (D-020). Tervaksen mallistoa vastaavat 6 pohjamallia, muokattava sauna (lauteet, ikkunat).
- Dokumentit (§10): IFC4-vienti ja alustavat lupapiirustukset (D-021, docs/DOCUMENTS.md).
- Testit: engine 1236, API 758, web vitest 234, e2e vihreä.

## 2026-12-13 – Esittelysivusto
- Julkinen esittelysivu `/esittely` (docs/ESITTELYSIVU.md): hero, näin se toimii, 10 näkymän esittely oikeilla kuvakaappauksilla, ominaisuudet, kohderyhmät, piirustukset, hyväksyntäketju, materiaalikirjasto, UKK. E2E 2/2 läpi.

## 2026-12-13 ilta
- Smartia- ja Salvos-kokoluokkia vastaavat 6 pohjamallia (yht. 24), parvi ja 1,5-kerros, katettu terassi, seinäpiirustukset hirsinumeroin (PDF) ja materiaali-Excel. Testit: engine 1508, API 774, web 244.
- 2026-12-14: esittelysivu on etusivu `/`, sovellus siirtyi polkuun `/app` (Markun päätös); `/esittely` → 308 `/`. "Pyydä esittely" -painike (mailto).
- 2026-12-29: alustava rakennemitoitus konfiguraattorissa (rakennuspaikka, koot, hinta, vaihtoehdot) ja lähtötietokooste rakennesuunnittelijalle (D-024). Testit: engine 1570 + 1 xfailed, API 673 + 2 ohitettu, web 244.

## 2026-12-29 – Maisemanäkymä ja perustukset
- Välilehti "Maisema" suunnittelijassa ja konfiguraattorissa: 9 maisemaa, oma valokuva (jää selaimeen), etualan maalaus, valaistus, siirto vetämällä ja kuvan lataus (docs/SCENE.md).
- Perustusvaihtoehdot (laatta, sokkeli, ryömintätila, pilarit, ruuvipaalut) korkeuksineen näkyvät 3D:ssä ja hinnassa. Hinnat esimerkkejä (OQ-F-001), mitoitus rakennesuunnittelijalle (OQ-F-002). Päätös D-023.

## 2026-12-29 – Perustusten hinnat verkosta
- Laatan, pilarin, ruuvipaalun ja ryömintätilan pohjan hinnat johdettu julkisista lähteistä (docs/SCENE.md); antura ja sokkeli yhä omia arvioita (OQ-F-001).
- Yleinen hinnasto päivittyy nyt tietokantaan julkaisussa, kun `pricing.json` muuttuu (`app/bootstrap.py`). Aiemmin ympäristöön jäi ensimmäisen käynnistyksen hinnasto.
