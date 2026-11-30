"""Erros de negócio convertidos em respostas HTTP padronizadas (RFC 9457 problem+json)."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from hospaudit.domain.state import InvalidTransition

logger = logging.getLogger(__name__)


class DomainError(Exception):
    status_code = 422
    title = "Regra de negócio violada"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFound(DomainError):
    status_code = 404
    title = "Recurso não encontrado"


class Conflict(DomainError):
    status_code = 409
    title = "Conflito de estado"


class Forbidden(DomainError):
    status_code = 403
    title = "Acesso negado"


def _problem(
    request: Request, status: int, title: str, detail: str | None = None, **extra: object
) -> JSONResponse:
    body: dict[str, object] = {"type": "about:blank", "title": title, "status": status}
    if detail:
        body["detail"] = detail
    body["request_id"] = getattr(request.state, "request_id", None)
    body.update(extra)
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(request: Request, exc: DomainError) -> JSONResponse:
        return _problem(request, exc.status_code, exc.title, exc.detail)

    @app.exception_handler(InvalidTransition)
    async def _transition(request: Request, exc: InvalidTransition) -> JSONResponse:
        return _problem(request, 409, "Conflito de estado", str(exc))

    @app.exception_handler(StaleDataError)
    async def _stale(request: Request, exc: StaleDataError) -> JSONResponse:
        return _problem(request, 409, "Conflito de concorrência", "o recurso foi alterado; tente novamente")

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc: IntegrityError) -> JSONResponse:
        logger.info("violação de integridade: %s", type(exc.orig).__name__)
        return _problem(request, 409, "Conflito de integridade", "o recurso já existe ou viola uma restrição")

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Não ecoa o valor enviado (pode conter dado pessoal); só local e motivo.
        errors = [
            {"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()
        ]
        return _problem(request, 422, "Requisição inválida", errors=errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        response = _problem(request, exc.status_code, str(exc.detail), None)
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("erro não tratado (request_id=%s)", getattr(request.state, "request_id", None))
        return _problem(request, 500, "Erro interno")
