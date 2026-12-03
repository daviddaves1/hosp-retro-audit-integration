"""Tipos de regra disponíveis para o gestor parametrizar (RF06/RF10).

Cada tipo é um algoritmo fixo e testado; o que varia por regra cadastrada são os parâmetros, a
severidade (fatal/não fatal), o tipo de glosa e o escopo. Assim o conhecimento que hoje está "na
cabeça do auditor" vira dado versionado, sem permitir código arbitrário vindo do banco.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from hospaudit.domain.clock import local_date
from hospaudit.domain.enums import ItemCategory
from hospaudit.domain.models import Account, AccountItem, Authorization

CENT = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class EvaluationContext:
    account: Account
    items: list[AccountItem]
    authorization: Authorization | None


@dataclass
class Hit:
    message: str
    amount: Decimal
    item: AccountItem | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    code: str | None = None  # código da sugestão da IA (AI_...); regras usam o código da regra


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True)
class RuleKind:
    name: str
    title: str
    description: str
    params_model: type[Params]
    evaluate: Callable[[EvaluationContext, Any], list[Hit]]

    def parse_params(self, raw: dict[str, Any]) -> Params:
        return self.params_model.model_validate(raw)


KINDS: dict[str, RuleKind] = {}


Evaluator = Callable[[EvaluationContext, Any], list[Hit]]


def _kind(
    name: str, title: str, description: str, params_model: type[Params]
) -> Callable[[Evaluator], Evaluator]:
    def wrap(
        fn: Callable[[EvaluationContext, Any], list[Hit]],
    ) -> Callable[[EvaluationContext, Any], list[Hit]]:
        KINDS[name] = RuleKind(name, title, description, params_model, fn)
        return fn

    return wrap


def _in_categories(items: Iterable[AccountItem], categories: list[ItemCategory] | None) -> list[AccountItem]:
    return [i for i in items if not categories or i.category in categories]


# --------------------------------------------------------------------------------------------------
class ValueMismatchParams(Params):
    tolerance: Decimal = Field(default=Decimal("0.01"), ge=0)


@_kind(
    "ITEM_VALUE_MISMATCH",
    "Valor total do item diferente de quantidade × valor unitário",
    "Glosa a diferença cobrada a maior quando o total do item não fecha com quantidade × unitário.",
    ValueMismatchParams,
)
def _value_mismatch(ctx: EvaluationContext, p: ValueMismatchParams) -> list[Hit]:
    hits = []
    for item in ctx.items:
        expected = money(item.quantity * item.unit_price)
        excess = money(item.total - expected)
        if excess > p.tolerance:
            hits.append(
                Hit(
                    f"Item {item.seq} ({item.code}): total {item.total} maior que "
                    f"{item.quantity} × {item.unit_price} = {expected}",
                    excess,
                    item,
                    {"expected_total": str(expected), "billed_total": str(item.total)},
                )
            )
    return hits


# --------------------------------------------------------------------------------------------------
class OutsideStayParams(Params):
    grace_days: int = Field(default=0, ge=0, le=30)
    categories: list[ItemCategory] | None = None


@_kind(
    "ITEM_OUTSIDE_STAY",
    "Item realizado fora do período de internação",
    "Aponta itens com data anterior à entrada ou posterior à alta (com tolerância em dias).",
    OutsideStayParams,
)
def _outside_stay(ctx: EvaluationContext, p: OutsideStayParams) -> list[Hit]:
    start = local_date(ctx.account.admission_at)
    end = local_date(ctx.account.discharge_at)
    hits = []
    for item in _in_categories(ctx.items, p.categories):
        delta_before = (start - item.performed_on).days
        delta_after = (item.performed_on - end).days
        if delta_before > p.grace_days or delta_after > p.grace_days:
            hits.append(
                Hit(
                    f"Item {item.seq} ({item.code}) em {item.performed_on:%d/%m/%Y}, fora da internação "
                    f"({start:%d/%m/%Y} a {end:%d/%m/%Y})",
                    money(item.total),
                    item,
                    {"performed_on": item.performed_on.isoformat()},
                )
            )
    return hits


# --------------------------------------------------------------------------------------------------
class DuplicateParams(Params):
    categories: list[ItemCategory] | None = None
    same_sector: bool = True


@_kind(
    "DUPLICATE_ITEM",
    "Item lançado em duplicidade",
    "Mesmo código, mesmo dia (e setor) e mesmo valor unitário em mais de uma linha. Aponta as repetições.",
    DuplicateParams,
)
def _duplicate(ctx: EvaluationContext, p: DuplicateParams) -> list[Hit]:
    groups: dict[tuple[Any, ...], list[AccountItem]] = defaultdict(list)
    for item in _in_categories(ctx.items, p.categories):
        key = (item.code, item.performed_on, item.sector if p.same_sector else None, item.unit_price)
        groups[key].append(item)
    hits = []
    for lines in groups.values():
        if len(lines) < 2:
            continue
        first = lines[0]
        for dup in lines[1:]:
            hits.append(
                Hit(
                    f"Item {dup.seq} ({dup.code} — {dup.description}) repete o item {first.seq} no mesmo dia"
                    + (" e setor" if p.same_sector else ""),
                    money(dup.total),
                    dup,
                    {"duplicate_of_seq": first.seq, "occurrences": len(lines)},
                )
            )
    return hits


# --------------------------------------------------------------------------------------------------
class DailyRateParams(Params):
    codes: list[str] | None = None
    tolerance_days: int = Field(default=0, ge=0, le=5)


@_kind(
    "DAILY_RATE_VS_STAY",
    "Diárias acima do período de permanência",
    "Compara a quantidade de diárias com as noites de internação (mínimo 1) e glosa o excedente.",
    DailyRateParams,
)
def _daily_rate(ctx: EvaluationContext, p: DailyRateParams) -> list[Hit]:
    stay = max(1, (local_date(ctx.account.discharge_at) - local_date(ctx.account.admission_at)).days)
    dailies = [
        i for i in ctx.items if i.category is ItemCategory.DIARIA and (not p.codes or i.code in p.codes)
    ]
    billed = sum((i.quantity for i in dailies), Decimal("0"))
    excess = billed - stay - p.tolerance_days
    hits: list[Hit] = []
    for item in reversed(dailies):
        if excess <= 0:
            break
        qty = min(excess, item.quantity)
        hits.append(
            Hit(
                f"{billed} diária(s) cobrada(s) para {stay} noite(s) de permanência",
                money(qty * item.unit_price),
                item,
                {"billed_days": str(billed), "stay_nights": stay, "excess_days": str(qty)},
            )
        )
        excess -= qty
    return hits


# --------------------------------------------------------------------------------------------------
class RoomFeesParams(Params):
    codes: list[str] = Field(min_length=1, description="Códigos das taxas de sala cirúrgica")
    max_per_day: int = Field(default=1, ge=1, le=10)


@_kind(
    "MULTIPLE_ROOM_FEES",
    "Mais de uma taxa de sala para o mesmo dia",
    "Mantém as taxas de sala de maior valor até o limite diário e aponta as demais.",
    RoomFeesParams,
)
def _room_fees(ctx: EvaluationContext, p: RoomFeesParams) -> list[Hit]:
    by_day: dict[Any, list[AccountItem]] = defaultdict(list)
    for item in ctx.items:
        if item.category is ItemCategory.TAXA and item.code in p.codes:
            by_day[item.performed_on].append(item)
    hits = []
    for day, fees in by_day.items():
        if len(fees) <= p.max_per_day:
            continue
        ranked = sorted(fees, key=lambda i: i.total, reverse=True)
        kept = ranked[: p.max_per_day]
        for extra in ranked[p.max_per_day :]:
            hits.append(
                Hit(
                    f"{len(fees)} taxas de sala em {day:%d/%m/%Y}; mantida(s) a(s) de maior porte "
                    f"({', '.join(k.code for k in kept)}), apontada a {extra.code}",
                    money(extra.total),
                    extra,
                    {"kept_seqs": [k.seq for k in kept]},
                )
            )
    return hits


# --------------------------------------------------------------------------------------------------
class HighCostParams(Params):
    min_unit_price: Decimal = Field(gt=0)
    categories: list[ItemCategory] = Field(
        default_factory=lambda: [ItemCategory.MATERIAL, ItemCategory.MEDICAMENTO]
    )


@_kind(
    "HIGH_COST_ITEM",
    "Item de alto custo exige justificativa",
    "Sinaliza itens com valor unitário a partir do limite para conferência da justificativa clínica.",
    HighCostParams,
)
def _high_cost(ctx: EvaluationContext, p: HighCostParams) -> list[Hit]:
    return [
        Hit(
            f"Item {i.seq} ({i.code} — {i.description}) com valor unitário {i.unit_price} "
            f"≥ {p.min_unit_price}: requer justificativa",
            money(i.total),
            i,
            {"unit_price": str(i.unit_price), "threshold": str(p.min_unit_price)},
        )
        for i in _in_categories(ctx.items, p.categories)
        if i.unit_price >= p.min_unit_price
    ]


# --------------------------------------------------------------------------------------------------
class MaxQuantityParams(Params):
    item_code: str
    max_quantity: Decimal = Field(gt=0)
    period: Literal["ACCOUNT", "DAY"] = "ACCOUNT"


@_kind(
    "MAX_QUANTITY",
    "Quantidade máxima por conta ou por dia",
    "Glosa a quantidade que exceder o limite configurado para um código de item.",
    MaxQuantityParams,
)
def _max_quantity(ctx: EvaluationContext, p: MaxQuantityParams) -> list[Hit]:
    groups: dict[Any, list[AccountItem]] = defaultdict(list)
    for item in ctx.items:
        if item.code == p.item_code:
            groups[item.performed_on if p.period == "DAY" else "conta"].append(item)
    hits = []
    for period, lines in groups.items():
        total_qty = sum((i.quantity for i in lines), Decimal("0"))
        excess = total_qty - p.max_quantity
        for item in reversed(lines):
            if excess <= 0:
                break
            qty = min(excess, item.quantity)
            label = f"em {period:%d/%m/%Y}" if p.period == "DAY" else "na conta"
            hits.append(
                Hit(
                    f"{total_qty} unidade(s) de {item.code} {label}; limite {p.max_quantity}",
                    money(min(qty * item.unit_price, item.total)),
                    item,
                    {"billed_quantity": str(total_qty), "limit": str(p.max_quantity)},
                )
            )
            excess -= qty
    return hits


# --------------------------------------------------------------------------------------------------
class NotAuthorizedParams(Params):
    categories: list[ItemCategory] = Field(
        default_factory=lambda: [ItemCategory.PROCEDIMENTO, ItemCategory.OPME, ItemCategory.HONORARIO]
    )


@_kind(
    "ITEM_NOT_AUTHORIZED",
    "Item sem autorização na guia",
    "Compara procedimentos/OPME cobrados com os autorizados na guia (código e quantidade).",
    NotAuthorizedParams,
)
def _not_authorized(ctx: EvaluationContext, p: NotAuthorizedParams) -> list[Hit]:
    candidates = _in_categories(ctx.items, p.categories)
    if ctx.authorization is None:
        return [
            Hit(
                f"Guia {ctx.account.guide_number} não localizada entre as autorizações: "
                f"item {i.seq} ({i.code}) sem autorização",
                money(i.total),
                i,
                {"guide_number": ctx.account.guide_number},
            )
            for i in candidates
        ]
    authorized: dict[str, Decimal] = defaultdict(Decimal)
    for entry in ctx.authorization.authorized_items:
        authorized[str(entry["code"])] += Decimal(str(entry.get("quantity", 1)))
    hits: list[Hit] = []
    # Honorários repetem o código do procedimento para cada profissional (cirurgião, auxiliar...),
    # então a quantidade autorizada é conferida por profissional/função.
    used: dict[tuple[str, str | None], Decimal] = defaultdict(Decimal)
    for item in candidates:
        role = item.professional_role if item.category is ItemCategory.HONORARIO else None
        limit = authorized.get(item.code)
        if limit is None:
            hits.append(
                Hit(
                    f"Item {item.seq} ({item.code} — {item.description}) não consta na guia autorizada",
                    money(item.total),
                    item,
                    {"authorized_codes": sorted(authorized)},
                )
            )
            continue
        key = (item.code, role)
        available = limit - used[key]
        used[key] += item.quantity
        if item.quantity > available:
            excess = item.quantity - max(available, Decimal("0"))
            hits.append(
                Hit(
                    f"Item {item.seq} ({item.code}): quantidade acima da autorizada ({limit})",
                    money(min(excess * item.unit_price, item.total)),
                    item,
                    {"authorized_quantity": str(limit), "billed_quantity": str(used[key])},
                )
            )
    return hits


# --------------------------------------------------------------------------------------------------
class GuideExpiredParams(Params):
    pass


@_kind(
    "GUIDE_EXPIRED",
    "Atendimento após a validade da guia",
    "Aponta a conta inteira quando a internação começou depois da validade da guia autorizada.",
    GuideExpiredParams,
)
def _guide_expired(ctx: EvaluationContext, p: GuideExpiredParams) -> list[Hit]:
    auth = ctx.authorization
    if auth is None or local_date(ctx.account.admission_at) <= auth.valid_until:
        return []
    return [
        Hit(
            f"Entrada em {local_date(ctx.account.admission_at):%d/%m/%Y} após a validade da guia "
            f"({auth.valid_until:%d/%m/%Y})",
            money(ctx.account.total_billed),
            None,
            {"valid_until": auth.valid_until.isoformat()},
        )
    ]


# --------------------------------------------------------------------------------------------------
class RequiresProcedureParams(Params):
    item_codes: list[str] = Field(min_length=1)
    allowed_procedures: list[str] = Field(min_length=1)


@_kind(
    "ITEM_REQUIRES_PROCEDURE",
    "Item incompatível com o procedimento principal",
    "Itens (ex.: um kit OPME) só são aceitos quando o procedimento principal está na lista permitida.",
    RequiresProcedureParams,
)
def _requires_procedure(ctx: EvaluationContext, p: RequiresProcedureParams) -> list[Hit]:
    if ctx.account.main_procedure_code in p.allowed_procedures:
        return []
    return [
        Hit(
            f"Item {i.seq} ({i.code} — {i.description}) incompatível com o procedimento principal "
            f"{ctx.account.main_procedure_code}",
            money(i.total),
            i,
            {"main_procedure": ctx.account.main_procedure_code, "allowed": p.allowed_procedures},
        )
        for i in ctx.items
        if i.code in p.item_codes
    ]


def kinds_catalog() -> list[dict[str, Any]]:
    return [
        {
            "kind": k.name,
            "title": k.title,
            "description": k.description,
            "params_schema": k.params_model.model_json_schema(),
        }
        for k in KINDS.values()
    ]
