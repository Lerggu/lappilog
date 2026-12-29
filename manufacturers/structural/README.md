# Rakennekirjasto (`structural.json`) – lähdeluettelo

Kirjasto on **luonnos** (`library_version` structural-0.2-draft). Alustavan mitoituksen lähtöarvot ovat
`preliminary_design.json`-tiedostossa (lähde ja status per arvo; docs/GEOMETRY_ENGINE.md "Alustava mitoitus"). Mitoitus kuuluu
rakennesuunnittelijalle ja kattoristikot ristikkovalmistajalle (CLAUDE.md §14). Moottorin käyttö:
docs/GEOMETRY_ENGINE.md "Kantavat rakenteet". Puuttuvat tiedot: OPEN_QUESTIONS.md OQ-ST-001…009.

Statukset: `verified` (tarkistettu nimetystä lähteestä), `source_published` (julkaistu nimetyssä julkisessa lähteessä,
kirjattu omistajan toimeksiannosta; `agent_verified` kertoo, onko kehittäjä/agentti lukenut lähteen itse),
`preliminary` (yleinen kaupallinen nimellismitta tai oletus), `simulated` (luonnosoletus), `missing` (null).

| Osio | Sisältö | Lähde | Päiväys | Status |
|---|---|---|---|---|
| `sections[]` | sahatavara- ja liimapuupoikkileikkausten nimellismitat | yleiset kaupalliset mittasarjat | 2026-12-13 | preliminary (OQ-ST-005) |
| `connectors[]`, `sheathing[]`, `underlays[]` | kiinnikkeiden ja laudoitusten luonnosmääräsäännöt | luonnos | 2026-12-13 | simulated |
| `system_defaults` | k-jaot ja oletuspoikkileikkaukset, `open_side` (katoksen pilari, palkki, pilariväli 2 400 mm) | luonnos | 2026-12-13 | simulated (OQ-ST-006, OQ-ST-009) |
| `span_tables[]` | jännevälitaulukot | – (tyhjä) | – | missing (OQ-ST-001) |
| `snow_rules` | μ1 harja- ja pulpettikatolle, Ce = Ct = 1,0 | SFS-EN 1991-1-3 §5.3.2, taulukko 5.2 | 2026-12-13 | source_published, `agent_verified: false` (OQ-ST-007) |
| `truss_rules` | NR-ristikoiden vähimmäismitat, sahatavara, lujuusluokat, yksiosaisen korkeus, ristikkotyypit | Rakennustieto Oy, *Naulalevyrakenteiden suunnitteluohje* v1.0, 25.3.2024, https://tiedostot.rakennustieto.fi/Naulalevyrakenteiden%20suunnitteluohje_250324.pdf | 2026-12-13 | source_published, `agent_verified: false` (OQ-ST-008) |

Maan ominaislumikuorman arvojoukko on maaprofiilissa (`manufacturers/countries/country_profiles.json` →
`FI.snow_load.characteristic_ground_values_kn_m2` = 2,0 / 2,5 / 2,75 / 3,0 / 3,5 kN/m²; lähde: Ympäristöministeriön
asetus lumikuormista 6/16, SFS-EN 1991-1-3:n kansallinen liite, voimaan 1.1.2017; `agent_verified: false`, OQ-ST-002).

## Tarkistamatta jääneet lähteet (2026-12-13)

Kehitysympäristön verkkorajaus esti seuraavien lataamisen; arvot on kirjattu omistajan toimeksiannon tekstistä eikä
niitä ole verrattu alkuperäiseen:

- Rakennustieto: Naulalevyrakenteiden suunnitteluohje (PDF) – myös liitteen 1 mittasuositukset (ei viety kirjastoon).
- Ympäristöministeriön asetus lumikuormista 6/16 (kartta ja arvojoukko).
- SFS-EN 1991-1-3 (maksullinen standardi).
- Vieskan Elementti: https://vieskanelementti.fi/halli-omilla-mitoilla ja /moduulihallit (pohjamallien 2,4 m moduuli;
  hintoja ei käytetä).

Saksi- ja ullakkoristikoita ei ole kirjastossa, koska niille ei tarkistettu julkista lähdettä.
