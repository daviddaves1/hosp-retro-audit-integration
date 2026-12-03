"""Contratos de entrada e saída das telas do auditor e do portal do hospital."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from hospaudit.domain.enums import (
    AccountStatus,
    ClinicalPhase,
    ContestationDecision,
    FindingSource,
    FindingStatus,
    GlosaOrigin,
    GlosaStatus,
    GlosaType,
    ItemCategory,
    Severity,
)

Justification = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=4000)]


class StrictIn(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FindingDecisionIn(StrictIn):
    decision: Literal["CONFIRM", "DISMISS"]
    note: Justification
    amount: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)] | None = None
    glosa_type: GlosaType | None = None


class ManualGlosaIn(StrictIn):
    item_id: uuid.UUID | None = None
    amount: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
    glosa_type: GlosaType
    reason: Justification


class ContestationReplyIn(StrictIn):
    decision: ContestationDecision
    reply: Justification


class QueueEntry(BaseModel):
    account_id: uuid.UUID
    hospital_code: str
    external_id: str
    guide_number: str
    status: AccountStatus
    total_billed: Decimal
    payment_deadline: date | None
    open_findings: int
    contested_glosas: int
    assigned_auditor: str | None


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    seq: int
    category: ItemCategory
    code: str
    description: str
    performed_on: date
    sector: str | None
    quantity: Decimal
    unit: str | None
    unit_price: Decimal
    total: Decimal
    professional_role: str | None
    access_route: str | None
    counts_in_total: bool
    performed_at: datetime | None
    clinical_phase: ClinicalPhase | None


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    item_id: uuid.UUID | None
    rule_code: str
    rule_version: int | None
    source: FindingSource
    severity: Severity
    glosa_type: GlosaType
    message: str
    evidence: dict[str, Any]
    suggested_amount: Decimal
    status: FindingStatus
    decided_by: str | None
    decided_at: datetime | None
    decision_note: str | None


class ContestationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    argument: str
    created_by: str
    created_at: datetime
    reply: str | None
    decision: ContestationDecision | None
    replied_by: str | None
    replied_at: datetime | None


class GlosaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    item_id: uuid.UUID | None
    # Código e descrição do item glosado (None quando a glosa é da conta inteira)
    item_code: str | None
    item_description: str | None
    origin: GlosaOrigin
    glosa_type: GlosaType
    rule_code: str | None
    amount: Decimal
    reason: str
    status: GlosaStatus
    created_by: str
    created_at: datetime
    contestations: list[ContestationOut]


class AccountDetail(BaseModel):
    """Visão do auditor: dados clínicos mínimos, beneficiário só pelos 4 últimos dígitos (RNF04)."""

    id: uuid.UUID
    hospital_code: str
    external_id: str
    guide_number: str
    beneficiary_card_last4: str
    contract_code: str | None
    authorization_linked: bool
    admission_at: datetime
    discharge_at: datetime
    closed_at: datetime
    care_type: str
    accommodation: str | None
    main_procedure_code: str
    cid_code: str
    total_billed: Decimal
    fees_outside_total: Decimal
    status: AccountStatus
    assigned_auditor: str | None
    payment_deadline: date | None
    items: list[ItemOut]
    findings: list[FindingOut]
    glosas: list[GlosaOut]
    documents: list[dict[str, Any]]


class ProviderAccountView(BaseModel):
    id: uuid.UUID
    external_id: str
    guide_number: str
    status: AccountStatus
    total_billed: Decimal
    rejection_reasons: list[str]
    glosas: list[GlosaOut]
    payment_deadline: date | None


class ResultLine(BaseModel):
    item_id: uuid.UUID
    seq: int
    code: str
    category: ItemCategory
    billed: Decimal
    glosa: Decimal
    approved: Decimal
    counts_in_total: bool


class ConsolidatedResult(BaseModel):
    """Resultado final para o hospital gerar o XML TISS já ajustado (RF17)."""

    account_id: uuid.UUID
    external_id: str
    guide_number: str
    status: AccountStatus
    total_billed: Decimal
    total_glosa: Decimal
    total_approved: Decimal
    fees_billed: Decimal
    fees_glosa: Decimal
    fees_approved: Decimal
    account_level_glosa: Decimal
    lines: list[ResultLine]
    glosas: list[GlosaOut]
