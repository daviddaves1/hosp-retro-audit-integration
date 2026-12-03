"""Vocabulário do domínio de auditoria retrospectiva."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    HOSPITAL = "HOSPITAL"  # sistema do prestador (cliente OAuth2 por hospital)
    AUDITOR = "AUDITOR"  # auditor da operadora
    GESTOR = "GESTOR"  # gestor de auditoria da operadora
    OPERADORA = "OPERADORA"  # integração do sistema da operadora (SGU)


class AccountStatus(StrEnum):
    RECEIVED = "RECEIVED"  # recebida, aguardando pré-auditoria
    REJECTED = "REJECTED"  # rejeitada na validação de negócio
    PENDING_REVIEW = "PENDING_REVIEW"  # há ocorrências não fatais aguardando o auditor
    AWAITING_PROVIDER = "AWAITING_PROVIDER"  # glosas notificadas, aguardando o hospital
    CONTESTED = "CONTESTED"  # há glosa contestada aguardando resposta do auditor
    FINALIZED = "FINALIZED"  # resultado consolidado; hospital pode gerar o XML
    XML_CONFERRED = "XML_CONFERRED"  # XML recebido bate com o resultado da auditoria
    XML_DIVERGENT = "XML_DIVERGENT"  # XML recebido diverge do resultado
    PAID = "PAID"


class ItemCategory(StrEnum):
    HONORARIO = "HONORARIO"
    OPME = "OPME"
    TAXA = "TAXA"
    DIARIA = "DIARIA"
    MATERIAL = "MATERIAL"
    MEDICAMENTO = "MEDICAMENTO"
    PROCEDIMENTO = "PROCEDIMENTO"


class Severity(StrEnum):
    FATAL = "FATAL"  # glosa automática, sem exceção (RN02)
    NON_FATAL = "NON_FATAL"  # sinaliza para o auditor decidir (RN03)


class GlosaType(StrEnum):
    ADMINISTRATIVA = "ADMINISTRATIVA"
    ASSISTENCIAL = "ASSISTENCIAL"


class RuleScope(StrEnum):
    NATIONAL = "NATIONAL"
    OPERATOR = "OPERATOR"
    CONTRACT = "CONTRACT"


class RulePrecedence(StrEnum):
    """Define, por contrato, qual regra vale quando a local e a nacional divergem (RN04)."""

    OPERATOR_FIRST = "OPERATOR_FIRST"
    NATIONAL_FIRST = "NATIONAL_FIRST"


class FindingSource(StrEnum):
    RULE = "RULE"
    AI = "AI"


class FindingStatus(StrEnum):
    OPEN = "OPEN"
    AUTO_APPLIED = "AUTO_APPLIED"
    CONFIRMED = "CONFIRMED"
    DISMISSED = "DISMISSED"


class GlosaOrigin(StrEnum):
    AUTO_FATAL = "AUTO_FATAL"
    AUDITOR_CONFIRMED = "AUDITOR_CONFIRMED"
    AUDITOR_MANUAL = "AUDITOR_MANUAL"


class GlosaStatus(StrEnum):
    NOTIFIED = "NOTIFIED"
    ACCEPTED = "ACCEPTED"
    CONTESTED = "CONTESTED"
    MAINTAINED = "MAINTAINED"
    REVERSED = "REVERSED"

    @property
    def is_resolved(self) -> bool:
        return self in (GlosaStatus.ACCEPTED, GlosaStatus.MAINTAINED, GlosaStatus.REVERSED)

    @property
    def is_effective(self) -> bool:
        """Glosa que reduz o valor pago no resultado final."""
        return self in (GlosaStatus.ACCEPTED, GlosaStatus.MAINTAINED)


class ClinicalPhase(StrEnum):
    """Fase da cirurgia em que o item foi usado (pré, intra ou pós-operatório)."""

    PRE_OP = "PRE_OP"
    INTRA_OP = "INTRA_OP"
    POST_OP = "POST_OP"


class SectorKind(StrEnum):
    """Tipo de setor para inferir a fase: no cirúrgico é intraoperatório; na internação/UTI, a
    data em relação ao procedimento principal separa o pré do pós."""

    SURGICAL = "SURGICAL"
    WARD = "WARD"


class Milestone(StrEnum):
    """Marcos de tempo do RF19, usados para medir o tempo de faturamento."""

    ACCOUNT_CLOSED = "ACCOUNT_CLOSED"
    RECEIVED = "RECEIVED"
    PRE_AUDIT_DONE = "PRE_AUDIT_DONE"
    REVIEW_STARTED = "REVIEW_STARTED"
    REVIEW_DONE = "REVIEW_DONE"
    FINALIZED = "FINALIZED"
    XML_RECEIVED = "XML_RECEIVED"
    PAID = "PAID"


class JobStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    DEAD = "DEAD"


class JobKind(StrEnum):
    PRE_AUDIT = "PRE_AUDIT"
    DELIVER_NOTIFICATION = "DELIVER_NOTIFICATION"
    DEADLINE_SCAN = "DEADLINE_SCAN"


class AttachmentKind(StrEnum):
    SUPPORT_DOCUMENT = "SUPPORT_DOCUMENT"
    CONTESTATION = "CONTESTATION"


class ContestationDecision(StrEnum):
    MAINTAIN = "MAINTAIN"
    REVERSE = "REVERSE"


class XmlConferenceResult(StrEnum):
    OK = "OK"
    DIVERGENT = "DIVERGENT"
