"""Apoio de IA explicável (RF09 / RNF11).

Detector estatístico de quantidades atípicas: compara a quantidade de cada material/medicamento com
o histórico de contas já finalizadas do MESMO procedimento principal. Não usa modelo externo (nenhum
dado sai da plataforma), toda sugestão traz a evidência numérica e nunca vira glosa sem o auditor.

É uma porta (``AnomalyDetector``): um modelo mais sofisticado pode substituí-la mantendo o contrato
de "sugestão explicável + decisão humana".
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hospaudit.config import get_settings
from hospaudit.domain.enums import AccountStatus, ItemCategory
from hospaudit.domain.models import Account, AccountItem
from hospaudit.rules_engine.kinds import EvaluationContext, Hit, money

AI_RULE_CODE = "AI_QUANTITY_OUTLIER"
_HISTORY_STATUSES = (
    AccountStatus.FINALIZED,
    AccountStatus.XML_CONFERRED,
    AccountStatus.XML_DIVERGENT,
    AccountStatus.PAID,
)


class AnomalyDetector(Protocol):
    def suggest(self, session: Session, ctx: EvaluationContext) -> list[Hit]: ...


@dataclass
class QuantityOutlierDetector:
    min_samples: int
    factor: float

    @classmethod
    def from_settings(cls) -> QuantityOutlierDetector:
        s = get_settings()
        return cls(min_samples=s.anomaly_min_samples, factor=s.anomaly_factor)

    def _history(self, session: Session, procedure: str, code: str, exclude: object) -> list[float]:
        per_account = (
            select(func.sum(AccountItem.quantity).label("qty"))
            .join(Account, Account.id == AccountItem.account_id)
            .where(
                Account.main_procedure_code == procedure,
                Account.status.in_(_HISTORY_STATUSES),
                Account.id != exclude,
                AccountItem.code == code,
            )
            .group_by(Account.id)
        )
        return [float(q) for q in session.scalars(per_account).all()]

    def suggest(self, session: Session, ctx: EvaluationContext) -> list[Hit]:
        totals: dict[str, Decimal] = {}
        last_item: dict[str, AccountItem] = {}
        for item in ctx.items:
            if item.category in (ItemCategory.MATERIAL, ItemCategory.MEDICAMENTO):
                totals[item.code] = totals.get(item.code, Decimal("0")) + item.quantity
                last_item[item.code] = item
        hits: list[Hit] = []
        for code, qty in totals.items():
            history = self._history(session, ctx.account.main_procedure_code, code, ctx.account.id)
            if len(history) < self.min_samples:
                continue
            p95 = statistics.quantiles(history, n=20, method="inclusive")[-1]
            median = statistics.median(history)
            threshold = max(p95 * self.factor, median)
            if float(qty) <= threshold:
                continue
            item = last_item[code]
            excess = qty - Decimal(str(round(p95, 4)))
            hits.append(
                Hit(
                    f"Sugestão da IA: {qty} unidade(s) de {code} ({item.description}) está acima do usual "
                    f"para o procedimento {ctx.account.main_procedure_code} (mediana {median:g}, "
                    f"percentil 95 {p95:g}, em {len(history)} contas). Confirme pela evolução clínica.",
                    money(min(excess * item.unit_price, item.total)),
                    item,
                    {
                        "samples": len(history),
                        "median": median,
                        "p95": p95,
                        "factor": self.factor,
                        "account_quantity": str(qty),
                    },
                )
            )
        return hits
