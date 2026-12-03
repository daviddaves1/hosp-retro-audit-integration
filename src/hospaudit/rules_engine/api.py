"""Gestão das regras parametrizadas pelo gestor de auditoria (RF10/RF11)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from hospaudit.db import DbSession
from hospaudit.domain.enums import GlosaType, RuleScope, Severity
from hospaudit.domain.models import Contract, Rule
from hospaudit.errors import Conflict, NotFound
from hospaudit.rules_engine.governance import ensure_human_review
from hospaudit.rules_engine.kinds import KINDS, kinds_catalog
from hospaudit.security import audit_trail
from hospaudit.security.auth import AuditorOrGestorPrincipal, GestorPrincipal, Principal

router = APIRouter(prefix="/api/v1/rules", tags=["regras de auditoria"])
RuleCode = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{2,63}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]


class RuleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Text
    description: Annotated[str, StringConstraints(max_length=2000)] | None = None
    kind: str
    params: dict[str, Any] = Field(default_factory=dict)
    severity: Severity
    glosa_type: GlosaType
    valid_from: date
    valid_to: date | None = None

    @model_validator(mode="after")
    def _check(self) -> RuleBody:
        if self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to anterior a valid_from")
        ensure_human_review(self.severity, self.glosa_type)
        kind = KINDS.get(self.kind)
        if kind is None:
            raise ValueError(f"tipo de regra desconhecido: {self.kind}")
        self.params = kind.parse_params(self.params).model_dump(mode="json")
        return self


class RuleCreate(RuleBody):
    code: RuleCode
    scope: RuleScope
    contract_code: str | None = None

    @model_validator(mode="after")
    def _scope(self) -> RuleCreate:
        if (self.scope is RuleScope.CONTRACT) != (self.contract_code is not None):
            raise ValueError("contract_code é obrigatório só para regras de escopo CONTRACT")
        return self


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    version: int
    name: str
    description: str | None
    kind: str
    params: dict[str, Any]
    severity: Severity
    glosa_type: GlosaType
    scope: RuleScope
    contract_id: uuid.UUID | None
    valid_from: date
    valid_to: date | None
    active: bool
    created_by: str
    created_at: datetime


def _log(session: Session, principal: Principal, action: str, rule: Rule) -> None:
    audit_trail.record(
        session,
        action=action,
        entity_type="rule",
        entity_id=rule.id,
        details={
            "code": rule.code,
            "version": rule.version,
            "scope": rule.scope.value,
            "active": rule.active,
        },
        principal=principal,
    )


@router.get("/kinds", summary="Tipos de regra e o schema dos parâmetros")
def list_kinds(principal: AuditorOrGestorPrincipal) -> list[dict[str, Any]]:
    return kinds_catalog()


@router.get("", response_model=list[RuleOut])
def list_rules(
    principal: AuditorOrGestorPrincipal, session: DbSession, active_only: bool = True
) -> list[Rule]:
    stmt = select(Rule).order_by(Rule.code, Rule.scope, Rule.version.desc())
    if active_only:
        stmt = stmt.where(Rule.active.is_(True))
    return list(session.scalars(stmt).all())


@router.post("", response_model=RuleOut, status_code=201, summary="Cria uma regra (versão 1)")
def create_rule(body: RuleCreate, principal: GestorPrincipal, session: DbSession) -> Rule:
    contract_id = None
    if body.contract_code:
        contract = session.scalar(select(Contract).where(Contract.code == body.contract_code))
        if contract is None:
            raise NotFound("contrato não encontrado")
        contract_id = contract.id
    exists = session.scalar(
        select(Rule.id).where(
            Rule.code == body.code,
            Rule.scope == body.scope,
            Rule.contract_id.is_not_distinct_from(contract_id),
        )
    )
    if exists:
        raise Conflict("regra já existe neste escopo; publique uma nova versão")
    data = body.model_dump(exclude={"contract_code"})
    rule = Rule(**data, contract_id=contract_id, version=1, active=True, created_by=principal.actor)
    session.add(rule)
    session.flush()
    _log(session, principal, "RULE_CREATED", rule)
    return rule


@router.post("/{rule_id}/versions", response_model=RuleOut, status_code=201, summary="Publica nova versão")
def new_version(rule_id: uuid.UUID, body: RuleBody, principal: GestorPrincipal, session: DbSession) -> Rule:
    current = session.scalar(select(Rule).where(Rule.id == rule_id).with_for_update())
    if current is None:
        raise NotFound("regra não encontrada")
    latest = session.scalar(
        select(Rule)
        .where(
            Rule.code == current.code,
            Rule.scope == current.scope,
            Rule.contract_id.is_not_distinct_from(current.contract_id),
        )
        .order_by(Rule.version.desc())
        .limit(1)
        .with_for_update()
    )
    if latest is None:  # pragma: no cover - current pertence ao mesmo grupo
        raise NotFound("regra não encontrada")
    for previous in session.scalars(
        select(Rule).where(
            Rule.code == current.code,
            Rule.scope == current.scope,
            Rule.contract_id.is_not_distinct_from(current.contract_id),
            Rule.active.is_(True),
        )
    ):
        # A versão anterior continua valendo para contas fechadas ANTES da nova vigência
        # (contas processadas com atraso não ficam sem regra); daí em diante, vale a nova.
        if previous.valid_from < body.valid_from:
            cutoff = body.valid_from - timedelta(days=1)
            previous.valid_to = min(previous.valid_to or cutoff, cutoff)
        else:
            previous.active = False
    rule = Rule(
        **body.model_dump(),
        code=current.code,
        scope=current.scope,
        contract_id=current.contract_id,
        version=latest.version + 1,
        active=True,
        created_by=principal.actor,
    )
    session.add(rule)
    session.flush()
    _log(session, principal, "RULE_VERSIONED", rule)
    return rule


@router.post(
    "/{rule_id}/deactivate", response_model=RuleOut, summary="Desativa a regra (histórico preservado)"
)
def deactivate(rule_id: uuid.UUID, principal: GestorPrincipal, session: DbSession) -> Rule:
    rule = session.get(Rule, rule_id)
    if rule is None:
        raise NotFound("regra não encontrada")
    rule.active = False
    _log(session, principal, "RULE_DEACTIVATED", rule)
    return rule
