# Materiaalioptimointi ja kustannuslaskenta (T-003)

Moduulit: `logengine.optimize` ja `logengine.costs`. Kaikki mitat mm, tilavuudet m³. Deterministinen.

## Katkaisuoptimointi

- Ryhmittely: hirret ryhmitellään profiilin mukaan; profiili -> `raw_material_id`. Aihion pituus =
  `params.stock_length_mm` tai aihion suurin vakiopituus (alustava 12 200 mm).
- Käytettävä pituus `usable = stock − 2 × end_allowance_mm`. Kappale kuluttaa `length + kerf_mm`
  (myös aihion viimeinen kappale, konservatiivinen). Ehto: `Σ (length_i + kerf) ≤ usable`.
  Kappaleen `offset_mm` = `end_allowance + Σ edeltävien (length + kerf)`.
- `StockBar.waste_mm = 2·end_allowance + n·kerf`; `offcut_mm = stock − waste_mm − Σ length`;
  `offcut_reusable = offcut_mm ≥ min_reusable_offcut_mm`.
- Liian pitkä kappale (`length + kerf > usable`): `Issue PIECE_TOO_LONG` (error), kappale jätetään pois
  (jatkos kuuluu tehdä ylävirrassa). Tuntematon profiili: `UNKNOWN_PROFILE`.
- **Yksi totuuden lähde (BUG-002):** `optimize/capacity.py` (`piece_units`, `bar_capacity_units`,
  `stock_length_mm`, `max_piece_length_mm`, `piece_fits`) on yhteinen optimoinnille ja hirsien jatkoslogiikalle
  (LOG_RULES R-09). Suurin kappale = `stock − 2 × end_allowance − kerf` (oletus 12 155 mm). Kun malli generoidaan
  samoilla `CuttingParams`-arvoilla kuin optimointi (`generate_model(spec, lib, cutting=params)`), jokainen hirsi on
  suunnitelmassa tasan kerran. Jos parametrit eroavat (esim. malli oletuksilla, optimointi `end_allowance_mm=500`),
  `PIECE_TOO_LONG` voi edelleen syntyä → kutsujan (API) on generoitava malli samoilla parametreilla tai estettävä
  tilaus/tarjous, kun `plan.issues` sisältää errorin.
- Algoritmi: First-Fit-Decreasing (alkuratkaisu ja varaus) + OR-Tools CP-SAT -optimointi
  pituusluokittain aggregoituna (kokonaisluvut 0,01 mm:n yksikössä; ylöspäin pyöristys kappaleille).
  CP-SAT ajetaan vain jos FFD > alaraja `ceil(Σ/usable)`; hyväksytään vain jos aihioita on vähemmän kuin FFD:llä.
- Determinismi: `num_workers=1`, `random_seed=1`, aikaraja `max_deterministic_time` (ei seinäkelloa),
  syöte järjestetään (number, id), tasatilanteet id:llä, aihiot järjestetään täyttöasteen ja ensimmäisen id:n mukaan.
  Testattu: sama syöte ja käänteinen syöttöjärjestys antavat identtisen JSONin.
- Baseline: naiivi next-fit hirsinumeroiden (`number`, `id`) järjestyksessä per profiili (uusi aihio kun
  seuraava ei mahdu; ei palata aiempiin aihioihin).
- Säästö: `bar_price_eur[raw_material_id]` = € / aihio (apufunktio `costs.bar_prices` = €/m³ × aihion tilavuus).
  `savings_eur = Σ (baseline_r − bars_r) × hinta_r`, `savings_pct = savings / baseline-kustannus`. `None` jos jonkin
  käytetyn aihion hinta puuttuu.

## Tilavuudet ja materiaalitase

| Kenttä | Määritelmä |
|---|---|
| `purchased_volume_m3` | Σ aihiot × raw-leveys × raw-korkeus × aihion pituus |
| `nominal_volume_m3` | Σ `log.volume_m3` (sijoitetut hirret; käyttää hirren omaa tilavuutta, esim. päätyhirret) |
| `actual_volume_m3` | = nominal toistaiseksi; työstövähennykset lisätään kun geometria laskee ne |
| `waste_volume_m3` | kerf + päätyvarat + ei-hyödynnettävät jäännöspalat |
| `reusable_offcut_volume_m3` | jäännöspalat ≥ `min_reusable_offcut_mm` |

Tase (`material_balance(plan, logs, library)`, testattu residuaali < 1e-9 m³):

```
purchased = pieces_raw + kerf_and_allowances + reusable_offcuts + non_reusable_offcuts
```
- `pieces_raw` = Σ kappaleet × aihion poikkileikkaus × kappaleen pituus.
- `waste_volume_m3 = kerf_and_allowances + non_reusable_offcuts`.
- Höyläyshukka raportoidaan erikseen: `planing_loss = pieces_raw − nominal` (aihion ja valmiin profiilin
  ero; sisältää myös mahdollisen päätyviistoleikkauksen, jos `log.volume_m3` on pienempi kuin suorakulmio).
  Se on osa `pieces_raw`-termiä, ei tasevastaavuuden lisäerä. Tieto tulee myös `Issue PLANING_LOSS` (info).
- **Kokonaishukka** (QA OBS-1): `waste_volume_m3` EI sisällä höyläyshukkaa. `material_balance` palauttaa
  `total_loss_m3 = kerf_and_allowances + non_reusable_offcuts + planing_loss = purchased − nominal − reusable_offcuts`.
  `PLANING_LOSS`-issuen teksti kertoo höyläyshukan, `waste_volume_m3`:n ja kokonaishukan luvut. Käyttöliittymän
  tulee näyttää kokonaishukka (tai molemmat). Ehdotettu mallikenttä: `CuttingPlan.planing_loss_volume_m3` ja
  `total_loss_volume_m3` (model.py-muutos odottaa hyväksyntää).

## Yhteisoptimointi ja ehdotukset

- `optimize_multi(projects, library, params)`: hirsien id muutetaan `"<project_id>/<log_id>"`
  (`CutPiece.log_id`). Palauttaa `(plan, allocation[project_id])`; allokaatio: `pieces`, `bars_touched`,
  `pieces_raw_m3`, `purchased_share_m3` (aihion tilavuus jaetaan projekteille kulutetun pituuden suhteessa;
  summa = ostettu tilavuus), `standalone_bars` (vertailu erillisoptimointiin).
- `suggest_adjustments(plan, logs, library, params)`: kokeilee lyhentää yksittäistä hirttä 10 mm askelin
  (max 100 mm) ja ehdottaa jos FFD tarvitsee tällöin vähemmän aihioita. Palauttaa vain ehdotuksia
  (`requires_approval: True`); mitään ei toteuteta.

## Kustannuslaskenta (`costs`)

`calculate_costs(logs, plan, pricing, openings_count=None, extras=None, library=None, spec=None)`.

Aukot (BUG-009): anna `spec=` (suositus), jolloin ikkunat/ovet lasketaan `model_openings_count(spec, library)`:lla
vain mallissa olevista kelvollisista aukoista (sama `validate.prepare` kuin generoinnissa; error-issuen saaneet
aukot jäävät pois). `openings_count=` toimii taaksepäin yhteensopivasti; molempien antaminen → `ValueError`.

Rivit: raaka-aine (ostettu m³ aihioittain × €/m³), höyläys (€/jm tai €/m³, profiilikohtainen tai `default`),
katkaisu (€/katkaisu, 1 per kappale), CNC (€/työstö lajeittain `log.machining`), ikkunat/ovet (`openings_count`,
€/kpl). Katto, lattia, perustus, eriste, tarvikkeet, LVI/sähkö, työ, pakkaus, kuljetus otetaan `extras`-
parametrista (määrä tai `{quantity, unit_price_eur, is_example_price}`); ilman määrää rivi ohitetaan.
Puuttuva hinta käytetylle aihiolle/työstölle -> `MissingPriceError`.

Laskentajärjestys: suorat sisäiset rivit -> `overhead`-rivi (`overhead_pct` suorista) -> `internal_total_eur`
-> kate (`margin_pct`, lisäys sisäiseen kustannukseen) -> `customer_total_excl_vat_eur` -> ALV
(`vat_pct`, oletus 25,5 %) -> `customer_total_incl_vat_eur`.

`manufacturers/vaara/pricing.json`: kaikki hinnat ovat ESIMERKKIHINTOJA (`"_warning"`, `"is_example": true`).
`CostLine.is_example_price` perii rivin `is_example`-arvon; `contains_example_prices` = jokin rivi on esimerkki.

## Varastopätkät (`optimize/stock.py`, vaihe 4)
`optimize_with_inventory(logs, library, params, inventory: list[InventoryPiece], bar_price_eur, time_limit_s) -> StockAwarePlan`.
Varastoerä `InventoryPiece(id, raw_material_id, length_mm, quantity, profile_id?)`; `profile_id` rajaa käytön yhteen profiiliin. Algoritmi:
profiileittain (järjestyksessä) varastopätkät lyhimmästä pisimpään (tasatilanne id, järjestysnumero); kuhunkin pätkään sijoitetaan
jäljellä olevista hirsistä pisimmästä lyhimpään kaikki, jotka mahtuvat (sama kapasiteettisääntö `capacity.py`: päätyvarat, terä);
jäljelle jäävät hirret optimoidaan normaalisti uusille aihioille (`optimize_cutting`, muuttumaton). Tyhjä varasto → täsmälleen sama
suunnitelma kuin `optimize_cutting`. Tulos: `plan` (vain uudet aihiot), `inventory_bars[]`, `new_bars`, `inventory_used{item_id: kpl}`,
`pieces_from_inventory`, `reusable_offcuts[]` (palautettavissa varastoon; `offcut_reusable` ≥ `min_reusable_offcut_mm`).
Deterministinen: syötteen järjestys ei vaikuta tulokseen. Varastoerillä ei ole hintaa, joten säästöä euroina ei lasketa.

## Rajaukset / avoimet

- Höyläyshukka ja työstöhukka (`actual_volume_m3`), laatu, konekohtaiset rajat: ei vielä mallinnettu (varasto ja kuormarajat: vaihe 4, docs/PRODUCTION.md).
- Kappaleiden jatkaminen (splice) ei kuulu optimointiin; ylävirta tuottaa jatkokset.
- Hinnat ovat esimerkkejä; oikea hinnasto OPEN_QUESTIONS.
