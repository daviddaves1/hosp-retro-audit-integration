"""Infraestrutura de testes.

- Testes unitários não precisam de banco.
- Testes marcados com ``integration`` usam um PostgreSQL real (``HOSPAUDIT_TEST_DATABASE_URL``):
  o banco de teste é recriado do zero e migrado com o Alembic, exatamente como em produção.
- Tokens JWT são assinados por uma chave RSA gerada na sessão de testes; o validador da aplicação
  é o mesmo de produção, só a origem da chave pública muda.
"""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest

os.environ.setdefault("HOSPAUDIT_ENVIRONMENT", "test")
os.environ.setdefault("HOSPAUDIT_OIDC_ISSUER", "https://idp.test/realms/hospaudit")
os.environ.setdefault("HOSPAUDIT_OIDC_AUDIENCE", "hospaudit-api")
os.environ.setdefault("HOSPAUDIT_ALLOW_PRIVATE_WEBHOOK_TARGETS", "true")
TEST_DB_URL = os.environ.get(
    "HOSPAUDIT_TEST_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/hospaudit_test"
)
os.environ["HOSPAUDIT_DATABASE_URL"] = TEST_DB_URL

import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402

ISSUER = os.environ["HOSPAUDIT_OIDC_ISSUER"]
AUDIENCE = os.environ["HOSPAUDIT_OIDC_AUDIENCE"]


@pytest.fixture(scope="session")
def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def make_token(rsa_key: rsa.RSAPrivateKey) -> Callable[..., str]:
    def _make(
        *roles: str,
        sub: str | None = None,
        username: str | None = None,
        hospital_code: str | None = None,
        azp: str = "test-client",
        exp_in: int = 300,
        issuer: str = ISSUER,
        audience: str = AUDIENCE,
        key: Any = None,
        algorithm: str = "RS256",
        extra: dict[str, Any] | None = None,
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": issuer,
            "aud": audience,
            "sub": sub or str(uuid.uuid4()),
            "iat": now,
            "exp": now + exp_in,
            "azp": azp,
            "realm_access": {"roles": list(roles)},
        }
        if username:
            claims["preferred_username"] = username
        if hospital_code:
            claims["hospital_code"] = hospital_code
        claims.update(extra or {})
        return jwt.encode(claims, key or rsa_key, algorithm=algorithm, headers={"kid": "test"})

    return _make


# ------------------------------------------------------------------------------- banco de dados
def _admin_url(url: str) -> tuple[str, str]:
    from sqlalchemy.engine import make_url

    parsed = make_url(url)
    return parsed.set(database="postgres").render_as_string(hide_password=False), parsed.database or ""


@pytest.fixture(scope="session")
def database() -> Iterator[str]:
    from sqlalchemy import create_engine, text

    admin_url, name = _admin_url(TEST_DB_URL)
    try:
        admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    except Exception as exc:  # pragma: no cover - depende do ambiente
        pytest.skip(f"PostgreSQL indisponível para testes de integração: {type(exc).__name__}")

    from alembic import command
    from alembic.config import Config

    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    os.environ["HOSPAUDIT_MIGRATION_DATABASE_URL"] = TEST_DB_URL
    command.upgrade(cfg, "head")
    yield TEST_DB_URL
    admin.dispose()


TABLES = [
    "drug_catalog",
    "sector_phases",
    "xml_conferences",
    "alerts",
    "notifications",
    "account_events",
    "attachments",
    "contestations",
    "glosas",
    "findings",
    "account_items",
    "accounts",
    "authorizations",
    "beneficiary_cards",
    "rules",
    "contracts",
    "hospitals",
    "jobs",
    "baselines",
]


@pytest.fixture
def db(database: str) -> None:
    from sqlalchemy import text

    from hospaudit.db import get_engine

    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} CASCADE"))


@pytest.fixture
def session(db: None) -> Iterator[Any]:
    from hospaudit.db import get_sessionmaker

    s = get_sessionmaker()()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


@pytest.fixture
def app(rsa_key: rsa.RSAPrivateKey) -> Any:
    from hospaudit.config import get_settings
    from hospaudit.main import create_app
    from hospaudit.security.auth import TokenVerifier, get_token_verifier

    application = create_app()
    verifier = TokenVerifier(get_settings(), key_resolver=lambda token: rsa_key.public_key())
    application.dependency_overrides[get_token_verifier] = lambda: verifier
    return application


@pytest.fixture
def client(app: Any, db: None) -> Iterator[Any]:
    from fastapi.testclient import TestClient

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
