# AI Log Designer – API (services/api)

FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic + PostgreSQL (psycopg 3). Laskenta: `engine/` (logengine).
Rajapinta: [docs/API.md](../../docs/API.md), tietokanta: [docs/DATABASE.md](../../docs/DATABASE.md).
Asetukset vain ympäristömuuttujista (ks. `.env.example`; sovellus ei lue `.env`-tiedostoa itse).

## Asennus
```bash
cd services/api
uv venv -p 3.13 .venv
uv pip install -p .venv/bin/python -e ../../engine -e ".[dev]"
```

## Käynnistys paikallisesti
```bash
# 1) PostgreSQL (esim. väliaikainen klusteri, ei root-käyttäjänä):
export PATH=/usr/lib/postgresql/16/bin:$PATH
initdb -D /tmp/pgdata -U postgres --auth=trust -E UTF8
pg_ctl -D /tmp/pgdata -o "-p 55432 -k /tmp" -l /tmp/pgdata.log start
psql -h localhost -p 55432 -U postgres -c "create database lappilog"

# 2) ympäristö
export APP_ENV=dev DATABASE_URL=postgresql+psycopg://postgres@localhost:55432/lappilog

# 3) migraatiot ja kehityssiemen (demo@lappilog.local / demo; vain dev/test)
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed

# 4) palvelin
.venv/bin/uvicorn app.main:app --reload --port 8000
# http://localhost:8000/healthz, http://localhost:8000/api/docs
```
Tuotannossa: `APP_ENV=production`, `DATABASE_URL` ja `JWT_SECRET` (≥ 32 merkkiä) pakollisia; siementä ei ajeta.
Käynnistyskomento: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000`.

## Testit (oikea PostgreSQL)
```bash
psql -h localhost -p 55432 -U postgres -c "create database lappilog_test" -c "create database lappilog_mig"
.venv/bin/pytest -q          # TEST_DATABASE_URL / TEST_MIGRATION_DATABASE_URL ohittavat oletukset (portti 55432)
```
Testit tyhjentävät testikannat (DROP SCHEMA public). Älä osoita niitä oikeaan kantaan.

## Rakenne
```
app/main.py         sovellus, CORS, virhekäsittelijät
app/config.py       asetukset (env)
app/auth.py         argon2, JWT, roolit (owner/designer/viewer)
app/db/             SQLAlchemy-mallit, yhteys
app/routers/        auth, projects (+tools, undo/redo, chat), exports, meta (tools, schema, library, healthz, customers)
app/services/       projects (työkaluputki, versiot, undo/redo), engine (välimuistit), executor (AI), chat, purchasing
app/exports/        CSV ja PDF (reportlab)
app/ai/             AI-chat (ai-engineer)
app/seed.py         kehityssiemen
migrations/         Alembic
```
