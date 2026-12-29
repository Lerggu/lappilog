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

Määrät lasketaan ulkoseinistä: laatan ala, sokkelin pituus ja pilarit enintään 2 000 mm välein. Korkeudet, jako ja hinnat (`pricing.json` → `foundation_types`) ovat omia luonnosarvoja ja **esimerkkihintoja** (`is_example`, OQ-F-001), eivätkä ne sisällä maanrakennusta. `FOUNDATION_SIZING_REQUIRED` estää tuotannon: mitoitus vaatii pohjatutkimuksen ja rakennesuunnittelijan (OQ-F-002). Ilman valintaa hintaan ei tule perustuksia ja vanhat suunnitelmat säilyvät ennallaan.

## Testit
`engine/tests/test_foundation.py`, `services/api/tests/test_configurator_foundation.py`, `apps/web/src/lib/scene.test.ts`, `apps/web/e2e/scene.spec.ts`.
