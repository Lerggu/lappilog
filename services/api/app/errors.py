"""Yhtenäinen virhemuoto: {"detail": {"code": "...", "message": "suomeksi"}}."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from logengine.ops import ToolError
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as StarletteHTTPException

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


def tool_error_response(e: ToolError) -> JSONResponse:
    detail: dict[str, Any] = {"code": e.code, "message": e.message}
    if e.details is not None:
        detail["errors" if e.code == "VALIDATION_ERROR" else "details"] = e.details
    return JSONResponse(status_code=TOOL_STATUS.get(e.code, 400), content={"detail": detail})


_HTTP_CODES = {400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED",
               409: "CONFLICT", 413: "PAYLOAD_TOO_LARGE", 422: "VALIDATION_ERROR", 429: "RATE_LIMITED",
               500: "INTERNAL_ERROR"}
_HTTP_FI = {401: "Kirjautuminen vaaditaan.", 403: "Ei käyttöoikeutta.", 404: "Ei löydy.",
            405: "Menetelmä ei ole sallittu."}


def install(app: FastAPI) -> None:
    @app.exception_handler(ToolError)
    async def _tool(_: Request, e: ToolError):
        return tool_error_response(e)

    @app.exception_handler(RequestValidationError)
    async def _val(_: Request, e: RequestValidationError):
        errs = [{"loc": list(x.get("loc", ())), "msg": x.get("msg"), "type": x.get("type")} for x in e.errors()]
        msg = "; ".join(f"{'.'.join(str(p) for p in x['loc'])}: {x['msg']}" for x in errs[:5])
        return JSONResponse(status_code=422, content={"detail": {"code": "VALIDATION_ERROR",
                                                                 "message": f"Virheellinen pyyntö – {msg}",
                                                                 "errors": errs}})

    @app.exception_handler(DataError)
    async def _data(_: Request, e: DataError):
        # Turvaverkko: tietokanta hylkäsi arvon (esim. NUL, liian suuri luku), jota validointi ei pysäyttänyt.
        log.warning("DataError: %s", type(getattr(e, "orig", e)).__name__)
        return JSONResponse(status_code=422, content={"detail": {"code": "VALIDATION_ERROR",
                                                                 "message": "Virheellinen arvo (tietokanta hylkäsi sen)."}})

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, e: StarletteHTTPException):
        if isinstance(e.detail, dict) and "code" in e.detail:
            detail = e.detail
        else:
            detail = {"code": _HTTP_CODES.get(e.status_code, f"HTTP_{e.status_code}"),
                      "message": _HTTP_FI.get(e.status_code, str(e.detail))}
        return JSONResponse(status_code=e.status_code, content={"detail": detail}, headers=getattr(e, "headers", None))
