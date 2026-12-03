"""Apoio de IA explicável (RF09 / RNF11).

Detectores locais da pré-auditoria. Nenhum usa modelo externo (nenhum dado sai da plataforma), toda
sugestão traz a evidência numérica e o motivo legível, e nunca vira glosa sem o auditor (origin=AI).

- ``QuantityOutlierDetector`` (``AI_QUANTITY_OUTLIER``): quantidade acima do histórico de contas
  finalizadas do MESMO procedimento principal.
- ``TherapeuticRedundancyDetector`` (``AI_THERAPEUTIC_REDUNDANCY``): medicamentos diferentes da mesma
  classe terapêutica no mesmo dia e fase, quando bastava um. Usa o catálogo; dispensa histórico.
- ``CostEffectivenessDetector`` (``AI_COST_ALTERNATIVE``): item caro com equivalente mais barato no
  catálogo. Dispensa histórico; quando há, mostra o quanto a alternativa é usada no procedimento.

Tudo é genérico: as classes, equivalências e fases vêm do catálogo (dado). Nenhum ``if`` por
especialidade ou CID; outra área entra só com dados novos.

É uma porta (``AnomalyDetector``): um modelo mais sofisticado pode substituí-la mantendo o contrato
de "sugestão explicável + decisão humana".
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hospaudit.config import get_settings
from hospaudit.domain.enums import AccountStatus, ClinicalPhase, ItemCategory
from hospaudit.domain.models import Account, AccountItem
from hospaudit.rules_engine.drug_catalog import DrugCatalog, DrugInfo
from hospaudit.rules_engine.kinds import EvaluationContext, Hit, money

AI_RULE_CODE = "AI_QUANTITY_OUTLIER"
AI_REDUNDANCY_CODE = "AI_THERAPEUTIC_REDUNDANCY"
AI_COST_CODE = "AI_COST_ALTERNATIVE"

PHASE_LABEL = {
    ClinicalPhase.PRE_OP: "pré-operatória",
    ClinicalPhase.INTRA_OP: "intraoperatória",
    ClinicalPhase.POST_OP: "pós-operatória",
}
_HISTORY_STATUSES = (
    AccountStatus.FINALIZED,
    AccountStatus.XML_CONFERRED,
    AccountStatus.XML_DIVERGENT,
    AccountStatus.PAID,
)


class AnomalyDetector(Protocol):
    def suggest(self, session: Session, ctx: EvaluationContext) -> list[Hit]: ...


def brl(value: Decimal) -> str:
    """Valor em reais no formato brasileiro (R$ 4.350,00), para as mensagens ao auditor."""
    text = f"{money(value):,.2f}"
    return "R$ " + text.replace(",", "_").replace(".", ",").replace("_", ".")


def _item_evidence(item: AccountItem, drug: DrugInfo | None = None) -> dict[str, Any]:
    return {
        "seq": item.seq,
        "code": item.code,
        "description": item.description,
        "active_ingredient": drug.active_ingredient if drug else None,
        "performed_on": item.performed_on.isoformat(),
        "sector": item.sector,
        "clinical_phase": item.clinical_phase.value if item.clinical_phase else None,
        "quantity": str(item.quantity),
        "total": str(item.total),
    }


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
                    code=AI_RULE_CODE,
                )
            )
        return hits


# --- Redundância terapêutica ------------------------------------------------------------------
def _phase_buckets(items: Sequence[AccountItem]) -> list[tuple[ClinicalPhase | None, list[AccountItem]]]:
    """Separa por fase; item sem fase conhecida entra em todas (não dá para descartar a sobreposição)."""
    known = [p for p in ClinicalPhase if any(i.clinical_phase is p for i in items)]
    unknown = [i for i in items if i.clinical_phase is None]
    if not known:
        return [(None, list(items))]
    return [(p, [i for i in items if i.clinical_phase is p] + unknown) for p in known]


def find_redundancies(items: Sequence[AccountItem], catalog: DrugCatalog) -> list[Hit]:
    """Princípios ativos diferentes da mesma classe terapêutica no mesmo dia e fase.

    Mantém o princípio ativo de menor custo no grupo e sugere glosar cada item dos demais (valor do
    item). Mesmo princípio ativo em vias diferentes (troca IV → VO) não conta; classes marcadas como
    ``combination_allowed`` no catálogo (terapia combinada esperada) ficam de fora.
    """
    groups: dict[tuple[str, date], list[tuple[AccountItem, DrugInfo]]] = defaultdict(list)
    for item in items:
        drug = catalog.get(item.code) if item.category is ItemCategory.MEDICAMENTO else None
        if drug is not None and not drug.combination_allowed:
            groups[(drug.therapeutic_class, item.performed_on)].append((item, drug))

    hits: list[Hit] = []
    flagged: set[int] = set()
    for (klass, day), members in sorted(groups.items()):
        drug_of = {id(item): drug for item, drug in members}
        for phase, bucket in _phase_buckets([item for item, _ in members]):
            by_ingredient: dict[str, list[AccountItem]] = defaultdict(list)
            for item in bucket:
                by_ingredient[drug_of[id(item)].active_ingredient].append(item)
            if len(by_ingredient) < 2:
                continue
            kept = min(by_ingredient, key=lambda ing: (sum(i.total for i in by_ingredient[ing]), ing))
            kept_item = by_ingredient[kept][0]
            evidence_items = [_item_evidence(i, drug_of[id(i)]) for i in sorted(bucket, key=lambda i: i.seq)]
            where = f", na fase {PHASE_LABEL[phase]}" if phase else ""
            for ingredient, redundant in sorted(by_ingredient.items()):
                if ingredient == kept:
                    continue
                for item in redundant:
                    if id(item) in flagged:
                        continue
                    flagged.add(id(item))
                    hits.append(
                        Hit(
                            f"Sugestão da IA: {item.description} ({ingredient}) é da mesma classe "
                            f"terapêutica ({klass}) que {kept_item.description} ({kept}), cobrados no "
                            f"mesmo dia ({day:%d/%m/%Y}){where}. Normalmente basta um. Valor do item "
                            f"possivelmente redundante: {brl(item.total)}. Confirme na prescrição se "
                            "houve troca justificada ou terapia combinada.",
                            money(item.total),
                            item,
                            {
                                "therapeutic_class": klass,
                                "date": day.isoformat(),
                                "clinical_phase": phase.value if phase else None,
                                "kept_active_ingredient": kept,
                                "redundant_active_ingredient": ingredient,
                                "items": evidence_items,
                                "source": "catálogo farmacológico",
                            },
                            code=AI_REDUNDANCY_CODE,
                        )
                    )
    return hits


@dataclass
class TherapeuticRedundancyDetector:
    """Usa só o catálogo: funciona mesmo sem histórico de contas."""

    def suggest(self, session: Session, ctx: EvaluationContext) -> list[Hit]:
        codes = (i.code for i in ctx.items if i.category is ItemCategory.MEDICAMENTO)
        return find_redundancies(ctx.items, DrugCatalog.load(session, codes))


# --- Custo-efetividade --------------------------------------------------------------------------
_COST_CATEGORIES = (ItemCategory.MEDICAMENTO, ItemCategory.OPME, ItemCategory.MATERIAL)

# (contas do histórico com algum item do grupo, contas que usaram uma alternativa mais barata)
GroupUsage = Callable[[AccountItem, list[DrugInfo]], tuple[int, int]]


def find_cost_alternatives(
    items: Sequence[AccountItem],
    catalog: DrugCatalog,
    *,
    ratio: float,
    min_saving: Decimal,
    usage: GroupUsage | None = None,
    min_samples: int = 5,
) -> list[Hit]:
    """Item com preço unitário >= ``ratio`` × a alternativa mais barata do grupo de equivalência e
    economia potencial ((preço - alternativa) × quantidade) >= ``min_saving``.

    Sugere glosar a diferença (limitada ao total do item). O histórico (``usage``) só enriquece a
    evidência: a equivalência vem do catálogo e vale mesmo sem contas anteriores.
    """
    hits: list[Hit] = []
    for item in items:
        drug = catalog.get(item.code) if item.category in _COST_CATEGORIES else None
        if drug is None:
            continue
        priced = [(d.reference_price, d) for d in catalog.equivalents(drug) if d.reference_price is not None]
        if not priced:
            continue
        alt_price, cheapest = min(priced, key=lambda p: (p[0], p[1].code))
        if alt_price <= 0 or item.unit_price < alt_price * Decimal(str(ratio)):
            continue
        saving = money((item.unit_price - alt_price) * item.quantity)
        if saving < min_saving:
            continue
        cheaper = [d for price, d in priced if price < item.unit_price]
        history: dict[str, Any] = {"accounts": 0, "with_alternative": 0, "sufficient": False}
        usage_text = ""
        if usage is not None:
            total, with_alt = usage(item, cheaper)
            history = {"accounts": total, "with_alternative": with_alt, "sufficient": total >= min_samples}
            if total >= min_samples:
                share = round(100 * with_alt / total)
                usage_text = f", usada em {share}% das {total} contas anteriores deste procedimento"
        hits.append(
            Hit(
                f"Sugestão da IA: {item.description} ({brl(item.unit_price)} por unidade) tem "
                f"alternativa equivalente no catálogo, {cheapest.name} ({cheapest.active_ingredient}, "
                f"referência {brl(alt_price)}){usage_text}. Diferença potencial: {brl(saving)}. "
                "Verifique a justificativa clínica na evolução ou na prescrição.",
                min(saving, money(item.total)),
                item,
                {
                    "equivalence_group": drug.equivalence_group,
                    "item": _item_evidence(item, drug),
                    "unit_price": str(item.unit_price),
                    "alternative": {
                        "code": cheapest.code,
                        "name": cheapest.name,
                        "active_ingredient": cheapest.active_ingredient,
                        "reference_price": str(alt_price),
                    },
                    "price_ratio": round(float(item.unit_price / alt_price), 2),
                    "potential_saving": str(saving),
                    "thresholds": {"ratio": ratio, "min_saving": str(min_saving)},
                    "history": history,
                    "source": "catálogo farmacológico",
                },
                code=AI_COST_CODE,
            )
        )
    return hits


def _group_usage(session: Session, account: Account) -> GroupUsage:
    """Uso do grupo no histórico de contas finalizadas do mesmo procedimento principal."""

    def usage(item: AccountItem, cheaper: list[DrugInfo]) -> tuple[int, int]:
        codes = [item.code, *(d.code for d in cheaper)]
        rows = session.execute(
            select(AccountItem.account_id, AccountItem.code)
            .join(Account, Account.id == AccountItem.account_id)
            .where(
                Account.main_procedure_code == account.main_procedure_code,
                Account.status.in_(_HISTORY_STATUSES),
                Account.id != account.id,
                AccountItem.code.in_(codes),
            )
            .distinct()
        ).all()
        alternatives = {d.code for d in cheaper}
        accounts = {account_id for account_id, _ in rows}
        with_alt = {account_id for account_id, code in rows if code in alternatives}
        return len(accounts), len(with_alt)

    return usage


@dataclass
class CostEffectivenessDetector:
    ratio: float
    min_saving: Decimal
    min_samples: int

    @classmethod
    def from_settings(cls) -> CostEffectivenessDetector:
        s = get_settings()
        return cls(ratio=s.ai_cost_ratio, min_saving=s.ai_cost_min_saving, min_samples=s.anomaly_min_samples)

    def suggest(self, session: Session, ctx: EvaluationContext) -> list[Hit]:
        codes = (i.code for i in ctx.items if i.category in _COST_CATEGORIES)
        return find_cost_alternatives(
            ctx.items,
            DrugCatalog.load(session, codes),
            ratio=self.ratio,
            min_saving=self.min_saving,
            usage=_group_usage(session, ctx.account),
            min_samples=self.min_samples,
        )
