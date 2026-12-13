# Tiekartta

Vaiheet CLAUDE.md §16:n mukaan. Tila 2026-12-12.

| Vaihe | Sisältö | Tila |
|---|---|---|
| 1. MVP | Projektit, Vaara-kirjasto, suorakulmainen rakennus, hirret, aukot, 3D/2D, chat, materiaalit, kustannukset, katkaisuoptimointi, tallennus, PDF/CSV | Toteutettu luonnostilassa; odottaa Vaaran vahvistamia tietoja (OPEN_QUESTIONS.md) ja Azure-julkaisua |
| 2. Ammattisuunnittelu | Monimutkaiset muodot, väliseinät, katot, terassit, oikeat profiilit (DXF/STEP) ja liitokset, julkisivut ja leikkaukset, tarjoukset | Toteutettu luonnostilassa 2026-12-12 (L/T/U, väliseinät T/X, harja/pulpetti/tasakatto siivittäin, terassit, julkisivut, leikkaukset, tarjoukset v2). Oikeat profiilit (DXF/STEP) ja liitossäännöt odottavat Vaaraa (OQ-V-012…016) |
| 3. Myynti ja hankinta | Asiakasportaali, tilaukset, jälleenmyyjät, hyväksytyt tarjoukset | Toteutettu 2026-12-13: asiakasportaali (kutsut, jaot, kommentit), tarjouspyynnöt, asiakkaan hyväksyntä, tilaukset ja toimitukset, jälleenmyyjät ja provisiot. Avoinna: sähköpostikutsut/-vahvistus, provisiomalli (OQ-P-*) |
| 4. Teollinen valmistus | CNC-adapterit (Hundegger, WEINMANN, Krüsi) vasta rajapintojen varmistuttua, varasto, QR, laadunvalvonta, logistiikka | Toteutettu luonnostilassa 2026-12-13: tuotantotyöt ja vapautusportti (hyväksynnät, validointi), koneprofiilit ja jonot, varasto ja varastopätkät optimoinnissa, QR-tarrat ja skannaus, laadunvalvonta, pakkaus ja kuormat, kokoonpano-ohje, reklamaatiot. Konekohtaiset CNC-adapterit ja BTLx odottavat rajapintoja (OQ-P4-004); vapautus estetty kunnes Vaaran tiedot vahvistettu |
| 5. Kansainvälistyminen | Kielet, maakohtaiset säännöt, white label, markkinapaikka | Toteutettu luonnostilassa ja stagingissa 2026-12-13 (fi, en; sv/de luonnoskäännökset; maaprofiilit; white label; upotus; markkinapaikan perusta). Avoinna: sv/de-kielentarkastus, muiden maiden ALV- ja rakennussäännöt, CAPTCHA, DNS-vahvistus |

## Seuraavat askeleet vaiheessa 1
1. Azure staging käyttöön (omistajan kertaskripti `infra/bootstrap/setup-azure.sh`).
2. Vaaran tiedot: nousukorkeudet, liitossäännöt, hinnasto, DXF/STEP (OQ-V-001…008).
3. Mallikirjasto: parametriset sauna-, mökki- ja talopohjat.
4. Leikkausnäkymä, chat-historian palautus, lukittujen polkujen näyttö virheessä.
