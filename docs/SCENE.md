# Maisemanäkymä ja perustukset

Käyttäjä sijoittaa suunnitellun rakennuksen valmiiseen maisemaan tai omaan valokuvaansa, vaihtaa perustustavan ja näkee sen hinta-arvion. Näkymä on välilehti **Maisema** suunnittelijassa (`/app`) ja konfiguraattorissa (`/rakenna`).

Näkymä on havainnekuva. Rakennuksen geometria tulee aina mallista, eikä sijoitus muuta suunnitelmaa eikä tontin asemapiirrosta. Kuvageneraattoria ei käytetä.

## Maisemat
Järvenranta, merenranta, joenvarsi, peltoaukea, metsäpiha, tunturi, ruskatunturi, talvitunturi ja talvinen järvi. Maasto, puut, kivet, heinä, vesi ja taivas lasketaan koodilla (`src/lib/scene.ts`, `components/scene/Landscape.tsx`): sama syöte tuottaa saman maiseman, eikä ulkoisia kuvia ladata. Maa tasataan rakennuksen kohdalla ja liitetään ympäristöön soralla, kosketusvarjolla ja heinällä.

Suositus valitaan käytön mukaan: sauna järvenrantaan, vähintään 80 m² rakennus peltoaukealle, muut metsäpihaan. Se on oma luonnossääntö.

## Oma kuva
- JPG, PNG tai WebP, enintään 40 Mt. Kuva pienennetään (pitkä sivu 2 400 px) ja pakataan uudelleen, jolloin EXIF-tiedot poistuvat.
- **Kuva jää selaimeen** (IndexedDB, `src/lib/sceneStorage.ts`). Sitä ei lähetetä palvelimelle, joten se ei näy toisella laitteella eikä jaetussa linkissä.
- Horisonttiviiva ja polttoväli (kinovastaava, kuvan pitkä sivu 36 mm) määräävät kameran kallistuksen ja kuvakulman, kuvauskorkeus mittakaavan. Oletukset (26 mm, 1,6 m) vastaavat tavallista puhelinkuvaa.
- Etualan sivellin jättää maalatun kohdan (puu, aita) rakennuksen eteen.
- Rakennuksen valo sävytetään kuvan keskisävyn mukaan.
- Maa oletetaan tasaiseksi. Rinne ja linssivääristymä eivät ole mukana.

"Lataa kuva" tallentaa PNG:n, jossa on merkintä "Havainnekuva". Oman kuvan koko säilyy, maisemakuva on 1 920 px leveä.

## Havainnekuvan yksinkertaistukset
Aukoille, joille ei ole valittu tuotetta, piirretään tavallinen karmi, lasi tai ovi ja vuorilaudat. Kate piirretään rakenteiden päälle ja nurkan yli menevä hirrenpää lyhennetään lappeen alle (`trimEnds`). Terassin tolpat piirretään enintään 2 m välein. Nämä eivät muuta mallia, luetteloita eivätkä hintoja.

## Perustukset
Laskenta: `engine/logengine/foundation.py`, työkalu `set_foundation {system, height_mm?}`, konfiguraattorissa `config.foundation`.

| system | Nimi | Oletuskorkeus | Lattia sisältyy |
|---|---|---|---|
| slab | Maanvarainen laatta | 300 mm | kyllä |
| strip | Sokkeli ja maanvarainen laatta | 400 mm | kyllä |
| crawl_space | Sokkeli ja ryömintätila | 600 mm | ei |
| piers | Pilariperustus | 500 mm | ei |
| screw_piles | Ruuvipaalut | 500 mm | ei |

Määrät lasketaan ulkoseinistä: laatan ala, sokkelin pituus ja pilarit enintään 2 000 mm välein. Korkeudet, jako ja hinnat (`pricing.json` → `foundation_types`) ovat luonnosarvoja ja **arviohintoja** (`is_example`, OQ-F-001), eivätkä ne sisällä maanrakennusta. `FOUNDATION_SIZING_REQUIRED` estää tuotannon: mitoitus vaatii pohjatutkimuksen ja rakennesuunnittelijan (OQ-F-002). Ilman valintaa hintaan ei tule perustuksia ja vanhat suunnitelmat säilyvät ennallaan.

### Hintojen lähteet (haettu 2026-12-29)
Kuluttajahinnat on muunnettu alv 0 %:ksi jakamalla 1,255:llä. Katteet ja ALV lisätään asiakashintaan kuten muillakin riveillä.

| Rivi | alv 0 % | Peruste (sis. ALV) |
|---|---|---|
| Laatta €/m² | 127 | [Remppakamu](https://remppakamu.fi/lattiaremontti/betonilattian-valu/): 56 m² 7 850 € = 140 €/m² + eristeet 20 €/m² ([Remonttireitti](https://remonttireitti.fi/laskurit/perustus)) |
| Pilari €/kpl | 158 + näkyvä osa 130 €/jm | [Kiinteistöhuolto Rautio](https://kiinteistohuoltorautio.fi/terassin-pohjatyot-3-perustustapaa-hinta-arviot-2026/): tarvikkeet 40–70 € + työ 150–300 €; alv oletettu |
| Ruuvipaalu €/kpl | 199 | [Hansatalo24](https://hansa24.fi/blog/ruuvipaalu-asennus-hinta/): 200–300 € asennettuna; Rautio 150–350 € |
| Ryömintätilan pohja €/m² | 32 | [Höyryässä](https://hoyrya.fi/alapohjan-eristys-puhallussepelilla/): 30–50 € asennettuna; alv oletettu |
| Antura 85 €/jm, sokkeli 120/270/290 €/m², reunavahvistus 55 €/jm | | Oma arvio (`own_estimate`), julkista nykyistä yksikköhintaa ei löytynyt |

Vertailu 48 m²:n testirakennuksella ennen katetta, sis. ALV: laatta 234 €/m² ja antura + sokkeli + laatta 330 €/m². [Massoin](https://massoi.com/rakennusalan-hinnat) haarukat ovat 150–250 ja 200–350 €/m² maanrakennuksineen, joten arviot ovat haarukoiden yläpäässä. Remonttireitin keskiarvolaskuri antaa selvästi vähemmän (noin 100 €/m² ilman maatöitä).

## Testit
`engine/tests/test_foundation.py`, `services/api/tests/test_configurator_foundation.py`, `apps/web/src/lib/scene.test.ts`, `apps/web/e2e/scene.spec.ts`.
