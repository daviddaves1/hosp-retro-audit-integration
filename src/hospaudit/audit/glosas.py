"""Criação de glosas com limite: a soma glosada nunca passa do valor cobrado."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from hospaudit.audit.workflow import glosa_total_for_item, main_total_glosa
from hospaudit.domain.enums import GlosaOrigin, GlosaStatus, GlosaType
from hospaudit.domain.models import Account, AccountItem, Glosa
from hospaudit.security import audit_trail
from hospaudit.security.auth import Principal


def available_amount(session: Session, account: Account, item: AccountItem | None) -> Decimal:
    """Saldo glosável.

    - Honorários pagos à parte: limitados ao próprio item.
    - Itens do total geral: limitados ao saldo do item E ao saldo do total geral (que também
      absorve glosas da conta inteira, como guia vencida).
    - Glosa da conta inteira: limitada ao saldo do total geral.
    """
    main_left = account.total_billed - main_total_glosa(session, account.id)
    if item is None:
        return main_left
    item_left = item.total - glosa_total_for_item(session, item.id)
    if not item.counts_in_total:
        return item_left
    return min(item_left, main_left)


def create_glosa(
    session: Session,
    *,
    account: Account,
    item: AccountItem | None,
    amount: Decimal,
    glosa_type: GlosaType,
    reason: str,
    origin: GlosaOrigin,
    created_by: str,
    rule_code: str | None = None,
    finding_id: object | None = None,
    principal: Principal | None = None,
) -> Glosa | None:
    capped = min(amount, available_amount(session, account, item))
    if capped <= 0:
        return None
    glosa = Glosa(
        account=account,
        item_id=item.id if item else None,
        finding_id=finding_id,
        origin=origin,
        glosa_type=glosa_type,
        rule_code=rule_code,
        amount=capped,
        reason=reason,
        status=GlosaStatus.NOTIFIED,
        created_by=created_by,
    )
    session.add(glosa)
    session.flush()
    audit_trail.record(
        session,
        action="GLOSA_CREATED",
        entity_type="glosa",
        entity_id=glosa.id,
        details={
            "account_id": str(account.id),
            "item_seq": item.seq if item else None,
            "amount": str(capped),
            "requested_amount": str(amount),
            "type": glosa_type.value,
            "origin": origin.value,
            "rule_code": rule_code,
        },
        principal=principal,
    )
    return glosa
