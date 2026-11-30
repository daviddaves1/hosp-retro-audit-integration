"""Alerta de contas próximas da data limite de pagamento (RN08 / RF22: "o pagamento não atrasa")."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from hospaudit.config import get_settings
from hospaudit.domain.clock import local_date
from hospaudit.domain.enums import AccountStatus
from hospaudit.domain.models import Account, Alert

OPEN_STATUSES = (
    AccountStatus.RECEIVED,
    AccountStatus.PENDING_REVIEW,
    AccountStatus.AWAITING_PROVIDER,
    AccountStatus.CONTESTED,
)
KIND = "DEADLINE_NEAR"


def scan(session: Session, today: date | None = None) -> int:
    today = today or local_date(datetime.now(UTC))
    limit = today + timedelta(days=get_settings().deadline_alert_days)
    accounts = session.scalars(
        select(Account).where(
            Account.status.in_(OPEN_STATUSES),
            Account.payment_deadline.is_not(None),
            Account.payment_deadline <= limit,
        )
    ).all()
    created = 0
    for account in accounts:
        if account.payment_deadline is None:  # garantido pelo filtro; deixa o mypy satisfeito
            continue
        days = (account.payment_deadline - today).days
        when = "vencido" if days < 0 else f"vence em {days} dia(s)"
        stmt = (
            insert(Alert)
            .values(
                account_id=account.id,
                kind=KIND,
                message=f"Conta {account.external_id} ({account.status.value}): prazo de pagamento {when} "
                f"({account.payment_deadline:%d/%m/%Y})",
            )
            .on_conflict_do_nothing(index_elements=[Alert.account_id, Alert.kind])
            .returning(Alert.id)
        )
        if session.execute(stmt).scalar_one_or_none() is not None:
            created += 1
    # Resolve alertas de contas que já saíram da fase de auditoria.
    session.execute(
        update(Alert)
        .where(
            Alert.resolved_at.is_(None),
            Alert.account_id.in_(select(Account.id).where(Account.status.not_in(OPEN_STATUSES))),
        )
        .values(resolved_at=datetime.now(UTC))
        .execution_options(synchronize_session=False)
    )
    return created
