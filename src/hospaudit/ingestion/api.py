"""Endpoints de recepção usados pelo sistema do hospital (modelo push — RNF01)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, File, Path, UploadFile, status
from fastapi.responses import JSONResponse

from hospaudit.adapters import base as adapters
from hospaudit.adapters import tasy  # noqa: F401 - registra o adaptador
from hospaudit.audit.service import own_account
from hospaudit.config import get_settings
from hospaudit.db import DbSession
from hospaudit.domain.enums import AccountStatus, AttachmentKind
from hospaudit.errors import Conflict, DomainError
from hospaudit.ingestion.documents import store_attachment
from hospaudit.ingestion.schemas import AccountAccepted, AccountIn, AccountRejection, DocumentOut
from hospaudit.ingestion.service import IngestionResult, ingest_account
from hospaudit.security import audit_trail
from hospaudit.security.auth import SystemHospitalPrincipal

router = APIRouter(prefix="/api/v1", tags=["recepção (hospital)"])


def _response(result: IngestionResult) -> JSONResponse:
    account = result.account
    if result.rejected:
        body = AccountRejection(
            account_id=account.id, status=account.status, reasons=account.rejection_reasons
        )
        return JSONResponse(body.model_dump(mode="json"), status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)
    body_ok = AccountAccepted(account_id=account.id, status=account.status, duplicate=result.duplicate)
    code = status.HTTP_200_OK if result.duplicate else status.HTTP_202_ACCEPTED
    return JSONResponse(
        body_ok.model_dump(mode="json"),
        status_code=code,
        headers={"Location": f"/api/v1/provider/accounts/{account.id}"},
    )


@router.post(
    "/accounts",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AccountAccepted,
    responses={200: {"description": "Reenvio idempotente"}, 422: {"model": AccountRejection}},
    summary="Recebe a conta fechada no formato canônico (RF01/RF02)",
)
def submit_account(
    payload: AccountIn, principal: SystemHospitalPrincipal, session: DbSession
) -> JSONResponse:
    result = ingest_account(session, principal, payload, source_system="canonical", source_version="1")
    return _response(result)


@router.get("/adapters", summary="Sistemas hospitalares e versões suportadas")
def list_adapters(principal: SystemHospitalPrincipal) -> dict[str, list[str]]:
    return {name: list(versions) for name, versions in adapters.available().items()}


@router.post(
    "/adapters/{system}/{version}/accounts",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AccountAccepted,
    summary="Recebe a conta no formato nativo do sistema hospitalar (RNF08)",
)
def submit_native_account(
    system: Annotated[str, Path(pattern=r"^[a-z0-9_-]{2,20}$")],
    version: Annotated[str, Path(pattern=r"^[0-9A-Za-z._-]{1,20}$")],
    payload: Annotated[dict[str, Any], Body()],
    principal: SystemHospitalPrincipal,
    session: DbSession,
) -> JSONResponse:
    try:
        canonical = adapters.get_adapter(system).to_canonical(payload, version)
    except adapters.AdapterError as exc:
        raise DomainError(str(exc)) from exc
    result = ingest_account(session, principal, canonical, source_system=system, source_version=version)
    return _response(result)


@router.post(
    "/accounts/{account_id}/documents",
    status_code=status.HTTP_201_CREATED,
    response_model=DocumentOut,
    summary="Anexa documento de suporte (evolução, relatório cirúrgico) sem expor o prontuário (RF14)",
)
def upload_document(
    account_id: uuid.UUID,
    file: Annotated[UploadFile, File()],
    principal: SystemHospitalPrincipal,
    session: DbSession,
) -> DocumentOut:
    limit = get_settings().max_attachment_bytes
    data = file.file.read(limit + 1)
    account = own_account(session, principal, account_id)
    if account.status in (AccountStatus.REJECTED, AccountStatus.PAID):
        raise Conflict("a conta não aceita novos documentos neste estado")
    attachment = store_attachment(
        session,
        account_id=account.id,
        kind=AttachmentKind.SUPPORT_DOCUMENT,
        filename=file.filename,
        data=data,
        uploaded_by=principal.actor,
    )
    audit_trail.record(
        session,
        action="DOCUMENT_UPLOADED",
        entity_type="attachment",
        entity_id=attachment.id,
        details={"account_id": str(account.id), "sha256": attachment.sha256, "size": attachment.size_bytes},
        principal=principal,
    )
    return DocumentOut.model_validate(attachment, from_attributes=True)
