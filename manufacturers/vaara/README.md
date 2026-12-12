# manufacturers/vaara – VAARA Stabil -materiaalikirjasto

Versio 0.2 (2026-12-12). Ylläpitäjä: vaara-material-specialist. Valmistaja: Vaaran Palkki Oy.

## Rakenne
| Tiedosto | Sisältö |
|---|---|
| catalog.json | Tuotetason tiedot, tekniset arvot muodossa {value, unit, status, source, note} |
| profiles.json | Valmiit profiilit (`LogProfile`, ladataan `engine/logengine/library.py`) |
| raw_materials.json | RAW-aihiot (`RawMaterialProfile`) |
| technical_rules.json, joints.json, machining_rules.json | Säännöt; toistaiseksi tyhjiä, koska mitään ei ole vahvistettu |
| pricing.json | Omistaja: optimization-engineer (ei tässä agentissa) |
| certificates.json, suppliers.json | Sertifikaatit ja yhteystiedot (vain julkiset) |
| documents/, geometry/dxf/, geometry/step/ | Lähdedokumenttien luettelo; oikea geometria puuttuu |

Moottori lukee vain mallin kentät. Lisätiedot ovat avaimissa, jotka alkavat `_` (`_meta`, `_sources`, `_note`); ne ohitetaan latauksessa. `_meta` = {source, version, reviewer, date, status}.

## Statukset
- verified: valmistajan viralliselta sivulta/dokumentista luettu.
- preliminary: julkinen ei-valmistajalähde tai valmistajan katalogi, jonka ajantasaisuutta ei ole vahvistettu.
- simulated: simulaatioarvo; ei saa käyttää tuotannossa.
- missing: arvo null.

## Päivitys ja versiointi
1. Lisää arvo lähteineen (URL/sivu, päiväys) ja status. Älä koskaan täytä arvoa muistista.
2. Nosta `library_version` (profiles.json ja raw_materials.json) ja `_meta.version`.
3. Aja: `cd engine && .venv/bin/python -c "from logengine.library import load_library; print(load_library().version)"` ja `python -m json.tool` jokaiselle tiedostolle.
4. Päivitä docs/VAARA_MATERIALS.md ja project-memory/VAARA_VERIFIED_DATA.md; kirjaa puutteet OPEN_QUESTIONS.md:hen.
