"""Operações transversais do fluxo da conta: transição de estado, marcos de tempo e notificações."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from hospaudit.domain.enums import AccountStatus, GlosaStatus, JobKind, Milestone
from hospaudit.domain.models import Account, AccountEvent, AccountItem, Glosa, Notification
from hospaudit.domain.state import ensure_transition
from hospaudit.queue.jobs import enqueue
from hospaudit.security import audit_trail
from hospaudit.security.auth import Principal


def transition(
    session: Session,
    account: Account,
    target: AccountStatus,
    *,
    principal: Principal | None = None,
    **details: object,
) -> None:
    ensure_transition(account.status, target)
    previous = account.status
    account.status = target
    audit_trail.record(
        session,
        action="ACCOUNT_STATUS_CHANGED",
        entity_type="account",
        entity_id=account.id,
        details={"from": previous.value, "to": target.value, **details},
        principal=principal,
    )


def mark(
    session: Session, account: Account, milestone: Milestone, *, actor: str, at: datetime | None = None
) -> None:
    """Registra o marco uma única vez (o primeiro vale para medir o tempo de faturamento)."""
    stmt = (
        insert(AccountEvent)
        .values(account_id=account.id, milestone=milestone, at=at or datetime.now(UTC), actor=actor)
        .on_conflict_do_nothing(index_elements=[AccountEvent.account_id, AccountEvent.milestone])
    )
    session.execute(stmt)


def notify(session: Session, account: Account, event: str) -> Notification:
    """Cria a notificação para o hospital e agenda a entrega por webhook (se configurado).

    O conteúdo é mínimo e não leva dado pessoal: o hospital consulta os detalhes pela API autenticada.
    """
    payload = {
        "event": event,
        "account_id": str(account.id),
        "external_id": account.external_id,
        "status": account.status.value,
        "at": datetime.now(UTC).isoformat(),
    }
    notification = Notification(
        hospital_id=account.hospital_id, account_id=account.id, event=event, payload=payload
    )
    session.add(notification)
    session.flush()
    if account.hospital.webhook_url:
        enqueue(
            session,
            JobKind.DELIVER_NOTIFICATION,
            {"notification_id": str(notification.id)},
            dedup_key=f"notify:{notification.id}",
        )
    return notification


def glosa_total_for_item(session: Session, item_id: object, *, exclude_reversed: bool = True) -> Decimal:
    stmt = select(func.coalesce(func.sum(Glosa.amount), 0)).where(Glosa.item_id == item_id)
    if exclude_reversed:
        stmt = stmt.where(Glosa.status != GlosaStatus.REVERSED)
    return Decimal(session.scalar(stmt) or 0)


def main_total_glosa(session: Session, account_id: object) -> Decimal:
    """Glosas (não revertidas) que reduzem o total geral: itens que compõem o total + glosas da conta."""
    stmt = (
        select(func.coalesce(func.sum(Glosa.amount), 0))
        .outerjoin(AccountItem, AccountItem.id == Glosa.item_id)
        .where(
            Glosa.account_id == account_id,
            Glosa.status != GlosaStatus.REVERSED,
            (Glosa.item_id.is_(None)) | (AccountItem.counts_in_total.is_(True)),
        )
    )
    return Decimal(session.scalar(stmt) or 0)


def finalize_if_resolved(session: Session, account: Account, *, principal: Principal | None) -> bool:
    """RN06: a conta fecha quando todas as glosas estão aceitas, mantidas ou revertidas."""
    statuses = [g.status for g in account.glosas]
    if any(s is GlosaStatus.CONTESTED for s in statuses):
        if account.status is not AccountStatus.CONTESTED:
            transition(session, account, AccountStatus.CONTESTED, principal=principal)
        return False
    if all(s.is_resolved for s in statuses):
        transition(session, account, AccountStatus.FINALIZED, principal=principal)
        mark(
            session,
            account,
            Milestone.FINALIZED,
            actor=principal.actor if principal else audit_trail.SYSTEM_ACTOR,
        )
        notify(session, account, "ACCOUNT_FINALIZED")
        return True
    if account.status is AccountStatus.CONTESTED:
        transition(session, account, AccountStatus.AWAITING_PROVIDER, principal=principal)
    return False
