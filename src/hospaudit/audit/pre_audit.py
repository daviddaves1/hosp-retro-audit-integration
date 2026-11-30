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
from hospaudit.rules_engine.anomaly import AI_RULE_CODE, AnomalyDetector, QuantityOutlierDetector
from hospaudit.rules_engine.engine import applicable_rules, evaluate
from hospaudit.rules_engine.kinds import EvaluationContext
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
    account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
    if account is None:
        logger.warning("pré-auditoria: conta %s não existe mais", account_id)
        return
    if account.status is not AccountStatus.RECEIVED:
        return  # idempotente: job reprocessado após já ter concluído

    auth = _link_authorization(session, account)
    contract = _resolve_contract(session, account, auth)
    account.authorization_id = auth.id if auth else None
    account.contract_id = contract.id if contract else None
    deadline_days = (
        contract.payment_deadline_days if contract else get_settings().default_payment_deadline_days
    )
    account.payment_deadline = local_date(account.closed_at) + timedelta(days=deadline_days)

    ctx = EvaluationContext(account=account, items=list(account.items), authorization=auth)
    rules = applicable_rules(session, contract, local_date(account.closed_at))
    rule_hits = evaluate(ctx, rules)
    ai_hits = (detector or QuantityOutlierDetector.from_settings()).suggest(session, ctx)

    fatal = open_count = 0
    for rh in rule_hits:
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
            status=FindingStatus.AUTO_APPLIED if rh.rule.severity is Severity.FATAL else FindingStatus.OPEN,
            decided_by=SYSTEM if rh.rule.severity is Severity.FATAL else None,
        )
        session.add(finding)
        session.flush()
        if rh.rule.severity is Severity.FATAL:
            fatal += 1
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
        else:
            open_count += 1

    for hit in ai_hits:
        session.add(
            Finding(
                account=account,
                item_id=hit.item.id if hit.item else None,
                rule_code=AI_RULE_CODE,
                source=FindingSource.AI,
                severity=Severity.NON_FATAL,
                glosa_type=GlosaType.ASSISTENCIAL,
                message=hit.message,
                evidence=hit.evidence,
                suggested_amount=hit.amount,
                status=FindingStatus.OPEN,
            )
        )
        open_count += 1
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

    if open_count:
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
