"""HTTP error contract: {"detail": {"code": "<snake_case>", "message": "<texte français>"}}."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

_DEFAULT_CODES = {
    404: ("not_found", "Ressource introuvable."),
    405: ("method_not_allowed", "Méthode non autorisée."),
}


def error_detail(
    code: str,
    message: str,
    errors: Sequence[str] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    detail: dict[str, Any] = {"code": code, "message": message}
    if errors is not None:
        detail["errors"] = list(errors)
    if extra is not None:
        detail.update(extra)
    return detail


class ApiError(Exception):
    """An error answered as `{"detail": {"code", "message"[, "errors"]}}` (SPEC section 4).

    `extra` adds fields of its own to the detail, such as `missing` for `missing_input`.
    """

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        errors: Sequence[str] | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(f"{code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.errors = list(errors) if errors is not None else None
        self.extra = dict(extra) if extra is not None else None


async def _api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
    detail = error_detail(exc.code, exc.message, exc.errors, exc.extra)
    return JSONResponse({"detail": detail}, status_code=exc.status)


def _unknown_event_type(errors: Sequence[Mapping[str, Any]]) -> str | None:
    """The tag of a body whose `type` names no known event, else None.

    The event body of `POST .../plans/{plan_id}/events` is the only request body that is a union
    told apart by its `type` (E11): an unknown type there, such as `resources_corrected` removed by
    T07, is an `invalid_event` rather than a malformed request.
    """
    for entry in errors:
        if entry.get("type") == "union_tag_invalid" and tuple(entry.get("loc", ())) == ("body",):
            return str((entry.get("ctx") or {}).get("tag", ""))
    return None


async def _request_validation_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    problems = [
        f"{'.'.join(str(part) for part in entry['loc'])}: {entry['msg']}" for entry in exc.errors()
    ]
    tag = _unknown_event_type(exc.errors())
    if tag is not None:
        message = f"Type d'événement inconnu : {tag}."
        detail = error_detail("invalid_event", message, problems)
    else:
        detail = error_detail("invalid_request", "Requête invalide.", problems)
    return JSONResponse({"detail": detail}, status_code=422)


async def _http_exception_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail: Any = exc.detail
    if not isinstance(detail, dict):
        code, message = _DEFAULT_CODES.get(exc.status_code, ("http_error", "Erreur."))
        detail = error_detail(code, message)
    return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=exc.headers)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(ApiError, _api_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _request_validation_handler)  # type: ignore[arg-type]
