import type { Issue } from "@/types";
import type { Selection } from "./store";

/** Moottorin issue-koodien selkokieliset otsikot ja korjausvihjeet (docs/GEOMETRY_ENGINE.md, issue-taulukot). Palvelimen viesti näytetään aina rinnalla. */
export const ISSUE_INFO: Record<string, { title: string; hint?: string }> = {
  // kiuas
  HEATER_NOT_IN_SAUNA: { title: "Kiuas ei ole saunahuoneessa", hint: "Siirrä kiuas huoneeseen, jonka käyttötarkoitus tai nimi on sauna." },
  HEATER_ROOM_VOLUME: { title: "Löylyhuoneen tilavuus ei sovi kiukaalle", hint: "Vaihda kiuas, jonka tilavuusalue sopii, tai muuta huoneen kokoa." },
  HEATER_ROOM_HEIGHT: { title: "Löylyhuone on matalampi kuin kiuas vaatii", hint: "Kasvata seinäkorkeutta tai valitse matalampaan tilaan sopiva kiuas." },
  HEATER_CLEARANCE: { title: "Kiukaan suojaetäisyys hirsiseinään ei riitä", hint: "Siirrä kiuasta kauemmas seinästä (katkoviivalla piirretty suojaetäisyysalue ei saa osua seinään)." },
  HEATER_NO_CHIMNEY: { title: "Puukiukaalle ei ole savupiippua", hint: "Lisää savupiippu kiukaan päälle tai viereen." },
  HEATER_CHIMNEY_FAR: { title: "Savupiippu on kaukana kiukaasta", hint: "Siirrä piippu lähemmäs kiuasta (luonnosraja 1 500 mm)." },
  HEATER_FLUE_MISMATCH: { title: "Savuliitäntä ja hormi eivät täsmää", hint: "Valitse hormin halkaisija tai liitäntätapa kiukaalle sopivaksi." },
  // savupiippu
  CHIMNEY_CLEARANCE: { title: "Savupiippu liian lähellä hirsiseinää", hint: "Siirrä piippua tai valitse tuote, jonka suojaetäisyys on pienempi." },
  CHIMNEY_HEIGHT_LOW: { title: "Savupiippu on liian matala", hint: "Korota piippua luonnossäännön mukaan (harjan yläpuolelle). Tarkista tuotteen asennusohje." },
  CHIMNEY_HEIGHT_SIMULATED: { title: "Savupiipun korkeus on luonnosarvo", hint: "Tarkista korkeus tuotteen asennusohjeesta ja voimassa olevista määräyksistä." },
  SAUNA_CEILING_ASSUMED: { title: "Saunan sisäkorkeus on oletettu", hint: "Anna kiukaalle sisäkorkeus (ceiling_height_mm), kun katon korko tiedetään." },
  // lauteet
  BENCH_OUTSIDE_ROOM: { title: "Laude ei mahdu huoneeseen", hint: "Lyhennä lauteita tai siirrä ne huoneen sisään." },
  BENCH_HEATER_CLASH: { title: "Laude on päällekkäin kiukaan kanssa", hint: "Siirrä lauteet tai kiuas erilleen." },
  BENCH_HEATER_CLEARANCE: { title: "Laude on kiukaan suojaetäisyyden sisällä", hint: "Siirrä lauteita kauemmas kiukaasta." },
  BENCH_TIERS_INVALID: { title: "Lauteen tasot eivät mahdu", hint: "Vähennä tasoja tai pienennä tasojen nousua." },
  BENCH_SHAPE_SIMPLIFIED: { title: "Laudemuoto on yksinkertaistettu", hint: "L-, U- ja kulmalaude piirretään toistaiseksi suorana." },
  // kalusteet yleisesti
  FIXTURE_COLLIDES_WALL: { title: "Kaluste on seinän sisällä", hint: "Siirrä kalustetta huoneen sisälle." },
  FIXTURE_OVERLAP: { title: "Kalusteet ovat päällekkäin", hint: "Siirrä toista kalustetta." },
  FIXTURE_OUTSIDE_BUILDING: { title: "Kaluste on rakennuksen ulkopuolella", hint: "Siirrä kaluste rakennuksen sisälle." },
  FIXTURE_ROOM_UNKNOWN: { title: "Kalusteen huonetta ei löydy" },
  FIXTURE_PARAM_INVALID: { title: "Kalusteen parametri on virheellinen" },
  FIXTURE_PARAM_UNKNOWN: { title: "Tuntematon kalusteparametri" },
  FIXTURE_PRODUCT_REQUIRED: { title: "Kalusteelle puuttuu tuote", hint: "Valitse kiukaalle ja savupiipulle tuote tuoteselaimesta." },
  FIXTURE_PRODUCT_KIND_MISMATCH: { title: "Tuote ei sovi kalusteen lajiin" },
  // aukot, vuorilaudat
  OPENING_PRODUCT_SIZE_MISMATCH: { title: "Aukon koko ei vastaa valittua tuotetta", hint: "Valitse tuote uudelleen ja ota käyttöön 'mitoita aukko tuotteen mukaan'." },
  OPENING_PRODUCT_KIND_MISMATCH: { title: "Tuote ei sovi aukon lajiin", hint: "Ikkunatuote kuuluu ikkunaan ja ovituote oveen." },
  TRIM_REF_INVALID: { title: "Vuorilaudan tuote on virheellinen" },
  TRIM_OUTSIDE_WALL: { title: "Vuorilauta ulottuu seinän ulkopuolelle", hint: "Valitse kapeampi vuorilauta tai siirrä aukkoa." },
  TRIM_OVERLAP: { title: "Kahden aukon vuorilaudat ovat päällekkäin", hint: "Siirrä aukkoja kauemmas toisistaan tai valitse kapeampi lauta." },
  TRIM_USE_MISMATCH: { title: "Vuorilauta on tarkoitettu toiselle puolelle" },
  TRIM_EXTERIOR_ON_INTERIOR_WALL: { title: "Ulkovuorilautaa ei käytetä väliseinällä" },
  // pintakäsittely ja kate
  ROOF_PITCH_MATERIAL: { title: "Kattokaltevuus ei sovi valitulle katteelle", hint: "Muuta kattokaltevuutta tai valitse kate, jonka kaltevuusalue sopii." },
  ROOF_COLOR_UNKNOWN: { title: "Katteella ei ole valittua väriä", hint: "Valitse väri katteen värivaihtoehdoista." },
  ROOF_COLOR_WITHOUT_MATERIAL: { title: "Katon väri ilman katemateriaalia", hint: "Valitse ensin katemateriaali." },
  ROOF_MATERIAL_NO_ROOF: { title: "Kattoa ei ole, joten katteen määrää ei lasketa" },
  ROOF_COLOR_NOT_SELECTED: { title: "Katteen väriä ei ole valittu" },
  ROOF_MAX_PITCH_UNKNOWN: { title: "Katteen suurin kaltevuus ei ole tiedossa", hint: "Tarkista yläraja valmistajalta, jos katto on jyrkkä." },
  FINISH_REF_INVALID: { title: "Pintakäsittelyn tuote on väärää lajia" },
  FINISH_USE_MISMATCH: { title: "Kuullote on tarkoitettu toiselle pinnalle", hint: "Sallittu, mutta tarkista käyttökohde pakkauksesta." },
  FINISH_COLOR_HEX_MISSING: { title: "Sävylle ei ole näyttöväriä", hint: "3D-näkymässä käytetään oletusväriä; sävy tarkistetaan värikartasta." },
  FINISH_QUANTITY_SIMULATED: { title: "Kuullotteen ja katteen määrät ovat luonnosarvoja" },
  // komponenttidata
  COMPONENT_UNKNOWN: { title: "Tuotetta ei löydy kirjastosta" },
  COMPONENT_DATA_MISSING: { title: "Tuotteen tärkeä tieto puuttuu", hint: "Tuotteen puuttuva arvo estää tuotannon, ei luonnostelua. Pyydä tieto valmistajalta." },
  COMPONENT_DATA_UNVERIFIED: { title: "Tuotteen tietoja ei ole vahvistettu" },
  COMPONENT_DATA_GUIDELINE: { title: "Tuotteen tiedot ovat yleisiä mitoitusohjeita" },
  COMPONENT_PRICE_MISSING: { title: "Tuotteen hinta puuttuu", hint: "Hinta lisätään, kun julkinen tai tarjottu hinta on tiedossa." },
  COMPONENT_LIBRARY_ISSUES: { title: "Komponenttikirjaston lataushuomioita" },
};

export function issueTitle(i: Pick<Issue, "code">): string | null { return ISSUE_INFO[i.code]?.title ?? null; }
export function issueHint(i: Pick<Issue, "code">): string | null { return ISSUE_INFO[i.code]?.hint ?? null; }

/** Issuen kohde valinnaksi: FX = kaluste, O/D = aukko, W = seinä, R = huone, T = terassi. */
export function issueSelection(entityId: string | null | undefined): Selection {
  if (!entityId) return null;
  if (/^FX\d+/.test(entityId)) return { kind: "fixture", id: entityId };
  if (/^[OD]\d+$/.test(entityId)) return { kind: "opening", id: entityId };
  if (/^W\d+$/.test(entityId)) return { kind: "wall", id: entityId };
  if (/^R\d+$/.test(entityId)) return { kind: "room", id: entityId };
  if (/^T\d+$/.test(entityId)) return { kind: "terrace", id: entityId };
  return null;
}
