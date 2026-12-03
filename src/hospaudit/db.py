"""Engine e sessões do SQLAlchemy."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from hospaudit.config import get_settings


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    if settings.database_url is None:
        raise RuntimeError("defina HOSPAUDIT_DATABASE_URL")
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        hide_parameters=True,  # parâmetros SQL (dados de saúde) nunca vão para logs/erros
        pool_size=10,
        max_overflow=10,
        connect_args={"options": "-c statement_timeout=30000 -c timezone=UTC"},
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False, autoflush=False)


def get_session() -> Iterator[Session]:
    """Dependência FastAPI: uma transação por requisição, com commit no sucesso."""
    session = get_sessionmaker()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# scope="function": o commit acontece ANTES de a resposta sair. Assim o hospital só recebe 202
# se a conta e o job da pré-auditoria estiverem de fato gravados (garantia do outbox).
DbSession = Annotated[Session, Depends(get_session, scope="function")]
