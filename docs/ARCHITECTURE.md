# Arkkitehtuuri (MVP)

```
apps/web (Next.js, React, Tailwind, React Three Fiber)
   │  REST/JSON (docs/API.md)
services/api (FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL)
   ├─ app/tools      validoidut työkalut: spec → uusi spec, tapahtumaloki, undo/redo
   ├─ app/ai         Claude API tool calling (tai simulaattori), kutsuu vain työkaluja
   ├─ app/exports    CSV, PDF
   └─ app/db         mallit, migraatiot, organisaatioerottelu, audit
engine/logengine (puhdas Python, ei I/O:ta paitsi kirjaston luku)
   ├─ model.py       jaettu tietomalli (rajapintasopimus)
   ├─ library.py     manufacturers/<id>/ -kirjaston lataus
   ├─ geometry/, logs/   spec → GeneratedModel (deterministinen)
   ├─ ops.py         puhtaat spec-muunnokset, joita työkalut käyttävät
   ├─ optimize/      katkaisuoptimointi (OR-Tools / FFD)
   └─ costs/         kustannuslaskenta
manufacturers/vaara  versioitu materiaalikirjasto (JSON + lähdemeta)
infra/               Azure Bicep (Container Apps, PostgreSQL Flexible, Key Vault, ACR)
```

Periaatteet
- Yksi totuus: `BuildingSpec` tallennetaan versioina; `GeneratedModel`, materiaalit ja kustannukset johdetaan siitä aina.
- Determinismi: sama spec + kirjastoversio → sama malli ja sama `spec_hash`.
- AI ei tuota geometriaa: se kutsuu työkaluja, jotka validoidaan palvelimella.
- Puuttuva valmistajatieto ei estä luonnostelua, mutta asettaa `production_blocked = true`.
