"""Portal do prestador: acompanhar a conta, aceitar/contestar glosas e obter o resultado (RF15–RF17)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from hospaudit.audit import service
from hospaudit.audit.result import consolidate
from hospaudit.audit.schemas import ConsolidatedResult, GlosaOut, ProviderAccountView
from hospaudit.config import get_settings
from hospaudit.db import DbSession
from hospaudit.domain.enums import AccountStatus
from hospaudit.domain.models import Account, Glosa, Hospital, Notification
from hospaudit.errors import Conflict, NotFound
from hospaudit.security.auth import HospitalPrincipal

router = APIRouter(prefix="/api/v1/provider", tags=["portal do hospital"])

_RESULT_STATUSES = (
    AccountStatus.FINALIZED,
    AccountStatus.XML_CONFERRED,
    AccountStatus.XML_DIVERGENT,
    AccountStatus.PAID,
)


def _view(account: Account) -> ProviderAccountView:
    return ProviderAccountView(
        id=account.id,
        external_id=account.external_id,
        guide_number=account.guide_number,
        status=account.status,
        total_billed=account.total_billed,
        rejection_reasons=account.rejection_reasons,
        glosas=[GlosaOut.model_validate(g) for g in account.glosas],
        payment_deadline=account.payment_deadline,
    )


@router.get("/accounts", response_model=list[ProviderAccountView])
def list_accounts(
    principal: HospitalPrincipal,
    session: DbSession,
    status: AccountStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ProviderAccountView]:
    stmt = (
        select(Account)
        .join(Hospital, Hospital.id == Account.hospital_id)
        .where(Hospital.code == principal.hospital_code)
        .order_by(Account.created_at.desc())
        # Glosas, item glosado e contestações de todas as contas da página em poucas consultas
        .options(
            selectinload(Account.glosas).options(selectinload(Glosa.item), selectinload(Glosa.contestations))
        )
    )
    if status:
        stmt = stmt.where(Account.status == status)
    return [_view(a) for a in session.scalars(stmt.limit(limit).offset(offset)).all()]


@router.get("/accounts/{account_id}", response_model=ProviderAccountView)
def get_account(
    account_id: uuid.UUID, principal: HospitalPrincipal, session: DbSession
) -> ProviderAccountView:
    return _view(service.own_account(session, principal, account_id))


@router.post("/glosas/{glosa_id}/accept", response_model=GlosaOut, summary="Aceita a glosa")
def accept(glosa_id: uuid.UUID, principal: HospitalPrincipal, session: DbSession) -> GlosaOut:
    return GlosaOut.model_validate(service.accept_glosa(session, principal, glosa_id))


@router.post(
    "/glosas/{glosa_id}/contest", response_model=GlosaOut, summary="Contesta a glosa com argumento e anexos"
)
def contest(
    glosa_id: uuid.UUID,
    principal: HospitalPrincipal,
    session: DbSession,
    argument: Annotated[str, Form(max_length=4000)],
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> GlosaOut:
    limit = get_settings().max_attachment_bytes
    loaded = [(f.filename, f.file.read(limit + 1)) for f in (files or [])[:6]]
    return GlosaOut.model_validate(service.contest_glosa(session, principal, glosa_id, argument, loaded))


@router.get(
    "/accounts/{account_id}/result", response_model=ConsolidatedResult, summary="Resultado consolidado"
)
def result(account_id: uuid.UUID, principal: HospitalPrincipal, session: DbSession) -> ConsolidatedResult:
    account = service.own_account(session, principal, account_id)
    if account.status not in _RESULT_STATUSES:
        raise Conflict("o resultado só fica disponível depois que a conta é finalizada")
    return consolidate(account)


@router.get("/notifications", summary="Notificações pendentes (alternativa ao webhook)")
def notifications(
    principal: HospitalPrincipal,
    session: DbSession,
    pending_only: bool = True,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[dict[str, object]]:
    stmt = (
        select(Notification)
        .join(Hospital, Hospital.id == Notification.hospital_id)
        .where(Hospital.code == principal.hospital_code)
        .order_by(Notification.created_at)
        .limit(limit)
    )
    if pending_only:
        stmt = stmt.where(Notification.acknowledged_at.is_(None))
    return [{"id": str(n.id), **n.payload} for n in session.scalars(stmt).all()]


@router.post("/notifications/{notification_id}/ack", status_code=204)
def ack(notification_id: uuid.UUID, principal: HospitalPrincipal, session: DbSession) -> None:
    notification = session.scalar(
        select(Notification)
        .join(Hospital, Hospital.id == Notification.hospital_id)
        .where(Notification.id == notification_id, Hospital.code == principal.hospital_code)
    )
    if notification is None:
        raise NotFound("notificação não encontrada")
    notification.acknowledged_at = notification.acknowledged_at or datetime.now(UTC)
