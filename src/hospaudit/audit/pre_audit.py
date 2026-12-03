"""Pré-auditoria automática executada pelo worker logo após a recepção da conta (RF04–RF09)."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from hospaudit.audit.glosas import create_glosa
from hospaudit.audit.workflow import mark, notify, transition
from hospaudit.config import get_settings
from hospaudit.domain.clock import local_date
from hospaudit.domain.enums import (
    AccountStatus,
    FindingSource,
    FindingStatus,
    GlosaOrigin,
    GlosaType,
    Milestone,
    Severity,
)
from hospaudit.domain.models import Account, Authorization, BeneficiaryCard, Contract, Finding
from hospaudit.rules_engine.anomaly import AI_RULE_CODE, AnomalyDetector, CompositeAnomalyDetector
from hospaudit.rules_engine.clinical_phase import assign_clinical_phases
from hospaudit.rules_engine.engine import RuleHit, applicable_rules, evaluate
from hospaudit.rules_engine.kinds import EvaluationContext, Hit
from hospaudit.security import audit_trail

logger = logging.getLogger(__name__)
SYSTEM = audit_trail.SYSTEM_ACTOR


def _link_authorization(session: Session, account: Account) -> Authorization | None:
    auth = session.scalar(
        select(Authorization).where(
            Authorization.hospital_id == account.hospital_id,
            Authorization.guide_number == account.guide_number,
        )
    )
    if auth is not None and auth.card_hash != account.card_hash:
        # Guia existe mas é de outro beneficiário: não vincula (tratado como item sem autorização).
        logger.warning("guia %s não pertence à carteirinha da conta %s", account.guide_number, account.id)
        return None
    return auth


def _resolve_contract(session: Session, account: Account, auth: Authorization | None) -> Contract | None:
    if auth is not None and auth.contract_id is not None:
        return session.get(Contract, auth.contract_id)
    card = session.get(BeneficiaryCard, account.card_hash)
    return card.contract if card else None


def run_pre_audit(session: Session, account_id: uuid.UUID, detector: AnomalyDetector | None = None) -> None:
    """Pré-audita a conta: vincula guia e contrato, aplica regras e IA e encaminha o resultado."""
    account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
    if account is None:
        logger.warning("pré-auditoria: conta %s não existe mais", account_id)
        return
    if account.status is not AccountStatus.RECEIVED:
        return  # idempotente: job reprocessado após já ter concluído

    auth, contract = _link_guide_and_contract(session, account)
    items = list(account.items)
    assign_clinical_phases(session, account, items)  # fase da cirurgia, quando não veio na conta
    ctx = EvaluationContext(account=account, items=items, authorization=auth)
    rules = applicable_rules(session, contract, local_date(account.closed_at))
    rule_hits = evaluate(ctx, rules)
    ai_hits = (detector or CompositeAnomalyDetector.from_settings()).suggest(session, ctx)

    fatal, open_from_rules = _record_rule_findings(session, account, rule_hits)
    open_count = open_from_rules + _record_ai_findings(session, account, ai_hits)
    session.flush()

    mark(session, account, Milestone.PRE_AUDIT_DONE, actor=SYSTEM)
    audit_trail.record(
        session,
        action="PRE_AUDIT_COMPLETED",
        entity_type="account",
        entity_id=account.id,
        details={
            "rules_applied": [f"{r.code}@v{r.version}:{r.scope.value}" for r in rules],
            "contract": contract.code if contract else None,
            "authorization_linked": auth is not None,
            "fatal_findings": fatal,
            "open_findings": open_count,
            "ai_suggestions": len(ai_hits),
        },
    )
    _route_after_pre_audit(session, account, has_open_findings=open_count > 0)


def _link_guide_and_contract(
    session: Session, account: Account
) -> tuple[Authorization | None, Contract | None]:
    """RF04/RF05: vincula a guia autorizada e o contrato e calcula o prazo de pagamento."""
    auth = _link_authorization(session, account)
    contract = _resolve_contract(session, account, auth)
    account.authorization_id = auth.id if auth else None
    account.contract_id = contract.id if contract else None
    deadline_days = (
        contract.payment_deadline_days if contract else get_settings().default_payment_deadline_days
    )
    account.payment_deadline = local_date(account.closed_at) + timedelta(days=deadline_days)
    return auth, contract


def _record_rule_findings(session: Session, account: Account, rule_hits: list[RuleHit]) -> tuple[int, int]:
    """Grava uma ocorrência por regra disparada; regra FATAL vira glosa automática (RF07).

    Retorna (quantidade de fatais, quantidade de ocorrências abertas para o auditor).
    """
    fatal = open_count = 0
    for rh in rule_hits:
        is_fatal = rh.rule.severity is Severity.FATAL
        finding = Finding(
            account=account,
            item_id=rh.hit.item.id if rh.hit.item else None,
            rule_id=rh.rule.id,
            rule_code=rh.rule.code,
            rule_version=rh.rule.version,
            source=FindingSource.RULE,
            severity=rh.rule.severity,
            glosa_type=rh.rule.glosa_type,
            message=rh.hit.message,
            evidence=rh.hit.evidence,
            suggested_amount=rh.hit.amount,
            status=FindingStatus.AUTO_APPLIED if is_fatal else FindingStatus.OPEN,
            decided_by=SYSTEM if is_fatal else None,
        )
        session.add(finding)
        session.flush()
        if is_fatal:
            fatal += 1
            _apply_fatal_glosa(session, account, rh, finding)
        else:
            open_count += 1
    return fatal, open_count


def _apply_fatal_glosa(session: Session, account: Account, rh: RuleHit, finding: Finding) -> None:
    glosa = create_glosa(
        session,
        account=account,
        item=rh.hit.item,
        amount=rh.hit.amount,
        glosa_type=rh.rule.glosa_type,
        reason=f"[{rh.rule.code} v{rh.rule.version}] {rh.hit.message}",
        origin=GlosaOrigin.AUTO_FATAL,
        created_by=SYSTEM,
        rule_code=rh.rule.code,
        finding_id=finding.id,
    )
    if glosa is None:
        finding.decision_note = "Item já glosado integralmente por outra regra."


def _record_ai_findings(session: Session, account: Account, ai_hits: list[Hit]) -> int:
    """RF09/RNF11: sugestões da IA entram sempre abertas, para validação humana."""
    for hit in ai_hits:
        session.add(
            Finding(
                account=account,
                item_id=hit.item.id if hit.item else None,
                rule_code=hit.code or AI_RULE_CODE,
                source=FindingSource.AI,
                severity=Severity.NON_FATAL,
                glosa_type=GlosaType.ASSISTENCIAL,
                message=hit.message,
                evidence=hit.evidence,
                suggested_amount=hit.amount,
                status=FindingStatus.OPEN,
            )
        )
    return len(ai_hits)


def _route_after_pre_audit(session: Session, account: Account, *, has_open_findings: bool) -> None:
    """Com ocorrência aberta → fila do auditor; só glosas fatais → hospital; nada → finalizada."""
    if has_open_findings:
        transition(session, account, AccountStatus.PENDING_REVIEW)
    elif account.glosas:
        transition(session, account, AccountStatus.AWAITING_PROVIDER)
        mark(session, account, Milestone.REVIEW_DONE, actor=SYSTEM)
        notify(session, account, "GLOSAS_NOTIFIED")
    else:
        transition(session, account, AccountStatus.FINALIZED)
        mark(session, account, Milestone.REVIEW_DONE, actor=SYSTEM)
        mark(session, account, Milestone.FINALIZED, actor=SYSTEM)
        notify(session, account, "ACCOUNT_FINALIZED")
