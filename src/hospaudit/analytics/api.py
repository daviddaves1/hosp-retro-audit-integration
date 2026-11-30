from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Path
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from hospaudit.analytics import service
from hospaudit.db import DbSession
from hospaudit.domain.models import Baseline
from hospaudit.errors import DomainError
from hospaudit.security import audit_trail
from hospaudit.security.auth import GestorPrincipal

router = APIRouter(prefix="/api/v1/analytics", tags=["indicadores"])


class BaselineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: Decimal = Field(ge=0, max_digits=14, decimal_places=4)
    unit: Annotated[str, StringConstraints(min_length=1, max_length=20)]
    source: Annotated[str, StringConstraints(min_length=3, max_length=200)]


def _check_period(start: date, end: date) -> None:
    if end < start or (end - start).days > 366:
        raise DomainError("período inválido (máximo de 1 ano)")


@router.get("/summary", summary="Glosa por tipo, tempos de faturamento e volume por auditor (RF20)")
def get_summary(principal: GestorPrincipal, session: DbSession, start: date, end: date) -> dict[str, Any]:
    _check_period(start, end)
    return service.summary(session, start, end)


@router.get("/comparison", summary="Comparação com a linha de base do processo manual (RF21)")
def get_comparison(
    principal: GestorPrincipal, session: DbSession, start: date, end: date
) -> list[dict[str, Any]]:
    _check_period(start, end)
    return service.comparison(session, start, end)


@router.put("/baselines/{metric}", summary="Registra a linha de base de uma métrica")
def put_baseline(
    metric: Annotated[str, Path(pattern="^(" + "|".join(service.METRICS) + ")$")],
    body: BaselineIn,
    principal: GestorPrincipal,
    session: DbSession,
) -> dict[str, str]:
    baseline = session.get(Baseline, metric)
    if baseline is None:
        baseline = Baseline(metric=metric, updated_by=principal.actor, **body.model_dump())
        session.add(baseline)
    else:
        for key, value in body.model_dump().items():
            setattr(baseline, key, value)
        baseline.updated_by = principal.actor
    audit_trail.record(
        session,
        action="BASELINE_SET",
        entity_type="baseline",
        entity_id=metric,
        details=body.model_dump(mode="json"),
        principal=principal,
    )
    return {"metric": metric, "value": str(body.value)}
