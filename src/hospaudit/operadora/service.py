"""Dados empurrados pela operadora (contratos, carteirinhas, guias), conferência do XML e pagamento.

A plataforma nunca consulta o SGU: a operadora envia o mínimo necessário (RNF01).
"""

from __future__ import annotations

import hashlib
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from hospaudit.audit.result import consolidate
from hospaudit.audit.workflow import mark, transition
from hospaudit.domain.enums import AccountStatus, Milestone, XmlConferenceResult
from hospaudit.domain.models import Account, Authorization, BeneficiaryCard, Contract, Hospital, XmlConference
from hospaudit.errors import Conflict, DomainError, NotFound
from hospaudit.operadora.schemas import AuthorizationIn, CardsIn, ContractIn, PaymentIn, XmlConferenceOut
from hospaudit.operadora.xml_tiss import TissXmlError, parse_guide
from hospaudit.security import audit_trail
from hospaudit.security.auth import Principal
from hospaudit.security.pseudonym import card_hash, last4

TOLERANCE = Decimal("0.01")


def upsert_contract(session: Session, principal: Principal, code: str, body: ContractIn) -> Contract:
    contract = session.scalar(select(Contract).where(Contract.code == code))
    if contract is None:
        contract = Contract(code=code, **body.model_dump())
        session.add(contract)
    else:
        for key, value in body.model_dump().items():
            setattr(contract, key, value)
    session.flush()
    audit_trail.record(
        session,
        action="CONTRACT_UPSERTED",
        entity_type="contract",
        entity_id=contract.id,
        details={"code": code, **body.model_dump(mode="json")},
        principal=principal,
    )
    return contract


def _contracts_by_code(session: Session, codes: set[str]) -> dict[str, Contract]:
    found = {c.code: c for c in session.scalars(select(Contract).where(Contract.code.in_(codes))).all()}
    missing = sorted(codes - set(found))
    if missing:
        raise NotFound(f"contratos não cadastrados: {', '.join(missing[:10])}")
    return found


def upsert_cards(session: Session, principal: Principal, body: CardsIn) -> int:
    contracts = _contracts_by_code(session, {c.contract_code for c in body.cards})
    rows = [
        {
            "card_hash": card_hash(c.card_number),
            "card_last4": last4(c.card_number),
            "contract_id": contracts[c.contract_code].id,
        }
        for c in body.cards
    ]
    stmt = insert(BeneficiaryCard).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=[BeneficiaryCard.card_hash],
        set_={"contract_id": stmt.excluded.contract_id, "updated_at": datetime.now(UTC)},
    )
    session.execute(stmt)
    audit_trail.record(
        session,
        action="CARDS_UPSERTED",
        entity_type="beneficiary_cards",
        entity_id="batch",
        details={"count": len(rows)},  # nunca registra números de carteirinha
        principal=principal,
    )
    return len(rows)


def upsert_authorization(session: Session, principal: Principal, body: AuthorizationIn) -> Authorization:
    hospital = session.scalar(select(Hospital).where(Hospital.code == body.hospital_code))
    if hospital is None:
        raise NotFound("hospital não cadastrado")
    contract_id = None
    if body.contract_code:
        contract_id = _contracts_by_code(session, {body.contract_code})[body.contract_code].id
    items = [i.model_dump(mode="json") for i in body.authorized_items]
    auth = session.scalar(
        select(Authorization).where(
            Authorization.hospital_id == hospital.id, Authorization.guide_number == body.guide_number
        )
    )
    if auth is None:
        auth = Authorization(hospital_id=hospital.id, guide_number=body.guide_number)
        session.add(auth)
    auth.card_hash = card_hash(body.card_number)
    auth.contract_id = contract_id
    auth.valid_until = body.valid_until
    auth.authorized_items = items
    session.flush()
    audit_trail.record(
        session,
        action="AUTHORIZATION_UPSERTED",
        entity_type="authorization",
        entity_id=auth.id,
        details={"hospital": hospital.code, "guide_number": body.guide_number, "items": len(items)},
        principal=principal,
    )
    return auth


def _expected_values(account: Account) -> tuple[dict[str, Decimal] | None, Decimal]:
    """Valores esperados por código e total geral esperado.

    Quando há glosa da conta inteira (ex.: guia vencida), ela não pertence a nenhum código; nesse
    caso só o total geral é comparável e a conferência por código é dispensada (``None``).
    """
    result = consolidate(account)
    if result.account_level_glosa > 0:
        return None, result.total_approved
    by_code: dict[str, Decimal] = defaultdict(Decimal)
    for line in result.lines:
        if line.counts_in_total:
            by_code[line.code] += line.approved
    return dict(by_code), result.total_approved


def confer_xml(session: Session, principal: Principal, xml_bytes: bytes) -> XmlConferenceOut:
    try:
        guide = parse_guide(xml_bytes)
    except TissXmlError as exc:
        raise DomainError(str(exc)) from exc

    account = session.scalar(
        select(Account)
        .join(Hospital, Hospital.id == Account.hospital_id)
        .where(Hospital.code == guide.provider_code, Account.guide_number == guide.guide_number)
        .order_by(Account.created_at.desc())
        .limit(1)
        .with_for_update(of=Account)
    )
    if account is None:
        raise NotFound("não há conta auditada para esta guia e prestador")
    if account.status not in (
        AccountStatus.FINALIZED,
        AccountStatus.XML_DIVERGENT,
        AccountStatus.XML_CONFERRED,
    ):
        raise Conflict(f"a conta ainda não foi finalizada pela auditoria (status {account.status})")

    expected, expected_total = _expected_values(account)
    divergences: list[dict[str, str]] = []
    if expected is None and guide.total_general is None:
        divergences.append(
            {"code": "valorTotalGeral", "expected": str(expected_total), "received": "ausente"}
        )
    if expected is not None:
        for code in sorted(set(expected) | set(guide.values_by_code)):
            exp = expected.get(code, Decimal("0"))
            got = guide.values_by_code.get(code, Decimal("0"))
            if abs(exp - got) > TOLERANCE:
                divergences.append({"code": code, "expected": str(exp), "received": str(got)})
    if guide.total_general is not None and abs(guide.total_general - expected_total) > TOLERANCE:
        divergences.append(
            {"code": "valorTotalGeral", "expected": str(expected_total), "received": str(guide.total_general)}
        )

    outcome = XmlConferenceResult.DIVERGENT if divergences else XmlConferenceResult.OK
    conference = XmlConference(
        account_id=account.id,
        xml_sha256=hashlib.sha256(xml_bytes).hexdigest(),
        result=outcome,
        divergences=divergences,
    )
    session.add(conference)
    mark(session, account, Milestone.XML_RECEIVED, actor=principal.actor)
    target = AccountStatus.XML_DIVERGENT if divergences else AccountStatus.XML_CONFERRED
    transition(session, account, target, principal=principal, divergences=len(divergences))
    session.flush()
    return XmlConferenceOut(
        account_id=account.id,
        result=outcome,
        status=account.status,
        divergences=divergences,
        conferred_at=conference.created_at or datetime.now(UTC),
    )


def register_payment(
    session: Session, principal: Principal, account_id: uuid.UUID, body: PaymentIn
) -> Account:
    account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
    if account is None:
        raise NotFound("conta não encontrada")
    if account.status is not AccountStatus.XML_CONFERRED:
        raise Conflict("o pagamento só pode ser registrado com o XML conferido sem divergências")
    transition(session, account, AccountStatus.PAID, principal=principal)
    mark(session, account, Milestone.PAID, actor=principal.actor, at=body.paid_at)
    return account
