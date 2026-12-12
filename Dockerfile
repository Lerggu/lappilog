# syntax=docker/dockerfile:1
# Konttikuvat AI Log Designerille (infra/main.bicep, infra/apps.bicep, .github/workflows/deploy-staging.yml).
#   docker build --target api .                                  → FastAPI (services/api), portti 8000
#   docker build --target web --build-arg NEXT_PUBLIC_API_URL=https://… .   → Next.js (apps/web), portti 3000
# Kuviin ei tule salaisuuksia: tietokantayhteys, JWT_SECRET ja ANTHROPIC_API_KEY tulevat ajossa Key Vaultista
# ympäristömuuttujina. NEXT_PUBLIC_API_URL ei ole salaisuus, mutta se paistetaan selainkoodiin rakennusvaiheessa.

# ---------------------------------------------------------------- API
FROM public.ecr.aws/docker/library/python:3.13-slim AS api
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /repo
# Hakemistorakenne säilytetään: engine/logengine/library.py löytää manufacturers/-kirjaston
# polusta parents[2] (= /repo), joten moottori asennetaan editable-tilassa eikä kopioina site-packagesiin.
COPY engine ./engine
COPY manufacturers ./manufacturers
COPY services/api ./services/api
RUN pip install -e /repo/engine && pip install -e /repo/services/api
RUN useradd --system --uid 10001 --no-create-home app && chown -R app /repo
USER app
WORKDIR /repo/services/api
ENV APP_ENV=production PORT=8000
EXPOSE 8000
# Migraatiot ajetaan käynnistyksessä (idempotentti). Yksi kopio kerrallaan tuotannossa, ks. infra/apps.bicep.
CMD ["sh", "-c", "alembic upgrade head && python -m app.bootstrap && exec env -u BOOTSTRAP_OWNER_PASSWORD -u BOOTSTRAP_ROTATE uvicorn app.main:app --host 0.0.0.0 --port 8000"]

# ---------------------------------------------------------------- Web: rakennus
FROM public.ecr.aws/docker/library/node:22-bookworm-slim AS web-build
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /app
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web ./
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
RUN npm run build

# ---------------------------------------------------------------- Web: ajo (next.config.ts: output "standalone")
FROM public.ecr.aws/docker/library/node:22-bookworm-slim AS web
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
WORKDIR /app
COPY --from=web-build --chown=node:node /app/.next/standalone ./
COPY --from=web-build --chown=node:node /app/.next/static ./.next/static
COPY --from=web-build --chown=node:node /app/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
