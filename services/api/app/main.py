"""FastAPI-sovellus. Käynnistys: `uvicorn app.main:app` (hakemistossa services/api)."""
from __future__ import annotations

import logging

import json

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import API_VERSION, errors
from .config import get_settings
from .routers import (auth, claims, components, exports, meta, portal, production, production_ops, projects, quotations,
                      sales)


class BodySizeLimit:
    """Pure ASGI -väliohjelmisto: pyynnön runko enintään `max_bytes` (SEC-006). Content-Length tarkistetaan heti,
    chunked-runko laskettaessa. Ylitys → 413 PAYLOAD_TOO_LARGE."""

    def __init__(self, app, max_bytes: int):
        self.app, self.max_bytes = app, max_bytes

    async def _reject(self, send) -> None:
        body = json.dumps({"detail": {"code": "PAYLOAD_TOO_LARGE",
                                      "message": f"Pyyntö on liian suuri (enintään {self.max_bytes} tavua)."}}).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        for k, v in scope.get("headers", []):
            if k == b"content-length":
                try:
                    if int(v) > self.max_bytes:
                        return await self._reject(send)
                except ValueError:
                    return await self._reject(send)
        if any(k == b"content-length" for k, _ in scope.get("headers", [])):
            return await self.app(scope, receive, send)
        # Ei Content-Lengthiä (chunked): luetaan runko rajaan asti ja syötetään se sovellukselle uudelleen.
        chunks: list[bytes] = []
        seen = 0
        while True:
            msg = await receive()
            if msg["type"] != "http.request":
                return
            chunks.append(msg.get("body", b""))
            seen += len(chunks[-1])
            if seen > self.max_bytes:
                return await self._reject(send)
            if not msg.get("more_body", False):
                break
        body, sent = b"".join(chunks), False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        return await self.app(scope, replay, send)


def create_app() -> FastAPI:
    s = get_settings()
    docs = s.docs_enabled
    app = FastAPI(title="AI Log Designer API", version=API_VERSION,
                  description="Hirsirakennusten suunnittelu (VAARA Stabil). Kaikki mitat mm. Ks. docs/API.md.",
                  docs_url="/api/docs" if docs else None, openapi_url="/api/openapi.json" if docs else None,
                  redoc_url=None)
    errors.install(app)
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=False,
                           allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
                           allow_headers=["Authorization", "Content-Type"],
                           expose_headers=["Content-Disposition", "X-Project-Version", "X-Total-Count"])
    for r in (meta.router, auth.router, components.router, projects.router, quotations.router, exports.router,
              portal.router, sales.router, production.router, production_ops.router, claims.router):
        app.include_router(r)
    app.add_middleware(BodySizeLimit, max_bytes=s.MAX_BODY_BYTES)   # uloimmaksi: ennen CORSia ja reitityksiä
    logging.getLogger("app").info("AI Log Designer API %s (%s)", API_VERSION, s.APP_ENV)
    return app


app = create_app()
