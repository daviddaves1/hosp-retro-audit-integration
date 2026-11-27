"""Endpoints chamados pela integração do sistema da operadora (SGU), sempre em modo push."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request

from hospaudit.db import DbSession
from hospaudit.errors import DomainError
from hospaudit.operadora import service
from hospaudit.operadora.schemas import AuthorizationIn, CardsIn, ContractIn, PaymentIn, XmlConferenceOut
from hospaudit.security.auth import OperadoraPrincipal

router = APIRouter(prefix="/api/v1/operadora", tags=["integração da operadora"])
MAX_XML_BYTES = 5 * 1024 * 1024
ContractCode = Annotated[str, Path(pattern=r"^[0-9A-Za-z._-]{1,64}$")]


async def read_xml_body(request: Request) -> bytes:
    """Lê o corpo XML de forma assíncrona e com limite, antes de entrar no endpoint síncrono."""
    content_type = request.headers.get("content-type", "")
    if not content_type.startswith(("application/xml", "text/xml")):
        raise DomainError("envie o XML com Content-Type application/xml")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_XML_BYTES:
            raise DomainError("XML maior que 5 MB")
    return bytes(body)


@router.put("/contracts/{code}", summary="Cadastra/atualiza contrato e a precedência de regras (RN04)")
def put_contract(
    code: ContractCode, body: ContractIn, principal: OperadoraPrincipal, session: DbSession
) -> dict[str, str]:
    contract = service.upsert_contract(session, principal, code, body)
    return {"id": str(contract.id), "code": contract.code}


@router.put("/cards", summary="Vincula carteirinhas (pseudonimizadas na entrada) a contratos")
def put_cards(body: CardsIn, principal: OperadoraPrincipal, session: DbSession) -> dict[str, int]:
    return {"upserted": service.upsert_cards(session, principal, body)}


@router.put("/authorizations", summary="Registra a guia autorizada com itens e validade (RF04)")
def put_authorization(
    body: AuthorizationIn, principal: OperadoraPrincipal, session: DbSession
) -> dict[str, str]:
    auth = service.upsert_authorization(session, principal, body)
    return {"id": str(auth.id), "guide_number": auth.guide_number}


@router.post(
    "/xml-conference",
    response_model=XmlConferenceOut,
    summary="Confere o XML TISS recebido contra o resultado da auditoria (RF18)",
    openapi_extra={
        "requestBody": {"content": {"application/xml": {"schema": {"type": "string"}}}, "required": True}
    },
)
def xml_conference(
    xml: Annotated[bytes, Depends(read_xml_body)], principal: OperadoraPrincipal, session: DbSession
) -> XmlConferenceOut:
    # Endpoint síncrono (threadpool): o acesso ao banco não bloqueia o event loop.
    return service.confer_xml(session, principal, xml)


@router.post("/accounts/{account_id}/payment", summary="Registra o pagamento (marco final do RF19)")
def payment(
    account_id: uuid.UUID, body: PaymentIn, principal: OperadoraPrincipal, session: DbSession
) -> dict[str, str]:
    account = service.register_payment(session, principal, account_id, body)
    return {"account_id": str(account.id), "status": account.status.value}
