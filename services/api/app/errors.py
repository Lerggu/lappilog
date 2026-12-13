"""Yhtenäinen virhemuoto: {"detail": {"code": "...", "message": "suomeksi"}}."""
from __future__ import annotations

import logging
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from logengine.ops import ToolError
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .i18n import localize_detail, resolve_language

log = logging.getLogger("app.errors")

TOOL_STATUS = {
    "UNKNOWN_TOOL": 404,
    "NOT_FOUND": 404,
    "VALIDATION_ERROR": 422,
    "LOCKED_FIELD": 409,
    "CONFIRM_REQUIRED": 409,
    "PRODUCTION_BLOCKED": 409,
    "NOT_IN_MVP": 501,
}


class ApiError(HTTPException):
    def __init__(self, status: int, code: str, message: str, **extra: Any):
        super().__init__(status_code=status, detail={"code": code, "message": message, **extra})


def not_found(what: str = "Kohdetta") -> ApiError:
    return ApiError(404, "NOT_FOUND", f"{what} ei löydy.")


def forbidden(message: str = "Ei käyttöoikeutta tähän toimintoon.") -> ApiError:
    return ApiError(403, "FORBIDDEN", message)


def request_lang(request: Optional[Request]) -> str:
    """Virheviestin kieli (vaihe 5): get_ctx asettaa `request.state.lang` kirjautuneelle (käyttäjän asetus >
    Accept-Language > organisaatio); muuten ?lang= tai Accept-Language; oletus fi."""
    if request is None:
        return "fi"
    st = getattr(request.state, "lang", None)
    if st:
        return st
    return resolve_language(explicit=request.query_params.get("lang"),
                            accept_language=request.headers.get("accept-language"))


def _json(request: Optional[Request], status: int, detail: dict[str, Any], headers: Optional[dict] = None) -> JSONResponse:
    lang = request_lang(request)
    h = dict(headers or {})
    h["Content-Language"] = lang
    return JSONResponse(status_code=status, content={"detail": localize_detail(detail, lang)}, headers=h)


def tool_error_response(e: ToolError, request: Optional[Request] = None) -> JSONResponse:
    detail: dict[str, Any] = {"code": e.code, "message": e.message}
    if e.details is not None:
        detail["errors" if e.code == "VALIDATION_ERROR" else "details"] = e.details
    return _json(request, TOOL_STATUS.get(e.code, 400), detail)


_HTTP_CODES = {400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED",
               409: "CONFLICT", 413: "PAYLOAD_TOO_LARGE", 422: "VALIDATION_ERROR", 429: "RATE_LIMITED",
               500: "INTERNAL_ERROR"}
_HTTP_FI = {401: "Kirjautuminen vaaditaan.", 403: "Ei käyttöoikeutta.", 404: "Ei löydy.",
            405: "Menetelmä ei ole sallittu."}


def install(app: FastAPI) -> None:
    @app.exception_handler(ToolError)
    async def _tool(request: Request, e: ToolError):
        return tool_error_response(e, request)

    @app.exception_handler(RequestValidationError)
    async def _val(request: Request, e: RequestValidationError):
        errs = [{"loc": list(x.get("loc", ())), "msg": x.get("msg"), "type": x.get("type")} for x in e.errors()]
        msg = "; ".join(f"{'.'.join(str(p) for p in x['loc'])}: {x['msg']}" for x in errs[:5])
        return _json(request, 422, {"code": "VALIDATION_ERROR", "message": f"Virheellinen pyyntö – {msg}",
                                    "errors": errs})

    @app.exception_handler(DataError)
    async def _data(request: Request, e: DataError):
        # Turvaverkko: tietokanta hylkäsi arvon (esim. NUL, liian suuri luku), jota validointi ei pysäyttänyt.
        log.warning("DataError: %s", type(getattr(e, "orig", e)).__name__)
        return _json(request, 422, {"code": "VALIDATION_ERROR",
                                    "message": "Virheellinen arvo (tietokanta hylkäsi sen)."})

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, e: StarletteHTTPException):
        if isinstance(e.detail, dict) and "code" in e.detail:
            detail = e.detail
        else:
            detail = {"code": _HTTP_CODES.get(e.status_code, f"HTTP_{e.status_code}"),
                      "message": _HTTP_FI.get(e.status_code, str(e.detail))}
        return _json(request, e.status_code, detail, getattr(e, "headers", None))
