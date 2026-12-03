"""Aplicação FastAPI."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text

from hospaudit import __version__
from hospaudit.admin.api import router as admin_router
from hospaudit.analytics.api import router as analytics_router
from hospaudit.audit.api import router as audit_router
from hospaudit.audit.provider_api import router as provider_router
from hospaudit.config import Settings, get_settings
from hospaudit.db import DbSession
from hospaudit.errors import install_error_handlers
from hospaudit.ingestion.api import router as ingestion_router
from hospaudit.logging_config import configure_logging
from hospaudit.observability.metrics import CONTENT_TYPE, MetricsMiddleware, render_api_metrics
from hospaudit.operadora.api import router as operadora_router
from hospaudit.rules_engine.api import router as rules_router
from hospaudit.security.middleware import RequestContextMiddleware

# Teto de corpo para JSON/XML; uploads multipart têm limite próprio por arquivo.
MAX_BODY_BYTES = 30 * 1024 * 1024


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()
    docs = settings.enable_docs and not settings.is_production_like
    app = FastAPI(
        title="HospAudit — pré-auditoria de contas hospitalares",
        version=__version__,
        description=(
            "Integração hospital × operadora para auditoria retrospectiva antes do XML TISS. "
            "Autenticação OAuth2 (Bearer JWT); perfis HOSPITAL, AUDITOR, GESTOR e OPERADORA."
        ),
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
    )
    # Ordem: o último adicionado é o mais externo.
    #   CORS (mais externo, responde o preflight) → métricas → contexto/limite de corpo → rotas
    app.add_middleware(RequestContextMiddleware, max_body_bytes=MAX_BODY_BYTES)
    if settings.metrics_enabled:
        # Por fora do middleware de borda: mede também as respostas que ele recusa (413).
        app.add_middleware(MetricsMiddleware)
    if settings.cors_allowed_origins:
        # CORS por último: os cabeçalhos CORS valem para toda resposta, inclusive erros dos de dentro.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allowed_origins,
            allow_methods=["GET", "POST", "PUT", "PATCH"],
            allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        )
    install_error_handlers(app)
    for router in (
        ingestion_router,
        provider_router,
        audit_router,
        rules_router,
        operadora_router,
        analytics_router,
        admin_router,
    ):
        app.include_router(router)

    @app.get("/health/live", tags=["saúde"], include_in_schema=False)
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["saúde"], include_in_schema=False)
    def ready(session: DbSession) -> JSONResponse:
        try:
            session.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ok", "version": __version__})

    if settings.metrics_enabled:

        @app.get("/metrics", include_in_schema=False)
        def metrics() -> Response:
            return Response(render_api_metrics(), media_type=CONTENT_TYPE)

    return app


app = create_app()
