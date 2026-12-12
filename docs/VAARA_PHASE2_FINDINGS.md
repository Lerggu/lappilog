# VAARA - vaihe 2 loydokset (profiilit ja liitokset)

Tarkistuspaiva 2026-12-12. Tekija vaara-material-specialist. Tulos: julkisista lahteista **ei loytynyt yhtaan poikkileikkaus- tai liitosarvoa**; kaikki uudet kentat ovat null/missing.

## Luetut lahteet ja loydokset
| Aihe | Lahde | Loydos | Status |
|---|---|---|---|
| Lamellirakenne | https://vaaranpalkki.fi/ | Valikoiduista lamelleista; painumattomat lamellit kaannetty pystyyn ("selkaranka"), vaakalamellit antavat hirsiilmeen. Lamellimaaraa/-mittoja ei. | verified_from_source (laadullinen) |
| Pontti / ura / tiivisteurat / viisteet | vaaranpalkki.fi, katalogi 2023 s.5-6, Puuinfo | Ei mainintaa. Katalogin ainoa "pontattu" (s.14) on raakaponttilauta, ei hirsi. | missing |
| Tehollinen nousukorkeus | sama + eota.eu ETA-sivu | Ei mainintaa. | missing (simulated 0.2:ssa) |
| Nurkkatyypit (risti/lyhyt/city/lohenpyrsto/jiiri) | sama | Ei nimettyja. vaaranpalkki.fi: nurkat salvotaan ja CNC-tyostot (aukot, sahkoreiat, "tarvittavat liitokset") tekee jatkojalostaja; Vaara toimittaa aihiot. | missing; vaara_supported = null |
| DXF/STEP | vaaranpalkki.fi | Vain yhteydenottolomake "tekninen dokumentaatio" (ei luettu). Ks. manufacturers/vaara/geometry/README.md | missing |
| Asennusohjeet | haut (fi/en) | Ei Vaara Stabil -kohtaisia ohjeita. Haku tuotti vain muiden valmistajien/yleisia ohjeita. | missing |
| ETA 22/0397 | https://www.eota.eu/etassessments/15978 | Metatiedot (v2, 27.11.2022, Eurofins, EAD 130022-00-0304, AVCP 1; kauppanimet Vaara Classic ja Stabil). Ei PDF-linkkia. | verified (vain metatiedot) |
| Mitat | Puuinfo | Lisahuomio: Puuinfon kuva-URL aihio_manty1.png on tuotekuva, ei piirros. 141x238 -ristiriita ennallaan (OQ-V-001). | preliminary |

## Mita tiedostoihin lisattiin
- profiles.json 0.3: jokaiselle profiilille `cross_section` (tongue_count, tongue_height_mm, tongue_width_mm, groove_depth_mm, groove_width_mm, seal_grooves, chamfer_mm, lamella_count = null; lamella_layout = kuvaus verified) ja `cross_section_status: "missing"`.
- profile_sketch_defaults.json 0.1: SIMULATED pontin oletusmuodot (yksi pontti 12 mm / ura 14 mm; kaksi pontti-ura-paria kun leveys >= 202 mm). Vain luonnosvisualisointiin; `_warning` ja `is_simulated: true`. Arvot ovat yleisia suunnitteluoletuksia, eivat Vaaran tietoa.
- joints.json 0.4: `phase2_check`-huomautus; kaikki vaara_supported pysyvat null.
- pricing.json: ESIMERKKI-hinnat (is_example) items-osioon: `roof_truss_example` 38 EUR/m2, `roof_cladding_example` 42 EUR/m2, `roof_insulation_example` 28 EUR/m2, `terrace_deck_example` 85 EUR/m2, `terrace_foundation_example` 30 EUR/m2. Olemassa olevat `roof` (95), `floor`, `foundation` ennallaan.
- geometry/README.md: lahteet ja lisenssiharkinta.

## Uudet avoimet kysymykset (ehdotus; pääagentti kirjaa OPEN_QUESTIONS.md:hen)
- **OQ-V-012** Pontin/uran poikkileikkaus (mitat, lukumaara, tiivisteurat, viisteet, lamellijako) kaikille 7 profiilille; DXF/STEP + kayttolupa. Taytyy tehda lomakkeen tai sahkopostin kautta (omistajan paatos yhteydenotosta).
- **OQ-V-013** Kuka tekee nurkkasalvokset: Vaara vai jatkojalostaja? Mitka nurkkatyypit tuetaan Stabil-aihioille ja onko jokin kielletty (pystylamellien takia)?
- **OQ-V-014** Onko lomakkeen takana oleva "tekninen dokumentaatio" saatavilla ja sisaltaako se poikkileikkaukset, nousukorkeudet ja asennusohjeet?
- **OQ-V-015** ETA 22/0397 -asiakirjan koko teksti (liitepiirrokset, ominaisarvot).

## Rajoitus
Taman ajon ymparistossa ei ollut Bash-tyokalua: JSON-tiedostoja ei voitu validoida `python -m json.tool`:lla eika moottorin latauskoetta ajaa. Muutokset tehtiin kasin (Edit); validointi jaa paaagentin tehtavaksi.
