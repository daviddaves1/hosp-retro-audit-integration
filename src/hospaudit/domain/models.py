"""Modelo de dados persistido (PostgreSQL).

Princípio de minimização (LGPD, RNF03/RNF04): a plataforma nunca recebe nome, CPF ou endereço do
beneficiário. Carteirinha e prontuário chegam apenas para serem pseudonimizados (HMAC) na entrada;
somente os 4 últimos dígitos da carteirinha ficam legíveis para conferência humana.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from hospaudit.db import Base
from hospaudit.domain.enums import (
    AccountStatus,
    AttachmentKind,
    ClinicalPhase,
    ContestationDecision,
    FindingSource,
    FindingStatus,
    GlosaOrigin,
    GlosaStatus,
    GlosaType,
    ItemCategory,
    JobKind,
    JobStatus,
    Milestone,
    RulePrecedence,
    RuleScope,
    SectorKind,
    Severity,
    XmlConferenceResult,
)

Money = Numeric(14, 2)


def _enum(enum_cls: type, name: str) -> SAEnum:
    return SAEnum(enum_cls, name=name, native_enum=False, length=32, validate_strings=True)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Hospital(Base):
    __tablename__ = "hospitals"

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    webhook_url: Mapped[str | None] = mapped_column(String(500))
    webhook_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = _created_at()


class Contract(Base):
    """Contrato/plano do beneficiário; define precedência de regras e prazo de pagamento."""

    __tablename__ = "contracts"

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    precedence: Mapped[RulePrecedence] = mapped_column(
        _enum(RulePrecedence, "rule_precedence"), default=RulePrecedence.OPERATOR_FIRST, nullable=False
    )
    payment_deadline_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    created_at: Mapped[datetime] = _created_at()


class BeneficiaryCard(Base):
    """Carteirinha pseudonimizada → contrato. Enviada pela operadora (push), nunca lida do SGU."""

    __tablename__ = "beneficiary_cards"

    card_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contracts.id"), nullable=False)
    card_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    contract: Mapped[Contract] = relationship()


class Authorization(Base):
    """Guia autorizada pela operadora (dados mínimos para vincular a conta — RF04)."""

    __tablename__ = "authorizations"
    __table_args__ = (UniqueConstraint("hospital_id", "guide_number"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), nullable=False)
    guide_number: Mapped[str] = mapped_column(String(40), nullable=False)
    card_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contracts.id"))
    valid_until: Mapped[date] = mapped_column(Date, nullable=False)
    authorized_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    created_at: Mapped[datetime] = _created_at()


class Account(Base):
    """Conta hospitalar fechada recebida do prestador."""

    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("hospital_id", "external_id"),
        Index("ix_accounts_queue", "status", "payment_deadline", "total_billed"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_system: Mapped[str] = mapped_column(String(32), nullable=False)
    source_version: Mapped[str | None] = mapped_column(String(32))

    guide_number: Mapped[str] = mapped_column(String(40), nullable=False)
    authorization_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("authorizations.id"))
    card_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    card_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    patient_ref_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contracts.id"))

    admission_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    discharge_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    care_type: Mapped[str] = mapped_column(String(40), nullable=False)
    accommodation: Mapped[str | None] = mapped_column(String(40))
    main_procedure_code: Mapped[str] = mapped_column(String(20), nullable=False)
    cid_code: Mapped[str] = mapped_column(String(10), nullable=False)

    total_billed: Mapped[Decimal] = mapped_column(Money, nullable=False)
    fees_outside_total: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"), nullable=False)

    status: Mapped[AccountStatus] = mapped_column(
        _enum(AccountStatus, "account_status"), default=AccountStatus.RECEIVED, nullable=False, index=True
    )
    rejection_reasons: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    assigned_auditor: Mapped[str | None] = mapped_column(String(128), index=True)
    payment_deadline: Mapped[date | None] = mapped_column(Date, index=True)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    __mapper_args__ = {"version_id_col": row_version}  # noqa: RUF012 - API do SQLAlchemy

    hospital: Mapped[Hospital] = relationship()
    contract: Mapped[Contract | None] = relationship()
    authorization: Mapped[Authorization | None] = relationship()
    items: Mapped[list[AccountItem]] = relationship(
        back_populates="account", order_by="AccountItem.seq", cascade="all, delete-orphan"
    )
    findings: Mapped[list[Finding]] = relationship(back_populates="account", order_by="Finding.created_at")
    glosas: Mapped[list[Glosa]] = relationship(back_populates="account", order_by="Glosa.created_at")


class AccountItem(Base):
    __tablename__ = "account_items"
    __table_args__ = (UniqueConstraint("account_id", "seq"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[ItemCategory] = mapped_column(_enum(ItemCategory, "item_category"), nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    performed_on: Mapped[date] = mapped_column(Date, nullable=False)
    sector: Mapped[str | None] = mapped_column(String(80))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(10))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    total: Mapped[Decimal] = mapped_column(Money, nullable=False)
    professional_role: Mapped[str | None] = mapped_column(String(40))
    professional_council_id: Mapped[str | None] = mapped_column(String(20))
    access_route: Mapped[str | None] = mapped_column(String(1))
    counts_in_total: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Opcionais (S2-IA): hora de execução, quando o sistema de origem manda, e fase da cirurgia.
    # Sem a fase na conta, a pré-auditoria a infere pelo setor e pela data (clinical_phase.py).
    performed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clinical_phase: Mapped[ClinicalPhase | None] = mapped_column(_enum(ClinicalPhase, "clinical_phase"))

    account: Mapped[Account] = relationship(back_populates="items")


class Rule(Base):
    """Regra parametrizada e versionada (RF10/RF11). Editar = nova versão; a anterior é preservada."""

    __tablename__ = "rules"

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    severity: Mapped[Severity] = mapped_column(_enum(Severity, "severity"), nullable=False)
    glosa_type: Mapped[GlosaType] = mapped_column(_enum(GlosaType, "glosa_type"), nullable=False)
    scope: Mapped[RuleScope] = mapped_column(_enum(RuleScope, "rule_scope"), nullable=False)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contracts.id"))
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = _created_at()

    contract: Mapped[Contract | None] = relationship()


class Finding(Base):
    """Ocorrência apontada pelo motor de regras ou pela IA sobre a conta ou um item."""

    __tablename__ = "findings"
    __table_args__ = (Index("ix_findings_open", "account_id", postgresql_where=text("status = 'OPEN'")),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account_items.id", ondelete="CASCADE"))
    rule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rules.id"))
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[FindingSource] = mapped_column(_enum(FindingSource, "finding_source"), nullable=False)
    severity: Mapped[Severity] = mapped_column(_enum(Severity, "severity"), nullable=False)
    glosa_type: Mapped[GlosaType] = mapped_column(_enum(GlosaType, "glosa_type"), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    suggested_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    status: Mapped[FindingStatus] = mapped_column(_enum(FindingStatus, "finding_status"), nullable=False)
    decided_by: Mapped[str | None] = mapped_column(String(128))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()

    account: Mapped[Account] = relationship(back_populates="findings")
    item: Mapped[AccountItem | None] = relationship()


class Glosa(Base):
    __tablename__ = "glosas"
    __table_args__ = (
        Index(
            "uq_glosas_finding",
            "finding_id",
            unique=True,
            postgresql_where=text("finding_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account_items.id", ondelete="CASCADE"))
    finding_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("findings.id"))
    origin: Mapped[GlosaOrigin] = mapped_column(_enum(GlosaOrigin, "glosa_origin"), nullable=False)
    glosa_type: Mapped[GlosaType] = mapped_column(_enum(GlosaType, "glosa_type"), nullable=False)
    rule_code: Mapped[str | None] = mapped_column(String(64))
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[GlosaStatus] = mapped_column(
        _enum(GlosaStatus, "glosa_status"), default=GlosaStatus.NOTIFIED, nullable=False
    )
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = _created_at()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    account: Mapped[Account] = relationship(back_populates="glosas")
    item: Mapped[AccountItem | None] = relationship()
    contestations: Mapped[list[Contestation]] = relationship(
        back_populates="glosa", order_by="Contestation.created_at"
    )

    @property
    def item_code(self) -> str | None:
        return self.item.code if self.item else None

    @property
    def item_description(self) -> str | None:
        return self.item.description if self.item else None


class Contestation(Base):
    __tablename__ = "contestations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    glosa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("glosas.id", ondelete="CASCADE"), index=True)
    argument: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = _created_at()
    reply: Mapped[str | None] = mapped_column(Text)
    decision: Mapped[ContestationDecision | None] = mapped_column(
        _enum(ContestationDecision, "contestation_decision")
    )
    replied_by: Mapped[str | None] = mapped_column(String(128))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    glosa: Mapped[Glosa] = relationship(back_populates="contestations")


class Attachment(Base):
    """Documento de suporte ou anexo de contestação, cifrado com AES-256-GCM em repouso."""

    __tablename__ = "attachments"

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    contestation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contestations.id"))
    kind: Mapped[AttachmentKind] = mapped_column(_enum(AttachmentKind, "attachment_kind"), nullable=False)
    filename: Mapped[str] = mapped_column(String(200), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    data_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = _created_at()


class AccountEvent(Base):
    """Marco de tempo da conta (RF19)."""

    __tablename__ = "account_events"
    __table_args__ = (UniqueConstraint("account_id", "milestone"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    milestone: Mapped[Milestone] = mapped_column(_enum(Milestone, "milestone"), nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = _uuid_pk()
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    event: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _created_at()
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("account_id", "kind"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _created_at()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Job(Base):
    """Fila persistente no próprio PostgreSQL (outbox transacional + SKIP LOCKED)."""

    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_ready", "run_after", postgresql_where=text("status IN ('PENDING', 'RUNNING')")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[JobKind] = mapped_column(_enum(JobKind, "job_kind"), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    dedup_key: Mapped[str | None] = mapped_column(String(128), unique=True)
    status: Mapped[JobStatus] = mapped_column(
        _enum(JobStatus, "job_status"), default=JobStatus.PENDING, nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AuditLogEntry(Base):
    """Trilha de auditoria encadeada por hash; UPDATE/DELETE bloqueados por trigger (RNF06)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_roles: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)


class XmlConference(Base):
    __tablename__ = "xml_conferences"

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    xml_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[XmlConferenceResult] = mapped_column(
        _enum(XmlConferenceResult, "xml_conference_result"), nullable=False
    )
    divergences: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _created_at()


class Baseline(Base):
    """Linha de base do processo manual para comparação (RF21)."""

    __tablename__ = "baselines"

    metric: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    source: Mapped[str] = mapped_column(String(200), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class DrugCatalogEntry(Base):
    """Catálogo farmacológico de referência para a IA (S2-IA), carregado pelo seed.

    Genérico: qualquer especialidade entra só com dados novos. ``expected_phases`` vazio quer dizer
    "qualquer fase"; ``combination_allowed`` dispensa o alerta de redundância (terapia combinada).
    """

    __tablename__ = "drug_catalog"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    active_ingredient: Mapped[str] = mapped_column(String(120), nullable=False)
    therapeutic_class: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    equivalence_group: Mapped[str | None] = mapped_column(String(80), index=True)
    reference_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    route: Mapped[str | None] = mapped_column(String(20))
    expected_phases: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    combination_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class SectorPhase(Base):
    """Setor do hospital → tipo de setor para inferir a fase da cirurgia (dado, não código)."""

    __tablename__ = "sector_phases"

    pattern: Mapped[str] = mapped_column(String(80), primary_key=True)  # normalizado, sem acento
    kind: Mapped[SectorKind] = mapped_column(_enum(SectorKind, "sector_kind"), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
