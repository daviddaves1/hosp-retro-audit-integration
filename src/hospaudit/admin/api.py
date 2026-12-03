"""Administração pelo gestor: prestadores, trilha de auditoria e fila de contingência."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select

from hospaudit.config import get_settings
from hospaudit.db import DbSession
from hospaudit.domain.enums import JobStatus, RulePrecedence
from hospaudit.domain.models import AuditLogEntry, Contract, Hospital, Job
from hospaudit.errors import Conflict, DomainError, NotFound
from hospaudit.queue.jobs import retry_dead
from hospaudit.security import audit_trail, crypto
from hospaudit.security.auth import GestorPrincipal
from hospaudit.security.outbound import UnsafeWebhookTarget, generate_webhook_secret, validate_webhook_url

router = APIRouter(prefix="/api/v1/admin", tags=["administração"])
HospitalCode = Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z._-]{1,64}$")]


class HospitalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: HospitalCode
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
    webhook_url: Annotated[str, StringConstraints(max_length=500)] | None = None


class HospitalPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: bool | None = None
    webhook_url: Annotated[str, StringConstraints(max_length=500)] | None = None
    rotate_webhook_secret: bool = False


class HospitalOut(BaseModel):
    """Prestador para a tela do gestor. O segredo do webhook nunca sai daqui (só no cadastro)."""

    id: uuid.UUID
    code: str
    name: str
    active: bool
    webhook_url: str | None
    has_webhook_secret: bool
    created_at: datetime


class ContractOut(BaseModel):
    """Contrato para o seletor de regras de escopo CONTRACT."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    precedence: RulePrecedence
    payment_deadline_days: int


def _check_url(url: str | None) -> None:
    if url:
        try:
            validate_webhook_url(url, get_settings())
        except UnsafeWebhookTarget as exc:
            raise DomainError(str(exc)) from exc


@router.get("/hospitals", response_model=list[HospitalOut], summary="Lista os prestadores cadastrados")
def list_hospitals(
    principal: GestorPrincipal, session: DbSession, active: bool | None = None
) -> list[HospitalOut]:
    stmt = select(Hospital).order_by(Hospital.code)
    if active is not None:
        stmt = stmt.where(Hospital.active.is_(active))
    return [
        HospitalOut(
            id=h.id,
            code=h.code,
            name=h.name,
            active=h.active,
            webhook_url=h.webhook_url,
            has_webhook_secret=h.webhook_secret_enc is not None,
            created_at=h.created_at,
        )
        for h in session.scalars(stmt).all()
    ]


@router.get(
    "/contracts",
    response_model=list[ContractOut],
    summary="Lista os contratos (enviados pela operadora) para as regras de escopo CONTRACT",
)
def list_contracts(principal: GestorPrincipal, session: DbSession) -> list[Contract]:
    return list(session.scalars(select(Contract).order_by(Contract.code)).all())


@router.post(
    "/hospitals", status_code=201, summary="Cadastra prestador; o segredo do webhook aparece só agora"
)
def create_hospital(body: HospitalIn, principal: GestorPrincipal, session: DbSession) -> dict[str, Any]:
    if session.scalar(select(Hospital.id).where(Hospital.code == body.code)):
        raise Conflict("prestador já cadastrado")
    _check_url(body.webhook_url)
    secret = generate_webhook_secret()
    hospital = Hospital(code=body.code, name=body.name, webhook_url=body.webhook_url)
    hospital.webhook_secret_enc = crypto.encrypt(secret.encode(), context=f"webhook:{body.code}")
    session.add(hospital)
    session.flush()
    audit_trail.record(
        session,
        action="HOSPITAL_CREATED",
        entity_type="hospital",
        entity_id=hospital.id,
        details={"code": body.code, "webhook": bool(body.webhook_url)},
        principal=principal,
    )
    return {"id": str(hospital.id), "code": hospital.code, "webhook_secret": secret}


@router.patch("/hospitals/{code}", summary="Ativa/inativa prestador, troca webhook ou rotaciona o segredo")
def patch_hospital(
    code: Annotated[str, Path(pattern=r"^[0-9A-Za-z._-]{1,64}$")],
    body: HospitalPatch,
    principal: GestorPrincipal,
    session: DbSession,
) -> dict[str, Any]:
    hospital = session.scalar(select(Hospital).where(Hospital.code == code))
    if hospital is None:
        raise NotFound("prestador não encontrado")
    out: dict[str, Any] = {"code": code}
    if body.active is not None:
        hospital.active = body.active
    if body.webhook_url is not None:
        _check_url(body.webhook_url)
        hospital.webhook_url = body.webhook_url or None
    if body.rotate_webhook_secret:
        secret = generate_webhook_secret()
        hospital.webhook_secret_enc = crypto.encrypt(secret.encode(), context=f"webhook:{code}")
        out["webhook_secret"] = secret
    audit_trail.record(
        session,
        action="HOSPITAL_UPDATED",
        entity_type="hospital",
        entity_id=hospital.id,
        details=body.model_dump(exclude_none=True),
        principal=principal,
    )
    out["active"] = hospital.active
    return out


@router.get("/audit-log", summary="Consulta a trilha de auditoria")
def audit_log(
    principal: GestorPrincipal,
    session: DbSession,
    entity_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[dict[str, Any]]:
    stmt = select(AuditLogEntry).order_by(AuditLogEntry.id.desc()).limit(limit)
    if entity_id:
        stmt = stmt.where(AuditLogEntry.entity_id == entity_id)
    return [
        {
            "id": e.id,
            "at": e.at.isoformat(),
            "actor": e.actor,
            "roles": e.actor_roles,
            "action": e.action,
            "entity_type": e.entity_type,
            "entity_id": e.entity_id,
            "details": e.details,
            "hash": e.hash,
        }
        for e in session.scalars(stmt).all()
    ]


@router.get("/audit-log/verify", summary="Verifica a integridade da cadeia de hashes")
def verify(principal: GestorPrincipal, session: DbSession) -> dict[str, Any]:
    result = audit_trail.verify_chain(session)
    return {
        "valid": result.valid,
        "entries_checked": result.entries_checked,
        "first_invalid_id": result.first_invalid_id,
    }


@router.get("/jobs/dead", summary="Trabalhos que esgotaram as tentativas (contingência)")
def dead_jobs(principal: GestorPrincipal, session: DbSession) -> list[dict[str, Any]]:
    jobs = session.scalars(
        select(Job).where(Job.status == JobStatus.DEAD).order_by(Job.updated_at.desc()).limit(200)
    )
    return [
        {
            "id": j.id,
            "kind": j.kind.value,
            "attempts": j.attempts,
            "last_error": j.last_error,
            "updated_at": j.updated_at.isoformat(),
        }
        for j in jobs
    ]


@router.post("/jobs/{job_id}/retry", summary="Reenfileira um trabalho morto")
def retry(job_id: int, principal: GestorPrincipal, session: DbSession) -> dict[str, Any]:
    if not retry_dead(session, job_id):
        raise NotFound("trabalho morto não encontrado")
    audit_trail.record(
        session, action="JOB_RETRIED", entity_type="job", entity_id=job_id, principal=principal
    )
    return {"id": job_id, "status": JobStatus.PENDING.value}
