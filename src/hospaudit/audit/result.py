"""Cálculo do resultado consolidado da conta (RF17), usado também na conferência do XML (RF18)."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from hospaudit.audit.schemas import ConsolidatedResult, GlosaOut, ResultLine
from hospaudit.domain.models import Account

ZERO = Decimal("0.00")


def consolidate(account: Account) -> ConsolidatedResult:
    by_item: dict[object, Decimal] = defaultdict(lambda: ZERO)
    account_level = ZERO
    for g in account.glosas:
        if not g.status.is_effective:
            continue
        if g.item_id is None:
            account_level += g.amount
        else:
            by_item[g.item_id] += g.amount

    lines: list[ResultLine] = []
    main_billed = main_glosa = fees_billed = fees_glosa = ZERO
    for item in account.items:
        glosa = min(by_item[item.id], item.total)
        lines.append(
            ResultLine(
                item_id=item.id,
                seq=item.seq,
                code=item.code,
                category=item.category,
                billed=item.total,
                glosa=glosa,
                approved=item.total - glosa,
                counts_in_total=item.counts_in_total,
            )
        )
        if item.counts_in_total:
            main_billed += item.total
            main_glosa += glosa
        else:
            fees_billed += item.total
            fees_glosa += glosa

    main_glosa = min(main_glosa + account_level, main_billed)
    return ConsolidatedResult(
        account_id=account.id,
        external_id=account.external_id,
        guide_number=account.guide_number,
        status=account.status,
        total_billed=main_billed,
        total_glosa=main_glosa,
        total_approved=main_billed - main_glosa,
        fees_billed=fees_billed,
        fees_glosa=fees_glosa,
        fees_approved=fees_billed - fees_glosa,
        account_level_glosa=account_level,
        lines=lines,
        glosas=[GlosaOut.model_validate(g) for g in account.glosas],
    )
