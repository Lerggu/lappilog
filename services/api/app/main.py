"""FastAPI-sovellus. Käynnistys: `uvicorn app.main:app` (hakemistossa services/api)."""
from __future__ import annotations

import logging

import json

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders

from . import API_VERSION, errors
from .config import get_settings
from .i18n import localize_detail, resolve_language
from .routers import (auth, claims, components, configurator, exports, intl, meta, portal, production, production_ops,
                      projects, public, quotations, sales)


class BodySizeLimit:
    """Pure ASGI -väliohjelmisto: pyynnön runko enintään `max_bytes` (SEC-006). Content-Length tarkistetaan heti,
    chunked-runko laskettaessa. Ylitys → 413 PAYLOAD_TOO_LARGE."""

    def __init__(self, app, max_bytes: int):
        self.app, self.max_bytes = app, max_bytes

    async def _reject(self, send, scope=None) -> None:
        lang = "fi"
        if scope is not None:
            hdrs = {k: v for k, v in scope.get("headers", [])}
            lang = resolve_language(accept_language=hdrs.get(b"accept-language", b"").decode("latin-1"))
        detail = localize_detail({"code": "PAYLOAD_TOO_LARGE",
                                  "message": f"Pyyntö on liian suuri (enintään {self.max_bytes} tavua)."}, lang)
        body = json.dumps({"detail": detail}).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"content-language", lang.encode())]})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        for k, v in scope.get("headers", []):
            if k == b"content-length":
                try:
                    if int(v) > self.max_bytes:
                        return await self._reject(send, scope)
                except ValueError:
                    return await self._reject(send, scope)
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
                return await self._reject(send, scope)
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


OPEN_EXACT = ("/api/branding", "/api/i18n", "/api/countries")
EMBED_PREFIX = "/api/public/embed/"
CONFIGURATOR_PREFIX = "/api/public/configurator/"


def _lookup_origins(slug: str) -> list[str]:
    from .db import SessionLocal
    from .services.intl import embed_origins_for_slug
    db = SessionLocal()
    try:
        return embed_origins_for_slug(db, slug)
    finally:
        db.close()


def _lookup_configurator_origins(slug: str) -> list[str]:
    from .db import SessionLocal
    from .services.configurator import origins_for_slug
    db = SessionLocal()
    try:
        return origins_for_slug(db, slug)
    finally:
        db.close()


class PublicCORS:
    """CORS-käsittely vaiheen 5 julkisille reiteille, muille delegoidaan Starletten CORSMiddlewarelle (CORS_ORIGINS).

    - Avoimet julkiset GET-reitit (brändäys, kielet, maat, hakemisto): `Access-Control-Allow-Origin: *`, ei tunnuksia,
      vain GET/HEAD/OPTIONS.
    - Upotusreitit `/api/public/embed/{slug}/…`: vain organisaation `allowed_origins` (kantahaku slugilla); sallittu
      origin heijastetaan (`Vary: Origin`), muuten ei CORS-otsakkeita (preflight → 403). Tunnuksia (cookie) ei sallita;
      sessio-token kulkee `X-Embed-Session`-otsakkeessa.
    CORS ei ole pääsynhallinta: reitit tarkistavat Origin- ja token-säännöt itse (routers/public.py)."""

    def __init__(self, app, default_origins: list[str]):
        self.app = app
        self.default = (CORSMiddleware(app, allow_origins=default_origins, allow_credentials=False,
                                       allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
                                       allow_headers=["Authorization", "Content-Type"],
                                       expose_headers=["Content-Disposition", "X-Project-Version", "X-Total-Count"])
                        if default_origins else app)

    @staticmethod
    def _hdr(scope, name: bytes) -> str:
        for k, v in scope.get("headers", []):
            if k == name:
                return v.decode("latin-1")
        return ""

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.default(scope, receive, send)
        path = scope.get("path", "")
        if path.startswith(EMBED_PREFIX):
            return await self._embed(scope, receive, send, path)
        if path.startswith(CONFIGURATOR_PREFIX):
            return await self._embed(scope, receive, send, path, prefix=CONFIGURATOR_PREFIX)
        if path in OPEN_EXACT or path.startswith("/api/countries/") or path.startswith("/api/public/"):
            return await self._open(scope, receive, send)
        return await self.default(scope, receive, send)

    async def _preflight(self, send, headers: list[tuple[bytes, bytes]], status: int = 204) -> None:
        await send({"type": "http.response.start", "status": status,
                    "headers": headers + [(b"content-length", b"0")]})
        await send({"type": "http.response.body", "body": b""})

    @staticmethod
    def _wrap(send, extra: list[tuple[str, str]]):
        async def _send(msg):
            if msg["type"] == "http.response.start":
                h = MutableHeaders(scope=msg)
                for k, v in extra:
                    if k == "Vary":
                        h.append("Vary", v)
                    else:
                        h[k] = v
            await send(msg)
        return _send

    async def _open(self, scope, receive, send):
        origin = self._hdr(scope, b"origin")
        if not origin:
            return await self.app(scope, receive, send)
        if scope["method"] == "OPTIONS" and self._hdr(scope, b"access-control-request-method"):
            return await self._preflight(send, [
                (b"access-control-allow-origin", b"*"), (b"access-control-allow-methods", b"GET, HEAD, OPTIONS"),
                (b"access-control-allow-headers", b"Accept-Language, Content-Type"), (b"access-control-max-age", b"600")])
        return await self.app(scope, receive, self._wrap(send, [("Access-Control-Allow-Origin", "*"),
                                                                ("Access-Control-Expose-Headers", "X-Total-Count")]))

    async def _embed(self, scope, receive, send, path: str, prefix: str = EMBED_PREFIX):
        origin = self._hdr(scope, b"origin")
        if not origin:
            return await self.app(scope, receive, send)
        parts = path[len(prefix):].split("/")
        lookup = _lookup_origins if prefix == EMBED_PREFIX else _lookup_configurator_origins
        allowed = await run_in_threadpool(lookup, parts[0]) if parts and parts[0] else []
        ok = origin in allowed
        if scope["method"] == "OPTIONS" and self._hdr(scope, b"access-control-request-method"):
            if not ok:
                return await self._preflight(send, [(b"vary", b"Origin")], status=403)
            return await self._preflight(send, [
                (b"access-control-allow-origin", origin.encode()), (b"vary", b"Origin"),
                (b"access-control-allow-methods", b"GET, POST, PATCH, OPTIONS"),
                (b"access-control-allow-headers",
                 b"Accept-Language, Content-Type, X-Embed-Session, X-Configurator-Session"),
                (b"access-control-max-age", b"600")])
        if not ok:
            return await self.app(scope, receive, self._wrap(send, [("Vary", "Origin")]))
        return await self.app(scope, receive, self._wrap(send, [
            ("Access-Control-Allow-Origin", origin), ("Vary", "Origin"),
            ("Access-Control-Expose-Headers", "X-Total-Count, Retry-After")]))


def create_app() -> FastAPI:
    s = get_settings()
    docs = s.docs_enabled
    app = FastAPI(title="AI Log Designer API", version=API_VERSION,
                  description="Hirsirakennusten suunnittelu (VAARA Stabil). Kaikki mitat mm. Ks. docs/API.md.",
                  docs_url="/api/docs" if docs else None, openapi_url="/api/openapi.json" if docs else None,
                  redoc_url=None)
    errors.install(app)
    if s.CONFIGURATOR_PREWARM:
        import threading

        @app.on_event("startup")
        def _prewarm_configurator() -> None:          # taustasäie: ei viivästä käynnistystä eikä sivun latausta
            from .services.configurator import prewarm
            threading.Thread(target=prewarm, name="configurator-prewarm", daemon=True).start()
    app.add_middleware(PublicCORS, default_origins=s.cors_origins)    # vaihe 5: julkiset reitit + CORS_ORIGINS
    for r in (meta.router, auth.router, components.router, projects.router, quotations.router, exports.router,
              portal.router, sales.router, production.router, production_ops.router, claims.router, intl.router,
              public.router, configurator.router):
        app.include_router(r)
    app.add_middleware(BodySizeLimit, max_bytes=s.MAX_BODY_BYTES)   # uloimmaksi: ennen CORSia ja reitityksiä
    logging.getLogger("app").info("AI Log Designer API %s (%s)", API_VERSION, s.APP_ENV)
    return app


app = create_app()
