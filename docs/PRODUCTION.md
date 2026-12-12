# Tuotanto ja CNC

**Tila: ei käytössä MVP:ssä.** Valmistustiedostojen vapautus on estetty (CLAUDE.md §9, §14).

## Nykyinen toteutus
- Jokaisella hirrellä on numero, asennusjärjestys, työstöluettelo (nurkkasalvos, T-salvos, aukkokatkaisu, päätykatkaisu,
  päätykolmion viisto) ja QR-sisältö `LL1|<spec_id>|<log_id>|<pituus>|<profiili>` (docs/GEOMETRY_ENGINE.md).
- Katkaisusuunnitelma (`cutting.csv`) ja hirsilista (`logs.csv`) ovat saatavilla luonnoksina.
- Työkalut `generate_production_plan` ja `export_manufacturing_data` palauttavat 409 `PRODUCTION_BLOCKED`, kun mallissa on
  `blocks_production`-ongelmia, ja muuten 501 `NOT_IN_MVP`. Kutsut kirjataan audit-lokiin.

## Mikä estää tuotannon nyt
- Teholliset nousukorkeudet ja kaikki hirsisäännöt R-01…R-13 ovat simuloituja (docs/LOG_RULES.md).
- Todelliset profiilit (DXF/STEP), toleranssit ja työstösäännöt puuttuvat (OQ-V-003, OQ-V-006, OQ-V-007).
- Rakennesuunnittelijan ja valmistusteknisen hyväksynnän työnkulku puuttuu (statukset ovat mallissa).

## Suunniteltu (vaihe 4)
Hyväksytyt tilaukset → työmääräimet → konejonot → katkaisu, höyläys, työstö → laadunvalvonta → QR-merkintä → pakkaus →
toimitus → reklamaatiot. Konekohtaiset adapterit (BTL/BTLx, DXF, STEP, IFC) vasta, kun koneen rajapinta on vahvistettu.
Ennen vapautusta tarkistetaan mitat, toleranssit, työstöt, törmäykset ja koneen rajoitukset; vapautus vaatii hyväksytyn validoinnin.
