"""Indicadores do projeto (RF19–RF21): glosa por tipo, tempo de faturamento e comparação com o manual."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, aliased

from hospaudit.domain.clock import LOCAL_TZ as TZ
from hospaudit.domain.enums import AccountStatus, FindingSource, FindingStatus, GlosaStatus, Milestone
from hospaudit.domain.models import Account, AccountEvent, Baseline, Finding, Glosa

EFFECTIVE = (GlosaStatus.ACCEPTED, GlosaStatus.MAINTAINED)

# Métricas comparáveis com a linha de base do processo manual.
METRICS = {
    "glosa_rate_pct": "Taxa de glosa efetiva (% do valor cobrado)",
    "avg_days_closing_to_payment": "Tempo médio do fechamento da conta ao pagamento (dias)",
    "avg_days_closing_to_finalized": "Tempo médio do fechamento ao resultado da auditoria (dias)",
}


def _period(start: date, end: date) -> tuple[datetime, datetime]:
    return datetime.combine(start, time.min, TZ), datetime.combine(end + timedelta(days=1), time.min, TZ)


def _avg_days_between(
    session: Session, a: Milestone, b: Milestone, start: datetime, end: datetime
) -> float | None:
    ea, eb = aliased(AccountEvent), aliased(AccountEvent)
    seconds = session.scalar(
        select(func.avg(func.extract("epoch", eb.at - ea.at)))
        .select_from(ea)
        .join(eb, and_(eb.account_id == ea.account_id, eb.milestone == b))
        .join(Account, Account.id == ea.account_id)
        .where(ea.milestone == a, Account.created_at >= start, Account.created_at < end)
    )
    return seconds_to_days(seconds)


def seconds_to_days(seconds: Any) -> float | None:
    """Segundos em dias, com 6 casas (~0,1 s): com 2 casas, etapas de minutos viravam "0 dias"."""
    return round(float(seconds) / 86400, 6) if seconds is not None else None


def summary(session: Session, start: date, end: date) -> dict[str, Any]:
    p_start, p_end = _period(start, end)
    in_period = and_(Account.created_at >= p_start, Account.created_at < p_end)

    received = session.execute(
        select(func.count(), func.coalesce(func.sum(Account.total_billed), 0)).where(
            in_period, Account.status != AccountStatus.REJECTED
        )
    ).one()
    rejected = session.scalar(select(func.count()).where(in_period, Account.status == AccountStatus.REJECTED))
    by_status = dict(
        session.execute(select(Account.status, func.count()).where(in_period).group_by(Account.status)).all()
    )
    glosa_rows = session.execute(
        select(Glosa.glosa_type, func.count(), func.coalesce(func.sum(Glosa.amount), 0))
        .join(Account, Account.id == Glosa.account_id)
        .where(in_period, Glosa.status.in_(EFFECTIVE))
        .group_by(Glosa.glosa_type)
    ).all()
    reversed_total = session.scalar(
        select(func.coalesce(func.sum(Glosa.amount), 0))
        .join(Account, Account.id == Glosa.account_id)
        .where(in_period, Glosa.status == GlosaStatus.REVERSED)
    )
    top_rules = session.execute(
        select(Glosa.rule_code, func.count(), func.sum(Glosa.amount))
        .join(Account, Account.id == Glosa.account_id)
        .where(in_period, Glosa.status.in_(EFFECTIVE), Glosa.rule_code.is_not(None))
        .group_by(Glosa.rule_code)
        .order_by(func.sum(Glosa.amount).desc())
        .limit(10)
    ).all()
    per_auditor = session.execute(
        select(Finding.decided_by, func.count())
        .join(Account, Account.id == Finding.account_id)
        .where(in_period, Finding.status.in_((FindingStatus.CONFIRMED, FindingStatus.DISMISSED)))
        .group_by(Finding.decided_by)
        .order_by(func.count().desc())
    ).all()
    ai_rows = dict(
        session.execute(
            select(Finding.status, func.count())
            .join(Account, Account.id == Finding.account_id)
            # Pela origem, não pelo código da regra: um detector novo de IA entra sem mudar aqui.
            .where(in_period, Finding.source == FindingSource.AI)
            .group_by(Finding.status)
        ).all()
    )

    billed = Decimal(received[1])
    glosa_total = sum((Decimal(r[2]) for r in glosa_rows), Decimal("0"))
    return {
        "period": {"from": start.isoformat(), "to": end.isoformat()},
        "accounts": {
            "received": received[0],
            "rejected_on_ingestion": rejected,
            "by_status": {k.value: v for k, v in by_status.items()},
        },
        "billing": {
            "total_billed": str(billed),
            "total_glosa_effective": str(glosa_total),
            "glosa_rate_pct": float(round(glosa_total / billed * 100, 2)) if billed else None,
            "glosa_reversed_after_contestation": str(Decimal(reversed_total or 0)),
            "by_type": {t.value: {"count": c, "amount": str(Decimal(a))} for t, c, a in glosa_rows},
        },
        "times_days": {
            "closing_to_finalized": _avg_days_between(
                session, Milestone.ACCOUNT_CLOSED, Milestone.FINALIZED, p_start, p_end
            ),
            "closing_to_payment": _avg_days_between(
                session, Milestone.ACCOUNT_CLOSED, Milestone.PAID, p_start, p_end
            ),
            "received_to_pre_audit": _avg_days_between(
                session, Milestone.RECEIVED, Milestone.PRE_AUDIT_DONE, p_start, p_end
            ),
            "review_duration": _avg_days_between(
                session, Milestone.REVIEW_STARTED, Milestone.REVIEW_DONE, p_start, p_end
            ),
        },
        "top_glosa_rules": [{"rule_code": r, "count": c, "amount": str(Decimal(a))} for r, c, a in top_rules],
        "decisions_per_auditor": [{"auditor": who, "decisions": n} for who, n in per_auditor],
        "ai_suggestions": {k.value: v for k, v in ai_rows.items()},
    }


def comparison(session: Session, start: date, end: date) -> list[dict[str, Any]]:
    current = summary(session, start, end)
    values = {
        "glosa_rate_pct": current["billing"]["glosa_rate_pct"],
        "avg_days_closing_to_payment": current["times_days"]["closing_to_payment"],
        "avg_days_closing_to_finalized": current["times_days"]["closing_to_finalized"],
    }
    baselines = {b.metric: b for b in session.scalars(select(Baseline)).all()}
    out = []
    for metric, label in METRICS.items():
        base = baselines.get(metric)
        now = values[metric]
        delta = round(now - float(base.value), 6) if base is not None and now is not None else None
        out.append(
            {
                "metric": metric,
                "label": label,
                "baseline": float(base.value) if base else None,
                "baseline_source": base.source if base else None,
                "current": now,
                "delta": delta,
            }
        )
    return out
