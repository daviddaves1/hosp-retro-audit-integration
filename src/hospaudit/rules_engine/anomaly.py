"""Apoio de IA explicável (RF09 / RNF11).

Detectores locais da pré-auditoria. Nenhum usa modelo externo (nenhum dado sai da plataforma), toda
sugestão traz a evidência numérica e o motivo legível, e nunca vira glosa sem o auditor (origin=AI).

- ``QuantityOutlierDetector`` (``AI_QUANTITY_OUTLIER``): quantidade acima do histórico de contas
  finalizadas do MESMO procedimento principal.
- ``TherapeuticRedundancyDetector`` (``AI_THERAPEUTIC_REDUNDANCY``): medicamentos diferentes da mesma
  classe terapêutica no mesmo dia e fase, quando bastava um. Usa o catálogo; dispensa histórico.
- ``CostEffectivenessDetector`` (``AI_COST_ALTERNATIVE``): item caro com equivalente mais barato no
  catálogo. Dispensa histórico; quando há, mostra o quanto a alternativa é usada no procedimento.
- ``PhaseOutlierDetector`` (``AI_PHASE_OUTLIER``): item fora da fase da cirurgia esperada pelo catálogo
  (dispensa histórico), item raro naquela fase no histórico do procedimento e custo da fase acima do
  usual (mediana + k × MAD), os dois últimos só com amostra mínima.
- ``CompositeAnomalyDetector``: junta os detectores acima; é o padrão da pré-auditoria.

Tudo é genérico: as classes, equivalências e fases vêm do catálogo (dado). Nenhum ``if`` por
especialidade ou CID; outra área entra só com dados novos.

É uma porta (``AnomalyDetector``): um modelo mais sofisticado pode substituí-la mantendo o contrato
de "sugestão explicável + decisão humana".
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Protocol, cast

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from hospaudit.config import get_settings
from hospaudit.domain.enums import AccountStatus, ClinicalPhase, ItemCategory
from hospaudit.domain.models import Account, AccountItem
from hospaudit.rules_engine.drug_catalog import DrugCatalog, DrugInfo
from hospaudit.rules_engine.kinds import EvaluationContext, Hit, money

AI_RULE_CODE = "AI_QUANTITY_OUTLIER"
AI_REDUNDANCY_CODE = "AI_THERAPEUTIC_REDUNDANCY"
AI_COST_CODE = "AI_COST_ALTERNATIVE"
AI_PHASE_CODE = "AI_PHASE_OUTLIER"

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


# --- Fase da cirurgia ---------------------------------------------------------------------------
_PHASE_CATEGORIES = (ItemCategory.MEDICAMENTO, ItemCategory.MATERIAL, ItemCategory.OPME)
_MAD_TO_SIGMA = Decimal("1.4826")  # MAD escalado para equivaler ao desvio-padrão numa distribuição normal

PhasedItem = tuple[str, ClinicalPhase, Decimal]  # (código, fase, total)


@dataclass(frozen=True)
class PhaseHistory:
    """Contas anteriores do mesmo procedimento: por conta, os itens com fase conhecida."""

    accounts: tuple[tuple[PhasedItem, ...], ...] = ()

    @property
    def size(self) -> int:
        return len(self.accounts)

    def code_phases(self, code: str) -> tuple[int, Counter[ClinicalPhase]]:
        """(contas que usaram o código, quantas dessas o usaram em cada fase)."""
        with_code = 0
        per_phase: Counter[ClinicalPhase] = Counter()
        for items in self.accounts:
            phases = {phase for c, phase, _ in items if c == code}
            if phases:
                with_code += 1
                per_phase.update(phases)
        return with_code, per_phase

    def phase_totals(self, phase: ClinicalPhase) -> list[Decimal]:
        """Custo de cada conta na fase (zero quando a conta não teve item nela)."""
        return [sum((t for _, p, t in items if p is phase), Decimal("0")) for items in self.accounts]

    @classmethod
    def load(cls, session: Session, account: Account, limit: int) -> PhaseHistory:
        phased = (
            AccountItem.clinical_phase.is_not(None),
            AccountItem.category.in_(_PHASE_CATEGORIES),
        )
        recent = (
            select(Account.id)
            .where(
                Account.main_procedure_code == account.main_procedure_code,
                Account.status.in_(_HISTORY_STATUSES),
                Account.id != account.id,
                exists().where(AccountItem.account_id == Account.id, *phased),
            )
            .order_by(Account.closed_at.desc(), Account.id)
            .limit(limit)
        )
        rows = session.execute(
            select(AccountItem.account_id, AccountItem.code, AccountItem.clinical_phase, AccountItem.total)
            .where(AccountItem.account_id.in_(recent), *phased)
            .order_by(AccountItem.account_id, AccountItem.seq)
        )
        by_account: dict[object, list[PhasedItem]] = defaultdict(list)
        for account_id, code, phase, total in rows:
            by_account[account_id].append((code, cast(ClinicalPhase, phase), total))  # NOT NULL no filtro
        return cls(tuple(tuple(items) for items in by_account.values()))


def _phase_list(phases: frozenset[ClinicalPhase]) -> str:
    labels = [PHASE_LABEL[p] for p in ClinicalPhase if p in phases]
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " ou " + labels[-1]


def _usual_phases(per_phase: Counter[ClinicalPhase]) -> str:
    return _phase_list(frozenset(p for p, n in per_phase.items() if n == max(per_phase.values())))


def find_phase_outliers(
    items: Sequence[AccountItem],
    catalog: DrugCatalog,
    history: PhaseHistory,
    *,
    procedure: str,
    min_samples: int,
    rare_share: float,
    mad_k: float,
    min_factor: float,
) -> list[Hit]:
    """Itens fora da fase esperada ou raros na fase, e fases com custo acima do usual.

    Itens sem fase conhecida ficam de fora (a fase não é inventada). Os itens do mesmo código na
    mesma fase viram uma sugestão só, com o valor somado.
    """
    groups: dict[tuple[str, ClinicalPhase], list[AccountItem]] = defaultdict(list)
    for item in items:
        if item.clinical_phase is not None and item.category in _PHASE_CATEGORIES:
            groups[(item.code, item.clinical_phase)].append(item)

    hits: list[Hit] = []
    for (code, phase), group in sorted(groups.items(), key=lambda g: (g[0][0], g[0][1].value)):
        hit = _expected_phase_hit(code, phase, group, catalog) or _rare_in_phase_hit(
            code, phase, group, history, procedure=procedure, min_samples=min_samples, rare_share=rare_share
        )
        if hit is not None:
            hits.append(hit)

    if history.size >= min_samples:
        for phase in ClinicalPhase:
            phase_items = [i for (_, p), group in groups.items() if p is phase for i in group]
            if phase_items:
                hit = _phase_cost_hit(
                    phase, phase_items, history, procedure=procedure, mad_k=mad_k, min_factor=min_factor
                )
                if hit is not None:
                    hits.append(hit)
    return hits


def _group_evidence(code: str, phase: ClinicalPhase, group: list[AccountItem]) -> dict[str, Any]:
    return {
        "code": code,
        "clinical_phase": phase.value,
        "total": str(sum((i.total for i in group), Decimal("0"))),
        "items": [_item_evidence(i) for i in sorted(group, key=lambda i: i.seq)],
    }


def _expected_phase_hit(
    code: str, phase: ClinicalPhase, group: list[AccountItem], catalog: DrugCatalog
) -> Hit | None:
    drug = catalog.get(code)
    if drug is None or not drug.expected_phases or phase in drug.expected_phases:
        return None
    first, total = group[0], sum((i.total for i in group), Decimal("0"))
    return Hit(
        f"Sugestão da IA: {first.description} ({drug.active_ingredient}) foi cobrado na fase "
        f"{PHASE_LABEL[phase]}, mas o catálogo o espera na fase {_phase_list(drug.expected_phases)}. "
        f"Valor nessa fase: {brl(total)}. Confirme na prescrição e na descrição cirúrgica se o uso "
        "nessa fase foi indicado.",
        money(total),
        first,
        {
            "check": "EXPECTED_PHASE",
            **_group_evidence(code, phase, group),
            "active_ingredient": drug.active_ingredient,
            "expected_phases": sorted(p.value for p in drug.expected_phases),
            "source": "catálogo farmacológico",
        },
        code=AI_PHASE_CODE,
    )


def _rare_in_phase_hit(
    code: str,
    phase: ClinicalPhase,
    group: list[AccountItem],
    history: PhaseHistory,
    *,
    procedure: str,
    min_samples: int,
    rare_share: float,
) -> Hit | None:
    with_code, per_phase = history.code_phases(code)
    if with_code < min_samples:
        return None
    in_phase = per_phase.get(phase, 0)
    share = in_phase / with_code
    if share > rare_share:
        return None
    first, total = group[0], sum((i.total for i in group), Decimal("0"))
    return Hit(
        f"Sugestão da IA: {first.description} foi cobrado na fase {PHASE_LABEL[phase]}, onde apareceu "
        f"em {in_phase} de {with_code} contas anteriores do procedimento {procedure} que usaram o item "
        f"({round(100 * share)}%); o usual é a fase {_usual_phases(per_phase)}. Valor nessa fase: "
        f"{brl(total)}. Confirme na prescrição se o uso nessa fase foi indicado.",
        money(total),
        first,
        {
            "check": "RARE_IN_PHASE",
            **_group_evidence(code, phase, group),
            "history": {
                "accounts_with_item": with_code,
                "accounts_in_phase": in_phase,
                "per_phase": {p.value: per_phase[p] for p in ClinicalPhase if per_phase[p]},
                "share": round(share, 4),
            },
            "thresholds": {"rare_share": rare_share, "min_samples": min_samples},
        },
        code=AI_PHASE_CODE,
    )


def _phase_cost_hit(
    phase: ClinicalPhase,
    phase_items: list[AccountItem],
    history: PhaseHistory,
    *,
    procedure: str,
    mad_k: float,
    min_factor: float,
) -> Hit | None:
    totals = history.phase_totals(phase)
    median = statistics.median(totals)
    if median <= 0:
        return None  # fase normalmente vazia: os itens dela já passam pela checagem de item raro
    mad = statistics.median([abs(t - median) for t in totals])
    threshold = money(
        max(median + Decimal(str(mad_k)) * _MAD_TO_SIGMA * mad, median * Decimal(str(min_factor)))
    )
    account_total = sum((i.total for i in phase_items), Decimal("0"))
    if account_total <= threshold:
        return None
    top = sorted(phase_items, key=lambda i: (-i.total, i.seq))[:5]
    biggest = "; ".join(f"{i.description} ({brl(i.total)})" for i in top[:3])
    return Hit(
        f"Sugestão da IA: o custo da fase {PHASE_LABEL[phase]} ({brl(account_total)} em medicamentos, "
        f"materiais e OPME) está acima do usual para o procedimento {procedure} (mediana "
        f"{brl(median)}, limite {brl(threshold)}, em {len(totals)} contas). Maiores itens: "
        f"{biggest}. Confirme pela descrição cirúrgica e pela evolução clínica.",
        money(account_total - threshold),
        None,
        {
            "check": "PHASE_COST",
            "clinical_phase": phase.value,
            "account_total": str(money(account_total)),
            "samples": len(totals),
            "median": str(money(median)),
            "mad": str(money(mad)),
            "threshold": str(threshold),
            "thresholds": {"mad_k": mad_k, "min_factor": min_factor},
            "top_items": [_item_evidence(i) for i in top],
        },
        code=AI_PHASE_CODE,
    )


@dataclass
class PhaseOutlierDetector:
    min_samples: int
    rare_share: float
    mad_k: float
    min_factor: float
    history_limit: int

    @classmethod
    def from_settings(cls) -> PhaseOutlierDetector:
        s = get_settings()
        return cls(
            min_samples=s.anomaly_min_samples,
            rare_share=s.ai_phase_rare_share,
            mad_k=s.ai_phase_cost_mad_k,
            min_factor=s.ai_phase_cost_min_factor,
            history_limit=s.ai_phase_history_limit,
        )

    def suggest(self, session: Session, ctx: EvaluationContext) -> list[Hit]:
        codes = (i.code for i in ctx.items if i.category in _PHASE_CATEGORIES)
        return find_phase_outliers(
            ctx.items,
            DrugCatalog.load(session, codes),
            PhaseHistory.load(session, ctx.account, self.history_limit),
            procedure=ctx.account.main_procedure_code,
            min_samples=self.min_samples,
            rare_share=self.rare_share,
            mad_k=self.mad_k,
            min_factor=self.min_factor,
        )


# --- Composição ---------------------------------------------------------------------------------
@dataclass
class CompositeAnomalyDetector:
    """Roda os detectores em ordem e junta as sugestões; cada uma mantém o próprio código.

    Um item pode receber sugestões de detectores diferentes (motivos distintos): o auditor decide
    cada uma, e a glosa confirmada nunca passa do valor ainda disponível do item.
    """

    detectors: Sequence[AnomalyDetector]

    @classmethod
    def from_settings(cls) -> CompositeAnomalyDetector:
        return cls(
            [
                QuantityOutlierDetector.from_settings(),
                TherapeuticRedundancyDetector(),
                CostEffectivenessDetector.from_settings(),
                PhaseOutlierDetector.from_settings(),
            ]
        )

    def suggest(self, session: Session, ctx: EvaluationContext) -> list[Hit]:
        return [hit for detector in self.detectors for hit in detector.suggest(session, ctx)]
