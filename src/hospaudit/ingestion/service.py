"""Recepção da conta fechada (RF01–RF03): validação, pseudonimização, persistência e enfileiramento."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from hospaudit.audit.workflow import mark
from hospaudit.config import get_settings
from hospaudit.domain.enums import AccountStatus, JobKind, Milestone
from hospaudit.domain.models import Account, AccountItem, Hospital
from hospaudit.errors import Conflict, Forbidden
from hospaudit.ingestion.schemas import AccountIn
from hospaudit.queue.jobs import enqueue
from hospaudit.security import audit_trail
from hospaudit.security.auth import Principal
from hospaudit.security.pseudonym import card_hash, last4, patient_ref_hash

TOTAL_TOLERANCE = Decimal("0.01")


@dataclass
class IngestionResult:
    account: Account
    duplicate: bool

    @property
    def rejected(self) -> bool:
        return self.account.status is AccountStatus.REJECTED


def resolve_hospital(session: Session, principal: Principal) -> Hospital:
    hospital = session.scalar(select(Hospital).where(Hospital.code == principal.hospital_code))
    if hospital is None or not hospital.active:
        raise Forbidden("prestador não cadastrado ou inativo na plataforma")
    return hospital


# Campos opcionais acrescentados depois que já havia contas gravadas. Vazios, ficam fora da
# impressão digital, para o reenvio idêntico de uma conta antiga continuar sendo "duplicada".
_LATER_OPTIONAL_ITEM_FIELDS = ("performed_at", "clinical_phase")


def payload_fingerprint(payload: AccountIn) -> str:
    data = payload.model_dump(mode="json")
    for item in data["items"]:
        for name in _LATER_OPTIONAL_ITEM_FIELDS:
            if item.get(name) is None:
                item.pop(name, None)
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def business_validation(payload: AccountIn) -> list[str]:
    reasons: list[str] = []
    settings = get_settings()
    if len(payload.items) > settings.max_items_per_account:
        reasons.append(f"a conta excede {settings.max_items_per_account} itens")
    computed = sum((i.total for i in payload.items if i.effective_counts_in_total), Decimal("0"))
    if abs(computed - payload.declared_total) > TOTAL_TOLERANCE:
        reasons.append(
            f"total declarado ({payload.declared_total}) difere da soma dos itens "
            f"que compõem o total ({computed})"
        )
    return reasons


def ingest_account(
    session: Session,
    principal: Principal,
    payload: AccountIn,
    *,
    source_system: str,
    source_version: str | None,
) -> IngestionResult:
    hospital = resolve_hospital(session, principal)
    fingerprint = payload_fingerprint(payload)

    existing = session.scalar(
        select(Account).where(Account.hospital_id == hospital.id, Account.external_id == payload.external_id)
    )
    if existing is not None:
        # Reenvio idempotente (ex.: retry após queda de rede): mesma conta, mesmo conteúdo.
        if existing.payload_sha256 == fingerprint:
            return IngestionResult(existing, duplicate=True)
        if existing.status is not AccountStatus.REJECTED:
            raise Conflict(
                "já existe conta com este external_id e conteúdo diferente; não é permitido sobrescrever"
            )
        # Conta rejeitada pode ser reenviada corrigida; a rejeição anterior fica na trilha de auditoria.
        session.delete(existing)
        session.flush()

    reasons = business_validation(payload)

    account = Account(
        hospital_id=hospital.id,
        external_id=payload.external_id,
        payload_sha256=fingerprint,
        source_system=source_system,
        source_version=source_version,
        guide_number=payload.guide_number,
        card_hash=card_hash(payload.beneficiary_card_number),
        card_last4=last4(payload.beneficiary_card_number),
        patient_ref_hash=patient_ref_hash(payload.patient_ref),
        admission_at=payload.admission_at,
        discharge_at=payload.discharge_at,
        closed_at=payload.closed_at,
        care_type=payload.care_type,
        accommodation=payload.accommodation,
        main_procedure_code=payload.main_procedure_code,
        cid_code=payload.cid_code,
        total_billed=payload.declared_total,
        fees_outside_total=sum(
            (i.total for i in payload.items if not i.effective_counts_in_total), Decimal("0")
        ),
        status=AccountStatus.REJECTED if reasons else AccountStatus.RECEIVED,
        rejection_reasons=reasons,
        items=[
            AccountItem(
                seq=i.seq,
                category=i.category,
                code=i.code,
                description=i.description,
                performed_on=i.performed_on,
                sector=i.sector,
                quantity=i.quantity,
                unit=i.unit,
                unit_price=i.unit_price,
                total=i.total,
                professional_role=i.professional_role,
                professional_council_id=i.professional_council_id,
                access_route=i.access_route,
                counts_in_total=i.effective_counts_in_total,
                performed_at=i.performed_at,
                clinical_phase=i.clinical_phase,
            )
            for i in sorted(payload.items, key=lambda x: x.seq)
        ],
    )
    account.hospital = hospital
    session.add(account)
    session.flush()

    if reasons:
        audit_trail.record(
            session,
            action="ACCOUNT_REJECTED",
            entity_type="account",
            entity_id=account.id,
            details={"hospital": hospital.code, "external_id": account.external_id, "reasons": reasons},
            principal=principal,
        )
        return IngestionResult(account, duplicate=False)

    mark(session, account, Milestone.ACCOUNT_CLOSED, actor=principal.actor, at=payload.closed_at)
    mark(session, account, Milestone.RECEIVED, actor=principal.actor, at=datetime.now(UTC))
    enqueue(session, JobKind.PRE_AUDIT, {"account_id": str(account.id)}, dedup_key=f"pre_audit:{account.id}")
    audit_trail.record(
        session,
        action="ACCOUNT_RECEIVED",
        entity_type="account",
        entity_id=account.id,
        details={
            "hospital": hospital.code,
            "external_id": account.external_id,
            "items": len(account.items),
            "total_billed": str(account.total_billed),
            "source": f"{source_system}:{source_version or '-'}",
        },
        principal=principal,
    )
    return IngestionResult(account, duplicate=False)
