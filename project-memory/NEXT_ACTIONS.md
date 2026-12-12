# Seuraavat toimet

1. Staging valmis (2026-12-12). Valinnainen siivous: epäonnistunut Postgres psql-lappilog-stg-pxiytlja (swedencentral) voidaan poistaa. Tuotantojulkaisu deploy-prod.yml:llä käsin.
2. Vaara: OQ-V-001…008 (nousukorkeudet, liitossäännöt, hinnasto, DXF/STEP).
3. Frontend: uudet virhekoodit (STALE, 413, 429, 503 BUSY), opening_policy-valinta mitanmuutoksessa, chat-historian palautus.
4. Mallikirjasto (parametriset pohjat), leikkausnäkymä.
5. Avoimet tietoturvariskit SEC-009/010/011 (kustannuspäätös omistajalle).

## Vaiheen 2 jälkeen (2026-12-12)
- Vaara: poikkileikkaukset/DXF (OQ-V-012…016) → oikeat profiilit 3D:hen ja leikkauksiin.
- Aumakatto, siivet usealle sivulle, L/T/U-mittamuutos skaalauksena.
- Huonejako L/T/U-muodoille simulaattorissa; savings_eur piilotus asiakkaalta (OQ-S-002).
- E2E: accept-kuittaus, ulkoseinän poisto, viewer-näkymä. Vaihe 3: asiakasportaali.
