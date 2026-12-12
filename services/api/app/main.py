"""FastAPI-sovellus. Käynnistys: `uvicorn app.main:app` (hakemistossa services/api)."""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import API_VERSION, errors
from .config import get_settings
from .routers import auth, exports, meta, projects


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="AI Log Designer API", version=API_VERSION,
                  description="Hirsirakennusten suunnittelu (VAARA Stabil). Kaikki mitat mm. Ks. docs/API.md.",
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    errors.install(app)
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=False,
                           allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
                           allow_headers=["Authorization", "Content-Type"],
                           expose_headers=["Content-Disposition", "X-Project-Version"])
    for r in (meta.router, auth.router, projects.router, exports.router):
        app.include_router(r)
    logging.getLogger("app").info("AI Log Designer API %s (%s)", API_VERSION, s.APP_ENV)
    return app


app = create_app()
