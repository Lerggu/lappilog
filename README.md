# AI Log Designer (Lappilog)

Selainpohjainen, tekoälyavusteinen suunnitteluohjelmisto hirsirakennuksille. Ensimmäinen versio käyttää vain
Vaaran Palkki Oy:n VAARA Stabil -hirsiä. Päämäärittely: [CLAUDE.md](CLAUDE.md). Tila: [PROGRESS.md](PROGRESS.md).

> **Luonnostila.** Hirsien teholliset nousukorkeudet ja liitossäännöt ovat simulaatioarvoja ja hinnat esimerkkejä,
> kunnes Vaara vahvistaa ne ([OPEN_QUESTIONS.md](OPEN_QUESTIONS.md)). Sovellus estää tuotantoon vapauttamisen.

## Rakenne

| Hakemisto | Sisältö |
|---|---|
| `engine/` | Python-laskentamoottori `logengine`: tietomalli, geometria, hirret, katkaisuoptimointi, kustannukset, validoidut työkalut |
| `services/api/` | FastAPI + PostgreSQL: projektit, versiot, undo/redo, työkalut, AI-chat, PDF/CSV-viennit, käyttöoikeudet |
| `apps/web/` | Next.js + React Three Fiber: 3D, 2D-pohja, julkisivut, hirsikaaviot, räjäytyskuva, chat, materiaalit |
| `manufacturers/vaara/` | Versioitu VAARA-materiaalikirjasto lähteineen |
| `infra/`, `.github/workflows/` | Azure (Bicep, Container Apps) ja GitHub Actions |
| `.claude/agents/` | 14 kehitysagenttia (Claude Code) |
| `project-memory/` | Pysyvä projektimuisti (tila, päätökset, tehtävät, bugit, testitulokset) |
| `docs/` | Arkkitehtuuri ja tekniset dokumentit |

## Käynnistys paikallisesti

Vaatimukset: Python 3.13, Node 22, PostgreSQL 16, [uv](https://docs.astral.sh/uv/).

```bash
# 1. Tietokanta (esimerkki: paikallinen klusteri portissa 55432)
initdb -D /tmp/pgdata -U postgres --auth=trust -E UTF8
pg_ctl -D /tmp/pgdata -o '-p 55432 -k /tmp' -l /tmp/pgdata.log start
psql -h localhost -p 55432 -U postgres -c "create database lappilog"

# 2. API
cd services/api
uv venv -p 3.13 .venv && uv pip install -p .venv/bin/python -e ../../engine -e ".[dev]"
export APP_ENV=dev DATABASE_URL=postgresql+psycopg://postgres@localhost:55432/lappilog
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed            # demo@lappilog.local / demo + testirakennus
.venv/bin/uvicorn app.main:app --port 8000

# 3. Web (toisessa ikkunassa)
cd apps/web && npm ci && npm run dev    # http://localhost:3000 (esittelysivu), sovellus /app
```

Ilman `ANTHROPIC_API_KEY`-muuttujaa chat toimii sääntöpohjaisella simulaattorilla. Avaimen kanssa käytetään Claude API:a
(`ANTHROPIC_MODEL`, oletus `claude-sonnet-5-5`). Ilman API:a käyttöliittymä toimii esittelytilassa (`NEXT_PUBLIC_MOCK=1`).

Vaihtoehto: `docker compose up --build` (postgres, api, web). Kuvien rakennus on testattu CI:ssä, compose-tiedostoa ei ole
ajettu paikallisesti.

## Testit

```bash
cd engine && .venv/bin/pytest -q              # moottori
cd services/api && .venv/bin/pytest -q        # API (vaatii PostgreSQL:n, ks. docs/TESTING.md)
cd apps/web && npm run lint && npm run typecheck && npm test && npm run build
cd apps/web && npm run e2e                    # Playwright, vaatii käynnissä olevan API:n ja webin
```

CI (`.github/workflows/ci.yml`) ajaa kaikki edellä paitsi e2e:n, kääntää Bicepin ja rakentaa sekä savutestaa konttikuvat.

## Julkaisu

Azure Container Apps, Alyon mallilla mutta erillään: ks. [docs/DEPLOY_AZURE.md](docs/DEPLOY_AZURE.md).
Staging julkaistaan automaattisesti `main`-haarasta, tuotanto käsin ajettavalla työnkululla.

## Dokumentit

[ARCHITECTURE](docs/ARCHITECTURE.md) · [API](docs/API.md) · [DATABASE](docs/DATABASE.md) · [GEOMETRY_ENGINE](docs/GEOMETRY_ENGINE.md) ·
[LOG_RULES](docs/LOG_RULES.md) · [VAARA_MATERIALS](docs/VAARA_MATERIALS.md) · [MATERIAL_OPTIMIZATION](docs/MATERIAL_OPTIMIZATION.md) ·
[PRODUCTION](docs/PRODUCTION.md) · [AI_AGENTS](docs/AI_AGENTS.md) · [TESTING](docs/TESTING.md) · [SECURITY](docs/SECURITY.md) ·
[SECURITY_REVIEW](docs/SECURITY_REVIEW.md) · [DEPLOY_AZURE](docs/DEPLOY_AZURE.md) · [ROADMAP](docs/ROADMAP.md) · [DOCUMENTS](docs/DOCUMENTS.md)
