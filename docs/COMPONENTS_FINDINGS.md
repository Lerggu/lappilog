# Komponenttikirjastot: löydökset, puutteet ja lisenssihuomiot

Tarkistettu 2026-12-13 · koskee kirjastoja `manufacturers/components/*.json` v0.1

## Menetelmä ja luotettavuus

- Kaikki arvot luettiin julkisilta sivuilta ja PDF-tiedostoista automaattisella verkkolukijalla (WebFetch). Osa sivuista oli välimuistikopioita ajalta 2026-09–12. PDF-taulukoiden sarakkeiden kohdistus voi mennä lukiessa väärin. Tällaisiin riveihin on lisätty kenttä `extraction_note` tai `clearance_note`. **Ihmisen on tarkistettava jokainen arvo ennen tuotanto- tai tarjouskäyttöä.**
- Jälleenmyyjien sivut (K-Rauta, Taloon, Netrauta) katkesivat usein noin 100 000 merkin kohdalla. Tämän vuoksi osa teknisistä tiedoista ja kokokohtaisista hinnoista jäi lukematta, ja niiden arvo on `null`.
- Valmistajien sivuilla ei julkaistu hintoja. Hinnat ovat jälleenmyyjien kuluttajahintoja (sis. ALV, osa kampanjahintoja).

## Keskeiset lähteet

- Pihlan tuotekortit (Varma/Termo-ikkunat, ulko-ovet, Termo Patio): pihla.fi/wp-content/uploads/…
- Harvian tuotesivut (harvia.com/en/products/<koodi>): kiukaat, lasiovet ja WHP1500. Asennusohje WHP1500 IOM.
- Schiedel: Saunapiippu 115:n asennusohje, Rondo Plus -asennusohje (kg/m, harkkokoot, T600, läpiviennit), tuote-esite ja Permeterin tekniset tiedot.
- Jeremias Saunan Piippu Premium (asennusohje FIN/SWE v3.1).
- IKI: asennusohje 4/2020 (DoP-arvot). Narvi: NC 24- ja Kota Kuru -tuotekortit. HUUM: esite 2026. Helo: Himalaya Pure -ohje.
- Kaskipuu: PO-tuotekortti sekä Taloonin UO1- ja Kaski MEKA -tuotesivut (koot, karmisyvyydet, lisähinnat).
- K-Rauta: Lammin MSEA-131- ja Pihla MSEA -tuotesivut, Swedoor-karmit, peitelistat, ulkoverhouslaudat, laude-elementit sekä lauteiden mitoitusartikkelit.

## Puuttuvat tiedot (ei löytynyt julkisesti tai jäi lukematta)

### Ikkunat
- Pihlalta ei löytynyt moduulimitan ja karmin ulkomitan välistä sääntöä. Myöskään MSEA-vakiokokojen karmisyvyyttä ja U-arvoa ei löytynyt.
- Tiivi, Skaala, Fenestra ja Eskopuu jäivät tällä kierroksella hakematta. Tiivin BIM-kirjasto on ProdLibissä (ks. alla).
- Saunaikkunoilla ei ole U-arvoja (Pihla, Kaski MEKA). Pihlan saunaikkunan karmisyvyys puuttuu.
- Kytkentälisiä (ikkunoiden kytkentäpuitteita) ei löytynyt julkisista tuotekorteista.
- Valmistajilta ei löytynyt hirsitalokohtaisia asennusohjeita (painumavara, liukukarmi). Pihlan asennusohje viittaa vain talotoimittajan ohjeisiin.

### Ovet
- Pihlan ulko-ovien vakiokokoja ja karmin ulkomittoja ei löytynyt; ne ovat vain min–max-alueita.
- Swedoorin karmeista (602/607) ei ilmoitettu ulkomittoja millimetreinä, ja ovilehdet jäivät hakematta.
- Lahden Ovi, Tylö ja Sawo puuttuvat. Harvian lasiovien lasipaksuus löytyi vain alumiinikarmisesta mallista (8 mm karkaistu).

### Vuorilaudat
- Hirsitalojen tyypillisistä leveistä ja paksuista ulko- ja sisävuorilaudoista ei löytynyt julkista mittataulukkoa. Rivi `generic-ulkovuorilauta-hirsitalo` on merkitty statuksella `missing`. Talotoimittajien toimitussisältö-PDF:t, kuten Kuusamo Hirsitalot ja Honka, voivat sisältää näitä tietoja. Niitä ei luettu.
- Puuinfon puutavaraoppaan (2023) profiilitaulukot ovat kuvina, eikä niitä voitu lukea koneellisesti.
- K-Raudan listauksista puuttui puulaji (`wood=null`).

### Savupiiput
- Permeterin suojaetäisyys ja T-luokka löytyvät asennusohjeesta, jota ei luettu. Isokernin ulkomittoja ei löytynyt.
- Harvian WHP1500:n paino on ilmoitettu koko pakkaukselle, ei kg/m.
- Kastor, Helo ja Narvi (teräspiiput) sekä Lammin-elementtipiiput puuttuvat.

### Kiukaat
- Harvian tuotesivuilla ei ilmoiteta hormiliitännän suuntaa eikä halkaisijaa (poikkeus: Legend 240 SL:n datasheet, jossa liitäntä on ylhäällä, 115 mm).
- Legend 240:n teho on ilmoitettu 21 kW:ksi sekä tuotesivulla että datasheetissä. Arvo on poikkeuksellisen suuri, joten se kannattaa varmistaa.
- Kastor ja Saunum puuttuvat.
- HUUMin esitteessä suojaetäisyydet on sidottu kuvakirjaimiin ilman selitettä. Niistä on kirjattu vain `clearances_raw_mm`, ja `clearance_*` on `null`.
- Helo Himalayan mittoja (L×S×K) ei ollut luetussa osassa.
- Narvi NC 24 ja Kota Kuru: tehoa (kW) ei ilmoitettu.
- IKI: lähteessä on halkaisija ja tulipesän syvyys mutta ei leveyttä. Hormiliitännän suunta on päätelty (`back`), joten se pitää tarkistaa.

### Lauteet
- Sawon, Harvian (Formula), Tylön, Finnmarkin ja Saunatontun laudesarjojen mittoja ei haettu.
- RT-kortit ovat maksullisia, eikä niitä luettu. Myöskään Saunaseuran ohjetta ei löytynyt koneluettavana. Guideline-arvot perustuvat K-Raudan julkisiin mitoitusartikkeleihin.
- Irtolauteelle ei löytynyt mitoitusohjetta.

## BIM-, IFC- ja CAD-lähteet (vain linkit, ei tiedostoja repoon)

| Lähde | URL | Huomio |
|---|---|---|
| ProdLib (suomalainen BIM-kirjasto) | https://www.prodlib.com/ | Valmistajasivuja, esim. Tiivi: https://www.prodlib.com/tiivi. Revit- ja ArchiCAD-objekteja. |
| BIMobject, saunat | https://www.bimobject.com/en/categories/sports-recreation/saunas | Hakutuloksissa vain Sunlighten. Harvian, Pihlan ja Schiedelin objekteja ei löytynyt. |
| NBS Source (ovet ja ikkunat, FI) | https://source.thenbs.com/fi/gb/category/bim/ovet-ikkunat-ja-luukut/ndwwX39PgbyjJGbveGwpLu | Ei tarkistettu tarkemmin. |
| Schiedel, saksalainen suunnitteluaineisto | https://www.schiedel.com/downloads/de-DE/Planungsunterlagen/2022-05-planungshandbuch-absolut.pdf | Absolutin suunnittelukäsikirja (DE). Absolut ei ole Schiedelin suomalaisessa tuote-esitteessä. |
| ArchiExpo, Harvia-katalogit | https://pdf.archiexpo.com/pdf/harvia/electric-heaters/9998-447525.html | PDF-katalogi. |
| CGTrader (Harvia Legend, Virta Pro) | https://www.cgtrader.com/3d-models/interior/other/sauna-heater-harvia-legend | Kolmannen osapuolen 3D-malleja. **Lisenssi tarkistettava, ei valmistajan omia. Älä käytä ilman lupaa.** |

**Lisenssihuomiot:** Tuotekuvia, BIM-, IFC-, DXF- tai STEP-tiedostoja ei kopioitu repoon. Valmistajien objektien käyttöehdot sallivat yleensä käytön suunnitteluun mutta eivät uudelleenjakelua SaaS-kirjastossa. Ennen kuin objekteja upotetaan sovellukseen, tarvitaan valmistajan lupa tai lisenssi (kirjataan OPEN_QUESTIONS.md:hen). Mittadata (numerot) on kirjattu lähdeviittein faktatietona.

## Avoimet kysymykset (ehdotus OPEN_QUESTIONS.md:hen)

1. Saako valmistajien BIM-objekteja käyttää sovelluksen 3D-näkymässä? Tarvitaanko valmistajakohtainen sopimus?
2. Mitkä ikkuna-, ovi- ja kiuastoimittajat kuuluvat yrityksen todelliseen valikoimaan (CLAUDE.md §8)? Kirjastoa kannattaa laajentaa niiden mukaan.
3. Hirsitalon vuorilautojen ja painumavarojen vakiomitat: mikä on talotoimittajan oma standardi?
