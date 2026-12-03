"""CORS como middleware mais externo (issue do SonarQube: CORSMiddleware deve ser o último adicionado)."""

from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from hospaudit.config import get_settings
from hospaudit.main import create_app

ORIGEM = "https://portal.operadora.test"


def test_cors_e_o_middleware_mais_externo_e_vale_para_erros(db):
    app = create_app(get_settings().model_copy(update={"cors_allowed_origins": [ORIGEM]}))
    assert app.user_middleware[0].cls is CORSMiddleware  # o primeiro da lista é o mais externo

    with TestClient(app) as c:
        preflight = c.options(
            "/api/v1/audit/queue",
            headers={"Origin": ORIGEM, "Access-Control-Request-Method": "GET"},
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == ORIGEM
        # Resposta de erro (401) também leva o cabeçalho CORS: o navegador consegue ler o motivo.
        r = c.get("/api/v1/audit/queue", headers={"Origin": ORIGEM})
        assert r.status_code == 401
        assert r.headers["access-control-allow-origin"] == ORIGEM
        outra = c.get("/api/v1/audit/queue", headers={"Origin": "https://outro.site"})
        assert "access-control-allow-origin" not in outra.headers
