# Tiekartta

Vaiheet CLAUDE.md §16:n mukaan. Tila 2026-12-12.

| Vaihe | Sisältö | Tila |
|---|---|---|
| 1. MVP | Projektit, Vaara-kirjasto, suorakulmainen rakennus, hirret, aukot, 3D/2D, chat, materiaalit, kustannukset, katkaisuoptimointi, tallennus, PDF/CSV | Toteutettu luonnostilassa; odottaa Vaaran vahvistamia tietoja (OPEN_QUESTIONS.md) ja Azure-julkaisua |
| 2. Ammattisuunnittelu | Monimutkaiset muodot, väliseinät, katot, terassit, oikeat profiilit (DXF/STEP) ja liitokset, julkisivut ja leikkaukset, tarjoukset | Toteutettu luonnostilassa 2026-12-12 (L/T/U, väliseinät T/X, harja/pulpetti/tasakatto siivittäin, terassit, julkisivut, leikkaukset, tarjoukset v2). Oikeat profiilit (DXF/STEP) ja liitossäännöt odottavat Vaaraa (OQ-V-012…016) |
| 3. Myynti ja hankinta | Asiakasportaali, tilaukset, jälleenmyyjät, hyväksytyt tarjoukset | Tilaus- ja tarjousluonnokset olemassa (ei lähetystä) |
| 4. Teollinen valmistus | CNC-adapterit (Hundegger, WEINMANN, Krüsi) vasta rajapintojen varmistuttua, varasto, QR, laadunvalvonta, logistiikka | Ei aloitettu; tuotantoon vapautus estetty |
| 5. Kansainvälistyminen | Kielet, maakohtaiset säännöt, white label, markkinapaikka | Ei aloitettu |

## Seuraavat askeleet vaiheessa 1
1. Azure staging käyttöön (omistajan kertaskripti `infra/bootstrap/setup-azure.sh`).
2. Vaaran tiedot: nousukorkeudet, liitossäännöt, hinnasto, DXF/STEP (OQ-V-001…008).
3. Mallikirjasto: parametriset sauna-, mökki- ja talopohjat.
4. Leikkausnäkymä, chat-historian palautus, lukittujen polkujen näyttö virheessä.
