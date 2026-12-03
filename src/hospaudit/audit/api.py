"""Endpoints do auditor da operadora (RF12–RF16)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import Response
from sqlalchemy import select

from hospaudit.audit import service
from hospaudit.audit.schemas import (
    AccountDetail,
    ContestationReplyIn,
    FindingDecisionIn,
    FindingOut,
    GlosaOut,
    ManualGlosaIn,
    QueueEntry,
)
from hospaudit.db import DbSession
from hospaudit.domain.enums import AccountStatus, Role
from hospaudit.domain.models import Account, Alert
from hospaudit.ingestion.documents import read_attachment
from hospaudit.security import audit_trail
from hospaudit.security.auth import AuditorOrGestorPrincipal, AuditorPrincipal

router = APIRouter(prefix="/api/v1/audit", tags=["auditoria (operadora)"])


@router.get("/queue", response_model=list[QueueEntry], summary="Fila priorizada por prazo e valor")
def get_queue(
    principal: AuditorOrGestorPrincipal,
    session: DbSession,
    status: AccountStatus | None = None,
    mine: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[QueueEntry]:
    return service.queue(session, principal, status=status, mine=mine, limit=limit, offset=offset)


@router.post("/accounts/{account_id}/claim", summary="Assume a conta para revisão")
def claim(account_id: uuid.UUID, principal: AuditorPrincipal, session: DbSession) -> dict[str, str]:
    account = service.claim(session, principal, account_id)
    return {"account_id": str(account.id), "assigned_auditor": principal.actor}


@router.post("/accounts/{account_id}/release", summary="Devolve a conta à fila")
def release(account_id: uuid.UUID, principal: AuditorOrGestorPrincipal, session: DbSession) -> dict[str, str]:
    account = service.release(session, principal, account_id)
    return {"account_id": str(account.id), "status": account.status.value}


@router.get(
    "/accounts/{account_id}", response_model=AccountDetail, summary="Conta com itens, ocorrências e glosas"
)
def detail(account_id: uuid.UUID, principal: AuditorOrGestorPrincipal, session: DbSession) -> AccountDetail:
    return service.account_detail(session, principal, account_id)


@router.get("/accounts/{account_id}/documents/{document_id}", summary="Baixa um documento de suporte")
def download_document(
    account_id: uuid.UUID, document_id: uuid.UUID, principal: AuditorOrGestorPrincipal, session: DbSession
) -> Response:
    account = service._load_account(session, account_id)
    if not principal.has(Role.GESTOR):
        service._require_assignee(account, principal)
    attachment, data = read_attachment(session, account_id=account.id, attachment_id=document_id)
    audit_trail.record(
        session,
        action="DOCUMENT_ACCESSED",
        entity_type="attachment",
        entity_id=attachment.id,
        details={"account_id": str(account.id)},
        principal=principal,
    )
    return Response(
        content=data,
        media_type=attachment.content_type,
        headers={"Content-Disposition": f'attachment; filename="{attachment.filename}"'},
    )


@router.post(
    "/findings/{finding_id}/decision", response_model=FindingOut, summary="Confirma ou descarta ocorrência"
)
def decide(
    finding_id: uuid.UUID, body: FindingDecisionIn, principal: AuditorPrincipal, session: DbSession
) -> FindingOut:
    return FindingOut.model_validate(service.decide_finding(session, principal, finding_id, body))


@router.post(
    "/accounts/{account_id}/glosas", response_model=GlosaOut, status_code=201, summary="Glosa manual"
)
def manual_glosa(
    account_id: uuid.UUID, body: ManualGlosaIn, principal: AuditorPrincipal, session: DbSession
) -> GlosaOut:
    return GlosaOut.model_validate(service.manual_glosa(session, principal, account_id, body))


@router.post("/accounts/{account_id}/complete-review", summary="Conclui a revisão e notifica o hospital")
def complete_review(account_id: uuid.UUID, principal: AuditorPrincipal, session: DbSession) -> dict[str, str]:
    account = service.complete_review(session, principal, account_id)
    return {"account_id": str(account.id), "status": account.status.value}


@router.post(
    "/glosas/{glosa_id}/reply", response_model=GlosaOut, summary="Responde à contestação do hospital"
)
def reply(
    glosa_id: uuid.UUID, body: ContestationReplyIn, principal: AuditorPrincipal, session: DbSession
) -> GlosaOut:
    return GlosaOut.model_validate(service.reply_contestation(session, principal, glosa_id, body))


@router.get("/alerts", summary="Contas próximas da data limite de pagamento")
def alerts(principal: AuditorOrGestorPrincipal, session: DbSession) -> list[dict[str, str]]:
    stmt = select(Alert).join(Account, Account.id == Alert.account_id).where(Alert.resolved_at.is_(None))
    if not principal.has(Role.GESTOR):  # auditor vê alertas da fila livre e das suas contas
        stmt = stmt.where(Account.assigned_auditor.is_(None) | (Account.assigned_auditor == principal.actor))
    rows = session.scalars(stmt.order_by(Alert.created_at)).all()
    return [
        {
            "account_id": str(a.account_id),
            "kind": a.kind,
            "message": a.message,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]
